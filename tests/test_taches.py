import re
from datetime import date

from app.extensions import db
from app.models import (
    AuditAction,
    AuditLog,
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


def creer_projet(app, demande_id, responsable_id, nom="Projet de test"):
    with app.app_context():
        projet = Projet(
            nom=nom,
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


def creer_tache(
    app,
    projet_id,
    titre="Tâche de test",
    description=None,
    statut=TacheStatut.A_FAIRE,
    priorite=TachePriority.NORMALE,
    assigne_id=None,
    date_limite=None,
):
    with app.app_context():
        tache = Tache(
            projet_id=projet_id,
            titre=titre,
            description=description,
            statut=statut,
            priorite=priorite,
            assigne_id=assigne_id,
            date_limite=date_limite,
        )
        db.session.add(tache)
        db.session.commit()
        return tache.id


def tache_en_base(app, tache_id):
    with app.app_context():
        tache = db.session.get(Tache, tache_id)
        if tache is None:
            return None
        return {
            "id": tache.id,
            "projet_id": tache.projet_id,
            "titre": tache.titre,
            "description": tache.description,
            "statut": tache.statut,
            "priorite": tache.priorite,
            "assigne_id": tache.assigne_id,
            "date_limite": tache.date_limite,
        }


def projet_en_base(app, projet_id):
    with app.app_context():
        projet = db.session.get(Projet, projet_id)
        return {
            "progression": projet.progression,
            "taches_terminees": projet.taches_terminees,
            "nb_taches": len(projet.taches),
        }


def audit_projet_en_base(app, projet_id):
    with app.app_context():
        entrees = (
            db.session.execute(
                db.select(AuditLog)
                .where(
                    AuditLog.projet_id == projet_id,
                    AuditLog.action.not_in(AuditAction.ACTIONS_TECHNIQUES),
                )
                .order_by(AuditLog.id)
            )
            .scalars()
            .all()
        )
        return [
            {
                "action": entree.action,
                "ancien": entree.ancien_statut,
                "nouveau": entree.nouveau_statut,
                "commentaire": entree.commentaire,
                "user_id": entree.user_id,
            }
            for entree in entrees
        ]


def actions_audit(app, projet_id):
    return [entree["action"] for entree in audit_projet_en_base(app, projet_id)]


def post_tache(client, url, token_url, **donnees):
    payload = {"csrf_token": jeton_page(client, token_url)}
    payload.update(donnees)
    return client.post(url, data=payload, follow_redirects=True)


def donnees_tache(**surcharges):
    donnees = {
        "titre": "Rédiger le script d'export",
        "description": "Script Python pour l'export CSV.",
        "priorite": TachePriority.NORMALE,
        "assigne_id": "0",
        "date_limite": "",
        "submit": "Créer la tâche",
    }
    donnees.update(surcharges)
    return donnees


class TestCreation:
    def test_page_nouvelle_tache(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        login("karl@test.fr")

        html = client.get(f"/projets/{projet_id}/taches/nouvelle").get_data(as_text=True)
        assert "Nouvelle tâche" in html
        assert "Assignée à" in html
        assert "Karl Dev" in html
        assert "Non assignée" not in html
        assert "Date limite (facultative)" in html

    def test_creation_sans_assignation_refusee(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        login("karl@test.fr")

        response = post_tache(
            client,
            f"/projets/{projet_id}/taches/nouvelle",
            f"/projets/{projet_id}/taches/nouvelle",
            **donnees_tache(assigne_id="0"),
        )
        assert "valid choice" in response.get_data(as_text=True)
        with app.app_context():
            assert db.session.execute(db.select(Tache)).scalars().all() == []

    def test_creation_titre_invalide(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        login("karl@test.fr")

        response = post_tache(
            client,
            f"/projets/{projet_id}/taches/nouvelle",
            f"/projets/{projet_id}/taches/nouvelle",
            **donnees_tache(titre="Ab", assigne_id=str(karl_id)),
        )
        assert "entre 3 et 150" in response.get_data(as_text=True)
        with app.app_context():
            assert db.session.execute(db.select(Tache)).scalars().all() == []

    def test_creation_reservee_aux_developpeurs_membres_et_admin(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", role=Role.DEVELOPPEUR)
        create_user(email="admin@test.fr", role=Role.ADMIN)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)

        login("demandeur@test.fr")
        assert client.get(f"/projets/{projet_id}/taches/nouvelle").status_code == 403
        deconnecter(client)

        login("karl@test.fr")
        assert client.get(f"/projets/{projet_id}/taches/nouvelle").status_code == 200
        deconnecter(client)

        login("admin@test.fr")
        assert client.get(f"/projets/{projet_id}/taches/nouvelle").status_code == 200

    def test_developpeur_non_membre_ne_peut_pas_creer(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        create_user(email="nina@test.fr", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        login("nina@test.fr")

        assert client.get(f"/projets/{projet_id}/taches/nouvelle").status_code == 403

    def test_developpeur_cree_tache_auto_assignee(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        login("karl@test.fr")

        response = post_tache(
            client,
            f"/projets/{projet_id}/taches/nouvelle",
            f"/projets/{projet_id}/taches/nouvelle",
            **donnees_tache(assigne_id=str(karl_id)),
        )
        assert "a été créée" in response.get_data(as_text=True)

        tache = tache_en_base(app, 1)
        assert tache["assigne_id"] == karl_id
        audit = audit_projet_en_base(app, projet_id)
        assert [e["action"] for e in audit] == [
            AuditAction.CREATION_TACHE,
            AuditAction.AFFECTATION_TACHE,
        ]

    def test_developpeur_ne_peut_pas_assigner_un_autre_developpeur(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", role=Role.DEVELOPPEUR)
        nina_id = create_user(email="nina@test.fr", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        affecter_dev(app, projet_id, nina_id)
        login("karl@test.fr")

        response = post_tache(
            client,
            f"/projets/{projet_id}/taches/nouvelle",
            f"/projets/{projet_id}/taches/nouvelle",
            **donnees_tache(assigne_id=str(nina_id)),
        )
        assert "valid choice" in response.get_data(as_text=True)
        with app.app_context():
            assert db.session.execute(db.select(Tache)).scalars().all() == []


class TestModification:
    def test_modification_tache(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        tache_id = creer_tache(app, projet_id, assigne_id=karl_id)
        login("karl@test.fr")

        response = post_tache(
            client,
            f"/projets/{projet_id}/taches/{tache_id}/modifier",
            f"/projets/{projet_id}/taches/{tache_id}/modifier",
            **donnees_tache(
                titre="Titre mis à jour",
                priorite=TachePriority.HAUTE,
                assigne_id=str(karl_id),
                date_limite="2026-12-20",
            ),
        )
        assert "a été mise à jour" in response.get_data(as_text=True)

        tache = tache_en_base(app, tache_id)
        assert tache["titre"] == "Titre mis à jour"
        assert tache["priorite"] == TachePriority.HAUTE
        assert tache["assigne_id"] == karl_id
        assert tache["date_limite"] == date(2026, 12, 20)

        audit = audit_projet_en_base(app, projet_id)
        assert AuditAction.MODIFICATION_TACHE in [e["action"] for e in audit]

    def test_dev_ne_peut_pas_reassigner(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        nina_id = create_user(email="nina@test.fr", nom="Nina Dev", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        affecter_dev(app, projet_id, nina_id)
        tache_id = creer_tache(app, projet_id, assigne_id=karl_id)
        login("karl@test.fr")

        response = post_tache(
            client,
            f"/projets/{projet_id}/taches/{tache_id}/modifier",
            f"/projets/{projet_id}/taches/{tache_id}/modifier",
            **donnees_tache(assigne_id=str(nina_id)),
        )
        assert "valid choice" in response.get_data(as_text=True)
        assert tache_en_base(app, tache_id)["assigne_id"] == karl_id

    def test_dev_ne_peut_pas_desassigner(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        tache_id = creer_tache(app, projet_id, assigne_id=karl_id)
        login("karl@test.fr")

        response = post_tache(
            client,
            f"/projets/{projet_id}/taches/{tache_id}/modifier",
            f"/projets/{projet_id}/taches/{tache_id}/modifier",
            **donnees_tache(assigne_id="0"),
        )
        assert "valid choice" in response.get_data(as_text=True)
        assert tache_en_base(app, tache_id)["assigne_id"] == karl_id

    def test_suppression_tache(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        tache_id = creer_tache(app, projet_id, titre="À supprimer", assigne_id=karl_id)
        login("karl@test.fr")

        response = post_tache(
            client,
            f"/projets/{projet_id}/taches/{tache_id}/supprimer",
            f"/projets/{projet_id}",
        )
        html = response.get_data(as_text=True)
        assert "a été supprimée" in html
        assert "Aucune tâche pour le moment" in html
        assert tache_en_base(app, tache_id) is None

        audit = audit_projet_en_base(app, projet_id)
        assert audit[-1]["action"] == AuditAction.SUPPRESSION_TACHE
        assert audit[-1]["commentaire"] == "À supprimer"

    def test_tache_inconnue_404(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        login("karl@test.fr")

        assert client.get(f"/projets/{projet_id}/taches/999/modifier").status_code == 404

    def test_tache_dun_autre_projet_404(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", role=Role.DEVELOPPEUR)
        demande_1 = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        demande_2 = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_1 = creer_projet(app, demande_1, it_id)
        projet_2 = creer_projet(app, demande_2, it_id, nom="Autre projet")
        affecter_dev(app, projet_1, karl_id)
        affecter_dev(app, projet_2, karl_id)
        tache_id = creer_tache(app, projet_2, assigne_id=karl_id)
        login("karl@test.fr")

        assert client.get(f"/projets/{projet_1}/taches/{tache_id}/modifier").status_code == 404

    def test_admin_et_developpeur_assigne_peuvent_gerer_les_taches(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", role=Role.DEVELOPPEUR)
        nina_id = create_user(email="nina@test.fr", role=Role.DEVELOPPEUR)
        create_user(email="admin@test.fr", role=Role.ADMIN)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        affecter_dev(app, projet_id, nina_id)
        tache_id = creer_tache(app, projet_id, assigne_id=karl_id)

        login("nina@test.fr")
        assert client.get(f"/projets/{projet_id}/taches/{tache_id}/modifier").status_code == 403
        deconnecter(client)

        login("demandeur@test.fr")
        assert client.get(f"/projets/{projet_id}/taches/{tache_id}/modifier").status_code == 403
        deconnecter(client)

        login("karl@test.fr")
        assert client.get(f"/projets/{projet_id}/taches/{tache_id}/modifier").status_code == 200
        deconnecter(client)

        login("admin@test.fr")
        assert client.get(f"/projets/{projet_id}/taches/{tache_id}/modifier").status_code == 200
        response = client.post(
            f"/projets/{projet_id}/taches/{tache_id}/supprimer",
            data={"csrf_token": jeton_page(client, f"/projets/{projet_id}")},
        )
        assert response.status_code == 302
        with app.app_context():
            assert db.session.get(Tache, tache_id) is None


class TestStatut:
    def _preparer(self, app, create_user, create_demande):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        nina_id = create_user(email="nina@test.fr", nom="Nina Dev", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        affecter_dev(app, projet_id, nina_id)
        karl_tache = creer_tache(app, projet_id, titre="Tâche de Karl", assigne_id=karl_id)
        nina_tache = creer_tache(app, projet_id, titre="Tâche de Nina", assigne_id=nina_id)
        return {
            "demandeur": demandeur_id,
            "it": it_id,
            "karl": karl_id,
            "nina": nina_id,
            "projet": projet_id,
            "karl_tache": karl_tache,
            "nina_tache": nina_tache,
        }

    def test_dev_change_statut_de_sa_tache(self, client, app, create_user, create_demande, login):
        ids = self._preparer(app, create_user, create_demande)
        login("karl@test.fr")

        response = post_tache(
            client,
            f"/projets/{ids['projet']}/taches/{ids['karl_tache']}/statut",
            f"/projets/{ids['projet']}",
            statut=TacheStatut.EN_COURS,
        )
        html = response.get_data(as_text=True)
        assert "est maintenant au statut En cours" in html
        assert tache_en_base(app, ids["karl_tache"])["statut"] == TacheStatut.EN_COURS

        audit = audit_projet_en_base(app, ids["projet"])
        assert audit[-1]["action"] == AuditAction.STATUT_TACHE
        assert audit[-1]["ancien"] == TacheStatut.A_FAIRE
        assert audit[-1]["nouveau"] == TacheStatut.EN_COURS
        assert audit[-1]["commentaire"] == "Tâche de Karl"
        assert audit[-1]["user_id"] == ids["karl"]

    def test_dev_ne_change_pas_statut_dune_autre_tache(
        self, client, app, create_user, create_demande, login
    ):
        ids = self._preparer(app, create_user, create_demande)
        login("karl@test.fr")

        response = client.post(
            f"/projets/{ids['projet']}/taches/{ids['nina_tache']}/statut",
            data={
                "csrf_token": jeton_page(client, f"/projets/{ids['projet']}"),
                "statut": TacheStatut.EN_COURS,
            },
        )
        assert response.status_code == 403
        assert tache_en_base(app, ids["nina_tache"])["statut"] == TacheStatut.A_FAIRE

    def test_admin_change_statut_tache_non_assignee(
        self, client, app, create_user, create_demande, login
    ):
        ids = self._preparer(app, create_user, create_demande)
        tache_id = creer_tache(app, ids["projet"], titre="Tâche libre")
        login("responsable@test.fr")

        response = client.post(
            f"/projets/{ids['projet']}/taches/{tache_id}/statut",
            data={
                "csrf_token": jeton_page(client, f"/projets/{ids['projet']}"),
                "statut": TacheStatut.TERMINE,
            },
        )
        assert response.status_code == 302
        assert tache_en_base(app, tache_id)["statut"] == TacheStatut.TERMINE

    def test_demandeur_ne_change_pas_le_statut_et_admin_peut_le_faire(
        self, client, app, create_user, create_demande, login
    ):
        ids = self._preparer(app, create_user, create_demande)
        create_user(email="admin@test.fr", role=Role.ADMIN)

        login("demandeur@test.fr")
        response = client.post(
            f"/projets/{ids['projet']}/taches/{ids['karl_tache']}/statut",
            data={
                "csrf_token": jeton_page(client, f"/projets/{ids['projet']}"),
                "statut": TacheStatut.TERMINE,
            },
        )
        assert response.status_code == 403
        assert tache_en_base(app, ids["karl_tache"])["statut"] == TacheStatut.A_FAIRE
        deconnecter(client)

        login("admin@test.fr")
        response = client.post(
            f"/projets/{ids['projet']}/taches/{ids['karl_tache']}/statut",
            data={
                "csrf_token": jeton_page(client, f"/projets/{ids['projet']}"),
                "statut": TacheStatut.TERMINE,
            },
        )
        assert response.status_code == 302
        assert tache_en_base(app, ids["karl_tache"])["statut"] == TacheStatut.TERMINE

    def test_dev_non_membre_403(self, client, app, create_user, create_demande, login):
        ids = self._preparer(app, create_user, create_demande)
        create_user(email="autre@test.fr", role=Role.DEVELOPPEUR)
        login("autre@test.fr")

        response = client.post(
            f"/projets/{ids['projet']}/taches/{ids['karl_tache']}/statut",
            data={"csrf_token": jeton_page(client, "/"), "statut": TacheStatut.TERMINE},
        )
        assert response.status_code == 403

    def test_statut_invalide_refuse(self, client, app, create_user, create_demande, login):
        ids = self._preparer(app, create_user, create_demande)
        login("karl@test.fr")

        response = post_tache(
            client,
            f"/projets/{ids['projet']}/taches/{ids['karl_tache']}/statut",
            f"/projets/{ids['projet']}",
            statut="ARCHIVE",
        )
        assert "Statut de tâche invalide" in response.get_data(as_text=True)
        assert tache_en_base(app, ids["karl_tache"])["statut"] == TacheStatut.A_FAIRE
        assert AuditAction.STATUT_TACHE not in actions_audit(app, ids["projet"])

    def test_statut_identique_sans_changement(self, client, app, create_user, create_demande, login):
        ids = self._preparer(app, create_user, create_demande)
        login("karl@test.fr")

        response = post_tache(
            client,
            f"/projets/{ids['projet']}/taches/{ids['karl_tache']}/statut",
            f"/projets/{ids['projet']}",
            statut=TacheStatut.A_FAIRE,
        )
        assert "déjà au statut" in response.get_data(as_text=True)
        assert AuditAction.STATUT_TACHE not in actions_audit(app, ids["projet"])

    def test_persistance_du_statut(self, client, app, create_user, create_demande, login):
        ids = self._preparer(app, create_user, create_demande)
        login("karl@test.fr")

        post_tache(
            client,
            f"/projets/{ids['projet']}/taches/{ids['karl_tache']}/statut",
            f"/projets/{ids['projet']}",
            statut=TacheStatut.EN_REVUE,
        )
        assert tache_en_base(app, ids["karl_tache"])["statut"] == TacheStatut.EN_REVUE

        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        assert "Tâche de Karl" in html
        assert 'value="EN_REVUE" selected' in html
        assert "Changement de statut de la tâche" in html


class TestProgression:
    def test_progression_sans_tache(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        login("responsable@test.fr")

        assert projet_en_base(app, projet_id)["progression"] == 0
        html = client.get(f"/projets/{projet_id}").get_data(as_text=True)
        assert "0 %" in html
        assert "0 / 0 tâche(s) terminée(s)" in html
        assert "Aucune alerte sur les tâches." in html
        assert "0 tâche(s) au total" in html
        assert "Aucune tâche pour le moment" in html

    def test_progression_partielle(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        creer_tache(app, projet_id, titre="Tâche 1", statut=TacheStatut.TERMINE)
        creer_tache(app, projet_id, titre="Tâche 2")
        creer_tache(app, projet_id, titre="Tâche 3")
        login("responsable@test.fr")

        assert projet_en_base(app, projet_id)["progression"] == 33
        html = client.get(f"/projets/{projet_id}").get_data(as_text=True)
        assert "33 %" in html
        assert "1 / 3 tâche(s) terminée(s)" in html

    def test_progression_toutes_terminees(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        creer_tache(app, projet_id, titre="Tâche 1", statut=TacheStatut.TERMINE)
        creer_tache(app, projet_id, titre="Tâche 2", statut=TacheStatut.TERMINE)

        assert projet_en_base(app, projet_id)["progression"] == 100

    def test_progression_recalculee_apres_suppression(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        creer_tache(
            app, projet_id, titre="Tâche 1", statut=TacheStatut.TERMINE, assigne_id=karl_id
        )
        creer_tache(app, projet_id, titre="Tâche 2", assigne_id=karl_id)
        assert projet_en_base(app, projet_id)["progression"] == 50
        login("karl@test.fr")

        post_tache(
            client,
            f"/projets/{projet_id}/taches/1/supprimer",
            f"/projets/{projet_id}",
        )
        assert projet_en_base(app, projet_id)["progression"] == 0

    def test_progression_sur_la_liste(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        creer_tache(app, projet_id, titre="Tâche 1", statut=TacheStatut.TERMINE)
        creer_tache(app, projet_id, titre="Tâche 2", statut=TacheStatut.TERMINE)
        creer_tache(app, projet_id, titre="Tâche 3")
        login("responsable@test.fr")

        html = client.get("/projets").get_data(as_text=True)
        assert "67 %" in html


class TestKanban:
    def _preparer(self, app, create_user, create_demande):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        nina_id = create_user(email="nina@test.fr", nom="Nina Dev", role=Role.DEVELOPPEUR)
        create_user(email="admin@test.fr", role=Role.ADMIN)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        affecter_dev(app, projet_id, nina_id)
        creer_tache(app, projet_id, titre="Tâche à faire")
        creer_tache(app, projet_id, titre="Tâche en cours", statut=TacheStatut.EN_COURS)
        creer_tache(
            app, projet_id, titre="Tâche de Karl", assigne_id=karl_id, statut=TacheStatut.EN_REVUE
        )
        creer_tache(app, projet_id, titre="Tâche terminée", statut=TacheStatut.TERMINE)
        return {"projet": projet_id, "karl": karl_id, "nina": nina_id}

    def test_colonnes_kanban(self, client, app, create_user, create_demande, login):
        ids = self._preparer(app, create_user, create_demande)
        login("karl@test.fr")

        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        for colonne in ("À faire", "En cours", "En revue", "Terminé"):
            assert colonne in html
        for titre in ("Tâche à faire", "Tâche en cours", "Tâche de Karl", "Tâche terminée"):
            assert titre in html

    def test_admin_peut_gerer_les_taches(self, client, app, create_user, create_demande, login):
        ids = self._preparer(app, create_user, create_demande)
        login("responsable@test.fr")

        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        assert "Tableau Kanban" in html
        assert "4 tâche(s) au total" in html
        assert "25 %" in html
        assert "Voir les tâches" in html
        assert "Tâche en cours" in html
        assert "Déplacer" in html
        assert 'aria-label="Nouveau statut de la tâche"' in html
        assert "/taches/1/modifier" in html
        assert "/taches/1/supprimer" in html
        assert "Nouvelle tâche" in html

    def test_dev_seulement_ses_taches(self, client, app, create_user, create_demande, login):
        ids = self._preparer(app, create_user, create_demande)
        login("karl@test.fr")

        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        assert html.count("Déplacer") == 1
        assert 'name="statut"' in html
        assert "Nouvelle tâche" in html
        assert "/taches/3/modifier" in html
        assert "/taches/3/supprimer" in html
        assert "/taches/1/modifier" not in html
        assert "/taches/1/supprimer" not in html

    def test_description_longue_rendue_integralement(
        self, client, app, create_user, create_demande, login
    ):
        ids = self._preparer(app, create_user, create_demande)
        description = (
            "Un bloc de description très long qui doit rester entièrement disponible. " * 12
            + "\n"
            + "https://example.com/"
            + "a" * 160
        )
        tache_id = creer_tache(
            app,
            ids["projet"],
            titre="Tâche avec description longue",
            description=description,
        )
        login("karl@test.fr")

        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        assert description in html
        assert f'id="tache-description-{tache_id}"' in html
        assert "data-tache-description" in html
        assert 'data-label-show="Voir plus"' in html
        assert 'data-label-hide="Voir moins"' in html

    def test_demandeur_lecture_seule(self, client, app, create_user, create_demande, login):
        ids = self._preparer(app, create_user, create_demande)
        login("demandeur@test.fr")

        html = client.get(f"/projets/{ids['projet']}").get_data(as_text=True)
        assert "Tâche en cours" in html
        assert "25 %" in html
        assert "Déplacer" not in html
        assert 'name="statut"' not in html
        assert "Supprimer" not in html
        assert "Nouvelle tâche" not in html



class TestAudit:
    def test_cycle_complet_audite(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        login("karl@test.fr")

        post_tache(
            client,
            f"/projets/{projet_id}/taches/nouvelle",
            f"/projets/{projet_id}/taches/nouvelle",
            **donnees_tache(titre="Cycle complet", assigne_id=str(karl_id)),
        )
        tache_id = 1
        post_tache(
            client,
            f"/projets/{projet_id}/taches/{tache_id}/statut",
            f"/projets/{projet_id}",
            statut=TacheStatut.EN_COURS,
        )
        post_tache(
            client,
            f"/projets/{projet_id}/taches/{tache_id}/modifier",
            f"/projets/{projet_id}/taches/{tache_id}/modifier",
            **donnees_tache(titre="Cycle complet modifié", assigne_id=str(karl_id)),
        )
        post_tache(
            client,
            f"/projets/{projet_id}/taches/{tache_id}/supprimer",
            f"/projets/{projet_id}",
        )

        actions = actions_audit(app, projet_id)
        assert actions == [
            AuditAction.CREATION_TACHE,
            AuditAction.AFFECTATION_TACHE,
            AuditAction.STATUT_TACHE,
            AuditAction.MODIFICATION_TACHE,
            AuditAction.SUPPRESSION_TACHE,
        ]

    def test_historique_projet_affiche_les_actions_taches(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        tache_id = creer_tache(app, projet_id, titre="Tâche auditée", assigne_id=karl_id)
        with app.app_context():
            db.session.add(
                AuditLog(
                    demande_id=demande_id,
                    projet_id=projet_id,
                    user_id=it_id,
                    action=AuditAction.CREATION_TACHE,
                    commentaire="Tâche auditée",
                )
            )
            db.session.commit()
        login("karl@test.fr")

        post_tache(
            client,
            f"/projets/{projet_id}/taches/{tache_id}/statut",
            f"/projets/{projet_id}",
            statut=TacheStatut.TERMINE,
        )
        html = client.get(f"/projets/{projet_id}").get_data(as_text=True)
        assert "Création de la tâche" in html
        assert "Changement de statut de la tâche" in html
        assert "Tâche auditée" in html

    def test_historique_demande_exclut_les_actions_taches(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        with app.app_context():
            db.session.add(
                AuditLog(
                    demande_id=demande_id,
                    projet_id=projet_id,
                    user_id=it_id,
                    action=AuditAction.CREATION_TACHE,
                    commentaire="Tâche cachée",
                )
            )
            db.session.commit()
        login("demandeur@test.fr")

        html = client.get(f"/demandes/{demande_id}").get_data(as_text=True)
        assert "Création de la tâche" not in html
        assert "Tâche cachée" not in html


class TestRetraitDeveloppeur:
    def test_retrait_bloque_si_taches_assignees(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        creer_tache(app, projet_id, assigne_id=karl_id)
        login("responsable@test.fr")

        response = post_tache(
            client,
            f"/projets/{projet_id}/equipe/{karl_id}/retirer",
            f"/projets/{projet_id}",
        )
        assert "Impossible de retirer Karl Dev" in response.get_data(as_text=True)

        with app.app_context():
            projet = db.session.get(Projet, projet_id)
            assert [membre.id for membre in projet.equipe] == [karl_id]

    def test_retrait_possible_apres_suppression_de_la_tache(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        it_id = create_user(email="responsable@test.fr", role=Role.ADMIN)
        karl_id = create_user(email="karl@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, it_id)
        affecter_dev(app, projet_id, karl_id)
        tache_id = creer_tache(app, projet_id, assigne_id=karl_id)

        login("karl@test.fr")
        post_tache(
            client,
            f"/projets/{projet_id}/taches/{tache_id}/supprimer",
            f"/projets/{projet_id}",
        )
        deconnecter(client)

        login("responsable@test.fr")
        response = post_tache(
            client,
            f"/projets/{projet_id}/equipe/{karl_id}/retirer",
            f"/projets/{projet_id}",
        )
        assert "a été retiré du projet" in response.get_data(as_text=True)
