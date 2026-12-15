import sqlite3
from pathlib import Path


DB_PATH = Path(__file__).parent / "radar_test.db"


def _ensure_identification_schema(connection):
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS identification_parameters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ecu_id INTEGER NOT NULL,
            identifier_key TEXT NOT NULL,
            label TEXT NOT NULL,
            service INTEGER NOT NULL DEFAULT 34,
            did INTEGER NOT NULL,
            byte_offset INTEGER NOT NULL DEFAULT 3,
            byte_length INTEGER,
            data_type TEXT NOT NULL DEFAULT 'ascii',
            required INTEGER NOT NULL DEFAULT 0,
            enabled INTEGER NOT NULL DEFAULT 1,

            UNIQUE(ecu_id, identifier_key),

            FOREIGN KEY(ecu_id)
                REFERENCES ecus(id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS accepted_identification_values (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            identification_parameter_id INTEGER NOT NULL,
            value TEXT NOT NULL,
            note TEXT,

            UNIQUE(identification_parameter_id, value),

            FOREIGN KEY(identification_parameter_id)
                REFERENCES identification_parameters(id)
                ON DELETE CASCADE
        );
    """)

    connection.commit()


# Spalten, die nachträglich zur Fahrzeugtabelle hinzugekommen sind.
# Bestehende Datenbanken werden beim Öffnen ergänzt, vorhandene Daten bleiben.
VEHICLE_EXTRA_COLUMNS = (
    ("variant", "TEXT"),  # Variante, z. B. "E 220 d"
)

# HSN/TSN lagen kurzzeitig als einzelne Spalten in vehicles. Ein Modell kann
# aber mehrere Schlüsselnummern haben, daher eigene Tabelle.
LEGACY_KEY_COLUMNS = ("hsn", "tsn")


def _ensure_vehicle_columns(connection):
    existing = {
        row[1] for row in connection.execute("PRAGMA table_info(vehicles)")
    }
    if not existing:
        return
    for name, kind in VEHICLE_EXTRA_COLUMNS:
        if name not in existing:
            try:
                connection.execute(f"ALTER TABLE vehicles ADD COLUMN {name} {kind}")
            except sqlite3.OperationalError as error:
                # Eine parallele Verbindung hat die Spalte gerade angelegt.
                if "duplicate column" not in str(error).lower():
                    raise

    connection.execute("""
        CREATE TABLE IF NOT EXISTS vehicle_key_numbers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vehicle_id INTEGER NOT NULL,
            hsn TEXT NOT NULL,
            tsn TEXT NOT NULL,

            UNIQUE(vehicle_id, hsn, tsn),

            FOREIGN KEY(vehicle_id)
                REFERENCES vehicles(id)
                ON DELETE CASCADE
        )
    """)

    if all(name in existing for name in LEGACY_KEY_COLUMNS):
        connection.execute("""
            INSERT OR IGNORE INTO vehicle_key_numbers (vehicle_id, hsn, tsn)
            SELECT id, hsn, tsn FROM vehicles
            WHERE hsn IS NOT NULL AND tsn IS NOT NULL
        """)
        # Nur HSN oder nur TSN eingetragen: in die Beschreibung retten,
        # damit beim Entfernen der Spalten nichts verloren geht.
        connection.execute("""
            UPDATE vehicles SET description = TRIM(
                COALESCE(description || ' ', '') || 'Alte Angabe:'
                || COALESCE(' HSN ' || hsn, '') || COALESCE(' TSN ' || tsn, ''))
            WHERE (hsn IS NULL) != (tsn IS NULL)
        """)
        for name in LEGACY_KEY_COLUMNS:
            try:
                connection.execute(f"ALTER TABLE vehicles DROP COLUMN {name}")
            except sqlite3.OperationalError:
                # Bereits von paralleler Verbindung entfernt, oder SQLite zu
                # alt für DROP COLUMN: dann bleibt die Spalte ungenutzt stehen.
                pass
    connection.commit()


# Referenzdatenblatt je Fahrzeugtyp (Masterarbeit Kap. 6.2). Oben die
# Festlegungen, die von Hand gepflegt werden, unten die Referenzwerte aus der
# Referenzmessung (können auch von Hand eingetragen werden).
REFERENCE_DATASHEET_COLUMNS = (
    "airgap_m", "static_min_m", "static_max_m", "directions", "d_max_m",
    "no_target_value_m", "polarization", "band_min_ghz", "band_max_ghz",
    "a_min", "a_max", "a_p", "radest_temperature_c", "eirp_ref_dbm", "source",
)

# Werte, die "Als Referenz übernehmen" aus einer Referenzmessung schreibt
REFERENCE_MEASURED_COLUMNS = (
    "polarization", "a_min", "a_max", "a_p", "radest_temperature_c",
    "eirp_ref_dbm", "source",
)

# Ohne diese Werte kann keine Prüfung mit Bewertung laufen
REFERENCE_REQUIRED_COLUMNS = (
    "airgap_m", "static_min_m", "static_max_m", "directions", "d_max_m",
    "no_target_value_m", "polarization", "band_min_ghz", "band_max_ghz",
    "eirp_ref_dbm",
)


# Nachträglich ergänzt; bestehende Datenbanken bekommen die Spalte per ALTER TABLE.
# Der Airgap ist eine Festlegung je Fahrzeugtyp: a_min, a_max und a_P gelten
# nur für den Airgap, mit dem die Referenzmessung lief.
REFERENCE_ADDED_COLUMNS = (("airgap_m", "REAL"),)


def _ensure_reference_datasheet_schema(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS reference_datasheets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vehicle_id INTEGER NOT NULL UNIQUE,

            airgap_m REAL,
            static_min_m REAL,
            static_max_m REAL,
            directions TEXT,
            d_max_m REAL,
            no_target_value_m REAL,
            polarization TEXT,
            band_min_ghz REAL DEFAULT 76,
            band_max_ghz REAL DEFAULT 81,

            a_min REAL,
            a_max REAL,
            a_p REAL,
            radest_temperature_c REAL,
            eirp_ref_dbm REAL,
            source TEXT,

            FOREIGN KEY(vehicle_id)
                REFERENCES vehicles(id)
                ON DELETE CASCADE
        )
    """)
    # Spalten, die nach dem ersten Anlegen dazugekommen sind
    existing = {
        row[1] for row in connection.execute("PRAGMA table_info(reference_datasheets)")
    }
    for name, kind in REFERENCE_ADDED_COLUMNS:
        if name not in existing:
            try:
                connection.execute(f"ALTER TABLE reference_datasheets ADD COLUMN {name} {kind}")
            except sqlite3.OperationalError as error:
                if "duplicate column" not in str(error).lower():
                    raise
    connection.commit()


def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    _ensure_identification_schema(connection)
    _ensure_vehicle_columns(connection)
    _ensure_reference_datasheet_schema(connection)

    return connection


def get_vehicles():
    connection = get_connection()

    cursor = connection.cursor()

    cursor.execute(
        "SELECT * FROM vehicles ORDER BY id"
    )

    vehicles = [
        dict(row)
        for row in cursor.fetchall()
    ]

    connection.close()

    return vehicles
    


def get_vehicle(vehicle_id):
    connection = get_connection()

    row = connection.execute("""
        SELECT *
        FROM vehicles
        WHERE id = ?
    """, (
        vehicle_id,
    )).fetchone()

    connection.close()

    if row is None:
        return None

    return dict(row)

def get_dtc_configs(vehicle_id):

    connection = get_connection()

    cursor = connection.cursor()

    cursor.execute(
        """
        SELECT
            dtc_config.id AS dtc_config_id,
            dtc_config.ecu_id,
            dtc_config.service,
            dtc_config.subfunction,
            dtc_config.status_mask,
            dtc_config.enabled,

            ecus.name AS ecu_name,
            ecus.interface,
            ecus.transport,
            ecus.channel,
            ecus.bitrate,
            ecus.request_id,
            ecus.response_id,
            ecus.tx_padding

        FROM dtc_config

        JOIN ecus
            ON dtc_config.ecu_id = ecus.id

        WHERE
            ecus.vehicle_id = ?
            AND dtc_config.enabled = 1

        ORDER BY
            dtc_config.id
        """,
        (
            vehicle_id,
        )
    )

    configs = [
        dict(row)
        for row in cursor.fetchall()
    ]

    connection.close()

    return configs


def get_parameters(vehicle_id):
    connection = get_connection()

    rows = connection.execute("""
        SELECT
            dp.id,
            dp.ecu_id,
            dp.name,
            dp.service,
            dp.did,

            e.name AS ecu_name,
            e.interface,
            e.transport,
            e.channel,
            e.bitrate,
            e.request_id,
            e.response_id,
            e.tx_padding

        FROM diagnostic_parameters dp

        JOIN ecus e
            ON dp.ecu_id = e.id

        WHERE e.vehicle_id = ?

        ORDER BY
            e.id,
            dp.id
    """, (
        vehicle_id,
    )).fetchall()

    result = []

    for row in rows:
        parameter = dict(row)

        fields = connection.execute("""
            SELECT *
            FROM signal_fields

            WHERE parameter_id = ?

            ORDER BY byte_offset
        """, (
            parameter["id"],
        )).fetchall()

        parameter["fields"] = [
            {
                "name": field["name"],
                "offset": field["byte_offset"],
                "length": field["byte_length"],
                "type": field["data_type"],
                "factor": field["factor"],
                "value_offset": field["value_offset"],
                "unit": field["unit"]
            }
            for field in fields
        ]

        result.append(parameter)

    connection.close()

    return result


def get_parameter(vehicle_id, parameter_name):
    parameters = get_parameters(vehicle_id)

    for parameter in parameters:
        if parameter["name"] == parameter_name:
            return parameter

    return None


def get_identification_parameters(vehicle_id):
    connection = get_connection()

    rows = connection.execute("""
        SELECT
            ip.id,
            ip.ecu_id,
            ip.identifier_key,
            ip.label,
            ip.service,
            ip.did,
            ip.byte_offset,
            ip.byte_length,
            ip.data_type,
            ip.required,

            e.name AS ecu_name,
            e.interface,
            e.transport,
            e.channel,
            e.bitrate,
            e.request_id,
            e.response_id,
            e.tx_padding

        FROM identification_parameters ip

        JOIN ecus e
            ON ip.ecu_id = e.id

        WHERE
            e.vehicle_id = ?
            AND ip.enabled = 1

        ORDER BY
            e.id,
            ip.id
    """, (
        vehicle_id,
    )).fetchall()

    result = []

    for row in rows:
        parameter = dict(row)

        accepted_rows = connection.execute("""
            SELECT value, note
            FROM accepted_identification_values
            WHERE identification_parameter_id = ?
            ORDER BY id
        """, (
            parameter["id"],
        )).fetchall()

        parameter["accepted_values"] = [
            {
                "value": accepted["value"],
                "note": accepted["note"]
            }
            for accepted in accepted_rows
        ]

        parameter["fields"] = [
            {
                "name": "identification_value",
                "offset": parameter["byte_offset"],
                "length": parameter["byte_length"],
                "type": parameter["data_type"],
                "factor": 1.0,
                "value_offset": 0.0,
                "unit": ""
            }
        ]

        result.append(parameter)

    connection.close()

    return result


def get_reference_datasheet(vehicle_id):
    """Referenzdatenblatt des Fahrzeugs oder None."""
    connection = get_connection()
    try:
        row = connection.execute(
            "SELECT * FROM reference_datasheets WHERE vehicle_id = ?",
            (vehicle_id,)
        ).fetchone()
        return None if row is None else dict(row)
    finally:
        connection.close()


def missing_reference_values(datasheet):
    """Namen der Pflichtwerte, die im Datenblatt fehlen."""
    if datasheet is None:
        return list(REFERENCE_REQUIRED_COLUMNS)
    return [
        name for name in REFERENCE_REQUIRED_COLUMNS
        if datasheet.get(name) in (None, "")
    ]


def save_reference_values(vehicle_id, values, before_write=None):
    """Schreibt gemessene Referenzwerte ins Datenblatt (legt es bei Bedarf an).
    Festlegungen bleiben unverändert. before_write(connection) wird vor dem
    Schreiben aufgerufen (Sicherung)."""
    unknown = set(values) - set(REFERENCE_MEASURED_COLUMNS)
    if unknown:
        raise ValueError("Unbekannte Referenzwerte: " + ", ".join(sorted(unknown)))
    connection = get_connection()
    try:
        if before_write is not None:
            before_write(connection)
        with connection:
            connection.execute(
                "INSERT OR IGNORE INTO reference_datasheets (vehicle_id) VALUES (?)",
                (vehicle_id,)
            )
            names = list(values)
            connection.execute(
                "UPDATE reference_datasheets SET "
                + ", ".join(f"{name} = ?" for name in names)
                + " WHERE vehicle_id = ?",
                [*(values[name] for name in names), vehicle_id]
            )
        row = connection.execute(
            "SELECT * FROM reference_datasheets WHERE vehicle_id = ?",
            (vehicle_id,)
        ).fetchone()
        return dict(row)
    finally:
        connection.close()
