from app.extensions import db
from app.models import Role, User
from tests.conftest import PASSWORD

INSCRIPTION = {
    "nom": "Jeanne Martin",
    "username": "jeanne",
    "email": "jeanne@test.fr",
    "password": PASSWORD,
    "confirm": PASSWORD,
}


def test_page_inscription_accessible(client):
    response = client.get("/inscription")
    assert response.status_code == 200
    assert "Créer un compte" in response.get_data(as_text=True)


def test_inscription_cree_un_demandeur_et_connecte(app, client, csrf_token):
    data = dict(INSCRIPTION, csrf_token=csrf_token("/inscription"))
    response = client.post("/inscription", data=data)
    assert response.status_code == 302
    assert response.headers["Location"] == "/"

    with app.app_context():
        user = User.get_by_email("jeanne@test.fr")
        assert user is not None
        assert user.role == Role.DEMANDEUR
        assert user.password_hash != PASSWORD
        assert user.check_password(PASSWORD)

    assert client.get("/").status_code == 200


def test_inscription_username_duplique_refuse(app, client, csrf_token, create_user):
    create_user(email="autre@test.fr", username="jeanne")
    data = dict(INSCRIPTION, csrf_token=csrf_token("/inscription"))
    response = client.post("/inscription", data=data)
    assert response.status_code == 200
    assert "déjà pris" in response.get_data(as_text=True)


def test_connexion_username_insensible_a_la_casse(client, csrf_token, create_user):
    create_user(email="jeanne@test.fr", username="jeanne")
    token = csrf_token("/connexion")
    response = client.post(
        "/connexion",
        data={"username": "JEANNE", "password": PASSWORD, "csrf_token": token},
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/"


def test_inscription_email_duplique_refuse(app, client, csrf_token, create_user):
    create_user(email="jeanne@test.fr", username="deja")
    data = dict(INSCRIPTION, csrf_token=csrf_token("/inscription"))
    response = client.post("/inscription", data=data)
    assert response.status_code == 200
    assert "existe déjà" in response.get_data(as_text=True)

    with app.app_context():
        count = db.session.execute(
            db.select(db.func.count()).select_from(User).filter_by(email="jeanne@test.fr")
        ).scalar()
        assert count == 1


def test_inscription_mot_de_passe_court_refuse(app, client, csrf_token):
    data = dict(INSCRIPTION, password="court", confirm="court", csrf_token=csrf_token("/inscription"))
    response = client.post("/inscription", data=data)
    assert response.status_code == 200
    assert "au moins 10 caractères" in response.get_data(as_text=True)
    with app.app_context():
        assert User.get_by_email("jeanne@test.fr") is None


def test_inscription_mot_de_passe_sans_chiffre_refuse(app, client, csrf_token):
    data = dict(
        INSCRIPTION,
        password="MotDePasseLong",
        confirm="MotDePasseLong",
        csrf_token=csrf_token("/inscription"),
    )
    response = client.post("/inscription", data=data)
    assert response.status_code == 200
    assert "au moins une lettre et un chiffre" in response.get_data(as_text=True)
    with app.app_context():
        assert User.get_by_email("jeanne@test.fr") is None


def test_inscription_confirmation_differente_refusee(app, client, csrf_token):
    data = dict(INSCRIPTION, confirm="AutreMotDePasse", csrf_token=csrf_token("/inscription"))
    response = client.post("/inscription", data=data)
    assert response.status_code == 200
    assert "ne correspondent pas" in response.get_data(as_text=True)
    with app.app_context():
        assert User.get_by_email("jeanne@test.fr") is None


def test_inscription_email_invalide_refuse(app, client, csrf_token):
    data = dict(INSCRIPTION, email="pas-un-email", csrf_token=csrf_token("/inscription"))
    response = client.post("/inscription", data=data)
    assert response.status_code == 200
    assert "Adresse email invalide" in response.get_data(as_text=True)
    with app.app_context():
        assert User.get_by_email("pas-un-email") is None


def test_connexion_valide(client, csrf_token, create_user):
    create_user(email="jeanne@test.fr")
    token = csrf_token("/connexion")
    response = client.post(
        "/connexion",
        data={"username": "jeanne", "password": PASSWORD, "csrf_token": token},
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    assert client.get("/").status_code == 200


def test_connexion_mauvais_mot_de_passe(create_user, login):
    create_user(email="jeanne@test.fr")
    response = login("jeanne@test.fr", password="MauvaisMotDePasse")
    assert response.status_code == 200
    assert "incorrect" in response.get_data(as_text=True)


def test_connexion_email_inconnu(login):
    response = login("inconnu@test.fr")
    assert response.status_code == 200
    assert "incorrect" in response.get_data(as_text=True)


def test_connexion_email_domaine_reserve(create_user, login):
    create_user(email="gerant@reseau.local")
    response = login("gerant@reseau.local")
    assert response.status_code == 302
    assert response.headers["Location"] == "/"


def test_deconnexion(client, csrf_token, create_user, login):
    create_user(email="jeanne@test.fr")
    login("jeanne@test.fr")
    token = csrf_token("/")
    response = client.post("/deconnexion", data={"csrf_token": token})
    assert response.status_code == 302
    assert response.headers["Location"] == "/connexion"
    assert client.get("/").status_code == 302


def test_csrf_manquant_refuse(client):
    response = client.post(
        "/connexion",
        data={"username": "jeanne", "password": PASSWORD},
    )
    assert response.status_code == 400


def test_redirection_next_valide(create_user, login):
    create_user(email="admin@test.fr", role=Role.ADMIN)
    response = login("admin@test.fr", url="/connexion?next=/administration/utilisateurs")
    assert response.status_code == 302
    assert response.headers["Location"] == "/administration/utilisateurs"


def test_redirection_next_externe_bloquee(create_user, login):
    create_user(email="jeanne@test.fr")
    response = login("jeanne@test.fr", url="/connexion?next=//evil.example.com")
    assert response.status_code == 302
    assert response.headers["Location"] == "/"
