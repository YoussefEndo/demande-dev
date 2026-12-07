from app.extensions import db
from app.models import Notification, Role


def test_profil_demandeur_affiche_lecture_seule(client, create_user, login):
    create_user(nom="Diane Demandeur", email="demandeur@test.fr")
    login("demandeur@test.fr")

    html = client.get("/profil").get_data(as_text=True)

    assert "Mon profil" in html
    assert "Lecture seule" in html
    assert "demandeur@test.fr" in html
    assert "Diane Demandeur" in html


def test_profil_accessible_a_tous_les_roles(client, create_user, login):
    create_user(email="responsable@test.fr", role=Role.ADMIN)
    login("responsable@test.fr")

    response = client.get("/profil")
    assert response.status_code == 200
    assert "Mon profil" in response.get_data(as_text=True)


def test_notifications_demandeur_filtre_lues_et_non_lues(
    client, app, create_user, login
):
    user_id = create_user(email="demandeur@test.fr")
    with app.app_context():
        db.session.add_all(
            [
                Notification(user_id=user_id, message="Alerte non lue", lu=False),
                Notification(user_id=user_id, message="Archive lue", lu=True),
            ]
        )
        db.session.commit()

    login("demandeur@test.fr")

    html = client.get("/notifications").get_data(as_text=True)
    assert "Alerte non lue" in html
    assert "Archive lue" in html
    assert '<span class="rq-tab-count">2</span>' in html

    html = client.get("/notifications?filtre=non_lues").get_data(as_text=True)
    assert "Alerte non lue" in html
    assert "Archive lue" not in html

    html = client.get("/notifications?filtre=lues").get_data(as_text=True)
    assert "Archive lue" in html
    assert "Alerte non lue" not in html
