import os
import re

import pytest

os.environ["APP_CONFIG"] = "config.TestingConfig"

from app import create_app
from app.extensions import db
from app.models import (
    ChatConversation,
    DevelopmentRequest,
    Priority,
    RequestType,
    Role,
    Status,
    User,
)

PASSWORD = "MotDePasse123"


@pytest.fixture
def app(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "ENVIRONMENT": "testing",
            "SECRET_KEY": "cle-secrete-de-test",
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "LIVRABLES_DOSSIER": str(tmp_path / "livrables"),
        }
    )
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def csrf_token(client):
    def get(url):
        html = client.get(url).get_data(as_text=True)
        match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
        assert match, f"Jeton CSRF introuvable sur {url}"
        return match.group(1)

    return get


@pytest.fixture
def create_user(app):
    def factory(
        nom="Utilisateur Test",
        email="utilisateur@test.fr",
        username=None,
        password=PASSWORD,
        role=Role.DEMANDEUR,
        actif=True,
    ):
        with app.app_context():
            user = User(
                nom=nom,
                username=username or User.suggerer_username(email),
                email=email,
                role=role,
                actif=actif,
            )
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            return user.id

    return factory


@pytest.fixture
def create_demande(app):
    def factory(
        demandeur_id,
        titre="Demande de test",
        description="Description de test pour la demande.",
        statut=Status.BROUILLON,
        priorite=Priority.MOYENNE,
        type_demande=RequestType.EVOLUTION,
    ):
        with app.app_context():
            demande = DevelopmentRequest(
                demandeur_id=demandeur_id,
                titre=titre,
                description=description,
                statut=statut,
                priorite=priorite,
                type_demande=type_demande,
            )
            db.session.add(demande)
            db.session.flush()
            demande.set_reference()
            db.session.commit()
            return demande.id

    return factory


@pytest.fixture
def create_conversation(app):
    def factory(user_id, titre="Nouvelle conversation"):
        with app.app_context():
            conversation = ChatConversation(user_id=user_id, titre=titre)
            db.session.add(conversation)
            db.session.flush()
            db.session.commit()
            return conversation.id

    return factory


@pytest.fixture
def login(client, csrf_token):
    def do(identifiant, password=PASSWORD, url="/connexion", **extra):
        username = (
            User.suggerer_username(identifiant) if "@" in identifiant else identifiant
        )
        data = {
            "username": username,
            "password": password,
            "csrf_token": csrf_token(url),
        }
        data.update(extra)
        return client.post(url, data=data)

    return do
