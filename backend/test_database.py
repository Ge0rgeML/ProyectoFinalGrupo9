
"""Pruebas de persistencia, idempotencia y marcas de tiempo de SQLite."""

import tempfile
import unittest
from pathlib import Path

from backend.database import (
    acknowledge_command,
    create_tables,
    get_commands,
    get_events,
    get_recent_telemetry,
    save_command,
    save_telemetry,
)


class DatabaseTests(unittest.TestCase):
    """Valida las operaciones de lectura y escritura de la base de datos."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = str(Path(self.temp_dir.name) / "mineguard-test.db")
        create_tables(self.database_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_saves_telemetry_and_events_once(self):
        record = {
            "event_id": "device-1-100-1",
            "device_id": "device-1",
            "captured_at": "2026-11-29T20:00:00Z",
            "clock_synced": 1,
            "temperature_c": 46.0,
            "humidity_pct": 50.0,
            "gas_raw": 40000,
            "motion": 1,
            "distance_cm": 20.0,
            "alarm": 1,
            "fan": 1,
            "monitoring_enabled": 1,
            "hazards": ["high_temperature"],
            "events": [{
                "type": "alarm",
                "value": "on",
                "occurred_at": "2026-11-29T20:00:00Z",
            }],
        }

        self.assertTrue(save_telemetry(record, path=self.database_path))
        self.assertFalse(save_telemetry(record, path=self.database_path))
        readings = get_recent_telemetry(path=self.database_path)
        self.assertEqual(len(readings), 1)
        self.assertEqual(readings[0]["clock_synced"], 1)
        self.assertEqual(readings[0]["captured_at"], record["captured_at"])
        events = get_events(path=self.database_path)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "alarm")

    def test_uses_backend_receive_time_when_device_clock_is_unsynced(self):
        received_at = "2026-12-01T05:53:00Z"
        record = {
            "event_id": "device-1-100-2",
            "device_id": "device-1",
            "captured_at": "2026-12-01T05:26:41Z",
            "clock_synced": 0,
            "events": [{
                "type": "alarm",
                "value": "off",
                "occurred_at": "2026-12-01T05:26:41Z",
            }],
        }

        self.assertTrue(save_telemetry(
            record,
            path=self.database_path,
            received_at=received_at,
        ))

        readings = get_recent_telemetry(path=self.database_path)
        self.assertEqual(readings[0]["captured_at"], received_at)
        self.assertEqual(readings[0]["clock_synced"], 0)
        events = get_events(path=self.database_path)
        self.assertEqual(events[0]["occurred_at"], received_at)

    def test_records_remote_command_execution(self):
        save_command("command-1", "device-1", "fan", "on", path=self.database_path)

        self.assertTrue(acknowledge_command(
            "command-1",
            "executed",
            "2026-11-29T20:01:00Z",
            path=self.database_path,
        ))
        self.assertFalse(acknowledge_command(
            "unknown-command",
            "executed",
            path=self.database_path,
        ))
        commands = get_commands(path=self.database_path)
        self.assertEqual(commands[0]["status"], "executed")

    def test_rejects_telemetry_without_device_timestamp(self):
        with self.assertRaises(ValueError):
            save_telemetry(
                {"event_id": "event-1", "device_id": "device-1"},
                path=self.database_path,
            )


if __name__ == "__main__":
    unittest.main()
