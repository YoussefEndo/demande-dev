import requests

import pytest

from app.assistant import MESSAGE_ACCUEIL, TITRE_PAR_DEFAUT
from app.extensions import db
from app.models import ChatConversation, ChatMessage, ChatRole, Role
from app.services.ollama import (
    OllamaClient,
    OllamaError,
    OllamaIndisponible,
    OllamaModeleAbsent,
)

REPONSE_TEST = "Pouvez-vous préciser les utilisateurs concernés par ce besoin ?"


class FauxOllama:
    def __init__(self, reponse=REPONSE_TEST, erreur=None, modele_installe=True):
        self.reponse = reponse
        self.erreur = erreur
        self.modele_installe_resultat = modele_installe
        self.appels = []

    def chat(self, messages, options=None):
        self.appels.append(messages)
        if self.erreur:
            raise self.erreur
        return self.reponse

    def list_models(self):
        if self.erreur:
            raise self.erreur
        return ["qwen2.5:7b", "qwen2.5-coder:7b"]

    def modele_installe(self):
        if self.erreur:
            raise self.erreur
        return self.modele_installe_resultat


@pytest.fixture
def faux_ollama(app, monkeypatch):
    faux = FauxOllama()
    monkeypatch.setattr("app.assistant.client_ollama", lambda: faux)
    return faux


def messages_en_base(app, conversation_id):
    with app.app_context():
        conversation = db.session.get(ChatConversation, conversation_id)
        return [(m.role, m.contenu) for m in conversation.messages]


def creer_conversation_reelle(client, csrf_token):
    jeton = csrf_token("/assistant")
    response = client.post("/assistant/nouvelle", data={"csrf_token": jeton})
    assert response.status_code == 302
    return int(response.headers["Location"].rstrip("/").split("/")[-1])


class TestAccesAssistant:
    def test_anonyme_redirige_vers_connexion(self, client):
        response = client.get("/assistant")
        assert response.status_code == 302
        assert "/connexion" in response.headers["Location"]

    def test_developpeur_403(self, client, create_user, login):
        create_user(email="dev@test.fr", role=Role.DEVELOPPEUR)
        login("dev@test.fr")
        assert client.get("/assistant").status_code == 403

    def test_demandeur_accede(self, client, create_user, login):
        create_user(email="demandeur@test.fr", role=Role.DEMANDEUR)
        login("demandeur@test.fr")
        response = client.get("/assistant")
        assert response.status_code == 200
        assert "Aucune conversation pour le moment" in response.get_data(as_text=True)

    def test_responsable_accede(self, client, create_user, login):
        create_user(email="responsable@test.fr", role=Role.RESPONSABLE_IT)
        login("responsable@test.fr")
        assert client.get("/assistant").status_code == 200


class TestConversations:
    def test_nouvelle_conversation_avec_message_accueil(
        self, client, app, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        jeton = csrf_token("/assistant")
        response = client.post("/assistant/nouvelle", data={"csrf_token": jeton})
        assert response.status_code == 302
        with app.app_context():
            conversation = db.session.execute(db.select(ChatConversation)).scalar_one()
            messages = [(m.role, m.contenu) for m in conversation.messages]
        assert conversation.titre == TITRE_PAR_DEFAUT
        assert messages == [(ChatRole.ASSISTANT, MESSAGE_ACCUEIL)]

    def test_nouvelle_conversation_sans_csrf_refusee(self, client, app, create_user, login):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        response = client.post("/assistant/nouvelle", data={})
        assert response.status_code == 400
        with app.app_context():
            assert db.session.execute(db.select(ChatConversation)).first() is None

    def test_liste_montre_uniquement_ses_conversations(
        self, client, create_user, create_conversation, login
    ):
        moi = create_user(email="moi@test.fr")
        autre = create_user(email="autre@test.fr")
        create_conversation(user_id=moi, titre="Ma discussion")
        create_conversation(user_id=autre, titre="Discussion d'autrui")
        login("moi@test.fr")
        html = client.get("/assistant").get_data(as_text=True)
        assert "Ma discussion" in html
        assert "Discussion d'autrui" not in html

    def test_chat_affiche_le_message_daccueil(self, client, create_user, login, csrf_token):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = creer_conversation_reelle(client, csrf_token)
        html = client.get(f"/assistant/{conversation_id}").get_data(as_text=True)
        assert "Décrivez votre besoin en quelques mots" in html
        assert "règles métier et les contraintes" in html
        assert 'id="chat-app"' in html

    def test_conversation_dautrui_403(self, client, create_user, create_conversation, login):
        autre_id = create_user(email="autre@test.fr")
        conversation_id = create_conversation(user_id=autre_id)
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        assert client.get(f"/assistant/{conversation_id}").status_code == 403

    def test_conversation_inexistante_404(self, client, create_user, login):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        assert client.get("/assistant/999").status_code == 404


class TestMessagerie:
    def test_envoi_message_cree_la_reponse(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = creer_conversation_reelle(client, csrf_token)
        jeton = csrf_token(f"/assistant/{conversation_id}")
        response = client.post(
            f"/assistant/{conversation_id}/messages",
            json={"message": "Je veux exporter les rapports en CSV."},
            headers={"X-CSRFToken": jeton},
        )
        assert response.status_code == 200
        donnees = response.get_json()
        assert donnees["reponse"] == REPONSE_TEST
        assert messages_en_base(app, conversation_id) == [
            (ChatRole.ASSISTANT, MESSAGE_ACCUEIL),
            (ChatRole.USER, "Je veux exporter les rapports en CSV."),
            (ChatRole.ASSISTANT, REPONSE_TEST),
        ]

    def test_premier_message_devient_le_titre(
        self, client, app, faux_ollama, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = creer_conversation_reelle(client, csrf_token)
        jeton = csrf_token(f"/assistant/{conversation_id}")
        texte = "Je veux un tableau de bord pour suivre les livraisons."
        response = client.post(
            f"/assistant/{conversation_id}/messages",
            json={"message": texte},
            headers={"X-CSRFToken": jeton},
        )
        assert response.get_json()["titre"] == texte

    def test_titre_personnalise_non_ecrase(
        self, client, app, faux_ollama, create_user, create_conversation, login, csrf_token
    ):
        user_id = create_user(email="moi@test.fr")
        conversation_id = create_conversation(user_id=user_id, titre="Déjà nommée")
        login("moi@test.fr")
        jeton = csrf_token(f"/assistant/{conversation_id}")
        response = client.post(
            f"/assistant/{conversation_id}/messages",
            json={"message": "Un autre message."},
            headers={"X-CSRFToken": jeton},
        )
        assert response.get_json()["titre"] == "Déjà nommée"

    def test_prompt_contient_systeme_et_historique(
        self, client, faux_ollama, create_user, login, csrf_token
    ):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        conversation_id = creer_conversation_reelle(client, csrf_token)
        jeton = csrf_token(f"/assistant/{conversation_id}")
        client.post(
            f"/assistant/{conversation_id}/messages",
            json={"message": "Mon message."},
            headers={"X-CSRFToken": jeton},
        )
        assert len(faux_ollama.appels) == 1
        prompt = faux_ollama.appels[0]
        assert prompt[0]["role"] == "system"
        assert "Darija" in prompt[0]["content"]
        assert prompt[1] == {"role": "assistant", "content": MESSAGE_ACCUEIL}
        assert prompt[2] == {"role": "user", "content": "Mon message."}

    def test_message_vide_refuse(
        self, client, app, faux_ollama, create_user, create_conversation, login, csrf_token
    ):
        user_id = create_user(email="moi@test.fr")
        conversation_id = create_conversation(user_id=user_id)
        login("moi@test.fr")
        jeton = csrf_token(f"/assistant/{conversation_id}")
        response = client.post(
            f"/assistant/{conversation_id}/messages",
            json={"message": "   "},
            headers={"X-CSRFToken": jeton},
        )
        assert response.status_code == 400
        assert messages_en_base(app, conversation_id) == []

    def test_message_trop_long_refuse(
        self, client, app, faux_ollama, create_user, create_conversation, login, csrf_token
    ):
        user_id = create_user(email="moi@test.fr")
        conversation_id = create_conversation(user_id=user_id)
        login("moi@test.fr")
        jeton = csrf_token(f"/assistant/{conversation_id}")
        response = client.post(
            f"/assistant/{conversation_id}/messages",
            json={"message": "a" * 2001},
            headers={"X-CSRFToken": jeton},
        )
        assert response.status_code == 400

    def test_sans_csrf_refuse(
        self, client, faux_ollama, create_user, create_conversation, login
    ):
        user_id = create_user(email="moi@test.fr")
        conversation_id = create_conversation(user_id=user_id)
        login("moi@test.fr")
        response = client.post(
            f"/assistant/{conversation_id}/messages",
            json={"message": "Bonjour"},
        )
        assert response.status_code == 400

    def test_ollama_arrete_503_message_utilisateur_conserve(
        self, client, app, faux_ollama, create_user, create_conversation, login, csrf_token
    ):
        faux_ollama.erreur = OllamaIndisponible("Le service Ollama n'est pas démarré.")
        user_id = create_user(email="moi@test.fr")
        conversation_id = create_conversation(user_id=user_id)
        login("moi@test.fr")
        jeton = csrf_token(f"/assistant/{conversation_id}")
        response = client.post(
            f"/assistant/{conversation_id}/messages",
            json={"message": "Ma question importante."},
            headers={"X-CSRFToken": jeton},
        )
        assert response.status_code == 503
        assert "Ollama" in response.get_json()["erreur"]
        assert messages_en_base(app, conversation_id) == [(ChatRole.USER, "Ma question importante.")]

    def test_modele_absent_503_avec_commande_pull(
        self, client, faux_ollama, create_user, create_conversation, login, csrf_token
    ):
        faux_ollama.erreur = OllamaModeleAbsent("modèle manquant")
        user_id = create_user(email="moi@test.fr")
        conversation_id = create_conversation(user_id=user_id)
        login("moi@test.fr")
        jeton = csrf_token(f"/assistant/{conversation_id}")
        response = client.post(
            f"/assistant/{conversation_id}/messages",
            json={"message": "Bonjour"},
            headers={"X-CSRFToken": jeton},
        )
        assert response.status_code == 503

    def test_erreur_generique_502(
        self, client, faux_ollama, create_user, create_conversation, login, csrf_token
    ):
        faux_ollama.erreur = OllamaError("Réponse vide du modèle.")
        user_id = create_user(email="moi@test.fr")
        conversation_id = create_conversation(user_id=user_id)
        login("moi@test.fr")
        jeton = csrf_token(f"/assistant/{conversation_id}")
        response = client.post(
            f"/assistant/{conversation_id}/messages",
            json={"message": "Bonjour"},
            headers={"X-CSRFToken": jeton},
        )
        assert response.status_code == 502

    def test_message_vers_conversation_dautrui_403(
        self, client, faux_ollama, create_user, create_conversation, login, csrf_token
    ):
        autre_id = create_user(email="autre@test.fr")
        conversation_id = create_conversation(user_id=autre_id)
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        jeton = csrf_token("/assistant")
        response = client.post(
            f"/assistant/{conversation_id}/messages",
            json={"message": "Bonjour"},
            headers={"X-CSRFToken": jeton},
        )
        assert response.status_code == 403


class TestStatut:
    def test_statut_disponible(self, client, app, faux_ollama, create_user, login):
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        donnees = client.get("/assistant/statut").get_json()
        assert donnees["disponible"] is True
        assert donnees["modele"] == app.config["OLLAMA_MODEL"]

    def test_statut_ollama_arrete(self, client, faux_ollama, create_user, login):
        faux_ollama.erreur = OllamaIndisponible("Le service Ollama n'est pas joignable.")
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        donnees = client.get("/assistant/statut").get_json()
        assert donnees["disponible"] is False
        assert "Ollama" in donnees["message"]

    def test_statut_modele_non_installe(self, client, app, faux_ollama, create_user, login):
        faux_ollama.modele_installe_resultat = False
        create_user(email="moi@test.fr")
        login("moi@test.fr")
        donnees = client.get("/assistant/statut").get_json()
        assert donnees["disponible"] is False
        assert "ollama pull" in donnees["message"]


class FausseReponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)

    def json(self):
        return self._payload


class TestServiceOllama:
    def test_chat_retourne_le_contenu(self, monkeypatch):
        monkeypatch.setattr(
            "app.services.ollama.requests.post",
            lambda *a, **k: FausseReponse(200, {"message": {"content": "  Bonjour  "}}),
        )
        client = OllamaClient("http://localhost:11434", "qwen2.5:7b")
        assert client.chat([{"role": "user", "content": "Salut"}]) == "Bonjour"

    def test_chat_ollama_arrete(self, monkeypatch):
        def leve(*a, **k):
            raise requests.ConnectionError()

        monkeypatch.setattr("app.services.ollama.requests.post", leve)
        client = OllamaClient("http://localhost:11434", "qwen2.5:7b")
        with pytest.raises(OllamaIndisponible):
            client.chat([])

    def test_chat_timeout(self, monkeypatch):
        def leve(*a, **k):
            raise requests.Timeout()

        monkeypatch.setattr("app.services.ollama.requests.post", leve)
        client = OllamaClient("http://localhost:11434", "qwen2.5:7b")
        with pytest.raises(OllamaIndisponible):
            client.chat([])

    def test_chat_modele_absent(self, monkeypatch):
        monkeypatch.setattr(
            "app.services.ollama.requests.post",
            lambda *a, **k: FausseReponse(404, {"error": "model not found"}),
        )
        client = OllamaClient("http://localhost:11434", "introuvable:1b")
        with pytest.raises(OllamaModeleAbsent) as erreur:
            client.chat([])
        assert "ollama pull introuvable:1b" in str(erreur.value)

    def test_chat_erreur_http(self, monkeypatch):
        monkeypatch.setattr(
            "app.services.ollama.requests.post",
            lambda *a, **k: FausseReponse(500, {}),
        )
        client = OllamaClient("http://localhost:11434", "qwen2.5:7b")
        with pytest.raises(OllamaError):
            client.chat([])

    def test_chat_reponse_vide(self, monkeypatch):
        monkeypatch.setattr(
            "app.services.ollama.requests.post",
            lambda *a, **k: FausseReponse(200, {"message": {"content": "   "}}),
        )
        client = OllamaClient("http://localhost:11434", "qwen2.5:7b")
        with pytest.raises(OllamaError):
            client.chat([])

    def test_list_models(self, monkeypatch):
        monkeypatch.setattr(
            "app.services.ollama.requests.get",
            lambda *a, **k: FausseReponse(200, {"models": [{"name": "a:1b"}, {"name": "b:2b"}]}),
        )
        client = OllamaClient("http://localhost:11434", "a:1b")
        assert client.list_models() == ["a:1b", "b:2b"]

    def test_list_models_ollama_arrete(self, monkeypatch):
        def leve(*a, **k):
            raise requests.ConnectionError()

        monkeypatch.setattr("app.services.ollama.requests.get", leve)
        client = OllamaClient("http://localhost:11434", "a:1b")
        with pytest.raises(OllamaIndisponible):
            client.list_models()

    def test_modele_installe(self, monkeypatch):
        monkeypatch.setattr(
            "app.services.ollama.requests.get",
            lambda *a, **k: FausseReponse(200, {"models": [{"name": "qwen2.5:7b"}]}),
        )
        client = OllamaClient("http://localhost:11434", "qwen2.5:7b")
        assert client.modele_installe() is True

    def test_modele_non_installe(self, monkeypatch):
        monkeypatch.setattr(
            "app.services.ollama.requests.get",
            lambda *a, **k: FausseReponse(200, {"models": [{"name": "autre:1b"}]}),
        )
        client = OllamaClient("http://localhost:11434", "qwen2.5:7b")
        assert client.modele_installe() is False
