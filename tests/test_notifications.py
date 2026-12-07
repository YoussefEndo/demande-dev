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


def creer_projet(app, demande_id, responsable_id, statut=ProjetStatus.EN_DEVELOPPEMENT):
    with app.app_context():
        projet = Projet(
            nom="Projet de test",
            description="Description courte.",
            demande_id=demande_id,
            statut=statut,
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


def creer_tache(
    app,
    projet_id,
    titre="Tâche de test",
    assigne_id=None,
    statut=TacheStatut.A_FAIRE,
):
    with app.app_context():
        tache = Tache(
            projet_id=projet_id,
            titre=titre,
            statut=statut,
            priorite=TachePriority.NORMALE,
            assigne_id=assigne_id,
        )
        db.session.add(tache)
        db.session.commit()
        return tache.id


def creer_notification(
    app,
    user_id,
    message="Notification de test",
    lien="/projets/1",
    projet_id=None,
    lu=False,
):
    with app.app_context():
        notification = Notification(
            user_id=user_id,
            message=message,
            lien=lien,
            projet_id=projet_id,
            lu=lu,
        )
        db.session.add(notification)
        db.session.commit()
        return notification.id


def creer_contexte(app, create_user, create_demande, statut_projet=ProjetStatus.EN_DEVELOPPEMENT):
    demandeur_id = create_user(nom="Diane Demandeur", email="demandeur@test.fr")
    it_id = create_user(
        nom="Rémi Responsable", email="responsable@test.fr", role=Role.ADMIN
    )
    dev1_id = create_user(nom="Karl Dev", email="dev1@test.fr", role=Role.DEVELOPPEUR)
    dev2_id = create_user(nom="Nina Dev", email="dev2@test.fr", role=Role.DEVELOPPEUR)
    demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
    projet_id = creer_projet(app, demande_id, it_id, statut=statut_projet)
    affecter_dev(app, projet_id, dev1_id)
    affecter_dev(app, projet_id, dev2_id)
    return {
        "demandeur": demandeur_id,
        "it": it_id,
        "dev1": dev1_id,
        "dev2": dev2_id,
        "demande": demande_id,
        "projet": projet_id,
    }


def post_form(client, url, token_url="/", **donnees):
    payload = {"csrf_token": jeton_page(client, token_url)}
    payload.update(donnees)
    return client.post(url, data=payload, follow_redirects=True)


def donnees_tache(**surcharges):
    donnees = {
        "titre": "Tâche de test",
        "description": "",
        "priorite": TachePriority.NORMALE,
        "assigne_id": "0",
        "date_limite": "",
        "submit": "Créer la tâche",
    }
    donnees.update(surcharges)
    return donnees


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
        return [
            {
                "id": entree.id,
                "message": entree.message,
                "lien": entree.lien,
                "lu": bool(entree.lu),
                "projet_id": entree.projet_id,
            }
            for entree in entrees
        ]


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


class TestDeclencheurs:
    def test_assignation_a_la_creation_notifie_le_dev(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("responsable@test.fr")

        post_form(
            client,
            f"/projets/{ids['projet']}/taches/nouvelle",
            f"/projets/{ids['projet']}/taches/nouvelle",
            **donnees_tache(assigne_id=str(ids["dev1"])),
        )

        notifications = notifications_pour(app, ids["dev1"])
        assert len(notifications) == 1
        assert "Tâche de test" in notifications[0]["message"]
        assert notifications[0]["lu"] is False
        assert notifications[0]["projet_id"] == ids["projet"]
        assert notifications[0]["lien"].endswith("#tache-1")
        assert notifications_pour(app, ids["it"]) == []

    def test_reassignation_notifie_le_nouveau_dev(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        tache_id = creer_tache(app, ids["projet"], assigne_id=ids["dev1"])
        login("responsable@test.fr")

        post_form(
            client,
            f"/projets/{ids['projet']}/taches/{tache_id}/modifier",
            f"/projets/{ids['projet']}/taches/{tache_id}/modifier",
            **donnees_tache(assigne_id=str(ids["dev2"]), submit="Enregistrer les modifications"),
        )

        assert len(notifications_pour(app, ids["dev2"])) == 1
        assert notifications_pour(app, ids["dev1"]) == []

    def test_meme_dev_reassigne_sans_notification(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        tache_id = creer_tache(app, ids["projet"], assigne_id=ids["dev1"])
        login("responsable@test.fr")

        post_form(
            client,
            f"/projets/{ids['projet']}/taches/{tache_id}/modifier",
            f"/projets/{ids['projet']}/taches/{tache_id}/modifier",
            **donnees_tache(assigne_id=str(ids["dev1"]), submit="Enregistrer les modifications"),
        )

        assert notifications_pour(app, ids["dev1"]) == []

    def test_creation_sans_assigne_sans_notification(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("responsable@test.fr")

        post_form(
            client,
            f"/projets/{ids['projet']}/taches/nouvelle",
            f"/projets/{ids['projet']}/taches/nouvelle",
            **donnees_tache(),
        )

        assert notifications_pour(app, ids["dev1"]) == []
        assert notifications_pour(app, ids["dev2"]) == []
        assert notifications_pour(app, ids["it"]) == []

    def test_changement_statut_notifie_assignee_et_responsable(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        tache_id = creer_tache(app, ids["projet"], assigne_id=ids["dev1"])
        login("responsable@test.fr")

        post_form(
            client,
            f"/projets/{ids['projet']}/taches/{tache_id}/statut",
            f"/projets/{ids['projet']}",
            statut=TacheStatut.EN_COURS,
        )

        assert len(notifications_pour(app, ids["dev1"])) == 1
        assert notifications_pour(app, ids["it"]) == []

    def test_dev_change_statut_ne_s_auto_notifie_pas(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        tache_id = creer_tache(app, ids["projet"], assigne_id=ids["dev1"])
        login("dev1@test.fr")

        post_form(
            client,
            f"/projets/{ids['projet']}/taches/{tache_id}/statut",
            f"/projets/{ids['projet']}",
            statut=TacheStatut.EN_COURS,
        )

        assert notifications_pour(app, ids["dev1"]) == []
        assert len(notifications_pour(app, ids["it"])) == 1

    def test_tache_terminee_notifie_le_demandeur(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        tache_id = creer_tache(app, ids["projet"], assigne_id=ids["dev1"])
        login("responsable@test.fr")

        post_form(
            client,
            f"/projets/{ids['projet']}/taches/{tache_id}/statut",
            f"/projets/{ids['projet']}",
            statut=TacheStatut.TERMINE,
        )

        notifications = notifications_pour(app, ids["demandeur"])
        assert len(notifications) == 1
        assert "terminée" in notifications[0]["message"]
        assert len(notifications_pour(app, ids["dev1"])) == 1

    def test_tache_non_terminee_sans_notification_demandeur(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        tache_id = creer_tache(app, ids["projet"], assigne_id=ids["dev1"])
        login("dev1@test.fr")

        post_form(
            client,
            f"/projets/{ids['projet']}/taches/{tache_id}/statut",
            f"/projets/{ids['projet']}",
            statut=TacheStatut.EN_REVUE,
        )

        assert notifications_pour(app, ids["demandeur"]) == []

    def test_commentaire_public_notifie_responsable_et_demandeur(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        tache_id = creer_tache(app, ids["projet"], assigne_id=ids["dev1"])
        login("dev1@test.fr")

        post_form(
            client,
            f"/projets/{ids['projet']}/taches/{tache_id}/commentaires",
            "/",
            contenu="Commentaire public pour suivi",
        )

        assert len(notifications_pour(app, ids["it"])) == 1
        assert len(notifications_pour(app, ids["demandeur"])) == 1
        assert notifications_pour(app, ids["dev1"]) == []

    def test_commentaire_interne_ne_notifie_pas_le_demandeur(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        tache_id = creer_tache(app, ids["projet"], assigne_id=ids["dev1"])
        login("dev1@test.fr")

        post_form(
            client,
            f"/projets/{ids['projet']}/taches/{tache_id}/commentaires",
            "/",
            contenu="Échange interne",
            interne="y",
        )

        assert len(notifications_pour(app, ids["it"])) == 1
        assert notifications_pour(app, ids["demandeur"]) == []

    def test_transition_projet_notifie_le_demandeur(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(
            app, create_user, create_demande, statut_projet=ProjetStatus.A_PLANIFIER
        )
        login("responsable@test.fr")

        post_form(
            client,
            f"/projets/{ids['projet']}/statut",
            f"/projets/{ids['projet']}",
            statut=ProjetStatus.PLANIFIE,
        )

        notifications = notifications_pour(app, ids["demandeur"])
        assert len(notifications) == 1
        assert "PRJ-" in notifications[0]["message"]
        assert "Planifié" in notifications[0]["message"]


class TestListe:
    def test_liste_affiche_les_notifications(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        creer_notification(app, ids["dev1"], message="Message visible pour Karl")
        login("dev1@test.fr")

        html = client.get("/notifications").get_data(as_text=True)
        assert "Message visible pour Karl" in html
        assert "Marquer comme lue" in html
        assert "Tout marquer comme lu" in html

    def test_liste_ne_montre_que_ses_notifications(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        creer_notification(app, ids["dev1"], message="Message de Karl")
        login("dev2@test.fr")

        html = client.get("/notifications").get_data(as_text=True)
        assert "Message de Karl" not in html
        assert "Aucune notification pour le moment." in html

    def test_liste_vide(self, client, app, create_user, create_demande, login):
        creer_contexte(app, create_user, create_demande)
        login("demandeur@test.fr")

        html = client.get("/notifications").get_data(as_text=True)
        assert "Aucune notification pour le moment." in html
        assert "Tout marquer comme lu" not in html

    def test_nav_affiche_le_compteur_non_lues(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        creer_notification(app, ids["dev1"], message="Une notification")
        creer_notification(app, ids["dev1"], message="Une autre", lu=True)
        login("dev1@test.fr")

        html = client.get("/").get_data(as_text=True)
        nav = html.partition('<nav class="sidebar-nav requester-nav"')[2].partition("</nav>")[0]
        assert "Notifications" not in nav
        assert 'title="Notifications (1 non lue(s))"' in html

    def test_nav_sans_compteur_quand_tout_est_lu(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        creer_notification(app, ids["dev1"], message="Déjà lue", lu=True)
        login("dev1@test.fr")

        html = client.get("/").get_data(as_text=True)
        nav = html.partition('<nav class="sidebar-nav requester-nav"')[2].partition("</nav>")[0]
        assert "Notifications" not in nav
        assert 'title="Notifications (1 non lue(s))"' not in html


class TestMarquage:
    def test_marquer_lue(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        notification_id = creer_notification(app, ids["dev1"])
        login("dev1@test.fr")

        post_form(
            client,
            f"/notifications/{notification_id}/lire",
            "/",
            rediriger="liste",
        )

        notifications = notifications_pour(app, ids["dev1"])
        assert notifications[0]["lu"] is True
        entrees = audits_action(app, notifications[0]["projet_id"], AuditAction.NOTIFICATION_LUE)
        assert len(entrees) == 0

    def test_marquer_lue_audite_quand_projet(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        tache_id = creer_tache(app, ids["projet"], assigne_id=ids["dev1"])
        notification_id = creer_notification(
            app,
            ids["dev1"],
            message="Avec projet",
            lien=f"/projets/{ids['projet']}#tache-{tache_id}",
            projet_id=ids["projet"],
        )
        login("dev1@test.fr")

        post_form(client, f"/notifications/{notification_id}/lire", "/", rediriger="liste")

        entrees = audits_action(app, ids["projet"], AuditAction.NOTIFICATION_LUE)
        assert len(entrees) == 1
        assert entrees[0].user_id == ids["dev1"]

    def test_marquage_idempotent(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        notification_id = creer_notification(
            app, ids["dev1"], projet_id=ids["projet"]
        )
        login("dev1@test.fr")

        post_form(client, f"/notifications/{notification_id}/lire", "/", rediriger="liste")
        post_form(client, f"/notifications/{notification_id}/lire", "/", rediriger="liste")

        entrees = audits_action(app, ids["projet"], AuditAction.NOTIFICATION_LUE)
        assert len(entrees) == 1

    def test_tout_marquer_comme_lu(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        creer_notification(app, ids["dev1"], message="Première")
        creer_notification(app, ids["dev1"], message="Deuxième")
        creer_notification(app, ids["dev2"], message="Celle de Nina")
        login("dev1@test.fr")

        response = post_form(client, "/notifications/lire-tout", "/")
        assert (
            "Toutes les notifications ont été marquées comme lues."
            in response.get_data(as_text=True)
        )

        assert all(entree["lu"] for entree in notifications_pour(app, ids["dev1"]))
        assert not notifications_pour(app, ids["dev2"])[0]["lu"]

    def test_ouvrir_marque_lue_et_redirige(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        tache_id = creer_tache(app, ids["projet"], assigne_id=ids["dev1"])
        notification_id = creer_notification(
            app,
            ids["dev1"],
            lien=f"/projets/{ids['projet']}#tache-{tache_id}",
            projet_id=ids["projet"],
        )
        login("dev1@test.fr")

        response = client.get(f"/notifications/{notification_id}/ouvrir")
        assert response.status_code == 302
        assert response.headers["Location"].endswith(f"#tache-{tache_id}")
        assert notifications_pour(app, ids["dev1"])[0]["lu"] is True

    def test_ouvrir_lien_externe_redirige_vers_liste(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        notification_id = creer_notification(
            app, ids["dev1"], lien="https://exemple-malveillant.fr"
        )
        login("dev1@test.fr")

        response = client.get(f"/notifications/{notification_id}/ouvrir")
        assert response.status_code == 302
        assert response.headers["Location"] == "/notifications"


class TestSecurite:
    def test_anonyme_redirige_vers_connexion(self, client, app, create_user, create_demande):
        creer_contexte(app, create_user, create_demande)

        response = client.get("/notifications")
        assert response.status_code == 302
        assert "/connexion" in response.headers.get("Location", "")

    def test_notification_dautrui_inaccessible(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        notification_id = creer_notification(app, ids["dev1"])
        login("dev2@test.fr")

        assert client.get(f"/notifications/{notification_id}/ouvrir").status_code == 404
        assert (
            post_form(
                client, f"/notifications/{notification_id}/lire", "/", rediriger="liste"
            ).status_code
            == 404
        )
        assert notifications_pour(app, ids["dev1"])[0]["lu"] is False

    def test_notification_inexistante_404(
        self, client, app, create_user, create_demande, login
    ):
        creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")

        assert client.get("/notifications/9999/ouvrir").status_code == 404


class TestAudit:
    def test_creation_notification_auditee_avec_acteur(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("responsable@test.fr")

        post_form(
            client,
            f"/projets/{ids['projet']}/taches/nouvelle",
            f"/projets/{ids['projet']}/taches/nouvelle",
            **donnees_tache(assigne_id=str(ids["dev1"])),
        )

        entrees = audits_action(app, ids["projet"], AuditAction.NOTIFICATION_CREEE)
        assert len(entrees) == 1
        assert entrees[0].user_id == ids["it"]
        assert "Karl Dev" in entrees[0].commentaire
        assert "Tâche de test" in entrees[0].commentaire

    def test_notifications_exclues_de_historique_projet(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("responsable@test.fr")
        post_form(
            client,
            f"/projets/{ids['projet']}/taches/nouvelle",
            f"/projets/{ids['projet']}/taches/nouvelle",
            **donnees_tache(assigne_id=str(ids["dev1"])),
        )

        with app.app_context():
            projet = db.session.get(Projet, ids["projet"])
            actions_historique = [entree.action for entree in projet.historique]
            actions_brutes = [entree.action for entree in projet.audit_logs]

        assert AuditAction.NOTIFICATION_CREEE in actions_brutes
        assert AuditAction.NOTIFICATION_CREEE not in actions_historique
        assert AuditAction.CREATION_TACHE in actions_historique
