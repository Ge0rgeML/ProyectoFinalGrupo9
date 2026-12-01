
"""Persistencia SQLite de telemetría, eventos y comandos remotos."""

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import config


SCHEMA_PATH = Path(__file__).resolve().parent.parent / "database" / "schema.sql"


def _utc_now():
    """Devuelve la hora actual en UTC para registrar operaciones del backend."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect_database(path=None):
    """Abre SQLite con claves foráneas y espera ante bloqueos breves."""
    database_path = path or config.DATABASE_PATH
    os.makedirs(os.path.dirname(os.path.abspath(database_path)), exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


@contextmanager
def database_session(path=None):
    """Agrupa operaciones en una transacción y siempre cierra la conexión."""
    connection = connect_database(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def create_tables(path=None):
    """Crea las tablas e índices definidos en el esquema SQL del proyecto."""
    with database_session(path) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def save_telemetry(record, path=None, received_at=None):
    """Guarda una lectura una sola vez y registra sus eventos asociados."""
    required = ("event_id", "device_id", "captured_at")
    missing = [key for key in required if not record.get(key)]
    if missing:
        raise ValueError("A la telemetría le faltan campos obligatorios: " + ", ".join(missing))

    clock_synced = int(record.get("clock_synced", 0))
    backend_received_at = received_at or _utc_now()
    # Si el reloj del dispositivo no es confiable, se usa la hora de recepción.
    captured_at = record["captured_at"] if clock_synced else backend_received_at

    with database_session(path) as connection:
        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO telemetry (
                event_id, device_id, captured_at, received_at,
                clock_synced,
                temperature_c, humidity_pct, gas_raw, motion,
                distance_cm, alarm, fan, monitoring_enabled,
                hazards_json, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["event_id"],
                record["device_id"],
                captured_at,
                backend_received_at,
                clock_synced,
                record.get("temperature_c"),
                record.get("humidity_pct"),
                record.get("gas_raw"),
                record.get("motion"),
                record.get("distance_cm"),
                record.get("alarm"),
                record.get("fan"),
                record.get("monitoring_enabled"),
                json.dumps(record.get("hazards", [])),
                json.dumps(record, sort_keys=True),
            ),
        )
        inserted = cursor.rowcount == 1
        if inserted:
            for index, event in enumerate(record.get("events", [])):
                save_event(
                    event_key="%s:%s" % (record["event_id"], index),
                    device_id=record["device_id"],
                    event_type=event["type"],
                    event_value=event["value"],
                    occurred_at=(
                        event["occurred_at"] if clock_synced else backend_received_at
                    ),
                    connection=connection,
                )
        return inserted


def save_event(
    event_key,
    device_id,
    event_type,
    event_value,
    occurred_at=None,
    connection=None,
    path=None,
):
    """Guarda un evento, reutilizando una transacción si ya existe."""
    if connection is not None:
        connection.execute(
            """
            INSERT OR IGNORE INTO events (
                event_key, device_id, event_type, event_value, occurred_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (event_key, device_id, event_type, str(event_value), occurred_at or _utc_now()),
        )
        return

    with database_session(path) as owned_connection:
        save_event(
            event_key,
            device_id,
            event_type,
            event_value,
            occurred_at,
            connection=owned_connection,
        )


def save_command(command_id, device_id, command, value, source="adafruit", path=None):
    """Registra un comando remoto antes de enviarlo al dispositivo."""
    with database_session(path) as connection:
        connection.execute(
            """
            INSERT INTO commands (
                command_id, device_id, command, value_json, source, status, issued_at
            ) VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (
                command_id,
                device_id,
                command,
                json.dumps(value),
                source,
                _utc_now(),
            ),
        )


def acknowledge_command(command_id, status, executed_at=None, path=None):
    """Actualiza el resultado y la hora de ejecución de un comando."""
    with database_session(path) as connection:
        cursor = connection.execute(
            """
            UPDATE commands
            SET status = ?, executed_at = ?
            WHERE command_id = ?
            """,
            (status, executed_at or _utc_now(), command_id),
        )
        return cursor.rowcount == 1


def get_recent_telemetry(limit=30, path=None):
    """Recupera las lecturas más recientes para el historial y el panel."""
    with database_session(path) as connection:
        rows = connection.execute(
            """
            SELECT event_id, device_id, captured_at, clock_synced, temperature_c,
                   humidity_pct, gas_raw, motion, distance_cm, alarm, fan,
                   monitoring_enabled
            FROM telemetry
            ORDER BY received_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]


def get_events(limit=50, path=None):
    """Recupera los eventos recientes del sistema."""
    with database_session(path) as connection:
        rows = connection.execute(
            """
            SELECT id, device_id, event_type, event_value, occurred_at
            FROM events
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]


def get_commands(limit=30, path=None):
    """Recupera los comandos más recientes y su estado."""
    with database_session(path) as connection:
        rows = connection.execute(
            """
            SELECT command_id, device_id, command, value_json, source,
                   status, issued_at, executed_at
            FROM commands
            ORDER BY issued_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]
