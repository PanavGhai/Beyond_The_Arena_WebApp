document.addEventListener("DOMContentLoaded", () => {
    const detailPanels = [...document.querySelectorAll("[data-tribute-details]")];
    const timelineButtons = [...document.querySelectorAll("[data-select-tribute]")];

    function showTribute(id) {
        detailPanels.forEach(panel => { panel.hidden = panel.dataset.tributeId !== id; });
        timelineButtons.forEach(button => button.classList.toggle("is-selected", button.dataset.selectTribute === id));
    }

    timelineButtons.forEach(button => button.addEventListener("click", () => showTribute(button.dataset.selectTribute)));
    detailPanels.forEach(panel => {
        panel.querySelectorAll("[data-detail-tab]").forEach(button => button.addEventListener("click", () => {
            const key = button.dataset.detailTab;
            panel.querySelectorAll("[data-detail-tab]").forEach(tab => {
                const active = tab === button;
                tab.classList.toggle("is-active", active);
                tab.setAttribute("aria-selected", String(active));
            });
            panel.querySelectorAll("[data-detail-pane]").forEach(pane => { pane.hidden = pane.dataset.detailPane !== key; });
        }));
        panel.querySelectorAll("[data-body-view]").forEach(button => button.addEventListener("click", () => {
            const key = button.dataset.bodyView;
            panel.querySelectorAll("[data-body-view]").forEach(toggle => {
                const active = toggle === button;
                toggle.classList.toggle("is-active", active);
                toggle.setAttribute("aria-pressed", String(active));
            });
            panel.querySelectorAll("[data-body-layout]").forEach(layout => {
                layout.hidden = layout.dataset.bodyLayout !== key;
            });
        }));
    });

    const tileFields = {
        "tile-name": "terrain", "tile-coordinate": "coordinate", "tile-biome": "biome",
        "tile-region": "region", "tile-region-type": "regionType", "tile-location": "location",
        "tile-elevation": "elevation", "tile-movement": "movement",
        "tile-description": "description",
    };
    const tileElements = Object.fromEntries(Object.keys(tileFields).map(key => [key, document.querySelector(`[data-${key}]`)]));
    const overlayPills = document.querySelector("[data-tile-overlays]");
    const salvagePills = document.querySelector("[data-tile-salvage]");
    const actorTray = document.querySelector("[data-tile-actor-tray]");
    document.querySelectorAll("[data-map-tile]").forEach(tile => tile.addEventListener("click", () => {
        document.querySelector("[data-map-tile].is-selected")?.classList.remove("is-selected");
        tile.classList.add("is-selected");
        for (const [elementKey, dataKey] of Object.entries(tileFields)) {
            const element = tileElements[elementKey];
            if (element) element.textContent = tile.dataset[dataKey] || "—";
        }
        if (overlayPills) {
            const overlays = (tile.dataset.overlays || "").split(",").map(name => name.trim()).filter(Boolean);
            overlayPills.replaceChildren(...overlays.map(name => {
                const pill = document.createElement("span");
                pill.textContent = name;
                return pill;
            }));
            overlayPills.hidden = overlays.length === 0;
        }
        if (salvagePills) {
            const items = (tile.dataset.salvage || "").split(",").map(name => name.trim()).filter(Boolean);
            salvagePills.replaceChildren(...items.map(name => {
                const pill = document.createElement("span");
                pill.textContent = name.replaceAll("_", " ").replace(/\b\w/g, letter => letter.toUpperCase());
                return pill;
            }));
            salvagePills.hidden = items.length === 0;
        }
        if (actorTray) {
            let actors = [];
            try { actors = JSON.parse(tile.dataset.tileActors || "[]"); } catch { actors = []; }
            const circles = actors.map(actor => {
                const circle = document.createElement("span");
                const kind = ["tribute", "npc", "wildlife"].includes(actor.kind) ? actor.kind : "npc";
                circle.className = `tile-actor-circle is-${kind}`;
                circle.title = `${actor.name || "Actor"} · ${kind}`;
                circle.setAttribute("aria-label", circle.title);
                if (actor.portrait_url) {
                    const portrait = document.createElement("img");
                    portrait.src = actor.portrait_url;
                    portrait.alt = "";
                    circle.append(portrait);
                } else {
                    circle.textContent = (actor.name || "?").trim().slice(0, 1).toUpperCase();
                }
                return circle;
            });
            if (!circles.length) {
                const empty = document.createElement("span");
                empty.className = "actor-tray-empty";
                empty.textContent = "No actors on this tile.";
                circles.push(empty);
            }
            actorTray.replaceChildren(...circles);
        }
    }));
});
