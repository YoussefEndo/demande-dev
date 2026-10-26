import re
from datetime import date, datetime, timedelta

from app.extensions import db
from app.models import (
    DevelopmentRequest,
    Priority,
    Projet,
    ProjetStatus,
    Role,
    Status,
    Tache,
    TachePriority,
    TacheStatut,
)
from tests.test_projets import affecter_dev, creer_projet, deconnecter


def creer_tache(
    app,
    projet_id,
    titre,
    description="Description de la tâche.",
    statut=TacheStatut.A_FAIRE,
    priorite=TachePriority.NORMALE,
    assigne_id=None,
    date_limite=None,
    bloque=False,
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
            bloque=bloque,
        )
        db.session.add(tache)
        db.session.commit()
        return tache.id


def dater_projet(app, projet_id, jours):
    with app.app_context():
        projet = db.session.get(Projet, projet_id)
        projet.created_at = datetime.now() - timedelta(days=jours)
        db.session.commit()


def creer_projets(app, create_user, create_demande, nombre, prefixe="Projet"):
    demandeur_id = create_user(email="projets@test.fr")
    responsable_id = create_user(
        email="responsable-projets@test.fr", role=Role.RESPONSABLE_IT
    )
    ids = []
    for index in range(1, nombre + 1):
        demande_id = create_demande(
            demandeur_id=demandeur_id, statut=Status.APPROUVEE
        )
        ids.append(
            creer_projet(
                app,
                demande_id,
                responsable_id,
                nom=f"{prefixe} {index:02d}",
                statut=ProjetStatus.PLANIFIE,
            )
        )
    return ids


class TestRechercheGlobale:
    def test_navigation_demandeur_simplifiee(self, client, create_user, login):
        create_user(email="demandeur@test.fr")
        login("demandeur@test.fr")
        html = client.get("/").get_data(as_text=True)
        assert 'action="/recherche"' not in html
        assert 'href="/taches"' not in html
        assert 'href="/recherche"' not in html
        assert 'href="/projets"' in html
        assert 'href="/assistant"' in html
        assert "Mes projets" in html
        assert "Aide" in html

    def test_navigation_it_inchangee(self, client, create_user, login):
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")
        html = client.get("/").get_data(as_text=True)
        assert 'action="/recherche"' in html
        assert 'href="/taches"' in html
        assert 'href="/recherche"' in html
        assert 'href="/notifications"' in html

    def test_recherche_demandes_par_titre_reference_description(
        self, client, create_user, create_demande, login
    ):
        user_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(
            demandeur_id=user_id,
            titre="Portail de facturation",
            description="Refonte complète des écrans clients.",
        )
        create_demande(demandeur_id=user_id, titre="Autre sujet")

        login("demandeur@test.fr")
        for terme in ("facturation", "DD-0001", "écrans"):
            html = client.get(f"/recherche?q={terme}").get_data(as_text=True)
            assert "Portail de facturation" in html
            assert f"/demandes/{demande_id}" in html
            assert "Autre sujet" not in html

    def test_recherche_projets_par_nom_reference_et_description(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        responsable_id = create_user(
            email="responsable@test.fr", role=Role.RESPONSABLE_IT
        )
        demande_id = create_demande(
            demandeur_id=demandeur_id, statut=Status.APPROUVEE
        )
        projet_id = creer_projet(
            app,
            demande_id,
            responsable_id,
            nom="Espace client mobile",
        )
        with app.app_context():
            projet = db.session.get(Projet, projet_id)
            projet.description = "Refonte du parcours de connexion."
            db.session.commit()
            reference = projet.reference

        login("demandeur@test.fr")
        for terme in ("Espace client", reference, "connexion", "Utilisateur%20Test"):
            html = client.get(f"/recherche?q={terme}").get_data(as_text=True)
            assert "Espace client mobile" in html
            assert f"/projets/{projet_id}" in html

    def test_recherche_taches_par_titre_description_projet_et_assigne(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        responsable_id = create_user(
            email="responsable@test.fr", role=Role.RESPONSABLE_IT
        )
        dev_id = create_user(
            nom="Nina Dev", email="nina@test.fr", role=Role.DEVELOPPEUR
        )
        demande_id = create_demande(
            demandeur_id=demandeur_id, statut=Status.APPROUVEE
        )
        projet_id = creer_projet(
            app, demande_id, responsable_id, nom="Projet Tâches"
        )
        affecter_dev(app, projet_id, dev_id)
        tache_id = creer_tache(
            app,
            projet_id,
            "Intégrer le paiement",
            description="Brancher le prestataire de paiement.",
            assigne_id=dev_id,
        )
        with app.app_context():
            reference = db.session.get(Projet, projet_id).reference

        login("demandeur@test.fr")
        for terme in ("paiement", "prestataire", reference, "Nina"):
            html = client.get(f"/recherche?q={terme}").get_data(as_text=True)
            assert "Intégrer le paiement" in html
            assert f"#tache-{tache_id}" in html

    def test_recherche_utilisateurs_reservee_admin(
        self, client, create_user, login
    ):
        create_user(email="admin@test.fr", role=Role.ADMIN)
        create_user(
            nom="Zoé Martin",
            email="zoe.martin@test.fr",
            username="zoe.martin",
            role=Role.DEVELOPPEUR,
        )
        login("admin@test.fr")
        html = client.get("/recherche?q=zoe").get_data(as_text=True)
        assert "Utilisateurs (1)" in html
        assert "Zoé Martin" in html
        assert "zoe.martin" in html
        assert "/administration/utilisateurs?q=zoe.martin" in html

        html = client.get("/recherche?q=zoe.martin%40test.fr").get_data(as_text=True)
        assert "Zoé Martin" in html

    def test_non_admin_ne_peut_pas_rechercher_utilisateurs(
        self, client, create_user, login
    ):
        create_user(
            nom="Zoé Martin",
            email="zoe@test.fr",
            username="zoe.martin",
            role=Role.DEVELOPPEUR,
        )
        create_user(email="demandeur@test.fr", role=Role.DEMANDEUR)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)

        login("demandeur@test.fr")
        html = client.get("/recherche?q=zoe").get_data(as_text=True)
        assert "Zoé Martin" not in html
        assert "Aucun résultat" in html

        deconnecter(client)
        login("responsable@test.fr")
        html = client.get("/recherche?q=zoe").get_data(as_text=True)
        assert "Zoé Martin" not in html
        assert "Aucun résultat" in html

    def test_developpeur_ne_voit_que_ses_projets_et_taches(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        responsable_id = create_user(
            email="responsable@test.fr", role=Role.RESPONSABLE_IT
        )
        dev1 = create_user(email="dev1@test.fr", role=Role.DEVELOPPEUR)
        dev2 = create_user(email="dev2@test.fr", role=Role.DEVELOPPEUR)

        demande_id = create_demande(
            demandeur_id=demandeur_id,
            titre="Demande secrète Alpha",
            statut=Status.APPROUVEE,
        )
        projet1 = creer_projet(
            app, demande_id, responsable_id, nom="Projet Alpha accessible"
        )
        demande2 = create_demande(
            demandeur_id=demandeur_id, statut=Status.APPROUVEE
        )
        projet2 = creer_projet(
            app, demande2, responsable_id, nom="Projet Alpha interdit"
        )
        affecter_dev(app, projet1, dev1)
        affecter_dev(app, projet2, dev2)
        creer_tache(app, projet1, "Tâche Alpha accessible")
        creer_tache(app, projet2, "Tâche Alpha interdite")

        login("dev1@test.fr")
        html = client.get("/recherche?q=Alpha").get_data(as_text=True)
        assert "Projet Alpha accessible" in html
        assert "Tâche Alpha accessible" in html
        assert "Projet Alpha interdit" not in html
        assert "Tâche Alpha interdite" not in html
        assert "Demande secrète Alpha" not in html

    def test_demandeur_ne_voit_que_ses_donnees(
        self, client, app, create_user, create_demande, login
    ):
        d1 = create_user(email="d1@test.fr")
        d2 = create_user(email="d2@test.fr")
        responsable_id = create_user(
            email="responsable@test.fr", role=Role.RESPONSABLE_IT
        )
        demande1 = create_demande(
            demandeur_id=d1, titre="Demande Partage un", statut=Status.APPROUVEE
        )
        demande2 = create_demande(
            demandeur_id=d2, titre="Demande Partage deux", statut=Status.APPROUVEE
        )
        projet1 = creer_projet(
            app, demande1, responsable_id, nom="Projet Partage un"
        )
        projet2 = creer_projet(
            app, demande2, responsable_id, nom="Projet Partage deux"
        )
        creer_tache(app, projet1, "Tâche Partage un")
        creer_tache(app, projet2, "Tâche Partage deux")

        login("d1@test.fr")
        html = client.get("/recherche?q=Partage").get_data(as_text=True)
        assert "Demande Partage un" in html
        assert "Projet Partage un" in html
        assert "Tâche Partage un" in html
        assert "Demande Partage deux" not in html
        assert "Projet Partage deux" not in html
        assert "Tâche Partage deux" not in html

    def test_brouillons_des_autres_invisibles(
        self, client, create_user, create_demande, login
    ):
        create_user(email="d1@test.fr")
        d2 = create_user(email="d2@test.fr")
        create_demande(
            demandeur_id=d2,
            titre="Brouillon ultra confidentiel",
            statut=Status.BROUILLON,
        )
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        create_user(email="admin@test.fr", role=Role.ADMIN)

        for identifiant in ("responsable@test.fr", "admin@test.fr"):
            login(identifiant)
            html = client.get("/recherche?q=confidentiel").get_data(as_text=True)
            assert "Brouillon ultra confidentiel" not in html
            assert "Aucun résultat" in html
            deconnecter(client)

    def test_recherche_sans_resultat_et_terme_vide(self, client, create_user, login):
        create_user(email="demandeur@test.fr")
        login("demandeur@test.fr")
        html = client.get("/recherche?q=zzzzintrouvable").get_data(as_text=True)
        assert "Aucun résultat ne correspond à « zzzzintrouvable »." in html

        html = client.get("/recherche").get_data(as_text=True)
        assert "Saisissez un terme pour lancer une recherche globale." in html

    def test_jokers_recherches_comme_des_caracteres_litteraux(
        self, client, create_user, create_demande, login
    ):
        user_id = create_user(email="demandeur@test.fr")
        create_demande(demandeur_id=user_id, titre="Demande normale")
        login("demandeur@test.fr")
        for terme in ("%", "_"):
            html = client.get(f"/recherche?q={terme}").get_data(as_text=True)
            assert "Demande normale" not in html
            assert "Aucun résultat" in html

    def test_total_recherche_coherent_avec_la_liste(
        self, client, create_user, create_demande, login
    ):
        user_id = create_user(email="demandeur@test.fr")
        for index in range(3):
            create_demande(
                demandeur_id=user_id, titre=f"Rapport mensuel {index}"
            )
        create_demande(demandeur_id=user_id, titre="Sujet sans rapport")
        login("demandeur@test.fr")

        html = client.get("/recherche?q=Rapport%20mensuel").get_data(as_text=True)
        assert "3 résultat(s) pour « Rapport mensuel »." in html
        assert "Demandes (3)" in html

        html = client.get("/demandes?q=Rapport%20mensuel").get_data(as_text=True)
        assert "3 demande(s) au total." in html

    def test_pages_recherche_et_taches_protegees(self, client):
        for url in ("/recherche", "/taches"):
            response = client.get(url)
            assert response.status_code == 302
            assert "/connexion" in response.headers["Location"]


class TestFiltresAvances:
    def test_filtres_demandes_combines_et_invalides(
        self, client, app, create_user, create_demande, login
    ):
        d1 = create_user(email="d1@test.fr", nom="Client Un")
        d2 = create_user(email="d2@test.fr", nom="Client Deux")
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)

        cible = create_demande(
            demandeur_id=d1,
            titre="Cible combinée",
            statut=Status.SOUMISE,
            priorite=Priority.HAUTE,
        )
        autre_priorite = create_demande(
            demandeur_id=d1,
            titre="Mauvaise priorité",
            statut=Status.SOUMISE,
            priorite=Priority.BASSE,
        )
        autre_demandeur = create_demande(
            demandeur_id=d2,
            titre="Mauvais demandeur",
            statut=Status.SOUMISE,
            priorite=Priority.HAUTE,
        )
        ancienne = create_demande(
            demandeur_id=d1,
            titre="Demande ancienne",
            statut=Status.SOUMISE,
            priorite=Priority.HAUTE,
        )
        with app.app_context():
            demande = db.session.get(DevelopmentRequest, ancienne)
            demande.created_at = datetime.now() - timedelta(days=40)
            db.session.commit()

        login("responsable@test.fr")
        html = client.get(
            f"/demandes?statut=SOUMISE&priorite=HAUTE&periode=7&demandeur={d1}"
        ).get_data(as_text=True)
        assert "Cible combinée" in html
        assert "Mauvaise priorité" not in html
        assert "Mauvais demandeur" not in html
        assert "Demande ancienne" not in html
        assert 'value="SOUMISE" selected' in html
        assert 'value="HAUTE" selected' in html

        html = client.get(
            "/demandes?statut=INVALIDE&priorite=INVALIDE&periode=999&demandeur=abc"
        ).get_data(as_text=True)
        for titre in (
            "Cible combinée",
            "Mauvaise priorité",
            "Mauvais demandeur",
            "Demande ancienne",
        ):
            assert titre in html

    def test_demandeur_ne_peut_pas_filtrer_sur_un_autre_demandeur(
        self, client, create_user, create_demande, login
    ):
        d1 = create_user(email="d1@test.fr")
        d2 = create_user(email="d2@test.fr")
        create_demande(demandeur_id=d1, titre="Ma demande visible")
        create_demande(demandeur_id=d2, titre="Demande autre utilisateur")
        login("d1@test.fr")
        html = client.get(f"/demandes?demandeur={d2}").get_data(as_text=True)
        assert "Ma demande visible" in html
        assert "Demande autre utilisateur" not in html

    def test_filtres_projets_combines_et_invalides(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        responsable_id = create_user(
            email="responsable@test.fr", role=Role.RESPONSABLE_IT
        )
        dev1 = create_user(email="dev1@test.fr", role=Role.DEVELOPPEUR)
        dev2 = create_user(email="dev2@test.fr", role=Role.DEVELOPPEUR)
        demandes = [
            create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
            for _ in range(3)
        ]
        cible = creer_projet(
            app, demandes[0], responsable_id, nom="Projet cible",
            statut=ProjetStatus.PLANIFIE, priorite=Priority.HAUTE,
        )
        creer_projet(
            app, demandes[1], responsable_id, nom="Projet priorité basse",
            statut=ProjetStatus.PLANIFIE, priorite=Priority.BASSE,
        )
        ancien = creer_projet(
            app, demandes[2], responsable_id, nom="Projet ancien",
            statut=ProjetStatus.PLANIFIE, priorite=Priority.HAUTE,
        )
        affecter_dev(app, cible, dev1)
        affecter_dev(app, ancien, dev1)
        dater_projet(app, ancien, 40)

        login("responsable@test.fr")
        html = client.get(
            f"/projets?statut=PLANIFIE&priorite=HAUTE&developpeur={dev1}&periode=7"
        ).get_data(as_text=True)
        assert "Projet cible" in html
        assert "Projet priorité basse" not in html
        assert "Projet ancien" not in html
        assert 'value="PLANIFIE" selected' in html
        assert 'value="HAUTE" selected' in html

        html = client.get(
            f"/projets?statut=INVALIDE&priorite=INVALIDE&developpeur=abc&periode=999"
        ).get_data(as_text=True)
        assert "Projet cible" in html
        assert "Projet priorité basse" in html
        assert "Projet ancien" in html
        assert "dev2@test.fr" not in html

    def test_filtres_taches_combines_retard_et_bloquee(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        responsable_id = create_user(
            email="responsable@test.fr", role=Role.RESPONSABLE_IT
        )
        dev1 = create_user(email="dev1@test.fr", role=Role.DEVELOPPEUR)
        dev2 = create_user(email="dev2@test.fr", role=Role.DEVELOPPEUR)
        demande_id = create_demande(
            demandeur_id=demandeur_id, statut=Status.APPROUVEE
        )
        projet_id = creer_projet(app, demande_id, responsable_id, nom="Projet Tâches")
        affecter_dev(app, projet_id, dev1)
        affecter_dev(app, projet_id, dev2)

        cible = creer_tache(
            app, projet_id, "Tâche cible", priorite=TachePriority.HAUTE,
            assigne_id=dev1, date_limite=date.today() + timedelta(days=2),
        )
        bloquee = creer_tache(
            app, projet_id, "Tâche bloquée", priorite=TachePriority.HAUTE,
            assigne_id=dev2, date_limite=date.today() - timedelta(days=2),
            bloque=True,
        )
        retard = creer_tache(
            app, projet_id, "Tâche en retard", statut=TacheStatut.EN_COURS,
            assigne_id=dev1, date_limite=date.today() - timedelta(days=1),
        )
        terminee = creer_tache(
            app, projet_id, "Tâche terminée", statut=TacheStatut.TERMINE,
            assigne_id=dev1, date_limite=date.today() - timedelta(days=3),
        )
        demande_close = create_demande(
            demandeur_id=demandeur_id, statut=Status.APPROUVEE
        )
        projet_close = creer_projet(
            app, demande_close, responsable_id, nom="Projet clôturé",
            statut=ProjetStatus.CLOTURE,
        )
        late_close = creer_tache(
            app, projet_close, "Tâche projet clôturé",
            date_limite=date.today() - timedelta(days=2),
        )

        login("responsable@test.fr")
        html = client.get(
            f"/taches?statut=A_FAIRE&priorite=HAUTE&assigne={dev1}"
            f"&date_limite={(date.today() + timedelta(days=3)).isoformat()}"
        ).get_data(as_text=True)
        assert "Tâche cible" in html
        assert "Tâche bloquée" not in html
        assert "Tâche en retard" not in html
        assert f"#tache-{cible}" in html

        html = client.get("/taches?retard=1").get_data(as_text=True)
        assert "Tâche bloquée" in html
        assert "Tâche en retard" in html
        assert "Tâche terminée" not in html
        assert "Tâche projet clôturé" not in html
        assert f"#tache-{bloquee}" in html
        assert f"#tache-{retard}" in html
        assert f"#tache-{terminee}" not in html
        assert f"#tache-{late_close}" not in html

        html = client.get("/taches?bloquee=1").get_data(as_text=True)
        assert "Tâche bloquée" in html
        assert "Tâche cible" not in html

        html = client.get(
            "/taches?statut=INVALIDE&priorite=INVALIDE&assigne=abc&date_limite=invalide"
        ).get_data(as_text=True)
        for titre in ("Tâche cible", "Tâche bloquée", "Tâche en retard", "Tâche terminée"):
            assert titre in html

    def test_recherche_dans_les_listes_projets_et_taches(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        responsable_id = create_user(
            email="responsable@test.fr", role=Role.RESPONSABLE_IT
        )
        demandes = [
            create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
            for _ in range(2)
        ]
        projet1 = creer_projet(
            app, demandes[0], responsable_id, nom="Portail fournisseur"
        )
        creer_projet(app, demandes[1], responsable_id, nom="Autre projet")
        creer_tache(
            app, projet1, "Connecter le fournisseur",
            description="Intégration de l'API fournisseur.",
        )
        creer_tache(app, projet1, "Tâche sans rapport")

        login("responsable@test.fr")
        html = client.get("/projets?q=fournisseur").get_data(as_text=True)
        assert "Portail fournisseur" in html
        assert "Autre projet" not in html

        html = client.get("/taches?q=Connecter").get_data(as_text=True)
        assert "Connecter le fournisseur" in html
        assert "Tâche sans rapport" not in html

    def test_liens_reinitialisation(self, client, create_user, login):
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")
        for url, cible in (
            ("/demandes?statut=SOUMISE", "/demandes"),
            ("/projets?statut=PLANIFIE", "/projets"),
            ("/taches?retard=1", "/taches"),
        ):
            html = client.get(url).get_data(as_text=True)
            assert "Réinitialiser" in html
            assert f'href="{cible}"' in html


class TestPagination:
    def test_pagination_demandes_conserve_les_filtres(
        self, client, create_user, create_demande, login
    ):
        user_id = create_user(email="demandeur@test.fr")
        for index in range(1, 26):
            create_demande(
                demandeur_id=user_id,
                titre=f"Demande {index:02d}",
                statut=Status.SOUMISE,
            )
        login("demandeur@test.fr")

        html = client.get("/demandes?statut=SOUMISE&page=1").get_data(as_text=True)
        assert "25 demande(s) au total." in html
        assert "page 1 sur 2" in html
        assert "Demande 25" in html
        assert "Demande 01" not in html
        lien = re.search(r'href="(/demandes\?[^"]*page=2[^"]*)"', html)
        assert lien and "statut=SOUMISE" in lien.group(1)

        html = client.get("/demandes?statut=SOUMISE&page=2").get_data(as_text=True)
        assert "page 2 sur 2" in html
        assert "Demande 01" in html
        assert "Demande 25" not in html

    def test_pagination_projets_conserve_les_filtres(
        self, client, app, create_user, create_demande, login
    ):
        creer_projets(app, create_user, create_demande, 22)
        login("responsable-projets@test.fr")

        html = client.get("/projets?statut=PLANIFIE&page=1").get_data(as_text=True)
        assert "22 projet(s) au total." in html
        assert "page 1 sur 2" in html
        assert "Projet 22" in html
        assert "Projet 01" not in html
        lien = re.search(r'href="(/projets\?[^"]*page=2[^"]*)"', html)
        assert lien and "statut=PLANIFIE" in lien.group(1)

        html = client.get("/projets?statut=PLANIFIE&page=2").get_data(as_text=True)
        assert "page 2 sur 2" in html
        assert "Projet 01" in html

    def test_pagination_taches_conserve_les_filtres(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        responsable_id = create_user(
            email="responsable@test.fr", role=Role.RESPONSABLE_IT
        )
        dev_id = create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
        demande_id = create_demande(
            demandeur_id=demandeur_id, statut=Status.APPROUVEE
        )
        projet_id = creer_projet(app, demande_id, responsable_id, nom="Projet paginé")
        affecter_dev(app, projet_id, dev_id)
        for index in range(1, 26):
            creer_tache(
                app,
                projet_id,
                f"Tâche {index:02d}",
                assigne_id=dev_id,
                date_limite=date.today() + timedelta(days=1),
            )

        login("responsable@test.fr")
        html = client.get(
            f"/taches?statut=A_FAIRE&assigne={dev_id}&page=1"
        ).get_data(as_text=True)
        assert "25 tâche(s) au total." in html
        assert "page 1 sur 2" in html
        assert "Tâche 25" in html
        assert "Tâche 01" not in html
        lien = re.search(r'href="(/taches\?[^"]*page=2[^"]*)"', html)
        assert lien and "assigne=" in lien.group(1)

        html = client.get(
            f"/taches?statut=A_FAIRE&assigne={dev_id}&page=2"
        ).get_data(as_text=True)
        assert "page 2 sur 2" in html
        assert "Tâche 01" in html
        assert "Tâche 25" not in html

    def test_pages_invalides_et_resultats_vides(
        self, client, create_user, create_demande, login
    ):
        user_id = create_user(email="demandeur@test.fr")
        for index in range(1, 26):
            create_demande(demandeur_id=user_id, titre=f"Demande {index:02d}")
        login("demandeur@test.fr")

        html = client.get("/demandes?page=abc").get_data(as_text=True)
        assert "page 1 sur 2" in html
        assert "Demande 25" in html

        html = client.get("/demandes?page=0").get_data(as_text=True)
        assert "page 1 sur 2" in html

        html = client.get("/demandes?page=999").get_data(as_text=True)
        assert "page 2 sur 2" in html
        assert "Demande 01" in html
        assert "Demande 25" not in html

        html = client.get("/demandes?q=introuvable&page=5").get_data(as_text=True)
        assert "Aucune demande ne correspond à votre recherche." in html

    def test_filtre_utilisateurs_admin(self, client, create_user, login):
        create_user(email="admin@test.fr", role=Role.ADMIN)
        create_user(
            nom="Zoé Martin", email="zoe@test.fr", username="zoe.martin"
        )
        create_user(nom="Paul Durand", email="paul@test.fr", username="paul.durand")
        login("admin@test.fr")

        html = client.get("/administration/utilisateurs?q=zoe").get_data(as_text=True)
        assert "Zoé Martin" in html
        assert "Paul Durand" not in html
        assert "1 compte(s) enregistré(s)" in html

    def test_pagination_utilisateurs_admin(
        self, client, create_user, login
    ):
        create_user(email="admin@test.fr", role=Role.ADMIN)
        for index in range(1, 22):
            create_user(email=f"utilisateur{index:02d}@test.fr")
        login("admin@test.fr")

        html = client.get("/administration/utilisateurs?page=2").get_data(as_text=True)
        assert "22 compte(s) enregistré(s)" in html
        assert "page 2 sur 2" in html


class TestPermissionsListes:
    def test_liste_taches_par_role(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        autre_demandeur = create_user(email="autre@test.fr")
        responsable_id = create_user(
            email="responsable@test.fr", role=Role.RESPONSABLE_IT
        )
        dev_id = create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
        create_user(email="admin@test.fr", role=Role.ADMIN)

        demande1 = create_demande(
            demandeur_id=demandeur_id, statut=Status.APPROUVEE
        )
        demande2 = create_demande(
            demandeur_id=autre_demandeur, statut=Status.APPROUVEE
        )
        projet1 = creer_projet(app, demande1, responsable_id, nom="Projet visible")
        projet2 = creer_projet(app, demande2, responsable_id, nom="Projet caché")
        affecter_dev(app, projet1, dev_id)
        creer_tache(app, projet1, "Tâche visible")
        creer_tache(app, projet2, "Tâche cachée")

        login("demandeur@test.fr")
        html = client.get("/taches").get_data(as_text=True)
        assert "Tâche visible" in html
        assert "Tâche cachée" not in html
        deconnecter(client)

        login("dev@test.fr")
        html = client.get("/taches").get_data(as_text=True)
        assert "Tâche visible" in html
        assert "Tâche cachée" not in html
        deconnecter(client)

        login("responsable@test.fr")
        html = client.get("/taches").get_data(as_text=True)
        assert "Tâche visible" in html
        assert "Tâche cachée" in html
        deconnecter(client)

        login("admin@test.fr")
        html = client.get("/taches").get_data(as_text=True)
        assert "Tâche visible" in html
        assert "Tâche cachée" in html
