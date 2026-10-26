document.addEventListener("DOMContentLoaded", () => {
    const app = document.getElementById("chat-app");
    if (!app) return;

    const apiUrl = app.dataset.apiUrl;
    const statutUrl = app.dataset.statutUrl;
    const csrf = app.dataset.csrf;
    const messagesEl = document.getElementById("chat-messages");
    const form = document.getElementById("chat-form");
    const input = document.getElementById("chat-input");
    const bouton = document.getElementById("chat-send");
    const erreurEl = document.getElementById("chat-erreur");
    const statutEl = document.getElementById("chat-statut");
    const titreEl = document.getElementById("chat-titre");

    let enCours = false;

    const defiler = () => {
        messagesEl.scrollTop = messagesEl.scrollHeight;
    };

    const ajouterBulle = (role, texte) => {
        const bulle = document.createElement("div");
        bulle.className = "chat-bubble chat-bubble-" + role;

        const avatar = document.createElement("div");
        avatar.className = "chat-avatar";
        avatar.setAttribute("aria-hidden", "true");
        avatar.textContent = role === "user" ? "Moi" : "IA";

        const contenu = document.createElement("div");
        contenu.className = "chat-texte";

        const auteur = document.createElement("p");
        auteur.className = "chat-auteur";
        auteur.textContent = role === "user" ? "Moi" : "Assistant Demande Dev";

        const corps = document.createElement("p");
        corps.className = "chat-contenu";
        corps.textContent = texte;

        contenu.append(auteur, corps);
        bulle.append(avatar, contenu);
        messagesEl.appendChild(bulle);
        defiler();
        return bulle;
    };

    const ajouterIndicateur = () => {
        const bulle = ajouterBulle("assistant", "L'assistant rédige sa réponse...");
        bulle.id = "chat-indicateur";
        bulle.classList.add("chat-bulle-attente");
        return bulle;
    };

    const afficherErreur = (texte, variante) => {
        erreurEl.textContent = texte;
        erreurEl.className = "chat-erreur" + (variante ? " chat-erreur-" + variante : "");
        erreurEl.hidden = false;
    };

    const masquerErreur = () => {
        erreurEl.hidden = true;
    };

    const verrouiller = (actif) => {
        enCours = actif;
        input.disabled = actif;
        bouton.disabled = actif;
    };

    const envoyer = async (texte) => {
        if (enCours) return;
        masquerErreur();
        ajouterBulle("user", texte);
        input.value = "";
        verrouiller(true);
        ajouterIndicateur();

        try {
            const reponse = await fetch(apiUrl, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": csrf,
                },
                body: JSON.stringify({ message: texte }),
            });
            const donnees = await reponse.json().catch(() => ({}));

            document.getElementById("chat-indicateur")?.remove();

            if (!reponse.ok) {
                afficherErreur(donnees.erreur || "Une erreur est survenue. Réessayez.");
                input.value = texte;
                return;
            }

            ajouterBulle("assistant", donnees.reponse);
            if (donnees.titre) {
                titreEl.textContent = donnees.titre;
                document.title = donnees.titre + " - Assistant IA - Demande Dev";
            }
        } catch (erreur) {
            document.getElementById("chat-indicateur")?.remove();
            afficherErreur("Impossible de contacter le serveur. Vérifiez votre connexion puis réessayez.");
            input.value = texte;
        } finally {
            verrouiller(false);
            input.focus();
        }
    };

    const verifierStatut = async () => {
        try {
            const reponse = await fetch(statutUrl, { headers: { Accept: "application/json" } });
            const donnees = await reponse.json();
            if (donnees.disponible) {
                statutEl.textContent = "Service IA disponible (modèle " + donnees.modele + ")";
                statutEl.classList.remove("page-subtitle-erreur");
            } else {
                statutEl.textContent = "Service IA indisponible";
                statutEl.classList.add("page-subtitle-erreur");
                afficherErreur(donnees.message || "Le service IA est indisponible.", "warning");
            }
        } catch (erreur) {
            statutEl.textContent = "Service IA indisponible";
            statutEl.classList.add("page-subtitle-erreur");
        }
    };

    form.addEventListener("submit", (evenement) => {
        evenement.preventDefault();
        const texte = input.value.trim();
        if (!texte) return;
        envoyer(texte);
    });

    input.addEventListener("keydown", (evenement) => {
        if (evenement.key === "Enter" && !evenement.shiftKey) {
            evenement.preventDefault();
            form.requestSubmit();
        }
    });

    verifierStatut();
    defiler();
    input.focus();
});
