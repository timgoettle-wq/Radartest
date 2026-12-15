"use strict";

const resultState = {
    results: [],
    currentRun: null,
    currentMeasurement: null
};

const $ = id => document.getElementById(id);

const statusLabels = {
    finished: "Abgeschlossen",
    completed_with_errors: "Mit Fehlern",
    aborted: "Abgebrochen",
    running: "Laufend",
    failed: "Fehler",
    success: "Erfolgreich",
    warning: "Auffällig",
    pending: "Nicht vorhanden",
    completed: "Durchgeführt",
    skipped: "Übersprungen"
};

function statusClass(status) {
    if (["finished", "success", "completed"].includes(status)) return "success";
    if (["aborted", "warning", "skipped", "running"].includes(status)) return "warning";
    if (["failed", "completed_with_errors"].includes(status)) return "error";
    return "neutral";
}

async function apiRequest(url, options = {}) {
    const response = await fetch(url, options);
    const text = await response.text();
    let data;

    try {
        data = JSON.parse(text);
    } catch {
        throw new Error(text || "Ungültige Serverantwort");
    }

    if (!response.ok) throw new Error(data.detail || "Unbekannter Fehler");
    return data;
}

function showMessage(message, error = false) {
    $("resultsMessage").textContent = message || "";
    $("resultsMessage").className = "status-message" + (error ? " error" : "");
}

function textElement(tag, text, className = "") {
    const element = document.createElement(tag);
    element.textContent = text;
    if (className) element.className = className;
    return element;
}

function badge(status) {
    return textElement("span", statusLabels[status] || status || "Unbekannt", "status-pill " + statusClass(status));
}

function formatDate(value) {
    if (!value) return "–";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleString("de-DE");
}

function formatNumber(value, digits = 2, unit = "") {
    if (value === null || value === undefined || value === "") return "–";
    const number = Number(value);
    return Number.isFinite(number) ? number.toFixed(digits).replace(".", ",") + unit : "–";
}

function formatPrecheckValue(value, unit) {
    if (value === null || value === undefined || value === "") return "–";
    const formatted = Array.isArray(value) ? value.join(" – ") : String(value);
    return formatted.toLocaleLowerCase().includes(unit.toLocaleLowerCase())
        ? formatted
        : formatted + " " + unit;
}

function formatPolarization(value) {
    if (value === null || value === undefined || value === "") return "–";

    const raw = Array.isArray(value) ? value.join(", ") : String(value).trim();
    const code = (Array.isArray(value) ? String(value[0]) : raw.split(",")[0]).trim().toUpperCase();
    const labels = {
        "5": "Horizontal",
        "8": "Vertikal",
        "7": "+45°",
        "6": "−45°",
        "H": "Horizontal",
        "V": "Vertikal",
        "P45": "+45°",
        "M45": "−45°"
    };

    return labels[code] || raw;
}

function testTypeLabel(type) {
    return type === "dynamic" ? "Dynamische Messung" : type === "static" ? "Statische Messung" : type || "Unbekannte Messung";
}

function parameterText(test) {
    if (test.type === "dynamic") {
        const parameters = test.parameters || {};
        let text = formatNumber(parameters.start_distance_m, 1, " m") + " → "
            + formatNumber(parameters.end_distance_m, 1, " m") + " · "
            + formatNumber(parameters.velocity_kmh, 1, " km/h");
        if (parameters.rcs_dbsm !== null && parameters.rcs_dbsm !== undefined) {
            text += " · " + formatNumber(parameters.rcs_dbsm, 1, " dBsm");
            text += parameters.rcs_constant_state === 0
                ? " · feste Dämpfung"
                : " · nachgeführte Dämpfung";
        }
        return text + attSetText(parameters.rcs_radest_setting);
    }
    let text = formatNumber(test.requested_distance, 1, " m");
    if (test.rcs?.value_dbsm !== null && test.rcs?.value_dbsm !== undefined) {
        text += " · " + formatNumber(test.rcs.value_dbsm, 1, " dBsm");
    }
    return text + attSetText(test.rcs?.radest_setting);
}

// attSet ist erst ab Tests vorhanden, bei denen die RadEsT-Antwort
// gespeichert wurde.
function attSetText(setting) {
    const value = setting?.values?.attSet;
    if (value === null || value === undefined) return "";
    return " · attSet " + formatNumber(value, 2);
}

function showView(id) {
    document.querySelectorAll(".results-view").forEach(view => view.hidden = true);
    $(id).hidden = false;
    $("resultsOverviewHeader").hidden = id !== "resultsOverview";
    showMessage("");
}

function setLocation(runId = null, testId = null, replace = false) {
    const url = new URL(location.href);
    url.search = "";
    if (runId) url.searchParams.set("run", runId);
    if (testId) url.searchParams.set("test", testId);
    history[replace ? "replaceState" : "pushState"]({}, "", url);
}

async function loadResults() {
    showMessage("Ergebnisse werden geladen …");
    try {
        const data = await apiRequest("/api/results");
        resultState.results = data.results || [];
        renderResults();
        showMessage("");
    } catch (error) {
        showMessage("Ergebnisse konnten nicht geladen werden: " + error.message, true);
    }
}

function renderResults() {
    const query = $("resultSearch").value.trim().toLocaleLowerCase("de");
    const type = $("resultTypeFilter").value;
    const visible = resultState.results.filter(run => {
        const searchText = (run.vehicle_name + " " + run.run_id).toLocaleLowerCase("de");
        return (!query || searchText.includes(query))
            && (!type || (run.test_types || []).includes(type));
    });
    const body = $("resultsTableBody");
    body.replaceChildren();
    $("resultsCount").textContent = resultState.results.length === 1
        ? "1 TestRun im Ergebnisarchiv"
        : resultState.results.length + " TestRuns im Ergebnisarchiv";

    for (const run of visible) {
        const row = body.insertRow();
        row.className = "clickable-table-row";
        row.tabIndex = 0;
        row.setAttribute("role", "button");
        row.insertCell().textContent = formatDate(run.start_time);
        const vehicleCell = row.insertCell();
        vehicleCell.append(textElement("strong", run.vehicle_name));
        vehicleCell.append(textElement("small", run.run_id));
        row.insertCell().append(ablaufBadge(run));
        row.insertCell().textContent = String(run.test_count);
        row.insertCell().append(badge(run.quick_check_status));
        row.insertCell().append(badge(run.precheck_status));
        // Spaltennamen für die Kartenansicht auf dem Handy
        const kopf = [...body.closest("table").querySelectorAll("thead th")].map(th => th.textContent);
        [...row.cells].forEach((cell, index) => { cell.dataset.label = kopf[index] || ""; });
        row.addEventListener("click", () => openRun(run.run_id));
        row.addEventListener("keydown", event => {
            if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                openRun(run.run_id);
            }
        });
    }

    $("emptyResults").hidden = visible.length > 0;
}

// ---------- Referenzmessung / Prüfung ----------

const ABLAUF_TEXT = {referenz: "Referenzmessung", pruefung: "Prüfung"};
const ABLAUF_ERGEBNIS = {
    bestanden: ["success", "bestanden"], nicht_bestanden: ["error", "nicht bestanden"],
    ungueltig: ["warning", "ungültig"], referenz: ["success", "abgeschlossen"],
    keine_referenz: ["warning", "keine Referenz"]
};

function ablaufErgebnis(art, ergebnis, zustand) {
    if (zustand === "abgebrochen") return ["warning", "abgebrochen"];
    if (zustand === "fehler") return ["error", "Fehler"];
    if (zustand === "laeuft" || zustand === "wartet") return ["warning", "läuft"];
    return ABLAUF_ERGEBNIS[ergebnis] || ["neutral", ergebnis || "–"];
}

function ablaufBadge(run) {
    if (!run.ablauf) return textElement("span", "Freie Messung", "muted");
    const [klasse, text] = ablaufErgebnis(run.ablauf, run.ablauf_ergebnis, run.ablauf_zustand);
    return textElement("span", (ABLAUF_TEXT[run.ablauf] || run.ablauf) + ": " + text, "status-pill " + klasse);
}

function zahl(value, digits = 2) {
    return value === null || value === undefined ? "–" : Number(value).toFixed(digits).replace(".", ",");
}

function kleineTabelle(kopf, zeilen) {
    const table = document.createElement("table");
    table.className = "results-table compact-table";
    const head = table.createTHead().insertRow();
    kopf.forEach(text => { const th = document.createElement("th"); th.textContent = text; head.append(th); });
    const body = table.createTBody();
    zeilen.forEach(zeile => { const row = body.insertRow(); zeile.forEach(text => { row.insertCell().textContent = text; }); });
    const wrap = document.createElement("div");
    wrap.className = "table-scroll";
    wrap.append(table);
    return wrap;
}

function renderAblauf(ablauf) {
    const card = $("archiveAblauf");
    card.hidden = !ablauf;
    if (!ablauf) return;
    const [klasse, text] = ablaufErgebnis(ablauf.art, ablauf.ergebnis, ablauf.zustand);
    $("archiveAblaufTitle").textContent = ablauf.art_text || ABLAUF_TEXT[ablauf.art] || "Prüfablauf";
    $("archiveAblaufStatus").className = "status-pill " + klasse;
    $("archiveAblaufStatus").textContent = text;
    const content = $("archiveAblaufContent");
    content.replaceChildren();
    const k = ablauf.kennwerte || {};
    const ref = ablauf.datenblatt || {};
    const temperaturen = (ablauf.temperatur || []).map(t => t.temperatur_c).filter(v => v !== null && v !== undefined);
    const eirp = (ablauf.temperatur || []).map(t => t.eirp_dbm).filter(v => v !== null && v !== undefined);
    if (ablauf.fehler) content.append(textElement("p", "Fehler: " + ablauf.fehler, "inline-warning"));
    if ((ablauf.befunde || []).length) {
        const liste = document.createElement("ul");
        liste.className = "befunde";
        const art = {ungueltig: "ungültig", nicht_bestanden: "nicht bestanden", hinweis: "Hinweis"};
        ablauf.befunde.forEach(b => liste.append(textElement("li", (art[b.art] || b.art) + ": " + b.text, b.art)));
        content.append(liste);
    }
    content.append(kleineTabelle(["", "Gemessen", "Referenz"], [
        ["a_min", zahl(k.a_min), zahl(ref.a_min)],
        ["a_max", zahl(k.a_max), zahl(ref.a_max)],
        ["a_P", zahl(k.a_p), zahl(ref.a_p)],
        ["σ_P in dBsm", zahl(k.sigma_p_dbsm), "–"],
        ["Enddistanz dyn. / d_max in m", zahl(k.d_end_m, 0), zahl(ref.d_max_m, 0)],
        ["RadEsT-Temperatur Anfang / Ende in °C", temperaturen.length ? zahl(temperaturen[0], 1) + " / " + zahl(temperaturen.at(-1), 1) : "–", zahl(ref.radest_temperature_c, 1)],
        ["EIRP Anfang / Ende in dBm", eirp.length ? zahl(eirp[0], 1) + " / " + zahl(eirp.at(-1), 1) : "–", zahl(ref.eirp_ref_dbm, 1)],
        ["Wiederholungen", String(ablauf.wiederholungen ?? 0), ""]
    ]));
    if ((ablauf.statisch || []).length) {
        content.append(textElement("h3", "Statisch"));
        content.append(kleineTabelle(["Distanz", "Versuch", "Median", "Abweichung", "Geisterpunkte", "Ergebnis"],
            ablauf.statisch.map(s => [zahl(s.distanz_m, 0) + " m", String(s.versuch ?? 1), zahl(s.median_m) + " m",
                zahl(s.abweichung_m) + " m", String(s.n_geist ?? "–"), String(s.ergebnis || "–").replace("_", " ")])));
    }
    if ((ablauf.dynamisch || []).length) {
        content.append(textElement("h3", "Dynamisch"));
        content.append(kleineTabelle(["Fahrt", "Zeitversatz", "Längste Lücke", "Im Band", "Geisterpunkte", "Sichtprüfung"],
            ablauf.dynamisch.map(d => [d.label, zahl(d.zeitversatz_s) + " s", zahl(d.laengste_luecke_s) + " s",
                zahl(100 * d.anteil_im_band, 0) + " %", String(d.n_geist), (d.entscheidung || "–").replace("_", " ")])));
    }
}

function fact(label, value) {
    const element = document.createElement("div");
    element.append(textElement("span", label));
    element.append(textElement("strong", value || "–"));
    return element;
}

async function openRun(runId, push = true) {
    showMessage("TestRun wird geladen …");
    try {
        const data = await apiRequest("/api/results/" + encodeURIComponent(runId));
        resultState.currentRun = data;
        renderRun(data);
        showView("runDetail");
        if (push) setLocation(runId);
    } catch (error) {
        showMessage("TestRun konnte nicht geladen werden: " + error.message, true);
    }
}

async function deleteCurrentRun() {
    const summary = resultState.currentRun?.summary;
    if (!summary) return;

    const confirmed = window.confirm(
        `TestRun "${summary.run_id}" von ${summary.vehicle_name} vollständig löschen?\n\n`
        + "Dabei werden run.json und alle zugehörigen Messdateien dauerhaft entfernt."
    );
    if (!confirmed) return;

    const button = $("deleteRun");
    button.disabled = true;
    button.textContent = "Wird gelöscht …";
    showMessage("TestRun wird gelöscht …");

    try {
        await apiRequest("/api/results/" + encodeURIComponent(summary.run_id), {
            method: "DELETE"
        });
        resultState.currentRun = null;
        resultState.currentMeasurement = null;
        showView("resultsOverview");
        setLocation();
        await loadResults();
        showMessage("TestRun wurde vollständig gelöscht.");
    } catch (error) {
        showMessage("TestRun konnte nicht gelöscht werden: " + error.message, true);
    } finally {
        button.disabled = false;
        button.textContent = "TestRun löschen";
    }
}

function renderRun(data) {
    const summary = data.summary;
    const run = data.run;
    $("runDetailTitle").textContent = summary.vehicle_name;
    $("runBreadcrumb").textContent = summary.vehicle_name;
    $("runDetailSubtitle").textContent = summary.run_id;
    $("downloadRun").href = "/api/results/" + encodeURIComponent(summary.run_id) + "/download";
    const facts = $("runFacts");
    facts.replaceChildren(
        fact("Start", formatDate(run.start_time)),
        fact("Ende", formatDate(run.end_time)),
        fact("Git-Commit", run.software?.git_commit || "Nicht erfasst")
    );
    renderAblauf(run.pruefablauf);
    renderQuickCheck(run.quick_check, summary.quick_check_status);
    renderPrecheck(run.precheck, summary.precheck_status);
    renderMeasurements(summary.run_id, run.tests || []);
}

function renderQuickCheck(quickCheck, status) {
    $("archiveQuickStatus").replaceWith(Object.assign(badge(status), {id: "archiveQuickStatus"}));
    const content = $("archiveQuickContent");
    content.replaceChildren();

    if (!quickCheck) {
        content.append(textElement("p", "Für diesen TestRun ist kein Quick Check gespeichert.", "muted"));
        return;
    }
    const summary = quickCheck.identification_summary || {};
    const dtcs = (quickCheck.dtcs_before || []).flatMap(ecu =>
        (ecu.dtcs || []).map(dtc => ({...dtc, ecuName: ecu.ecu_name || "Steuergerät"}))
    );
    const values = document.createElement("div");
    values.className = "compact-facts";
    values.append(
        compactFact("Identifiziert", summary.match || 0),
        compactFact("Abweichend", summary.mismatch || 0),
        compactFact("Lesefehler", summary.read_error || 0),
        compactFact("DTCs", dtcs.length)
    );
    content.append(values);

    if (quickCheck.identification?.length) {
        const details = document.createElement("details");
        details.append(textElement("summary", "Identifikationswerte anzeigen"));
        const table = document.createElement("table");
        table.className = "results-table compact-table";
        const header = table.createTHead().insertRow();
        ["Merkmal", "Wert", "Bewertung"].forEach(label => header.append(textElement("th", label)));
        const body = table.createTBody();
        for (const item of quickCheck.identification) {
            const row = body.insertRow();
            row.insertCell().textContent = item.label || item.identifier_key || "–";
            row.insertCell().textContent = item.value ?? item.error_message ?? "–";
            row.insertCell().textContent = statusLabels[item.status] || item.status || "–";
        }
        details.append(table);
        content.append(details);
    }
    if (dtcs.length) {
        const details = document.createElement("details");
        details.append(textElement("summary", "Fehlerspeicher anzeigen"));
        const list = document.createElement("div");
        list.className = "archive-dtc-list";
        for (const dtc of dtcs) {
            list.append(textElement("p", dtc.ecuName + " · " + dtc.code + " · Status " + dtc.status));
        }
        details.append(list);
        content.append(details);
    }
}

function compactFact(label, value) {
    const element = document.createElement("div");
    element.className = "fact";
    element.append(textElement("span", label), textElement("strong", String(value)));
    return element;
}

function renderPrecheck(precheck, status) {
    $("archivePrecheckStatus").replaceWith(Object.assign(badge(status), {id: "archivePrecheckStatus"}));
    const content = $("archivePrecheckContent");
    content.replaceChildren();

    if (!precheck) {
        content.append(textElement("p", "Für diesen TestRun ist kein Precheck gespeichert.", "muted"));
        return;
    }
    if (precheck.skipped) {
        content.append(textElement("p", "Der Precheck wurde bewusst übersprungen.", "archive-warning"));
        return;
    }
    const values = document.createElement("div");
    values.className = "compact-facts";
    if (precheck.airgap_m !== null && precheck.airgap_m !== undefined) {
        values.append(compactFact("Airgap", Number(precheck.airgap_m).toFixed(2).replace(".", ",") + " m"));
    }
    values.append(
        compactFact("Polarisation", formatPolarization(precheck.polarization)),
        compactFact("Frequenzbereich", formatPrecheckValue(precheck.frequency_range, "GHz")),
        compactFact("Leistung", formatPrecheckValue(precheck.power, "dBm"))
    );
    content.append(values);
}

function renderMeasurements(runId, tests) {
    const body = $("measurementsTableBody");
    body.replaceChildren();
    $("measurementCount").textContent = tests.length + " Messung(en)";
    $("emptyMeasurements").hidden = tests.length > 0;

    for (const test of tests) {
        const row = body.insertRow();
        row.insertCell().textContent = testTypeLabel(test.type);
        row.insertCell().textContent = (test.pruefablauf?.label ? test.pruefablauf.label + " · " : "") + parameterText(test);
        row.insertCell().append(badge(test.status));
        row.insertCell().textContent = formatDate(test.start_time);
        row.insertCell().textContent = test.sample_count ?? "–";
        const actionCell = row.insertCell();
        const button = textElement("button", "Messung öffnen", "small-button");
        button.type = "button";
        button.disabled = !test.log_file;
        button.addEventListener("click", () => openMeasurement(runId, String(test.test_id)));
        actionCell.append(button);
    }
}

async function openMeasurement(runId, testId, push = true) {
    showMessage("Messdaten werden geladen …");
    try {
        const url = "/api/results/" + encodeURIComponent(runId) + "/measurements/" + encodeURIComponent(testId);
        const data = await apiRequest(url);
        resultState.currentMeasurement = data;
        renderMeasurement(data);
        showView("measurementDetail");
        if (push) setLocation(runId, testId);
        requestAnimationFrame(() => drawArchiveChart(data.points || []));
    } catch (error) {
        showMessage("Messdaten konnten nicht geladen werden: " + error.message, true);
    }
}

function renderMeasurement(data) {
    const measurement = data.measurement;
    const summary = data.summary;
    $("archiveMeasurementTitle").textContent = testTypeLabel(measurement.type);
    $("measurementBreadcrumb").textContent = testTypeLabel(measurement.type);
    $("backToRun").textContent = data.run.vehicle_name || "TestRun";
    $("archiveMeasurementSubtitle").textContent = data.run.vehicle_name + " · " + parameterText(measurement);
    $("archiveDuration").textContent = formatNumber(summary.duration_s, 2, " s");
    $("archiveSamples").textContent = String(summary.sample_count);
    $("archiveValidSamples").textContent = String(summary.valid_distance_points);
    $("archiveDropouts").textContent = String(summary.dropout_count);
    $("archiveMeanError").textContent = formatNumber(summary.mean_absolute_error_m, 3, " m");
    $("archiveMaxError").textContent = formatNumber(summary.max_absolute_error_m, 3, " m");
    $("downloadCsv").href = "/api/results/" + encodeURIComponent(data.run.run_id)
        + "/measurements/" + encodeURIComponent(measurement.test_id) + "/download";
    $("measurementMetadata").replaceChildren(
        fact("Test-ID", measurement.test_id),
        fact("Status", statusLabels[measurement.status] || measurement.status),
        fact("Start", formatDate(measurement.start_time)),
        fact("Ende", formatDate(measurement.end_time)),
        fact("Abschlussgrund", measurement.end_reason || "–"),
        fact("Fehlerhafte Messpunkte", String(summary.error_sample_count))
    );
}

function drawArchiveChart(points) {
    const canvas = $("archiveChart");
    const width = Math.max(480, canvas.clientWidth || 1000);
    const height = 420;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    const context = canvas.getContext("2d");
    context.scale(ratio, ratio);
    context.clearRect(0, 0, width, height);
    const valid = points.filter(point => Number.isFinite(point.elapsed_s) && Number.isFinite(point.radest_distance_m));
    const pad = {left: 58, right: 22, top: 38, bottom: 42};
    context.font = "12px 'Noto Sans', Arial, sans-serif";

    if (valid.length < 2) {
        window.DistanceChartTooltip?.clear(canvas);
        context.fillStyle = "#4F5B57";
        context.textAlign = "center";
        context.fillText("Für diesen Graphen sind nicht genügend Messpunkte vorhanden.", width / 2, height / 2);
        return;
    }

    const values = valid.flatMap(point => [point.radest_distance_m, point.vehicle_distance_m]).filter(Number.isFinite);
    let minY = Math.min(...values);
    let maxY = Math.max(...values);
    const margin = Math.max(0.5, (maxY - minY) * 0.12);
    minY -= margin;
    maxY += margin;
    const minX = valid[0].elapsed_s;
    const maxX = Math.max(valid.at(-1).elapsed_s, minX + 0.1);
    const x = value => pad.left + (value - minX) / (maxX - minX) * (width - pad.left - pad.right);
    const y = value => pad.top + (maxY - value) / (maxY - minY) * (height - pad.top - pad.bottom);

    context.strokeStyle = "#D3E0DA";
    context.lineWidth = 1;
    for (let index = 0; index <= 5; index++) {
        const py = pad.top + index / 5 * (height - pad.top - pad.bottom);
        context.beginPath(); context.moveTo(pad.left, py); context.lineTo(width - pad.right, py); context.stroke();
        context.fillStyle = "#4F5B57"; context.textAlign = "right";
        context.fillText((maxY - index / 5 * (maxY - minY)).toFixed(1), pad.left - 8, py + 4);
    }
    drawPhases(context, valid, x, pad, height);
    drawSeries(context, valid, "radest_distance_m", x, y, "#008143");
    drawSeries(context, valid, "vehicle_distance_m", x, y, "#002E55");
    context.textAlign = "left"; context.fillStyle = "#008143"; context.fillText("— RadEsT", pad.left, 18);
    context.fillStyle = "#002E55"; context.fillText("— Fahrzeug", pad.left + 90, 18);
    context.fillStyle = "#4F5B57"; context.fillText(minX.toFixed(1) + " s", pad.left, height - 12);
    context.textAlign = "right"; context.fillText(maxX.toFixed(1) + " s", width - pad.right, height - 12);
    context.save(); context.translate(14, height / 2); context.rotate(-Math.PI / 2);
    context.textAlign = "center"; context.fillText("Distanz [m]", 0, 0); context.restore();
    window.DistanceChartTooltip?.update(canvas, {
        points: valid,
        timeKey: "elapsed_s",
        radestKey: "radest_distance_m",
        vehicleKey: "vehicle_distance_m",
        x,
        y,
        pad,
        width,
        height
    });
}

function drawSeries(context, points, key, x, y, color) {
    context.strokeStyle = color;
    context.lineWidth = 2.5;
    context.beginPath();
    let started = false;
    for (const point of points) {
        if (!Number.isFinite(point[key])) {
            started = false;
            continue;
        }
        if (started) context.lineTo(x(point.elapsed_s), y(point[key]));
        else context.moveTo(x(point.elapsed_s), y(point[key]));
        started = true;
    }
    context.stroke();
}

function drawPhases(context, points, x, pad, height) {
    const labels = {pre_hold: "Halten Start", moving: "Bewegung", post_hold: "Halten Ende"};
    let previous = null;
    for (const point of points) {
        if (!point.phase || point.phase === previous) continue;
        const px = x(point.elapsed_s);
        if (previous !== null) {
            context.save(); context.setLineDash([4, 4]); context.strokeStyle = "#A5C4BA";
            context.beginPath(); context.moveTo(px, pad.top); context.lineTo(px, height - pad.bottom); context.stroke(); context.restore();
        }
        context.fillStyle = "#4F5B57"; context.font = "11px 'Noto Sans', Arial, sans-serif"; context.textAlign = "left";
        context.fillText(labels[point.phase] || point.phase, Math.min(px + 4, context.canvas.clientWidth - 90), pad.top + 13);
        previous = point.phase;
    }
}

async function restoreFromLocation() {
    const parameters = new URLSearchParams(location.search);
    const runId = parameters.get("run");
    const testId = parameters.get("test");
    if (!runId) {
        showView("resultsOverview");
        return;
    }
    await openRun(runId, false);
    if (testId) await openMeasurement(runId, testId, false);
}

$("reloadResults").addEventListener("click", loadResults);
$("deleteRun").addEventListener("click", deleteCurrentRun);
$("resultSearch").addEventListener("input", renderResults);
$("resultTypeFilter").addEventListener("change", renderResults);
$("backToResults").addEventListener("click", () => { showView("resultsOverview"); setLocation(); });
$("backToResultsFromMeasurement").addEventListener("click", () => { showView("resultsOverview"); setLocation(); });
$("backToRun").addEventListener("click", () => { showView("runDetail"); setLocation(resultState.currentRun.summary.run_id); });
window.addEventListener("popstate", restoreFromLocation);
window.addEventListener("resize", () => {
    if (!$("measurementDetail").hidden && resultState.currentMeasurement) {
        drawArchiveChart(resultState.currentMeasurement.points || []);
    }
});

loadResults().then(restoreFromLocation);
