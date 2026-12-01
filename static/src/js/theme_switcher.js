/** @odoo-module **/
(function () {
    "use strict";

    if (window.__NEUROTECH_THEME_INITIALIZED__) {
        return;
    }
    window.__NEUROTECH_THEME_INITIALIZED__ = true;

    const STORAGE_KEY = "neurotech_ui_theme_v5";
    const DEFAULT_THEME = "neurotech_sa";

    const THEMES = [
        {
            id: "neurotech_sa",
            name: "NEUROTECH SA — Orange Doux & Anthracite",
            swatch: "linear-gradient(135deg, #222226 0%, #e07b27 100%)",
        },
        {
            id: "neurotech_orange_bar",
            name: "NEUROTECH SA — Barre Orange Doux & Noir",
            swatch: "linear-gradient(135deg, #e07b27 0%, #222226 100%)",
        },
        {
            id: "neurotech_blue",
            name: "Bleu Royal",
            swatch: "linear-gradient(135deg, #0f172a 0%, #2563eb 100%)",
        },
        {
            id: "emerald",
            name: "Émeraude Prestige",
            swatch: "linear-gradient(135deg, #064e3b 0%, #10b981 100%)",
        },
        {
            id: "indigo",
            name: "Indigo Cyber SaaS",
            swatch: "linear-gradient(135deg, #1e1b4b 0%, #6366f1 100%)",
        },
        {
            id: "ocean",
            name: "Océan Pacifique",
            swatch: "linear-gradient(135deg, #082f49 0%, #06b6d4 100%)",
        },
        {
            id: "classic",
            name: "Classique Odoo",
            swatch: "linear-gradient(135deg, #714B67 0%, #017e84 100%)",
        },
    ];

    function applyTheme(themeId) {
        const valid = THEMES.some((t) => t.id === themeId) ? themeId : DEFAULT_THEME;
        if (document.body) {
            document.body.setAttribute("data-nt-theme", valid);
        }
        try {
            localStorage.setItem(STORAGE_KEY, valid);
        } catch (_e) {
            // Ignore storage errors
        }
        const items = document.querySelectorAll(".nt-theme-item");
        items.forEach((el) => {
            if (el.getAttribute("data-theme-id") === valid) {
                el.classList.add("nt-active");
            } else {
                el.classList.remove("nt-active");
            }
        });
    }

    function getCurrentTheme() {
        try {
            return localStorage.getItem(STORAGE_KEY) || DEFAULT_THEME;
        } catch (_e) {
            return DEFAULT_THEME;
        }
    }

    function mountThemeSwitcher() {
        const systray = document.querySelector(".o_main_navbar .o_menu_systray");
        if (!systray || systray.querySelector(".nt-theme-switcher-wrapper")) {
            return;
        }

        const wrapper = document.createElement("div");
        wrapper.className = "nt-theme-switcher-wrapper o-dropdown";

        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "nt-theme-btn";
        btn.title = "Changer le thème et les couleurs de l'interface";
        btn.innerHTML = `<i class="fa fa-paint-brush"></i> <span>Thèmes</span>`;

        const popover = document.createElement("div");
        popover.className = "nt-theme-popover";

        const title = document.createElement("div");
        title.className = "nt-theme-popover-title";
        title.textContent = "Charte Graphique NEUROTECH SA";
        popover.appendChild(title);

        const list = document.createElement("div");
        list.className = "nt-theme-list";

        const current = getCurrentTheme();
        THEMES.forEach((theme) => {
            const item = document.createElement("button");
            item.type = "button";
            item.className = "nt-theme-item" + (theme.id === current ? " nt-active" : "");
            item.setAttribute("data-theme-id", theme.id);

            const swatch = document.createElement("span");
            swatch.className = "nt-theme-swatch";
            swatch.style.background = theme.swatch;

            const label = document.createElement("span");
            label.className = "nt-theme-label";
            label.textContent = theme.name;

            item.appendChild(swatch);
            item.appendChild(label);

            item.addEventListener("click", (ev) => {
                ev.stopPropagation();
                applyTheme(theme.id);
                popover.classList.remove("nt-open");
            });

            list.appendChild(item);
        });

        popover.appendChild(list);
        wrapper.appendChild(btn);
        wrapper.appendChild(popover);

        btn.addEventListener("click", (ev) => {
            ev.stopPropagation();
            popover.classList.toggle("nt-open");
        });

        document.addEventListener("click", () => {
            popover.classList.remove("nt-open");
        });

        systray.insertBefore(wrapper, systray.firstChild);
    }

    function initNeurotechTheme() {
        applyTheme(getCurrentTheme());
        mountThemeSwitcher();

        const observer = new MutationObserver(() => {
            if (document.body && !document.body.getAttribute("data-nt-theme")) {
                applyTheme(getCurrentTheme());
            }
            mountThemeSwitcher();
        });

        if (document.body) {
            observer.observe(document.body, { childList: true, subtree: true });
        }
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initNeurotechTheme);
    } else {
        initNeurotechTheme();
    }
})();
