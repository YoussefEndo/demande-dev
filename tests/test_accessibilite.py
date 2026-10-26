from app.models import Role


def test_lien_evitement_et_contenu_principal(client, create_user, login):
    create_user(email="demandeur@test.fr", role=Role.DEMANDEUR)
    login("demandeur@test.fr")
    html = client.get("/").get_data(as_text=True)
    assert 'class="skip-link"' in html
    assert 'href="#contenu"' in html
    assert 'id="contenu"' in html
    assert 'aria-current="page"' in html
