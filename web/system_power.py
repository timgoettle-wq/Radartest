"""Pi aus der Weboberfläche herunterfahren.

Damit niemand einfach den Strom zieht (SD-Karte). Während einer Messung oder
eines Prüfablaufs ist das gesperrt. Vorher wird das Testsystem getrennt, damit
der TestRun sauber abgeschlossen ist. Braucht ``sudo -n systemctl poweroff``
ohne Passwort (siehe deploy/install_pi.sh).
"""

import subprocess

from fastapi import APIRouter, HTTPException


def poweroff():
    # --no-block: kehrt sofort zurück, damit die Antwort noch beim Browser ankommt
    subprocess.run(
        ["sudo", "-n", "systemctl", "poweroff", "--no-block"],
        check=True,
        capture_output=True,
        text=True,
    )


def make_system_power_router(lock, busy, disconnect):
    """busy() liefert einen Grund (Text), wenn gerade nicht heruntergefahren
    werden darf, sonst None. disconnect() trennt das Testsystem."""
    router = APIRouter(prefix="/api/system", tags=["System"])

    @router.post("/shutdown")
    def shutdown():
        with lock:
            grund = busy()
            if grund:
                raise HTTPException(status_code=409, detail=grund)
            disconnect()
            try:
                poweroff()
            except (OSError, subprocess.CalledProcessError) as error:
                detail = (getattr(error, "stderr", None) or str(error)).strip()
                raise HTTPException(
                    status_code=500,
                    detail=f"Herunterfahren nicht möglich: {detail}",
                ) from error
        return {"shutdown": True}

    return router
