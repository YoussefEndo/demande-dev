import re

from app.extensions import db
from app.models import (
    AuditAction,
    AuditLog,
    CommentaireTache,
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

PASSWORD = "MotDePasse123"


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
            statut=TacheStatut.A_FAIRE,
            priorite=TachePriority.NORMALE,
            assigne_id=assigne_id,
        )
        db.session.add(tache)
        db.session.commit()
        return tache.id


def creer_contexte(app, create_user, create_demande):
    demandeur_id = create_user(nom="Diane Demandeur", email="demandeur@test.fr")
    it_id = create_user(
        nom="Rémi Responsable", email="responsable@test.fr", role=Role.ADMIN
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


def commentaires_en_base(app, tache_id):
    with app.app_context():
        entrees = (
            db.session.execute(
                db.select(CommentaireTache)
                .where(CommentaireTache.tache_id == tache_id)
                .order_by(CommentaireTache.id)
            )
            .scalars()
            .all()
        )
        return [
            {
                "id": commentaire.id,
                "contenu": commentaire.contenu,
                "interne": bool(commentaire.interne),
                "auteur_id": commentaire.auteur_id,
            }
            for commentaire in entrees
        ]


def actions_audit(app, projet_id):
    with app.app_context():
        return [
            entree.action
            for entree in db.session.execute(
                db.select(AuditLog)
                .where(AuditLog.projet_id == projet_id)
                .order_by(AuditLog.id)
            )
            .scalars()
            .all()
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


def url_commentaires(ids, suffixe=""):
    return f"/projets/{ids['projet']}/taches/{ids['tache']}/commentaires{suffixe}"


class TestAjout:
    def test_it_ajoute_commentaire_public(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("responsable@test.fr")

        response = post_form(
            client,
            url_commentaires(ids),
            f"/projets/{ids['projet']}",
            contenu="Premier commentaire public",
        )
        assert response.status_code == 200

        commentaires = commentaires_en_base(app, ids["tache"])
        assert len(commentaires) == 1
        assert commentaires[0]["contenu"] == "Premier commentaire public"
        assert commentaires[0]["interne"] is False
        assert commentaires[0]["auteur_id"] == ids["it"]

    def test_it_ajoute_commentaire_interne(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("responsable@test.fr")

        post_form(
            client,
            url_commentaires(ids),
            f"/projets/{ids['projet']}",
            contenu="Échange interne IT",
            interne="y",
        )

        commentaires = commentaires_en_base(app, ids["tache"])
        assert len(commentaires) == 1
        assert commentaires[0]["interne"] is True

    def test_dev_assigne_ajoute_commentaire(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")

        post_form(
            client,
            url_commentaires(ids),
            f"/projets/{ids['projet']}",
            contenu="Avancement de mon côté",
        )

        commentaires = commentaires_en_base(app, ids["tache"])
        assert len(commentaires) == 1
        assert commentaires[0]["auteur_id"] == ids["dev1"]

    def test_dev_membre_ajoute_commentaire_sur_tache_non_assignee(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev2@test.fr")

        post_form(
            client,
            url_commentaires(ids),
            f"/projets/{ids['projet']}",
            contenu="J'ai une remarque sur cette tâche",
        )

        assert len(commentaires_en_base(app, ids["tache"])) == 1

    def test_dev_non_membre_403(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        create_user(nom="Omar Externe", email="dev3@test.fr", role=Role.DEVELOPPEUR)
        login("dev3@test.fr")

        response = post_form(
            client,
            url_commentaires(ids),
            "/",
            contenu="Je ne devrais pas pouvoir",
        )
        assert response.status_code == 403
        assert commentaires_en_base(app, ids["tache"]) == []

    def test_demandeur_refuse_403(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("demandeur@test.fr")

        response = post_form(
            client,
            url_commentaires(ids),
            f"/projets/{ids['projet']}",
            contenu="Le demandeur ne commente pas",
        )
        assert response.status_code == 403
        assert commentaires_en_base(app, ids["tache"]) == []

    def test_admin_peut_commenter(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("admin@test.fr")

        response = post_form(
            client,
            url_commentaires(ids),
            f"/projets/{ids['projet']}",
            contenu="Commentaire de suivi.",
        )
        assert response.status_code == 200
        assert commentaires_en_base(app, ids["tache"])

    def test_anonyme_redirige_vers_connexion(self, client, app, create_user, create_demande):
        ids = creer_contexte(app, create_user, create_demande)

        response = client.post(
            url_commentaires(ids),
            data={"contenu": "Anonyme", "csrf_token": jeton_page(client, "/connexion")},
        )
        assert response.status_code == 302
        assert "/connexion" in response.headers.get("Location", "")

    def test_contenu_vide_rejete(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")

        response = post_form(client, url_commentaires(ids), "/", contenu="")
        html = response.get_data(as_text=True)
        assert "Le commentaire est requis." in html
        assert commentaires_en_base(app, ids["tache"]) == []

    def test_contenu_trop_long_rejete(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")

        post_form(client, url_commentaires(ids), "/", contenu="a" * 2001)
        assert commentaires_en_base(app, ids["tache"]) == []

    def test_tache_dun_autre_projet_404(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        autre_demande_id = create_demande(
            demandeur_id=ids["demandeur"], titre="Autre demande"
        )
        autre_projet_id = creer_projet(app, autre_demande_id, ids["it"])
        login("responsable@test.fr")

        response = post_form(
            client,
            f"/projets/{autre_projet_id}/taches/{ids['tache']}/commentaires",
            "/",
            contenu="Mauvaise cible",
        )
        assert response.status_code == 404

    def test_commentaire_inconnu_modification_404(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")

        response = client.get(url_commentaires(ids, "/9999/modifier"))
        assert response.status_code == 404


class TestVisibilite:
    def _creer_commentaires(self, client, app, ids, login):
        login("responsable@test.fr")
        post_form(
            client,
            url_commentaires(ids),
            f"/projets/{ids['projet']}",
            contenu="Commentaire public visible",
        )
        post_form(
            client,
            url_commentaires(ids),
            f"/projets/{ids['projet']}",
            contenu="Secret interne IT",
            interne="y",
        )
        deconnecter(client)

    def test_demandeur_voit_commentaire_public(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        self._creer_commentaires(client, app, ids, login)
        login("demandeur@test.fr")

        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        assert "Commentaire public visible" in html

    def test_demandeur_ne_voit_pas_commentaire_interne(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        self._creer_commentaires(client, app, ids, login)
        login("demandeur@test.fr")

        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        assert "Secret interne IT" not in html
        assert "Interne" not in html

    def test_dev_voit_commentaire_interne(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        self._creer_commentaires(client, app, ids, login)
        login("dev1@test.fr")

        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        assert "Secret interne IT" in html

    def test_compteur_filtre_pour_le_demandeur(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        self._creer_commentaires(client, app, ids, login)

        login("responsable@test.fr")
        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        assert "Commentaires (2)" in html

        deconnecter(client)
        login("demandeur@test.fr")
        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        assert "Commentaires (1)" in html


class TestModification:
    def _creer_commentaire(self, client, app, ids, login, email="responsable@test.fr"):
        login(email)
        post_form(
            client,
            url_commentaires(ids),
            f"/projets/{ids['projet']}",
            contenu="Version initiale",
        )
        deconnecter(client)
        return commentaires_en_base(app, ids["tache"])[0]["id"]

    def test_auteur_modifie_son_commentaire(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        commentaire_id = self._creer_commentaire(client, app, ids, login)
        login("responsable@test.fr")

        response = post_form(
            client,
            url_commentaires(ids, f"/{commentaire_id}/modifier"),
            f"/projets/{ids['projet']}",
            contenu="Version corrigée",
        )
        assert response.status_code == 200

        commentaires = commentaires_en_base(app, ids["tache"])
        assert commentaires[0]["contenu"] == "Version corrigée"
        assert AuditAction.COMMENTAIRE_MODIFIE in actions_audit(app, ids["projet"])

    def test_page_modification_affiche_contenu(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        commentaire_id = self._creer_commentaire(client, app, ids, login)
        login("responsable@test.fr")

        html = client.get(
            url_commentaires(ids, f"/{commentaire_id}/modifier")
        ).get_data(as_text=True)
        assert "Modifier le commentaire" in html
        assert "Version initiale" in html

    def test_non_auteur_403(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        commentaire_id = self._creer_commentaire(client, app, ids, login)
        login("dev1@test.fr")

        response = post_form(
            client,
            url_commentaires(ids, f"/{commentaire_id}/modifier"),
            "/",
            contenu="Tentative de modification",
        )
        assert response.status_code == 403
        assert (
            commentaires_en_base(app, ids["tache"])[0]["contenu"] == "Version initiale"
        )

    def test_it_ne_modifie_pas_commentaire_dun_dev(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        commentaire_id = self._creer_commentaire(
            client, app, ids, login, email="dev1@test.fr"
        )
        login("responsable@test.fr")

        response = post_form(
            client,
            url_commentaires(ids, f"/{commentaire_id}/modifier"),
            f"/projets/{ids['projet']}",
            contenu="Réécriture par le responsable",
        )
        assert response.status_code == 403

    def test_bascule_visibilite_public_vers_interne(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        commentaire_id = self._creer_commentaire(client, app, ids, login)
        login("responsable@test.fr")

        post_form(
            client,
            url_commentaires(ids, f"/{commentaire_id}/modifier"),
            f"/projets/{ids['projet']}",
            contenu="Version initiale",
            interne="y",
        )
        commentaires = commentaires_en_base(app, ids["tache"])
        assert commentaires[0]["interne"] is True

    def test_contenu_vide_rejete(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        commentaire_id = self._creer_commentaire(client, app, ids, login)
        login("responsable@test.fr")

        post_form(
            client,
            url_commentaires(ids, f"/{commentaire_id}/modifier"),
            f"/projets/{ids['projet']}",
            contenu="",
        )
        assert (
            commentaires_en_base(app, ids["tache"])[0]["contenu"] == "Version initiale"
        )


class TestSuppression:
    def _creer_commentaire(self, client, app, ids, login, email="dev1@test.fr"):
        login(email)
        post_form(
            client,
            url_commentaires(ids),
            f"/projets/{ids['projet']}",
            contenu="Commentaire à supprimer",
        )
        deconnecter(client)
        return commentaires_en_base(app, ids["tache"])[0]["id"]

    def test_auteur_supprime_son_commentaire(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        commentaire_id = self._creer_commentaire(client, app, ids, login)
        login("dev1@test.fr")

        response = post_form(
            client,
            url_commentaires(ids, f"/{commentaire_id}/supprimer"),
            "/",
        )
        assert response.status_code == 200
        assert commentaires_en_base(app, ids["tache"]) == []
        assert AuditAction.COMMENTAIRE_SUPPRIME in actions_audit(app, ids["projet"])

    def test_non_auteur_403(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        commentaire_id = self._creer_commentaire(client, app, ids, login)
        login("responsable@test.fr")

        response = post_form(
            client,
            url_commentaires(ids, f"/{commentaire_id}/supprimer"),
            f"/projets/{ids['projet']}",
        )
        assert response.status_code == 403
        assert len(commentaires_en_base(app, ids["tache"])) == 1

    def test_demandeur_403(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        commentaire_id = self._creer_commentaire(client, app, ids, login)
        login("demandeur@test.fr")

        response = post_form(
            client,
            url_commentaires(ids, f"/{commentaire_id}/supprimer"),
            f"/projets/{ids['projet']}",
        )
        assert response.status_code == 403

    def test_commentaire_inconnu_404(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")

        response = post_form(client, url_commentaires(ids, "/9999/supprimer"), "/")
        assert response.status_code == 404


class TestAudit:
    def test_ajout_audite_avec_auteur_et_contenu(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")

        post_form(
            client,
            url_commentaires(ids),
            "/",
            contenu="Commentaire tracé sans apostrophe",
        )

        entrees = audits_action(app, ids["projet"], AuditAction.COMMENTAIRE_AJOUTE)
        assert len(entrees) == 1
        assert entrees[0].user_id == ids["dev1"]
        assert "Commentaire tracé sans apostrophe" in entrees[0].commentaire
        assert "Tâche de test" in entrees[0].commentaire

    def test_suppression_auditee(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")
        post_form(client, url_commentaires(ids), "/", contenu="À tracer puis retirer")
        commentaire_id = commentaires_en_base(app, ids["tache"])[0]["id"]

        post_form(client, url_commentaires(ids, f"/{commentaire_id}/supprimer"), "/")

        entrees = audits_action(app, ids["projet"], AuditAction.COMMENTAIRE_SUPPRIME)
        assert len(entrees) == 1
        assert "À tracer puis retirer" in entrees[0].commentaire

    def test_modification_auditee(self, client, app, create_user, create_demande, login):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")
        post_form(client, url_commentaires(ids), "/", contenu="Avant modification")
        commentaire_id = commentaires_en_base(app, ids["tache"])[0]["id"]

        post_form(
            client,
            url_commentaires(ids, f"/{commentaire_id}/modifier"),
            "/",
            contenu="Après modification",
        )

        entrees = audits_action(app, ids["projet"], AuditAction.COMMENTAIRE_MODIFIE)
        assert len(entrees) == 1
        assert "Après modification" in entrees[0].commentaire

    def test_audits_visibles_dans_historique_projet(
        self, client, app, create_user, create_demande, login
    ):
        ids = creer_contexte(app, create_user, create_demande)
        login("dev1@test.fr")
        post_form(client, url_commentaires(ids), "/", contenu="Commentaire dans la timeline")

        with app.app_context():
            projet = db.session.get(Projet, ids["projet"])
            actions = [entree.action for entree in projet.historique]

        assert AuditAction.COMMENTAIRE_AJOUTE in actions
