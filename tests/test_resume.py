import re

import pytest

from app.extensions import db
from app.models import (
    BesoinResume,
    ChatConversation,
    ChatRole,
    DevelopmentRequest,
    ResumeStatut,
    Role,
    Status,
)
from app.services.ollama import OllamaIndisponible, OllamaModeleAbsent

MESSAGE_TEST = "Je veux exporter les rapports en CSV chaque semaine."

RESUME_TEST = (
    "## Contexte et problématique\n"
    "- Export CSV des rapports demandé chaque semaine\n"
    "\n"
    "## Objectifs du projet\n"
    "- Automatiser l'export\n"
    "\n"
    "## Utilisateurs concernés\n"
    "- À confirmer\n"
    "\n"
    "## Fonctionnalités identifiées\n"
    "- Génération du fichier CSV\n"
    "\n"
    "## Règles métier\n"
    "- À confirmer\n"
    "\n"
    "## Contraintes techniques ou organisationnelles\n"
    "- À confirmer\n"
    "\n"
    "## Priorités et périmètre MVP\n"
    "- À confirmer\n"
    "\n"
    "## Questions restant à clarifier\n"
    "- Quelles données inclure dans l'export ?"
)


class FauxOllama:
    def __init__(self, reponse=RESUME_TEST, erreur=None):
        self.reponse = reponse
        self.erreur = erreur
        self.appels = []

    def chat(self, messages, options=None):
        self.appels.append(messages)
        if self.erreur:
            raise self.erreur
        return self.reponse


@pytest.fixture
def faux_ollama(app, monkeypatch):
    faux = FauxOllama()
    monkeypatch.setattr("app.assistant.client_ollama", lambda: faux)
    return faux


def creer_conversation_reelle(client, csrf_token):
    jeton = csrf_token("/assistant")
    response = client.post("/assistant/nouvelle", data={"csrf_token": jeton})
    assert response.status_code == 302
    return int(response.headers["Location"].rstrip("/").split("/")[-1])


def envoyer_message(client, csrf_token, conversation_id, texte=MESSAGE_TEST):
    jeton = csrf_token(f"/assistant/{conversation_id}")
    response = client.post(
        f"/assistant/{conversation_id}/messages",
        json={"message": texte},
        headers={"X-CSRFToken": jeton},
    )
    assert response.status_code == 200
    return response


def conversation_avec_message(client, csrf_token):
    conversation_id = creer_conversation_reelle(client, csrf_token)
    envoyer_message(client, csrf_token, conversation_id)
    return conversation_id


def jeton_csrf(client, conversation_id):
    html = client.get(f"/assistant/{conversation_id}").get_data(as_text=True)
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    assert match, "Jeton CSRF introuvable dans la page de conversation"
    return match.group(1)


def jeton_csrf_page(client, url):
    html = client.get(url).get_data(as_text=True)
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    assert match, f"Jeton CSRF introuvable sur {url}"
    return match.group(1)


def generer(client, conversation_id, follow_redirects=False):
    return client.post(
        f"/assistant/{conversation_id}/resume/generer",
        data={"csrf_token": jeton_csrf(client, conversation_id)},
        follow_redirects=follow_redirects,
    )


def confirmer(client, conversation_id, follow_redirects=False):
    return client.post(
        f"/assistant/{conversation_id}/resume/confirmer",
        data={"csrf_token": jeton_csrf(client, conversation_id)},
        follow_redirects=follow_redirects,
    )


def resume_en_base(app, conversation_id):
    with app.app_context():
        conversation = db.session.get(ChatConversation, conversation_id)
        return conversation.resume


class TestGeneration:
    def test_generer_cree_le_resume(self, client, app, faux_ollama, create_user, login, csrf_token):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)

        response = generer(client, conversation_id)
        assert response.status_code == 302
        assert f"/assistant/{conversation_id}/resume" in response.headers["Location"]

        resume = resume_en_base(app, conversation_id)
        assert resume is not None
        assert resume.contenu == RESUME_TEST
        assert resume.statut == ResumeStatut.GENERE
        assert resume.confirmed_at is None
        assert resume.demande_id is None

    def test_prompt_de_structuration(self, client, faux_ollama, create_user, login, csrf_token):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        generer(client, conversation_id)

        prompt = faux_ollama.appels[-1]
        assert prompt[0]["role"] == "system"
        assert "À confirmer" in prompt[0]["content"]
        assert "## Contexte et problématique" in prompt[0]["content"]
        assert "n'invente aucune information" in prompt[0]["content"]
        assert prompt[1]["role"] == "user"
        assert "Demandeur :" in prompt[1]["content"]
        assert "Assistant :" in prompt[1]["content"]
        assert MESSAGE_TEST in prompt[1]["content"]

    def test_generer_sans_message_refuse(
        self, client, app, faux_ollama, create_user, create_conversation, login
    ):
        user_id = create_user(email="moi@test.fr")
        conversation_id = create_conversation(user_id=user_id)
        login("moi@test.fr")

        response = generer(client, conversation_id, follow_redirects=True)
        assert "Conversation insuffisante" in response.get_data(as_text=True)
        assert faux_ollama.appels == []
        assert resume_en_base(app, conversation_id) is None

    def test_generer_ollama_indisponible(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        faux_ollama.erreur = OllamaIndisponible("Le service Ollama n'est pas démarré.")

        response = generer(client, conversation_id, follow_redirects=True)
        assert "Impossible de générer le résumé" in response.get_data(as_text=True)
        assert "pas démarré" in response.get_data(as_text=True)
        assert resume_en_base(app, conversation_id) is None

    def test_generer_modele_absent(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        faux_ollama.erreur = OllamaModeleAbsent(
            "Le modèle « x » n'est pas installé. Lancez : ollama pull x"
        )

        response = generer(client, conversation_id, follow_redirects=True)
        assert "ollama pull" in response.get_data(as_text=True)
        assert resume_en_base(app, conversation_id) is None

    def test_regenerer_ecrase_le_brouillon(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        generer(client, conversation_id)

        faux_ollama.reponse = "## Contexte et problématique\n- Version corrigée"
        generer(client, conversation_id)

        with app.app_context():
            resumes = db.session.execute(db.select(BesoinResume)).scalars().all()
            assert len(resumes) == 1
            assert resumes[0].contenu == "## Contexte et problématique\n- Version corrigée"

    def test_regenerer_refuse_si_confirme(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        generer(client, conversation_id)
        confirmer(client, conversation_id)

        response = generer(client, conversation_id, follow_redirects=True)
        assert "déjà confirmé" in response.get_data(as_text=True)
        resume = resume_en_base(app, conversation_id)
        assert resume.statut == ResumeStatut.CONFIRME
        assert resume.contenu == RESUME_TEST


class TestAffichage:
    def test_chat_avant_generation(self, client, faux_ollama, create_user, login, csrf_token):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)

        html = client.get(f"/assistant/{conversation_id}").get_data(as_text=True)
        assert "Générer le résumé du besoin" in html
        assert "Demande DD-" not in html
        assert "Généré (à relire)" not in html

    def test_chat_apres_confirmation(self, client, faux_ollama, create_user, login, csrf_token):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        generer(client, conversation_id)
        confirmer(client, conversation_id)

        html = client.get(f"/assistant/{conversation_id}").get_data(as_text=True)
        assert "Voir le résumé du besoin" in html
        assert "Générer le résumé du besoin" not in html
        assert "Demande DD-" in html
        assert "Confirmé" in html

    def test_page_resume_affiche_les_sections(
        self, client, faux_ollama, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        generer(client, conversation_id)

        response = client.get(f"/assistant/{conversation_id}/resume")
        html = response.get_data(as_text=True)
        assert response.status_code == 200
        for section in [
            "Contexte et problématique",
            "Objectifs du projet",
            "Utilisateurs concernés",
            "Fonctionnalités identifiées",
            "Règles métier",
            "Contraintes techniques ou organisationnelles",
            "Priorités et périmètre MVP",
            "Questions restant à clarifier",
        ]:
            assert section in html
        assert "À confirmer" in html
        assert "Généré (à relire)" in html
        assert "Confirmer le besoin" in html

    def test_page_resume_redirige_si_absent(
        self, client, create_user, create_conversation, login
    ):
        user_id = create_user(email="moi@test.fr")
        conversation_id = create_conversation(user_id=user_id)
        login("moi@test.fr")

        response = client.get(
            f"/assistant/{conversation_id}/resume", follow_redirects=True
        )
        assert "abord le résumé du besoin" in response.get_data(as_text=True)

    def test_page_resume_mode_edition(
        self, client, faux_ollama, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        generer(client, conversation_id)

        html = client.get(
            f"/assistant/{conversation_id}/resume?edition=1"
        ).get_data(as_text=True)
        assert "<textarea" in html
        assert "Règles métier" in html
        assert "Enregistrer les modifications" in html

    def test_resume_html_echappe_le_html(
        self, client, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponse = "## Contexte et problématique\n- <script>alert(1)</script>"
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        generer(client, conversation_id)

        html = client.get(f"/assistant/{conversation_id}/resume").get_data(as_text=True)
        assert "&lt;script&gt;" in html
        assert "<script>alert(1)</script>" not in html


class TestModification:
    def test_modifier_le_resume(self, client, app, faux_ollama, create_user, login, csrf_token):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        generer(client, conversation_id)

        jeton = jeton_csrf(client, conversation_id)
        response = client.post(
            f"/assistant/{conversation_id}/resume/modifier",
            data={"csrf_token": jeton, "contenu": "## Contexte et problématique\n- Version manuelle"},
        )
        assert response.status_code == 302
        resume = resume_en_base(app, conversation_id)
        assert resume.contenu == "## Contexte et problématique\n- Version manuelle"
        assert resume.statut == ResumeStatut.GENERE

    def test_modifier_contenu_vide_refuse(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        generer(client, conversation_id)

        jeton = jeton_csrf(client, conversation_id)
        client.post(
            f"/assistant/{conversation_id}/resume/modifier",
            data={"csrf_token": jeton, "contenu": "   "},
        )
        assert resume_en_base(app, conversation_id).contenu == RESUME_TEST

    def test_modifier_refuse_si_confirme(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        generer(client, conversation_id)
        confirmer(client, conversation_id)

        jeton = jeton_csrf(client, conversation_id)
        response = client.post(
            f"/assistant/{conversation_id}/resume/modifier",
            data={"csrf_token": jeton, "contenu": "Nouveau contenu"},
            follow_redirects=True,
        )
        assert "ne peut plus être modifié" in response.get_data(as_text=True)
        assert resume_en_base(app, conversation_id).contenu == RESUME_TEST


class TestConfirmation:
    def test_confirmer_cree_la_demande(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        user_id = create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        generer(client, conversation_id)

        response = confirmer(client, conversation_id, follow_redirects=True)
        html = response.get_data(as_text=True)
        assert "a été confirmé" in html
        assert "Confirmé" in html

        with app.app_context():
            resume = db.session.get(ChatConversation, conversation_id).resume
            assert resume.statut == ResumeStatut.CONFIRME
            assert resume.confirmed_at is not None
            assert resume.demande_id is not None

            demande = db.session.get(DevelopmentRequest, resume.demande_id)
            assert demande.demandeur_id == user_id
            assert demande.statut == Status.BROUILLON
            assert demande.description == RESUME_TEST
            assert demande.reference.startswith("DD-")
            assert demande.titre == MESSAGE_TEST[:80]

            conversation = db.session.get(ChatConversation, conversation_id)
            assert conversation.demande_id == demande.id

    def test_confirmer_associe_demande_existante(
        self, client, app, faux_ollama, create_user, create_demande, login, csrf_token
    ):
        user_id = create_user(email="moi@test.fr")
        demande_id = create_demande(demandeur_id=user_id, description="")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        with app.app_context():
            conversation = db.session.get(ChatConversation, conversation_id)
            conversation.demande_id = demande_id
            db.session.commit()
        generer(client, conversation_id)

        confirmer(client, conversation_id)

        with app.app_context():
            resume = db.session.get(ChatConversation, conversation_id).resume
            assert resume.demande_id == demande_id
            demandes = db.session.execute(db.select(DevelopmentRequest)).scalars().all()
            assert len(demandes) == 1
            assert demandes[0].description == RESUME_TEST

    def test_confirmer_deux_fois_idempotent(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        generer(client, conversation_id)
        confirmer(client, conversation_id)
        premier_instant = resume_en_base(app, conversation_id).confirmed_at

        response = confirmer(client, conversation_id, follow_redirects=True)
        assert "déjà confirmé" in response.get_data(as_text=True)
        with app.app_context():
            demandes = db.session.execute(db.select(DevelopmentRequest)).scalars().all()
            assert len(demandes) == 1
        assert resume_en_base(app, conversation_id).confirmed_at == premier_instant

    def test_confirmer_sans_resume_redirige(
        self, client, app, create_user, create_conversation, login
    ):
        user_id = create_user(email="moi@test.fr")
        conversation_id = create_conversation(user_id=user_id)
        login("moi@test.fr")

        response = client.post(
            f"/assistant/{conversation_id}/resume/confirmer",
            data={"csrf_token": jeton_csrf(client, conversation_id)},
            follow_redirects=True,
        )
        assert "abord le résumé du besoin" in response.get_data(as_text=True)
        with app.app_context():
            assert db.session.execute(db.select(DevelopmentRequest)).first() is None

    def test_confirmer_resume_vide_refuse(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        generer(client, conversation_id)
        with app.app_context():
            resume = db.session.get(ChatConversation, conversation_id).resume
            resume.contenu = "   "
            db.session.commit()

        response = confirmer(client, conversation_id, follow_redirects=True)
        assert "Le résumé est vide" in response.get_data(as_text=True)
        assert resume_en_base(app, conversation_id).statut == ResumeStatut.GENERE


class TestPermissions:
    def test_resume_dautrui_403(
        self, client, app, create_user, create_conversation, login
    ):
        autre_id = create_user(email="autre@test.fr")
        conversation_id = create_conversation(user_id=autre_id)
        with app.app_context():
            db.session.add(
                BesoinResume(conversation_id=conversation_id, contenu=RESUME_TEST)
            )
            db.session.commit()
        moi_id = create_user(email="moi@test.fr")
        ma_conversation = create_conversation(user_id=moi_id)
        login("moi@test.fr")
        jeton = jeton_csrf(client, ma_conversation)

        assert client.get(f"/assistant/{conversation_id}/resume").status_code == 403
        assert (
            client.post(
                f"/assistant/{conversation_id}/resume/generer",
                data={"csrf_token": jeton},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/assistant/{conversation_id}/resume/modifier",
                data={"csrf_token": jeton, "contenu": "x"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/assistant/{conversation_id}/resume/confirmer",
                data={"csrf_token": jeton},
            ).status_code
            == 403
        )
        with app.app_context():
            resume = db.session.get(ChatConversation, conversation_id).resume
            assert resume.statut == ResumeStatut.GENERE
            assert resume.contenu == RESUME_TEST

    def test_developpeur_403(self, client, create_user, create_conversation, login):
        demandeur_id = create_user(email="demandeur@test.fr")
        conversation_id = create_conversation(user_id=demandeur_id)
        create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
        login("dev@test.fr")

        assert client.get(f"/assistant/{conversation_id}/resume").status_code == 403

    def test_modification_sans_csrf_refusee(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = conversation_avec_message(client, csrf_token)
        generer(client, conversation_id)

        response = client.post(
            f"/assistant/{conversation_id}/resume/modifier",
            data={"contenu": "Contenu pirate"},
        )
        assert response.status_code == 400
        assert resume_en_base(app, conversation_id).contenu == RESUME_TEST


class TestLiaisonDemande:
    def test_depuis_demande_cree_conversation_liee(
        self, client, app, create_user, create_demande, login
    ):
        user_id = create_user(email="moi@test.fr")
        demande_id = create_demande(demandeur_id=user_id)
        login("moi@test.fr")

        jeton = jeton_csrf_page(client, f"/demandes/{demande_id}")
        response = client.post(
            f"/assistant/depuis-demande/{demande_id}",
            data={"csrf_token": jeton},
        )
        assert response.status_code == 302
        assert "/assistant/" in response.headers["Location"]

        with app.app_context():
            conversation = db.session.execute(db.select(ChatConversation)).scalar_one()
            assert conversation.demande_id == demande_id
            assert conversation.titre.startswith("Clarification DD-")

    def test_depuis_demande_non_editable_403(
        self, client, create_user, create_demande, login
    ):
        user_id = create_user(email="moi@test.fr")
        soumise = create_demande(demandeur_id=user_id, statut=Status.SOUMISE)
        autre = create_demande(titre="Autre", demandeur_id=user_id)
        login("moi@test.fr")

        jeton = jeton_csrf_page(client, f"/demandes/{soumise}")
        response = client.post(
            f"/assistant/depuis-demande/{soumise}",
            data={"csrf_token": jeton},
        )
        assert response.status_code == 403

        jeton_deconnexion = jeton_csrf_page(client, "/")
        client.post("/deconnexion", data={"csrf_token": jeton_deconnexion})
        create_user(email="autre@test.fr")
        login("autre@test.fr")
        jeton = jeton_csrf_page(client, "/")
        response = client.post(
            f"/assistant/depuis-demande/{autre}",
            data={"csrf_token": jeton},
        )
        assert response.status_code == 403

    def test_detail_demande_montre_bouton_clarifier(
        self, client, create_user, create_demande, login
    ):
        user_id = create_user(email="moi@test.fr")
        brouillon = create_demande(demandeur_id=user_id)
        soumise = create_demande(demandeur_id=user_id, statut=Status.SOUMISE)
        login("moi@test.fr")

        html = client.get(f"/demandes/{brouillon}").get_data(as_text=True)
        assert "Clarifier avec l'assistant" in html or "Clarifier avec l&#39;assistant" in html

        html = client.get(f"/demandes/{soumise}").get_data(as_text=True)
        assert "Clarifier avec l'assistant" not in html
        assert "Clarifier avec l&#39;assistant" not in html
