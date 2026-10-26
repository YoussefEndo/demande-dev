document.addEventListener("DOMContentLoaded", () => {
    const body = document.body;
    const toggle = document.getElementById("sidebar-toggle");
    const close = document.getElementById("sidebar-close");
    const overlay = document.getElementById("sidebar-overlay");

    const openSidebar = () => {
        body.classList.add("sidebar-open");
        if (toggle) toggle.setAttribute("aria-expanded", "true");
    };

    const closeSidebar = () => {
        body.classList.remove("sidebar-open");
        if (toggle) toggle.setAttribute("aria-expanded", "false");
    };

    if (toggle) {
        toggle.addEventListener("click", () => {
            if (body.classList.contains("sidebar-open")) {
                closeSidebar();
            } else {
                openSidebar();
            }
        });
    }

    if (close) close.addEventListener("click", closeSidebar);
    if (overlay) overlay.addEventListener("click", closeSidebar);

    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") closeSidebar();
    });

    window.addEventListener("resize", () => {
        if (window.innerWidth >= 960) closeSidebar();
    });

    const year = document.getElementById("year");
    if (year) year.textContent = new Date().getFullYear();

    document.addEventListener("submit", (event) => {
        const message = event.target.dataset.confirm;
        if (message && !window.confirm(message)) {
            event.preventDefault();
        }
    });
});
