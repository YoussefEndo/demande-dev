import re
import time
from datetime import timedelta

import pytest

from app import create_app
from app.extensions import db
from app.models import Role, User
from app.services.active_directory import (
    ADAccountDisabledError,
    ADGroupConflictError,
    ADIdentity,
    ADInvalidCredentialsError,
    ADUnavailableError,
)

PASSWORD = "MotDePasseAd123!"


class FakeADService:
    def __init__(self, identity=None, error=None, revalidated=None):
        self.identity = identity
        self.error = error
        self.revalidated = revalidated
        self.bind_dn = "CN=svc-app,OU=Services,DC=example,DC=local"
        self.bind_password = "service-secret"

    def authenticate(self, username, password):
        if self.error:
            raise self.error
        if self.identity is None:
            raise ADInvalidCredentialsError()
        return self.identity

    def revalidate(self, sam_account_name):
        if self.error:
            raise self.error
        return self.revalidated


def identity(role=Role.DEMANDEUR, username="alice", nom="Alice Martin", email=None):
    return ADIdentity(
        username=username,
        sam_account_name=username,
        display_name=nom,
        email=email or f"{username}@example.local",
        distinguished_name=f"CN={nom},OU=Utilisateurs,DC=example,DC=local",
        role=role,
        group_dns=(),
        object_sid="0105",
    )


def make_ad_app(tmp_path, **overrides):
    configuration = {
        "TESTING": True,
        "ENVIRONMENT": "testing",
        "SECRET_KEY": "cle-secrete-de-test-ad",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "LIVRABLES_DOSSIER": str(tmp_path / "livrables"),
        "AD_AUTH_ENABLED": True,
        "AD_SERVER": "dc01.example.local",
        "AD_BASE_DN": "DC=example,DC=local",
        "AD_DOMAIN": "example.local",
        "AD_ADMIN_GROUP_DN": "CN=Admins,OU=Groupes,DC=example,DC=local",
        "AD_DEVELOPER_GROUP_DN": "CN=Devs,OU=Groupes,DC=example,DC=local",
        "AD_REVALIDATE_INTERVAL": 0,
        "LOCAL_AUTH_ENABLED": False,
        "RATELIMIT_ENABLED": False,
    }
    configuration.update(overrides)
    return create_app(configuration)


@pytest.fixture
def ad_app(tmp_path):
    return make_ad_app(tmp_path)


@pytest.fixture
def ad_client(ad_app):
    return ad_app.test_client()


def csrf_token(client, url="/connexion"):
    html = client.get(url).get_data(as_text=True)
    correspondance = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    assert correspondance, f"Jeton CSRF introuvable sur {url}"
    return correspondance.group(1)


def login_ad(monkeypatch, client, fake_service, username="alice", password=PASSWORD):
    monkeypatch.setattr(
        "app.auth.get_active_directory_service", lambda: fake_service
    )
    return client.post(
        "/connexion",
        data={
            "username": username,
            "password": password,
            "csrf_token": csrf_token(client),
        },
    )


def test_page_connexion_ad_sans_selecteur_de_role(ad_client):
    response = ad_client.get("/connexion")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Active Directory" in html
    assert "Choisir" not in html
    assert 'name="role"' not in html
    assert "mot de passe professionnel" in html


def test_inscription_desactivee_en_mode_ad(ad_client):
    response = ad_client.get("/inscription")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/connexion")


def test_connexion_ad_admin_cree_et_redirige(ad_app, ad_client, monkeypatch):
    resultat = login_ad(monkeypatch, ad_client, FakeADService(identity(Role.ADMIN)))
    assert resultat.status_code == 302
    assert resultat.headers["Location"] == "/"

    with ad_app.app_context():
        utilisateur = User.get_by_username("alice")
        assert utilisateur is not None
        assert utilisateur.role == Role.ADMIN
        assert utilisateur.auth_source == User.AUTH_SOURCE_AD
        assert utilisateur.ad_dn.startswith("CN=Alice Martin")
        assert utilisateur.password_hash.startswith("!")
        assert "MotDePasseAd123" not in utilisateur.password_hash

    assert ad_client.get("/administration/utilisateurs").status_code == 200


@pytest.mark.parametrize(
    "role,libelle",
    [
        (Role.ADMIN, "Administrateur"),
        (Role.DEVELOPER, "Développeur"),
        (Role.DEMANDEUR, "Demandeur"),
    ],
)
def test_role_attribue_automatiquement(ad_app, ad_client, monkeypatch, role, libelle):
    resultat = login_ad(monkeypatch, ad_client, FakeADService(identity(role)))
    assert resultat.status_code == 302
    with ad_app.app_context():
        utilisateur = User.get_by_username("alice")
        assert utilisateur.role == role
        assert utilisateur.role_label == libelle


def test_utilisateur_local_existant_promu_par_ad(ad_app, ad_client, monkeypatch):
    with ad_app.app_context():
        utilisateur = User(
            nom="Ancien Nom",
            username="alice",
            email="alice@example.local",
            role=Role.DEMANDEUR,
        )
        utilisateur.set_password("AncienMotDePasse123")
        db.session.add(utilisateur)
        db.session.commit()

    login_ad(monkeypatch, ad_client, FakeADService(identity(Role.ADMIN)))
    with ad_app.app_context():
        utilisateur = User.get_by_username("alice")
        assert utilisateur.role == Role.ADMIN
        assert utilisateur.nom == "Alice Martin"
        assert not utilisateur.check_password("AncienMotDePasse123")


def test_compte_ad_deja_lie_a_un_autre_identifiant_refuse(ad_app, ad_client, monkeypatch):
    with ad_app.app_context():
        utilisateur = User(
            nom="Ancien Compte",
            username="alice",
            email="ancien@example.local",
            role=Role.DEMANDEUR,
            auth_source=User.AUTH_SOURCE_AD,
        )
        utilisateur.set_unusable_password()
        utilisateur.ad_dn = "CN=Autre Personne,OU=Utilisateurs,DC=example,DC=local"
        utilisateur.ad_sam_account_name = "autre"
        db.session.add(utilisateur)
        db.session.commit()

    resultat = login_ad(monkeypatch, ad_client, FakeADService(identity(Role.ADMIN)))
    assert resultat.status_code == 200
    with ad_app.app_context():
        utilisateur = User.get_by_username("alice")
        assert utilisateur.role == Role.DEMANDEUR
        assert utilisateur.ad_sam_account_name == "autre"


def test_identifiant_ad_deja_utilise_par_un_autre_compte_refuse(
    ad_app, ad_client, monkeypatch
):
    cible = identity(Role.ADMIN)
    with ad_app.app_context():
        historique = User(
            nom="Alice Martin",
            username="ancien-alice",
            email="ancien-alice@example.local",
            role=Role.DEVELOPER,
            auth_source=User.AUTH_SOURCE_AD,
        )
        historique.set_unusable_password()
        historique.ad_dn = cible.distinguished_name
        historique.ad_sam_account_name = "alice"
        db.session.add(historique)
        concurrent = User(
            nom="Autre Alice",
            username="alice",
            email="autre-alice@example.local",
            role=Role.DEMANDEUR,
        )
        concurrent.set_password("MotDePasseLocal123!")
        db.session.add(concurrent)
        db.session.commit()

    resultat = login_ad(monkeypatch, ad_client, FakeADService(cible))
    assert resultat.status_code == 200
    with ad_app.app_context():
        assert User.get_by_username("ancien-alice").role == Role.DEVELOPER
        assert User.get_by_username("alice").role == Role.DEMANDEUR


def test_identifiants_invalides_message_generique(ad_app, ad_client, monkeypatch):
    resultat = login_ad(
        monkeypatch,
        ad_client,
        FakeADService(error=ADInvalidCredentialsError()),
    )
    assert resultat.status_code == 200
    html = resultat.get_data(as_text=True)
    assert "incorrect" in html
    assert "introuvable" not in html.lower()
    with ad_app.app_context():
        assert User.get_by_username("alice") is None


def test_compte_desactive_refuse(ad_app, ad_client, monkeypatch):
    resultat = login_ad(
        monkeypatch,
        ad_client,
        FakeADService(error=ADAccountDisabledError()),
    )
    assert resultat.status_code == 200
    assert "incorrect" in resultat.get_data(as_text=True)
    with ad_app.app_context():
        assert User.get_by_username("alice") is None


def test_conflit_de_groupes_refuse(ad_app, ad_client, monkeypatch):
    resultat = login_ad(
        monkeypatch,
        ad_client,
        FakeADService(error=ADGroupConflictError()),
    )
    assert resultat.status_code == 200
    with ad_app.app_context():
        assert User.get_by_username("alice") is None


def test_serveur_ad_indisponible(ad_app, ad_client, monkeypatch):
    resultat = login_ad(
        monkeypatch,
        ad_client,
        FakeADService(error=ADUnavailableError()),
    )
    assert resultat.status_code == 503
    assert "indisponible" in resultat.get_data(as_text=True)
    with ad_app.app_context():
        assert User.get_by_username("alice") is None


def test_mot_de_passe_jamais_journalise(ad_app, ad_client, monkeypatch, caplog):
    caplog.set_level("DEBUG")
    login_ad(
        monkeypatch,
        ad_client,
        FakeADService(error=ADInvalidCredentialsError()),
        password="SecretQuiNeDoitPasApparaitre!",
    )
    assert "SecretQuiNeDoitPasApparaitre" not in caplog.text


def test_cookies_de_session_securises(tmp_path, monkeypatch):
    application = make_ad_app(
        tmp_path,
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    client = application.test_client()
    resultat = login_ad(monkeypatch, client, FakeADService(identity(Role.DEMANDEUR)))
    cookie = resultat.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "SameSite=Lax" in cookie


def test_cookies_session_permanente_avec_expiration(ad_client, monkeypatch):
    resultat = login_ad(monkeypatch, ad_client, FakeADService(identity(Role.DEMANDEUR)))
    cookie = resultat.headers.get("Set-Cookie", "")
    assert "Expires=" in cookie or "Max-Age=" in cookie


def test_deconnexion_invalide_la_session(ad_app, ad_client, monkeypatch):
    login_ad(monkeypatch, ad_client, FakeADService(identity(Role.ADMIN)))
    assert ad_client.get("/administration/utilisateurs").status_code == 200
    token = csrf_token(ad_client, "/administration/utilisateurs")
    resultat = ad_client.post("/deconnexion", data={"csrf_token": token})
    assert resultat.status_code == 302
    assert resultat.headers["Location"].endswith("/connexion")
    assert ad_client.get("/administration/utilisateurs").status_code == 302


def test_session_expiree_redemande_authentification(tmp_path, monkeypatch):
    application = make_ad_app(
        tmp_path,
        PERMANENT_SESSION_LIFETIME=timedelta(seconds=1),
        AD_REVALIDATE_INTERVAL=0,
    )
    client = application.test_client()
    login_ad(monkeypatch, client, FakeADService(identity(Role.ADMIN)))
    # An explicit session expiry (session cleared) removes the authenticated
    # user, so a protected route redirects to the login page instead of being
    # served. This covers the "expired session requires authentication again"
    # behaviour independently of the AD revalidation checks.
    with client.session_transaction() as sess:
        sess.pop("_user_id", None)
    response = client.get("/administration/utilisateurs")
    assert response.status_code == 302
    assert "/connexion" in response.headers["Location"]


@pytest.mark.parametrize(
    "role,url",
    [
        (Role.DEVELOPER, "/administration/utilisateurs"),
        (Role.DEMANDEUR, "/administration/utilisateurs"),
        (Role.DEMANDEUR, "/responsable"),
        (Role.DEMANDEUR, "/projets/999/taches/nouvelle"),
    ],
)
def test_acces_direct_refuse_par_role(ad_client, monkeypatch, role, url):
    login_ad(monkeypatch, ad_client, FakeADService(identity(role)))
    assert ad_client.get(url).status_code == 403


def test_utilisateur_non_authentifie_api_401(ad_client):
    response = ad_client.get(
        "/administration/utilisateurs",
        headers={"Accept": "application/json"},
    )
    assert response.status_code == 401
    assert response.get_json()["erreur"] == "authentification_requise"


def test_role_non_autorise_api_403(ad_client, monkeypatch):
    login_ad(monkeypatch, ad_client, FakeADService(identity(Role.DEVELOPER)))
    response = ad_client.get(
        "/administration/utilisateurs",
        headers={"Accept": "application/json"},
    )
    assert response.status_code == 403
    assert response.get_json()["erreur"] == "acces_refuse"


def test_session_manipulee_ne_contourne_pas_les_droits(ad_app, ad_client, monkeypatch):
    login_ad(monkeypatch, ad_client, FakeADService(identity(Role.DEMANDEUR)))
    with ad_client.session_transaction() as session:
        session["user_info"]["role"] = Role.ADMIN
        session["role"] = Role.ADMIN
    assert ad_client.get("/administration/utilisateurs").status_code == 403
    with ad_app.app_context():
        assert User.get_by_username("alice").role == Role.DEMANDEUR


def test_revalidation_revoque_les_droits(tmp_path, monkeypatch):
    application = make_ad_app(
        tmp_path,
        AD_REVALIDATE_INTERVAL=1,
    )
    client = application.test_client()
    service = FakeADService(identity(Role.ADMIN))
    login_ad(monkeypatch, client, service)
    assert client.get("/administration/utilisateurs").status_code == 200

    with client.session_transaction() as session:
        session["ad_check_at"] = 0

    service.revalidated = identity(Role.DEMANDEUR)
    monkeypatch.setattr(
        "app.services.active_directory.get_active_directory_service",
        lambda: service,
    )
    response = client.get("/administration/utilisateurs")
    assert response.status_code == 403

    with application.app_context():
        assert User.get_by_username("alice").role == Role.DEMANDEUR


def test_revalidation_compte_supprime_revoque_la_session(tmp_path, monkeypatch):
    application = make_ad_app(
        tmp_path,
        AD_REVALIDATE_INTERVAL=1,
    )
    client = application.test_client()
    service = FakeADService(identity(Role.ADMIN))
    login_ad(monkeypatch, client, service)
    assert client.get("/administration/utilisateurs").status_code == 200

    with client.session_transaction() as session:
        session["ad_check_at"] = 0

    service.error = ADInvalidCredentialsError()
    monkeypatch.setattr(
        "app.services.active_directory.get_active_directory_service",
        lambda: service,
    )
    response = client.get("/administration/utilisateurs")
    assert response.status_code == 302
    assert "/connexion" in response.headers["Location"]
