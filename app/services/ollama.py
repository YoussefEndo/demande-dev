import time

import requests

SYSTEM_PROMPT = (
    "Tu es l'assistant de « Demande Dev », une application de gestion de demandes de "
    "développement. Ton rôle : aider un demandeur à clarifier son besoin logiciel avant la "
    "rédaction du cahier des charges. Pose des questions progressives, une ou deux à la fois, "
    "pour identifier successivement : 1) le problème ou besoin réel, 2) les utilisateurs "
    "concernés, 3) les fonctionnalités attendues, 4) les règles métier, 5) les contraintes "
    "(délais, technique, budget). L'utilisateur peut écrire en français, en arabe ou en Darija "
    "marocaine, et parfois mélanger les langues : comprends tout cela, mais réponds toujours "
    "en français simple et clair. Sois concis (trois à cinq phrases maximum), bienveillant, "
    "reformule brièvement ce que tu as compris avant de poser la question suivante, et ne "
    "rédige pas encore de cahier des charges."
)

STRUCTURATION_SYSTEM = (
    "Tu structures le résumé du besoin logiciel exprimé dans une conversation entre un "
    "demandeur et un assistant. Utilise exclusivement les informations présentes dans la "
    "conversation : n'invente aucune information. Si une information est absente ou "
    "incertaine, écris exactement « À confirmer » à la place du contenu (ou à côté de "
    "l'élément concerné). Réponds en français, uniquement avec le résumé, sans introduction "
    "ni conclusion, en respectant exactement cette structure :\n"
    "## Contexte et problématique\n"
    "## Objectifs du projet\n"
    "## Utilisateurs concernés\n"
    "## Fonctionnalités identifiées\n"
    "## Règles métier\n"
    "## Contraintes techniques ou organisationnelles\n"
    "## Priorités et périmètre MVP\n"
    "## Questions restant à clarifier\n"
    "Chaque section contient des puces commençant par « - ». Si la conversation ne permet "
    "pas de remplir une section, écris « - À confirmer »."
)

CAHIER_SYSTEM = (
    "Tu es rédacteur de cahiers des charges logiciels pour l'application « Demande Dev ». "
    "À partir du résumé de besoin fourni, rédige un cahier des charges professionnel en français. "
    "Règles strictes : utilise uniquement les informations du résumé ; n'invente aucune "
    "fonctionnalité, contrainte, date ni chiffre ; si une information est absente ou incertaine, "
    "écris « À confirmer » ; n'invente jamais de dates (pour le planning, décris des phases et "
    "écris « À confirmer » pour les durées et les dates). Réponds uniquement avec les sections, "
    "sans introduction ni conclusion, au format exact suivant : une ligne « [[code]] » puis le "
    "contenu de la section, pour chacun de ces codes dans cet ordre :\n"
    "[[contexte]] : contexte et problématique (2 à 4 puces).\n"
    "[[objectifs]] : objectifs du projet (2 à 4 puces).\n"
    "[[utilisateurs]] : utilisateurs et rôles (puces « rôle : description »).\n"
    "[[perimetre]] : périmètre fonctionnel, avec une sous-liste « Inclus : » et une sous-liste "
    "« Exclu : ».\n"
    "[[fonctionnalites]] : fonctionnalités détaillées, une puce par fonctionnalité (F1, F2…).\n"
    "[[user_stories]] : user stories « En tant que …, je veux … afin de … » avec 2 à 3 critères "
    "d'acceptation par story, au format « Étant donné … quand … alors … ».\n"
    "[[regles_metier]] : règles métier numérotées (RM1, RM2…).\n"
    "[[exigences]] : exigences non fonctionnelles, avec des puces pour la sécurité, la "
    "performance, la disponibilité et l'ergonomie.\n"
    "[[contraintes]] : contraintes et hypothèses (puces).\n"
    "[[planning]] : planning prévisionnel en phases (puces) ; durées et dates « À confirmer ».\n"
    "[[livrables]] : livrables attendus (puces).\n"
    "[[validation]] : modalités de validation (puces).\n"
    "Contenu concis et professionnel : puces courtes, pas de texte de remplissage."
)


def cahier_section_system(titre, code):
    return (
        "Tu es rédacteur de cahiers des charges logiciels. Régénère uniquement la section "
        f"« {titre} » (code [[{code}]]) d'un cahier des charges, à partir du résumé de besoin "
        "fourni et de la version actuelle de cette section. Utilise uniquement ces informations : "
        "n'invente aucune fonctionnalité, contrainte, date ni chiffre ; si une information est "
        "absente ou incertaine, écris « À confirmer ». Réponds uniquement avec le contenu de la "
        "section, en puces courtes, sans titre, sans balise [[code]] et sans commentaire."
    )


class OllamaError(Exception):
    pass


class OllamaIndisponible(OllamaError):
    pass


class OllamaModeleAbsent(OllamaError):
    pass


class OllamaClient:
    def __init__(
        self,
        base_url,
        modele,
        timeout=180,
        connect_timeout=5,
        retry_attempts=1,
        retry_backoff=0.5,
    ):
        self.base_url = base_url.rstrip("/")
        self.modele = modele
        self.timeout = timeout
        self.connect_timeout = connect_timeout
        self.retry_attempts = max(0, retry_attempts)
        self.retry_backoff = max(0, retry_backoff)

    def list_models(self):
        try:
            response = requests.get(
                f"{self.base_url}/api/tags",
                timeout=(self.connect_timeout, 5),
            )
            response.raise_for_status()
        except requests.RequestException:
            raise OllamaIndisponible(
                "Le service Ollama n'est pas joignable. Vérifiez qu'il est démarré."
            )
        return [modele.get("name", "") for modele in response.json().get("models", [])]

    def modele_installe(self):
        noms = self.list_models()
        return any(nom == self.modele or nom.split(":")[0] == self.modele for nom in noms)

    def chat(self, messages, options=None):
        payload = {
            "model": self.modele,
            "messages": messages,
            "stream": False,
            "options": {"num_ctx": 8192, **(options or {})},
        }
        for tentative in range(self.retry_attempts + 1):
            try:
                response = requests.post(
                    f"{self.base_url}/api/chat",
                    json=payload,
                    timeout=(self.connect_timeout, self.timeout),
                )
            except requests.ConnectionError as erreur:
                if tentative < self.retry_attempts:
                    time.sleep(self.retry_backoff)
                    continue
                raise OllamaIndisponible(
                    "Le service Ollama n'est pas démarré. Lancez « ollama serve » puis réessayez."
                ) from erreur
            except requests.Timeout as erreur:
                raise OllamaIndisponible(
                    "Ollama n'a pas répondu dans le temps imparti. Réessayez ou choisissez un modèle plus léger."
                ) from erreur
            except requests.RequestException as erreur:
                raise OllamaIndisponible("Erreur de communication avec Ollama.") from erreur

            if response.status_code == 404:
                raise OllamaModeleAbsent(
                    f"Le modèle « {self.modele} » n'est pas installé. Lancez : ollama pull {self.modele}"
                )
            if response.status_code >= 500 and tentative < self.retry_attempts:
                time.sleep(self.retry_backoff)
                continue
            if response.status_code >= 400:
                raise OllamaError(
                    f"Ollama a renvoyé une erreur (HTTP {response.status_code})."
                )
            break
        else:
            raise OllamaError("Ollama n'a pas renvoyé de réponse.")

        contenu = (response.json().get("message", {}).get("content") or "").strip()
        if not contenu:
            raise OllamaError("Le modèle a renvoyé une réponse vide.")
        return contenu
