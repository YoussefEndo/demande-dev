from app.models import Role

FRENCH_NAV = (
    "Tableau de bord",
    "Mon profil",
    "Déconnexion",
    "Journal d'audit",
    "Recherche",
)


def _switch(client, lang, next_url="/"):
    response = client.get(f"/langue/{lang}?next={next_url}")
    assert response.status_code == 302
    assert response.headers["Location"].endswith(next_url)
    return response


def test_langue_par_defaut_et_bascule(client):
    html = client.get("/connexion").get_data(as_text=True)
    assert 'lang="fr"' in html
    assert "Se connecter" in html

    _switch(client, "en", "/connexion")
    html = client.get("/connexion").get_data(as_text=True)
    assert 'lang="en"' in html
    assert "Sign in" in html
    assert "Active Directory username" in html
    assert 'data-label-hide="Hide password"' in html
    assert 'data-auth-loading-label="Signing in…"' in html

    _switch(client, "fr", "/connexion")
    html = client.get("/connexion").get_data(as_text=True)
    assert 'lang="fr"' in html
    assert "Se connecter" in html


def test_langue_conservee_apres_connexion_et_deconnexion(
    client, csrf_token, create_user, login
):
    create_user(email="admin@test.fr", role=Role.ADMIN)
    _switch(client, "en", "/connexion")
    login("admin@test.fr")

    html = client.get("/").get_data(as_text=True)
    assert 'lang="en"' in html
    assert "Dashboard" in html
    assert "Sign out" in html

    token = csrf_token("/")
    response = client.post("/deconnexion", data={"csrf_token": token})
    assert response.status_code == 302
    html = client.get("/connexion").get_data(as_text=True)
    assert 'lang="en"' in html
    assert "Sign in" in html


def test_pages_administration_en_anglais(client, create_user, login):
    create_user(email="admin@test.fr", role=Role.ADMIN)
    _switch(client, "en", "/connexion")
    login("admin@test.fr")

    pages = {
        "/": "Dashboard",
        "/profil": "My profile",
        "/demandes": "Requests",
        "/projets": "Projects",
        "/taches": "Tasks",
        "/responsable": "IT area",
        "/recherche?q=test": "Global search",
        "/administration/utilisateurs": "Users",
        "/administration/parametres": "Settings",
        "/administration/audit": "Administrative audit log",
        "/notifications": "Notifications",
    }
    for url, expected in pages.items():
        response = client.get(url)
        assert response.status_code == 200, url
        html = response.get_data(as_text=True)
        assert 'lang="en"' in html, url
        assert expected in html, (url, expected)
        for french in FRENCH_NAV:
            assert french not in html, (url, french)


def test_validation_formulaire_en_anglais(client):
    _switch(client, "en", "/inscription")
    token = client.get("/inscription").get_data(as_text=True)
    import re

    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', token)
    assert match
    response = client.post(
        "/inscription",
        data={
            "nom": "",
            "username": "",
            "email": "pas-un-email",
            "password": "court",
            "confirm": "different",
            "csrf_token": match.group(1),
        },
    )
    html = response.get_data(as_text=True)
    assert "Full name" in html
    assert "Username" in html
    assert "The name is required." in html
    assert "The username is required." in html
    assert "Invalid email address." in html
    assert "The password must contain at least 10 characters." in html
    assert "The passwords do not match." in html


def test_traductions_dynamiques_et_dates(client, app):
    from datetime import datetime
    from flask import session

    from app.i18n import format_datetime, translate, tr

    _switch(client, "en", "/")
    with app.test_request_context():
        session["lang"] = "en"
        assert translate("Erreur {code}", code=404) == "Error 404"
        assert str(
            tr("Aucun résultat ne correspond à « {query} ».", query="<script>")
        ) == "No results match “&lt;script&gt;”."
        assert format_datetime(datetime(2026, 12, 4, 11, 23)) == "04/12/2026 at 11:23"


def test_espace_demandeur_en_anglais(client, create_user, login):
    create_user(email="client@test.fr", nom="Claire Client")
    _switch(client, "en", "/connexion")
    login("client@test.fr")

    pages = {
        "/": "Dashboard",
        "/demandes": "My requests",
        "/projets": "My projects",
        "/notifications": "Notifications",
    }
    for url, expected in pages.items():
        response = client.get(url)
        assert response.status_code == 200, url
        html = response.get_data(as_text=True)
        assert 'lang="en"' in html, url
        assert expected in html, (url, expected)


def test_pages_metier_en_anglais(
    client, app, create_user, create_demande, login
):
    from app.models import LivrableStatut, ProjetStatus, Status
    from tests.test_projets import affecter_dev, creer_projet
    from tests.test_recherche import creer_tache
    from tests.test_tableaux_bord import ajouter_notification, creer_livrable

    demandeur_id = create_user(email="client@test.fr", nom="Claire Client")
    admin_id = create_user(email="admin@test.fr", nom="Alex Admin", role=Role.ADMIN)
    dev_id = create_user(email="dev@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
    demande_id = create_demande(
        demandeur_id=demandeur_id,
        titre="English request",
        statut=Status.APPROUVEE,
    )
    projet_id = creer_projet(
        app,
        demande_id,
        admin_id,
        nom="English project",
        statut=ProjetStatus.EN_DEVELOPPEMENT,
    )
    affecter_dev(app, projet_id, dev_id)
    creer_tache(app, projet_id, "English task", assigne_id=dev_id)
    livrable_id = creer_livrable(
        app,
        projet_id,
        dev_id,
        "English deliverable",
        [LivrableStatut.EN_ATTENTE],
    )
    ajouter_notification(app, demandeur_id, "English notification")
    ajouter_notification(app, admin_id, "Admin notification")

    _switch(client, "en", "/connexion")
    login("admin@test.fr")

    pages = {
        f"/demandes/{demande_id}": ("Description", "IT analysis"),
        f"/projets/{projet_id}": (
            "Project details",
            "Development team",
            "Deliverables",
        ),
        f"/livrables/{livrable_id}": (
            "Latest version",
            "Technical validation",
        ),
        "/taches": ("Tasks", "All statuses"),
        "/notifications": ("Notifications", "Mark all as read"),
    }
    forbidden = (
        "Détail de la demande",
        "Détail du projet",
        "Équipe de développement",
        "Validation technique",
        "Validation du demandeur",
        "Dernière version",
        "Tout marquer comme lu",
    )
    for url, expected in pages.items():
        response = client.get(url)
        assert response.status_code == 200, url
        html = response.get_data(as_text=True)
        assert 'lang="en"' in html, url
        for text in expected:
            assert text in html, (url, text)
        for text in forbidden:
            assert text not in html, (url, text)


def test_description_tache_longue_en_anglais(
    client, app, create_user, create_demande, login
):
    from app.models import ProjetStatus, Status
    from tests.test_projets import affecter_dev, creer_projet
    from tests.test_recherche import creer_tache

    demandeur_id = create_user(email="client@test.fr")
    admin_id = create_user(email="admin@test.fr", role=Role.ADMIN)
    dev_id = create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
    demande_id = create_demande(
        demandeur_id=demandeur_id,
        statut=Status.APPROUVEE,
    )
    projet_id = creer_projet(
        app,
        demande_id,
        admin_id,
        statut=ProjetStatus.EN_DEVELOPPEMENT,
    )
    affecter_dev(app, projet_id, dev_id)
    creer_tache(app, projet_id, "Long task", assigne_id=dev_id)

    _switch(client, "en", "/connexion")
    login("dev@test.fr")

    html = client.get(f"/projets/{projet_id}").get_data(as_text=True)
    assert 'data-label-show="Show more"' in html
    assert 'data-label-hide="Show less"' in html
