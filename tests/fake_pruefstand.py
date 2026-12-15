"""Simulierter RadEsT + Fahrzeug für die Tests des Prüfablaufs.

Sensormodell (vereinfacht, angelehnt an Mach-E/E-Klasse):
- attSet = (RCS_max(d) - RCS) / 4, RCS_max(d) = 50 dBsm + 40 lg(d / 10 m)
- Geist (1/2), wenn attSet < Geisterschwelle(d) = a_geist + 4,7 lg(d / 10 m)
- kein Ziel (Ersatzwert), wenn attSet > a_erkennung + 10 lg(d / 10 m)
"""
import math

from test_run import TestRun


class FakeController:

    def __init__(self, tmp, vehicle_id=2, a_geist=2.5, a_erkennung=10.0,
                 ersatzwert=200.0, temperatur=34.0, eigenerkennung=False,
                 reichweite_m=None, verzug_s=0.3, schritt_s=0.5, precheck=None,
                 precheck_wiederholt=None, geist_statisch_bei=None):
        self.vehicle_id = vehicle_id
        self.a_geist = a_geist
        self.a_erkennung = a_erkennung
        self.ersatzwert = ersatzwert
        self.temperatur = temperatur
        self.eigenerkennung = eigenerkennung
        self.reichweite_m = reichweite_m
        self.verzug_s = verzug_s
        self.schritt_s = schritt_s
        self.geist_statisch_bei = geist_statisch_bei
        self.test_run = TestRun(vehicle_id, {"id": vehicle_id}, base_directory=tmp)
        self.precheck_done = True
        self.precheck_skipped = False
        self.airgap_m = 0.54
        self.precheck_airgaps = []
        self.radest_temperature_c = None
        self._precheck = precheck or {
            "polarization": "8,77.00", "frequency_range": [76.0, 77.0], "power": 28.0,
            "airgap_m": 0.5,
        }
        self._precheck_wiederholt = precheck_wiederholt
        self.precheck_runs = 0
        self.static_rcs_setting = None
        self.dynamic_rcs_limits = None
        self.dynamic_duration_s = None
        self.dynamic_total_duration_s = None
        self.statische_messungen = []
        self.fahrten = []
        self._modus = None
        self._running = False
        self._seq = 0

    # ---------- Modell ----------

    @staticmethod
    def rcs_max(d):
        return 50.0 + 40 * math.log10(d / 10.0)

    def attset(self, d, rcs):
        return math.floor((self.rcs_max(d) - rcs) / 4 * 4 + 1e-9) / 4

    def antwort(self, d, attset):
        # True: immer unter 1 m; Zahl: so viele Messpunkte lang (falsch ausgerichtet)
        if self.eigenerkennung is True or (
                self.eigenerkennung and self._seq <= self.eigenerkennung):
            return 0.6
        if self.geist_statisch_bei is not None and abs(d - self.geist_statisch_bei) < 1e-6 \
                and self._modus == "static":
            return d / 2
        if attset < self.a_geist + 4.7 * math.log10(d / 10.0):
            return d / 2
        if attset > self.a_erkennung + 10 * math.log10(d / 10.0):
            return self.ersatzwert
        if self.reichweite_m is not None and d > self.reichweite_m:
            return self.ersatzwert
        return float(round(d))

    # ---------- Controller-Schnittstelle ----------

    def _read_radest_temperature(self):
        self.radest_temperature_c = self.temperatur

    def get_precheck_result(self):
        return dict(self._precheck, done=True, skipped=False)

    def run_precheck(self, airgap_m=None):
        self.precheck_runs += 1
        self.precheck_airgaps.append(airgap_m)
        if airgap_m is not None:
            self.airgap_m = airgap_m
        if self._precheck_wiederholt is not None:
            self._precheck = self._precheck_wiederholt
        return self.get_precheck_result()

    def _grenzen(self, d):
        return {"polarization": "V", "eirp_dbm": 28.0,
                "rcs_min_dbsm": round(self.rcs_max(d) - 60, 2),
                "rcs_max_dbsm": round(self.rcs_max(d), 2)}

    def prepare_static_measurement(self, d):
        self._d = d
        return {"rcs_limits": self._grenzen(d)}

    def start_static_measurement(self, d, rcs):
        self._modus = "static"
        self._rcs = rcs
        self._read_radest_temperature()
        a = self.attset(d, rcs)
        self.static_rcs_setting = {"values": {"attSet": a}}
        self.statische_messungen.append((d, rcs, a))
        return {"rcs_radest_setting": self.static_rcs_setting}

    def prepare_dynamic_measurement(self, start_distance_m, end_distance_m, velocity_kmh,
                                    rcs_constant_state, pre_hold_s, post_hold_s):
        self._start, self._ende = start_distance_m, end_distance_m
        self._pre, self._post = pre_hold_s, post_hold_s
        self.dynamic_duration_s = abs(end_distance_m - start_distance_m) / (velocity_kmh / 3.6)
        self.dynamic_total_duration_s = pre_hold_s + self.dynamic_duration_s + post_hold_s
        d_min = min(start_distance_m, end_distance_m)
        d_max = max(start_distance_m, end_distance_m)
        self.dynamic_rcs_limits = {"eirp_dbm": 28.0, "rcs_min_dbsm": round(self.rcs_max(d_max) - 60, 2),
                                   "rcs_max_dbsm": round(self.rcs_max(d_min), 2)}

    def start_dynamic_measurement(self, start_distance_m, end_distance_m, velocity_kmh,
                                  rcs_constant_state, rcs_dbsm):
        self._modus = "dynamic"
        self._rcs = rcs_dbsm
        self._read_radest_temperature()
        self.fahrten.append((start_distance_m, end_distance_m, rcs_dbsm))

    def start_logging(self):
        self.test_run.start_static_test(self._d if self._modus == "static" else None,
                                        None, self._rcs, "x.csv")
        return "x.csv"

    def stop_logging(self, status="finished", reason=None, error=None):
        self.test_run.finish_active_test(status=status, reason=reason)

    def start_measurement_loop(self, interval_s=0.2):
        self._running = True
        self._s = -self._pre if self._modus == "dynamic" else 0.0

    def trigger_dynamic_scenario(self):
        pass

    def stop_measurement_loop(self):
        self._running = False

    def is_measurement_running(self):
        return self._running

    def _soll(self, s):
        anteil = min(1.0, max(0.0, s / self.dynamic_duration_s))
        return self._start + (self._ende - self._start) * anteil

    def get_latest_measurement(self):
        if not self._running:
            return None
        self._seq += 1
        if self._modus == "static":
            d = self._d
            ist = self.antwort(d, self.attset(d, self._rcs))
            return {"sequence": self._seq, "vehicle": {"distance": {"value": ist}}}
        s = self._s
        self._s += self.schritt_s
        soll_verzoegert = self._soll(s - self.verzug_s)
        a = self.attset(soll_verzoegert, self._rcs)   # Modus 1: konstantes RCS
        ist = self.antwort(soll_verzoegert, a)
        if s < 0:
            phase = "pre_hold"
        elif s < self.dynamic_duration_s:
            phase = "moving"
        else:
            phase = "post_hold"
        done = s >= self.dynamic_duration_s + self._post
        if done:
            self._running = False
        return {"sequence": self._seq, "scenario_elapsed_s": s, "sequence_elapsed_s": s + self._pre,
                "phase": phase, "radest_distance": self._soll(s), "scenario_done": done,
                "vehicle": {"distance": {"value": ist}}}
