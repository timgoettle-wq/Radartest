"""Small, allowlisted configuration editor. Never exposes arbitrary SQL."""
import sqlite3
import math
import re
from datetime import datetime, timezone
from contextlib import closing
from fastapi import APIRouter, HTTPException
from database.database import get_connection, DB_PATH

from radest.settings import validate_airgap_m

TABLES = {
    "vehicles": ("Fahrzeuge", {}),
    "vehicle_key_numbers": ("HSN/TSN", {"vehicle_id": "vehicles"}),
    "ecus": ("Steuergeräte", {"vehicle_id": "vehicles"}),
    "diagnostic_parameters": ("Messparameter", {"ecu_id": "ecus"}),
    "signal_fields": ("Signalfelder", {"parameter_id": "diagnostic_parameters"}),
    "dtc_config": ("DTC-Konfiguration", {"ecu_id": "ecus"}),
    "identification_parameters": ("HW-/SW-Kennungen", {"ecu_id": "ecus"}),
    "accepted_identification_values": ("Referenzwerte", {"identification_parameter_id": "identification_parameters"}),
    "reference_datasheets": ("Referenzdatenblatt", {"vehicle_id": "vehicles"}),
}
DIRECTIONS = {"weg", "weg_hin"}
POLARIZATIONS = {"H", "V", "P45", "M45"}
TYPES = {"uint8": 1, "int8": 1, "uint16_be": 2, "uint16_le": 2,
         "int16_be": 2, "int16_le": 2, "float32_be": 4, "float32_le": 4,
         "ascii": None, "hex": None, "version_triplet": 3}
HEX_FIELDS = {"did", "service", "request_id", "response_id", "subfunction",
              "status_mask", "tx_padding"}
SIGNAL_NAMES = {
    "status",
    "distance",
    "angle",
    "relative_speed",
    "relative_acceleration",
}


# Alte Einzelspalten, falls SQLite DROP COLUMN nicht kann. Werden ignoriert.
HIDDEN_COLUMNS = {"vehicles": {"hsn", "tsn"}}


def columns(connection, table):
    if table not in TABLES:
        raise HTTPException(404, "Unbekannte Tabelle")
    hidden = HIDDEN_COLUMNS.get(table, set())
    return [dict(row) for row in connection.execute(f"PRAGMA table_info({table})")
            if row["name"] not in hidden]


def validate(connection, table, payload):
    fields = columns(connection, table)
    allowed = {field["name"] for field in fields} - {"id"}
    if set(payload) != allowed:
        raise ValueError("Bitte alle Formularfelder übergeben; IDs sind unveränderlich.")
    result = {}
    for field in fields:
        name = field["name"]
        if name == "id":
            continue
        value = payload[name]
        if value == "" or value is None:
            if field["notnull"]:
                raise ValueError(f"{name} ist erforderlich")
            result[name] = None
            continue
        kind = field["type"].upper()
        if kind == "INTEGER":
            text = str(value).strip()
            value = int(text, 16 if text.lower().startswith("0x") else 10)
        elif kind == "REAL":
            value = float(value)
            if not math.isfinite(value):
                raise ValueError(f"{name}: ungültige Zahl")
        else:
            value = str(value).strip()
        result[name] = value
    for name, value in result.items():
        if value is None:
            continue
        if name in {"enabled", "required"} and value not in (0, 1):
            raise ValueError(f"{name}: nur 0 oder 1")
        limits = {"did": 65535, "service": 255, "subfunction": 255,
                  "status_mask": 255, "tx_padding": 255,
                  "request_id": 0x7FF, "response_id": 0x7FF}
        if name in limits and not 0 <= value <= limits[name]:
            raise ValueError(f"{name}: außerhalb des unterstützten Bereichs")
        if name in {"byte_offset", "byte_length", "bitrate"} and value < (0 if name == "byte_offset" else 1):
            raise ValueError(f"{name}: ungültiger Wert")
    if "data_type" in result:
        kind = result["data_type"]
        if kind not in TYPES:
            raise ValueError("Unbekannter Datentyp")
        expected = TYPES[kind]
        if expected and result["byte_length"] != expected:
            raise ValueError(f"{kind} benötigt {expected} Byte")
    if table == "ecus" and (result["transport"] != "isotp" or result["interface"] != "can"):
        raise ValueError("Aktuell werden CAN und ISO-TP unterstützt")
    if table == "identification_parameters" and result["service"] != 34:
        raise ValueError("Identifikation unterstützt nur ReadDataByIdentifier (0x22)")
    if table == "vehicle_key_numbers":
        if result.get("hsn") is not None:
            if not re.fullmatch(r"\d{4}", result["hsn"]):
                raise ValueError("HSN: genau 4 Ziffern (Feld 2.1 im Fahrzeugschein)")
        if result.get("tsn") is not None:
            result["tsn"] = result["tsn"].upper()
            if not re.fullmatch(r"[A-Z0-9]{3}", result["tsn"]):
                raise ValueError("TSN: genau 3 Zeichen, die ersten drei aus Feld 2.2 im Fahrzeugschein")
    if table == "reference_datasheets":
        validate_reference_datasheet(result)
    if table == "signal_fields" and result["name"] not in SIGNAL_NAMES:
        raise ValueError("Unbekannter standardisierter Signalname")
    return result


def validate_reference_datasheet(result):
    if result.get("directions") is not None and result["directions"] not in DIRECTIONS:
        raise ValueError("Richtungen: nur entfernend (weg) oder entfernend und annähernd (weg_hin)")
    if result.get("polarization") is not None:
        result["polarization"] = result["polarization"].upper()
        if result["polarization"] not in POLARIZATIONS:
            raise ValueError("Polarisation: H, V, P45 oder M45")
    for low, high, label in (("static_min_m", "static_max_m", "Statischer Sollbereich"),
                             ("band_min_ghz", "band_max_ghz", "Frequenzband")):
        if result.get(low) is not None and result.get(high) is not None and result[low] > result[high]:
            raise ValueError(f"{label}: Untergrenze größer als Obergrenze")
    if result.get("airgap_m") is not None:
        result["airgap_m"] = validate_airgap_m(result["airgap_m"])
    for name in ("static_min_m", "static_max_m", "d_max_m"):
        if result.get(name) is not None and result[name] <= 0:
            raise ValueError(f"{name}: muss größer als 0 sein")
    for name in ("a_min", "a_max", "a_p"):
        if result.get(name) is not None and not 0 <= result[name] <= 16:
            raise ValueError(f"{name}: attSet zwischen 0 und 16")


# Kindtabellen, die beim Löschen des Elterneintrags mitgelöscht werden
# (ON DELETE CASCADE) und daher das Löschen nicht blockieren.
CASCADE_CHILDREN = {"vehicle_key_numbers", "reference_datasheets"}


def validate_key_numbers(connection, pairs):
    """HSN/TSN-Liste aus dem Fahrzeugdialog prüfen; Duplikate werden zusammengefasst."""
    if not isinstance(pairs, list):
        raise ValueError("HSN/TSN: ungültiges Format")
    result = []
    for pair in pairs:
        if not isinstance(pair, dict):
            raise ValueError("HSN/TSN: ungültiges Format")
        hsn = str(pair.get("hsn") or "").strip()
        tsn = str(pair.get("tsn") or "").strip()
        if not hsn and not tsn:
            continue
        if not hsn or not tsn:
            raise ValueError("HSN und TSN bitte immer zusammen angeben")
        values = validate(connection, "vehicle_key_numbers", {"vehicle_id": 0, "hsn": hsn, "tsn": tsn})
        key = (values["hsn"], values["tsn"])
        if key not in result:
            result.append(key)
    return result


def backup(connection):
    folder = DB_PATH.parent / "backups"
    folder.mkdir(exist_ok=True)
    path = folder / (datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f") + ".db")
    with closing(sqlite3.connect(path)) as target:
        connection.backup(target)


def make_database_router(lock, connected):
    router = APIRouter(prefix="/api/database", tags=["Datenpflege"])

    @router.get("")
    def overview():
        with lock, closing(get_connection()) as connection:
            return {
                "locked": connected(),
                "tables": {name: {
                    "label": label, "foreign_keys": foreign_keys,
                    "columns": columns(connection, name),
                    "rows": [dict(row) for row in connection.execute(f"SELECT * FROM {name} ORDER BY id")],
                } for name, (label, foreign_keys) in TABLES.items()},
                "hex_fields": sorted(HEX_FIELDS),
                "data_types": list(TYPES),
                "signal_names": sorted(SIGNAL_NAMES),
            }

    def write(table, payload=None, row_id=None, delete=False):
        with lock:
            if connected():
                raise HTTPException(409, "Zuerst Testsystem trennen, dann Konfiguration bearbeiten.")
            with closing(get_connection()) as connection:
                columns(connection, table)
                try:
                    if row_id is not None and not connection.execute(
                        f"SELECT id FROM {table} WHERE id = ?", (row_id,)
                    ).fetchone():
                        raise HTTPException(404, "Datensatz nicht gefunden")
                    key_numbers = None
                    if table == "vehicles" and not delete and "key_numbers" in payload:
                        payload = dict(payload)
                        key_numbers = validate_key_numbers(connection, payload.pop("key_numbers"))
                    values = None if delete else validate(connection, table, payload)
                    if delete:
                        for child, (_, keys) in TABLES.items():
                            if child in CASCADE_CHILDREN:
                                continue
                            for key, parent in keys.items():
                                if parent == table and connection.execute(
                                    f"SELECT 1 FROM {child} WHERE {key} = ? LIMIT 1", (row_id,)
                                ).fetchone():
                                    raise ValueError(f"Zuerst abhängige Einträge in {TABLES[child][0]} entfernen.")
                    backup(connection)
                    saved_id = row_id
                    with connection:
                        if delete:
                            connection.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))
                        elif row_id is None:
                            keys = list(values)
                            cursor = connection.execute(
                                f"INSERT INTO {table} ({','.join(keys)}) VALUES ({','.join('?' for _ in keys)})",
                                list(values.values()))
                            saved_id = cursor.lastrowid
                        else:
                            connection.execute(
                                f"UPDATE {table} SET {','.join(key + ' = ?' for key in values)} WHERE id = ?",
                                [*values.values(), row_id])
                        if key_numbers is not None:
                            connection.execute(
                                "DELETE FROM vehicle_key_numbers WHERE vehicle_id = ?", (saved_id,))
                            connection.executemany(
                                "INSERT INTO vehicle_key_numbers (vehicle_id, hsn, tsn) VALUES (?, ?, ?)",
                                [(saved_id, hsn, tsn) for hsn, tsn in key_numbers])
                    return {"ok": True, "id": saved_id}
                except sqlite3.IntegrityError as error:
                    text = "Dieser Eintrag existiert bereits." if "UNIQUE" in str(error) else str(error)
                    raise HTTPException(422, text) from error
                except (ValueError, TypeError) as error:
                    raise HTTPException(422, str(error)) from error

    @router.post("/{table}")
    def create(table: str, payload: dict):
        return write(table, payload)

    @router.put("/{table}/{row_id}")
    def update(table: str, row_id: int, payload: dict):
        return write(table, payload, row_id)

    @router.delete("/{table}/{row_id}")
    def delete(table: str, row_id: int):
        return write(table, row_id=row_id, delete=True)

    return router
