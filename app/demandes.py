from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.forms import DevelopmentRequestForm
from app.models import (
    AuditAction,
    AuditLog,
    DevelopmentRequest,
    Priority,
    RequestType,
    Role,
    Status,
    transition_autorisee,
)
from app.permissions import role_required
from app.services.recherche import (
    PERIODE_CHOICES,
    choix_demandeurs,
    filtres_demandes,
    lire_page,
    paginer,
    parametres_pagination,
    requete_demandes,
)

demandes = Blueprint("demandes", __name__, url_prefix="/demandes")

MODULE_ROLES = (Role.DEMANDEUR, Role.ADMIN)


def can_view(demande, user):
    if demande.demandeur_id == user.id:
        return True
    return user.role == Role.ADMIN and demande.statut != Status.BROUILLON


def get_demande_or_404(demande_id):
    demande = db.session.get(DevelopmentRequest, demande_id)
    if demande is None:
        abort(404)
    return demande


def demandes_similaires(demandeur_id, titre, limite=3):
    titre_normalise = " ".join((titre or "").lower().split())
    if not titre_normalise:
        return []
    candidates = (
        db.session.execute(
            db.select(DevelopmentRequest)
            .where(
                DevelopmentRequest.demandeur_id == demandeur_id,
                DevelopmentRequest.statut.in_(
                    (Status.SOUMISE, Status.EN_ANALYSE, Status.A_CLARIFIER)
                ),
            )
            .order_by(DevelopmentRequest.created_at.desc())
        )
        .scalars()
        .all()
    )
    similaires = [
        demande
        for demande in candidates
        if " ".join((demande.titre or "").lower().split()) == titre_normalise
    ]
    return similaires[:limite]


def apply_form(demande, form):
    demande.titre = form.titre.data.strip()
    demande.description = (form.description.data or "").strip() or None
    demande.type_demande = form.type_demande.data
    demande.priorite = form.priorite.data


def transitionner_vers_soumise(demande):
    ancien = demande.statut
    if not transition_autorisee(ancien, Status.SOUMISE):
        return False
    demande.statut = Status.SOUMISE
    demande.submitted_at = datetime.now()
    action = AuditAction.RENVOI if ancien == Status.A_CLARIFIER else AuditAction.SOUMISSION
    db.session.add(
        AuditLog(
            demande_id=demande.id,
            user_id=current_user.id,
            action=action,
            ancien_statut=ancien,
            nouveau_statut=Status.SOUMISE,
        )
    )
    return True


def flash_resultat(demande, soumettre, renvoi=False):
    if soumettre and renvoi:
        flash(f"La demande {demande.reference} a été renvoyée pour analyse.", "success")
    elif soumettre:
        flash(f"La demande {demande.reference} a été soumise.", "success")
    else:
        flash(f"Le brouillon {demande.reference} a été enregistré.", "success")


def historique_visible(demande, user):
    entrees = [entree for entree in demande.audit_logs if entree.projet_id is None]
    if user.role == Role.ADMIN:
        return entrees
    return [entree for entree in entrees if entree.action != AuditAction.COMMENTAIRE_INTERNE]


def decision_visible(demande):
    for entree in demande.audit_logs:
        if entree.action in (AuditAction.APPROBATION, AuditAction.REFUS):
            return entree
    return None


@demandes.route("")
@login_required
@role_required(*MODULE_ROLES)
def liste():
    filtres = filtres_demandes(request.args, current_user)
    requete = requete_demandes(current_user, filtres).options(
        selectinload(DevelopmentRequest.demandeur)
    )
    pagination = paginer(
        requete.order_by(
            DevelopmentRequest.created_at.desc(), DevelopmentRequest.id.desc()
        ),
        lire_page(request.args),
    )
    params = parametres_pagination(
        q=filtres["q"],
        statut=filtres["statut"],
        priorite=filtres["priorite"],
        type_demande=filtres["type_demande"],
        periode=filtres["periode"],
        groupe=filtres["groupe"],
        demandeur=filtres["demandeur_id"],
    )

    modele = (
        "demandes/liste_demandeur.html"
        if current_user.role == Role.DEMANDEUR
        else "demandes/liste.html"
    )
    return render_template(
        modele,
        demandes=pagination.items,
        pagination=pagination,
        params_pagination=params,
        filtre_q=filtres["q"],
        filtre_statut=filtres["statut"],
        filtre_priorite=filtres["priorite"],
        filtre_type=filtres["type_demande"],
        filtre_periode=filtres["periode"],
        filtre_groupe=filtres["groupe"],
        filtre_demandeur=filtres["demandeur_id"],
        demandeur_choices=choix_demandeurs(),
        periode_choices=PERIODE_CHOICES,
        status_choices=(
            [(valeur, Status.DEMANDEUR_LABELS[valeur]) for valeur in Status.ALL]
            if current_user.role == Role.DEMANDEUR
            else Status.choices()
        ),
        priority_choices=Priority.choices(),
        type_choices=RequestType.choices(),
        status_variants=Status.BADGE_VARIANTS,
        priority_variants=Priority.BADGE_VARIANTS,
    )


@demandes.route("/nouvelle", methods=["GET", "POST"])
@login_required
@role_required(*MODULE_ROLES)
def nouvelle():
    form = DevelopmentRequestForm()
    if request.method == "GET" and current_user.role == Role.DEMANDEUR:
        form.type_demande.data = RequestType.EVOLUTION
        form.priorite.data = Priority.MOYENNE
    similaires = []
    modele = (
        "demandes/nouvelle_demandeur.html"
        if current_user.role == Role.DEMANDEUR
        else "demandes/nouvelle.html"
    )
    if form.validate_on_submit():
        soumettre = bool(form.submit_request.data)
        if soumettre and not form.confirmer_doublon.data:
            similaires = demandes_similaires(current_user.id, form.titre.data)
            if similaires:
                form.confirmer_doublon.data = "1"
                flash(
                    "Une demande similaire existe déjà. Vérifiez-la avant de confirmer.",
                    "warning",
                )
                return render_template(
                    modele,
                    form=form,
                    demandes_similaires=similaires,
                    status_labels=Status.LABELS,
                    priority_choices=Priority.choices(),
                    type_choices=RequestType.choices(),
                )
        demande = DevelopmentRequest(demandeur_id=current_user.id)
        apply_form(demande, form)
        db.session.add(demande)
        db.session.flush()
        demande.set_reference()
        if soumettre:
            transitionner_vers_soumise(demande)
        db.session.commit()
        flash_resultat(demande, soumettre)
        return redirect(url_for("demandes.detail", demande_id=demande.id))

    return render_template(
        modele,
        form=form,
        demandes_similaires=similaires,
        status_labels=Status.LABELS,
        priority_choices=Priority.choices(),
        type_choices=RequestType.choices(),
    )


@demandes.route("/<int:demande_id>")
@login_required
@role_required(*MODULE_ROLES)
def detail(demande_id):
    demande = get_demande_or_404(demande_id)
    if not can_view(demande, current_user):
        abort(403)
    modele = (
        "demandes/detail_demandeur.html"
        if current_user.role == Role.DEMANDEUR
        else "demandes/detail.html"
    )
    return render_template(
        modele,
        demande=demande,
        entrees_audit=historique_visible(demande, current_user),
        decision=decision_visible(demande),
        peut_analyser=current_user.role == Role.ADMIN,
        peut_commenter=current_user.role == Role.ADMIN,
        status_variants=Status.BADGE_VARIANTS,
        priority_variants=Priority.BADGE_VARIANTS,
    )


@demandes.route("/<int:demande_id>/modifier", methods=["GET", "POST"])
@login_required
@role_required(*MODULE_ROLES)
def modifier(demande_id):
    demande = get_demande_or_404(demande_id)
    if not demande.is_editable_by(current_user):
        abort(403)

    form = DevelopmentRequestForm(obj=demande)
    if form.validate_on_submit():
        soumettre = bool(form.submit_request.data)
        renvoi = demande.statut == Status.A_CLARIFIER
        apply_form(demande, form)
        if soumettre:
            transitionner_vers_soumise(demande)
        db.session.commit()
        flash_resultat(demande, soumettre, renvoi)
        return redirect(url_for("demandes.detail", demande_id=demande.id))

    modele = (
        "demandes/modifier_demandeur.html"
        if current_user.role == Role.DEMANDEUR
        else "demandes/modifier.html"
    )
    return render_template(modele, form=form, demande=demande)


@demandes.route("/<int:demande_id>/soumettre", methods=["POST"])
@login_required
@role_required(*MODULE_ROLES)
def soumettre(demande_id):
    demande = get_demande_or_404(demande_id)
    if not demande.is_editable_by(current_user):
        abort(403)
    if not (demande.description or "").strip():
        flash("La description est requise pour soumettre la demande.", "error")
        return redirect(url_for("demandes.modifier", demande_id=demande.id))

    renvoi = demande.statut == Status.A_CLARIFIER
    if not transitionner_vers_soumise(demande):
        flash(
            f"Transition impossible : la demande {demande.reference} est au statut "
            f"{demande.status_label}.",
            "error",
        )
        return redirect(url_for("demandes.detail", demande_id=demande.id))

    db.session.commit()
    flash_resultat(demande, True, renvoi)
    return redirect(url_for("demandes.detail", demande_id=demande.id))
