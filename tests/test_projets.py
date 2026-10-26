import re
from datetime import date

from app.extensions import db
from app.models import (
    AuditAction,
    AuditLog,
    DevelopmentRequest,
    Priority,
    Projet,
    ProjetStatus,
    Role,
    Status,
    User,
)


def jeton_page(client, url="/"):
    html = client.get(url).get_data(as_text=True)
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    assert match, f"Jeton CSRF introuvable sur {url}"
    return match.group(1)


def deconnecter(client):
    client.post("/deconnexion", data={"csrf_token": jeton_page(client, "/")})


def projet_en_base(app, projet_id):
    from sqlalchemy.orm import selectinload

    with app.app_context():
        return (
            db.session.execute(
                db.select(Projet)
                .options(
                    selectinload(Projet.equipe),
                    selectinload(Projet.demande).selectinload(DevelopmentRequest.cahier),
                )
                .where(Projet.id == projet_id)
            )
            .scalar_one()
        )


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
                "demande_id": entree.demande_id,
            }
            for entree in entrees
        ]


def creer_projet(
    app,
    demande_id,
    responsable_id,
    nom="Projet de test",
    statut=ProjetStatus.A_PLANIFIER,
    priorite=Priority.MOYENNE,
):
    with app.app_context():
        projet = Projet(
            nom=nom,
            description="Description courte.",
            demande_id=demande_id,
            statut=statut,
            priorite=priorite,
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


def post_projet(client, url, token_url, **donnees):
    payload = {"csrf_token": jeton_page(client, token_url)}
    payload.update(donnees)
    return client.post(url, data=payload, follow_redirects=True)


class TestConversion:
    def test_page_creation_preremplie(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(
            demandeur_id=demandeur_id,
            titre="Portail de suivi des livraisons",
            description="Description initiale de la demande.",
            statut=Status.APPROUVEE,
            priorite=Priority.HAUTE,
        )
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        html = client.get(f"/projets/nouveau/{demande_id}").get_data(as_text=True)
        assert "Créer le projet" in html
        assert 'value="Portail de suivi des livraisons"' in html
        assert "Description initiale de la demande." in html
        assert "Les dates prévues sont facultatives" in html

    def test_creation_projet_depuis_demande_approuvee(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(
            demandeur_id=demandeur_id,
            titre="Portail de suivi des livraisons",
            statut=Status.APPROUVEE,
        )
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = client.post(
            f"/projets/nouveau/{demande_id}",
            data={
                "csrf_token": jeton_page(client, f"/projets/nouveau/{demande_id}"),
                "nom": "Portail logistique interne",
                "description": "Suivi des livraisons pour les équipes.",
                "priorite": Priority.HAUTE,
                "date_debut_prevue": "",
                "date_fin_prevue": "",
                "submit": "Créer le projet",
            },
        )
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/projets/1")

        with app.app_context():
            projet = db.session.execute(db.select(Projet)).scalar_one()
        assert projet.reference == "PRJ-0001"
        assert projet.nom == "Portail logistique interne"
        assert projet.description == "Suivi des livraisons pour les équipes."
        assert projet.statut == ProjetStatus.A_PLANIFIER
        assert projet.priorite == Priority.HAUTE
        assert projet.demande_id == demande_id
        assert projet.responsable_id == responsable_id
        assert projet.date_debut_prevue is None
        assert projet.date_fin_prevue is None

    def test_creation_avec_dates_prevues(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        client.post(
            f"/projets/nouveau/{demande_id}",
            data={
                "csrf_token": jeton_page(client, f"/projets/nouveau/{demande_id}"),
                "nom": "Projet avec dates",
                "description": "",
                "priorite": Priority.MOYENNE,
                "date_debut_prevue": "2026-11-02",
                "date_fin_prevue": "2026-12-15",
                "submit": "Créer le projet",
            },
        )
        with app.app_context():
            projet = db.session.execute(db.select(Projet)).scalar_one()
        assert projet.date_debut_prevue == date(2026, 11, 2)
        assert projet.date_fin_prevue == date(2026, 12, 15)

    def test_audit_de_creation(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        client.post(
            f"/projets/nouveau/{demande_id}",
            data={
                "csrf_token": jeton_page(client, f"/projets/nouveau/{demande_id}"),
                "nom": "Projet audite",
                "description": "",
                "priorite": Priority.MOYENNE,
                "date_debut_prevue": "",
                "date_fin_prevue": "",
                "submit": "Créer le projet",
            },
        )
        audit = audit_projet_en_base(app, 1)
        assert len(audit) == 1
        assert audit[0]["action"] == AuditAction.CREATION_PROJET
        assert audit[0]["nouveau"] == ProjetStatus.A_PLANIFIER
        assert audit[0]["demande_id"] == demande_id
        assert audit[0]["user_id"] == responsable_id

    def test_refus_demande_soumise(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_projet(
            client,
            f"/projets/nouveau/{demande_id}",
            f"/demandes/{demande_id}",
            nom="Projet interdit",
            description="",
            priorite=Priority.MOYENNE,
        )
        assert "peut être convertie en projet" in response.get_data(as_text=True)
        with app.app_context():
            assert db.session.execute(db.select(Projet)).scalars().all() == []

    def test_refus_demande_en_analyse(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.EN_ANALYSE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = client.get(f"/projets/nouveau/{demande_id}", follow_redirects=True)
        assert "peut être convertie en projet" in response.get_data(as_text=True)

    def test_refus_demande_refusee(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.REFUSEE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = client.get(f"/projets/nouveau/{demande_id}", follow_redirects=True)
        assert "peut être convertie en projet" in response.get_data(as_text=True)

    def test_refus_si_deja_convertie(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        projet_id = creer_projet(app, demande_id, responsable_id)
        login("responsable@test.fr")

        response = client.get(f"/projets/nouveau/{demande_id}", follow_redirects=True)
        html = response.get_data(as_text=True)
        assert "déjà été convertie en projet" in html
        with app.app_context():
            assert len(db.session.execute(db.select(Projet)).scalars().all()) == 1
        assert response.request.path == f"/projets/{projet_id}"

    def test_dates_inversees_refusees(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_projet(
            client,
            f"/projets/nouveau/{demande_id}",
            f"/projets/nouveau/{demande_id}",
            nom="Projet dates inversées",
            description="",
            priorite=Priority.MOYENNE,
            date_debut_prevue="2026-12-15",
            date_fin_prevue="2026-11-02",
        )
        assert "postérieure à la date de début" in response.get_data(as_text=True)
        with app.app_context():
            assert db.session.execute(db.select(Projet)).scalars().all() == []

    def test_nom_trop_court_refuse(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_projet(
            client,
            f"/projets/nouveau/{demande_id}",
            f"/projets/nouveau/{demande_id}",
            nom="Abc",
            description="",
            priorite=Priority.MOYENNE,
        )
        assert "entre 5 et 150" in response.get_data(as_text=True)

    def test_brouillon_inaccessible_403(self, client, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.BROUILLON)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")
        assert client.get(f"/projets/nouveau/{demande_id}").status_code == 403

    def test_creation_reservee_au_responsable(self, client, create_user, create_demande, login):
        for email, role in [
            ("demandeur@test.fr", Role.DEMANDEUR),
            ("dev@test.fr", Role.DEVELOPPEUR),
            ("admin@test.fr", Role.ADMIN),
        ]:
            user_id = create_user(email=email, role=role)
            demande_id = create_demande(demandeur_id=user_id, statut=Status.APPROUVEE)
            login(email)
            assert client.get(f"/projets/nouveau/{demande_id}").status_code == 403
            deconnecter(client)


class TestLiaison:
    def test_lien_demande_projet(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        projet_id = creer_projet(app, demande_id, responsable_id)

        with app.app_context():
            demande = db.session.get(DevelopmentRequest, demande_id)
            projet = db.session.get(Projet, projet_id)
            assert demande.projet is not None
            assert demande.projet.id == projet_id
            assert projet.demande.id == demande_id

    def test_cahier_lie_via_la_demande(self, client, app, create_user, create_demande, login):
        from datetime import datetime

        from app.models import BesoinResume, CahierCharges, CahierStatut, ResumeStatut

        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        projet_id = creer_projet(app, demande_id, responsable_id)

        with app.app_context():
            from app.models import ChatConversation

            conversation = ChatConversation(user_id=demandeur_id, titre="Conversation")
            db.session.add(conversation)
            db.session.flush()
            resume = BesoinResume(
                conversation_id=conversation.id,
                demande_id=demande_id,
                contenu="Résumé.",
                statut=ResumeStatut.CONFIRME,
                confirmed_at=datetime.now(),
            )
            db.session.add(resume)
            db.session.flush()
            cahier = CahierCharges(
                demande_id=demande_id,
                resume_id=resume.id,
                auteur_id=demandeur_id,
                statut=CahierStatut.CONFIRME,
                numero_version=1,
            )
            db.session.add(cahier)
            db.session.commit()
            cahier_id = cahier.id

        login("responsable@test.fr")
        html = client.get(f"/projets/{projet_id}").get_data(as_text=True)
        assert f"/cahiers/{cahier_id}" in html
        check_projet = projet_en_base(app, projet_id)
        assert check_projet.demande.cahier.id == cahier_id


class TestPermissions:
    def test_liste_responsable_voit_tout(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        d2 = create_user(email="d2@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        creer_projet(app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id, nom="Projet A")
        creer_projet(app, create_demande(demandeur_id=d2, statut=Status.APPROUVEE), responsable_id, nom="Projet B")
        login("responsable@test.fr")

        html = client.get("/projets").get_data(as_text=True)
        assert "Projet A" in html and "Projet B" in html

    def test_liste_admin_voit_tout(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        creer_projet(app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id, nom="Projet A")
        create_user(email="admin@test.fr", role=Role.ADMIN)
        login("admin@test.fr")

        html = client.get("/projets").get_data(as_text=True)
        assert "Projet A" in html

    def test_liste_demandeur_voit_seulement_ses_projets(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        d2 = create_user(email="d2@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        creer_projet(app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id, nom="Projet de d1")
        creer_projet(app, create_demande(demandeur_id=d2, statut=Status.APPROUVEE), responsable_id, nom="Projet de d2")
        login("d1@test.fr")

        html = client.get("/projets").get_data(as_text=True)
        assert "Projet de d1" in html
        assert "Projet de d2" not in html

    def test_liste_developpeur_voit_ses_affectations(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        dev_id = create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
        projet_affecte = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id, nom="Projet affecté"
        )
        creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id, nom="Projet non affecté"
        )
        affecter_dev(app, projet_affecte, dev_id)
        login("dev@test.fr")

        html = client.get("/projets").get_data(as_text=True)
        assert "Projet affecté" in html
        assert "Projet non affecté" not in html

    def test_detail_par_role(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        d2 = create_user(email="d2@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        dev_affecte = create_user(email="dev1@test.fr", role=Role.DEVELOPPEUR)
        create_user(email="dev2@test.fr", role=Role.DEVELOPPEUR)
        create_user(email="admin@test.fr", role=Role.ADMIN)
        demande_id = create_demande(demandeur_id=d1, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, responsable_id)
        affecter_dev(app, projet_id, dev_affecte)

        login("responsable@test.fr")
        assert client.get(f"/projets/{projet_id}").status_code == 200
        deconnecter(client)
        login("admin@test.fr")
        assert client.get(f"/projets/{projet_id}").status_code == 200
        deconnecter(client)
        login("d1@test.fr")
        assert client.get(f"/projets/{projet_id}").status_code == 200
        deconnecter(client)
        login("d2@test.fr")
        assert client.get(f"/projets/{projet_id}").status_code == 403
        deconnecter(client)
        login("dev1@test.fr")
        assert client.get(f"/projets/{projet_id}").status_code == 200
        deconnecter(client)
        login("dev2@test.fr")
        assert client.get(f"/projets/{projet_id}").status_code == 403

    def test_vues_demandeur_simplifiees(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet_id = creer_projet(
            app, demande_id, responsable_id, nom="Projet du demandeur",
            statut=ProjetStatus.EN_DEVELOPPEMENT,
        )

        login("demandeur@test.fr")
        liste = client.get("/projets").get_data(as_text=True)
        assert "Mes projets" in liste
        assert "Projet du demandeur" in liste
        assert "Tous les développeurs" not in liste
        assert "Toutes les priorités" not in liste

        detail = client.get(f"/projets/{projet_id}").get_data(as_text=True)
        assert "Avancement du projet" in detail
        assert "Livrables" in detail
        assert "Tableau Kanban" not in detail
        assert "Équipe de développement" not in detail

    def test_modification_reservee_au_responsable(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
        create_user(email="admin@test.fr", role=Role.ADMIN)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )

        for email in ("d1@test.fr", "dev@test.fr", "admin@test.fr"):
            login(email)
            assert client.get(f"/projets/{projet_id}/modifier").status_code == 403
            deconnecter(client)

    def test_statut_reserve_au_responsable(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        create_user(email="admin@test.fr", role=Role.ADMIN)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )

        login("admin@test.fr")
        response = client.post(
            f"/projets/{projet_id}/statut",
            data={"csrf_token": jeton_page(client, f"/projets/{projet_id}"), "statut": ProjetStatus.PLANIFIE},
        )
        assert response.status_code == 403
        deconnecter(client)
        login("d1@test.fr")
        response = client.post(
            f"/projets/{projet_id}/statut",
            data={"csrf_token": jeton_page(client, f"/projets/{projet_id}"), "statut": ProjetStatus.PLANIFIE},
        )
        assert response.status_code == 403


class TestEquipe:
    def test_affectation_developpeur(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        dev_id = create_user(email="dev@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )
        login("responsable@test.fr")

        response = post_projet(
            client,
            f"/projets/{projet_id}/equipe",
            f"/projets/{projet_id}",
            developpeur_id=str(dev_id),
        )
        html = response.get_data(as_text=True)
        assert "Karl Dev a été affecté" in html
        assert "Karl Dev" in html

        projet = projet_en_base(app, projet_id)
        assert [membre.id for membre in projet.equipe] == [dev_id]

        audit = audit_projet_en_base(app, projet_id)
        assert audit[-1]["action"] == AuditAction.AFFECTATION_DEVELOPPEUR
        assert audit[-1]["commentaire"] == "Karl Dev"
        assert audit[-1]["user_id"] == responsable_id

    def test_affectation_refusee_pour_non_developpeur(
        self, client, app, create_user, create_demande, login
    ):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        autre_demandeur = create_user(email="d2@test.fr")
        admin_id = create_user(email="admin@test.fr", role=Role.ADMIN)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )
        login("responsable@test.fr")

        for user_id in (autre_demandeur, responsable_id, admin_id):
            response = post_projet(
                client,
                f"/projets/{projet_id}/equipe",
                f"/projets/{projet_id}",
                developpeur_id=str(user_id),
            )
            assert "rôle Développeur" in response.get_data(as_text=True)

        projet = projet_en_base(app, projet_id)
        assert projet.equipe == []
        assert audit_projet_en_base(app, projet_id) == []

    def test_affectation_en_double_ignoree(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        dev_id = create_user(email="dev@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )
        affecter_dev(app, projet_id, dev_id)
        login("responsable@test.fr")

        response = post_projet(
            client,
            f"/projets/{projet_id}/equipe",
            f"/projets/{projet_id}",
            developpeur_id=str(dev_id),
        )
        assert "déjà affecté" in response.get_data(as_text=True)
        projet = projet_en_base(app, projet_id)
        assert len(projet.equipe) == 1

    def test_retrait_developpeur(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        dev_id = create_user(email="dev@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )
        affecter_dev(app, projet_id, dev_id)
        login("responsable@test.fr")

        response = post_projet(
            client, f"/projets/{projet_id}/equipe/{dev_id}/retirer", f"/projets/{projet_id}"
        )
        assert "a été retiré du projet" in response.get_data(as_text=True)
        projet = projet_en_base(app, projet_id)
        assert projet.equipe == []

        audit = audit_projet_en_base(app, projet_id)
        assert audit[-1]["action"] == AuditAction.DESAFFECTATION_DEVELOPPEUR
        assert audit[-1]["commentaire"] == "Karl Dev"

    def test_retrait_non_membre_refuse(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        dev_id = create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )
        login("responsable@test.fr")

        response = post_projet(
            client, f"/projets/{projet_id}/equipe/{dev_id}/retirer", f"/projets/{projet_id}"
        )
        assert "n'est pas affecté" in response.get_data(as_text=True) or "n&#39;est pas affecté" in response.get_data(as_text=True)
        assert audit_projet_en_base(app, projet_id) == []

    def test_affectation_id_invalide(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )
        login("responsable@test.fr")

        response = post_projet(
            client, f"/projets/{projet_id}/equipe", f"/projets/{projet_id}", developpeur_id="abc"
        )
        assert "Sélectionnez un développeur" in response.get_data(as_text=True)

        response = post_projet(
            client, f"/projets/{projet_id}/equipe", f"/projets/{projet_id}", developpeur_id="9999"
        )
        assert "rôle Développeur" in response.get_data(as_text=True)


class TestStatuts:
    def test_transition_valide_et_audit(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )
        login("responsable@test.fr")

        response = post_projet(
            client,
            f"/projets/{projet_id}/statut",
            f"/projets/{projet_id}",
            statut=ProjetStatus.PLANIFIE,
        )
        assert "maintenant « Planifié »" in response.get_data(as_text=True)
        assert projet_en_base(app, projet_id).statut == ProjetStatus.PLANIFIE

        audit = audit_projet_en_base(app, projet_id)
        assert audit[-1]["action"] == AuditAction.TRANSITION_PROJET
        assert audit[-1]["ancien"] == ProjetStatus.A_PLANIFIER
        assert audit[-1]["nouveau"] == ProjetStatus.PLANIFIE

    def test_transition_invalide_bloquee(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )
        login("responsable@test.fr")

        response = post_projet(
            client,
            f"/projets/{projet_id}/statut",
            f"/projets/{projet_id}",
            statut=ProjetStatus.LIVRE,
        )
        assert "Transition impossible" in response.get_data(as_text=True)
        assert projet_en_base(app, projet_id).statut == ProjetStatus.A_PLANIFIER
        assert audit_projet_en_base(app, projet_id) == []

    def test_statut_inconnu_bloque(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )
        login("responsable@test.fr")

        response = post_projet(
            client,
            f"/projets/{projet_id}/statut",
            f"/projets/{projet_id}",
            statut="TERMINE",
        )
        assert "Transition impossible" in response.get_data(as_text=True)
        assert projet_en_base(app, projet_id).statut == ProjetStatus.A_PLANIFIER

    def test_cloture_terminale(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        projet_id = creer_projet(
            app,
            create_demande(demandeur_id=d1, statut=Status.APPROUVEE),
            responsable_id,
            statut=ProjetStatus.LIVRE,
        )
        login("responsable@test.fr")

        post_projet(
            client, f"/projets/{projet_id}/statut", f"/projets/{projet_id}", statut=ProjetStatus.CLOTURE
        )
        assert projet_en_base(app, projet_id).statut == ProjetStatus.CLOTURE

        response = post_projet(
            client, f"/projets/{projet_id}/statut", f"/projets/{projet_id}", statut=ProjetStatus.PLANIFIE
        )
        assert "Transition impossible" in response.get_data(as_text=True)
        assert projet_en_base(app, projet_id).statut == ProjetStatus.CLOTURE

    def test_reprise_apres_pause(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )
        login("responsable@test.fr")

        post_projet(
            client, f"/projets/{projet_id}/statut", f"/projets/{projet_id}", statut=ProjetStatus.EN_PAUSE
        )
        post_projet(
            client,
            f"/projets/{projet_id}/statut",
            f"/projets/{projet_id}",
            statut=ProjetStatus.EN_DEVELOPPEMENT,
        )
        assert projet_en_base(app, projet_id).statut == ProjetStatus.EN_DEVELOPPEMENT


class TestModification:
    def test_modifier_projet(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )
        login("responsable@test.fr")

        response = client.post(
            f"/projets/{projet_id}/modifier",
            data={
                "csrf_token": jeton_page(client, f"/projets/{projet_id}/modifier"),
                "nom": "Nouveau nom du projet",
                "description": "Nouvelle description courte.",
                "priorite": Priority.CRITIQUE,
                "date_debut_prevue": "2026-11-02",
                "date_fin_prevue": "2026-12-15",
                "submit": "Enregistrer les modifications",
            },
        )
        assert response.status_code == 302
        projet = projet_en_base(app, projet_id)
        assert projet.nom == "Nouveau nom du projet"
        assert projet.priorite == Priority.CRITIQUE
        assert projet.date_fin_prevue == date(2026, 12, 15)

    def test_dates_inversees_refusees_modification(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )
        login("responsable@test.fr")

        response = post_projet(
            client,
            f"/projets/{projet_id}/modifier",
            f"/projets/{projet_id}/modifier",
            nom="Nom inchangé ici",
            description="",
            priorite=Priority.MOYENNE,
            date_debut_prevue="2026-12-15",
            date_fin_prevue="2026-11-02",
        )
        assert "postérieure à la date de début" in response.get_data(as_text=True)
        assert projet_en_base(app, projet_id).date_debut_prevue is None


class TestHistoriqueAudit:
    def test_historique_projet_affiche_les_actions(self, client, app, create_user, create_demande, login):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        dev_id = create_user(email="dev@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        projet_id = creer_projet(
            app, create_demande(demandeur_id=d1, statut=Status.APPROUVEE), responsable_id
        )
        with app.app_context():
            db.session.add(
                AuditLog(
                    demande_id=1,
                    projet_id=projet_id,
                    user_id=responsable_id,
                    action=AuditAction.CREATION_PROJET,
                    nouveau_statut=ProjetStatus.A_PLANIFIER,
                )
            )
            db.session.commit()
        login("responsable@test.fr")
        post_projet(
            client,
            f"/projets/{projet_id}/statut",
            f"/projets/{projet_id}",
            statut=ProjetStatus.PLANIFIE,
        )
        post_projet(
            client, f"/projets/{projet_id}/equipe", f"/projets/{projet_id}", developpeur_id=str(dev_id)
        )

        html = client.get(f"/projets/{projet_id}").get_data(as_text=True)
        assert "Création du projet" in html
        assert "Changement de statut du projet" in html
        assert "Développeur affecté au projet" in html
        assert "Karl Dev" in html
        assert "À planifier" in html and "Planifié" in html

    def test_historique_demande_exclut_les_actions_projet(
        self, client, app, create_user, create_demande, login
    ):
        d1 = create_user(email="d1@test.fr")
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        dev_id = create_user(email="dev@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR)
        demande_id = create_demande(demandeur_id=d1, statut=Status.APPROUVEE)
        projet_id = creer_projet(app, demande_id, responsable_id)
        with app.app_context():
            db.session.add(
                AuditLog(
                    demande_id=demande_id,
                    projet_id=projet_id,
                    user_id=responsable_id,
                    action=AuditAction.CREATION_PROJET,
                    nouveau_statut=ProjetStatus.A_PLANIFIER,
                )
            )
            db.session.commit()
        affecter_dev(app, projet_id, dev_id)

        login("d1@test.fr")
        html = client.get(f"/demandes/{demande_id}").get_data(as_text=True)
        assert "Voir le projet" in html
        assert "Création du projet" not in html
        assert "Développeur affecté au projet" not in html

    def test_bouton_creation_projet_sur_demande_approuvee(
        self, client, app, create_user, create_demande, login
    ):
        d1 = create_user(email="d1@test.fr")
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        demande_id = create_demande(demandeur_id=d1, statut=Status.APPROUVEE)
        login("responsable@test.fr")

        html = client.get(f"/demandes/{demande_id}").get_data(as_text=True)
        assert "Créer le projet" in html

        deconnecter(client)
        login("d1@test.fr")
        html = client.get(f"/demandes/{demande_id}").get_data(as_text=True)
        assert "Créer le projet" not in html
