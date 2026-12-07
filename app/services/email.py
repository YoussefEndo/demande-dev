import smtplib
from email.message import EmailMessage

from flask import current_app


class EmailNonConfigure(Exception):
    pass


class EmailEnvoiImpossible(Exception):
    pass


def email_configure():
    return bool(current_app.config.get("SMTP_HOST"))


def envoyer_email(destinataire, sujet, corps):
    if not email_configure():
        raise EmailNonConfigure("Le serveur SMTP n'est pas configuré.")
    if current_app.config.get("SMTP_USER") and not current_app.config.get("SMTP_USE_TLS"):
        raise EmailNonConfigure(
            "SMTP_USE_TLS est requis lorsque SMTP_USER est configuré."
        )

    message = EmailMessage()
    message["From"] = current_app.config["SMTP_FROM"]
    message["To"] = destinataire
    message["Subject"] = sujet
    message.set_content(corps)

    try:
        with smtplib.SMTP(
            current_app.config["SMTP_HOST"],
            current_app.config["SMTP_PORT"],
            timeout=15,
        ) as client:
            if current_app.config.get("SMTP_USE_TLS"):
                client.starttls()
            if current_app.config.get("SMTP_USER"):
                client.login(
                    current_app.config["SMTP_USER"],
                    current_app.config["SMTP_PASSWORD"],
                )
            client.send_message(message)
    except (OSError, smtplib.SMTPException) as erreur:
        raise EmailEnvoiImpossible(f"Envoi de l'email impossible : {erreur}") from erreur
