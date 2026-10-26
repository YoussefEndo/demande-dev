import json
import re

import pytest
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import (
    BesoinResume,
    CahierCharges,
    CahierStatut,
    CahierVersion,
    ChatConversation,
    Role,
    SECTION_DEFINITIONS,
)
from app.services.ollama import OllamaIndisponible

MESSAGE_TEST = "Je veux exporter les rapports en CSV chaque semaine."

REPONSE_CHAT = "Pouvez-vous préciser les utilisateurs concernés ?"

RESUME_TEST = (
    "## Contexte et problématique\n"
    "- Export CSV des rapports demandé chaque semaine\n"
    "\n"
    "## Objectifs du projet\n"
    "- À confirmer\n"
)

REPONSE_CAHIER = (
    "[[contexte]]\n"
    "- Besoin d'export CSV des rapports mensuels\n"
    "[[objectifs]]\n"
    "- Automatiser l'export des rapports\n"
    "[[utilisateurs]]\n"
    "- Chefs de projet : consultent les rapports\n"
    "[[perimetre]]\n"
    "Inclus :\n"
    "- Export CSV des rapports mensuels\n"
    "Exclu :\n"
    "- À confirmer\n"
    "[[fonctionnalites]]\n"
    "- F1 : génération du fichier CSV\n"
    "[[user_stories]]\n"
    "- En tant que chef de projet, je veux exporter un rapport CSV afin de l'analyser\n"
    "[[regles_metier]]\n"
    "- RM1 : À confirmer\n"
    "[[exigences]]\n"
    "- Performance : À confirmer\n"
    "[[contraintes]]\n"
    "- À confirmer\n"
    "[[planning]]\n"
    "- Phase 1 : à confirmer\n"
    "[[livrables]]\n"
    "- Module d'export CSV\n"
    "[[validation]]\n"
    "- Recette par le demandeur\n"
)


class FauxOllama:
    def __init__(self, reponses=None, erreur=None):
        self.reponses = list(reponses or [])
        self.erreur = erreur
        self.appels = []

    def chat(self, messages, options=None):
        self.appels.append(messages)
        if self.erreur:
            raise self.erreur
        if self.reponses:
            return self.reponses.pop(0)
        return "- À confirmer"


@pytest.fixture
def faux_ollama(app, monkeypatch):
    faux = FauxOllama()
    monkeypatch.setattr("app.assistant.client_ollama", lambda: faux)
    monkeypatch.setattr("app.cahier.client_ollama", lambda timeout=None: faux)
    return faux


def jeton_page(client, url="/"):
    html = client.get(url).get_data(as_text=True)
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    assert match, f"Jeton CSRF introuvable sur {url}"
    return match.group(1)


def creer_conversation_reelle(client, csrf_token):
    response = client.post("/assistant/nouvelle", data={"csrf_token": csrf_token("/assistant")})
    assert response.status_code == 302
    return int(response.headers["Location"].rstrip("/").split("/")[-1])


def resume_confirme(client, csrf_token, app):
    conversation_id = creer_conversation_reelle(client, csrf_token)
    client.post(
        f"/assistant/{conversation_id}/messages",
        json={"message": MESSAGE_TEST},
        headers={"X-CSRFToken": jeton_page(client, f"/assistant/{conversation_id}")},
    )
    jeton = jeton_page(client)
    client.post(
        f"/assistant/{conversation_id}/resume/generer", data={"csrf_token": jeton}
    )
    client.post(
        f"/assistant/{conversation_id}/resume/confirmer", data={"csrf_token": jeton}
    )
    with app.app_context():
        return db.session.get(ChatConversation, conversation_id).resume.id


def creer_cahier(client, resume_id):
    response = client.post(
        "/cahiers/nouveau",
        data={"csrf_token": jeton_page(client), "resume_id": resume_id},
    )
    assert response.status_code == 302
    return int(response.headers["Location"].rstrip("/").split("/")[-1])


def remplir_section(client, cahier_id, code, contenu):
    return client.post(
        f"/cahiers/{cahier_id}/sections/{code}",
        data={"csrf_token": jeton_page(client), "contenu": contenu},
    )


def confirmer(client, cahier_id):
    return client.post(
        f"/cahiers/{cahier_id}/confirmer", data={"csrf_token": jeton_page(client)}
    )


def cahier_en_base(app, cahier_id):
    with app.app_context():
        return db.session.get(
            CahierCharges,
            cahier_id,
            options=[
                selectinload(CahierCharges.sections),
                selectinload(CahierCharges.resume),
                selectinload(CahierCharges.versions),
            ],
        )


def contenu_section(app, cahier_id, code):
    return cahier_en_base(app, cahier_id).section(code).contenu


class TestCreation:
    def test_nouveau_cree_cahier_avec_sections(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)

        cahier_id = creer_cahier(client, resume_id)

        cahier = cahier_en_base(app, cahier_id)
        assert cahier.statut == CahierStatut.BROUILLON
        assert cahier.numero_version == 0
        assert cahier.resume_id == resume_id
        assert cahier.demande_id == cahier.resume.demande_id
        assert len(cahier.sections) == len(SECTION_DEFINITIONS)
        assert [s.code for s in cahier.sections] == [c for c, _ in SECTION_DEFINITIONS]
        assert all(s.contenu == "" for s in cahier.sections)

        html = client.get(f"/cahiers/{cahier_id}").get_data(as_text=True)
        assert "Page de garde" in html
        assert "Aucune section rédigée" in html
        assert "Générer la première version (IA)" in html

    def test_nouveau_refuse_resume_non_confirme(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = creer_conversation_reelle(client, csrf_token)
        client.post(
            f"/assistant/{conversation_id}/messages",
            json={"message": MESSAGE_TEST},
            headers={"X-CSRFToken": jeton_page(client, f"/assistant/{conversation_id}")},
        )
        client.post(
            f"/assistant/{conversation_id}/resume/generer",
            data={"csrf_token": jeton_page(client)},
        )
        with app.app_context():
            resume_id = db.session.get(ChatConversation, conversation_id).resume.id

        response = client.post(
            "/cahiers/nouveau",
            data={"csrf_token": jeton_page(client), "resume_id": resume_id},
            follow_redirects=True,
        )
        assert "être confirmé pour rédiger le cahier des charges" in response.get_data(as_text=True)
        with app.app_context():
            assert db.session.execute(db.select(CahierCharges)).first() is None

    def test_nouveau_resume_dautrui_403(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="autre@test.fr")
        login("autre@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        client.post("/deconnexion", data={"csrf_token": jeton_page(client)})
        create_user(email="moi@test.fr")
        login("moi@test.fr")

        response = client.post(
            "/cahiers/nouveau",
            data={"csrf_token": jeton_page(client), "resume_id": resume_id},
        )
        assert response.status_code == 403

    def test_nouveau_refuse_doublon(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)

        response = client.post(
            "/cahiers/nouveau",
            data={"csrf_token": jeton_page(client), "resume_id": resume_id},
            follow_redirects=False,
        )
        assert response.status_code == 302
        assert response.headers["Location"].endswith(f"/cahiers/{cahier_id}")
        with app.app_context():
            assert len(db.session.execute(db.select(CahierCharges)).scalars().all()) == 1

    def test_page_resume_confirme_montre_le_bouton(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        with app.app_context():
            conversation_id = db.session.get(BesoinResume, resume_id).conversation_id
        html = client.get(f"/assistant/{conversation_id}/resume").get_data(as_text=True)
        assert "Rédiger le cahier des charges" in html

        creer_cahier(client, resume_id)
        html = client.get(f"/assistant/{conversation_id}/resume").get_data(as_text=True)
        assert "Voir le cahier des charges" in html


class TestGenerationIA:
    def test_generer_remplit_les_sections(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST, REPONSE_CAHIER]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)

        response = client.post(
            f"/cahiers/{cahier_id}/generer",
            data={"csrf_token": jeton_page(client)},
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)
        assert "première version du cahier des charges a été générée" in html

        cahier = cahier_en_base(app, cahier_id)
        assert cahier.section("contexte").contenu.startswith("- Besoin d'export CSV")
        assert cahier.section("validation").contenu == "- Recette par le demandeur"
        assert "À confirmer" in cahier.section("contraintes").contenu

        prompt = faux_ollama.appels[-1]
        assert "[[contexte]]" in prompt[0]["content"]
        assert "n'invente" in prompt[0]["content"]
        assert "Résumé du besoin confirmé" in prompt[1]["content"]
        assert "Export CSV des rapports demandé chaque semaine" in prompt[1]["content"]

    def test_generer_nettoie_les_artefacts(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST, "[[contexte]]\n:\n- Vrai contenu"]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)
        client.post(
            f"/cahiers/{cahier_id}/generer", data={"csrf_token": jeton_page(client)}
        )
        assert contenu_section(app, cahier_id, "contexte") == "- Vrai contenu"

    def test_generer_parse_partiellement(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [
            REPONSE_CHAT,
            RESUME_TEST,
            "[[contexte]]\n- C\n[[objectifs]]\n- O\n[[livrables]]\n- L",
        ]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)

        response = client.post(
            f"/cahiers/{cahier_id}/generer",
            data={"csrf_token": jeton_page(client)},
            follow_redirects=True,
        )
        assert "9 section(s)" in response.get_data(as_text=True)
        assert "remplies" in response.get_data(as_text=True)
        assert contenu_section(app, cahier_id, "contexte") == "- C"
        assert contenu_section(app, cahier_id, "regles_metier") == ""

    def test_generer_format_invalide(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST, "Voici un cahier sans balises."]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)

        response = client.post(
            f"/cahiers/{cahier_id}/generer",
            data={"csrf_token": jeton_page(client)},
            follow_redirects=True,
        )
        assert "pas respecté le format attendu" in response.get_data(as_text=True)
        assert all(s.contenu == "" for s in cahier_en_base(app, cahier_id).sections)

    def test_generer_ollama_indisponible_puis_manuel(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)

        faux_ollama.erreur = OllamaIndisponible("Le service Ollama n'est pas démarré.")
        response = client.post(
            f"/cahiers/{cahier_id}/generer",
            data={"csrf_token": jeton_page(client)},
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)
        assert "Impossible de générer le cahier des charges" in html
        assert "manuellement" in html
        assert all(s.contenu == "" for s in cahier_en_base(app, cahier_id).sections)

        faux_ollama.erreur = None
        remplir_section(client, cahier_id, "contexte", "- Rédigé manuellement")
        assert contenu_section(app, cahier_id, "contexte") == "- Rédigé manuellement"
        html = client.get(f"/cahiers/{cahier_id}").get_data(as_text=True)
        assert "Rédigé manuellement" in html

    def test_generer_refuse_si_confirme(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)
        remplir_section(client, cahier_id, "contexte", "- Version figée")
        confirmer(client, cahier_id)

        response = client.post(
            f"/cahiers/{cahier_id}/generer",
            data={"csrf_token": jeton_page(client)},
            follow_redirects=True,
        )
        assert "ne peut plus être modifié" in response.get_data(as_text=True)
        assert contenu_section(app, cahier_id, "contexte") == "- Version figée"

    def test_bouton_generer_disparait_apres_remplissage(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)

        html = client.get(f"/cahiers/{cahier_id}").get_data(as_text=True)
        assert "Générer la première version (IA)" in html
        remplir_section(client, cahier_id, "contexte", "- Une section")
        html = client.get(f"/cahiers/{cahier_id}").get_data(as_text=True)
        assert "Générer la première version (IA)" not in html


class TestEdition:
    def test_enregistrer_section(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)

        response = remplir_section(client, cahier_id, "objectifs", "  - Objectif corrigé  ")
        assert response.status_code == 302
        assert response.headers["Location"].endswith(f"/cahiers/{cahier_id}/modifier")
        assert contenu_section(app, cahier_id, "objectifs") == "- Objectif corrigé"
        html = client.get(f"/cahiers/{cahier_id}/modifier").get_data(as_text=True)
        assert "- Objectif corrigé" in html

    def test_enregistrer_code_inconnu_404(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)
        assert remplir_section(client, cahier_id, "inexistant", "x").status_code == 404

    def test_enregistrer_sans_csrf_400(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)
        response = client.post(
            f"/cahiers/{cahier_id}/sections/contexte", data={"contenu": "x"}
        )
        assert response.status_code == 400

    def test_enregistrer_refuse_si_confirme(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)
        remplir_section(client, cahier_id, "contexte", "- Initial")
        confirmer(client, cahier_id)

        response = remplir_section(client, cahier_id, "contexte", "- Pirate")
        assert response.status_code == 302
        assert contenu_section(app, cahier_id, "contexte") == "- Initial"


class TestRegenerationSection:
    def test_regenerer_section_n_ecrase_pas_les_autres(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)
        remplir_section(client, cahier_id, "contexte", "- Contexte manuel")
        remplir_section(client, cahier_id, "objectifs", "- Ancien objectif")

        faux_ollama.reponses = ["- Objectif régénéré par l'IA"]
        response = client.post(
            f"/cahiers/{cahier_id}/sections/objectifs/regenerer",
            data={"csrf_token": jeton_page(client)},
            follow_redirects=True,
        )
        assert "régénérée" in response.get_data(as_text=True)

        assert contenu_section(app, cahier_id, "objectifs") == "- Objectif régénéré par l'IA"
        assert contenu_section(app, cahier_id, "contexte") == "- Contexte manuel"
        assert contenu_section(app, cahier_id, "regles_metier") == ""

        prompt = faux_ollama.appels[-1]
        assert "Objectifs du projet" in prompt[0]["content"]
        assert "Résumé du besoin confirmé" in prompt[1]["content"]
        assert "- Ancien objectif" in prompt[1]["content"]

    def test_regenerer_strip_les_balises(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)

        faux_ollama.reponses = ["[[objectifs]]\n:\n- Nouveau contenu"]
        client.post(
            f"/cahiers/{cahier_id}/sections/objectifs/regenerer",
            data={"csrf_token": jeton_page(client)},
        )
        assert contenu_section(app, cahier_id, "objectifs") == "- Nouveau contenu"

    def test_regenerer_indisponible_conserve_le_contenu(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)
        remplir_section(client, cahier_id, "objectifs", "- Contenu conservé")

        faux_ollama.erreur = OllamaIndisponible("Le service Ollama n'est pas démarré.")
        response = client.post(
            f"/cahiers/{cahier_id}/sections/objectifs/regenerer",
            data={"csrf_token": jeton_page(client)},
            follow_redirects=True,
        )
        assert "Impossible de régénérer la section" in response.get_data(as_text=True)
        assert contenu_section(app, cahier_id, "objectifs") == "- Contenu conservé"


class TestConfirmationVersions:
    def test_confirmer_enregistre_version(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        user_id = create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)
        remplir_section(client, cahier_id, "contexte", "- Contexte validé")

        response = confirmer(client, cahier_id)
        assert response.status_code == 302

        cahier = cahier_en_base(app, cahier_id)
        assert cahier.statut == CahierStatut.CONFIRME
        assert cahier.confirme_par_id == user_id
        assert cahier.confirmed_at is not None
        assert cahier.numero_version == 1

        with app.app_context():
            version = db.session.execute(db.select(CahierVersion)).scalar_one()
            snapshot = json.loads(version.contenu)
            assert version.numero == 1
            assert version.auteur_id == user_id
            assert len(snapshot) == len(SECTION_DEFINITIONS)
            assert snapshot[0]["code"] == "contexte"
            assert snapshot[0]["contenu"] == "- Contexte validé"

        html = client.get(f"/cahiers/{cahier_id}").get_data(as_text=True)
        assert "Confirmé" in html
        assert "Version 1" in html
        assert "Confirmé par" in html

    def test_confirmer_cahier_vide_refuse(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)

        response = confirmer(client, cahier_id)
        assert response.status_code == 302
        cahier = cahier_en_base(app, cahier_id)
        assert cahier.statut == CahierStatut.BROUILLON
        assert cahier.numero_version == 0
        with app.app_context():
            assert db.session.execute(db.select(CahierVersion)).first() is None

    def test_confirmer_deux_fois_refuse(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)
        remplir_section(client, cahier_id, "contexte", "- Contenu")
        confirmer(client, cahier_id)
        confirmer(client, cahier_id)

        cahier = cahier_en_base(app, cahier_id)
        assert cahier.numero_version == 1
        with app.app_context():
            assert len(db.session.execute(db.select(CahierVersion)).scalars().all()) == 1

    def test_reouvrir_puis_nouvelle_version(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)
        remplir_section(client, cahier_id, "contexte", "- Version originale")
        confirmer(client, cahier_id)

        response = client.post(
            f"/cahiers/{cahier_id}/reouvrir",
            data={"csrf_token": jeton_page(client)},
            follow_redirects=True,
        )
        assert "repassé en brouillon" in response.get_data(as_text=True)
        assert cahier_en_base(app, cahier_id).statut == CahierStatut.BROUILLON

        remplir_section(client, cahier_id, "contexte", "- Version retravaillée")
        confirmer(client, cahier_id)

        cahier = cahier_en_base(app, cahier_id)
        assert cahier.numero_version == 2
        with app.app_context():
            versions = (
                db.session.execute(db.select(CahierVersion).order_by(CahierVersion.numero))
                .scalars()
                .all()
            )
            assert [v.numero for v in versions] == [1, 2]
            assert json.loads(versions[0].contenu)[0]["contenu"] == "- Version originale"
            assert json.loads(versions[1].contenu)[0]["contenu"] == "- Version retravaillée"

    def test_reouvrir_refuse_si_brouillon(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)

        response = client.post(
            f"/cahiers/{cahier_id}/reouvrir",
            data={"csrf_token": jeton_page(client)},
            follow_redirects=True,
        )
        assert "déjà en brouillon" in response.get_data(as_text=True)

    def test_versions_liste_et_consultation(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)
        remplir_section(client, cahier_id, "contexte", "- Contenu versionné")
        confirmer(client, cahier_id)

        html = client.get(f"/cahiers/{cahier_id}/versions").get_data(as_text=True)
        assert "Version 1" in html
        assert "Consulter" in html

        html = client.get(f"/cahiers/{cahier_id}/versions/1").get_data(as_text=True)
        assert "Contenu versionné" in html
        assert "lecture seule" in html

        assert client.get(f"/cahiers/{cahier_id}/versions/99").status_code == 404


class TestPDF:
    def test_export_pdf(self, client, app, faux_ollama, create_user, login, csrf_token):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST, REPONSE_CAHIER]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)
        client.post(
            f"/cahiers/{cahier_id}/generer", data={"csrf_token": jeton_page(client)}
        )

        response = client.get(f"/cahiers/{cahier_id}/export.pdf")
        assert response.status_code == 200
        assert response.mimetype == "application/pdf"
        assert response.data[:4] == b"%PDF"
        assert len(response.data) > 2000
        assert "DD-" in response.headers["Content-Disposition"]

    def test_export_pdf_version(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)
        remplir_section(client, cahier_id, "contexte", "- Contenu")
        confirmer(client, cahier_id)

        response = client.get(f"/cahiers/{cahier_id}/versions/1.pdf")
        assert response.status_code == 200
        assert response.data[:4] == b"%PDF"
        assert client.get(f"/cahiers/{cahier_id}/versions/99.pdf").status_code == 404


class TestPermissions:
    def _preparer(self, client, app, faux_ollama, create_user, login, csrf_token):
        faux_ollama.reponses = [REPONSE_CHAT, RESUME_TEST]
        create_user(email="demandeur@test.fr")
        login("demandeur@test.fr")
        resume_id = resume_confirme(client, csrf_token, app)
        cahier_id = creer_cahier(client, resume_id)
        remplir_section(client, cahier_id, "contexte", "- Contenu")
        return cahier_id

    def _connecter_role(self, client, create_user, login, email, role):
        client.post("/deconnexion", data={"csrf_token": jeton_page(client)})
        create_user(email=email, role=role)
        login(email)

    def test_responsable_et_admin_lecture_seule(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        cahier_id = self._preparer(client, app, faux_ollama, create_user, login, csrf_token)

        for email, role in [
            ("responsable@test.fr", Role.RESPONSABLE_IT),
            ("admin@test.fr", Role.ADMIN),
        ]:
            self._connecter_role(client, create_user, login, email, role)
            assert client.get(f"/cahiers/{cahier_id}").status_code == 200
            assert client.get(f"/cahiers/{cahier_id}/versions").status_code == 200
            pdf = client.get(f"/cahiers/{cahier_id}/export.pdf")
            assert pdf.status_code == 200
            assert pdf.data[:4] == b"%PDF"

            assert (
                client.post(
                    f"/cahiers/{cahier_id}/generer",
                    data={"csrf_token": jeton_page(client)},
                ).status_code
                == 403
            )
            assert (
                remplir_section(client, cahier_id, "contexte", "- Pirate").status_code
                == 403
            )
            assert (
                client.post(
                    f"/cahiers/{cahier_id}/sections/contexte/regenerer",
                    data={"csrf_token": jeton_page(client)},
                ).status_code
                == 403
            )
            assert confirmer(client, cahier_id).status_code == 403
            assert (
                client.post(
                    f"/cahiers/{cahier_id}/reouvrir",
                    data={"csrf_token": jeton_page(client)},
                ).status_code
                == 403
            )

    def test_autre_demandeur_403(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        cahier_id = self._preparer(client, app, faux_ollama, create_user, login, csrf_token)
        self._connecter_role(client, create_user, login, "autre@test.fr", Role.DEMANDEUR)

        assert client.get(f"/cahiers/{cahier_id}").status_code == 403
        assert client.get(f"/cahiers/{cahier_id}/export.pdf").status_code == 403

    def test_developpeur_403(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        cahier_id = self._preparer(client, app, faux_ollama, create_user, login, csrf_token)
        self._connecter_role(client, create_user, login, "dev@test.fr", Role.DEVELOPPEUR)

        assert client.get(f"/cahiers/{cahier_id}").status_code == 403

    def test_anonyme_redirige(self, client, app, faux_ollama, create_user, login, csrf_token):
        cahier_id = self._preparer(client, app, faux_ollama, create_user, login, csrf_token)
        client.post("/deconnexion", data={"csrf_token": jeton_page(client)})

        response = client.get(f"/cahiers/{cahier_id}")
        assert response.status_code == 302
        assert "/connexion" in response.headers["Location"]

    def test_cahier_inexistant_404(self, client, create_user, login):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        assert client.get("/cahiers/999").status_code == 404
