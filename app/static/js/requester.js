document.addEventListener("DOMContentLoaded", () => {
    const globalSearch = document.querySelector("#global-search");
    document.addEventListener("keydown", (event) => {
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k" && globalSearch) {
            event.preventDefault();
            globalSearch.focus();
        }
        if (event.key === "Escape" && document.activeElement === globalSearch) {
            globalSearch.blur();
        }
    });

    const menus = document.querySelectorAll(".requester-user-menu");
    menus.forEach((menu) => {
        document.addEventListener("click", (event) => {
            if (menu.open && !menu.contains(event.target)) {
                menu.open = false;
            }
        });
        menu.addEventListener("keydown", (event) => {
            if (event.key === "Escape") {
                menu.open = false;
            }
        });
    });

    const descriptionsTaches = document.querySelectorAll("[data-tache-description]");
    const lignesApercuDescription = 4;
    const rafraichissementsDescriptions = [];

    const descriptionDepasse = (description) => {
        description.classList.remove("tache-description-repliee");
        const hauteurLigne = parseFloat(window.getComputedStyle(description).lineHeight);
        if (!Number.isFinite(hauteurLigne) || hauteurLigne <= 0) return false;
        return description.scrollHeight > hauteurLigne * lignesApercuDescription + 1;
    };

    descriptionsTaches.forEach((description) => {
        const bouton = document.createElement("button");
        bouton.type = "button";
        bouton.className = "tache-description-toggle";
        bouton.hidden = true;
        if (description.id) bouton.setAttribute("aria-controls", description.id);
        description.insertAdjacentElement("afterend", bouton);

        let depliee = false;

        const rafraichir = () => {
            const depasse = descriptionDepasse(description);
            if (!depasse) depliee = false;
            bouton.hidden = !depasse;
            description.classList.toggle("tache-description-repliee", depasse && !depliee);
            const libelle = depliee
                ? (description.dataset.labelHide || "Voir moins")
                : (description.dataset.labelShow || "Voir plus");
            bouton.textContent = libelle;
            bouton.setAttribute("aria-label", libelle);
            bouton.setAttribute("aria-expanded", String(depliee));
        };

        bouton.addEventListener("click", () => {
            depliee = !depliee;
            rafraichir();
        });

        rafraichissementsDescriptions.push(rafraichir);
        window.requestAnimationFrame(rafraichir);
    });

    if (rafraichissementsDescriptions.length) {
        let minuterieDescription;
        window.addEventListener("resize", () => {
            window.clearTimeout(minuterieDescription);
            minuterieDescription = window.setTimeout(() => {
                rafraichissementsDescriptions.forEach((rafraichir) => rafraichir());
            }, 150);
        });
        window.addEventListener("load", () => {
            rafraichissementsDescriptions.forEach((rafraichir) => rafraichir());
        }, { once: true });
    }

    const wizard = document.querySelector("[data-wizard]");
    if (!wizard) return;

    const steps = Array.from(wizard.querySelectorAll("[data-wizard-step]"));
    const indicators = Array.from(wizard.querySelectorAll("[data-wizard-indicator]"));
    const nextButton = wizard.querySelector("[data-wizard-next]");
    const prevButton = wizard.querySelector("[data-wizard-prev]");
    const form = wizard.closest("form") || wizard.querySelector("form");
    let current = 0;

    if (!steps.length) return;

    wizard.classList.add("rq-wizard-js");

    const message = (key, fallback) => wizard.dataset[key] || fallback;

    const errorStep = steps.findIndex((step) => step.querySelector(".form-error"));
    current = errorStep >= 0 ? errorStep : 0;

    const champTitre = wizard.querySelector("[name='titre']");
    const champDescription = wizard.querySelector("[name='description']");
    const champType = wizard.querySelector("[name='type_demande']");
    const champPriorite = wizard.querySelector("[name='priorite']");

    const clearClientError = (container) => {
        const existing = container.querySelector(".rq-client-error");
        if (existing) existing.remove();
    };

    const afficherErreur = (container, message) => {
        clearClientError(container);
        const paragraphe = document.createElement("p");
        paragraphe.className = "form-error rq-client-error";
        paragraphe.textContent = message;
        container.appendChild(paragraphe);
    };

    const valeurRadio = (name) => {
        const selection = wizard.querySelector(`[name='${name}']:checked`);
        return selection;
    };

    const validationEtape = (index) => {
        const etape = steps[index];
        clearClientError(etape);

        if (index === 0) {
            if (!champTitre || champTitre.value.trim().length < 5) {
                afficherErreur(etape, message("msgTitle", "Le titre doit contenir au moins 5 caractères."));
                if (champTitre) champTitre.focus();
                return false;
            }
        }

        if (index === 1) {
            if (champType && !valeurRadio("type_demande")) {
                afficherErreur(etape, message("msgType", "Sélectionnez un type de demande."));
                return false;
            }
            if (champPriorite && !valeurRadio("priorite")) {
                afficherErreur(etape, message("msgPriority", "Sélectionnez une priorité."));
                return false;
            }
        }

        return true;
    };

    const mettreAJourResume = () => {
        const titre = wizard.querySelector("[data-summary-title]");
        const type = wizard.querySelector("[data-summary-type]");
        const priorite = wizard.querySelector("[data-summary-priority]");
        const description = wizard.querySelector("[data-summary-description]");
        const typeChoisi = valeurRadio("type_demande");
        const prioriteChoisie = valeurRadio("priorite");

        if (titre) {
            titre.textContent = champTitre && champTitre.value.trim()
                ? champTitre.value.trim()
                : message("msgEmptyTitle", "À compléter");
        }
        if (type) {
            type.textContent = typeChoisi
                ? (typeChoisi.dataset.label || typeChoisi.value)
                : message("msgSelect", "À sélectionner");
        }
        if (priorite) {
            priorite.textContent = prioriteChoisie
                ? (prioriteChoisie.dataset.label || prioriteChoisie.value)
                : message("msgSelect", "À sélectionner");
        }
        if (description) {
            const texte = champDescription ? champDescription.value.trim() : "";
            description.textContent = texte || message("msgNoDescription", "Aucune description pour le moment.");
        }
    };

    const mettreAJourNavigation = () => {
        steps.forEach((step, index) => {
            step.hidden = index !== current;
        });

        indicators.forEach((indicator, index) => {
            indicator.classList.toggle("active", index === current);
            indicator.classList.toggle("done", index < current);
            if (index === current) {
                indicator.setAttribute("aria-current", "step");
            } else {
                indicator.removeAttribute("aria-current");
            }
        });

        if (prevButton) prevButton.hidden = current === 0;
        if (nextButton) nextButton.hidden = current === steps.length - 1;

        if (current === steps.length - 1) {
            mettreAJourResume();
        }
    };

    const allerA = (index) => {
        current = Math.max(0, Math.min(index, steps.length - 1));
        mettreAJourNavigation();
    };

    if (nextButton) {
        nextButton.addEventListener("click", () => {
            if (validationEtape(current)) allerA(current + 1);
        });
    }

    if (prevButton) {
        prevButton.addEventListener("click", () => allerA(current - 1));
    }

    wizard.querySelectorAll("[name='type_demande'], [name='priorite']").forEach((champ) => {
        champ.addEventListener("change", () => {
            const etape = champ.closest("[data-wizard-step]");
            if (etape) clearClientError(etape);
            mettreAJourResume();
        });
    });

    if (champTitre) {
        champTitre.addEventListener("input", () => {
            clearClientError(champTitre.closest("[data-wizard-step]"));
            mettreAJourResume();
        });
    }

    if (champDescription) {
        champDescription.addEventListener("input", () => {
            const compteur = wizard.querySelector("[data-char-count]");
            if (compteur) compteur.textContent = `${champDescription.value.length} / 5000`;
            mettreAJourResume();
        });
    }

    wizard.querySelectorAll("form").forEach((formInterne) => {
        formInterne.addEventListener("keydown", (event) => {
            if (event.key !== "Enter" || event.target.tagName === "TEXTAREA") return;
            if (event.target.tagName === "BUTTON") return;
            if (current < steps.length - 1) {
                event.preventDefault();
                if (nextButton) nextButton.click();
            }
        });
    });

    if (form) {
        form.addEventListener("keydown", (event) => {
            if (event.key !== "Enter" || event.target.tagName === "TEXTAREA") return;
            if (event.target.tagName === "BUTTON") return;
            if (current < steps.length - 1) {
                event.preventDefault();
                if (nextButton) nextButton.click();
            }
        });

        form.addEventListener("submit", (event) => {
            const submitter = event.submitter;
            const envoi = submitter && submitter.name === "submit_request";
            const validations = [0, 1];

            for (const index of validations) {
                if (!validationEtape(index)) {
                    event.preventDefault();
                    allerA(index);
                    return;
                }
            }

            if (envoi && champDescription && !champDescription.value.trim()) {
                event.preventDefault();
                const etape = champDescription.closest("[data-wizard-step]");
                if (etape) {
                    afficherErreur(etape, message("msgDescriptionRequired", "Ajoutez une description avant de soumettre la demande."));
                }
                allerA(0);
                champDescription.focus();
            }
        });
    }

    const compteurInitial = wizard.querySelector("[data-char-count]");
    if (compteurInitial && champDescription) {
        compteurInitial.textContent = `${champDescription.value.length} / 5000`;
    }

    mettreAJourNavigation();
});
