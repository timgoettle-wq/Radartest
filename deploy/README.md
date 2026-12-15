# Pi ohne Terminal betreiben

Einmalig auf dem Pi im Repo-Ordner ausführen (vorher eine von Hand gestartete
Weboberfläche mit Strg+C beenden):

```
git pull
sudo ./deploy/install_pi.sh
```

Danach gilt:

- Die Weboberfläche startet automatisch, sobald der Pi Strom hat, und nach
  einem Absturz neu. Adresse: **http://radartester.local** (im Hotspot
  „Radartester“ und am Desktop-PC), am Desktop-PC auch http://192.168.50.2.
- Der PCAN-USB-Adapter kann jederzeit eingesteckt werden. Die Bitrate setzt
  die Software beim „Verbinden“ je Fahrzeug aus der Datenbank, die
  CAN-/ISO-TP-Module werden beim Booten geladen.
- Oben rechts gibt es den Knopf „Pi herunterfahren“. Strom erst trennen,
  wenn die grüne LED nicht mehr blinkt.
- Der Pi heißt danach `radartester`. SSH also mit `ssh a64411@radartester.local`
  (oder wie bisher über die IP).

Das Skript schreibt:

| Datei | Zweck |
| --- | --- |
| `/etc/systemd/system/radartest.service` | Webserver als Dienst (Port 80) |
| `/etc/modules-load.d/radartest-can.conf` | `can`, `can_raw`, `can_isotp` beim Booten |
| `/etc/sudoers.d/radartest` | sudo ohne Passwort nur für `ip link set`, `date -u -s` und `systemctl poweroff` |

Optionen: `--hostname NAME`, `--port PORT`, `--dry-run` (zeigt nur an, was
geschrieben würde).

## Befehle

```
sudo systemctl restart radartest   # neu starten, z. B. nach git pull
sudo systemctl stop radartest      # anhalten (z. B. um von Hand zu starten)
sudo systemctl start radartest     # wieder starten
sudo systemctl disable radartest   # nicht mehr automatisch starten
systemctl status radartest         # läuft er?
journalctl -u radartest -f         # Ausgaben und Fehler live
```

Nach einem Software-Update: `git pull` und `sudo systemctl restart radartest`.

Rückgängig machen:

```
sudo systemctl disable --now radartest
sudo rm /etc/systemd/system/radartest.service /etc/modules-load.d/radartest-can.conf /etc/sudoers.d/radartest
sudo systemctl daemon-reload
```
