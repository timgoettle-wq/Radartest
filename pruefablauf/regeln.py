"""Feste Werte des empfohlenen Prüfablaufs.

Absichtlich keine Einstellmöglichkeit in der Oberfläche: Die Prüfung soll
immer gleich ablaufen. Herkunft der Werte siehe Masterarbeit, Kap. 6
(Empfohlener Prüfablauf, Fahrzeugspezifische Parameter, Bewertung).
"""

# --------------------------------------------------
# Allgemein
# --------------------------------------------------

MODUS = 1                        # SCENARIO:RCS:CONST 1 = nachgeführte Dämpfung
MESSINTERVALL_S = 0.2
IGNORIERTE_ANFANGSZEIT_S = 1.0   # erste Sekunde jeder Stufe/Distanz nicht werten
MIN_TEMPERATUR_C = 30.0          # RadEsT kälter -> ungültig
MAX_ATTSET = 14.75               # größte einstellbare Dämpfungsstufe des RadEsT
RCS_RUNDUNG_DB = 0.1             # RCS = sigma_max - 4 dB * attSet - 0,1 dB, damit der
                                 # RadEsT genau diese Stufe wählt (0,25er-Raster)

# --------------------------------------------------
# Distanz und Toleranz
# --------------------------------------------------

PRUEFDISTANZ_M = 10.0            # Leiter, Eigenerkennung, Kontrolle, Start dynamisch
TOLERANZ_FEST_M = 1.0            # Toleranz = 1 m + 1 % der Soll-Distanz
TOLERANZ_ANTEIL = 0.01
MIN_ANTEIL_GUELTIG = 0.5         # mind. 50 % der Punkte mit Zielmeldung
ERSATZWERT_TOLERANZ_M = 0.5      # Meldung so nah am Ersatzwert = "kein Ziel"

# --------------------------------------------------
# Geister und Eigenerkennung
# --------------------------------------------------

GEISTERKLASSEN = (0.5, 0.25, 0.125, 0.0625)   # 1/2 ... 1/16 der Soll-Distanz
GEISTERKLASSE_TOLERANZ = 0.15                 # +-15 % um das Verhältnis
MIN_GEISTERPUNKTE = 1                         # ein Punkt reicht (strenge Regel)
EIGENERKENNUNG_MAX_M = 1.0                    # 0 < d < 1 m: Fahrzeug sieht den RadEsT
MIN_EIGENERKENNUNGSPUNKTE = 2
EIGENERKENNUNG_ATTSET = 4.0                   # liegt bei Mach-E und E-Klasse im Fenster

# --------------------------------------------------
# Schritt 3: Leiter bei 10 m
# --------------------------------------------------

LEITER_STUFEN = tuple(float(a) for a in range(14, -1, -1))   # 14, 13, ... 0
LEITER_HALBE_STUFE = 0.5
STUFENDAUER_S = 5.0

# --------------------------------------------------
# Schritt 4: Prüfpegel
# --------------------------------------------------

PRUEFPEGEL_ABSTAND = 1.0          # a_P = a_min + 1

# --------------------------------------------------
# Schritt 5: Statisch
# --------------------------------------------------

STATISCHE_DISTANZEN_M = (10.0, 25.0, 50.0, 100.0)
STATISCH_DAUER_S = 5.0
RCS_GRENZE_KLEMMEN_DB = 0.3       # so weit darf sigma_P an die RadEsT-Grenze
                                  # geklemmt werden (EIRP schwankt um Zehntel dB),
                                  # darüber gilt die Distanz als nicht prüfbar

# --------------------------------------------------
# Schritt 6: Dynamisch
# --------------------------------------------------

DYNAMISCH_GESCHWINDIGKEIT_KMH = 20.0
DYNAMISCH_ENDDISTANZ_M = 100.0
DYNAMISCH_VORHALT_S = 5.0
DYNAMISCH_NACHHALT_S = 5.0
ZEITVERSATZ_MAX_S = 3.0           # Suchbereich für den Zeitversatz der Ist-Kurve
ZEITVERSATZ_SCHRITT_S = 0.05

# --------------------------------------------------
# Schritt 2: Precheck
# --------------------------------------------------

EIRP_MAX_VERLUST_DB = 3.0         # EIRP < EIRP_Ref - 3 dB -> nicht bestanden
