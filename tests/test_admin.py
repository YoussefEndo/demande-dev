import re

import pytest

from app.extensions import db
from app.models import (
    AdminAuditAction,
    AdminAuditLog,
    ParametreApplication,
    Role,
    User,
)
from app.services.parametres import limite_taille_fichiers
from tests.conftest import PASSWORD

ADMIN_URL = "/administration/utilisateurs"
NOUVEAU_URL = f"{ADMIN_URL}/nouveau"
PARAMETRES_URL = "/administration/parametres"
AUDIT_URL = "/administration/audit"
NOUVEAU_MOT_DE_PASSE = "NouveauMotDePasse456"


def _derniere_entree_audit():
    return db.session.execute(
        db.select(AdminAuditLog).order_by(AdminAuditLog.id.desc())
    ).scalars().first()


def _donnees_creation(**extra):
    donnees = {
        "nom": "Jean Nouveau",
        "username": "jean.nouveau",
        "email": "jean.nouveau@test.fr",
        "role": Role.DEVELOPPEUR,
        "password": NOUVEAU_MOT_DE_PASSE,
        "confirm": NOUVEAU_MOT_DE_PASSE,
        "actif": "y",
    }
    donnees.update(extra)
    return donnees


def _connecter_admin(create_user, login, email="admin@test.fr"):
    admin_id = create_user(
        nom="Alice Admin", email=email, role=Role.ADMIN
    )
    assert login(email).status_code == 302
    return admin_id


@pytest.mark.parametrize("url", [NOUVEAU_URL, PARAMETRES_URL, AUDIT_URL])
@pytest.mark.parametrize("role", [Role.DEMANDEUR, Role.DEVELOPPEUR])
def test_routes_admin_refusees_aux_autres_roles(client, create_user, login, url, role):
    create_user(email="user@test.fr", role=role)
    assert login("user@test.fr").status_code == 302
    assert client.get(url).status_code == 403


def test_role_choices_ne_contiennent_que_les_trois_roles_actifs():
    assert Role.CHOICES == (Role.DEMANDEUR, Role.DEVELOPPEUR, Role.ADMIN)


def test_creation_utilisateur_avec_mot_de_passe_hache_et_audit(
    app, client, csrf_token, create_user, login
):
    admin_id = _connecter_admin(create_user, login)
    token = csrf_token(NOUVEAU_URL)
    response = client.post(NOUVEAU_URL, data=dict(**_donnees_creation(), csrf_token=token))
    assert response.status_code == 302
    assert response.headers["Location"] == ADMIN_URL

    with app.app_context():
        utilisateur = User.get_by_email("jean.nouveau@test.fr")
        assert utilisateur is not None
        assert utilisateur.role == Role.DEVELOPPEUR
        assert utilisateur.actif is True
        assert utilisateur.password_hash != NOUVEAU_MOT_DE_PASSE
        assert utilisateur.check_password(NOUVEAU_MOT_DE_PASSE)

        entree = _derniere_entree_audit()
        assert entree.action == AdminAuditAction.UTILISATEUR_CREE
        assert entree.acteur_id == admin_id
        assert entree.cible_utilisateur_id == utilisateur.id
        assert NOUVEAU_MOT_DE_PASSE not in (entree.details or "")


def test_creation_utilisateur_email_duplique_refusee(
    app, client, csrf_token, create_user, login
):
    create_user(email="deja@test.fr")
    _connecter_admin(create_user, login)
    token = csrf_token(NOUVEAU_URL)
    response = client.post(
        NOUVEAU_URL,
        data=dict(**_donnees_creation(email="deja@test.fr"), csrf_token=token),
    )
    assert response.status_code == 200
    assert "existe déjà" in response.get_data(as_text=True)
    with app.app_context():
        assert User.get_by_email("deja@test.fr") is not None
        assert User.get_by_email("deja@test.fr").nom != "Jean Nouveau"


def test_creation_utilisateur_identifiant_duplique_refuse(
    app, client, csrf_token, create_user, login
):
    create_user(email="deja@test.fr", username="jean.nouveau")
    _connecter_admin(create_user, login)
    token = csrf_token(NOUVEAU_URL)
    response = client.post(NOUVEAU_URL, data=dict(**_donnees_creation(), csrf_token=token))
    assert response.status_code == 200
    assert "déjà pris" in response.get_data(as_text=True)
    with app.app_context():
        assert User.get_by_email("jean.nouveau@test.fr") is None


def test_creation_utilisateur_inactif_ne_peut_pas_se_connecter(
    client, csrf_token, create_user, login
):
    _connecter_admin(create_user, login)
    token = csrf_token(NOUVEAU_URL)
    donnees = _donnees_creation()
    donnees.pop("actif")
    assert client.post(NOUVEAU_URL, data=dict(**donnees, csrf_token=token)).status_code == 302

    client.post(
        "/deconnexion",
        data={"csrf_token": csrf_token(ADMIN_URL)},
    )
    response = login("jean.nouveau@test.fr", password=NOUVEAU_MOT_DE_PASSE)
    assert response.status_code == 200
    assert "désactivé" in response.get_data(as_text=True)
    assert client.get("/").status_code == 302


def test_compte_desactive_ne_peut_pas_se_connecter(client, create_user, login):
    create_user(email="bloque@test.fr", actif=False)
    response = login("bloque@test.fr")
    assert response.status_code == 200
    assert "désactivé" in response.get_data(as_text=True)
    assert client.get("/").status_code == 302


def test_connexion_enregistre_la_derniere_connexion(app, create_user, login):
    create_user(email="jeanne@test.fr")
    assert login("jeanne@test.fr").status_code == 302
    with app.app_context():
        utilisateur = User.get_by_email("jeanne@test.fr")
        assert utilisateur.derniere_connexion is not None


def test_modification_utilisateur_et_changement_de_role_audites(
    app, client, csrf_token, create_user, login
):
    _connecter_admin(create_user, login)
    utilisateur_id = create_user(
        nom="Ancien Nom", email="ancien@test.fr", role=Role.DEMANDEUR
    )
    url = f"{ADMIN_URL}/{utilisateur_id}/modifier"
    token = csrf_token(url)
    response = client.post(
        url,
        data={
            "nom": "Nouveau Nom",
            "email": "nouveau@test.fr",
            "role": Role.DEVELOPPEUR,
            "csrf_token": token,
        },
    )
    assert response.status_code == 302

    with app.app_context():
        utilisateur = db.session.get(User, utilisateur_id)
        assert utilisateur.nom == "Nouveau Nom"
        assert utilisateur.email == "nouveau@test.fr"
        assert utilisateur.role == Role.DEVELOPPEUR
        assert utilisateur.check_password(PASSWORD)

        actions = db.session.execute(
            db.select(AdminAuditLog.action).where(
                AdminAuditLog.cible_utilisateur_id == utilisateur_id
            )
        ).scalars().all()
        assert AdminAuditAction.UTILISATEUR_MODIFIE in actions
        assert AdminAuditAction.ROLE_MODIFIE in actions


def test_modification_refuse_email_deja_utilise(
    app, client, csrf_token, create_user, login
):
    _connecter_admin(create_user, login)
    create_user(nom="Autre", email="autre@test.fr")
    utilisateur_id = create_user(nom="Cible", email="cible@test.fr")
    url = f"{ADMIN_URL}/{utilisateur_id}/modifier"
    token = csrf_token(url)
    response = client.post(
        url,
        data={
            "nom": "Cible",
            "email": "autre@test.fr",
            "role": Role.DEMANDEUR,
            "csrf_token": token,
        },
    )
    assert response.status_code == 200
    assert "existe déjà" in response.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(User, utilisateur_id).email == "cible@test.fr"


def test_desactivation_et_reactivation_utilisateur_auditees(
    app, client, csrf_token, create_user, login
):
    _connecter_admin(create_user, login)
    utilisateur_id = create_user(email="cible@test.fr")
    token = csrf_token(ADMIN_URL)

    response = client.post(
        f"{ADMIN_URL}/{utilisateur_id}/statut", data={"csrf_token": token}
    )
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(User, utilisateur_id).actif is False
        assert _derniere_entree_audit().action == AdminAuditAction.UTILISATEUR_DESACTIVE

    response = client.post(
        f"{ADMIN_URL}/{utilisateur_id}/statut", data={"csrf_token": token}
    )
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(User, utilisateur_id).actif is True
        assert _derniere_entree_audit().action == AdminAuditAction.UTILISATEUR_ACTIVE


def test_desactivation_invalide_une_session_existante(
    app, client, csrf_token, create_user, login
):
    utilisateur_id = create_user(email="session@test.fr")
    autre_client = app.test_client()
    html = autre_client.get("/connexion").get_data(as_text=True)
    token = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html).group(1)
    assert autre_client.post(
        "/connexion",
        data={
            "username": "session",
            "password": PASSWORD,
            "csrf_token": token,
        },
    ).status_code == 302
    assert autre_client.get("/").status_code == 200

    _connecter_admin(create_user, login)
    client.post(
        f"{ADMIN_URL}/{utilisateur_id}/statut",
        data={"csrf_token": csrf_token(ADMIN_URL)},
    )
    assert autre_client.get("/").status_code == 302


def test_dernier_admin_actif_ne_peut_pas_etre_desactive(
    app, client, csrf_token, create_user, login
):
    admin_id = _connecter_admin(create_user, login)
    token = csrf_token(ADMIN_URL)
    response = client.post(
        f"{ADMIN_URL}/{admin_id}/statut", data={"csrf_token": token}
    )
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(User, admin_id).actif is True


def test_dernier_admin_actif_ne_peut_pas_etre_retrograde(
    app, client, csrf_token, create_user, login
):
    admin_id = _connecter_admin(create_user, login)
    url = f"{ADMIN_URL}/{admin_id}/modifier"
    token = csrf_token(url)
    response = client.post(
        url,
        data={
            "nom": "Alice Admin",
            "email": "admin@test.fr",
            "role": Role.DEMANDEUR,
            "csrf_token": token,
        },
    )
    assert response.status_code == 200
    assert "dernier administrateur actif" in response.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(User, admin_id).role == Role.ADMIN


def test_admin_inactif_ne_compte_pas_pour_protection_du_dernier_admin(
    app, client, csrf_token, create_user, login
):
    admin_id = _connecter_admin(create_user, login)
    create_user(email="admin2@test.fr", role=Role.ADMIN, actif=False)
    token = csrf_token(ADMIN_URL)
    response = client.post(
        f"{ADMIN_URL}/{admin_id}/statut", data={"csrf_token": token}
    )
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(User, admin_id).actif is True


def test_reinitialisation_mot_de_passe(
    app, client, csrf_token, create_user, login
):
    _connecter_admin(create_user, login)
    utilisateur_id = create_user(email="cible@test.fr")
    url = f"{ADMIN_URL}/{utilisateur_id}/mot-de-passe"
    token = csrf_token(url)
    response = client.post(
        url,
        data={
            "password": NOUVEAU_MOT_DE_PASSE,
            "confirm": NOUVEAU_MOT_DE_PASSE,
            "csrf_token": token,
        },
    )
    assert response.status_code == 302

    with app.app_context():
        utilisateur = db.session.get(User, utilisateur_id)
        assert not utilisateur.check_password(PASSWORD)
        assert utilisateur.check_password(NOUVEAU_MOT_DE_PASSE)
        entree = _derniere_entree_audit()
        assert entree.action == AdminAuditAction.MOT_DE_PASSE_REINITIALISE
        assert NOUVEAU_MOT_DE_PASSE not in (entree.details or "")
        assert utilisateur.password_hash not in (entree.details or "")


def test_parametres_generaux_enregistres_et_audites(
    app, client, csrf_token, create_user, login
):
    admin_id = _connecter_admin(create_user, login)
    token = csrf_token(PARAMETRES_URL)
    response = client.post(
        PARAMETRES_URL,
        data={
            "nom_application": "Portail Interne",
            "nom_organisation": "Organisation Test",
            "elements_par_page": "5",
            "taille_max_fichiers_mo": "12",
            "afficher_organisation": "y",
            "csrf_token": token,
        },
    )
    assert response.status_code == 302

    with app.app_context():
        parametres = db.session.get(ParametreApplication, 1)
        assert parametres.nom_application == "Portail Interne"
        assert parametres.nom_organisation == "Organisation Test"
        assert parametres.elements_par_page == 5
        assert parametres.taille_max_fichiers_mo == 12
        assert parametres.afficher_organisation is True
        assert limite_taille_fichiers() == 12 * 1024 * 1024
        entree = _derniere_entree_audit()
        assert entree.action == AdminAuditAction.PARAMETRES_MODIFIES
        assert entree.acteur_id == admin_id

    html = client.get("/").get_data(as_text=True)
    assert "Portail Interne" in html
    assert "Organisation Test" in html
    assert "<title>Tableau de bord - Portail Interne</title>" in html


def test_parametres_invalides_refuses(
    app, client, csrf_token, create_user, login
):
    _connecter_admin(create_user, login)
    token = csrf_token(PARAMETRES_URL)
    response = client.post(
        PARAMETRES_URL,
        data={
            "nom_application": "Portail",
            "nom_organisation": "",
            "elements_par_page": "2",
            "taille_max_fichiers_mo": "12",
            "csrf_token": token,
        },
    )
    assert response.status_code == 200
    assert "compris entre 5 et 100" in response.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(ParametreApplication, 1).elements_par_page == 20


def test_taille_max_fichiers_superieure_limite_technique_refusee(
    app, client, csrf_token, create_user, login
):
    _connecter_admin(create_user, login)
    token = csrf_token(PARAMETRES_URL)
    response = client.post(
        PARAMETRES_URL,
        data={
            "nom_application": "Portail",
            "nom_organisation": "",
            "elements_par_page": "20",
            "taille_max_fichiers_mo": "21",
            "csrf_token": token,
        },
    )
    assert response.status_code == 200
    assert "limite technique" in response.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(ParametreApplication, 1).taille_max_fichiers_mo == 20


def test_taille_page_parametre_appliquee(
    app, client, csrf_token, create_user, login
):
    _connecter_admin(create_user, login)
    for index in range(1, 8):
        create_user(email=f"page{index:02d}@test.fr")
    token = csrf_token(PARAMETRES_URL)
    client.post(
        PARAMETRES_URL,
        data={
            "nom_application": "Demande Dev",
            "nom_organisation": "",
            "elements_par_page": "5",
            "taille_max_fichiers_mo": "20",
            "afficher_organisation": "y",
            "csrf_token": token,
        },
    )

    html = client.get(f"{ADMIN_URL}?page=2").get_data(as_text=True)
    assert "page 2 sur 2" in html


def test_journal_audit_accessible_et_affiche_actions(
    client, csrf_token, create_user, login
):
    _connecter_admin(create_user, login)
    token = csrf_token(NOUVEAU_URL)
    client.post(NOUVEAU_URL, data=dict(**_donnees_creation(), csrf_token=token))

    response = client.get(AUDIT_URL)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Journal d'audit administratif" in html
    assert "Création d&#39;un utilisateur" in html
    assert "Jean Nouveau" in html
