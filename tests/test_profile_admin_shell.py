import re

import pytest
from flask_login import login_user

from app.extensions import db
from app.models import Notification, Role, Status, User


def valeur(html, label):
    if hasattr(html, "get_data"):
        html = html.get_data(as_text=True)
    else:
        html = str(html)
    html = html.replace("&#39;", "'").replace("&quot;", '"')
    motif = (
        r'<p class="stat-value">(\d+)</p>\s*'
        r'<p class="stat-label">' + re.escape(label) + r"</p>"
    )
    resultat = re.search(motif, html)
    assert resultat, f"Indicateur introuvable : {label}"
    return int(resultat.group(1))


def login_utilisateur(client, app, email):
    """Connexion fiable pour les tests : on force l'authentification directe
    (sans POST /connexion, qui échouerait car le gestionnaire CSRF vérifie le
    Referer et le test client ne l'envoie pas)."""
    with app.test_request_context():
        user = db.session.execute(
            db.select(User).where(User.email == email)
        ).scalar_one()
        login_user(user)
        # Pour que la session soit envoyée au client, on la copie dans sa jar.
        with client.session_transaction() as sess:
            sess["_user_id"] = user.id


def test_profil_demandeur_arrete_le_route_aux_rôles_autres(client, app, create_user):
    create_user(email="demandeur@test.fr", nom="Diane Demandeur")
    login_utilisateur(client, app, "demandeur@test.fr")

    html = client.get("/profil").get_data(as_text=True)
    assert "Mon profil" in html
    assert "Lecture seule" in html
    assert "Diane Demandeur" in html
    assert "demandeur@test.fr" in html
    assert "Espace demandeur" in html


def test_profil_admin_affiche_bloc_metier(client, app, create_user):
    create_user(email="admin@test.fr", role=Role.ADMIN)
    login_utilisateur(client, app, "admin@test.fr")

    html = client.get("/profil").get_data(as_text=True)
    assert "Mon profil" in html
    assert "Gérer les utilisateurs" in html
    assert "Espace IT" in html
    assert "projet(s) en cours de suivi" in html


def test_profil_developpeur_affiche_projets_taches(client, app, create_user):
    create_user(email="dev@test.fr", role=Role.DEVELOPPEUR, nom="Karl Dev")
    login_utilisateur(client, app, "dev@test.fr")

    html = client.get("/profil").get_data(as_text=True)
    assert "Mon profil" in html
    assert "Espace développeur" in html
    assert "projet(s) affecté(s)" in html
    assert "tâche(s) active(s)" in html


def test_shell_admin_circuit_css_et_navigation(client, app, create_user):
    create_user(email="admin@test.fr", role=Role.ADMIN)
    login_utilisateur(client, app, "admin@test.fr")

    html = client.get("/").get_data(as_text=True)
    assert 'class="requester-body admin-body"' in html
    assert '<link rel="stylesheet" href="/static/css/admin.css">' in html
    assert "Tableau de bord" in html
    assert "Utilisateurs" in html
    assert "Journal d'audit" in html


def test_shell_developpeur_circuit_css_et_navigation(client, app, create_user):
    create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
    login_utilisateur(client, app, "dev@test.fr")

    html = client.get("/").get_data(as_text=True)
    assert 'class="requester-body admin-body"' in html
    assert '<link rel="stylesheet" href="/static/css/admin.css">' in html
    assert "Tableau de bord" in html
    assert "Mes projets" in html
    assert "Tâches" in html


@pytest.mark.parametrize(
    ("role", "can_create_request"),
    [
        (Role.DEMANDEUR, True),
        (Role.ADMIN, True),
        (Role.DEVELOPPEUR, False),
    ],
)
def test_sidebar_omits_actions_already_available_in_topbar(
    client, app, create_user, role, can_create_request
):
    create_user(email="sidebar@test.fr", role=role)
    login_utilisateur(client, app, "sidebar@test.fr")

    html = client.get("/").get_data(as_text=True)
    sidebar = html.partition('<nav class="sidebar-nav requester-nav"')[2].partition("</nav>")[0]

    assert "Mon profil" not in sidebar
    assert "Notifications" not in sidebar
    assert "Nouvelle demande" not in sidebar
    assert 'href="/profil"' in html
    assert 'href="/notifications"' in html
    assert ("requester-create-link" in html) is can_create_request


def test_shell_demandeur_n_inclut_pas_admin(client, app, create_user):
    create_user(email="demandeur@test.fr")
    login_utilisateur(client, app, "demandeur@test.fr")

    html = client.get("/").get_data(as_text=True)
    assert "requester-body" in html
    assert "admin-body" not in html
    assert "css/admin.css" not in html
    assert "Espace demandeur" in html


def test_shell_inclut_la_scene_3d_et_la_recherche_demandeur(client, app, create_user):
    create_user(email="demandeur@test.fr")
    login_utilisateur(client, app, "demandeur@test.fr")

    html = client.get("/").get_data(as_text=True)

    assert '<canvas id="studio3d-canvas" data-studio3d-canvas></canvas>' in html
    assert 'src="/static/js/auth3dwebgl.js"' in html
    assert 'action="/recherche"' in html
    assert 'href="/recherche"' in html


def test_page_erreur_non_connectee_propose_la_connexion(client):
    response = client.get("/page-inconnue")

    assert response.status_code == 404
    assert "Se connecter" in response.get_data(as_text=True)
    assert 'href="/connexion"' in response.get_data(as_text=True)
    assert 'id="studio3d-canvas"' in response.get_data(as_text=True)


def test_page_erreur_500_utilise_le_shell_et_ne_revele_pas_lexception(
    app, client, create_user
):
    create_user(email="admin@test.fr", role=Role.ADMIN)
    login_utilisateur(client, app, "admin@test.fr")
    app.config["PROPAGATE_EXCEPTIONS"] = False

    @app.get("/_test/internal-error")
    def erreur_interne_test():
        raise RuntimeError("secret interne")

    response = client.get("/_test/internal-error")
    html = response.get_data(as_text=True)

    assert response.status_code == 500
    assert "Erreur interne" in html
    assert "secret interne" not in html
    assert 'id="studio3d-canvas"' in html


def test_tableaux_bord_admin_rendement(client, app, create_user, create_demande):
    create_user(email="client@test.fr")
    create_user(email="client2@test.fr")
    create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
    admin_id = create_user(email="admin@test.fr", role=Role.ADMIN)
    demandeur_id = create_user(email="demande2@test.fr")

    create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE)
    create_demande(demandeur_id=demandeur_id, statut=Status.A_CLARIFIER)
    create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)

    login_utilisateur(client, app, "admin@test.fr")
    html = client.get("/").get_data(as_text=True)

    assert valeur(html, "Demandes à traiter") == 2
    assert valeur(html, "À convertir en projet") == 1
    assert valeur(html, "Projets sans équipe") == 0
    assert valeur(html, "Projets en cours") == 0
    assert "Demandes à traiter" in html
    assert "Activité récente" in html
    assert "Administrateur" in html


def test_notifications_visibles_pour_tous_les_rôles(client, app, create_user):
    demandeur_id = create_user(email="demandeur@test.fr")
    dev_id = create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
    admin_id = create_user(email="admin@test.fr", role=Role.ADMIN)
    with app.app_context():
        db.session.add_all(
            [
                Notification(user_id=demandeur_id, message="Notification demandeur", lu=False),
                Notification(user_id=dev_id, message="Notification dev", lu=True),
                Notification(user_id=admin_id, message="Notification admin", lu=False),
            ]
        )
        db.session.commit()

    notifications_par_role = {
        "DEMANDEUR": ["Notification demandeur"],
        "DEVELOPPEUR": ["Notification dev"],
        "ADMIN": ["Notification admin"],
    }
    invisibles_par_role = {
        "DEMANDEUR": ["Notification dev", "Notification admin"],
        "DEVELOPPEUR": ["Notification demandeur", "Notification admin"],
        "ADMIN": ["Notification demandeur", "Notification dev"],
    }
    for email, role_label in [
        ("demandeur@test.fr", "DEMANDEUR"),
        ("dev@test.fr", "DEVELOPPEUR"),
        ("admin@test.fr", "ADMIN"),
    ]:
        login_utilisateur(client, app, email)
        html = client.get("/notifications").get_data(as_text=True)
        for message in notifications_par_role[role_label]:
            assert message in html, f"{role_label} doit voir sa notification {message}"
        for message in invisibles_par_role[role_label]:
            assert message not in html, f"{role_label} ne doit pas voir {message}"
        client.get("/deconnexion")
