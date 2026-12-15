"use strict";

// Knopf „Pi herunterfahren“ in der Kopfzeile jeder Seite.
(() => {
    const nav = document.querySelector(".utility-nav");
    if (!nav) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "shutdown-button";
    button.textContent = "Pi herunterfahren";
    nav.appendChild(button);

    button.addEventListener("click", async () => {
        if (!confirm("Pi jetzt herunterfahren? Eine bestehende Verbindung wird getrennt.")) return;
        button.disabled = true;
        try {
            const response = await fetch("/api/system/shutdown", {method: "POST"});
            const data = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(data.detail || "Herunterfahren nicht möglich.");
            document.body.innerHTML = `<main class="shutdown-screen"><h1>Pi fährt herunter</h1>`
                + `<p>Den Strom erst trennen, wenn die grüne LED am Pi nicht mehr blinkt (etwa 20 Sekunden).</p></main>`;
        } catch (error) {
            button.disabled = false;
            alert(error.message);
        }
    });
})();
