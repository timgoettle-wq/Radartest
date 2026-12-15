"use strict";

// Referenzmessung und Prüfung (empfohlener Prüfablauf, Masterarbeit Kap. 6).
// Nutzt die Hilfsfunktionen aus test.js (uiState, showStep, apiRequest, …).
// Die freie Messung (bisheriger Ablauf) bleibt davon unberührt.
window.Pruefablauf = (() => {
    const FLOW_KEY = "radartest.ablauf";
    const ART_TEXT = {referenz: "Referenzmessung", pruefung: "Prüfung", frei: "Freie Messung"};
    const STATUS_TEXT = {
        offen: "offen", laeuft: "läuft", wartet: "wartet", ok: "ok", hinweis: "Hinweis",
        nicht_bestanden: "nicht bestanden", ungueltig: "ungültig"
    };
    const ZUSTAND_TEXT = {
        bereit: "bereit", laeuft: "läuft", wartet: "wartet auf Prüfer", fertig: "fertig",
        abgebrochen: "abgebrochen", fehler: "Fehler"
    };
    const ERGEBNIS = {
        bestanden: ["success", "Prüfung bestanden"],
        nicht_bestanden: ["error", "Prüfung nicht bestanden"],
        ungueltig: ["warning", "Prüfung ungültig"],
        referenz: ["success", "Referenzmessung abgeschlossen"],
        keine_referenz: ["warning", "Keine Referenzwerte"]
    };
    const ENTSCHEIDUNG_TEXT = {verfolgt: "verfolgt", nicht_verfolgt: "nicht verfolgt", geist: "Geist"};
    const FARBE = {soll: "#008143", band: "rgba(0,129,67,.13)", ist: "#002E55", aus: "#D98B00",
        geist: "#C0262D", dmax: "#92262C", grau: "#8A9A93", raster: "#D3E0DA", text: "#4F5B57"};

    const state = {flow: "frei", status: null, poll: null, sichtKey: null, datenblatt: null};
    const $ = id => document.getElementById(id);
    const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[c]);

    function fmt(value, digits = 1) {
        if (value === null || value === undefined || value === "" || !Number.isFinite(Number(value))) return "–";
        return Number(value).toFixed(digits).replace(".", ",");
    }

    function gewaehlterFlow() {
        return document.querySelector('input[name="flow"]:checked')?.value || "frei";
    }

    function aktiv() {
        return state.flow !== "frei";
    }

    function laeuft() {
        return Boolean(state.status && ["laeuft", "wartet"].includes(state.status.zustand));
    }

    function screenFor(step) {
        if (!aktiv()) return null;
        if (step === 4) return "screenAblauf";
        if (step === 5) return "screenAblaufErgebnis";
        return null;
    }

    // ---------- Schritt 1: Ablauf wählen, Datenblatt anzeigen ----------

    async function datenblattAnzeigen() {
        const info = $("datasheetInfo");
        const flow = gewaehlterFlow();
        const vehicleId = $("vehicle").value;
        if (flow === "frei" || !vehicleId) {
            info.hidden = true;
            return;
        }
        try {
            const data = await apiRequest("/api/pruefablauf/datenblatt/" + encodeURIComponent(vehicleId));
            state.datenblatt = data.datenblatt;
            const fehlend = data.fehlend[flow] || [];
            const link = `<a href="/database?vehicle=${encodeURIComponent(vehicleId)}">Datenpflege</a>`;
            if (fehlend.length) {
                info.className = "datasheet-info warning";
                info.innerHTML = `<strong>Referenzdatenblatt unvollständig.</strong> Es fehlt: ${esc(fehlend.join(", "))}. Bitte in der ${link} eintragen.`;
            } else if (data.datenblatt) {
                const b = data.datenblatt;
                info.className = "datasheet-info";
                info.innerHTML = `<strong>Referenzdatenblatt:</strong> statisch ${fmt(b.static_min_m, 0)}–${fmt(b.static_max_m, 0)} m · `
                    + `${b.directions === "weg" ? "nur entfernend" : "entfernend und annähernd"} · d_max ${fmt(b.d_max_m, 0)} m · `
                    + `Ersatzwert ${fmt(b.no_target_value_m, 0)} m · ${esc(b.polarization || "–")} · EIRP ${fmt(b.eirp_ref_dbm)} dBm`
                    + (flow === "referenz" ? ` (${link})` : "");
            }
            info.hidden = false;
        } catch (error) {
            info.hidden = true;
        }
    }

    function flowSperren(gesperrt) {
        document.querySelectorAll('input[name="flow"]').forEach(input => input.disabled = gesperrt);
    }

    // wiederhergestellt = Seite neu geladen bei bestehender Verbindung: dann
    // gilt der beim Verbinden gewählte Ablauf (lokal gespeichert).
    function nachVerbinden(wiederhergestellt = false) {
        if (!state.status) {
            const gespeichert = localStorage.getItem(FLOW_KEY);
            state.flow = wiederhergestellt && ART_TEXT[gespeichert] ? gespeichert : gewaehlterFlow();
        }
        localStorage.setItem(FLOW_KEY, state.flow);
        const radio = document.querySelector(`input[name="flow"][value="${state.flow}"]`);
        if (radio) radio.checked = true;
        flowSperren(true);
        $("skipPrecheckButton").hidden = aktiv();
        $("toTestsButton").textContent = aktiv() ? "Weiter zur " + ART_TEXT[state.flow] : "Weiter zur Prüfung";
        $("ablaufTitle").textContent = ART_TEXT[state.flow];
        $("datasheetInfo").hidden = true;
        airgapAusDatenblatt();
    }

    // Referenzmessung und Prüfung: Airgap fest aus dem Referenzdatenblatt,
    // weil a_min, a_max und a_P nur für diesen Airgap gelten.
    async function airgapAusDatenblatt() {
        const input = $("airgapInput");
        if (!aktiv()) return airgapFreigeben();
        let airgap = null;
        try {
            const data = await apiRequest("/api/pruefablauf/datenblatt/" + encodeURIComponent(vehicleIdAktuell()));
            airgap = data.datenblatt?.airgap_m ?? null;
        } catch {
            // ohne Datenblatt bleibt das Feld gesperrt, der Start meldet, was fehlt
        }
        input.readOnly = true;
        if (airgap !== null) input.value = Number(airgap).toFixed(2);
        $("airgapHint").textContent = airgap !== null
            ? "Aus dem Referenzdatenblatt des Fahrzeugs."
            : "Im Referenzdatenblatt fehlt der Airgap. Bitte in der Datenpflege eintragen.";
    }

    function airgapFreigeben() {
        if ($("airgapInput").readOnly && typeof loadPrecheckSettings === "function") {
            $("airgapInput").readOnly = false;
            loadPrecheckSettings();
        }
        $("airgapInput").readOnly = false;
        $("airgapHint").textContent = "Abstand Radarsensor zum RadEsT.";
    }

    function vehicleIdAktuell() {
        return (typeof uiState !== "undefined" && uiState.vehicleId) || $("vehicle").value;
    }

    function reset() {
        stopPoll();
        state.status = null;
        state.sichtKey = null;
        flowSperren(false);
        $("skipPrecheckButton").hidden = false;
        airgapFreigeben();
        $("toTestsButton").textContent = "Weiter zur Prüfung";
        $("ablaufStartButton").hidden = false;
        $("ablaufStartButton").disabled = false;
        $("ablaufAbbrechenButton").hidden = true;
        $("ablaufZumErgebnisButton").hidden = true;
        $("ablaufZurueckButton").hidden = false;
        $("ablaufWarten").hidden = true;
        $("ablaufSchritte").innerHTML = "";
        $("ablaufKennwerte").innerHTML = "";
        $("ablaufBadge").textContent = "bereit";
        $("ablaufBadge").className = "status-pill";
        state.flow = gewaehlterFlow();
        datenblattAnzeigen();
    }

    // ---------- Ablauf starten und verfolgen ----------

    async function starten() {
        clearError();
        $("ablaufStartButton").disabled = true;
        try {
            const data = await apiRequest("/api/pruefablauf/start?art=" + encodeURIComponent(state.flow), {method: "POST"});
            uiState.measurementComplete = false;
            anzeigen(data.pruefablauf);
            startPoll();
        } catch (error) {
            $("ablaufStartButton").disabled = false;
            showError(error.message);
        }
    }

    function startPoll() {
        stopPoll();
        state.poll = setInterval(abfragen, 500);
    }

    function stopPoll() {
        if (state.poll) clearInterval(state.poll);
        state.poll = null;
    }

    async function abfragen() {
        try {
            const data = await apiRequest("/api/pruefablauf");
            if (data.pruefablauf) anzeigen(data.pruefablauf);
        } catch (error) {
            // Kurzer Verbindungsabbruch: beim nächsten Intervall erneut versuchen
        }
    }

    function wiederherstellen(status) {
        state.flow = status.art;
        state.status = status;
        nachVerbinden(true);
        anzeigen(status);
        if (laeuft()) {
            startPoll();
            showStep(4);
        } else {
            showStep(uiState.measurementComplete ? 5 : 4);
        }
    }

    async function aktion(url, button) {
        clearError();
        if (button) button.disabled = true;
        try {
            const data = await apiRequest(url, {method: "POST"});
            anzeigen(data.pruefablauf);
            return data;
        } catch (error) {
            if (button) button.disabled = false;
            showError(error.message);
            return null;
        }
    }

    function anzeigen(status) {
        const vorher = state.status?.zustand;
        state.status = status;
        const z = status.zustand;
        $("ablaufTitle").textContent = status.art_text;
        $("ablaufAktuell").textContent = status.fehler ? "Fehler: " + status.fehler : (status.aktuell || "–");
        $("ablaufBadge").textContent = ZUSTAND_TEXT[z] || z;
        $("ablaufBadge").className = "status-pill " + (z === "fertig" ? "success" : z === "fehler" ? "error" : z === "wartet" || z === "abgebrochen" ? "warning" : "");
        const aktivLauf = laeuft();
        $("ablaufStartButton").hidden = z !== "bereit";
        $("ablaufAbbrechenButton").hidden = !aktivLauf;
        $("ablaufAbbrechenButton").disabled = false;
        $("ablaufZurueckButton").hidden = z !== "bereit";
        $("ablaufZumErgebnisButton").hidden = aktivLauf;
        schritteAnzeigen(status);
        kennwerteAnzeigen(status, $("ablaufKennwerte"));
        wartenAnzeigen(status);
        liveZeichnen(status.live);
        if (!aktivLauf) {
            stopPoll();
            uiState.measurementComplete = true;
            ergebnisAnzeigen(status);
            if (vorher && ["laeuft", "wartet"].includes(vorher) && !$("screenAblauf").hidden) showStep(5);
        }
        updateStepper();
    }

    function schritteAnzeigen(status) {
        $("ablaufSchritte").innerHTML = status.schritte.map(schritt =>
            `<li class="${esc(schritt.status)}"><i></i><div><strong>${esc(schritt.titel)}</strong>`
            + `<span>${esc(STATUS_TEXT[schritt.status] || schritt.status)}${schritt.text ? " · " + esc(schritt.text) : ""}</span></div></li>`
        ).join("");
    }

    function letzteWerte(status, key) {
        const werte = (status.temperatur || []).map(eintrag => eintrag[key]).filter(v => v !== null && v !== undefined);
        return [werte[0], werte.at(-1)];
    }

    function kennwerteAnzeigen(status, ziel) {
        const k = status.kennwerte || {};
        const [tStart, tEnde] = letzteWerte(status, "temperatur_c");
        const karten = [
            ["a_min", fmt(k.a_min, 2)], ["a_max", fmt(k.a_max, 2)], ["a_P", fmt(k.a_p, 2)],
            ["σ_P", k.sigma_p_dbsm === undefined ? "–" : fmt(k.sigma_p_dbsm, 2) + " dBsm"],
            ["Enddistanz dynamisch", k.d_end_m ? fmt(k.d_end_m, 0) + " m" : "–"],
            ["RadEsT-Temperatur", tStart === undefined ? "–" : fmt(tStart) + " → " + fmt(tEnde) + " °C"],
            ["Wiederholungen", String(status.wiederholungen ?? 0)]
        ];
        ziel.innerHTML = karten.map(([label, wert]) =>
            `<div class="metric-card"><span>${esc(label)}</span><strong>${esc(wert)}</strong></div>`).join("");
    }

    function wartenAnzeigen(status) {
        const panel = $("ablaufWarten");
        if (status.warten_auf === "ausrichtung") {
            if (state.sichtKey !== "ausrichtung") {
                state.sichtKey = "ausrichtung";
                panel.innerHTML = `<div class="result-banner"><strong>RadEsT ausrichten:</strong> Ziel bei 10 m mit attSet 4. `
                    + `Den RadEsT verstellen, bis das Fahrzeug die 10 m stabil meldet (Diagramm unten), dann bestätigen.`
                    + `<div class="ausrichtung-live" id="ausrichtungLive"></div></div>`
                    + `<div class="step-actions"><button id="ausrichtungButton" class="primary" type="button">Ausrichtung passt, weiter</button></div>`;
                $("ausrichtungButton").onclick = event => aktion("/api/pruefablauf/ausrichtung-bestaetigen", event.target);
            }
            $("ausrichtungLive").textContent = status.aktuell || "";
            panel.hidden = false;
            return;
        }
        if (status.warten_auf === "precheck") {
            const letzte = (status.precheck || []).at(-1) || {abweichungen: []};
            if (state.sichtKey !== "precheck") {
                state.sichtKey = "precheck";
                panel.innerHTML = `<div class="result-banner warning"><strong>Precheck weicht vom Referenzdatenblatt ab:</strong> ${esc(letzte.abweichungen.join("; "))}.<br>`
                    + `Bitte Ausrichtung und RadEsT-Einstellung kontrollieren und den Precheck einmal wiederholen. Bleibt die Abweichung, ist die Prüfung nicht bestanden.</div>`
                    + `<div class="step-actions"><button id="precheckWiederholenButton" class="primary" type="button">Precheck wiederholen</button></div>`;
                $("precheckWiederholenButton").onclick = event => aktion("/api/pruefablauf/precheck-wiederholen", event.target);
            }
            panel.hidden = false;
            return;
        }
        if (status.warten_auf === "sichtpruefung" && status.sichtpruefung) {
            const e = status.sichtpruefung;
            const key = e.label + "|" + e.versuch;
            if (state.sichtKey !== key) {
                state.sichtKey = key;
                panel.innerHTML = `<article class="chart-card sichtpruefung">
                    <div class="section-title"><h2>Sichtprüfung: ${esc(e.label)}</h2><span>Ist-Kurve um ${fmt(e.zeitversatz_s, 2)} s verschoben</span></div>
                    <canvas id="sichtChart" width="1000" height="380" aria-label="Diagramm der dynamischen Fahrt"></canvas>
                    ${dynamikInfo(e)}
                    <p class="field-hint">Folgt das Fahrzeug der Soll-Kurve bis d_max im Toleranzband? Lücke über 1 s → nicht verfolgt. Geist → Prüfung ungültig. „Nicht verfolgt“ wiederholt die Fahrt einmal.</p>
                    <div class="step-actions sicht-buttons">
                        <button class="primary" data-entscheidung="verfolgt" type="button">verfolgt</button>
                        <button class="danger" data-entscheidung="nicht_verfolgt" type="button">nicht verfolgt</button>
                        <button class="secondary" data-entscheidung="geist" type="button">Geist</button>
                    </div></article>`;
                panel.querySelectorAll("[data-entscheidung]").forEach(button => {
                    button.onclick = () => {
                        panel.querySelectorAll("[data-entscheidung]").forEach(b => b.disabled = true);
                        aktion("/api/pruefablauf/sichtpruefung?entscheidung=" + button.dataset.entscheidung, null)
                            .then(result => { if (!result) panel.querySelectorAll("[data-entscheidung]").forEach(b => b.disabled = false); });
                    };
                });
                requestAnimationFrame(() => {
                    dynamikZeichnen($("sichtChart"), e);
                    panel.scrollIntoView({behavior: "smooth", block: "start"});
                });
            }
            panel.hidden = false;
            return;
        }
        state.sichtKey = null;
        panel.hidden = true;
        panel.innerHTML = "";
    }

    function dynamikInfo(e) {
        const luecke = e.laengste_luecke_s > 1 ? `<b class="text-error">${fmt(e.laengste_luecke_s, 2)} s</b>` : fmt(e.laengste_luecke_s, 2) + " s";
        return `<div class="dynamik-info">
            <span>Zeitversatz <b>${fmt(e.zeitversatz_s, 2)} s</b></span>
            <span>Längste Lücke ${luecke}${e.luecke_bei_soll_m !== null ? " (bei " + fmt(e.luecke_bei_soll_m, 0) + " m)" : ""}</span>
            <span>Im Band ${fmt(100 * e.anteil_im_band, 0)} %</span>
            <span>Geisterpunkte ${e.n_geist}</span>
            <span>Ersatzwerte ${e.n_ersatzwert}</span>
            <span>RCS ${fmt(e.rcs_dbsm, 2)} dBsm</span>
        </div>`;
    }

    // ---------- Diagramme ----------

    function leinwand(canvas, hoehe) {
        const breite = Math.max(260, canvas.clientWidth || canvas.width);
        const ratio = window.devicePixelRatio || 1;
        canvas.width = breite * ratio;
        canvas.height = hoehe * ratio;
        const ctx = canvas.getContext("2d");
        ctx.scale(ratio, ratio);
        ctx.clearRect(0, 0, breite, hoehe);
        ctx.font = "12px 'Noto Sans', Arial, sans-serif";
        return {ctx, breite, hoehe};
    }

    function achsen(ctx, pad, breite, hoehe, minX, maxX, minY, maxY, xText) {
        const x = v => pad.l + (v - minX) / (maxX - minX) * (breite - pad.l - pad.r);
        const y = v => pad.t + (maxY - v) / (maxY - minY) * (hoehe - pad.t - pad.b);
        ctx.strokeStyle = FARBE.raster;
        ctx.fillStyle = FARBE.text;
        ctx.lineWidth = 1;
        for (let i = 0; i <= 4; i++) {
            const wert = minY + i / 4 * (maxY - minY);
            ctx.beginPath(); ctx.moveTo(pad.l, y(wert)); ctx.lineTo(breite - pad.r, y(wert)); ctx.stroke();
            ctx.textAlign = "right"; ctx.fillText(fmt(wert, 0), pad.l - 6, y(wert) + 4);
        }
        ctx.textAlign = "left"; ctx.fillText(fmt(minX, 0) + " s", pad.l, hoehe - 8);
        ctx.textAlign = "right"; ctx.fillText(fmt(maxX, 0) + " s", breite - pad.r, hoehe - 8);
        ctx.textAlign = "center"; ctx.fillText(xText, (pad.l + breite - pad.r) / 2, hoehe - 8);
        ctx.save(); ctx.translate(12, hoehe / 2); ctx.rotate(-Math.PI / 2); ctx.fillText("Distanz in m", 0, 0); ctx.restore();
        return {x, y};
    }

    function liveZeichnen(live) {
        const canvas = $("ablaufChart");
        if (!canvas || $("screenAblauf").hidden) return;
        const {ctx, breite, hoehe} = leinwand(canvas, 260);
        $("ablaufLiveTitel").textContent = live?.label || "Live-Verlauf";
        const punkte = (live?.punkte || []);
        if (punkte.length < 2) {
            ctx.fillStyle = FARBE.text; ctx.textAlign = "center";
            ctx.fillText(laeuft() ? "Warte auf Messpunkte …" : "Kein laufender Messschritt.", breite / 2, hoehe / 2);
            return;
        }
        const werte = punkte.flatMap(p => [p[1], p[2]]).filter(Number.isFinite);
        const maxY = Math.max(...werte, 1) * 1.1;
        const pad = {l: 46, r: 14, t: 18, b: 28};
        const {x, y} = achsen(ctx, pad, breite, hoehe, punkte[0][0], Math.max(punkte.at(-1)[0], punkte[0][0] + 1), 0, maxY, "Zeit");
        ctx.strokeStyle = FARBE.soll; ctx.setLineDash([6, 4]); ctx.lineWidth = 2; ctx.beginPath();
        punkte.forEach((p, i) => i ? ctx.lineTo(x(p[0]), y(p[1])) : ctx.moveTo(x(p[0]), y(p[1])));
        ctx.stroke(); ctx.setLineDash([]);
        ctx.fillStyle = FARBE.ist;
        punkte.forEach(p => { if (Number.isFinite(p[2])) { ctx.beginPath(); ctx.arc(x(p[0]), y(Math.min(p[2], maxY)), 2.6, 0, 2 * Math.PI); ctx.fill(); } });
    }

    function polarisation(roh) {
        const code = String(roh ?? "").replace(/"/g, "").split(",")[0].trim().toUpperCase();
        return {"5": "H", "8": "V", "7": "P45", "6": "M45"}[code] || code || "–";
    }

    function soll(t, e) {
        const anteil = e.dauer_s > 0 ? Math.min(1, Math.max(0, t / e.dauer_s)) : 1;
        return e.start_m + (e.ende_m - e.start_m) * anteil;
    }

    function kreuz(ctx, px, py, farbe) {
        ctx.strokeStyle = farbe; ctx.lineWidth = 1.6; ctx.beginPath();
        ctx.moveTo(px - 4, py - 4); ctx.lineTo(px + 4, py + 4); ctx.moveTo(px + 4, py - 4); ctx.lineTo(px - 4, py + 4); ctx.stroke();
    }

    function dynamikZeichnen(canvas, e) {
        if (!canvas) return;
        const {ctx, breite, hoehe} = leinwand(canvas, Math.min(380, Math.max(300, (canvas.clientWidth || 600) * 0.9)));
        const punkte = e.punkte || [];
        if (!punkte.length) return;
        const minX = Math.min(...punkte.map(p => p.t));
        const maxX = Math.max(...punkte.map(p => p.t), minX + 1);
        const maxY = Math.max(e.start_m, e.ende_m) * 1.12;
        // Legende vorab anordnen, auf schmalen Bildschirmen in mehreren Zeilen
        const legende = [[FARBE.soll, "Soll"], [FARBE.ist, "Fahrzeug im Band"], [FARBE.aus, "außerhalb Band"], [FARBE.geist, "Geist"], [FARBE.ist, "× kein Ziel / Ersatzwert"]];
        const positionen = [];
        let lx = 46, ly = 12;
        for (const [farbe, text] of legende) {
            const w = ctx.measureText(text).width + 14;
            if (lx > 46 && lx + w > breite - 16) { lx = 46; ly += 18; }
            positionen.push([farbe, text, lx, ly]);
            lx += w + 18;
        }
        const pad = {l: 46, r: 16, t: ly + 22, b: 30};
        const {x, y} = achsen(ctx, pad, breite, hoehe, minX, maxX, 0, maxY, "Zeit (Ist um Zeitversatz verschoben)");
        // Toleranzband ± (1 m + 1 % · d_Soll)
        const schritte = 200;
        ctx.fillStyle = FARBE.band; ctx.beginPath();
        for (let i = 0; i <= schritte; i++) { const t = minX + i / schritte * (maxX - minX); const s = soll(t, e); ctx.lineTo(x(t), y(s + 1 + 0.01 * s)); }
        for (let i = schritte; i >= 0; i--) { const t = minX + i / schritte * (maxX - minX); const s = soll(t, e); ctx.lineTo(x(t), y(s - 1 - 0.01 * s)); }
        ctx.closePath(); ctx.fill();
        // Soll-Kurve
        ctx.strokeStyle = FARBE.soll; ctx.setLineDash([7, 5]); ctx.lineWidth = 2; ctx.beginPath();
        for (let i = 0; i <= schritte; i++) { const t = minX + i / schritte * (maxX - minX); i ? ctx.lineTo(x(t), y(soll(t, e))) : ctx.moveTo(x(t), y(soll(t, e))); }
        ctx.stroke();
        // d_max
        if (Number.isFinite(e.d_max_m) && e.d_max_m < maxY) {
            ctx.strokeStyle = FARBE.dmax; ctx.setLineDash([3, 4]); ctx.lineWidth = 1.5;
            ctx.beginPath(); ctx.moveTo(pad.l, y(e.d_max_m)); ctx.lineTo(breite - pad.r, y(e.d_max_m)); ctx.stroke();
            ctx.fillStyle = FARBE.dmax; ctx.textAlign = "right"; ctx.fillText("d_max " + fmt(e.d_max_m, 0) + " m", breite - pad.r - 4, y(e.d_max_m) - 5);
        }
        ctx.setLineDash([]);
        // Messpunkte
        for (const p of punkte) {
            ctx.globalAlpha = p.bewertet ? 1 : 0.35;
            const px = x(p.t);
            if (p.art === "ziel" || p.art === "geist") {
                ctx.fillStyle = p.art === "geist" ? FARBE.geist : p.im_band ? FARBE.ist : FARBE.aus;
                ctx.beginPath(); ctx.arc(px, y(Math.min(p.ist, maxY)), p.art === "geist" ? 3.6 : 2.8, 0, 2 * Math.PI); ctx.fill();
            } else {
                kreuz(ctx, px, y(0), p.art === "eigen" ? FARBE.geist : FARBE.ist);
            }
        }
        ctx.globalAlpha = 1;
        // Legende
        ctx.textAlign = "left";
        for (const [farbe, text, px, py] of positionen) {
            ctx.fillStyle = farbe; ctx.fillRect(px, py, 10, 10); ctx.fillStyle = FARBE.text; ctx.fillText(text, px + 14, py + 9);
        }
    }

    // ---------- Ergebnis und Protokoll ----------

    function tabelle(kopf, zeilen) {
        if (!zeilen.length) return '<p class="muted">–</p>';
        return `<div class="table-scroll"><table class="protokoll-tabelle"><thead><tr>${kopf.map(k => `<th>${esc(k)}</th>`).join("")}</tr></thead>`
            + `<tbody>${zeilen.map(z => `<tr>${z.map(w => `<td>${w}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
    }

    function ergebnisAnzeigen(status) {
        const pruefung = status.art === "pruefung";
        let pill, titel, text;
        if (status.zustand === "abgebrochen") {
            [pill, titel, text] = ["warning", status.art_text + " abgebrochen", "Vom Prüfer abgebrochen, kein Ergebnis."];
        } else if (status.zustand === "fehler") {
            [pill, titel, text] = ["error", status.art_text + ": Fehler", status.fehler || "Technischer Fehler, kein Ergebnis."];
        } else {
            [pill, titel] = ERGEBNIS[status.ergebnis] || ["", status.ergebnis_text || "–"];
            const grund = (status.befunde || []).filter(b => b.art !== "hinweis").map(b => b.text);
            text = grund.length ? grund.join(" · ") : (pruefung ? "Kein Kriterium aus ungültig oder nicht bestanden trifft zu." : (status.ergebnis_text || ""));
        }
        $("ablaufErgebnisTitel").textContent = titel;
        $("ablaufErgebnisText").textContent = text;
        $("ablaufErgebnisPill").className = "status-pill " + pill;
        $("ablaufErgebnisPill").textContent = status.ergebnis_text || ZUSTAND_TEXT[status.zustand] || "–";
        $("ablaufProtokoll").innerHTML = protokollHtml(status);
        (status.dynamisch || []).forEach((e, i) => requestAnimationFrame(() => dynamikZeichnen($("dynamikChart" + i), e)));
        const uebernehmen = $("referenzUebernehmenButton");
        uebernehmen.hidden = !(status.art === "referenz" && status.ergebnis === "referenz" && !status.uebernommen);
        uebernehmen.disabled = false;
    }

    function protokollHtml(status) {
        const pruefung = status.art === "pruefung";
        const k = status.kennwerte || {};
        const ref = status.datenblatt || {};
        const [tStart, tEnde] = letzteWerte(status, "temperatur_c");
        const [eStart, eEnde] = letzteWerte(status, "eirp_dbm");
        const teile = [];

        const befunde = status.befunde || [];
        if (befunde.length) {
            const art = {ungueltig: "ungültig", nicht_bestanden: "nicht bestanden", hinweis: "Hinweis"};
            teile.push(`<h2>Befunde</h2><ul class="befunde">${befunde.map(b => `<li class="${esc(b.art)}"><b>${esc(art[b.art] || b.art)}</b> ${esc(b.text)}</li>`).join("")}</ul>`);
        }

        teile.push("<h2>Kennwerte</h2>" + tabelle(["", "Gemessen", "Referenzdatenblatt"], [
            ["Airgap in m", fmt(status.airgap_m, 2), fmt(ref.airgap_m, 2)],
            ["a_min", fmt(k.a_min, 2), fmt(ref.a_min, 2)],
            ["a_max", fmt(k.a_max, 2), fmt(ref.a_max, 2)],
            ["a_P", fmt(k.a_p, 2), fmt(ref.a_p, 2)],
            ["σ_P in dBsm", fmt(k.sigma_p_dbsm, 2), "–"],
            ["Enddistanz dynamisch in m", fmt(k.d_end_m, 0), fmt(ref.d_max_m, 0) + " (d_max)"],
            ["RadEsT-Temperatur Anfang / Ende in °C", fmt(tStart) + " / " + fmt(tEnde), fmt(ref.radest_temperature_c)],
            ["EIRP Anfang / Ende in dBm", fmt(eStart) + " / " + fmt(eEnde), fmt(ref.eirp_ref_dbm)],
            ["Wiederholungen", String(status.wiederholungen ?? 0), ""]
        ]));

        if (pruefung && (status.precheck || []).length) {
            teile.push("<h2>Precheck</h2>" + tabelle(["Versuch", "Polarisation", "Frequenzbereich", "EIRP in dBm", "Abweichungen"],
                status.precheck.map(p => [String(p.versuch), esc(polarisation(p.werte?.polarization)), esc(Array.isArray(p.werte?.frequency_range) ? p.werte.frequency_range.join(" – ") : p.werte?.frequency_range),
                    fmt(p.werte?.power), p.abweichungen.length ? esc(p.abweichungen.join("; ")) : "keine"])));
        }

        const statischZeile = s => [fmt(s.distanz_m, 0), String(s.versuch ?? 1), fmt(s.attset_radest, 2), fmt(s.median_m, 2),
            fmt(s.abweichung_m, 2), fmt(s.toleranz_m, 2), fmt(100 * (s.anteil_gueltig ?? 0), 0) + " %", String(s.n_geist ?? "–")];
        if (status.eigenerkennung) {
            const e = status.eigenerkennung;
            teile.push("<h2>Eigenerkennung / Ausrichten (10 m, attSet 4)</h2>" + tabelle(["Dauer bis Bestätigung in s", "Median letzte 5 s in m", "Punkte unter 1 m", "letzte 5 s korrekt"],
                [[fmt(e.dauer_s, 0), fmt(e.median_m, 2), String(e.n_eigenerkennung ?? "–"), e.korrekt ? "ja" : "nein"]]));
        }
        if ((status.leiter || []).length) {
            teile.push("<h2>Leiter bei 10 m</h2>" + tabelle(["attSet", "RCS in dBsm", "Median in m", "gültig", "Geisterpunkte", "Ergebnis"],
                status.leiter.map(s => [fmt(s.attset, 1), fmt(s.rcs_dbsm, 2), fmt(s.median_m, 2), fmt(100 * s.anteil_gueltig, 0) + " %", String(s.n_geist),
                    s.geist ? "Geist" : s.korrekt ? "korrekt" : "nicht erkannt"])));
        }
        if ((status.statisch || []).length) {
            const text = {korrekt: "korrekt", nicht_korrekt: "nicht korrekt", geist: "Geist", nicht_bewertet: "nicht bewertet", nicht_pruefbar: "nicht prüfbar"};
            teile.push("<h2>Statische Zielsimulation</h2>" + tabelle(["Distanz in m", "Versuch", "attSet", "Median in m", "Abweichung in m", "Toleranz in m", "gültig", "Geisterpunkte", "Ergebnis"],
                status.statisch.map(s => [...statischZeile(s), esc(text[s.ergebnis] || s.ergebnis)])));
        }
        (status.dynamisch || []).forEach((e, i) => {
            teile.push(`<h2>${esc(e.label)}</h2>`
                + `<canvas id="dynamikChart${i}" class="protokoll-chart" width="1000" height="380"></canvas>${dynamikInfo(e)}`
                + (e.richtung === "weg" && e.verfolgt_bis_m !== null ? `<p class="field-hint">Im Band verfolgt bis ${fmt(e.verfolgt_bis_m, 0)} m.</p>` : "")
                + (pruefung ? `<p><b>Sichtprüfung:</b> ${esc(ENTSCHEIDUNG_TEXT[e.entscheidung] || "–")}</p>` : ""));
        });
        if (status.kontrolle) {
            const c = status.kontrolle;
            teile.push("<h2>Kontrolle bei a_P und 10 m</h2>" + tabelle(["Median in m", "gültig", "Geisterpunkte", "Ergebnis"],
                [[fmt(c.median_m, 2), fmt(100 * c.anteil_gueltig, 0) + " %", String(c.n_geist), c.geist ? "Geist" : c.korrekt ? "korrekt" : "nicht korrekt"]]));
        }
        if (status.art === "referenz" && status.referenzwerte) {
            const r = status.referenzwerte;
            teile.push("<h2>Referenzwerte zum Übernehmen</h2>" + tabelle(["Polarisation", "a_min", "a_max", "a_P", "RadEsT-Temperatur in °C", "EIRP in dBm"],
                [[esc(r.polarization), fmt(r.a_min, 2), fmt(r.a_max, 2), fmt(r.a_p, 2), fmt(r.radest_temperature_c), fmt(r.eirp_ref_dbm)]])
                + '<p class="field-hint">Übernommen werden genau diese Werte. Sollbereich, Richtungen, d_max, Ersatzwert und Frequenzband trägst du in der Datenpflege von Hand ein.</p>');
        }
        if (status.uebernommen) {
            teile.push(`<div class="result-banner success">Ins Referenzdatenblatt übernommen (${esc(status.uebernommen.source)}).</div>`);
        }
        return teile.join("");
    }

    async function referenzUebernehmen() {
        const button = $("referenzUebernehmenButton");
        if (!confirm("Die gemessenen Werte ins Referenzdatenblatt übernehmen? Vorhandene Werte werden überschrieben (vorher wird eine Sicherung erstellt).")) return;
        const data = await aktion("/api/pruefablauf/referenz-uebernehmen", button);
        if (data) showMessage("Referenzwerte übernommen.");
    }

    // ---------- Ereignisse ----------

    document.querySelectorAll('input[name="flow"]').forEach(input => input.addEventListener("change", () => {
        state.flow = gewaehlterFlow();
        datenblattAnzeigen();
    }));
    $("vehicle").addEventListener("change", datenblattAnzeigen);
    $("ablaufStartButton").addEventListener("click", starten);
    $("ablaufAbbrechenButton").addEventListener("click", event => {
        if (confirm("Den laufenden Ablauf abbrechen? Es gibt dann kein Ergebnis.")) aktion("/api/pruefablauf/abbrechen", event.target);
    });
    $("ablaufZumErgebnisButton").addEventListener("click", () => showStep(5));
    $("referenzUebernehmenButton").addEventListener("click", referenzUebernehmen);
    $("ablaufFinishRunButton").addEventListener("click", () => disconnectSystem(true));
    window.addEventListener("resize", () => {
        if (!$("screenAblauf").hidden) liveZeichnen(state.status?.live);
        if (!$("screenAblaufErgebnis").hidden && state.status) ergebnisAnzeigen(state.status);
    });
    datenblattAnzeigen();

    return {screenFor, laeuft, nachVerbinden, reset, wiederherstellen, aktiv};
})();
