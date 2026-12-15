import threading
import unittest
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web import system_power


class SystemPowerTest(unittest.TestCase):

    def client(self, busy=None):
        self.getrennt = []
        app = FastAPI()
        app.include_router(system_power.make_system_power_router(
            threading.RLock(), lambda: busy, lambda: self.getrennt.append(True)))
        return TestClient(app)

    def test_shutdown_trennt_und_faehrt_herunter(self):
        with mock.patch.object(system_power.subprocess, "run") as run:
            antwort = self.client().post("/api/system/shutdown")
        self.assertEqual(antwort.status_code, 200)
        self.assertEqual(self.getrennt, [True])
        self.assertEqual(run.call_args[0][0], ["sudo", "-n", "systemctl", "poweroff", "--no-block"])

    def test_gesperrt_waehrend_messung(self):
        with mock.patch.object(system_power.subprocess, "run") as run:
            antwort = self.client(busy="Es läuft noch eine Messung.").post("/api/system/shutdown")
        self.assertEqual(antwort.status_code, 409)
        self.assertEqual(self.getrennt, [])
        run.assert_not_called()

    def test_fehler_von_sudo_wird_gemeldet(self):
        fehler = system_power.subprocess.CalledProcessError(1, "sudo", stderr="a password is required")
        with mock.patch.object(system_power.subprocess, "run", side_effect=fehler):
            antwort = self.client().post("/api/system/shutdown")
        self.assertEqual(antwort.status_code, 500)
        self.assertIn("password", antwort.json()["detail"])


if __name__ == "__main__":
    unittest.main()
