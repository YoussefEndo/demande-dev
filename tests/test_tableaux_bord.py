import html as html_lib
import re
from datetime import date, datetime, timedelta

from app.extensions import db
from app.models import (
    AuditAction,
    AuditLog,
    DevelopmentRequest,
    Livrable,
    LivrableStatut,
    LivrableVersion,
    Notification,
    Priority,
    Projet,
    ProjetStatus,
    Role,
    Status,
    Tache,
    TachePriority,
    TacheStatut,
)
from tests.test_projets import affecter_dev, creer_projet, jeton_page


def valeur_stat(html, label):
    html = html_lib.unescape(html)
    motif = (
        r'<p class="stat-value">(\d+)</p>\s*'
        r'<p class="stat-label">' + re.escape(label) + r"</p>"
    )
    resultat = re.search(motif, html)
    assert resultat, f"Indicateur introuvable : {label}"
    return int(resultat.group(1))


def creer_tache(
    app,
    projet_id,
    titre,
    statut=TacheStatut.A_FAIRE,
    assigne_id=None,
    date_limite=None,
    bloque=False,
    blocage_motif=None,
):
    with app.app_context():
        tache = Tache(
            projet_id=projet_id,
            titre=titre,
            statut=statut,
            priorite=TachePriority.NORMALE,
            assigne_id=assigne_id,
            date_limite=date_limite,
            bloque=bloque,
            blocage_motif=blocage_motif,
        )
        db.session.add(tache)
        db.session.commit()
        return tache.id


def creer_livrable(app, projet_id, auteur_id, titre, statuts):
    with app.app_context():
        livrable = Livrable(projet_id=projet_id, titre=titre, auteur_id=auteur_id)
        db.session.add(livrable)
        db.session.flush()
        for numero, statut in enumerate(statuts, start=1):
            db.session.add(
                LivrableVersion(
                    livrable_id=livrable.id,
                    numero=numero,
                    description=f"Version {numero}",
                    auteur_id=auteur_id,
                    statut=statut,
                )
            )
        db.session.commit()
        return livrable.id


def ajouter_notification(app, user_id, message, lien=None):
    with app.app_context():
        db.session.add(Notification(user_id=user_id, message=message, lien=lien))
        db.session.commit()


def ajouter_audit(app, demande_id, user_id, action, projet_id=None, commentaire=None):
    with app.app_context():
        db.session.add(
            AuditLog(
                demande_id=demande_id,
                projet_id=projet_id,
                user_id=user_id,
                action=action,
                commentaire=commentaire,
            )
        )
        db.session.commit()


def demandes_par_statut(app):
    with app.app_context():
        rows = db.session.execute(
            db.select(DevelopmentRequest.statut, db.func.count()).group_by(
                DevelopmentRequest.statut
            )
        ).all()
        return dict(rows)


class TestDashboardResponsable:
    def test_indicateurs_reels_et_activite(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="client@test.fr")
        responsable_id = create_user(
            email="resp@test.fr", role=Role.RESPONSABLE_IT
        )
        dev_id = create_user(
            email="dev@test.fr", nom="Karl Dev", role=Role.DEVELOPPEUR
        )

        soumise = create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE, titre="Soumise")
        a_clarifier = create_demande(
            demandeur_id=demandeur_id, statut=Status.A_CLARIFIER, titre="À clarifier"
        )
        refusee = create_demande(demandeur_id=demandeur_id, statut=Status.REFUSEE, titre="Refusée")
        approuvees = [
            create_demande(
                demandeur_id=demandeur_id,
                statut=Status.APPROUVEE,
                titre=f"Approuvée {index}",
            )
            for index in range(4)
        ]

        projet_actif = creer_projet(
            app, approuvees[0], responsable_id, nom="Projet actif",
            statut=ProjetStatus.EN_DEVELOPPEMENT,
        )
        creer_projet(
            app, approuvees[1], responsable_id, nom="Projet bloqué",
            statut=ProjetStatus.BLOQUE,
        )
        creer_projet(
            app, approuvees[2], responsable_id, nom="Projet en pause",
            statut=ProjetStatus.EN_PAUSE,
        )
        projet_cloture = creer_projet(
            app, approuvees[3], responsable_id, nom="Projet clôturé",
            statut=ProjetStatus.CLOTURE,
        )
        affecter_dev(app, projet_actif, dev_id)

        creer_tache(
            app, projet_actif, "Tâche en retard", assigne_id=dev_id,
            date_limite=date.today() - timedelta(days=2),
        )
        creer_tache(
            app, projet_actif, "Tâche à venir", assigne_id=dev_id,
            date_limite=date.today() + timedelta(days=2),
        )
        creer_tache(
            app, projet_actif, "Tâche terminée en retard",
            statut=TacheStatut.TERMINE, assigne_id=dev_id,
            date_limite=date.today() - timedelta(days=5),
        )
        creer_tache(
            app, projet_cloture, "Tâche projet clôturé", assigne_id=dev_id,
            date_limite=date.today() - timedelta(days=5),
        )

        creer_livrable(
            app, projet_actif, dev_id, "Livrable à valider",
            [LivrableStatut.EN_ATTENTE],
        )
        creer_livrable(
            app, projet_actif, dev_id, "Livrable corrigé",
            [LivrableStatut.EN_ATTENTE, LivrableStatut.A_CORRIGER],
        )
        creer_livrable(
            app, projet_actif, dev_id, "Livrable accepté",
            [LivrableStatut.ACCEPTE],
        )
        creer_livrable(
            app, projet_cloture, dev_id, "Livrable projet clôturé",
            [LivrableStatut.EN_ATTENTE],
        )

        ajouter_audit(
            app, soumise, demandeur_id, AuditAction.SOUMISSION,
            commentaire="Demande soumise pour analyse.",
        )
        ajouter_audit(
            app, approuvees[0], responsable_id, AuditAction.CREATION_PROJET,
            projet_id=projet_actif,
        )

        login("resp@test.fr")
        html = client.get("/").get_data(as_text=True)

        assert valeur_stat(html, "Demandes totales") == 7
        assert valeur_stat(html, "En attente d'analyse") == 1
        assert valeur_stat(html, "À clarifier") == 1
        assert valeur_stat(html, "Approuvées") == 4
        assert valeur_stat(html, "Refusées") == 1
        assert valeur_stat(html, "Projets en cours") == 1
        assert valeur_stat(html, "Projets bloqués") == 1
        assert valeur_stat(html, "Projets en pause") == 1
        assert valeur_stat(html, "Projets clôturés") == 1
        assert valeur_stat(html, "Tâches en retard") == 1
        assert valeur_stat(html, "Livrables à valider") == 1
        assert "Création du projet" in html
        assert "Demande soumise pour analyse." in html
        assert "Livrable à valider" in html
        assert "Livrable corrigé" not in html
        assert "Tâche en retard" in html
        assert "Charge des développeurs" in html
        assert "Karl Dev" in html
        assert "2 tâche(s) active(s)" in html
        assert "1 en retard" in html

    def test_filtres_projets_valides_et_invalides(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="client@test.fr")
        responsable_id = create_user(
            email="resp@test.fr", role=Role.RESPONSABLE_IT
        )
        dev1 = create_user(email="dev1@test.fr", role=Role.DEVELOPPEUR)
        dev2 = create_user(email="dev2@test.fr", role=Role.DEVELOPPEUR)

        demandes = [
            create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
            for _ in range(3)
        ]
        alpha = creer_projet(
            app, demandes[0], responsable_id, nom="Projet Alpha",
            statut=ProjetStatus.PLANIFIE, priorite=Priority.HAUTE,
        )
        beta = creer_projet(
            app, demandes[1], responsable_id, nom="Projet Beta",
            statut=ProjetStatus.EN_DEVELOPPEMENT, priorite=Priority.BASSE,
        )
        gamma = creer_projet(
            app, demandes[2], responsable_id, nom="Projet Gamma",
            statut=ProjetStatus.EN_PAUSE, priorite=Priority.HAUTE,
        )
        affecter_dev(app, alpha, dev1)
        affecter_dev(app, gamma, dev1)
        affecter_dev(app, beta, dev2)
        with app.app_context():
            projet_beta = db.session.get(Projet, beta)
            projet_beta.created_at = datetime.now() - timedelta(days=40)
            db.session.commit()

        login("resp@test.fr")

        html = client.get("/?statut=PLANIFIE").get_data(as_text=True)
        assert "Projet Alpha" in html
        assert "Projet Beta" not in html
        assert "Projet Gamma" not in html

        html = client.get("/?priorite=BASSE").get_data(as_text=True)
        assert "Projet Beta" in html
        assert "Projet Alpha" not in html

        html = client.get(f"/?developpeur={dev1}").get_data(as_text=True)
        assert "Projet Alpha" in html
        assert "Projet Gamma" in html
        assert "Projet Beta" not in html

        html = client.get("/?periode=7").get_data(as_text=True)
        assert "Projet Alpha" in html
        assert "Projet Gamma" in html
        assert "Projet Beta" not in html

        html = client.get(
            "/?statut=PIRATE&priorite=INCONNUE&periode=999&developpeur=abc"
        ).get_data(as_text=True)
        assert "Projet Alpha" in html
        assert "Projet Beta" in html
        assert "Projet Gamma" in html

        html = client.get("/?statut=CLOTURE").get_data(as_text=True)
        assert "Aucun projet ne correspond aux filtres." in html

    def test_etat_vide(self, client, create_user, login):
        create_user(email="resp@test.fr", role=Role.RESPONSABLE_IT)
        login("resp@test.fr")
        html = client.get("/").get_data(as_text=True)
        assert "Aucune demande en attente de traitement." in html
        assert "Aucun projet ne correspond aux filtres." in html
        assert "Aucune tâche en retard." in html
        assert "Aucun livrable en attente de validation." in html
        assert "Aucun événement enregistré." in html


class TestDashboardDeveloppeur:
    def test_isolation_projets_taches_livrables_et_notifications(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="client@test.fr")
        responsable_id = create_user(
            email="resp@test.fr", role=Role.RESPONSABLE_IT
        )
        dev1 = create_user(email="dev1@test.fr", role=Role.DEVELOPPEUR)
        dev2 = create_user(email="dev2@test.fr", role=Role.DEVELOPPEUR)

        demande1 = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        demande2 = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        projet1 = creer_projet(
            app, demande1, responsable_id, nom="Projet Dev Un",
            statut=ProjetStatus.EN_DEVELOPPEMENT,
        )
        projet2 = creer_projet(
            app, demande2, responsable_id, nom="Projet Dev Deux",
            statut=ProjetStatus.EN_DEVELOPPEMENT,
        )
        affecter_dev(app, projet1, dev1)
        affecter_dev(app, projet2, dev2)

        tache_dev1 = creer_tache(
            app, projet1, "Tâche secrète dev1", assigne_id=dev1,
            date_limite=date.today() - timedelta(days=1),
        )
        creer_tache(app, projet1, "Tâche bloquée dev1", assigne_id=dev1, bloque=True,
                    blocage_motif="Accès manquant")
        creer_tache(app, projet2, "Tâche secrète dev2", assigne_id=dev2)
        creer_livrable(
            app, projet1, dev1, "Livrable projet un", [LivrableStatut.EN_ATTENTE]
        )
        creer_livrable(
            app, projet2, dev2, "Livrable projet deux", [LivrableStatut.EN_ATTENTE]
        )
        ajouter_notification(app, dev1, "Notification pour dev1")
        ajouter_notification(app, dev2, "Notification pour dev2")

        login("dev1@test.fr")
        html = client.get("/").get_data(as_text=True)

        assert valeur_stat(html, "Projets affectés") == 1
        assert valeur_stat(html, "Tâches à faire") == 2
        assert valeur_stat(html, "Tâches en retard") == 1
        assert valeur_stat(html, "Tâches bloquées") == 1
        assert "Projet Dev Un" in html
        assert "Projet Dev Deux" not in html
        assert "Tâche secrète dev1" in html
        assert "Tâche secrète dev2" not in html
        assert f"/projets/{projet1}#tache-{tache_dev1}" in html
        assert "Livrable projet un" in html
        assert "Livrable projet deux" not in html
        assert "Notification pour dev1" in html
        assert "Notification pour dev2" not in html

    def test_etat_vide(self, client, create_user, login):
        create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
        login("dev@test.fr")
        html = client.get("/").get_data(as_text=True)
        assert "Aucun projet ne vous est affecté pour le moment." in html
        assert "Aucune tâche ne vous est assignée." in html
        assert "Aucune tâche en retard." in html
        assert "Aucune tâche bloquée." in html
        assert "Aucun livrable à traiter." in html
        assert "Aucune notification." in html


class TestDashboardDemandeur:
    def test_isolation_et_progression(self, client, app, create_user, create_demande, login):
        demandeur1 = create_user(email="client1@test.fr", nom="Client Un")
        demandeur2 = create_user(email="client2@test.fr", nom="Client Deux")
        responsable_id = create_user(
            email="resp@test.fr", role=Role.RESPONSABLE_IT
        )
        dev_id = create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)

        brouillon = create_demande(
            demandeur_id=demandeur1, statut=Status.BROUILLON, titre="Mon brouillon"
        )
        a_clarifier = create_demande(
            demandeur_id=demandeur1, statut=Status.A_CLARIFIER, titre="Ma clarification"
        )
        soumise = create_demande(
            demandeur_id=demandeur1, statut=Status.SOUMISE, titre="Ma demande soumise"
        )
        approuvee = create_demande(
            demandeur_id=demandeur1, statut=Status.APPROUVEE, titre="Ma demande approuvée"
        )
        demande_autre = create_demande(
            demandeur_id=demandeur2, statut=Status.SOUMISE, titre="Demande privée autre"
        )

        projet1 = creer_projet(
            app, approuvee, responsable_id, nom="Projet Client Un",
            statut=ProjetStatus.EN_DEVELOPPEMENT,
        )
        projet2 = creer_projet(
            app, demande_autre, responsable_id, nom="Projet Client Deux",
            statut=ProjetStatus.EN_DEVELOPPEMENT,
        )
        affecter_dev(app, projet1, dev_id)
        affecter_dev(app, projet2, dev_id)

        for index in range(4):
            creer_tache(
                app, projet1, f"Tâche {index}",
                statut=TacheStatut.TERMINE if index < 2 else TacheStatut.A_FAIRE,
                assigne_id=dev_id,
            )
        creer_tache(app, projet2, "Tâche autre client", assigne_id=dev_id)

        creer_livrable(
            app, projet1, dev_id, "Livrable à valider client un",
            [LivrableStatut.ACCEPTE],
        )
        creer_livrable(
            app, projet2, dev_id, "Livrable à valider client deux",
            [LivrableStatut.ACCEPTE],
        )
        ajouter_notification(app, demandeur1, "Notification client un")
        ajouter_notification(app, demandeur2, "Notification client deux")

        login("client1@test.fr")
        html = client.get("/").get_data(as_text=True)

        assert valeur_stat(html, "Demandes en cours") == 2
        assert valeur_stat(html, "Demandes traitées") == 1
        assert valeur_stat(html, "Projets actifs") == 1
        assert "1 brouillon à terminer" in html
        assert "1 demande à compléter" in html
        assert "1 livrable à valider" in html
        assert "Projet Client Un" in html
        assert "Projet Client Deux" not in html
        assert "50 %" in html
        assert "2 / 4" in html
        assert f"/projets/{projet1}" in html
        assert f"/demandes/{brouillon}" in html
        assert f"/demandes/{a_clarifier}" in html
        assert f"/demandes/{soumise}" in html
        assert "Ma clarification" in html
        assert "Demande privée autre" not in html
        assert "Livrable à valider client un" in html
        assert "Livrable à valider client deux" not in html
        assert "Notification client un" not in html
        assert "Notification client deux" not in html
        assert "Complément demandé" in html
        assert "Envoyée" in html
        assert "Acceptée" in html

    def test_aucune_donnee(self, client, create_user, login):
        create_user(email="client@test.fr")
        login("client@test.fr")
        html = client.get("/").get_data(as_text=True)
        assert "Vous n'avez pas encore de demande." in html
        assert "Créer ma première demande" in html
        assert "Demandes en cours" not in html
        assert "Aucun brouillon en cours." not in html
        assert "Aucun projet pour le moment." not in html
        assert "Aucune demande à clarifier." not in html
        assert "Aucun livrable en attente de votre validation." not in html
        assert "Aucune notification." not in html


class TestDashboardAdmin:
    def test_statistiques_globales_et_activite(
        self, client, app, create_user, create_demande, login
    ):
        admin_id = create_user(nom="Alice Admin", email="admin@test.fr", role=Role.ADMIN)
        demandeur_id = create_user(email="client@test.fr")
        create_user(email="client2@test.fr")
        responsable_id = create_user(
            email="resp@test.fr", role=Role.RESPONSABLE_IT
        )
        create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)

        demandes = [
            create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE),
            create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE),
            create_demande(demandeur_id=demandeur_id, statut=Status.REFUSEE),
        ]
        creer_projet(
            app, demandes[1], responsable_id, nom="Projet admin actif",
            statut=ProjetStatus.EN_DEVELOPPEMENT,
        )
        creer_projet(
            app, demandes[2], responsable_id, nom="Projet admin clôturé",
            statut=ProjetStatus.CLOTURE,
        )
        ajouter_audit(
            app, demandes[0], demandeur_id, AuditAction.SOUMISSION,
            commentaire="Activité visible admin.",
        )

        login("admin@test.fr")
        html = client.get("/").get_data(as_text=True)

        assert valeur_stat(html, "Utilisateurs") == 5
        assert valeur_stat(html, "Demandes") == 3
        assert valeur_stat(html, "Projets") == 2
        assert valeur_stat(html, "Projets clôturés") == 1
        assert re.search(r"<span>Demandeur</span>\s*<strong>2</strong>", html)
        assert re.search(r"<span>Responsable IT</span>\s*<strong>1</strong>", html)
        assert re.search(r"<span>Développeur</span>\s*<strong>1</strong>", html)
        assert re.search(r"<span>Administrateur</span>\s*<strong>1</strong>", html)
        assert re.search(r"<span>Soumise</span>\s*<strong>1</strong>", html)
        assert re.search(r"<span>Approuvée</span>\s*<strong>1</strong>", html)
        assert re.search(r"<span>Refusée</span>\s*<strong>1</strong>", html)
        assert "Activité visible admin." in html
        assert "Soumission de la demande" in html

    def test_etat_vide(self, client, create_user, login):
        create_user(email="admin@test.fr", role=Role.ADMIN)
        login("admin@test.fr")
        html = client.get("/").get_data(as_text=True)
        assert "Aucune demande enregistrée." in html
        assert "Aucun projet enregistré." in html
        assert "Aucune activité enregistrée." in html
        assert re.search(r"<span>Administrateur</span>\s*<strong>1</strong>", html)

    def test_admin_ne_recoit_pas_de_droits_metier_supplementaires(
        self, client, app, create_user, create_demande, login
    ):
        admin_id = create_user(email="admin@test.fr", role=Role.ADMIN)
        demandeur_id = create_user(email="client@test.fr")
        responsable_id = create_user(
            email="resp@test.fr", role=Role.RESPONSABLE_IT
        )
        dev_id = create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
        demande_id = create_demande(
            demandeur_id=demandeur_id, statut=Status.APPROUVEE
        )
        projet_id = creer_projet(app, demande_id, responsable_id)
        affecter_dev(app, projet_id, dev_id)
        livrable_id = creer_livrable(
            app, projet_id, dev_id, "Livrable admin",
            [LivrableStatut.EN_ATTENTE],
        )

        login("admin@test.fr")
        assert client.get(f"/projets/{projet_id}").status_code == 200
        assert client.get(f"/projets/{projet_id}/livrables/nouveau").status_code == 404
        response = client.post(
            f"/livrables/{livrable_id}/validation",
            data={
                "csrf_token": jeton_page(client, f"/livrables/{livrable_id}"),
                "decision": "ACCEPTER",
                "commentaire": "",
            },
        )
        assert response.status_code == 403
        with app.app_context():
            version = db.session.execute(
                db.select(LivrableVersion).where(
                    LivrableVersion.livrable_id == livrable_id
                )
            ).scalar_one()
            assert version.statut == LivrableStatut.EN_ATTENTE
