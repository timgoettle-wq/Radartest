import tempfile
import time
import unittest
from unittest import mock

from pruefablauf import auswertung as aw
from pruefablauf import regeln
from pruefablauf.ablauf import PRUEFUNG, REFERENZ, Pruefablauf
from tests.fake_pruefstand import FakeController


MACH_E = {
    "vehicle_id": 2, "airgap_m": 0.54, "static_min_m": 10.0, "static_max_m": 100.0, "directions": "weg_hin",
    "d_max_m": 100.0, "no_target_value_m": 200.0, "polarization": "V",
    "band_min_ghz": 76.0, "band_max_ghz": 81.0, "eirp_ref_dbm": 28.0,
}
E_KLASSE = dict(MACH_E, vehicle_id=1, static_max_m=10.0, directions="weg", d_max_m=50.0,
                no_target_value_m=0.0, polarization="V")


class AuswertungTest(unittest.TestCase):

    def test_statisch_korrekt_mit_ersatzwert_und_anfang(self):
        punkte = [(0.2, None), (0.4, 200.0)] + [(1.0 + i * 0.2, 10.0) for i in range(20)]
        e = aw.werte_statisch(punkte, 10.0, 200.0)
        self.assertTrue(e["korrekt"])
        self.assertFalse(e["geist"])
        self.assertEqual(e["n_punkte"], 20)

    def test_statisch_ein_geisterpunkt_reicht(self):
        punkte = [(1.0 + i * 0.2, 10.0) for i in range(19)] + [(5.0, 5.0)]
        e = aw.werte_statisch(punkte, 10.0, 200.0)
        self.assertTrue(e["geist"])
        self.assertTrue(e["korrekt"])

    def test_statisch_toleranz_1m_plus_1prozent(self):
        punkte = [(1.0 + i * 0.2, 101.9) for i in range(10)]
        self.assertTrue(aw.werte_statisch(punkte, 100.0, 200.0)["korrekt"])
        punkte = [(1.0 + i * 0.2, 102.1) for i in range(10)]
        self.assertFalse(aw.werte_statisch(punkte, 100.0, 200.0)["korrekt"])

    def test_statisch_zu_wenig_gueltige_punkte(self):
        punkte = [(1.0 + i * 0.2, 10.0 if i < 4 else 0.0) for i in range(10)]
        self.assertFalse(aw.werte_statisch(punkte, 10.0, 0.0)["korrekt"])

    def test_eigenerkennung_nicht_als_geist(self):
        punkte = [(1.0 + i * 0.2, 0.6) for i in range(10)]
        e = aw.werte_statisch(punkte, 10.0, 0.0)
        self.assertTrue(e["eigenerkennung"])
        self.assertFalse(e["geist"])
        # Ersatzwert 0 m ist keine Eigenerkennung
        e = aw.werte_statisch([(1.0 + i * 0.2, 0.0) for i in range(10)], 10.0, 0.0)
        self.assertFalse(e["eigenerkennung"])

    def test_leiter(self):
        def s(a, geist=False, korrekt=True):
            return {"attset": a, "geist": geist, "korrekt": korrekt}
        stufen = [s(14, korrekt=False), s(13, korrekt=False), s(12, korrekt=False),
                  s(11, korrekt=False), s(10), s(9), s(3), s(2, geist=True), s(2.5)]
        self.assertEqual(aw.leiter_auswerten(stufen),
                         {"a_min": 2.5, "a_max": 10, "geiststufe": 2})
        stufen[-1] = s(2.5, geist=True)
        self.assertEqual(aw.leiter_auswerten(stufen)["a_min"], 3.0)
        # ohne Geist bis 0
        self.assertEqual(aw.leiter_auswerten([s(5), s(0)])["a_min"], 0.0)
        # nichts erkannt
        self.assertIsNone(aw.leiter_auswerten([s(5, korrekt=False)])["a_max"])

    def test_pruefpegel_und_enddistanz(self):
        self.assertEqual(aw.pruefpegel(2.0, 10.0), {"a_p": 3.0, "gueltig": True})
        self.assertFalse(aw.pruefpegel(4.0, 5.0)["gueltig"])
        self.assertFalse(aw.pruefpegel(0.0, None)["gueltig"])
        self.assertEqual(aw.enddistanz_m(3.0), 100.0)
        self.assertEqual(aw.enddistanz_m(4.75), 100.0)
        self.assertEqual(aw.enddistanz_m(5.0), 94.0)
        self.assertEqual(aw.rcs_fuer_attset(50.0, 3.0), 37.9)

    def test_rcs_klemmen(self):
        grenzen = {"rcs_min_dbsm": 0.0, "rcs_max_dbsm": 50.0}
        self.assertEqual(aw.rcs_einstellbar(20.0, grenzen), 20.0)
        self.assertEqual(aw.rcs_einstellbar(50.2, grenzen), 49.99)
        self.assertIsNone(aw.rcs_einstellbar(-1.0, grenzen))

    def test_dynamisch_zeitversatz_und_luecke(self):
        dauer = 90 / (20 / 3.6)
        punkte = []
        for i in range(-25, int(dauer / 0.2) + 25):
            s = i * 0.2
            soll = aw.soll_dynamisch(s - 0.4, 10, 100, dauer)
            ist = None if 5.0 <= s < 6.6 else round(soll)
            phase = "pre_hold" if s < 0 else "moving" if s < dauer else "post_hold"
            punkte.append({"s": s, "phase": phase, "ist": ist})
        e = aw.werte_dynamisch(punkte, 10, 100, dauer, 100, 200.0)
        self.assertAlmostEqual(e["zeitversatz_s"], 0.4, delta=0.1)
        self.assertAlmostEqual(e["laengste_luecke_s"], 1.8, delta=0.25)
        self.assertGreater(e["anteil_im_band"], 0.85)
        self.assertGreater(e["verfolgt_bis_m"], 95)

    def test_precheck_vergleich(self):
        ok = {"polarization": "8,77.00", "frequency_range": [76.1, 76.9], "power": 26.0}
        self.assertEqual(aw.precheck_vergleichen(ok, MACH_E), [])
        schlecht = {"polarization": "5,77.00", "frequency_range": "75.5,76.9", "power": 24.9}
        self.assertEqual(len(aw.precheck_vergleichen(schlecht, MACH_E)), 3)

    def test_gesamtergebnis(self):
        self.assertEqual(aw.gesamtergebnis([]), aw.BESTANDEN)
        self.assertEqual(aw.gesamtergebnis([{"art": "hinweis"}]), aw.BESTANDEN)
        self.assertEqual(aw.gesamtergebnis([{"art": aw.NICHT_BESTANDEN}, {"art": aw.UNGUELTIG}]),
                         aw.UNGUELTIG)


SCHNELL = {
    "STUFENDAUER_S": 0.15, "STATISCH_DAUER_S": 0.15, "IGNORIERTE_ANFANGSZEIT_S": 0.0,
    "DYNAMISCH_VORHALT_S": 1.0, "DYNAMISCH_NACHHALT_S": 1.0,
}


class AblaufTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [mock.patch.object(regeln, k, v) for k, v in SCHNELL.items()]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def laufen(self, controller, art, datenblatt, antworten=()):
        ablauf = Pruefablauf(controller, art, datenblatt)
        ablauf.start()
        antworten = list(antworten)
        ende = time.monotonic() + 60
        ausrichten_seit = None
        while ablauf.laeuft() and time.monotonic() < ende:
            z = ablauf.status()
            if z["warten_auf"] == "sichtpruefung":
                ablauf.antworten("sichtpruefung", antworten.pop(0) if antworten else "verfolgt")
            elif z["warten_auf"] == "precheck":
                ablauf.antworten("precheck")
            elif z["warten_auf"] == "ausrichtung":
                # der Prüfer bestätigt, sobald die 10 m stabil gemeldet werden
                # (oder nach einer Weile trotzdem, z. B. wenn es kein Fenster gibt)
                ausrichten_seit = ausrichten_seit or time.monotonic()
                if (z["ausrichtung"] or {}).get("korrekt") or time.monotonic() - ausrichten_seit > 3:
                    ablauf.antworten("ausrichtung")
            time.sleep(0.02)
        self.assertFalse(ablauf.laeuft())
        return ablauf.status()

    def test_mach_e_bestanden(self):
        c = FakeController(self.tmp.name)
        z = self.laufen(c, PRUEFUNG, MACH_E)
        self.assertEqual(z["zustand"], "fertig", z["fehler"])
        self.assertEqual(z["ergebnis"], "bestanden", z["befunde"])
        self.assertEqual(z["kennwerte"]["a_min"], 2.5)      # Geist bei 2, 2,5 sauber
        self.assertEqual(z["kennwerte"]["a_max"], 10.0)
        self.assertEqual(z["kennwerte"]["a_p"], 3.5)
        self.assertEqual(z["kennwerte"]["d_end_m"], 100.0)
        attsets = [s["attset"] for s in z["leiter"]]
        self.assertEqual(attsets, [14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 2.5])
        self.assertEqual([s["distanz_m"] for s in z["statisch"]], [10, 25, 50, 100])
        self.assertTrue(all(s["ergebnis"] == "korrekt" for s in z["statisch"]))
        self.assertEqual([d["richtung"] for d in z["dynamisch"]], ["weg", "hin"])
        self.assertAlmostEqual(z["dynamisch"][0]["zeitversatz_s"], 0.3, delta=0.26)
        self.assertEqual(c.test_run.data["pruefablauf"]["ergebnis"], "bestanden")

    def test_e_klasse_ohne_geist_nur_weg(self):
        c = FakeController(self.tmp.name, vehicle_id=1, a_geist=-5, a_erkennung=5.0,
                           ersatzwert=0.0, reichweite_m=60)
        z = self.laufen(c, PRUEFUNG, E_KLASSE)
        self.assertEqual(z["ergebnis"], "bestanden", z["befunde"])
        self.assertEqual(z["kennwerte"]["a_min"], 0.0)
        self.assertEqual(z["kennwerte"]["a_p"], 1.0)
        self.assertEqual([s["ergebnis"] for s in z["statisch"]],
                         ["korrekt", "nicht_bewertet", "nicht_bewertet", "nicht_bewertet"])
        self.assertEqual([d["richtung"] for d in z["dynamisch"]], ["weg"])

    def test_kalter_radest_ungueltig(self):
        c = FakeController(self.tmp.name, temperatur=27.0)
        z = self.laufen(c, PRUEFUNG, MACH_E)
        self.assertEqual(z["ergebnis"], "ungueltig")
        self.assertEqual(c.statische_messungen, [])

    def test_ausrichten_bis_bestaetigt(self):
        # die ersten 40 Messpunkte falsch ausgerichtet, danach 10 m
        c = FakeController(self.tmp.name, eigenerkennung=40)
        z = self.laufen(c, PRUEFUNG, MACH_E)
        self.assertEqual(z["ergebnis"], "bestanden", z["befunde"])
        e = z["eigenerkennung"]
        self.assertTrue(e["korrekt"])
        self.assertEqual(e["n_eigenerkennung"], 0)
        self.assertGreaterEqual(e["dauer_s"], 1.0)

    def test_ausrichten_wartet_auf_pruefer(self):
        c = FakeController(self.tmp.name)
        ablauf = Pruefablauf(c, PRUEFUNG, MACH_E)
        ablauf.start()
        ende = time.monotonic() + 10
        while time.monotonic() < ende and not (ablauf.status()["ausrichtung"] or {}).get("korrekt"):
            time.sleep(0.05)
        time.sleep(1.0)
        z = ablauf.status()
        # korrekt, aber ohne Bestätigung geht es nicht weiter
        self.assertEqual(z["warten_auf"], "ausrichtung")
        self.assertEqual(z["leiter"], [])
        ablauf.abbrechen()
        ablauf.join(10)
        z = ablauf.status()
        self.assertEqual(z["zustand"], "abgebrochen")
        schritt = next(s for s in z["schritte"] if s["id"] == "eigenerkennung")
        self.assertNotEqual(schritt["status"], "ok")

    def test_kein_fenster_ungueltig(self):
        c = FakeController(self.tmp.name, a_geist=9.6, a_erkennung=10.0)
        z = self.laufen(c, PRUEFUNG, MACH_E)
        self.assertEqual(z["ergebnis"], "ungueltig")
        self.assertEqual(z["befunde"][-1]["schritt"], "pruefpegel")

    def test_geist_statisch_ungueltig(self):
        c = FakeController(self.tmp.name, geist_statisch_bei=50.0)
        z = self.laufen(c, PRUEFUNG, MACH_E)
        self.assertEqual(z["ergebnis"], "ungueltig")
        self.assertEqual(z["befunde"][-1]["schritt"], "statisch")
        self.assertEqual(z["dynamisch"], [])

    def test_precheck_abweichung_nach_wiederholung_nicht_bestanden(self):
        schlecht = {"polarization": "8,77.00", "frequency_range": [76.0, 77.0], "power": 20.0}
        c = FakeController(self.tmp.name, precheck=schlecht, precheck_wiederholt=schlecht)
        z = self.laufen(c, PRUEFUNG, MACH_E)
        self.assertEqual(c.precheck_runs, 1)
        # Wiederholung mit dem Airgap aus dem Referenzdatenblatt
        self.assertEqual(c.precheck_airgaps, [0.54])
        self.assertEqual(z["ergebnis"], "nicht_bestanden")
        # läuft trotzdem bis zum Ende
        self.assertIsNotNone(z["kontrolle"])

    def test_precheck_nach_wiederholung_ok(self):
        schlecht = {"polarization": "5,77.00", "frequency_range": [76.0, 77.0], "power": 28.0}
        gut = {"polarization": "8,77.00", "frequency_range": [76.0, 77.0], "power": 28.0}
        c = FakeController(self.tmp.name, precheck=schlecht, precheck_wiederholt=gut)
        z = self.laufen(c, PRUEFUNG, MACH_E)
        self.assertEqual(z["ergebnis"], "bestanden", z["befunde"])
        self.assertEqual(z["wiederholungen"], 1)

    def test_dynamisch_nicht_verfolgt_wird_einmal_wiederholt(self):
        c = FakeController(self.tmp.name)
        z = self.laufen(c, PRUEFUNG, MACH_E, ["nicht_verfolgt", "nicht_verfolgt", "verfolgt"])
        self.assertEqual(z["ergebnis"], "nicht_bestanden")
        self.assertEqual([(d["richtung"], d["versuch"]) for d in z["dynamisch"]],
                         [("weg", 1), ("weg", 2), ("hin", 1)])

    def test_dynamisch_geist_ungueltig(self):
        c = FakeController(self.tmp.name)
        z = self.laufen(c, PRUEFUNG, MACH_E, ["geist"])
        self.assertEqual(z["ergebnis"], "ungueltig")
        self.assertIsNone(z["kontrolle"])

    def test_dynamisch_nicht_einstellbar_ungueltig(self):
        c = FakeController(self.tmp.name)
        vorbereiten = c.prepare_dynamic_measurement

        def ohne_bereich(*args, **kwargs):
            vorbereiten(*args, **kwargs)
            c.dynamic_rcs_limits = {"eirp_dbm": 28.0, "rcs_min_dbsm": 80.0, "rcs_max_dbsm": 90.0}

        c.prepare_dynamic_measurement = ohne_bereich
        z = self.laufen(c, PRUEFUNG, MACH_E)
        self.assertEqual(z["ergebnis"], "ungueltig")
        self.assertEqual(z["befunde"][-1]["schritt"], "dynamisch")
        self.assertEqual(c.fahrten, [])

    def test_referenzmessung(self):
        c = FakeController(self.tmp.name)
        z = self.laufen(c, REFERENZ, {"no_target_value_m": 200.0})
        self.assertEqual(z["ergebnis"], "referenz", z)
        self.assertEqual(z["referenzwerte"]["a_min"], 2.5)
        self.assertEqual(z["referenzwerte"]["a_max"], 10.0)
        self.assertEqual(z["referenzwerte"]["a_p"], 3.5)
        self.assertEqual(z["referenzwerte"]["polarization"], "V")
        self.assertEqual(z["referenzwerte"]["eirp_ref_dbm"], 28.0)
        self.assertEqual(z["referenzwerte"]["radest_temperature_c"], 34.0)
        self.assertEqual([d["richtung"] for d in z["dynamisch"]], ["weg", "hin"])
        self.assertTrue(all(s["ergebnis"] == "nicht_bewertet" for s in z["statisch"]))

    def test_abbrechen(self):
        c = FakeController(self.tmp.name)
        ablauf = Pruefablauf(c, PRUEFUNG, MACH_E)
        ablauf.start()
        time.sleep(0.5)
        ablauf.abbrechen()
        ablauf.join(10)
        self.assertEqual(ablauf.status()["zustand"], "abgebrochen")
        self.assertFalse(c.is_measurement_running())


if __name__ == "__main__":
    unittest.main()


class AirgapDatenblattTest(unittest.TestCase):
    """Airgap je Fahrzeugtyp im Referenzdatenblatt."""

    def test_voraussetzungen(self):
        from web.pruefablauf_api import voraussetzungen
        self.assertEqual(voraussetzungen(REFERENZ, {"no_target_value_m": 200.0}), ["Airgap"])
        self.assertEqual(voraussetzungen(REFERENZ, {"no_target_value_m": 200.0, "airgap_m": 0.54}), [])
        self.assertIn("Airgap", voraussetzungen(PRUEFUNG, dict(MACH_E, airgap_m=None)))
        self.assertEqual(voraussetzungen(PRUEFUNG, MACH_E), [])

    def test_alte_datenbank_bekommt_spalte_und_validierung(self):
        import sqlite3
        from contextlib import closing
        from pathlib import Path
        import database.database as database
        from web.database_api import validate_reference_datasheet
        with tempfile.TemporaryDirectory() as tmp:
            pfad = Path(tmp) / "alt.db"
            with closing(sqlite3.connect(pfad)) as alt:
                alt.execute("CREATE TABLE vehicles (id INTEGER PRIMARY KEY, manufacturer TEXT, model TEXT)")
                alt.execute("CREATE TABLE reference_datasheets (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                            "vehicle_id INTEGER NOT NULL UNIQUE, d_max_m REAL)")
                alt.execute("INSERT INTO vehicles VALUES (1, 'Ford', 'Mach-E')")
                alt.execute("INSERT INTO reference_datasheets (vehicle_id, d_max_m) VALUES (1, 100)")
                alt.commit()
            with mock.patch.object(database, "DB_PATH", pfad):
                with closing(database.get_connection()) as neu:
                    spalten = {r[1] for r in neu.execute("PRAGMA table_info(reference_datasheets)")}
                    neu.execute("UPDATE reference_datasheets SET airgap_m = 0.54 WHERE vehicle_id = 1")
                    neu.commit()
                self.assertIn("airgap_m", spalten)
                self.assertEqual(database.get_reference_datasheet(1)["airgap_m"], 0.54)
        werte = {"airgap_m": "0,545"}
        validate_reference_datasheet(werte)
        self.assertEqual(werte["airgap_m"], 0.55)
        with self.assertRaises(ValueError):
            validate_reference_datasheet({"airgap_m": 0.0})


class AirgapStartTest(unittest.TestCase):
    """Der Ablauf startet nur, wenn der Precheck mit dem Airgap des Datenblatts lief."""

    def setUp(self):
        import threading
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from web import pruefablauf_api
        self.tmp = tempfile.TemporaryDirectory()
        self.controller = FakeController(self.tmp.name, vehicle_id=2)
        self.controller.is_measurement_running = lambda: False
        app = FastAPI()
        app.include_router(pruefablauf_api.make_pruefablauf_router(
            threading.RLock(), lambda: self.controller, lambda: None))
        self.client = TestClient(app)
        patcher = mock.patch.object(pruefablauf_api, "get_reference_datasheet",
                                    return_value=dict(MACH_E))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(pruefablauf_api.beenden)

    def test_anderer_airgap_wird_abgelehnt(self):
        self.controller.airgap_m = 0.6
        antwort = self.client.post("/api/pruefablauf/start", params={"art": REFERENZ})
        self.assertEqual(antwort.status_code, 400)
        self.assertIn("0,54 m", antwort.json()["detail"])

    def test_gleicher_airgap_startet(self):
        self.controller.airgap_m = 0.54
        antwort = self.client.post("/api/pruefablauf/start", params={"art": REFERENZ})
        self.assertEqual(antwort.status_code, 200, antwort.text)
        self.client.post("/api/pruefablauf/abbrechen")
