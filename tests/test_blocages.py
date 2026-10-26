import re

from app.extensions import db
from app.models import (
    AuditAction,
    AuditLog,
    Notification,
    Priority,
    Projet,
    ProjetStatus,
    Role,
    Status,
    Tache,
    TachePriority,
    TacheStatut,
    User,
)


def jeton_page(client, url="/"):
    html = client.get(url).get_data(as_text=True)
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    assert match, f"Jeton CSRF introuvable sur {url}"
    return match.group(1)


def deconnecter(client):
    client.post("/deconnexion", data={"csrf_token": jeton_page(client, "/")})


def creer_projet(app, demande_id, responsable_id):
    with app.app_context():
        projet = Projet(
            nom="Projet de test",
            description="Description courte.",
            demande_id=demande_id,
            statut=ProjetStatus.EN_DEVELOPPEMENT,
            priorite=Priority.MOYENNE,
            responsable_id=responsable_id,
        )
        db.session.add(projet)
        db.session.flush()
        projet.set_reference()
        db.session.commit()
        return projet.id


def affecter_dev(app, projet_id, dev_id):
    with app.app_context():
        projet = db.session.get(Projet, projet_id)
        dev = db.session.get(User, dev_id)
        projet.equipe.append(dev)
        db.session.commit()


def creer_tache(app, projet_id, titre="Tâche de test", assigne_id=None):
    with app.app_context():
        tache = Tache(
            projet_id=projet_id,
            titre=titre,
            statut=TacheStatut.EN_COURS,
            priorite=TachePriority.NORMALE,
            assigne_id=assigne_id,
        )
        db.session.add(tache)
        db.session.commit()
        return tache.id


def creer_contexte(app, create_user, create_demande):
    demandeur_id = create_user(nom="Diane Demandeur", email="demandeur@test.fr")
    it_id = create_user(
        nom="Rémi Responsable", email="responsable@test.fr", role=Role.RESPONSABLE_IT
    )
    dev1_id = create_user(nom="Karl Dev", email="dev1@test.fr", role=Role.DEVELOPPEUR)
    dev2_id = create_user(nom="Nina Dev", email="dev2@test.fr", role=Role.DEVELOPPEUR)
    admin_id = create_user(nom="Alice Admin", email="admin@test.fr", role=Role.ADMIN)
    demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
    projet_id = creer_projet(app, demande_id, it_id)
    affecter_dev(app, projet_id, dev1_id)
    affecter_dev(app, projet_id, dev2_id)
    tache_id = creer_tache(app, projet_id, assigne_id=dev1_id)
    return {
        "demandeur": demandeur_id,
        "it": it_id,
        "dev1": dev1_id,
        "dev2": dev2_id,
        "admin": admin_id,
        "demande": demande_id,
        "projet": projet_id,
        "tache": tache_id,
    }


def post_form(client, url, token_url="/", **donnees):
    payload = {"csrf_token": jeton_page(client, token_url)}
    payload.update(donnees)
    return client.post(url, data=payload, follow_redirects=True)


def tache_en_base(app, tache_id):
    with app.app_context():
        tache = db.session.get(Tache, tache_id)
        return {
            "statut": tache.statut,
            "bloque": bool(tache.bloque),
            "blocage_motif": tache.blocage_motif,
            "bloque_le": tache.bloque_le,
        }


def audits_action(app, projet_id, action):
    with app.app_context():
        return (
            db.session.execute(
                db.select(AuditLog)
                .where(AuditLog.projet_id == projet_id, AuditLog.action == action)
                .order_by(AuditLog.id)
            )
            .scalars()
            .all()
        )


def notifications_pour(app, user_id):
    with app.app_context():
        entrees = (
            db.session.execute(
                db.select(Notification)
                .where(Notification.user_id == user_id)
                .order_by(Notification.id)
            )
            .scalars()
            .all()
        )
        return [entree.message for entree in entrees]


def url_blocage(ids):
    return f"/projets/{ids['projet']}/taches/{ids['tache']}/blocage"


def url_deblocage(ids):
    return f"/projets/{ids['projet']}/taches/{ids['tache']}/deblocage"


def bloquer(app, ids, motif="Attente fournisseur"):
    with app.app_context():
        tache = db.session.get(Tache, ids["tache"])
        tache.bloque = True
        tache.blocage_motif = motif
        tache.bloque_le = None
        db.session.commit()


class TestSignalement:
    def test_dev_assigne_signale_blocage(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")

        response = post_form(client, url_blocage(ids), "/", motif="Attente fournisseur")
        assert response.status_code == 200

        tache = tache_en_base(app, ids["tache"])
        assert tache["bloque"] is True
        assert tache["blocage_motif"] == "Attente fournisseur"
        assert tache["bloque_le"] is not None

    def test_redirection_avec_ancre(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")

        response = client.post(
            url_blocage(ids),
            data={"csrf_token": jeton_page(client, "/"), "motif": "Attente fournisseur"},
        )
        assert response.status_code == 302
        assert response.headers["Location"].endswith(f"#tache-{ids['tache']}")

    def test_motif_vide_rejete(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")

        response = post_form(client, url_blocage(ids), "/", motif="")
        assert "Le motif du blocage est requis." in response.get_data(as_text=True)
        assert tache_en_base(app, ids["tache"])["bloque"] is False

    def test_motif_trop_court_rejete(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")

        response = post_form(client, url_blocage(ids), "/", motif="abc")
        assert (
            "Le motif doit contenir entre 5 et 2000 caractères."
            in response.get_data(as_text=True)
        )
        assert tache_en_base(app, ids["tache"])["bloque"] is False

    def test_dev_non_assigne_403(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev2@test.fr")

        response = post_form(client, url_blocage(ids), "/", motif="Pas ma tâche")
        assert response.status_code == 403
        assert tache_en_base(app, ids["tache"])["bloque"] is False

    def test_responsable_403(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("responsable@test.fr")

        response = post_form(client, url_blocage(ids), "/", motif="Ce n'est pas mon rôle")
        assert response.status_code == 403

    def test_demandeur_403(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("demandeur@test.fr")

        response = post_form(client, url_blocage(ids), "/", motif="Le demandeur ne bloque pas")
        assert response.status_code == 403

    def test_admin_403(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("admin@test.fr")

        response = post_form(client, url_blocage(ids), "/", motif="Admin lecture seule")
        assert response.status_code == 403

    def test_anonyme_redirige_vers_connexion(self, client, app, create_user, create_demande):
        ids = creer_contexte(app, create_user, create_demande)

        response = client.post(
            url_blocage(ids),
            data={"motif": "Anonyme", "csrf_token": jeton_page(client, "/connexion")},
        )
        assert response.status_code == 302
        assert "/connexion" in response.headers.get("Location", "")

    def test_double_signalement_403(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")
        post_form(client, url_blocage(ids), "/", motif="Premier signalement")

        response = post_form(client, url_blocage(ids), "/", motif="Deuxième signalement")
        assert response.status_code == 403

    def test_blocage_ne_change_pas_le_statut(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")

        post_form(client, url_blocage(ids), "/", motif="Attente fournisseur")
        assert tache_en_base(app, ids["tache"])["statut"] == TacheStatut.EN_COURS


class TestResolution:
    def test_dev_assigne_resout_blocage(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        bloquer(app, ids)
        login("dev1@test.fr")

        response = post_form(client, url_deblocage(ids), "/")
        assert response.status_code == 200

        tache = tache_en_base(app, ids["tache"])
        assert tache["bloque"] is False
        assert tache["blocage_motif"] is None
        assert tache["bloque_le"] is None

    def test_tache_non_bloquee_403(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")

        response = post_form(client, url_deblocage(ids), "/")
        assert response.status_code == 403

    def test_responsable_403(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        bloquer(app, ids)
        login("responsable@test.fr")

        response = post_form(client, url_deblocage(ids), f"/projets/{ids['projet']}")
        assert response.status_code == 403
        assert tache_en_base(app, ids["tache"])["bloque"] is True

    def test_dev_non_assigne_403(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        bloquer(app, ids)
        login("dev2@test.fr")

        response = post_form(client, url_deblocage(ids), f"/projets/{ids['projet']}")
        assert response.status_code == 403


class TestAffichage:
    def test_carte_bloquee_visible_pour_tous(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        bloquer(app, ids, motif="Attente validation client")
        login("demandeur@test.fr")

        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        assert "Bloquée" in html
        assert "Attente validation client" in html
        assert "Débloquer" not in html

    def test_bouton_debloquer_pour_le_dev_assigne(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        bloquer(app, ids)
        login("dev1@test.fr")

        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        assert "Débloquer" in html
        assert "Signaler un blocage" not in html

    def test_formulaire_signalement_pour_le_dev_assigne(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")

        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        assert "Signaler un blocage" in html

    def test_pas_de_formulaire_pour_le_responsable(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("responsable@test.fr")

        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        assert "Signaler un blocage" not in html
        assert "Débloquer" not in html


class TestAuditEtNotifications:
    def test_signalement_audite(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")
        post_form(client, url_blocage(ids), "/", motif="Attente fournisseur")

        entrees = audits_action(app, ids["projet"], AuditAction.BLOCAGE_SIGNALE)
        assert len(entrees) == 1
        assert entrees[0].user_id == ids["dev1"]
        assert "Attente fournisseur" in entrees[0].commentaire
        assert "Tâche de test" in entrees[0].commentaire

    def test_resolution_auditee(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        bloquer(app, ids)
        login("dev1@test.fr")
        post_form(client, url_deblocage(ids), "/")

        entrees = audits_action(app, ids["projet"], AuditAction.BLOCAGE_RESOLU)
        assert len(entrees) == 1
        assert entrees[0].user_id == ids["dev1"]

    def test_signalement_notifie_le_responsable(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")
        post_form(client, url_blocage(ids), "/", motif="Attente fournisseur")

        messages = notifications_pour(app, ids["it"])
        assert len(messages) == 1
        assert "blocage" in messages[0]
        assert "Tâche de test" in messages[0]

    def test_resolution_notifie_le_responsable(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        bloquer(app, ids)
        login("dev1@test.fr")
        post_form(client, url_deblocage(ids), "/")

        messages = notifications_pour(app, ids["it"])
        assert len(messages) == 1
        assert "résolu" in messages[0]
