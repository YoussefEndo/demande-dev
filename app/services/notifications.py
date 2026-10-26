from app.extensions import db
from app.models import AuditAction, AuditLog, Notification


def notifier(destinataire, message, lien=None, projet=None, acteur=None):
    if destinataire is None:
        return None
    if acteur is not None and acteur.id == destinataire.id:
        return None

    notification = Notification(
        user_id=destinataire.id,
        projet_id=projet.id if projet is not None else None,
        message=message[:255],
        lien=lien,
    )
    db.session.add(notification)

    if projet is not None:
        db.session.add(
            AuditLog(
                demande_id=projet.demande_id,
                projet_id=projet.id,
                user_id=acteur.id if acteur is not None else destinataire.id,
                action=AuditAction.NOTIFICATION_CREEE,
                commentaire=f"Pour {destinataire.nom} : {message[:400]}",
            )
        )
    return notification


def destinataires_tache(tache):
    destinataires = []
    if tache.assigne is not None:
        destinataires.append(tache.assigne)
    responsable = tache.projet.responsable
    if responsable is not None and responsable not in destinataires:
        destinataires.append(responsable)
    return destinataires


def notifier_tache(tache, message, acteur=None, inclure_demandeur=False):
    destinataires = destinataires_tache(tache)
    if inclure_demandeur:
        demandeur = tache.projet.demande.demandeur
        if demandeur is not None and demandeur not in destinataires:
            destinataires.append(demandeur)

    lien = f"/projets/{tache.projet_id}#tache-{tache.id}"
    for destinataire in destinataires:
        notifier(destinataire, message, lien=lien, projet=tache.projet, acteur=acteur)
