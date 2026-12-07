from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import AuditAction, AuditLog, Notification, Role

notifications = Blueprint("notifications", __name__, url_prefix="/notifications")


def get_notification_or_404(notification_id):
    notification = db.session.get(Notification, notification_id)
    if notification is None or notification.user_id != current_user.id:
        abort(404)
    return notification


def auditer_lecture(notification):
    if notification.projet is None:
        return
    db.session.add(
        AuditLog(
            demande_id=notification.projet.demande_id,
            projet_id=notification.projet.id,
            user_id=current_user.id,
            action=AuditAction.NOTIFICATION_LUE,
            commentaire=f"Pour {current_user.nom} : {notification.message[:400]}",
        )
    )


@notifications.route("")
@login_required
def liste():
    toutes = (
        db.session.execute(
            db.select(Notification)
            .where(Notification.user_id == current_user.id)
            .order_by(
                Notification.lu.asc(),
                Notification.created_at.desc(),
                Notification.id.desc(),
            )
        )
        .scalars()
        .all()
    )
    total_notifications = len(toutes)
    total_non_lues = sum(1 for notification in toutes if not notification.lu)

    filtre = request.args.get("filtre", "")
    if filtre not in ("non_lues", "lues"):
        filtre = ""
    if filtre == "non_lues":
        resultats = [notification for notification in toutes if not notification.lu]
    elif filtre == "lues":
        resultats = [notification for notification in toutes if notification.lu]
    else:
        resultats = toutes

    modele = (
        "notifications/liste_demandeur.html"
        if current_user.role == Role.DEMANDEUR
        else "notifications/liste.html"
    )
    return render_template(
        modele,
        notifications=resultats,
        total_notifications=total_notifications,
        total_non_lues=total_non_lues,
        filtre=filtre,
    )


@notifications.route("/<int:notification_id>/ouvrir")
@login_required
def ouvrir(notification_id):
    notification = get_notification_or_404(notification_id)
    if not notification.lu:
        notification.lu = True
        auditer_lecture(notification)
        db.session.commit()

    lien = notification.lien or ""
    if lien.startswith("/") and not lien.startswith("//"):
        return redirect(lien)
    return redirect(url_for("notifications.liste"))


@notifications.route("/<int:notification_id>/lire", methods=["POST"])
@login_required
def lire(notification_id):
    notification = get_notification_or_404(notification_id)
    if not notification.lu:
        notification.lu = True
        auditer_lecture(notification)
        db.session.commit()
    if request.form.get("rediriger") == "liste":
        return redirect(url_for("notifications.liste"))
    return redirect(url_for("projets.detail", projet_id=notification.projet_id) if notification.projet_id else url_for("notifications.liste"))


@notifications.route("/lire-tout", methods=["POST"])
@login_required
def lire_tout():
    resultats = (
        db.session.execute(
            db.select(Notification).where(
                Notification.user_id == current_user.id,
                Notification.lu.is_(False),
            )
        )
        .scalars()
        .all()
    )
    for notification in resultats:
        notification.lu = True
        auditer_lecture(notification)
    db.session.commit()
    flash("Toutes les notifications ont été marquées comme lues.", "success")
    return redirect(url_for("notifications.liste"))
