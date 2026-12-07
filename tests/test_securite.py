import re
from datetime import timedelta

import pytest

from app import create_app
from app.extensions import db, limiter
from app.models import Role, User
from config import ProductionConfig, _env_duree


def test_entetes_de_securite_presents(client):
    response = client.get("/connexion")
    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_production_refuse_le_secret_de_developpement():
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(
            {
                "ENVIRONMENT": "production",
                "SECRET_KEY": "dev-secret-key-a-changer",
                "SQLALCHEMY_DATABASE_URI": "sqlite://",
                "AUTO_CREATE_SCHEMA": False,
            }
        )


def test_configuration_production_est_durcie():
    assert ProductionConfig.DEBUG is False
    assert ProductionConfig.AUTO_CREATE_SCHEMA is False
    assert ProductionConfig.SESSION_COOKIE_SECURE is True
    assert ProductionConfig.REMEMBER_COOKIE_SECURE is True
    assert ProductionConfig.RATELIMIT_ENABLED is True
    assert ProductionConfig.LOCAL_AUTH_ENABLED is False


def test_duree_de_session_accepte_les_unites(monkeypatch):
    monkeypatch.setenv("SESSION_LIFETIME", "30m")
    assert _env_duree("SESSION_LIFETIME", "8h") == timedelta(minutes=30)
    monkeypatch.setenv("SESSION_LIFETIME", "900")
    assert _env_duree("SESSION_LIFETIME", "8h") == timedelta(minutes=15)
    monkeypatch.setenv("SESSION_LIFETIME", "invalid")
    with pytest.raises(ValueError, match="SESSION_LIFETIME"):
        _env_duree("SESSION_LIFETIME", "8h")


def test_production_active_les_cookies_securises(tmp_path):
    application = create_app(
        {
            "ENVIRONMENT": "production",
            "DEBUG": False,
            "SECRET_KEY": "une-cle-de-production-suffisamment-longue",
            "SESSION_COOKIE_SECURE": True,
            "REMEMBER_COOKIE_SECURE": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "LIVRABLES_DOSSIER": str(tmp_path / "livrables"),
            "AUTO_CREATE_SCHEMA": True,
            "RATELIMIT_ENABLED": False,
        }
    )
    assert application.config["SESSION_COOKIE_SECURE"] is True
    assert application.config["REMEMBER_COOKIE_SECURE"] is True
    assert application.config["DEBUG"] is False


def test_connexion_locale_refusee_quand_desactivee(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "cle-secrete-de-test",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "LIVRABLES_DOSSIER": str(tmp_path / "livrables"),
            "AD_AUTH_ENABLED": False,
            "LOCAL_AUTH_ENABLED": False,
            "WTF_CSRF_ENABLED": False,
            "RATELIMIT_ENABLED": False,
        }
    )
    with application.app_context():
        utilisateur = User(
            nom="Utilisateur Local",
            username="utilisateur.local",
            email="local@test.fr",
            role=Role.DEMANDEUR,
        )
        utilisateur.set_password("MotDePasse123")
        db.session.add(utilisateur)
        db.session.commit()

    client = application.test_client()
    page = client.get("/connexion")
    assert page.status_code == 503
    assert "authentification locale est désactivée" in page.get_data(as_text=True)

    response = client.post(
        "/connexion",
        data={"username": "utilisateur.local", "password": "MotDePasse123"},
    )
    assert response.status_code == 503
    with client.session_transaction() as session:
        assert "_user_id" not in session


def test_connexion_limitee_par_adresse(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "cle-secrete-de-test",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "LIVRABLES_DOSSIER": str(tmp_path / "livrables"),
            "RATELIMIT_ENABLED": True,
            "RATELIMIT_STORAGE_URI": "memory://",
            "LOGIN_RATE_LIMIT": "2 per minute",
        }
    )
    with application.app_context():
        limiter.reset()
    client = application.test_client()

    for _ in range(2):
        html = client.get("/connexion").get_data(as_text=True)
        token = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html).group(1)
        response = client.post(
            "/connexion",
            data={"username": "inconnu", "password": "MauvaisMotDePasse123", "csrf_token": token},
        )
        assert response.status_code == 200

    html = client.get("/connexion").get_data(as_text=True)
    token = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html).group(1)
    response = client.post(
        "/connexion",
        data={"username": "inconnu", "password": "MauvaisMotDePasse123", "csrf_token": token},
    )
    assert response.status_code == 429
    assert "Trop de tentatives" in response.get_data(as_text=True)
