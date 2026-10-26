from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.demandes import can_view, get_demande_or_404
from app.extensions import db
from app.models import (
    AuditAction,
    AuditLog,
    DevelopmentRequest,
    Priority,
    Role,
    Status,
    transition_autorisee,
)
from app.permissions import role_required

responsable = Blueprint("responsable", __name__, url_prefix="/responsable")

ESPACE_ROLES = (Role.RESPONSABLE_IT, Role.ADMIN)
ANALYSE_ROLES = (Role.RESPONSABLE_IT,)


def get_demande_analysable(demande_id):
    demande = get_demande_or_404(demande_id)
    if not can_view(demande, current_user):
        abort(403)
    return demande


def redirection_detail(demande):
    return redirect(url_for("demandes.detail", demande_id=demande.id))


def transition_bloquee(demande, cible):
    if transition_autorisee(demande.statut, cible):
        return False
    flash(
        f"Transition impossible : la demande {demande.reference} est au statut "
        f"{demande.status_label}.",
        "error",
    )
    return True


def appliquer_transition(demande, nouveau_statut, action, commentaire=None, message_succes=None):
    ancien = demande.statut
    if not transition_autorisee(ancien, nouveau_statut):
        flash(
            f"Transition impossible : la demande {demande.reference} est au statut "
            f"{demande.status_label}.",
            "error",
        )
        return False
    demande.statut = nouveau_statut
    if nouveau_statut == Status.SOUMISE:
        demande.submitted_at = datetime.now()
    db.session.add(
        AuditLog(
            demande_id=demande.id,
            user_id=current_user.id,
            action=action,
            ancien_statut=ancien,
            nouveau_statut=nouveau_statut,
            commentaire=commentaire,
        )
    )
    db.session.commit()
    if message_succes:
        flash(message_succes, "success")
    return True


@responsable.route("")
@login_required
@role_required(*ESPACE_ROLES)
def liste():
    filtre_statut = request.args.get("statut", "")
    query = DevelopmentRequest.visible_for(current_user).where(
        DevelopmentRequest.statut != Status.BROUILLON
    )
    if filtre_statut in Status.ALL and filtre_statut != Status.BROUILLON:
        query = query.where(DevelopmentRequest.statut == filtre_statut)

    resultats = (
        db.session.execute(
            query.order_by(DevelopmentRequest.created_at.desc(), DevelopmentRequest.id.desc())
        )
        .scalars()
        .all()
    )

    statut_choices = [
        (value, label) for value, label in Status.choices() if value != Status.BROUILLON
    ]

    return render_template(
        "responsable/liste.html",
        demandes=resultats,
        filtre_statut=filtre_statut,
        statut_choices=statut_choices,
        status_variants=Status.BADGE_VARIANTS,
        priority_variants=Priority.BADGE_VARIANTS,
    )


@responsable.route("/demandes/<int:demande_id>/analyse", methods=["POST"])
@login_required
@role_required(*ANALYSE_ROLES)
def prendre_en_analyse(demande_id):
    demande = get_demande_analysable(demande_id)
    appliquer_transition(
        demande,
        Status.EN_ANALYSE,
        AuditAction.PRISE_EN_ANALYSE,
        message_succes=f"La demande {demande.reference} est passée en analyse.",
    )
    return redirection_detail(demande)


@responsable.route("/demandes/<int:demande_id>/clarification", methods=["POST"])
@login_required
@role_required(*ANALYSE_ROLES)
def demander_clarification(demande_id):
    demande = get_demande_analysable(demande_id)
    message = (request.form.get("message") or "").strip()
    if not message:
        flash("Précisez les éléments manquants à clarifier par le demandeur.", "error")
        return redirection_detail(demande)
    appliquer_transition(
        demande,
        Status.A_CLARIFIER,
        AuditAction.CLARIFICATION,
        commentaire=message,
        message_succes=f"Une clarification a été demandée au demandeur pour {demande.reference}.",
    )
    return redirection_detail(demande)


@responsable.route("/demandes/<int:demande_id>/approbation", methods=["POST"])
@login_required
@role_required(*ANALYSE_ROLES)
def approuver(demande_id):
    demande = get_demande_analysable(demande_id)
    if transition_bloquee(demande, Status.APPROUVEE):
        return redirection_detail(demande)

    manques = demande.manques_approbation
    if manques:
        flash(
            "Approbation impossible, il manque : " + " ; ".join(manques) + ".",
            "error",
        )
        return redirection_detail(demande)

    appliquer_transition(
        demande,
        Status.APPROUVEE,
        AuditAction.APPROBATION,
        message_succes=f"La demande {demande.reference} a été approuvée.",
    )
    return redirection_detail(demande)


@responsable.route("/demandes/<int:demande_id>/refus", methods=["POST"])
@login_required
@role_required(*ANALYSE_ROLES)
def refuser(demande_id):
    demande = get_demande_analysable(demande_id)
    if transition_bloquee(demande, Status.REFUSEE):
        return redirection_detail(demande)

    justification = (request.form.get("justification") or "").strip()
    if not justification:
        flash("La justification est obligatoire pour refuser une demande.", "error")
        return redirection_detail(demande)

    appliquer_transition(
        demande,
        Status.REFUSEE,
        AuditAction.REFUS,
        commentaire=justification,
        message_succes=f"La demande {demande.reference} a été refusée.",
    )
    return redirection_detail(demande)


@responsable.route("/demandes/<int:demande_id>/commentaire", methods=["POST"])
@login_required
@role_required(*ESPACE_ROLES)
def commentaire_interne(demande_id):
    demande = get_demande_analysable(demande_id)
    contenu = (request.form.get("commentaire") or "").strip()
    if not contenu:
        flash("Le commentaire interne ne peut pas être vide.", "error")
        return redirection_detail(demande)
    db.session.add(
        AuditLog(
            demande_id=demande.id,
            user_id=current_user.id,
            action=AuditAction.COMMENTAIRE_INTERNE,
            commentaire=contenu,
        )
    )
    db.session.commit()
    flash("Commentaire interne ajouté.", "success")
    return redirection_detail(demande)
