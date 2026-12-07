from app.extensions import db
from app.models import (
    AuditAction,
    AuditLog,
    DevelopmentRequest,
    Priority,
    RequestType,
    Role,
    Status,
)


def demande_en_base(app, demande_id):
    with app.app_context():
        return db.session.get(DevelopmentRequest, demande_id)


class TestAccesModule:
    def test_anonyme_redirige_vers_connexion(self, client):
        response = client.get("/demandes")
        assert response.status_code == 302
        assert "/connexion" in response.headers["Location"]

    def test_developpeur_403(self, client, create_user, login):
        create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
        login("dev@test.fr")
        assert client.get("/demandes").status_code == 403
        assert client.get("/demandes/nouvelle").status_code == 403

    def test_demandeur_accede(self, client, create_user, login):
        create_user(email="demandeur@test.fr", role=Role.DEMANDEUR)
        login("demandeur@test.fr")
        assert client.get("/demandes").status_code == 200

    def test_admin_accede(self, client, create_user, login):
        create_user(email="admin@test.fr", role=Role.ADMIN)
        login("admin@test.fr")
        assert client.get("/demandes").status_code == 200


class TestCreation:
    def test_demandeur_formulaire_affiche_choix_type_et_priorite(
        self, client, create_user, login
    ):
        create_user(email="demandeur@test.fr", role=Role.DEMANDEUR)
        login("demandeur@test.fr")

        response = client.get("/demandes/nouvelle")
        html = response.get_data(as_text=True)

        assert response.status_code == 200
        assert 'name="type_demande" value="CORRECTIF"' in html
        assert 'name="type_demande" value="NOUVEAU_PROJET"' in html
        assert 'name="priorite" value="HAUTE"' in html
        assert 'name="priorite" value="CRITIQUE"' in html

    def test_brouillon_cree_avec_reference(self, client, app, create_user, login, csrf_token):
        create_user(email="demandeur@test.fr", role=Role.DEMANDEUR)
        login("demandeur@test.fr")
        token = csrf_token("/demandes/nouvelle")
        response = client.post(
            "/demandes/nouvelle",
            data={
                "csrf_token": token,
                "titre": "Export CSV des rapports",
                "description": "",
                "type_demande": RequestType.CORRECTIF,
                "priorite": Priority.HAUTE,
                "save_draft": "Enregistrer en brouillon",
            },
        )
        assert response.status_code == 302
        with app.app_context():
            demande = db.session.execute(db.select(DevelopmentRequest)).scalar_one()
        assert demande.reference == "DD-0001"
        assert demande.statut == Status.BROUILLON
        assert demande.description is None
        assert demande.type_demande == RequestType.CORRECTIF
        assert demande.priorite == Priority.HAUTE
        assert demande.submitted_at is None
        assert demande.demandeur_id is not None

    def test_references_sequentilles(self, create_demande, create_user, app):
        user_id = create_user(email="a@test.fr")
        d1 = create_demande(demandeur_id=user_id)
        d2 = create_demande(demandeur_id=user_id)
        assert demande_en_base(app, d1).reference == "DD-0001"
        assert demande_en_base(app, d2).reference == "DD-0002"

    def test_titre_trop_court_refuse(self, client, app, create_user, login, csrf_token):
        create_user(email="demandeur@test.fr", role=Role.DEMANDEUR)
        login("demandeur@test.fr")
        token = csrf_token("/demandes/nouvelle")
        response = client.post(
            "/demandes/nouvelle",
            data={
                "csrf_token": token,
                "titre": "abc",
                "description": "Une description valide.",
                "type_demande": RequestType.EVOLUTION,
                "priorite": Priority.MOYENNE,
                "save_draft": "x",
            },
        )
        assert response.status_code == 200
        assert "5 et 150 caractères" in response.get_data(as_text=True)
        with app.app_context():
            assert db.session.execute(db.select(DevelopmentRequest)).first() is None

    def test_soumission_sans_description_refusee(self, client, app, create_user, login, csrf_token):
        create_user(email="demandeur@test.fr", role=Role.DEMANDEUR)
        login("demandeur@test.fr")
        token = csrf_token("/demandes/nouvelle")
        response = client.post(
            "/demandes/nouvelle",
            data={
                "csrf_token": token,
                "titre": "Demande sans description",
                "description": "   ",
                "type_demande": RequestType.EVOLUTION,
                "priorite": Priority.MOYENNE,
                "submit_request": "Soumettre la demande",
            },
        )
        assert response.status_code == 200
        assert "requise pour soumettre" in response.get_data(as_text=True)
        with app.app_context():
            assert db.session.execute(db.select(DevelopmentRequest)).first() is None

    def test_soumission_directe(self, client, app, create_user, login, csrf_token):
        create_user(email="demandeur@test.fr", role=Role.DEMANDEUR)
        login("demandeur@test.fr")
        token = csrf_token("/demandes/nouvelle")
        response = client.post(
            "/demandes/nouvelle",
            data={
                "csrf_token": token,
                "titre": "Demande soumise directement",
                "description": "Description complète du besoin.",
                "type_demande": RequestType.NOUVEAU_PROJET,
                "priorite": Priority.CRITIQUE,
                "submit_request": "Soumettre la demande",
            },
            follow_redirects=True,
        )
        assert response.status_code == 200
        assert "a été soumise" in response.get_data(as_text=True)
        with app.app_context():
            demande = db.session.execute(db.select(DevelopmentRequest)).scalar_one()
        assert demande.statut == Status.SOUMISE
        assert demande.submitted_at is not None

    def test_doublon_demande_confirmation(
        self, client, app, create_user, create_demande, login, csrf_token
    ):
        user_id = create_user(email="demandeur@test.fr", role=Role.DEMANDEUR)
        existante = create_demande(
            demandeur_id=user_id,
            titre="Export CSV des rapports",
            statut=Status.SOUMISE,
        )
        login("demandeur@test.fr")
        token = csrf_token("/demandes/nouvelle")
        donnees = {
            "csrf_token": token,
            "titre": "  export   csv des rapports ",
            "description": "Une description complète.",
            "type_demande": RequestType.EVOLUTION,
            "priorite": Priority.MOYENNE,
            "submit_request": "Soumettre la demande",
        }
        response = client.post("/demandes/nouvelle", data=donnees)
        html = response.get_data(as_text=True)
        assert response.status_code == 200
        assert "Demande similaire détectée" in html
        with app.app_context():
            assert db.session.scalar(db.select(db.func.count(DevelopmentRequest.id))) == 1
            reference = db.session.get(DevelopmentRequest, existante).reference
        assert reference in html

        donnees["confirmer_doublon"] = "1"
        response = client.post("/demandes/nouvelle", data=donnees, follow_redirects=True)
        assert response.status_code == 200
        assert "a été soumise" in response.get_data(as_text=True)
        with app.app_context():
            assert db.session.scalar(db.select(db.func.count(DevelopmentRequest.id))) == 2


class TestVisibilite:
    def test_demandeur_ne_voit_que_ses_demandes(self, client, create_user, create_demande, login):
        autre_id = create_user(email="autre@test.fr")
        moi = create_user(email="moi@test.fr")
        create_demande(demandeur_id=autre_id, titre="Demande de l'autre")
        create_demande(demandeur_id=moi, titre="Ma propre demande")
        login("moi@test.fr")
        html = client.get("/demandes").get_data(as_text=True)
        assert "Ma propre demande" in html
        assert "Demande de l'autre" not in html

    def test_demandeur_ne_voit_pas_brouillon_dautrui(self, client, create_user, create_demande, login):
        autre_id = create_user(email="autre@test.fr")
        demande_id = create_demande(demandeur_id=autre_id, statut=Status.BROUILLON)
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        assert client.get(f"/demandes/{demande_id}").status_code == 403

    def test_responsable_voit_brouillons_exclus_mais_pas_ceux_des_autres(
        self, client, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        brouillon = create_demande(demandeur_id=demandeur_id, titre="Brouillon privé", statut=Status.BROUILLON)
        soumise = create_demande(demandeur_id=demandeur_id, titre="Demande soumise", statut=Status.SOUMISE)
        create_user(email="responsable@test.fr", role=Role.ADMIN)
        login("responsable@test.fr")

        html = client.get("/demandes").get_data(as_text=True)
        assert "Demande soumise" in html
        assert "Brouillon privé" not in html
        assert client.get(f"/demandes/{soumise}").status_code == 200
        assert client.get(f"/demandes/{brouillon}").status_code == 403

    def test_responsable_voit_son_propre_brouillon(self, client, create_user, login, csrf_token):
        create_user(email="responsable@test.fr", role=Role.ADMIN)
        login("responsable@test.fr")
        token = csrf_token("/demandes/nouvelle")
        response = client.post(
            "/demandes/nouvelle",
            data={
                "csrf_token": token,
                "titre": "Brouillon du responsable",
                "description": "",
                "type_demande": RequestType.MAINTENANCE,
                "priorite": Priority.BASSE,
                "save_draft": "x",
            },
        )
        assert response.status_code == 302
        html = client.get("/demandes").get_data(as_text=True)
        assert "Brouillon du responsable" in html

    def test_admin_voit_tout_les_non_brouillons(self, client, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        soumise = create_demande(demandeur_id=demandeur_id, statut=Status.EN_ANALYSE, titre="Analyse en cours")
        create_user(email="admin@test.fr", role=Role.ADMIN)
        login("admin@test.fr")
        html = client.get("/demandes").get_data(as_text=True)
        assert "Analyse en cours" in html
        assert client.get(f"/demandes/{soumise}").status_code == 200

    def test_detail_inexistant_404(self, client, create_user, login):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        assert client.get("/demandes/999").status_code == 404

    def test_detail_demandeur_progressif(
        self, client, app, create_user, create_demande, login
    ):
        user_id = create_user(email="moi@test.fr")
        demande_id = create_demande(
            demandeur_id=user_id,
            titre="Demande à compléter",
            statut=Status.A_CLARIFIER,
        )
        with app.app_context():
            db.session.add(
                AuditLog(
                    demande_id=demande_id,
                    user_id=user_id,
                    action=AuditAction.CLARIFICATION,
                    commentaire="Merci de préciser le besoin.",
                )
            )
            db.session.commit()
        login("moi@test.fr")
        html = client.get(f"/demandes/{demande_id}").get_data(as_text=True)
        assert "Complément demandé" in html
        assert "Compléter ma demande" in html
        assert "Action requise" in html
        assert '<details class="historique-details rq-history" open>' in html


class TestModification:
    def test_modifier_son_brouillon(self, client, app, create_user, create_demande, login, csrf_token):
        user_id = create_user(email="moi@test.fr")
        demande_id = create_demande(demandeur_id=user_id, titre="Ancien titre")
        login("moi@test.fr")
        assert client.get(f"/demandes/{demande_id}/modifier").status_code == 200
        token = csrf_token(f"/demandes/{demande_id}/modifier")
        response = client.post(
            f"/demandes/{demande_id}/modifier",
            data={
                "csrf_token": token,
                "titre": "Nouveau titre du brouillon",
                "description": "Nouvelle description.",
                "type_demande": RequestType.EVOLUTION,
                "priorite": Priority.HAUTE,
                "save_draft": "x",
            },
        )
        assert response.status_code == 302
        demande = demande_en_base(app, demande_id)
        assert demande.titre == "Nouveau titre du brouillon"
        assert demande.priorite == Priority.HAUTE
        assert demande.statut == Status.BROUILLON

    def test_modifier_demande_soumise_403(self, client, create_user, create_demande, login):
        user_id = create_user(email="moi@test.fr")
        demande_id = create_demande(demandeur_id=user_id, statut=Status.SOUMISE)
        login("moi@test.fr")
        assert client.get(f"/demandes/{demande_id}/modifier").status_code == 403

    def test_modifier_brouillon_dautrui_403(self, client, create_user, create_demande, login):
        autre_id = create_user(email="autre@test.fr")
        demande_id = create_demande(demandeur_id=autre_id)
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        assert client.get(f"/demandes/{demande_id}/modifier").status_code == 403

    def test_responsable_ne_modifie_pas_brouillon_dautrui(self, client, create_user, create_demande, login):
        autre_id = create_user(email="autre@test.fr")
        demande_id = create_demande(demandeur_id=autre_id)
        create_user(email="responsable@test.fr", role=Role.ADMIN)
        login("responsable@test.fr")
        assert client.get(f"/demandes/{demande_id}/modifier").status_code == 403


class TestSoumission:
    def test_soumettre_brouillon(self, client, app, create_user, create_demande, login, csrf_token):
        user_id = create_user(email="moi@test.fr")
        demande_id = create_demande(demandeur_id=user_id)
        login("moi@test.fr")
        token = csrf_token(f"/demandes/{demande_id}")
        response = client.post(
            f"/demandes/{demande_id}/soumettre",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        assert "a été soumise" in response.get_data(as_text=True)
        demande = demande_en_base(app, demande_id)
        assert demande.statut == Status.SOUMISE
        assert demande.submitted_at is not None

    def test_soumettre_sans_description_refuse(self, client, app, create_user, create_demande, login, csrf_token):
        user_id = create_user(email="moi@test.fr")
        demande_id = create_demande(demandeur_id=user_id, description=None)
        login("moi@test.fr")
        token = csrf_token(f"/demandes/{demande_id}")
        response = client.post(
            f"/demandes/{demande_id}/soumettre",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        assert "requise pour soumettre" in response.get_data(as_text=True)
        assert demande_en_base(app, demande_id).statut == Status.BROUILLON

    def test_soumettre_brouillon_dautrui_403(self, client, create_user, create_demande, login, csrf_token):
        autre_id = create_user(email="autre@test.fr")
        demande_id = create_demande(demandeur_id=autre_id)
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        token = csrf_token("/demandes/nouvelle")
        response = client.post(
            f"/demandes/{demande_id}/soumettre",
            data={"csrf_token": token},
        )
        assert response.status_code == 403

    def test_soumettre_deja_soumise_403(self, client, create_user, create_demande, login, csrf_token):
        user_id = create_user(email="moi@test.fr")
        demande_id = create_demande(demandeur_id=user_id, statut=Status.SOUMISE)
        login("moi@test.fr")
        token = csrf_token("/demandes/nouvelle")
        response = client.post(
            f"/demandes/{demande_id}/soumettre",
            data={"csrf_token": token},
        )
        assert response.status_code == 403


class TestRechercheEtFiltres:
    def test_recherche_par_titre(self, client, create_user, create_demande, login):
        user_id = create_user(email="moi@test.fr")
        create_demande(demandeur_id=user_id, titre="Export CSV des rapports")
        create_demande(demandeur_id=user_id, titre="Refonte de la page d'accueil")
        login("moi@test.fr")
        html = client.get("/demandes?q=export").get_data(as_text=True)
        assert "Export CSV des rapports" in html
        assert "Refonte de la page d'accueil" not in html

    def test_recherche_par_reference(self, client, create_user, create_demande, login):
        user_id = create_user(email="moi@test.fr")
        create_demande(demandeur_id=user_id, titre="Première demande")
        create_demande(demandeur_id=user_id, titre="Deuxième demande")
        login("moi@test.fr")
        html = client.get("/demandes?q=DD-0002").get_data(as_text=True)
        assert "Deuxième demande" in html
        assert "Première demande" not in html

    def test_filtre_statut(self, client, create_user, create_demande, login):
        user_id = create_user(email="moi@test.fr")
        create_demande(demandeur_id=user_id, titre="Encore brouillon", statut=Status.BROUILLON)
        create_demande(demandeur_id=user_id, titre="Déjà soumise", statut=Status.SOUMISE)
        login("moi@test.fr")
        html = client.get("/demandes?statut=SOUMISE").get_data(as_text=True)
        assert "Déjà soumise" in html
        assert "Encore brouillon" not in html

    def test_filtre_priorite(self, client, create_user, create_demande, login):
        user_id = create_user(email="moi@test.fr")
        create_demande(demandeur_id=user_id, titre="Urgence production", priorite=Priority.CRITIQUE)
        create_demande(demandeur_id=user_id, titre="Petite amélioration", priorite=Priority.BASSE)
        login("moi@test.fr")
        html = client.get("/demandes?priorite=CRITIQUE").get_data(as_text=True)
        assert "Urgence production" in html
        assert "Petite amélioration" not in html

    def test_filtre_type(self, client, create_user, create_demande, login):
        user_id = create_user(email="moi@test.fr")
        create_demande(demandeur_id=user_id, titre="Correction bug", type_demande=RequestType.CORRECTIF)
        create_demande(demandeur_id=user_id, titre="Grosse évolution", type_demande=RequestType.EVOLUTION)
        login("moi@test.fr")
        html = client.get("/demandes?type_demande=CORRECTIF").get_data(as_text=True)
        assert "Correction bug" in html
        assert "Grosse évolution" not in html

    def test_aucun_resultat_message(self, client, create_user, create_demande, login):
        user_id = create_user(email="moi@test.fr")
        create_demande(demandeur_id=user_id, titre="Une demande existante")
        login("moi@test.fr")
        html = client.get("/demandes?q=zzzzintrouvable").get_data(as_text=True)
        assert "Aucune demande ne correspond" in html

    def test_filtres_demandeur_simplifies(self, client, create_user, login):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        html = client.get("/demandes").get_data(as_text=True)
        assert "Rechercher dans mes demandes" in html
        assert "Action requise" in html
        assert "Toutes les priorités" not in html
        assert "Tous les types" not in html
        assert "Toutes les périodes" not in html
        assert "<th>Type</th>" not in html
        assert "<th>Priorité</th>" not in html

    def test_groupes_demandeur(self, client, create_user, create_demande, login):
        user_id = create_user(email="moi@test.fr")
        create_demande(demandeur_id=user_id, titre="Mon brouillon", statut=Status.BROUILLON)
        create_demande(demandeur_id=user_id, titre="Demande envoyée", statut=Status.SOUMISE)
        create_demande(demandeur_id=user_id, titre="Demande analysée", statut=Status.EN_ANALYSE)
        create_demande(demandeur_id=user_id, titre="Demande à compléter", statut=Status.A_CLARIFIER)
        create_demande(demandeur_id=user_id, titre="Demande acceptée", statut=Status.APPROUVEE)
        create_demande(demandeur_id=user_id, titre="Demande refusée", statut=Status.REFUSEE)
        login("moi@test.fr")

        brouillons = client.get("/demandes?groupe=brouillons").get_data(as_text=True)
        assert "Mon brouillon" in brouillons
        assert "Demande envoyée" not in brouillons

        en_cours = client.get("/demandes?groupe=en_cours").get_data(as_text=True)
        assert "Demande envoyée" in en_cours
        assert "Demande analysée" in en_cours
        assert "Demande à compléter" not in en_cours
        assert "Demande acceptée" not in en_cours

        action = client.get("/demandes?groupe=action").get_data(as_text=True)
        assert "Demande à compléter" in action
        assert "Demande envoyée" not in action

        terminees = client.get("/demandes?groupe=terminees").get_data(as_text=True)
        assert "Demande acceptée" in terminees
        assert "Demande refusée" in terminees
        assert "Demande envoyée" not in terminees

    def test_libelles_statuts_demandeur(self, client, create_user, create_demande, login):
        user_id = create_user(email="moi@test.fr")
        create_demande(demandeur_id=user_id, titre="Demande envoyée", statut=Status.SOUMISE)
        create_demande(demandeur_id=user_id, titre="Demande à compléter", statut=Status.A_CLARIFIER)
        create_demande(demandeur_id=user_id, titre="Demande acceptée", statut=Status.APPROUVEE)
        login("moi@test.fr")
        html = client.get("/demandes").get_data(as_text=True)
        assert "Envoyée" in html
        assert "Complément demandé" in html
        assert "Acceptée" in html
        assert ">Soumise<" not in html
        assert ">À clarifier<" not in html
        assert ">Approuvée<" not in html

    def test_formulaire_demande_simplifie(self, client, create_user, login):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        html = client.get("/demandes/nouvelle").get_data(as_text=True)
        assert "Options avancées" in html
        assert "Des valeurs par défaut sont proposées" in html


class TestTableauDeBord:
    def test_stats_reelles_et_brouillons(self, client, create_user, create_demande, login):
        user_id = create_user(email="moi@test.fr")
        create_demande(demandeur_id=user_id, titre="Brouillon perso", statut=Status.BROUILLON)
        create_demande(demandeur_id=user_id, titre="En attente", statut=Status.SOUMISE)
        create_demande(demandeur_id=user_id, titre="Validée", statut=Status.APPROUVEE)
        login("moi@test.fr")
        html = client.get("/").get_data(as_text=True)
        assert "Brouillon perso" in html
        assert "En attente" in html
        assert "Validée" in html
        assert "Mes demandes récentes" in html
        assert "Demandes en cours" in html
        assert "Demandes traitées" in html
        assert "Envoyée" in html
        assert "Acceptée" in html

    def test_dashboard_sans_demande(self, client, create_user, login):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        html = client.get("/").get_data(as_text=True)
        assert "Vous n'avez pas encore de demande" in html
        assert "Créer ma première demande" in html
