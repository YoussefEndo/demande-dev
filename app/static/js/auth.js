(function () {
    "use strict";

    document.addEventListener("DOMContentLoaded", function () {
        var form = document.querySelector("[data-auth-form]");
        var submit = document.querySelector("[data-auth-submit]");
        var label = document.querySelector("[data-auth-submit-label]");
        var toggle = document.querySelector("[data-password-toggle]");
        var password = document.querySelector('input[autocomplete="current-password"]');

        if (toggle && password) {
            toggle.addEventListener("click", function () {
                var visible = password.type === "text";
                password.type = visible ? "password" : "text";
                toggle.setAttribute("aria-pressed", String(!visible));
                var labelTexte = visible
                    ? toggle.dataset.labelHide || "Masquer le mot de passe"
                    : toggle.dataset.labelShow || "Afficher le mot de passe";
                toggle.setAttribute("aria-label", labelTexte);
                toggle.setAttribute("title", labelTexte);
                toggle.classList.toggle("is-visible", !visible);
                password.focus({ preventScroll: true });
            });
        }

        if (form && submit) {
            form.addEventListener("submit", function () {
                if (typeof form.checkValidity === "function" && !form.checkValidity()) {
                    return;
                }
                form.classList.add("is-loading");
                submit.disabled = true;
                submit.setAttribute("aria-busy", "true");
                if (label) {
                    label.textContent = form.dataset.authLoadingLabel || "Connexion en cours…";
                }
            });
        }
    });
})();
