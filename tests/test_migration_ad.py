from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import inspect

from app import create_app
from app.extensions import db
from app.models import Role, User


def test_migration_active_directory(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "ENVIRONMENT": "testing",
            "SECRET_KEY": "cle-secrete-de-test-migration",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'migration.db'}",
            "AUTO_CREATE_SCHEMA": False,
            "INITIALISER_DONNEES": False,
            "AD_AUTH_ENABLED": False,
            "LOCAL_AUTH_ENABLED": True,
            "RATELIMIT_ENABLED": False,
        }
    )
    configuration = AlembicConfig("migrations/alembic.ini")
    configuration.set_main_option("script_location", "migrations")

    with application.app_context():
        command.upgrade(configuration, "head")
        inspecteur = inspect(db.engine)
        colonnes = {colonne["name"] for colonne in inspecteur.get_columns("users")}
        index = {element["name"]: element for element in inspecteur.get_indexes("users")}

    assert {
        "auth_source",
        "ad_dn",
        "ad_sam_account_name",
        "ad_object_sid",
        "ad_last_synced_at",
    } <= colonnes
    assert "ix_users_auth_source" in index
    assert index["ix_users_ad_dn"]["unique"]
    assert index["ix_users_ad_sam_account_name"]["unique"]


def test_migration_fusionne_les_comptes_responsable_it(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "ENVIRONMENT": "testing",
            "SECRET_KEY": "cle-secrete-de-test-migration",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'roles.db'}",
            "AUTO_CREATE_SCHEMA": False,
            "INITIALISER_DONNEES": False,
            "AD_AUTH_ENABLED": False,
            "LOCAL_AUTH_ENABLED": True,
            "RATELIMIT_ENABLED": False,
        }
    )
    configuration = AlembicConfig("migrations/alembic.ini")
    configuration.set_main_option("script_location", "migrations")

    with application.app_context():
        command.upgrade(configuration, "e2629055360a")
        utilisateur = User(
            nom="Responsable historique",
            username="responsable.historique",
            email="responsable.historique@test.fr",
            password_hash="!",
            role="RESPONSABLE_IT",
        )
        db.session.add(utilisateur)
        db.session.commit()
        utilisateur_id = utilisateur.id
        db.session.remove()

        command.upgrade(configuration, "head")
        db.session.remove()
        db.session.expire_all()
        assert db.session.get(User, utilisateur_id).role == Role.ADMIN
