from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import AuditAction, AuditLog, Notification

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
    resultats = (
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
    return render_template("notifications/liste.html", notifications=resultats)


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
