import pytest

from app.models import Role
from tests.conftest import PASSWORD

ADMIN_URL = "/administration/utilisateurs"


def test_dashboard_redirige_anonyme_vers_connexion(client):
    response = client.get("/")
    assert response.status_code == 302
    assert "/connexion" in response.headers["Location"]


def test_admin_redirige_anonyme_vers_connexion(client):
    response = client.get(ADMIN_URL)
    assert response.status_code == 302
    assert "/connexion" in response.headers["Location"]


@pytest.mark.parametrize("role", [Role.DEMANDEUR, Role.RESPONSABLE_IT, Role.DEVELOPPEUR])
def test_admin_refuse_aux_autres_roles(client, create_user, login, role):
    create_user(email="user@test.fr", password=PASSWORD, role=role)
    assert login("user@test.fr").status_code == 302
    response = client.get(ADMIN_URL)
    assert response.status_code == 403
    assert "Accès refusé" in response.get_data(as_text=True)


def test_admin_accessible_a_l_admin(client, create_user, login):
    create_user(nom="Alice Admin", email="admin@test.fr", password=PASSWORD, role=Role.ADMIN)
    assert login("admin@test.fr").status_code == 302
    response = client.get(ADMIN_URL)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Alice Admin" in html
    assert "admin@test.fr" in html
    assert "Administrateur" in html


def test_admin_voit_tous_les_utilisateurs(client, create_user, login):
    create_user(nom="Alice Admin", email="admin@test.fr", password=PASSWORD, role=Role.ADMIN)
    create_user(nom="Bob Dev", email="bob@test.fr", password=PASSWORD, role=Role.DEVELOPPEUR)
    create_user(nom="Dora Demandeuse", email="dora@test.fr", password=PASSWORD, role=Role.DEMANDEUR)
    assert login("admin@test.fr").status_code == 302

    html = client.get(ADMIN_URL).get_data(as_text=True)
    for email in ("admin@test.fr", "bob@test.fr", "dora@test.fr"):
        assert email in html
