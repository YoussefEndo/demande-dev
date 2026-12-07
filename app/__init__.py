import os

from flask import Flask, jsonify, redirect, request, url_for
from sqlalchemy import inspect
from werkzeug.middleware.proxy_fix import ProxyFix

from app.errors import register_error_handlers
from app.extensions import csrf, db, limiter, login_manager, migrate
from app.i18n import init_i18n
from app.journalisation import configurer_journalisation
from config import DEV_SECRET_KEY


def _valider_configuration_production(app):
    environnement = app.config.get("ENVIRONMENT")
    if environnement == "development":
        return
    secret = app.config.get("SECRET_KEY")
    if not secret or secret == DEV_SECRET_KEY:
        raise RuntimeError("SECRET_KEY doit être défini avec une valeur forte.")
    if environnement == "production":
        if app.config.get("DEBUG"):
            raise RuntimeError("DEBUG doit être désactivé en production.")
        if not app.config.get("SESSION_COOKIE_SECURE"):
            raise RuntimeError("SESSION_COOKIE_SECURE doit être activé en production.")
        if not app.config.get("REMEMBER_COOKIE_SECURE"):
            raise RuntimeError("REMEMBER_COOKIE_SECURE doit être activé en production.")
    if app.config.get("AD_AUTH_ENABLED"):
        from app.services.active_directory import ActiveDirectoryService

        ActiveDirectoryService(app.config).validate_configuration()
        ca_file = app.config.get("AD_CA_CERT_FILE")
        if ca_file and (
            not os.path.isfile(ca_file) or not os.access(ca_file, os.R_OK)
        ):
            raise RuntimeError(
                "AD_CA_CERT_FILE est introuvable ou illisible dans le conteneur : "
                f"{ca_file}"
            )
    return


def create_app(config_overrides=None):
    app = Flask(__name__)
    app.config.from_object(os.environ.get("APP_CONFIG", "config.DevelopmentConfig"))
    if config_overrides:
        app.config.update(config_overrides)
    _valider_configuration_production(app)
    if app.config.get("TRUST_PROXY"):
        app.wsgi_app = ProxyFix(
            app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1
        )

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    migrate.init_app(app, db)
    limiter.init_app(app)
    configurer_journalisation(app)

    @app.after_request
    def ajouter_entetes_securite(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
        )
        if app.config.get("ENVIRONMENT") == "production":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; font-src 'self' data:;",
        )
        return response

    login_manager.login_view = "auth.login"
    login_manager.login_message = "Connectez-vous pour accéder à cette page."
    login_manager.login_message_category = "info"

    @login_manager.unauthorized_handler
    def unauthorized():
        if "application/json" in request.headers.get("Accept", ""):
            return jsonify(erreur="authentification_requise"), 401
        return redirect(url_for("auth.login", next=request.full_path))

    @app.before_request
    def revalider_session_active_directory():
        from app.auth import revalider_session_ad

        return revalider_session_ad()

    from flask_login import current_user

    from app.auth import auth
    from app.cli import register_cli
    from app.demandes import demandes
    from app.livrables import livrables
    from app.models import (
        Notification,
        User,
        creer_index_recherche,
        initialiser_parametres,
        migrer_username,
        migrer_utilisateurs,
    )
    from app.notifications import notifications
    from app.projets import projets
    from app.recherche import recherche
    from app.responsable import responsable
    from app.routes import main
    from app.services.parametres import limite_taille_fichiers, obtenir_parametres
    from app.taches import taches

    app.register_blueprint(auth)
    app.register_blueprint(demandes)
    app.register_blueprint(livrables)
    app.register_blueprint(notifications)
    app.register_blueprint(projets)
    app.register_blueprint(recherche)
    app.register_blueprint(responsable)
    app.register_blueprint(taches)
    app.register_blueprint(main)
    init_i18n(app)
    register_cli(app)
    register_error_handlers(app)

    @app.context_processor
    def injecter_contexte_global():
        parametres = obtenir_parametres()
        return {
            "notifications_non_lues": Notification.non_lues_pour(current_user),
            "parametres_app": parametres,
            "limite_taille_fichiers": limite_taille_fichiers(parametres),
        }

    @login_manager.user_loader
    def load_user(user_id):
        user = db.session.get(User, int(user_id))
        if user is None or not user.actif:
            return None
        return user

    with app.app_context():
        if app.config.get("AUTO_CREATE_SCHEMA"):
            db.create_all()
        if app.config.get("INITIALISER_DONNEES", True) and inspect(db.engine).has_table("users"):
            migrer_username()
            migrer_utilisateurs()
            initialiser_parametres()
            creer_index_recherche()

    return app
