from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.orm import selectinload

from app.demandes import can_view, get_demande_or_404
from app.extensions import db
from app.forms import ProjetForm
from app.models import (
    AuditAction,
    AuditLog,
    LivrableStatut,
    Priority,
    Projet,
    ProjetStatus,
    Role,
    Status,
    TachePriority,
    TacheStatut,
    User,
    transition_projet_autorisee,
)
from app.permissions import role_required
from app.services.notifications import notifier
from app.services.recherche import (
    PERIODE_CHOICES,
    choix_developpeurs,
    filtres_projets,
    lire_page,
    paginer,
    parametres_pagination,
    requete_projets,
)

projets = Blueprint("projets", __name__, url_prefix="/projets")

MODULE_ROLES = (Role.DEMANDEUR, Role.DEVELOPPEUR, Role.ADMIN)

DESCRIPTION_COURTE_MAX = 500


def get_projet_or_404(projet_id):
    projet = db.session.get(Projet, projet_id)
    if projet is None:
        abort(404)
    return projet


def get_projet_visible_or_403(projet_id):
    projet = get_projet_or_404(projet_id)
    if not projet.peut_etre_vu_par(current_user):
        abort(403)
    return projet


def description_courte(demande):
    contenu = (demande.description or "").strip()
    if len(contenu) <= DESCRIPTION_COURTE_MAX:
        return contenu
    coupe = contenu[:DESCRIPTION_COURTE_MAX]
    dernier_espace = coupe.rfind(" ")
    if dernier_espace > 0:
        coupe = coupe[:dernier_espace]
    return coupe


@projets.route("")
@login_required
@role_required(*MODULE_ROLES)
def liste():
    filtres = filtres_projets(request.args)
    requete = requete_projets(current_user, filtres).options(
        selectinload(Projet.demande),
        selectinload(Projet.responsable),
        selectinload(Projet.equipe),
        selectinload(Projet.taches),
    )
    pagination = paginer(
        requete.order_by(Projet.created_at.desc(), Projet.id.desc()),
        lire_page(request.args),
    )
    params = parametres_pagination(
        q=filtres["q"],
        statut=filtres["statut"],
        priorite=filtres["priorite"],
        developpeur=filtres["developpeur_id"],
        periode=filtres["periode"],
    )

    modele = (
        "projets/liste_demandeur.html"
        if current_user.role == Role.DEMANDEUR
        else "projets/liste.html"
    )
    return render_template(
        modele,
        projets=pagination.items,
        pagination=pagination,
        params_pagination=params,
        filtre_q=filtres["q"],
        filtre_statut=filtres["statut"],
        filtre_priorite=filtres["priorite"],
        filtre_developpeur=filtres["developpeur_id"],
        filtre_periode=filtres["periode"],
        developpeur_choices=choix_developpeurs(current_user),
        periode_choices=PERIODE_CHOICES,
        statut_choices=ProjetStatus.choices(),
        priority_choices=Priority.choices(),
        statut_variants=ProjetStatus.BADGE_VARIANTS,
        priority_variants=Priority.BADGE_VARIANTS,
    )


@projets.route("/nouveau/<int:demande_id>", methods=["GET", "POST"])
@login_required
@role_required(Role.ADMIN)
def nouveau(demande_id):
    demande = get_demande_or_404(demande_id)
    if not can_view(demande, current_user):
        abort(403)

    if demande.projet is not None:
        flash("Cette demande a déjà été convertie en projet.", "info")
        return redirect(url_for("projets.detail", projet_id=demande.projet.id))

    if demande.statut != Status.APPROUVEE:
        flash("Seule une demande approuvée peut être convertie en projet.", "error")
        return redirect(url_for("demandes.detail", demande_id=demande.id))

    form = ProjetForm()
    if request.method == "GET":
        form.nom.data = demande.titre
        form.description.data = description_courte(demande)
        form.priorite.data = demande.priorite

    if form.validate_on_submit():
        projet = Projet(
            nom=form.nom.data.strip(),
            description=(form.description.data or "").strip() or None,
            demande_id=demande.id,
            statut=ProjetStatus.A_PLANIFIER,
            priorite=form.priorite.data,
            responsable_id=current_user.id,
            date_debut_prevue=form.date_debut_prevue.data,
            date_fin_prevue=form.date_fin_prevue.data,
        )
        db.session.add(projet)
        db.session.flush()
        projet.set_reference()
        db.session.add(
            AuditLog(
                demande_id=demande.id,
                projet_id=projet.id,
                user_id=current_user.id,
                action=AuditAction.CREATION_PROJET,
                nouveau_statut=projet.statut,
            )
        )
        db.session.commit()
        flash(f"Le projet {projet.reference} a été créé.", "success")
        return redirect(url_for("projets.detail", projet_id=projet.id))

    return render_template("projets/nouveau.html", form=form, demande=demande)


@projets.route("/<int:projet_id>")
@login_required
@role_required(*MODULE_ROLES)
def detail(projet_id):
    projet = get_projet_visible_or_403(projet_id)
    peut_gerer = current_user.role == Role.ADMIN

    developpeurs_disponibles = []
    if peut_gerer:
        developpeurs_disponibles = (
            db.session.execute(
                db.select(User)
                .where(User.role == Role.DEVELOPPEUR, User.id.not_in([m.id for m in projet.equipe]))
                .order_by(User.nom)
            )
            .scalars()
            .all()
        )

    est_membre_equipe = (
        current_user.role == Role.DEVELOPPEUR
        and any(membre.id == current_user.id for membre in projet.equipe)
    )
    peut_deposer_livrable = est_membre_equipe and projet.statut != ProjetStatus.CLOTURE
    peut_creer_tache = (
        (peut_gerer or est_membre_equipe)
        and projet.statut != ProjetStatus.CLOTURE
    )

    modele = (
        "projets/detail_demandeur.html"
        if current_user.role == Role.DEMANDEUR
        else "projets/detail.html"
    )
    return render_template(
        modele,
        projet=projet,
        peut_gerer=peut_gerer,
        peut_deposer_livrable=peut_deposer_livrable,
        peut_creer_tache=peut_creer_tache,
        developpeurs_disponibles=developpeurs_disponibles,
        statut_labels=ProjetStatus.LABELS,
        statut_variants={**ProjetStatus.BADGE_VARIANTS, **TacheStatut.BADGE_VARIANTS},
        livrable_statut_variants=LivrableStatut.BADGE_VARIANTS,
        priority_variants=Priority.BADGE_VARIANTS,
        tache_statuts=TacheStatut.ALL,
        tache_statut_labels=TacheStatut.LABELS,
        tache_statut_variants=TacheStatut.BADGE_VARIANTS,
        tache_priority_variants=TachePriority.BADGE_VARIANTS,
        taches_par_statut=projet.taches_par_statut(),
    )


@projets.route("/<int:projet_id>/modifier", methods=["GET", "POST"])
@login_required
@role_required(Role.ADMIN)
def modifier(projet_id):
    projet = get_projet_visible_or_403(projet_id)
    form = ProjetForm(obj=projet)
    form.submit.label.text = "Enregistrer les modifications"
    if form.validate_on_submit():
        projet.nom = form.nom.data.strip()
        projet.description = (form.description.data or "").strip() or None
        projet.priorite = form.priorite.data
        projet.date_debut_prevue = form.date_debut_prevue.data
        projet.date_fin_prevue = form.date_fin_prevue.data
        db.session.commit()
        flash(f"Le projet {projet.reference} a été mis à jour.", "success")
        return redirect(url_for("projets.detail", projet_id=projet.id))

    return render_template("projets/modifier.html", form=form, projet=projet)


@projets.route("/<int:projet_id>/statut", methods=["POST"])
@login_required
@role_required(Role.ADMIN)
def changer_statut(projet_id):
    projet = get_projet_visible_or_403(projet_id)
    cible = request.form.get("statut", "")
    if cible not in ProjetStatus.ALL or not transition_projet_autorisee(projet.statut, cible):
        flash(
            f"Transition impossible : le projet {projet.reference} est au statut "
            f"{projet.status_label}.",
            "error",
        )
        return redirect(url_for("projets.detail", projet_id=projet.id))

    ancien = projet.statut
    projet.statut = cible
    action = (
        AuditAction.CLOTURE_PROJET
        if cible == ProjetStatus.CLOTURE
        else AuditAction.TRANSITION_PROJET
    )
    db.session.add(
        AuditLog(
            demande_id=projet.demande_id,
            projet_id=projet.id,
            user_id=current_user.id,
            action=action,
            ancien_statut=ancien,
            nouveau_statut=cible,
        )
    )
    notifier(
        projet.demande.demandeur,
        f"Le statut du projet {projet.reference} est passé à « {projet.status_label} ».",
        lien=url_for("projets.detail", projet_id=projet.id),
        projet=projet,
        acteur=current_user,
    )
    for membre in projet.equipe:
        notifier(
            membre,
            f"Le statut du projet {projet.reference} est passé à « {projet.status_label} ».",
            lien=url_for("projets.detail", projet_id=projet.id),
            projet=projet,
            acteur=current_user,
        )
    db.session.commit()
    flash(f"Le projet {projet.reference} est maintenant « {projet.status_label} ».", "success")
    return redirect(url_for("projets.detail", projet_id=projet.id))


@projets.route("/<int:projet_id>/equipe", methods=["POST"])
@login_required
@role_required(Role.ADMIN)
def affecter_developpeur(projet_id):
    projet = get_projet_visible_or_403(projet_id)
    developpeur_id = request.form.get("developpeur_id", "")
    if not developpeur_id.isdigit():
        flash("Sélectionnez un développeur à affecter.", "error")
        return redirect(url_for("projets.detail", projet_id=projet.id))

    developpeur = db.session.get(User, int(developpeur_id))
    if developpeur is None or developpeur.role != Role.DEVELOPPEUR:
        flash("Seuls les utilisateurs ayant le rôle Développeur peuvent être affectés.", "error")
        return redirect(url_for("projets.detail", projet_id=projet.id))

    if any(membre.id == developpeur.id for membre in projet.equipe):
        flash(f"{developpeur.nom} est déjà affecté à ce projet.", "info")
        return redirect(url_for("projets.detail", projet_id=projet.id))

    projet.equipe.append(developpeur)
    db.session.add(
        AuditLog(
            demande_id=projet.demande_id,
            projet_id=projet.id,
            user_id=current_user.id,
            action=AuditAction.AFFECTATION_DEVELOPPEUR,
            commentaire=developpeur.nom,
        )
    )
    db.session.commit()
    flash(f"{developpeur.nom} a été affecté au projet {projet.reference}.", "success")
    return redirect(url_for("projets.detail", projet_id=projet.id))


@projets.route("/<int:projet_id>/equipe/<int:user_id>/retirer", methods=["POST"])
@login_required
@role_required(Role.ADMIN)
def retirer_developpeur(projet_id, user_id):
    projet = get_projet_visible_or_403(projet_id)
    developpeur = db.session.get(User, user_id)
    if developpeur is None or not any(membre.id == developpeur.id for membre in projet.equipe):
        flash("Ce développeur n'est pas affecté à ce projet.", "error")
        return redirect(url_for("projets.detail", projet_id=projet.id))

    taches_assignees = sum(1 for tache in projet.taches if tache.assigne_id == developpeur.id)
    if taches_assignees:
        flash(
            f"Impossible de retirer {developpeur.nom} : {taches_assignees} tâche(s) "
            "lui sont encore assignées.",
            "error",
        )
        return redirect(url_for("projets.detail", projet_id=projet.id))

    projet.equipe.remove(developpeur)
    db.session.add(
        AuditLog(
            demande_id=projet.demande_id,
            projet_id=projet.id,
            user_id=current_user.id,
            action=AuditAction.DESAFFECTATION_DEVELOPPEUR,
            commentaire=developpeur.nom,
        )
    )
    db.session.commit()
    flash(f"{developpeur.nom} a été retiré du projet {projet.reference}.", "success")
    return redirect(url_for("projets.detail", projet_id=projet.id))
