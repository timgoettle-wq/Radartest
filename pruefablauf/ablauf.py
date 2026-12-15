"""Automatischer Ablauf von Referenzmessung und Prüfung (Masterarbeit Kap. 6).

Läuft nach Verbinden, Quick Check und Precheck als Hintergrund-Thread und
nutzt nur die vorhandenen Bausteine des TestController (Distanz und RCS
setzen, Szenario starten, Messloop, Logger). Jede Stufe, Distanz und Fahrt
wird wie bisher als eigener Test mit CSV im TestRun gespeichert.

Der Ablauf wartet nur an zwei Stellen auf den Prüfer:
- Precheck weicht vom Referenzdatenblatt ab: einmal wiederholen
- Sichtprüfung jeder dynamischen Fahrt (nur bei der Prüfung)
"""
import copy
import threading
import time
from datetime import datetime

from pruefablauf import auswertung as aw
from pruefablauf import regeln


REFERENZ = "referenz"
PRUEFUNG = "pruefung"
ARTEN = {REFERENZ: "Referenzmessung", PRUEFUNG: "Prüfung"}

SCHRITTE = (
    ("temperatur", "Temperatur RadEsT"),
    ("precheck", "Precheck mit Referenz vergleichen"),
    ("eigenerkennung", "Eigenerkennung bei 10 m (Ausrichten)"),
    ("leiter", "Leiter bei 10 m"),
    ("pruefpegel", "Prüfpegel"),
    ("statisch", "Statische Zielsimulation"),
    ("dynamisch", "Dynamische Zielsimulation"),
    ("kontrolle", "Kontrolle bei a_P und 10 m"),
)

ENTSCHEIDUNGEN = ("verfolgt", "nicht_verfolgt", "geist")
RICHTUNG_TEXT = {"weg": "entfernend", "hin": "annähernd"}


class Abbruch(Exception):
    pass


class Ende(Exception):
    """Ablauf endet vorzeitig mit einem Ergebnis (ungültig)."""


def _fmt(wert, stellen=2):
    return "–" if wert is None else f"{wert:.{stellen}f}".replace(".", ",")


class Pruefablauf:

    def __init__(self, controller, art, datenblatt):
        if art not in ARTEN:
            raise ValueError("Unbekannte Ablaufart")
        self.controller = controller
        self.art = art
        self.datenblatt = dict(datenblatt or {})
        self.ersatzwert_m = self.datenblatt.get("no_target_value_m")

        self._lock = threading.RLock()
        self._abbruch = threading.Event()
        self._antwort_event = threading.Event()
        self._antwort = None
        self._thread = None

        schritte = [
            {"id": key, "titel": titel, "status": "offen", "text": ""}
            for key, titel in SCHRITTE
            if not (key == "precheck" and art == REFERENZ)
        ]
        self._zustand = {
            "art": art,
            "art_text": ARTEN[art],
            "zustand": "bereit",          # bereit, laeuft, wartet, fertig, abgebrochen, fehler
            "warten_auf": None,           # precheck, sichtpruefung
            "aktuell": "",
            "fehler": None,
            "start_time": None,
            "end_time": None,
            "schritte": schritte,
            "datenblatt": self.datenblatt,
            "airgap_m": getattr(controller, "airgap_m", None),
            "temperatur": [],             # [{schritt, temperatur_c, eirp_dbm, zeit}]
            "precheck": [],               # je Versuch die Abweichungen
            "eigenerkennung": None,
            "ausrichtung": None,          # live während des Ausrichtens
            "leiter": [],
            "kennwerte": {},
            "statisch": [],
            "dynamisch": [],
            "sichtpruefung": None,
            "kontrolle": None,
            "befunde": [],
            "wiederholungen": 0,
            "ergebnis": None,
            "ergebnis_text": None,
            "referenzwerte": None,
            "uebernommen": None,
            "live": None,
        }

    # ==================================================
    # STEUERUNG VON AUSSEN
    # ==================================================

    def start(self):
        with self._lock:
            if self._thread is not None:
                raise RuntimeError("Ablauf läuft bereits")
            self._zustand["zustand"] = "laeuft"
            self._zustand["start_time"] = datetime.now().isoformat(timespec="seconds")
            self._thread = threading.Thread(
                target=self._run, name="Pruefablauf", daemon=True
            )
            self._thread.start()

    def laeuft(self):
        return self._thread is not None and self._thread.is_alive()

    def status(self):
        with self._lock:
            return copy.deepcopy(self._zustand)

    def antworten(self, art, wert=None):
        with self._lock:
            if self._zustand["warten_auf"] != art:
                raise RuntimeError("Der Ablauf wartet gerade nicht darauf")
            if art == "ausrichtung":
                # die Messung läuft weiter und endet beim nächsten Punkt
                self._antwort_event.set()
                return
            if art == "sichtpruefung" and wert not in ENTSCHEIDUNGEN:
                raise ValueError("Unbekannte Entscheidung")
            self._antwort = wert
            self._zustand["warten_auf"] = None
            self._zustand["zustand"] = "laeuft"
            self._antwort_event.set()

    def abbrechen(self):
        self._abbruch.set()
        self._antwort_event.set()

    def join(self, timeout=None):
        if self._thread is not None:
            self._thread.join(timeout)

    def markiere_uebernommen(self, info):
        with self._lock:
            self._zustand["uebernommen"] = info
        self._speichern()

    # ==================================================
    # INTERN: ZUSTAND
    # ==================================================

    def _setze(self, **werte):
        with self._lock:
            self._zustand.update(werte)

    def _schritt(self, key, status, text=None):
        with self._lock:
            for schritt in self._zustand["schritte"]:
                if schritt["id"] == key:
                    schritt["status"] = status
                    if text is not None:
                        schritt["text"] = text
            if status == "laeuft":
                titel = dict(SCHRITTE)[key]
                self._zustand["aktuell"] = titel

    def _befund(self, art, schritt, text):
        """art: ungueltig, nicht_bestanden oder hinweis."""
        with self._lock:
            self._zustand["befunde"].append(
                {"art": art, "schritt": schritt, "text": text}
            )

    def _ungueltig(self, schritt, text):
        if self.art == PRUEFUNG:
            self._befund(aw.UNGUELTIG, schritt, text)
            self._schritt(schritt, "ungueltig", text)
            raise Ende()
        # Referenzmessung: ohne gültigen Aufbau gibt es keine Referenzwerte
        self._befund("hinweis", schritt, text)
        self._schritt(schritt, "ungueltig", text)
        raise Ende()

    def _pruefe_abbruch(self):
        if self._abbruch.is_set():
            raise Abbruch()

    def _warten(self, art, daten=None):
        with self._lock:
            self._antwort = None
            self._antwort_event.clear()
            self._zustand["warten_auf"] = art
            self._zustand["zustand"] = "wartet"
            if art == "sichtpruefung":
                self._zustand["sichtpruefung"] = daten
        while not self._antwort_event.wait(0.2):
            pass
        self._pruefe_abbruch()
        with self._lock:
            self._zustand["sichtpruefung"] = None
            return self._antwort

    def _temperatur_merken(self, schritt, eirp_dbm=None):
        c = self.controller
        with self._lock:
            self._zustand["temperatur"].append({
                "schritt": schritt,
                "temperatur_c": c.radest_temperature_c,
                "eirp_dbm": eirp_dbm,
                "zeit": datetime.now().isoformat(timespec="seconds"),
            })

    # ==================================================
    # INTERN: MESSEN
    # ==================================================

    def _ausrichten_text(self, text):
        with self._lock:
            self._zustand["aktuell"] = text
            for schritt in self._zustand["schritte"]:
                if schritt["id"] == "eigenerkennung":
                    schritt["text"] = text

    def _live(self, label, soll_m):
        self._setze(live={"label": label, "soll_m": soll_m, "punkte": []})

    def _live_punkt(self, t, soll, ist):
        with self._lock:
            live = self._zustand["live"]
            if live is not None:
                live["punkte"].append([round(t, 2), soll, ist])
                if len(live["punkte"]) > 400:
                    del live["punkte"][:100]

    def _testplan(self, schritt, label, **werte):
        c = self.controller
        if c.test_run is not None:
            c.test_run.update_active_test({"pruefablauf": dict(
                werte, art=self.art, schritt=schritt, label=label
            )})

    def _statisch(self, schritt, label, distanz_m, rcs_aus_grenzen, dauer_s,
                  fertig=None, **plan):
        """Statisches Ziel. rcs_aus_grenzen(grenzen) liefert das gewünschte
        RCS. Ergebnis: dict mit Punkten und Einstellung oder None, wenn das
        RCS außerhalb der RadEsT-Grenzen liegt. Mit fertig(punkte, t) läuft
        die Messung, bis fertig True liefert (dauer_s None = unbegrenzt)."""
        self._pruefe_abbruch()
        c = self.controller
        grenzen = c.prepare_static_measurement(distanz_m)["rcs_limits"]
        rcs = aw.rcs_einstellbar(rcs_aus_grenzen(grenzen), grenzen)
        if rcs is None:
            return None
        start = c.start_static_measurement(distanz_m, rcs)
        attset = ((start.get("rcs_radest_setting") or {}).get("values") or {}).get("attSet")
        self._temperatur_merken(schritt, grenzen.get("eirp_dbm"))
        punkte = []
        self._live(label, distanz_m)
        c.start_logging()
        self._testplan(schritt, label, distanz_m=distanz_m, rcs_dbsm=rcs, **plan)
        try:
            c.start_measurement_loop(interval_s=regeln.MESSINTERVALL_S)
            begonnen, letzte = time.monotonic(), None
            while True:
                self._pruefe_abbruch()
                t = time.monotonic() - begonnen
                if dauer_s is not None and t >= dauer_s:
                    break
                m = c.get_latest_measurement()
                if m is not None and m.get("sequence") != letzte:
                    letzte = m.get("sequence")
                    ist = _fahrzeugdistanz(m)
                    punkte.append((t, ist))
                    self._live_punkt(t, distanz_m, ist)
                    if fertig is not None and fertig(punkte, t):
                        break
                if not c.is_measurement_running():
                    break
                time.sleep(0.05)
        finally:
            c.stop_measurement_loop()
            c.stop_logging(
                status="aborted" if self._abbruch.is_set() else "finished",
                reason="pruefablauf",
            )
        return {
            "distanz_m": distanz_m,
            "rcs_dbsm": rcs,
            "attset_radest": attset,
            "temperatur_c": c.radest_temperature_c,
            "eirp_dbm": grenzen.get("eirp_dbm"),
            "rcs_max_dbsm": grenzen.get("rcs_max_dbsm"),
            "punkte": punkte,
        }

    def _fahrt(self, label, start_m, ende_m, rcs_dbsm, **plan):
        self._pruefe_abbruch()
        c = self.controller
        v, modus = regeln.DYNAMISCH_GESCHWINDIGKEIT_KMH, regeln.MODUS
        c.prepare_dynamic_measurement(
            start_distance_m=start_m, end_distance_m=ende_m, velocity_kmh=v,
            rcs_constant_state=modus,
            pre_hold_s=regeln.DYNAMISCH_VORHALT_S,
            post_hold_s=regeln.DYNAMISCH_NACHHALT_S,
        )
        rcs = aw.rcs_einstellbar(rcs_dbsm, c.dynamic_rcs_limits)
        if rcs is None:
            return None
        c.start_dynamic_measurement(
            start_distance_m=start_m, end_distance_m=ende_m, velocity_kmh=v,
            rcs_constant_state=modus, rcs_dbsm=rcs,
        )
        self._temperatur_merken("dynamisch", c.dynamic_rcs_limits.get("eirp_dbm"))
        temperatur = c.radest_temperature_c
        punkte = []
        self._live(label, start_m)
        c.start_logging()
        self._testplan("dynamisch", label, start_m=start_m, ende_m=ende_m,
                       rcs_dbsm=rcs, **plan)
        abgeschlossen = False
        try:
            c.start_measurement_loop(interval_s=regeln.MESSINTERVALL_S)
            c.trigger_dynamic_scenario()
            begonnen, letzte = time.monotonic(), None
            zeitlimit = (c.dynamic_total_duration_s or 0) + 30.0
            while True:
                self._pruefe_abbruch()
                if time.monotonic() - begonnen > zeitlimit:
                    raise RuntimeError("Zeitüberschreitung bei der dynamischen Messung")
                laeuft = c.is_measurement_running()
                m = c.get_latest_measurement()
                if m is not None and m.get("sequence") != letzte:
                    letzte = m.get("sequence")
                    ist = _fahrzeugdistanz(m)
                    punkte.append({
                        "s": float(m.get("scenario_elapsed_s") or 0.0),
                        "phase": m.get("phase") or "",
                        "ist": ist,
                    })
                    self._live_punkt(
                        float(m.get("sequence_elapsed_s") or 0.0),
                        m.get("radest_distance"), ist,
                    )
                    abgeschlossen = bool(m.get("scenario_done"))
                if not laeuft:
                    break
                time.sleep(0.05)
            if not abgeschlossen:
                raise RuntimeError("Das Szenario wurde vorzeitig beendet")
        finally:
            c.stop_measurement_loop()
            c.stop_logging(
                status="finished" if abgeschlossen else "aborted",
                reason="pruefablauf",
            )
        return {
            "start_m": start_m,
            "ende_m": ende_m,
            "dauer_s": c.dynamic_duration_s,
            "rcs_dbsm": rcs,
            "temperatur_c": temperatur,
            "punkte": punkte,
        }

    # ==================================================
    # ABLAUF
    # ==================================================

    def _run(self):
        try:
            self._ablauf()
        except Ende:
            pass
        except Abbruch:
            self._setze(zustand="abgebrochen", aktuell="Vom Prüfer abgebrochen")
        except Exception as error:   # technischer Fehler: kein Ergebnis
            self._setze(zustand="fehler", fehler=str(error), aktuell="Fehler")
        finally:
            try:
                self.controller.stop_measurement_loop()
            except Exception:
                pass
            with self._lock:
                z = self._zustand
                z["live"] = None
                z["warten_auf"] = None
                z["end_time"] = datetime.now().isoformat(timespec="seconds")
                for schritt in z["schritte"]:
                    if schritt["status"] == "laeuft":
                        schritt["status"] = "offen"
                if z["zustand"] == "laeuft":
                    z["zustand"] = "fertig"
                    if self.art == PRUEFUNG:
                        z["ergebnis"] = aw.gesamtergebnis(z["befunde"])
                        z["ergebnis_text"] = aw.ERGEBNIS_TEXT[z["ergebnis"]]
                        z["aktuell"] = "Prüfung " + z["ergebnis_text"]
                    else:
                        gueltig = not any(
                            s["status"] == "ungueltig" for s in z["schritte"]
                        )
                        z["ergebnis"] = "referenz" if gueltig else "keine_referenz"
                        z["ergebnis_text"] = (
                            "Referenzmessung abgeschlossen" if gueltig
                            else "Keine Referenzwerte (Aufbau prüfen)"
                        )
                        z["aktuell"] = z["ergebnis_text"]
                        if gueltig:
                            z["referenzwerte"] = self._referenzwerte()
            self._speichern()

    def _ablauf(self):
        c = self.controller
        pruefung = self.art == PRUEFUNG

        # ---------- 0 Temperatur ----------
        self._schritt("temperatur", "laeuft")
        c._read_radest_temperature()
        temperatur = c.radest_temperature_c
        self._temperatur_merken("start")
        if temperatur is None:
            self._ungueltig("temperatur", "RadEsT-Temperatur nicht lesbar")
        if temperatur < regeln.MIN_TEMPERATUR_C:
            self._ungueltig(
                "temperatur",
                f"RadEsT {_fmt(temperatur, 1)} °C, mindestens "
                f"{_fmt(regeln.MIN_TEMPERATUR_C, 0)} °C nötig",
            )
        self._schritt("temperatur", "ok", f"{_fmt(temperatur, 1)} °C")

        # ---------- 2 Precheck vergleichen (nur Prüfung) ----------
        if pruefung:
            self._precheck_vergleichen()

        # ---------- Eigenerkennung bei 10 m: Ausrichten ----------
        # Läuft, bis der Prüfer bestätigt, dass das Fahrzeug die 10 m stabil
        # meldet. So kann er den RadEsT während der Messung ausrichten. Die
        # Bewertung der letzten STUFENDAUER_S ist nur eine Anzeige.
        self._schritt("eigenerkennung", "laeuft", "RadEsT ausrichten, dann bestätigen")
        with self._lock:
            self._antwort = None
            self._antwort_event.clear()
            self._zustand["warten_auf"] = "ausrichtung"
        d = regeln.PRUEFDISTANZ_M
        a_e = regeln.EIGENERKENNUNG_ATTSET
        fenster_s = regeln.STUFENDAUER_S
        ergebnis = {}

        def ausgerichtet(punkte, t):
            ist = punkte[-1][1]
            gemeldet = "kein Objekt" if ist is None else f"{_fmt(ist, 1)} m"
            fenster = [
                (regeln.IGNORIERTE_ANFANGSZEIT_S, w) for tp, w in punkte
                if tp > t - fenster_s and tp >= regeln.IGNORIERTE_ANFANGSZEIT_S
            ]
            erg = aw.werte_statisch(fenster, d, self.ersatzwert_m)
            ergebnis.clear()
            ergebnis.update(erg)
            if t < regeln.IGNORIERTE_ANFANGSZEIT_S + fenster_s:
                einschaetzung = "noch zu kurz für eine Bewertung"
            elif erg["eigenerkennung"]:
                einschaetzung = "sieht den RadEsT selbst (unter 1 m)"
            elif erg["geist"]:
                einschaetzung = "Geisterziel"
            elif erg["korrekt"]:
                einschaetzung = f"letzte {fenster_s:g} s korrekt"
            else:
                einschaetzung = f"letzte {fenster_s:g} s nicht korrekt"
            bewertbar = t >= regeln.IGNORIERTE_ANFANGSZEIT_S + fenster_s
            self._setze(ausrichtung={
                "gemeldet_m": ist,
                "korrekt": bool(bewertbar and erg["korrekt"] and not erg["geist"]
                                and not erg["eigenerkennung"]),
            })
            self._ausrichten_text(f"Fahrzeug meldet {gemeldet} (Soll {d:g} m), {einschaetzung}")
            return self._antwort_event.is_set()

        messung = self._statisch(
            "eigenerkennung", f"Eigenerkennung {d:g} m, attSet {a_e:g} (Ausrichten)", d,
            lambda g: aw.rcs_fuer_attset(g["rcs_max_dbsm"], a_e),
            None, fertig=ausgerichtet, attset=a_e,
        )
        with self._lock:
            self._zustand["warten_auf"] = None
            self._zustand["ausrichtung"] = None
        self._pruefe_abbruch()
        if messung is None:
            raise RuntimeError("attSet 4 bei 10 m liegt außerhalb der RadEsT-Grenzen")
        dauer = messung["punkte"][-1][0] if messung["punkte"] else 0.0
        self._setze(eigenerkennung=dict(_ohne_punkte(messung, ergebnis), dauer_s=round(dauer, 1)),
                    aktuell="")
        self._schritt(
            "eigenerkennung", "ok",
            f"vom Prüfer bestätigt nach {_fmt(dauer, 0)} s "
            f"(Median letzte {fenster_s:g} s: {_fmt(ergebnis.get('median_m'))} m)",
        )

        # ---------- 3 Leiter ----------
        self._schritt("leiter", "laeuft")
        stufen = []

        def stufe(attset):
            m = self._statisch(
                "leiter", f"Leiter {d:g} m, attSet {attset:g}", d,
                lambda g: aw.rcs_fuer_attset(g["rcs_max_dbsm"], attset),
                regeln.STUFENDAUER_S, attset=attset,
            )
            if m is None:
                return None
            e = aw.werte_statisch(m["punkte"], d, self.ersatzwert_m)
            zeile = dict(_ohne_punkte(m, e), attset=attset)
            stufen.append(zeile)
            with self._lock:
                self._zustand["leiter"] = copy.deepcopy(stufen)
            return zeile

        geiststufe = None
        for attset in regeln.LEITER_STUFEN:
            zeile = stufe(attset)
            if zeile is not None and zeile["geist"]:
                geiststufe = attset
                break
        if geiststufe is not None:
            halbe = geiststufe + regeln.LEITER_HALBE_STUFE
            if halbe <= regeln.MAX_ATTSET:
                stufe(halbe)
        leiter = aw.leiter_auswerten(stufen)
        a_min, a_max = leiter["a_min"], leiter["a_max"]
        self._schritt("leiter", "ok",
                      f"a_min {_fmt(a_min, 1)}, a_max {_fmt(a_max, 1)}")

        # ---------- 4 Prüfpegel ----------
        self._schritt("pruefpegel", "laeuft")
        pegel = aw.pruefpegel(a_min, a_max)
        a_p = pegel["a_p"]
        kennwerte = {"a_min": a_min, "a_max": a_max, "a_p": a_p,
                     "geiststufe": leiter["geiststufe"]}
        self._setze(kennwerte=dict(kennwerte))
        if a_max is None:
            self._ungueltig(
                "pruefpegel",
                "Ziel bei 10 m in keiner Stufe erkannt (kein Fenster). "
                "Ausrichtung prüfen.",
            )
        if not pegel["gueltig"]:
            self._ungueltig(
                "pruefpegel",
                f"a_P {_fmt(a_p, 1)} ≥ a_max {_fmt(a_max, 1)}: kein Fenster",
            )
        grenzen = c.prepare_static_measurement(d)["rcs_limits"]
        sigma_p = aw.rcs_fuer_attset(grenzen["rcs_max_dbsm"], a_p)
        d_end = aw.enddistanz_m(a_p)
        kennwerte.update(sigma_p_dbsm=sigma_p, rcs_max_10m_dbsm=grenzen["rcs_max_dbsm"],
                         d_end_m=d_end)
        self._setze(kennwerte=dict(kennwerte))
        text = f"a_P {_fmt(a_p, 1)}, σ_P {_fmt(sigma_p)} dBsm"
        if d_end is not None and d_end < regeln.DYNAMISCH_ENDDISTANZ_M:
            text += f", Enddistanz auf {d_end:g} m verkürzt"
        self._schritt("pruefpegel", "ok", text)

        # ---------- 5 Statisch ----------
        self._schritt("statisch", "laeuft")
        self._statisch_pruefen(sigma_p)

        # ---------- 6 Dynamisch ----------
        self._schritt("dynamisch", "laeuft")
        self._dynamisch_pruefen(sigma_p, d_end)

        # ---------- 7 Kontrolle ----------
        self._schritt("kontrolle", "laeuft")
        m = self._statisch(
            "kontrolle", f"Kontrolle {d:g} m, attSet {a_p:g}", d,
            lambda g: sigma_p, regeln.STUFENDAUER_S, attset=a_p,
        )
        if m is None:
            raise RuntimeError("σ_P bei 10 m liegt außerhalb der RadEsT-Grenzen")
        e = aw.werte_statisch(m["punkte"], d, self.ersatzwert_m)
        self._setze(kontrolle=_ohne_punkte(m, e))
        if e["geist"] or not e["korrekt"]:
            grund = (
                f"Geist ({e['n_geist']} Punkte)" if e["geist"]
                else f"10 m nicht korrekt gemeldet (Median {_fmt(e['median_m'])} m)"
            )
            self._ungueltig("kontrolle", f"Kontrolle bei a_P: {grund}")
        self._schritt("kontrolle", "ok",
                      f"sauber, Median {_fmt(e['median_m'])} m")

    # ==================================================
    # SCHRITTE MIT WIEDERHOLUNG
    # ==================================================

    def _precheck_vergleichen(self):
        c = self.controller
        self._schritt("precheck", "laeuft")
        abweichungen = aw.precheck_vergleichen(c.get_precheck_result(), self.datenblatt)
        with self._lock:
            self._zustand["precheck"].append(
                {"versuch": 1, "werte": c.get_precheck_result(), "abweichungen": abweichungen}
            )
        if abweichungen:
            self._schritt("precheck", "wartet", "; ".join(abweichungen))
            self._warten("precheck")
            self._schritt("precheck", "laeuft", "Precheck wird wiederholt")
            self._setze(aktuell="Precheck wird wiederholt")
            with self._lock:
                self._zustand["wiederholungen"] += 1
            c.run_precheck(self.datenblatt.get("airgap_m"))
            abweichungen = aw.precheck_vergleichen(c.get_precheck_result(), self.datenblatt)
            with self._lock:
                self._zustand["precheck"].append(
                    {"versuch": 2, "werte": c.get_precheck_result(),
                     "abweichungen": abweichungen}
                )
        if abweichungen:
            for text in abweichungen:
                self._befund(aw.NICHT_BESTANDEN, "precheck", text)
            self._schritt("precheck", "nicht_bestanden", "; ".join(abweichungen))
        else:
            self._schritt("precheck", "ok", "wie Referenz")

    def _statisch_pruefen(self, sigma_p):
        pruefung = self.art == PRUEFUNG
        smin = self.datenblatt.get("static_min_m")
        smax = self.datenblatt.get("static_max_m")
        status = "ok"
        for d in regeln.STATISCHE_DISTANZEN_M:
            bewertet = (
                pruefung and smin is not None and smax is not None
                and smin - 1e-9 <= d <= smax + 1e-9
            )
            versuche = 2 if bewertet else 1
            for versuch in range(1, versuche + 1):
                m = self._statisch(
                    "statisch", f"Statisch {d:g} m" + (" (Wiederholung)" if versuch > 1 else ""),
                    d, lambda g: sigma_p, regeln.STATISCH_DAUER_S,
                    versuch=versuch, bewertet=bewertet,
                )
                if m is None:
                    zeile = {"distanz_m": d, "versuch": versuch, "bewertet": bewertet,
                             "ergebnis": "nicht_pruefbar"}
                    self._statisch_zeile(zeile)
                    self._befund("hinweis", "statisch",
                                 f"{d:g} m nicht prüfbar (σ_P außerhalb des RadEsT-Bereichs)")
                    break
                e = aw.werte_statisch(m["punkte"], d, self.ersatzwert_m)
                zeile = dict(_ohne_punkte(m, e), versuch=versuch, bewertet=bewertet)
                if not bewertet:
                    zeile["ergebnis"] = "nicht_bewertet"
                    self._statisch_zeile(zeile)
                    if e["geist"]:
                        self._befund("hinweis", "statisch", f"{d:g} m: Geist (nicht bewertet)")
                    break
                if e["geist"]:
                    zeile["ergebnis"] = "geist"
                    self._statisch_zeile(zeile)
                    self._ungueltig("statisch", f"{d:g} m: Geisterziel ({e['n_geist']} Punkte)")
                if e["korrekt"]:
                    zeile["ergebnis"] = "korrekt"
                    self._statisch_zeile(zeile)
                    break
                zeile["ergebnis"] = "nicht_korrekt"
                self._statisch_zeile(zeile)
                if versuch == 1:
                    with self._lock:
                        self._zustand["wiederholungen"] += 1
                    continue
                status = "nicht_bestanden"
                self._befund(
                    aw.NICHT_BESTANDEN, "statisch",
                    f"{d:g} m nicht korrekt erkannt, auch nach Wiederholung "
                    f"(Median {_fmt(e['median_m'])} m)",
                )
        texte = []
        with self._lock:
            letzte = {}
            for z in self._zustand["statisch"]:
                letzte[z["distanz_m"]] = z
        for d, z in letzte.items():
            texte.append(f"{d:g} m {_STATISCH_KURZ.get(z['ergebnis'], z['ergebnis'])}")
        self._schritt("statisch", status, ", ".join(texte))

    def _statisch_zeile(self, zeile):
        with self._lock:
            self._zustand["statisch"].append(zeile)

    def _dynamisch_pruefen(self, sigma_p, d_end):
        pruefung = self.art == PRUEFUNG
        d = regeln.PRUEFDISTANZ_M
        if d_end is None:
            text = "nicht prüfbar (Dämpfungsbereich des RadEsT reicht nicht)"
            if pruefung:
                # ohne dynamische Fahrt ist die Prüfung unvollständig
                self._ungueltig("dynamisch", text)
            self._befund("hinweis", "dynamisch", text)
            self._schritt("dynamisch", "hinweis", text)
            return
        richtungen = ["weg", "hin"]
        if pruefung and self.datenblatt.get("directions") == "weg":
            richtungen = ["weg"]
        d_max = self.datenblatt.get("d_max_m")
        status, texte = "ok", []
        for richtung in richtungen:
            start, ende = (d, d_end) if richtung == "weg" else (d_end, d)
            versuche = 2 if pruefung else 1
            for versuch in range(1, versuche + 1):
                label = (f"Dynamisch {RICHTUNG_TEXT[richtung]} {start:g} → {ende:g} m"
                         + (" (Wiederholung)" if versuch > 1 else ""))
                fahrt = self._fahrt(label, start, ende, sigma_p,
                                    richtung=richtung, versuch=versuch)
                if fahrt is None:
                    text = f"{RICHTUNG_TEXT[richtung]}: σ_P außerhalb des Szenariobereichs"
                    if pruefung:
                        # Grenzen verschoben (EIRP-Drift): Fahrt fehlt, Prüfung unvollständig
                        self._ungueltig("dynamisch", text)
                    self._befund("hinweis", "dynamisch", text)
                    texte.append(text)
                    break
                e = aw.werte_dynamisch(
                    fahrt["punkte"], start, ende, fahrt["dauer_s"], d_max,
                    self.ersatzwert_m,
                )
                eintrag = dict(e, richtung=richtung, versuch=versuch,
                               rcs_dbsm=fahrt["rcs_dbsm"],
                               temperatur_c=fahrt["temperatur_c"],
                               label=label, entscheidung=None)
                with self._lock:
                    self._zustand["dynamisch"].append(eintrag)
                    index = len(self._zustand["dynamisch"]) - 1
                if not pruefung:
                    texte.append(f"{RICHTUNG_TEXT[richtung]} gemessen")
                    break
                self._schritt("dynamisch", "wartet", f"Sichtprüfung {label}")
                entscheidung = self._warten("sichtpruefung", eintrag)
                with self._lock:
                    self._zustand["dynamisch"][index]["entscheidung"] = entscheidung
                self._schritt("dynamisch", "laeuft", "")
                if entscheidung == "verfolgt":
                    texte.append(f"{RICHTUNG_TEXT[richtung]} verfolgt")
                    break
                if entscheidung == "geist":
                    self._ungueltig("dynamisch",
                                    f"{RICHTUNG_TEXT[richtung]}: Geisterziel (Sichtprüfung)")
                if versuch == 1:
                    with self._lock:
                        self._zustand["wiederholungen"] += 1
                    continue
                status = "nicht_bestanden"
                text = f"{RICHTUNG_TEXT[richtung]} nicht verfolgt, auch nach Wiederholung"
                self._befund(aw.NICHT_BESTANDEN, "dynamisch", text)
                texte.append(text)
        self._schritt("dynamisch", status, ", ".join(texte))

    # ==================================================
    # REFERENZWERTE UND PROTOKOLL
    # ==================================================

    def _referenzwerte(self):
        """Werte, die "Als Referenz übernehmen" ins Datenblatt schreibt:
        genau die gemessenen Werte, keine Bereiche."""
        z = self._zustand
        c = self.controller
        k = z["kennwerte"]
        if k.get("a_p") is None:
            return None
        leiter_temp = next(
            (s.get("temperatur_c") for s in z["leiter"] if s.get("temperatur_c") is not None),
            None,
        )
        precheck = c.get_precheck_result()
        return {
            "polarization": aw.polarisation_kurz(precheck.get("polarization")),
            "a_min": k.get("a_min"),
            "a_max": k.get("a_max"),
            "a_p": k.get("a_p"),
            "radest_temperature_c": leiter_temp,
            "eirp_ref_dbm": aw.zahl(precheck.get("power")),
            "source": None,   # wird beim Übernehmen gesetzt
        }

    def protokoll(self):
        z = self.status()
        z.pop("live", None)
        z.pop("sichtpruefung", None)
        return z

    def _speichern(self):
        c = self.controller
        if getattr(c, "test_run", None) is None:
            return
        try:
            c.test_run.set_pruefablauf(self.protokoll())
        except Exception:
            pass


_STATISCH_KURZ = {
    "korrekt": "korrekt",
    "nicht_korrekt": "nicht korrekt",
    "geist": "Geist",
    "nicht_bewertet": "nicht bewertet",
    "nicht_pruefbar": "nicht prüfbar",
}


def _fahrzeugdistanz(messung):
    return aw.zahl(
        ((messung.get("vehicle") or {}).get("distance") or {}).get("value")
    )


def _ohne_punkte(messung, ergebnis):
    """Messung + Auswertung ohne die Rohpunkte (die stehen in der CSV)."""
    zeile = {k: v for k, v in messung.items() if k != "punkte"}
    zeile.update(ergebnis)
    return zeile
