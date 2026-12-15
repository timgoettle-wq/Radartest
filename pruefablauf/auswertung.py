"""Rechenfunktionen des empfohlenen Prüfablaufs.

Reine Funktionen ohne Hardware, damit sie mit festen Beispieldaten getestet
werden können. Alle festen Werte stehen in regeln.py.
"""
import math
import statistics

from pruefablauf import regeln


UNGUELTIG = "ungueltig"
NICHT_BESTANDEN = "nicht_bestanden"
BESTANDEN = "bestanden"

ERGEBNIS_TEXT = {
    UNGUELTIG: "ungültig",
    NICHT_BESTANDEN: "nicht bestanden",
    BESTANDEN: "bestanden",
}


# ==================================================
# EINZELNE MESSPUNKTE
# ==================================================

def toleranz_m(soll_m):
    return regeln.TOLERANZ_FEST_M + regeln.TOLERANZ_ANTEIL * soll_m


def zahl(wert):
    try:
        wert = float(wert)
    except (TypeError, ValueError):
        return None
    return wert if math.isfinite(wert) else None


def ist_ersatzwert(ist_m, ersatzwert_m):
    return (
        ist_m is not None
        and ersatzwert_m is not None
        and abs(ist_m - ersatzwert_m) <= regeln.ERSATZWERT_TOLERANZ_M
    )


def ist_eigenerkennung(ist_m):
    return ist_m is not None and 0.0 < ist_m < regeln.EIGENERKENNUNG_MAX_M


def geisterklasse(soll_m, ist_m):
    """'1/2', '1/4', '1/8', '1/16' oder None.

    Meldungen unter 1 m zählen nicht als Geist, sondern als Eigenerkennung
    (bei 10 m läge 1/16 sonst bei 0,53 ... 0,72 m)."""
    if ist_m is None or not soll_m or ist_m < regeln.EIGENERKENNUNG_MAX_M:
        return None
    verhaeltnis = ist_m / soll_m
    for klasse in regeln.GEISTERKLASSEN:
        if abs(verhaeltnis - klasse) <= regeln.GEISTERKLASSE_TOLERANZ * klasse:
            return f"1/{round(1 / klasse)}"
    return None


def punktart(soll_m, ist_m, ersatzwert_m):
    """Art eines Messpunkts: kein, ersatz, eigen, geist oder ziel."""
    if ist_m is None:
        return "kein"
    if ist_ersatzwert(ist_m, ersatzwert_m):
        return "ersatz"
    if ist_eigenerkennung(ist_m):
        return "eigen"
    if geisterklasse(soll_m, ist_m) is not None:
        return "geist"
    return "ziel"


# ==================================================
# STATISCHE MESSUNG (auch Leiterstufe, Eigenerkennung, Kontrolle)
# ==================================================

def werte_statisch(punkte, soll_m, ersatzwert_m):
    """punkte: Liste aus (Zeit seit Beginn in s, gemeldete Distanz oder None).

    Die erste Sekunde wird ignoriert. Korrekt, wenn mind. 50 % der Punkte
    eine Zielmeldung haben und deren Median höchstens 1 m + 1 % von der
    Soll-Distanz abweicht. Geist ab einem Punkt in 1/2 ... 1/16."""
    gewertet = [
        (t, zahl(ist)) for t, ist in punkte
        if t >= regeln.IGNORIERTE_ANFANGSZEIT_S
    ]
    arten = [punktart(soll_m, ist, ersatzwert_m) for _, ist in gewertet]
    gueltig = [
        ist for (_, ist), art in zip(gewertet, arten)
        if art in ("ziel", "geist")
    ]
    n_punkte = len(gewertet)
    n_geist = arten.count("geist")
    n_eigen = arten.count("eigen")
    median = statistics.median(gueltig) if gueltig else None
    anteil = len(gueltig) / n_punkte if n_punkte else 0.0
    abweichung = None if median is None else median - soll_m
    korrekt = (
        median is not None
        and anteil >= regeln.MIN_ANTEIL_GUELTIG
        and abs(abweichung) <= toleranz_m(soll_m) + 1e-9
    )
    return {
        "soll_m": soll_m,
        "n_punkte": n_punkte,
        "n_gueltig": len(gueltig),
        "anteil_gueltig": round(anteil, 3),
        "median_m": median,
        "abweichung_m": None if abweichung is None else round(abweichung, 3),
        "toleranz_m": round(toleranz_m(soll_m), 3),
        "korrekt": korrekt,
        "n_geist": n_geist,
        "geist": n_geist >= regeln.MIN_GEISTERPUNKTE,
        "n_eigenerkennung": n_eigen,
        "eigenerkennung": n_eigen >= regeln.MIN_EIGENERKENNUNGSPUNKTE,
        "n_ersatzwert": arten.count("ersatz"),
        "n_kein_ziel": arten.count("kein"),
    }


# ==================================================
# LEITER UND PRÜFPEGEL
# ==================================================

def leiter_auswerten(stufen):
    """stufen: Liste aus {'attset', 'geist', 'korrekt'} in Messreihenfolge.

    a_min: letzte saubere Stufe. Geist bei Stufe k: k + 0,5, falls diese
    sauber war, sonst k + 1. Ohne Geist bis attSet 0: a_min = 0.
    a_max: schwächstes Echo (größter attSet), das korrekt erkannt wurde."""
    ganze = [s for s in stufen if float(s["attset"]).is_integer()]
    geiststufe = next((s["attset"] for s in ganze if s["geist"]), None)

    if geiststufe is None:
        a_min = 0.0
    else:
        halbe = next(
            (
                s for s in stufen
                if abs(s["attset"] - (geiststufe + regeln.LEITER_HALBE_STUFE)) < 1e-9
            ),
            None,
        )
        a_min = (
            geiststufe + regeln.LEITER_HALBE_STUFE
            if halbe is not None and not halbe["geist"]
            else geiststufe + 1.0
        )

    erkannt = [s["attset"] for s in stufen if s["korrekt"] and not s["geist"]]
    a_max = max(erkannt) if erkannt else None
    return {"a_min": a_min, "a_max": a_max, "geiststufe": geiststufe}


def pruefpegel(a_min, a_max):
    a_p = a_min + regeln.PRUEFPEGEL_ABSTAND
    return {
        "a_p": a_p,
        "gueltig": a_max is not None and a_p < a_max,
    }


def rcs_fuer_attset(rcs_max_dbsm, attset):
    """RCS, bei dem der RadEsT genau diesen attSet wählt (Gl. attSet)."""
    return round(rcs_max_dbsm - 4.0 * attset - regeln.RCS_RUNDUNG_DB, 2)


def enddistanz_m(a_p):
    """Größte Enddistanz, die der Dämpfungsbereich des RadEsT erlaubt:
    a_P + 10 lg(d / 10 m) <= 14,75, höchstens 100 m, auf ganze Meter
    abgerundet. None, wenn keine Fahrt möglich ist."""
    grenze = regeln.PRUEFDISTANZ_M * 10 ** ((regeln.MAX_ATTSET - a_p) / 10)
    ende = min(regeln.DYNAMISCH_ENDDISTANZ_M, math.floor(grenze + 1e-9))
    return float(ende) if ende > regeln.PRUEFDISTANZ_M else None


def rcs_einstellbar(rcs_dbsm, grenzen):
    """Liefert das einzustellende RCS oder None, wenn es außerhalb der
    RadEsT-Grenzen liegt. Kleine Überschreitungen (EIRP-Schwankung) werden
    an die Grenze geklemmt."""
    unten = grenzen["rcs_min_dbsm"]
    oben = grenzen["rcs_max_dbsm"]
    if unten <= rcs_dbsm <= oben:
        return rcs_dbsm
    if rcs_dbsm < unten and unten - rcs_dbsm <= regeln.RCS_GRENZE_KLEMMEN_DB:
        return round(unten + 0.01, 2)
    if rcs_dbsm > oben and rcs_dbsm - oben <= regeln.RCS_GRENZE_KLEMMEN_DB:
        return round(oben - 0.01, 2)
    return None


# ==================================================
# DYNAMISCHE MESSUNG
# ==================================================

def soll_dynamisch(s, start_m, ende_m, dauer_s):
    """Soll-Distanz zur Szenariozeit s (vor dem Start: Start, danach: Ende)."""
    anteil = min(1.0, max(0.0, s / dauer_s)) if dauer_s > 0 else 1.0
    return start_m + (ende_m - start_m) * anteil


def _bewertbar(soll_m, d_max_m):
    return d_max_m is None or soll_m <= d_max_m + 1e-9


def zeitversatz_s(punkte, start_m, ende_m, dauer_s, d_max_m, ersatzwert_m):
    """Zeitversatz tau, um den die Ist-Kurve verschoben wird, damit die
    mittlere Abweichung zur Soll-Kurve am kleinsten ist (nur Fahrtphase, bis
    d_max, ohne Ersatzwerte, Eigenerkennung und Geisterpunkte)."""
    fahrt = [
        (p["s"], p["ist"]) for p in punkte
        if p["phase"] == "moving"
        and punktart(soll_dynamisch(p["s"], start_m, ende_m, dauer_s),
                     p["ist"], ersatzwert_m) == "ziel"
    ]
    bester, beste_abweichung = 0.0, None
    schritte = int(round(regeln.ZEITVERSATZ_MAX_S / regeln.ZEITVERSATZ_SCHRITT_S))
    for i in range(schritte + 1):
        tau = i * regeln.ZEITVERSATZ_SCHRITT_S
        abweichungen = []
        for s, ist in fahrt:
            soll = soll_dynamisch(s - tau, start_m, ende_m, dauer_s)
            if _bewertbar(soll, d_max_m):
                abweichungen.append(abs(ist - soll))
        if len(abweichungen) < 3:
            continue
        mittel = sum(abweichungen) / len(abweichungen)
        if beste_abweichung is None or mittel < beste_abweichung - 1e-9:
            bester, beste_abweichung = tau, mittel
    return round(bester, 2), beste_abweichung


def werte_dynamisch(punkte, start_m, ende_m, dauer_s, d_max_m, ersatzwert_m):
    """punkte: Liste aus {'s': Szenariozeit, 'phase', 'ist'}.

    Liefert Kennwerte und die Punkte für das Diagramm der Sichtprüfung. Die
    Entscheidung trifft der Prüfer; Zeitversatz und längste Lücke sind nur
    Hilfen. Bewertet wird nur die Fahrtphase bis d_max."""
    punkte = [dict(p, ist=zahl(p["ist"])) for p in punkte]
    tau, mittel = zeitversatz_s(
        punkte, start_m, ende_m, dauer_s, d_max_m, ersatzwert_m
    )

    diagramm, bereich = [], []
    for p in punkte:
        t = p["s"] - tau
        soll = soll_dynamisch(t, start_m, ende_m, dauer_s)
        art = punktart(soll, p["ist"], ersatzwert_m)
        im_band = art == "ziel" and abs(p["ist"] - soll) <= toleranz_m(soll) + 1e-9
        bewertet = p["phase"] == "moving" and _bewertbar(soll, d_max_m)
        diagramm.append({
            "t": round(t, 3), "ist": p["ist"], "art": art,
            "im_band": im_band, "bewertet": bewertet,
        })
        if bewertet:
            bereich.append((t, soll, art, im_band))

    # Längste Zeitspanne ohne Zielmeldung im bewerteten Bereich
    luecke, luecke_bei = 0.0, None
    if bereich:
        letzte_meldung = bereich[0][0]
        for t, soll, art, _ in bereich:
            if art in ("ziel", "geist"):
                if t - letzte_meldung > luecke:
                    luecke, luecke_bei = t - letzte_meldung, soll
                letzte_meldung = t
        if bereich[-1][0] - letzte_meldung > luecke:
            luecke, luecke_bei = bereich[-1][0] - letzte_meldung, bereich[-1][1]

    im_band = [soll for _, soll, _, ok in bereich if ok]
    return {
        "start_m": start_m,
        "ende_m": ende_m,
        "dauer_s": dauer_s,
        "d_max_m": d_max_m,
        "ersatzwert_m": ersatzwert_m,
        "zeitversatz_s": tau,
        "mittlere_abweichung_m": None if mittel is None else round(mittel, 3),
        "n_bewertet": len(bereich),
        "anteil_im_band": round(len(im_band) / len(bereich), 3) if bereich else 0.0,
        "laengste_luecke_s": round(luecke, 2),
        "luecke_bei_soll_m": None if luecke_bei is None else round(luecke_bei, 1),
        "n_geist": sum(1 for _, _, art, _ in bereich if art == "geist"),
        "n_ersatzwert": sum(1 for _, _, art, _ in bereich if art == "ersatz"),
        # Wegfahrend: größte Soll-Distanz, bis zu der das Ziel im Band
        # gemeldet wurde (Hilfe für d_max in der Referenzmessung)
        "verfolgt_bis_m": (
            None if not im_band
            else round(max(im_band) if ende_m > start_m else min(im_band), 1)
        ),
        "punkte": diagramm,
    }


# ==================================================
# PRECHECK
# ==================================================

POLARISATIONSCODES = {"5": "H", "8": "V", "7": "P45", "6": "M45"}


def polarisation_kurz(roh):
    """'8,77.00' -> 'V'. Unbekannt -> None."""
    if roh is None:
        return None
    code = str(roh).strip().strip('"').split(",")[0].strip().upper()
    return POLARISATIONSCODES.get(code, code if code in ("H", "V", "P45", "M45") else None)


def frequenzbereich_ghz(roh):
    """Start und Stopp in GHz aus der Precheck-Antwort (Liste oder Text)."""
    if roh is None:
        return None
    if isinstance(roh, str):
        werte = [zahl(x) for x in roh.replace(";", ",").split(",")]
    else:
        werte = [zahl(x) for x in roh]
    werte = [w for w in werte if w is not None][:2]
    if len(werte) < 2:
        return None
    return min(werte), max(werte)


def precheck_vergleichen(precheck, datenblatt):
    """Abweichungen des Precheck vom Referenzdatenblatt (leere Liste = ok)."""
    abweichungen = []

    pol = polarisation_kurz(precheck.get("polarization"))
    if pol != datenblatt["polarization"]:
        abweichungen.append(
            f"Polarisation {pol or 'unbekannt'} statt {datenblatt['polarization']}"
        )

    band = frequenzbereich_ghz(precheck.get("frequency_range"))
    unten, oben = datenblatt["band_min_ghz"], datenblatt["band_max_ghz"]
    if band is None:
        abweichungen.append("Frequenzbereich nicht lesbar")
    elif band[0] < unten - 1e-6 or band[1] > oben + 1e-6:
        abweichungen.append(
            f"Frequenzbereich {band[0]:g}–{band[1]:g} GHz außerhalb "
            f"{unten:g}–{oben:g} GHz"
        )

    eirp = zahl(precheck.get("power"))
    grenze = datenblatt["eirp_ref_dbm"] - regeln.EIRP_MAX_VERLUST_DB
    if eirp is None:
        abweichungen.append("EIRP nicht lesbar")
    elif eirp < grenze:
        abweichungen.append(
            f"EIRP {eirp:.1f} dBm unter {grenze:.1f} dBm (Referenz − 3 dB)"
        )

    return abweichungen


# ==================================================
# GESAMTERGEBNIS
# ==================================================

def gesamtergebnis(befunde):
    """befunde: Liste aus {'art': ungueltig | nicht_bestanden | hinweis, ...}."""
    arten = {b["art"] for b in befunde}
    if UNGUELTIG in arten:
        return UNGUELTIG
    if NICHT_BESTANDEN in arten:
        return NICHT_BESTANDEN
    return BESTANDEN
