# Weboberfläche

- `/`: geführter Prüfablauf mit Fahrzeug, Quick Check, Precheck, Messung und
  Ergebnis; HTML, CSS und JavaScript sind getrennt.
- `/results`: read-only Ergebnisarchiv mit TestRun-Übersicht,
  Messungsdetails, CSV-Diagramm und Downloads der Rohdateien.
- `/database`: fahrzeugzentrierte Pflege von Fahrzeugen, Radarsensoren,
  HW-/SW-Kennungen, Referenzwerten und Diagnoseparametern.
- `/docs`: Swagger UI.

## Abläufe

Beim Verbinden wird einer von drei Abläufen gewählt:

- **Freie Messung**: der bisherige Ablauf, unverändert (statische und
  dynamische Messungen von Hand einstellen, Precheck überspringbar).
- **Referenzmessung**: empfohlener Prüfablauf ohne Bewertung. Am Ende
  „Als Referenz übernehmen“ schreibt a_min, a_max, a_P, RadEsT-Temperatur,
  EIRP und Polarisation ins Referenzdatenblatt (genau die gemessenen Werte).
- **Prüfung**: empfohlener Prüfablauf mit Bewertung (ungültig, nicht
  bestanden, bestanden).

Nach Quick Check und Precheck läuft der Ablauf automatisch auf dem Pi
(`pruefablauf/ablauf.py`): Temperatur ≥ 30 °C, Vergleich Precheck mit
Referenz (nur Prüfung, bei Abweichung einmal wiederholen), Eigenerkennung bei
10 m mit attSet 4 zum Ausrichten (misst fortlaufend mit Live-Anzeige, bis der
Prüfer „Ausrichtung passt“ bestätigt), Leiter bei 10 m (attSet 14 … 0, nach dem ersten Geist eine
halbe Stufe darüber), Prüfpegel a_P = a_min + 1, statisch 10/25/50/100 m,
dynamisch Modus 1 mit 20 km/h ab 10 m (erst entfernend, dann annähernd),
Kontrolle bei a_P und 10 m. Bei der Prüfung entscheidet der Prüfer jede
dynamische Fahrt per Sichtprüfung im Diagramm (verfolgt / nicht verfolgt /
Geist). Alle festen Werte stehen in `pruefablauf/regeln.py`, die Rechenregeln
in `pruefablauf/auswertung.py`. Das Protokoll steht in `run.json` unter
`pruefablauf` und im Ergebnisarchiv.

Das Referenzdatenblatt (Tabelle `reference_datasheets`, eine Zeile je
Fahrzeug) wird in der Datenpflege beim Fahrzeug gepflegt. Die Referenzmessung
braucht nur Airgap und Ersatzwert „kein Ziel“, die Prüfung alle Festlegungen
und die Referenz-EIRP. In Referenzmessung und Prüfung ist das Airgap-Feld im
Precheck gesperrt und zeigt den Airgap aus dem Datenblatt, weil a_min, a_max
und a_P nur für diesen Airgap gelten. Der Ablauf startet nur, wenn der
Precheck mit genau diesem Airgap lief. Die freie Messung merkt sich weiter den
zuletzt eingegebenen Airgap.

Alle Ressourcen werden lokal geladen; keine CDN- oder Internetabhängigkeit.
`GET /api/status` liefert den aktuellen Controller-/TestRun-Zustand, damit die
Prüfoberfläche nach einem Browser-Neuladen wieder an der passenden Stelle
einsteigen kann. Ergebniskennwerte im Browser werden aus den während der
aktuellen Messung empfangenen Live-Punkten berechnet. Der vollständige
Distanzverlauf dieser Punkte bleibt auf dem Ergebnis-Screen sichtbar.
Prüfablauf, Ergebnisarchiv und Datenpflege verwenden denselben lokalen App-Header.
Das Ergebnisarchiv liest direkt aus `test_runs/*/run.json` und den dort
referenzierten CSV-Dateien. Es verändert keine Prüfergebnisse.
Die Anwendung ist für das vertrauenswürdige lokale Prüfnetz gedacht und
besitzt keine Benutzeranmeldung. Nicht öffentlich ins Internet stellen.

Vor Änderungen das Testsystem über die Testseite trennen.
Der Editor sperrt Schreibzugriffe bei vorhandenem Controller.
Beim erneuten Verbinden wird die Diagnosekonfiguration neu geladen.
Interne IDs sind unveränderlich. Die Oberfläche ordnet Einträge automatisch
dem geöffneten Fahrzeug, Sensor oder Diagnoseparameter zu.

Hexwerte mit `0x` eingeben; ohne Präfix werden Zahlen dezimal interpretiert.
CAN-IDs sind aktuell auf Standard-11-Bit-IDs beschränkt.
Signalfelder verwenden die fest definierten Namen `status`, `distance`,
`angle`, `relative_speed` und `relative_acceleration`.
`required` kennzeichnet einen Identifikationsparameter, erzwingt aber
noch keinen Abbruch des Prüfablaufs.

Vor jedem Schreibvorgang entsteht eine SQLite-Sicherung unter
`database/backups/`. Sicherungen werden nicht automatisch gelöscht.
Abhängige Einträge müssen vor dem Eltern-Datensatz entfernt werden.
Die bestehende SQLite-Datei wird durch dieses Update nicht ersetzt.

Tests (benötigen FastAPI und httpx):
`python -m unittest discover -s tests`
