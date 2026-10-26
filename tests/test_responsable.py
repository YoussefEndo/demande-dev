import re
from datetime import datetime

from app.extensions import db
from app.models import (
    AuditAction,
    AuditLog,
    BesoinResume,
    CahierCharges,
    CahierStatut,
    DevelopmentRequest,
    Priority,
    RequestType,
    ResumeStatut,
    Role,
    Status,
)


def jeton_page(client, url="/"):
    html = client.get(url).get_data(as_text=True)
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    assert match, f"Jeton CSRF introuvable sur {url}"
    return match.group(1)


def deconnecter(client):
    client.post("/deconnexion", data={"csrf_token": jeton_page(client, "/")})


def demande_en_base(app, demande_id):
    with app.app_context():
        return db.session.get(DevelopmentRequest, demande_id)


def audit_en_base(app, demande_id):
    with app.app_context():
        entrees = (
            db.session.execute(
                db.select(AuditLog)
                .where(AuditLog.demande_id == demande_id)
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
                "created_at": entree.created_at,
            }
            for entree in entrees
        ]


def ajouter_resume_confirme(app, demande_id, conversation_id):
    with app.app_context():
        resume = BesoinResume(
            conversation_id=conversation_id,
            demande_id=demande_id,
            contenu="Résumé confirmé de test.",
            statut=ResumeStatut.CONFIRME,
            confirmed_at=datetime.now(),
        )
        db.session.add(resume)
        db.session.commit()
        return resume.id


def ajouter_cahier(app, demande_id, resume_id, auteur_id, statut=CahierStatut.CONFIRME):
    with app.app_context():
        confirme = statut == CahierStatut.CONFIRME
        cahier = CahierCharges(
            demande_id=demande_id,
            resume_id=resume_id,
            auteur_id=auteur_id,
            statut=statut,
            numero_version=1 if confirme else 0,
            confirme_par_id=auteur_id if confirme else None,
            confirmed_at=datetime.now() if confirme else None,
        )
        db.session.add(cahier)
        db.session.commit()
        return cahier.id


def rendre_approuvable(app, demande_id, demandeur_id, conversation_id):
    resume_id = ajouter_resume_confirme(app, demande_id, conversation_id)
    return ajouter_cahier(app, demande_id, resume_id, demandeur_id)


def post_responsable(client, url, token_url, **donnees):
    payload = {"csrf_token": jeton_page(client, token_url)}
    payload.update(donnees)
    return client.post(url, data=payload, follow_redirects=True)


class TestEspaceIT:
    def test_anonyme_redirige_vers_connexion(self, client):
        response = client.get("/responsable")
        assert response.status_code == 302
        assert "/connexion" in response.headers["Location"]

    def test_responsable_accede_et_voit_les_demandes_non_brouillon(
        self, client, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        create_demande(demandeur_id=demandeur_id, titre="Demande soumise visible", statut=Status.SOUMISE)
        create_demande(demandeur_id=demandeur_id, titre="Brouillon invisible", statut=Status.BROUILLON)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        html = client.get("/responsable").get_data(as_text=True)
        assert "Espace Responsable IT" in html
        assert "Demande soumise visible" in html
        assert "Brouillon invisible" not in html

    def test_admin_accede(self, client, create_user, login):
        create_user(email="admin@test.fr", role=Role.ADMIN)
        login("admin@test.fr")
        assert client.get("/responsable").status_code == 200

    def test_demandeur_403(self, client, create_user, login):
        create_user(email="demandeur@test.fr")
        login("demandeur@test.fr")
        assert client.get("/responsable").status_code == 403

    def test_developpeur_403(self, client, create_user, login):
        create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
        login("dev@test.fr")
        assert client.get("/responsable").status_code == 403

    def test_filtre_par_statut(self, client, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        create_demande(demandeur_id=demandeur_id, titre="Demande en attente", statut=Status.SOUMISE)
        create_demande(demandeur_id=demandeur_id, titre="Demande en analyse", statut=Status.EN_ANALYSE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        html = client.get("/responsable?statut=SOUMISE").get_data(as_text=True)
        assert "Demande en attente" in html
        assert "Demande en analyse" not in html

        html = client.get("/responsable?statut=EN_ANALYSE").get_data(as_text=True)
        assert "Demande en analyse" in html
        assert "Demande en attente" not in html

    def test_filtre_brouillon_ignore(self, client, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        create_demande(demandeur_id=demandeur_id, titre="Brouillon cache", statut=Status.BROUILLON)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        html = client.get("/responsable?statut=BROUILLON").get_data(as_text=True)
        assert "Brouillon cache" not in html


class TestTransitionsValides:
    def test_prise_en_analyse(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client, f"/responsable/demandes/{demande_id}/analyse", f"/demandes/{demande_id}"
        )
        assert "passée en analyse" in response.get_data(as_text=True)
        assert demande_en_base(app, demande_id).statut == Status.EN_ANALYSE

        audit = audit_en_base(app, demande_id)
        assert len(audit) == 1
        assert audit[0]["action"] == AuditAction.PRISE_EN_ANALYSE
        assert audit[0]["ancien"] == Status.SOUMISE
        assert audit[0]["nouveau"] == Status.EN_ANALYSE

    def test_clarification_enregistre_message(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.EN_ANALYSE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client,
            f"/responsable/demandes/{demande_id}/clarification",
            f"/demandes/{demande_id}",
            message="Merci de préciser le volume mensuel de commandes.",
        )
        assert "clarification a été demandée" in response.get_data(as_text=True)
        assert demande_en_base(app, demande_id).statut == Status.A_CLARIFIER

        audit = audit_en_base(app, demande_id)
        assert audit[-1]["action"] == AuditAction.CLARIFICATION
        assert audit[-1]["commentaire"] == "Merci de préciser le volume mensuel de commandes."
        assert audit[-1]["ancien"] == Status.EN_ANALYSE
        assert audit[-1]["nouveau"] == Status.A_CLARIFIER

    def test_renvoi_par_le_demandeur(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.A_CLARIFIER)
        login("demandeur@test.fr")

        response = post_responsable(client, f"/demandes/{demande_id}/soumettre", f"/demandes/{demande_id}")
        assert "renvoyée pour analyse" in response.get_data(as_text=True)

        demande = demande_en_base(app, demande_id)
        assert demande.statut == Status.SOUMISE
        assert demande.submitted_at is not None

        audit = audit_en_base(app, demande_id)
        assert audit[-1]["action"] == AuditAction.RENVOI
        assert audit[-1]["ancien"] == Status.A_CLARIFIER
        assert audit[-1]["nouveau"] == Status.SOUMISE
        assert audit[-1]["user_id"] == demandeur_id

    def test_approbation_avec_conditions(self, client, app, create_user, create_demande, create_conversation, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        conversation_id = create_conversation(user_id=demandeur_id)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.EN_ANALYSE)
        rendre_approuvable(app, demande_id, demandeur_id, conversation_id)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client, f"/responsable/demandes/{demande_id}/approbation", f"/demandes/{demande_id}"
        )
        assert "a été approuvée" in response.get_data(as_text=True)
        assert demande_en_base(app, demande_id).statut == Status.APPROUVEE

        audit = audit_en_base(app, demande_id)
        assert audit[-1]["action"] == AuditAction.APPROBATION
        assert audit[-1]["ancien"] == Status.EN_ANALYSE
        assert audit[-1]["nouveau"] == Status.APPROUVEE

    def test_refus_avec_justification(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.EN_ANALYSE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client,
            f"/responsable/demandes/{demande_id}/refus",
            f"/demandes/{demande_id}",
            justification="Le besoin sort du périmètre de l'équipe cette année.",
        )
        assert "a été refusée" in response.get_data(as_text=True)
        assert demande_en_base(app, demande_id).statut == Status.REFUSEE

        audit = audit_en_base(app, demande_id)
        assert audit[-1]["action"] == AuditAction.REFUS
        assert audit[-1]["commentaire"] == "Le besoin sort du périmètre de l'équipe cette année."

    def test_parcours_complet_avec_reprise_apres_renvoi(
        self, client, app, create_user, create_demande, create_conversation, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        conversation_id = create_conversation(user_id=demandeur_id)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.BROUILLON)
        rendre_approuvable(app, demande_id, demandeur_id, conversation_id)

        login("demandeur@test.fr")
        post_responsable(client, f"/demandes/{demande_id}/soumettre", f"/demandes/{demande_id}")
        deconnecter(client)

        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")
        post_responsable(client, f"/responsable/demandes/{demande_id}/analyse", f"/demandes/{demande_id}")
        post_responsable(
            client,
            f"/responsable/demandes/{demande_id}/clarification",
            f"/demandes/{demande_id}",
            message="Merci de préciser le délai souhaité.",
        )
        assert demande_en_base(app, demande_id).statut == Status.A_CLARIFIER
        deconnecter(client)

        login("demandeur@test.fr")
        post_responsable(client, f"/demandes/{demande_id}/soumettre", f"/demandes/{demande_id}")
        assert demande_en_base(app, demande_id).statut == Status.SOUMISE
        deconnecter(client)

        login("responsable@test.fr")
        post_responsable(client, f"/responsable/demandes/{demande_id}/analyse", f"/demandes/{demande_id}")
        response = post_responsable(
            client, f"/responsable/demandes/{demande_id}/approbation", f"/demandes/{demande_id}"
        )
        assert "a été approuvée" in response.get_data(as_text=True)
        assert demande_en_base(app, demande_id).statut == Status.APPROUVEE

        actions = [entree["action"] for entree in audit_en_base(app, demande_id)]
        assert actions == [
            AuditAction.SOUMISSION,
            AuditAction.PRISE_EN_ANALYSE,
            AuditAction.CLARIFICATION,
            AuditAction.RENVOI,
            AuditAction.PRISE_EN_ANALYSE,
            AuditAction.APPROBATION,
        ]


class TestTransitionsInvalides:
    def test_approbation_directe_depuis_soumise_bloquee(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client, f"/responsable/demandes/{demande_id}/approbation", f"/demandes/{demande_id}"
        )
        assert "Transition impossible" in response.get_data(as_text=True)
        assert demande_en_base(app, demande_id).statut == Status.SOUMISE
        assert audit_en_base(app, demande_id) == []

    def test_analyse_dun_brouillon_403(self, client, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.BROUILLON)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = client.post(
            f"/responsable/demandes/{demande_id}/analyse",
            data={"csrf_token": jeton_page(client, "/")},
        )
        assert response.status_code == 403

    def test_approbation_depuis_a_clarifier_bloquee(self, client, app, create_user, create_demande, create_conversation, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        conversation_id = create_conversation(user_id=demandeur_id)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.A_CLARIFIER)
        rendre_approuvable(app, demande_id, demandeur_id, conversation_id)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client, f"/responsable/demandes/{demande_id}/approbation", f"/demandes/{demande_id}"
        )
        assert "Transition impossible" in response.get_data(as_text=True)
        assert demande_en_base(app, demande_id).statut == Status.A_CLARIFIER
        assert audit_en_base(app, demande_id) == []

    def test_transition_depuis_approuvee_bloquee(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.APPROUVEE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client, f"/responsable/demandes/{demande_id}/analyse", f"/demandes/{demande_id}"
        )
        assert "Transition impossible" in response.get_data(as_text=True)
        assert demande_en_base(app, demande_id).statut == Status.APPROUVEE
        assert audit_en_base(app, demande_id) == []

    def test_transition_depuis_refusee_bloquee(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.REFUSEE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client,
            f"/responsable/demandes/{demande_id}/clarification",
            f"/demandes/{demande_id}",
            message="Merci de préciser.",
        )
        assert "Transition impossible" in response.get_data(as_text=True)
        assert demande_en_base(app, demande_id).statut == Status.REFUSEE
        assert audit_en_base(app, demande_id) == []

    def test_renvoi_demandeur_sans_clarification_403(
        self, client, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE)
        login("demandeur@test.fr")

        response = client.post(
            f"/demandes/{demande_id}/soumettre",
            data={"csrf_token": jeton_page(client, f"/demandes/{demande_id}")},
        )
        assert response.status_code == 403


class TestConditionsApprobation:
    def test_approbation_sans_resume_bloquee(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.EN_ANALYSE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client, f"/responsable/demandes/{demande_id}/approbation", f"/demandes/{demande_id}"
        )
        html = response.get_data(as_text=True)
        assert "Approbation impossible" in html
        assert "résumé du besoin confirmé" in html
        assert demande_en_base(app, demande_id).statut == Status.EN_ANALYSE
        assert audit_en_base(app, demande_id) == []

    def test_approbation_sans_cahier_bloquee(self, client, app, create_user, create_demande, create_conversation, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        conversation_id = create_conversation(user_id=demandeur_id)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.EN_ANALYSE)
        ajouter_resume_confirme(app, demande_id, conversation_id)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client, f"/responsable/demandes/{demande_id}/approbation", f"/demandes/{demande_id}"
        )
        html = response.get_data(as_text=True)
        assert "Approbation impossible" in html
        assert "cahier des charges est requis" in html
        assert demande_en_base(app, demande_id).statut == Status.EN_ANALYSE

    def test_approbation_avec_cahier_non_confirme_bloquee(
        self, client, app, create_user, create_demande, create_conversation, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        conversation_id = create_conversation(user_id=demandeur_id)
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.EN_ANALYSE)
        resume_id = ajouter_resume_confirme(app, demande_id, conversation_id)
        ajouter_cahier(
            app, demande_id, resume_id, demandeur_id, statut=CahierStatut.BROUILLON
        )
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client, f"/responsable/demandes/{demande_id}/approbation", f"/demandes/{demande_id}"
        )
        html = response.get_data(as_text=True)
        assert "Approbation impossible" in html
        assert "cahier des charges doit être confirmé" in html
        assert demande_en_base(app, demande_id).statut == Status.EN_ANALYSE

    def test_detail_montre_etat_des_conditions(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.EN_ANALYSE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        html = client.get(f"/demandes/{demande_id}").get_data(as_text=True)
        assert "Analyse IT" in html
        assert "Résumé du besoin confirmé : manquant" in html
        assert "Cahier des charges : manquant" in html
        assert "Avant d'approuver, il manque" in html or "Avant d&#39;approuver, il manque" in html


class TestClarificationEtReponse:
    def test_clarification_message_vide_refusee(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.EN_ANALYSE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client,
            f"/responsable/demandes/{demande_id}/clarification",
            f"/demandes/{demande_id}",
            message="   ",
        )
        assert "Précisez les éléments manquants" in response.get_data(as_text=True)
        assert demande_en_base(app, demande_id).statut == Status.EN_ANALYSE
        assert audit_en_base(app, demande_id) == []

    def test_demandeur_voit_message_et_statut(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.A_CLARIFIER)
        with app.app_context():
            db.session.add(
                AuditLog(
                    demande_id=demande_id,
                    user_id=demandeur_id,
                    action=AuditAction.CLARIFICATION,
                    ancien_statut=Status.EN_ANALYSE,
                    nouveau_statut=Status.A_CLARIFIER,
                    commentaire="Merci de préciser le budget maximal.",
                )
            )
            db.session.commit()
        login("demandeur@test.fr")

        html = client.get(f"/demandes/{demande_id}").get_data(as_text=True)
        assert "À clarifier" in html
        assert "Complément demandé" in html
        assert "Merci de préciser le budget maximal." in html
        assert "Des précisions sont demandées sur votre demande" in html
        assert "Compléter ma demande" in html
        assert "Analyse IT" not in html

    def test_demandeur_modifie_puis_renvoie(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.A_CLARIFIER)
        login("demandeur@test.fr")

        response = client.post(
            f"/demandes/{demande_id}/modifier",
            data={
                "csrf_token": jeton_page(client, f"/demandes/{demande_id}/modifier"),
                "titre": "Demande de test",
                "description": "Description complétée avec le budget demandé.",
                "type_demande": RequestType.EVOLUTION,
                "priorite": Priority.MOYENNE,
                "submit_request": "Soumettre la demande",
            },
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)
        assert "renvoyée pour analyse" in html

        demande = demande_en_base(app, demande_id)
        assert demande.statut == Status.SOUMISE
        assert "budget demandé" in demande.description

        audit = audit_en_base(app, demande_id)
        assert audit[-1]["action"] == AuditAction.RENVOI


class TestRefus:
    def test_refus_sans_justification_bloque(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.EN_ANALYSE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client,
            f"/responsable/demandes/{demande_id}/refus",
            f"/demandes/{demande_id}",
            justification="",
        )
        assert "justification est obligatoire" in response.get_data(as_text=True)
        assert demande_en_base(app, demande_id).statut == Status.EN_ANALYSE
        assert audit_en_base(app, demande_id) == []

    def test_demandeur_voit_le_motif_du_refus(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.REFUSEE)
        with app.app_context():
            db.session.add(
                AuditLog(
                    demande_id=demande_id,
                    user_id=demandeur_id,
                    action=AuditAction.REFUS,
                    ancien_statut=Status.EN_ANALYSE,
                    nouveau_statut=Status.REFUSEE,
                    commentaire="Doublon avec une demande existante.",
                )
            )
            db.session.commit()
        login("demandeur@test.fr")

        html = client.get(f"/demandes/{demande_id}").get_data(as_text=True)
        assert "Demande refusée" in html
        assert "Doublon avec une demande existante." in html

    def test_demandeur_peut_lire_decision_apres_refus_reel(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.EN_ANALYSE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")
        post_responsable(
            client,
            f"/responsable/demandes/{demande_id}/refus",
            f"/demandes/{demande_id}",
            justification="Priorité insuffisante cette année.",
        )
        deconnecter(client)

        login("demandeur@test.fr")
        html = client.get(f"/demandes/{demande_id}").get_data(as_text=True)
        assert "Priorité insuffisante cette année." in html
        assert "Demande refusée" in html


class TestCommentaireInterne:
    def test_responsable_ajoute_commentaire(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE)
        responsable_id = create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client,
            f"/responsable/demandes/{demande_id}/commentaire",
            f"/demandes/{demande_id}",
            commentaire="Vérifier la faisabilité avec l'équipe BI.",
        )
        assert "Commentaire interne ajouté" in response.get_data(as_text=True)

        audit = audit_en_base(app, demande_id)
        assert len(audit) == 1
        assert audit[0]["action"] == AuditAction.COMMENTAIRE_INTERNE
        assert audit[0]["commentaire"] == "Vérifier la faisabilité avec l'équipe BI."
        assert audit[0]["user_id"] == responsable_id
        assert audit[0]["created_at"] is not None

    def test_admin_peut_commenter(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE)
        create_user(email="admin@test.fr", role=Role.ADMIN)
        login("admin@test.fr")

        post_responsable(
            client,
            f"/responsable/demandes/{demande_id}/commentaire",
            f"/demandes/{demande_id}",
            commentaire="Note admin.",
        )
        assert len(audit_en_base(app, demande_id)) == 1

    def test_demandeur_interdit_403(self, client, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE)
        login("demandeur@test.fr")

        response = client.post(
            f"/responsable/demandes/{demande_id}/commentaire",
            data={
                "csrf_token": jeton_page(client, f"/demandes/{demande_id}"),
                "commentaire": "Je tente un commentaire interne.",
            },
        )
        assert response.status_code == 403

    def test_commentaire_vide_refuse(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")

        response = post_responsable(
            client,
            f"/responsable/demandes/{demande_id}/commentaire",
            f"/demandes/{demande_id}",
            commentaire="",
        )
        assert "ne peut pas être vide" in response.get_data(as_text=True)
        assert audit_en_base(app, demande_id) == []

    def test_commentaire_interne_invisible_pour_le_demandeur(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")
        post_responsable(
            client,
            f"/responsable/demandes/{demande_id}/commentaire",
            f"/demandes/{demande_id}",
            commentaire="Secret technique interne.",
        )
        deconnecter(client)

        login("demandeur@test.fr")
        html = client.get(f"/demandes/{demande_id}").get_data(as_text=True)
        assert "Secret technique interne." not in html
        assert "Commentaire interne IT" not in html

    def test_commentaire_interne_visible_pour_le_responsable(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")
        post_responsable(
            client,
            f"/responsable/demandes/{demande_id}/commentaire",
            f"/demandes/{demande_id}",
            commentaire="Secret technique interne.",
        )

        html = client.get(f"/demandes/{demande_id}").get_data(as_text=True)
        assert "Secret technique interne." in html
        assert "Commentaire interne IT" in html


class TestDroits:
    def test_demandeur_ne_peut_pas_analyser(self, client, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE)
        login("demandeur@test.fr")
        token = jeton_page(client, f"/demandes/{demande_id}")

        for action in ("analyse", "clarification", "approbation", "refus"):
            response = client.post(
                f"/responsable/demandes/{demande_id}/{action}",
                data={"csrf_token": token, "message": "x", "justification": "x"},
            )
            assert response.status_code == 403

    def test_admin_ne_peut_pas_transitionner(self, client, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE)
        create_user(email="admin@test.fr", role=Role.ADMIN)
        login("admin@test.fr")

        response = client.post(
            f"/responsable/demandes/{demande_id}/analyse",
            data={"csrf_token": jeton_page(client, f"/demandes/{demande_id}")},
        )
        assert response.status_code == 403

    def test_admin_voit_les_conditions_sans_boutons(self, client, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.EN_ANALYSE)
        create_user(email="admin@test.fr", role=Role.ADMIN)
        login("admin@test.fr")

        html = client.get(f"/demandes/{demande_id}").get_data(as_text=True)
        assert "Analyse IT" in html
        assert "Résumé du besoin confirmé : manquant" in html
        assert "Prendre en analyse" not in html
        assert "Approuver la demande" not in html
        assert "Refuser la demande" not in html

    def test_autre_demandeur_detail_403(self, client, create_user, create_demande, login):
        autre_id = create_user(email="autre@test.fr")
        demande_id = create_demande(demandeur_id=autre_id, statut=Status.SOUMISE)
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        assert client.get(f"/demandes/{demande_id}").status_code == 403

    def test_developpeur_ne_peut_pas_agir(self, client, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.SOUMISE)
        create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
        login("dev@test.fr")

        response = client.post(
            f"/responsable/demandes/{demande_id}/analyse",
            data={"csrf_token": jeton_page(client, "/")},
        )
        assert response.status_code == 403


class TestAudit:
    def test_soumission_cree_une_entree(self, client, app, create_user, create_demande, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.BROUILLON)
        login("demandeur@test.fr")

        post_responsable(client, f"/demandes/{demande_id}/soumettre", f"/demandes/{demande_id}")

        audit = audit_en_base(app, demande_id)
        assert len(audit) == 1
        assert audit[0]["action"] == AuditAction.SOUMISSION
        assert audit[0]["ancien"] == Status.BROUILLON
        assert audit[0]["nouveau"] == Status.SOUMISE
        assert audit[0]["user_id"] == demandeur_id
        assert audit[0]["created_at"] is not None

    def test_modification_avec_soumission_cree_audit(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.BROUILLON)
        login("demandeur@test.fr")

        response = client.post(
            f"/demandes/{demande_id}/modifier",
            data={
                "csrf_token": jeton_page(client, f"/demandes/{demande_id}/modifier"),
                "titre": "Demande de test",
                "description": "Description de test pour la demande.",
                "type_demande": RequestType.EVOLUTION,
                "priorite": Priority.MOYENNE,
                "submit_request": "Soumettre la demande",
            },
            follow_redirects=True,
        )
        assert "a été soumise" in response.get_data(as_text=True)

        audit = audit_en_base(app, demande_id)
        assert len(audit) == 1
        assert audit[0]["action"] == AuditAction.SOUMISSION

    def test_historique_ordonne_du_plus_recent_au_plus_ancien(
        self, client, app, create_user, create_demande, login
    ):
        demandeur_id = create_user(email="demandeur@test.fr")
        demande_id = create_demande(demandeur_id=demandeur_id, statut=Status.BROUILLON)
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)

        login("demandeur@test.fr")
        post_responsable(client, f"/demandes/{demande_id}/soumettre", f"/demandes/{demande_id}")
        deconnecter(client)

        login("responsable@test.fr")
        post_responsable(client, f"/responsable/demandes/{demande_id}/analyse", f"/demandes/{demande_id}")

        html = client.get(f"/demandes/{demande_id}").get_data(as_text=True)
        position_analyse = html.find("Prise en analyse")
        position_soumission = html.find("Soumission de la demande")
        assert position_analyse != -1
        assert position_soumission != -1
        assert position_analyse < position_soumission

    def test_labels_audit(self, app, create_user):
        user_id = create_user(email="demandeur@test.fr")
        with app.app_context():
            entree = AuditLog(
                demande_id=1,
                user_id=user_id,
                action=AuditAction.CLARIFICATION,
                ancien_statut=Status.EN_ANALYSE,
                nouveau_statut=Status.A_CLARIFIER,
            )
            assert entree.action_label == "Demande de clarification"
            assert entree.ancien_label == "En analyse"
            assert entree.nouveau_label == "À clarifier"
