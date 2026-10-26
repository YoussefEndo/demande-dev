import re

import pytest

from app import create_app
from app.extensions import limiter
from config import ProductionConfig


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
