"""API für den empfohlenen Prüfablauf (Referenzmessung und Prüfung).

Der bisherige Ablauf (freie Messung) bleibt unverändert. Solange ein
Prüfablauf läuft, sperrt app.py die Endpunkte der freien Messung.
"""
from fastapi import APIRouter, HTTPException

from database.database import (
    get_reference_datasheet,
    missing_reference_values,
    save_reference_values,
)
from pruefablauf.ablauf import ARTEN, PRUEFUNG, REFERENZ, Pruefablauf


# Feldnamen für Meldungen in der Oberfläche
FELDNAMEN = {
    "airgap_m": "Airgap",
    "static_min_m": "statischer Sollbereich von",
    "static_max_m": "statischer Sollbereich bis",
    "directions": "prüfbare Richtungen",
    "d_max_m": "d_max",
    "no_target_value_m": "Ersatzwert „kein Ziel“",
    "polarization": "Polarisation",
    "band_min_ghz": "Frequenzband von",
    "band_max_ghz": "Frequenzband bis",
    "eirp_ref_dbm": "EIRP (Referenz)",
}

_aktuell = {"ablauf": None, "controller": None}


def aktueller_ablauf(controller):
    """Ablauf des aktuellen Controllers (oder None)."""
    if _aktuell["controller"] is not controller:
        return None
    return _aktuell["ablauf"]


def laeuft(controller):
    ablauf = aktueller_ablauf(controller)
    return ablauf is not None and ablauf.laeuft()


def beenden(timeout=15.0):
    """Laufenden Ablauf abbrechen (z. B. beim Trennen)."""
    ablauf = _aktuell["ablauf"]
    if ablauf is not None and ablauf.laeuft():
        ablauf.abbrechen()
        ablauf.join(timeout)
    _aktuell["ablauf"] = None
    _aktuell["controller"] = None


def status(controller):
    ablauf = aktueller_ablauf(controller)
    return None if ablauf is None else ablauf.status()


def _m(wert):
    return "–" if wert is None else f"{wert:.2f} m".replace(".", ",")


def voraussetzungen(art, datenblatt):
    """Liste der fehlenden Angaben im Referenzdatenblatt."""
    if art == PRUEFUNG:
        fehlend = missing_reference_values(datenblatt)
    else:
        fehlend = [
            name for name in ("airgap_m", "no_target_value_m")
            if not datenblatt or datenblatt.get(name) is None
        ]
    return [FELDNAMEN.get(name, name) for name in fehlend]


def make_pruefablauf_router(lock, get_controller, backup):
    router = APIRouter(prefix="/api/pruefablauf", tags=["Prüfablauf"])

    def controller_or_400():
        controller = get_controller()
        if controller is None:
            raise HTTPException(400, "Testsystem ist nicht verbunden")
        return controller

    def ablauf_or_400(controller):
        ablauf = aktueller_ablauf(controller)
        if ablauf is None:
            raise HTTPException(400, "Kein Prüfablauf vorhanden")
        return ablauf

    @router.get("/datenblatt/{vehicle_id}")
    def datenblatt(vehicle_id: int):
        blatt = get_reference_datasheet(vehicle_id)
        return {
            "datenblatt": blatt,
            "fehlend": {art: voraussetzungen(art, blatt) for art in ARTEN},
        }

    @router.get("")
    def get_status():
        with lock:
            controller = get_controller()
            return {"pruefablauf": None if controller is None else status(controller)}

    @router.post("/start")
    def start(art: str):
        with lock:
            controller = controller_or_400()
            if art not in ARTEN:
                raise HTTPException(400, "Unbekannte Ablaufart")
            if laeuft(controller):
                raise HTTPException(409, "Es läuft bereits ein Prüfablauf")
            if controller.is_measurement_running():
                raise HTTPException(409, "Es läuft noch eine Messung")
            if not controller.precheck_done or controller.precheck_skipped:
                raise HTTPException(400, "Zuerst den Precheck durchführen (nicht überspringen)")
            blatt = get_reference_datasheet(controller.vehicle_id)
            fehlend = voraussetzungen(art, blatt)
            if fehlend:
                raise HTTPException(
                    400,
                    "Im Referenzdatenblatt fehlt: " + ", ".join(fehlend)
                    + ". Bitte in der Datenpflege eintragen.",
                )
            gesetzt = getattr(controller, "airgap_m", None)
            if gesetzt is None or abs(gesetzt - blatt["airgap_m"]) > 0.005:
                raise HTTPException(
                    400,
                    f"Der Precheck lief mit Airgap {_m(gesetzt)}, im Referenzdatenblatt "
                    f"steht {_m(blatt['airgap_m'])}. Bitte den Precheck wiederholen.",
                )
            ablauf = Pruefablauf(controller, art, blatt)
            _aktuell["ablauf"] = ablauf
            _aktuell["controller"] = controller
            ablauf.start()
            return {"pruefablauf": ablauf.status()}

    @router.post("/ausrichtung-bestaetigen")
    def ausrichtung_bestaetigen():
        with lock:
            ablauf = ablauf_or_400(controller_or_400())
            try:
                ablauf.antworten("ausrichtung")
            except RuntimeError as error:
                raise HTTPException(409, str(error)) from error
            return {"pruefablauf": ablauf.status()}

    @router.post("/precheck-wiederholen")
    def precheck_wiederholen():
        with lock:
            ablauf = ablauf_or_400(controller_or_400())
            try:
                ablauf.antworten("precheck")
            except RuntimeError as error:
                raise HTTPException(409, str(error)) from error
            return {"pruefablauf": ablauf.status()}

    @router.post("/sichtpruefung")
    def sichtpruefung(entscheidung: str):
        with lock:
            ablauf = ablauf_or_400(controller_or_400())
            try:
                ablauf.antworten("sichtpruefung", entscheidung)
            except RuntimeError as error:
                raise HTTPException(409, str(error)) from error
            except ValueError as error:
                raise HTTPException(400, str(error)) from error
            return {"pruefablauf": ablauf.status()}

    @router.post("/abbrechen")
    def abbrechen():
        with lock:
            ablauf = ablauf_or_400(controller_or_400())
            ablauf.abbrechen()
            return {"pruefablauf": ablauf.status()}

    @router.post("/referenz-uebernehmen")
    def referenz_uebernehmen():
        with lock:
            controller = controller_or_400()
            ablauf = ablauf_or_400(controller)
            zustand = ablauf.status()
            if zustand["art"] != REFERENZ or zustand["ergebnis"] != "referenz":
                raise HTTPException(400, "Nur nach einer vollständigen Referenzmessung möglich")
            werte = dict(zustand["referenzwerte"] or {})
            if not werte:
                raise HTTPException(400, "Keine Referenzwerte vorhanden")
            run_id = controller.test_run.get_run_id() if controller.test_run else "?"
            werte["source"] = f"Referenzmessung {run_id}"
            blatt = save_reference_values(controller.vehicle_id, werte, before_write=backup)
            ablauf.markiere_uebernommen({"datenblatt": blatt, "source": werte["source"]})
            return {"pruefablauf": ablauf.status(), "datenblatt": blatt}

    return router

