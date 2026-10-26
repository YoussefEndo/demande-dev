import click

from app.extensions import db
from app.models import Role, User

DEMO_ACCOUNTS = (
    ("admin", "admin", "Alice Admin", Role.ADMIN, "admin@demande-dev.local"),
    (
        "responsable",
        "responsable",
        "Rémi Responsable",
        Role.RESPONSABLE_IT,
        "responsable@demande-dev.local",
    ),
    ("dev", "dev", "Karl Dev", Role.DEVELOPPEUR, "dev1@demande-dev.local"),
    ("demandeur", "demandeur", "Diane Demandeur", Role.DEMANDEUR, "demandeur@demande-dev.local"),
)


def register_cli(app):
    @app.cli.command("create-user")
    @click.option("--nom", required=True, help="Nom complet de l'utilisateur.")
    @click.option("--username", required=True, help="Nom d'utilisateur (identifiant de connexion).")
    @click.option("--email", required=True, help="Adresse email de l'utilisateur.")
    @click.option("--password", required=True, help="Mot de passe (10 caractères minimum).")
    @click.option(
        "--role",
        type=click.Choice(Role.CHOICES),
        default=Role.DEMANDEUR,
        show_default=True,
        help="Rôle attribué à l'utilisateur.",
    )
    def create_user(nom, username, email, password, role):
        """Crée un utilisateur avec le rôle choisi."""
        username = User.normaliser_username(username)
        email = email.strip().lower()
        if User.get_by_username(username):
            raise click.ClickException(
                f"Un utilisateur existe déjà avec le nom d'utilisateur {username}."
            )
        if User.get_by_email(email):
            raise click.ClickException(f"Un utilisateur existe déjà avec l'email {email}.")
        if len(password) < 10:
            raise click.ClickException("Le mot de passe doit contenir au moins 10 caractères.")
        if not any(caractere.isalpha() for caractere in password) or not any(
            caractere.isdigit() for caractere in password
        ):
            raise click.ClickException(
                "Le mot de passe doit contenir au moins une lettre et un chiffre."
            )
        user = User(
            nom=nom.strip(), username=username, email=email, role=role, actif=True
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(
            f"Utilisateur créé : {user.nom} @{user.username} <{user.email}> ({user.role})"
        )

    @app.cli.command("seed-demo")
    def seed_demo():
        """Crée ou réinitialise les comptes de démonstration (un par rôle)."""
        for username, password, nom, role, email in DEMO_ACCOUNTS:
            user = User.get_by_username(username) or User.get_by_email(email)
            if user is None:
                user = User(nom=nom, username=username, email=email, role=role)
                db.session.add(user)
            else:
                user.nom = nom
                user.username = username
                user.email = email
                user.role = role
                user.actif = True
            user.set_password(password)
            click.echo(f"Compte prêt : {username} / {password} ({Role.LABELS[role]})")
        db.session.commit()

    @app.cli.command("sauvegarde")
    @click.option(
        "--dossier",
        type=click.Path(file_okay=False, path_type=str),
        default=None,
        help="Dossier de destination (par défaut : BACKUP_DIR).",
    )
    @click.option(
        "--garder",
        type=int,
        default=None,
        help="Nombre de sauvegardes à conserver (par défaut : BACKUP_KEEP).",
    )
    def sauvegarde(dossier, garder):
        """Crée une archive ZIP de la base SQLite et des livrables."""
        from app.services.backup import SauvegardeImpossible, creer_sauvegarde

        try:
            archive = creer_sauvegarde(destination=dossier, keep=garder)
        except SauvegardeImpossible as erreur:
            raise click.ClickException(str(erreur)) from erreur
        click.echo(f"Sauvegarde créée : {archive}")

    @app.cli.command("digest-notifications")
    @click.option(
        "--envoyer",
        is_flag=True,
        help="Envoyer réellement les emails (sinon simple aperçu).",
    )
    def digest_notifications(envoyer):
        """Prépare ou envoie un résumé des notifications non lues."""
        from flask import current_app

        from app.models import Notification
        from app.services.email import (
            EmailEnvoiImpossible,
            EmailNonConfigure,
            email_configure,
            envoyer_email,
        )

        if envoyer and not email_configure():
            raise click.ClickException(
                "Configurez SMTP_HOST, SMTP_FROM et les identifiants SMTP avant l'envoi."
            )

        utilisateurs = (
            db.session.execute(
                db.select(User)
                .join(Notification, Notification.user_id == User.id)
                .where(Notification.lu.is_(False), User.actif.is_(True))
                .group_by(User.id)
                .order_by(User.nom)
            )
            .scalars()
            .all()
        )
        if not utilisateurs:
            click.echo("Aucune notification non lue.")
            return

        base_url = current_app.config["APP_BASE_URL"]
        for utilisateur in utilisateurs:
            notifications = (
                db.session.execute(
                    db.select(Notification)
                    .where(
                        Notification.user_id == utilisateur.id,
                        Notification.lu.is_(False),
                    )
                    .order_by(Notification.created_at.desc())
                )
                .scalars()
                .all()
            )
            lignes = []
            for notification in notifications:
                lignes.append(f"- {notification.message}")
                if notification.lien:
                    lignes.append(f"  {base_url}{notification.lien}")
            corps = (
                f"Bonjour {utilisateur.nom},\n\n"
                f"Vous avez {len(notifications)} notification(s) non lue(s) :\n\n"
                + "\n".join(lignes)
                + f"\n\nConsultez votre espace : {base_url}/notifications\n"
            )
            click.echo(f"{utilisateur.nom} <{utilisateur.email}> : {len(notifications)} non lue(s)")
            if not envoyer:
                click.echo(corps)
            if envoyer:
                try:
                    envoyer_email(
                        utilisateur.email,
                        f"{len(notifications)} notification(s) en attente",
                        corps,
                    )
                except (EmailNonConfigure, EmailEnvoiImpossible) as erreur:
                    raise click.ClickException(str(erreur)) from erreur
