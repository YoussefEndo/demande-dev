import pytest
import requests

from app.services import ollama as module
from app.services.ollama import OllamaClient, OllamaIndisponible


class ReponseFactice:
    def __init__(self, statut=200, contenu="Réponse"):
        self.status_code = statut
        self._contenu = contenu

    def json(self):
        return {"message": {"content": self._contenu}}


def test_chat_reessaie_apres_erreur_serveur(monkeypatch):
    appels = []
    reponses = [ReponseFactice(500), ReponseFactice(200, "OK")]

    def faux_post(*args, **kwargs):
        appels.append(kwargs)
        return reponses.pop(0)

    monkeypatch.setattr(module.requests, "post", faux_post)
    client = OllamaClient(
        "http://ollama.local",
        "modele",
        timeout=12,
        connect_timeout=3,
        retry_attempts=1,
        retry_backoff=0,
    )
    assert client.chat([{"role": "user", "content": "Bonjour"}]) == "OK"
    assert len(appels) == 2
    assert appels[0]["timeout"] == (3, 12)


def test_chat_ne_reessaie_pas_un_timeout(monkeypatch):
    appels = []

    def faux_post(*args, **kwargs):
        appels.append(kwargs)
        raise requests.Timeout()

    monkeypatch.setattr(module.requests, "post", faux_post)
    client = OllamaClient(
        "http://ollama.local",
        "modele",
        retry_attempts=3,
        retry_backoff=0,
    )
    with pytest.raises(OllamaIndisponible, match="temps imparti"):
        client.chat([{"role": "user", "content": "Bonjour"}])
    assert len(appels) == 1


def test_chat_reessaie_une_connexion_refusee(monkeypatch):
    appels = []
    reponses = [requests.ConnectionError(), ReponseFactice(200, "OK")]

    def faux_post(*args, **kwargs):
        appels.append(kwargs)
        resultat = reponses.pop(0)
        if isinstance(resultat, Exception):
            raise resultat
        return resultat

    monkeypatch.setattr(module.requests, "post", faux_post)
    client = OllamaClient(
        "http://ollama.local",
        "modele",
        retry_attempts=1,
        retry_backoff=0,
    )
    assert client.chat([{"role": "user", "content": "Bonjour"}]) == "OK"
    assert len(appels) == 2


def test_list_models_utilise_un_delai_de_connexion_court(monkeypatch):
    appels = []

    class ReponseModeles:
        def raise_for_status(self):
            return None

        def json(self):
            return {"models": [{"name": "modele:latest"}]}

    def faux_get(*args, **kwargs):
        appels.append(kwargs)
        return ReponseModeles()

    monkeypatch.setattr(module.requests, "get", faux_get)
    client = OllamaClient("http://ollama.local", "modele", connect_timeout=2)
    assert client.list_models() == ["modele:latest"]
    assert appels[0]["timeout"] == (2, 5)
