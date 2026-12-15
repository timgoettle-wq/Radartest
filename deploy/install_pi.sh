#!/usr/bin/env bash
# Richtet den Pi so ein, dass die Weboberfläche ohne Terminal läuft:
#   - Webserver als systemd-Dienst "radartest" (startet beim Booten, Neustart nach Absturz)
#   - CAN- und ISO-TP-Kernelmodule werden beim Booten geladen
#   - sudo ohne Passwort nur für die Befehle, die die Software braucht
#     (CAN-Bitrate setzen, Uhrzeit setzen, Herunterfahren)
#   - feste Adresse http://radartester.local (mDNS/avahi)
#
# Einmal im Repo-Ordner ausführen:   sudo ./deploy/install_pi.sh
# Optionen:  --hostname NAME   (Standard: radartester)
#            --port PORT       (Standard: 80, dann ohne :PORT in der Adresse)
#            --dry-run         nur anzeigen, was geschrieben würde
set -euo pipefail

HOSTNAME_NEU="radartester"
PORT="80"
DRY_RUN=0
while [ $# -gt 0 ]; do
    case "$1" in
        --hostname) HOSTNAME_NEU="$2"; shift 2 ;;
        --port) PORT="$2"; shift 2 ;;
        --dry-run) DRY_RUN=1; shift ;;
        *) echo "Unbekannte Option: $1" >&2; exit 2 ;;
    esac
done

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BENUTZER="${SUDO_USER:-$(id -un)}"
SERVICE="radartest"

if [ "$DRY_RUN" -eq 0 ] && [ "$(id -u)" -ne 0 ]; then
    echo "Bitte mit sudo starten: sudo ./deploy/install_pi.sh" >&2
    exit 1
fi
if [ "$BENUTZER" = "root" ]; then
    echo "Bitte als normaler Benutzer mit sudo starten (nicht als root einloggen)." >&2
    exit 1
fi

# Python: virtuelle Umgebung im Repo, sonst System-Python
if [ -x "$REPO_DIR/.venv/bin/python" ]; then
    PYTHON="$REPO_DIR/.venv/bin/python"
else
    PYTHON="$(command -v python3)"
fi
if ! sudo -u "$BENUTZER" "$PYTHON" -c "import uvicorn, fastapi" 2>/dev/null; then
    echo "Mit $PYTHON lassen sich uvicorn/fastapi nicht laden." >&2
    echo "Bitte so installieren, wie die Weboberfläche bisher lief, dann erneut starten." >&2
    [ "$DRY_RUN" -eq 1 ] || exit 1
fi

IP_BIN="$(command -v ip || echo /usr/sbin/ip)"
DATE_BIN="$(command -v date || echo /usr/bin/date)"
SYSTEMCTL_BIN="$(command -v systemctl || echo /usr/bin/systemctl)"

schreibe() {  # schreibe ZIELDATEI  (Inhalt von stdin)
    local ziel="$1" inhalt
    inhalt="$(cat)"
    if [ "$DRY_RUN" -eq 1 ]; then
        printf '\n----- %s -----\n%s\n' "$ziel" "$inhalt"
    else
        printf '%s\n' "$inhalt" > "$ziel"
    fi
}

tu() {  # Befehl ausführen (im Probelauf nur anzeigen)
    if [ "$DRY_RUN" -eq 1 ]; then echo "+ $*"; else "$@"; fi
}

echo "Repo:      $REPO_DIR"
echo "Benutzer:  $BENUTZER"
echo "Python:    $PYTHON"
echo "Adresse:   http://$HOSTNAME_NEU.local$([ "$PORT" = 80 ] || echo ":$PORT")"

# ---------- 1 Webserver als Dienst ----------
schreibe "/etc/systemd/system/$SERVICE.service" <<UNIT
[Unit]
Description=Radartest Weboberfläche
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$BENUTZER
WorkingDirectory=$REPO_DIR
Environment=PYTHONUNBUFFERED=1
ExecStart=$PYTHON -m uvicorn web.app:app --host 0.0.0.0 --port $PORT
Restart=on-failure
RestartSec=3
# Port 80 ohne root
AmbientCapabilities=CAP_NET_BIND_SERVICE

[Install]
WantedBy=multi-user.target
UNIT

# ---------- 2 CAN-Module beim Booten ----------
# Die Bitrate setzt die Software selbst beim Verbinden (je Fahrzeug aus der
# Datenbank). Der PCAN-USB-Adapter kann daher jederzeit eingesteckt werden.
schreibe /etc/modules-load.d/radartest-can.conf <<CONF
can
can_raw
can_isotp
CONF

# ---------- 3 sudo ohne Passwort, nur für diese Befehle ----------
SUDOERS_TMP="$(mktemp)"
cat > "$SUDOERS_TMP" <<SUDO
# Von deploy/install_pi.sh angelegt (Radartest-Weboberfläche)
$BENUTZER ALL=(root) NOPASSWD: $IP_BIN link set *, $DATE_BIN -u -s *, $SYSTEMCTL_BIN poweroff --no-block
SUDO
if [ "$DRY_RUN" -eq 1 ]; then
    printf '\n----- /etc/sudoers.d/radartest -----\n'; cat "$SUDOERS_TMP"
else
    visudo -cf "$SUDOERS_TMP" >/dev/null
    install -m 0440 -o root -g root "$SUDOERS_TMP" /etc/sudoers.d/radartest
fi
rm -f "$SUDOERS_TMP"

# ---------- 4 Feste Adresse über mDNS ----------
if [ "$(hostname)" != "$HOSTNAME_NEU" ]; then
    tu hostnamectl set-hostname "$HOSTNAME_NEU"
    if grep -q '^127\.0\.1\.1' /etc/hosts; then
        tu sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t$HOSTNAME_NEU/" /etc/hosts
    else
        if [ "$DRY_RUN" -eq 1 ]; then echo "+ 127.0.1.1 $HOSTNAME_NEU >> /etc/hosts"
        else printf '127.0.1.1\t%s\n' "$HOSTNAME_NEU" >> /etc/hosts; fi
    fi
fi
if ! systemctl list-unit-files avahi-daemon.service >/dev/null 2>&1; then
    echo "Hinweis: avahi-daemon fehlt, radartester.local geht dann nicht." >&2
    echo "         Installieren mit: sudo apt install avahi-daemon" >&2
else
    tu systemctl enable --now avahi-daemon
    tu systemctl restart avahi-daemon
fi

# ---------- Aktivieren ----------
tu modprobe can_isotp || echo "Hinweis: Modul can_isotp konnte nicht geladen werden." >&2
tu systemctl daemon-reload
tu systemctl enable "$SERVICE"
tu systemctl restart "$SERVICE"

echo
echo "Fertig. Die Weboberfläche startet ab jetzt mit dem Pi."
echo "  Adresse:          http://$HOSTNAME_NEU.local$([ "$PORT" = 80 ] || echo ":$PORT")"
echo "  Am Desktop-PC:    http://192.168.50.2$([ "$PORT" = 80 ] || echo ":$PORT")"
HOTSPOT_IP="$(ip -4 -o addr show wlan0 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -n1 || true)"
[ -n "$HOTSPOT_IP" ] && echo "  Im WLAN-Hotspot:  http://$HOTSPOT_IP$([ "$PORT" = 80 ] || echo ":$PORT")"
echo "  Status:           systemctl status $SERVICE"
echo "  Protokoll:        journalctl -u $SERVICE -f"
