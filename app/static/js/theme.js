(function () {
    "use strict";

    const root = document.documentElement;
    const storageKey = "app-theme";
    const media = window.matchMedia("(prefers-color-scheme: dark)");

    const systemTheme = function () {
        return media.matches ? "dark" : "light";
    };

    const storedTheme = function () {
        try {
            const value = window.localStorage.getItem(storageKey);
            return value === "dark" || value === "light" ? value : null;
        } catch (error) {
            return null;
        }
    };

    const applyTheme = function (theme, persist) {
        root.dataset.theme = theme;
        root.style.colorScheme = theme;

        if (persist) {
            try {
                window.localStorage.setItem(storageKey, theme);
            } catch (error) {
                error = null;
            }
        }

        const nextTheme = theme === "dark" ? "light" : "dark";
        const english = root.lang === "en";
        const label =
            nextTheme === "dark"
                ? root.dataset.themeLabelDark || (english ? "Enable dark theme" : "Activer le thème sombre")
                : root.dataset.themeLabelLight || (english ? "Enable light theme" : "Activer le thème clair");

        document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
            button.setAttribute("aria-label", label);
            button.setAttribute("title", label);
            button.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
        });

        const meta = document.querySelector('meta[name="theme-color"]');
        if (meta) {
            meta.setAttribute("content", theme === "dark" ? "#080B14" : "#F2F5FA");
        }

        window.dispatchEvent(new CustomEvent("app-theme-change", { detail: { theme: theme } }));
    };

    applyTheme(storedTheme() || root.dataset.theme || "dark", false);

    document.addEventListener("DOMContentLoaded", function () {
        applyTheme(root.dataset.theme || "dark", false);
    });

    document.addEventListener("click", function (event) {
        const toggle = event.target.closest("[data-theme-toggle]");
        if (!toggle) {
            return;
        }
        const current = root.dataset.theme === "dark" ? "dark" : "light";
        applyTheme(current === "dark" ? "light" : "dark", true);
    });

    const onSystemChange = function () {
        if (!storedTheme()) {
            applyTheme(systemTheme(), false);
        }
    };

    if (typeof media.addEventListener === "function") {
        media.addEventListener("change", onSystemChange);
    } else if (typeof media.addListener === "function") {
        media.addListener(onSystemChange);
    }
})();
