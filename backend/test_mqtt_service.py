"""Pruebas del flujo MQTT, la integración con Adafruit y los comandos."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from backend import config
from backend.database import create_tables, get_commands, get_recent_telemetry
from backend.mqtt_service import MQTTService


class FakeClient:
    def __init__(self):
        self.published = []

    def username_pw_set(self, username, password):
        pass

    def tls_set(self):
        pass

    def reconnect_delay_set(self, min_delay, max_delay):
        pass

    def publish(self, topic, payload, qos):
        self.published.append((topic, payload, qos))
        return SimpleNamespace(rc=0)


class FakeMessage:
    def __init__(self, topic, payload):
        self.topic = topic
        self.payload = payload


class MQTTServiceTests(unittest.TestCase):
    """Comprueba el puente con clientes MQTT simulados y una BD temporal."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = str(Path(self.temp_dir.name) / "bridge-test.db")
        self.database_path_patch = patch.object(
            config,
            "DATABASE_PATH",
            self.database_path,
        )
        self.database_path_patch.start()
        create_tables()

        self.clients = []

        def create_fake_client(**kwargs):
            client = FakeClient()
            self.clients.append(client)
            return client

        self.client_patch = patch(
            "backend.mqtt_service.mqtt.Client",
            side_effect=create_fake_client,
        )
        self.client_patch.start()
        self.service = MQTTService()

    def tearDown(self):
        self.client_patch.stop()
        self.database_path_patch.stop()
        self.temp_dir.cleanup()

    def test_device_telemetry_is_stored_acknowledged_and_forwarded(self):
        record = {
            "event_id": "device-1-boot-1",
            "device_id": config.DEVICE_ID,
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

        self.service._handle_telemetry(record)

        self.assertEqual(len(get_recent_telemetry()), 1)
        self.assertEqual(
            self.clients[0].published[0][0],
            config.MQTT_BASE_TOPIC + "/telemetry/ack",
        )
        self.assertIn(
            config.AIO_USERNAME + "/feeds/temperature",
            [published[0] for published in self.clients[1].published],
        )

    def test_dashboard_command_is_logged_and_acknowledged(self):
        message = FakeMessage(
            config.AIO_USERNAME + "/feeds/fan-control",
            b"on",
        )
        self.service.on_adafruit_message(None, None, message)

        sent_topic, sent_payload, _qos = self.clients[0].published[0]
        command = json.loads(sent_payload)
        self.assertEqual(sent_topic, config.MQTT_BASE_TOPIC + "/commands")
        self.assertEqual(command["command"], "fan")
        self.assertEqual(get_commands()[0]["status"], "pending")

        acknowledgement = {
            "command_id": command["command_id"],
            "command": "fan",
            "status": "executed",
            "executed_at": "2026-11-29T20:01:00Z",
            "clock_synced": 1,
        }
        self.service.adafruit_connected = True
        self.service.on_broker_message(
            None,
            None,
            FakeMessage(
                config.MQTT_BASE_TOPIC + "/commands/ack",
                json.dumps(acknowledgement).encode(),
            ),
        )

        self.assertEqual(get_commands()[0]["status"], "executed")
        self.assertEqual(
            get_commands()[0]["executed_at"],
            acknowledgement["executed_at"],
        )
        aio_topics = [published[0] for published in self.clients[1].published]
        self.assertNotIn(config.AIO_USERNAME + "/feeds/command-status", aio_topics)

    def test_dashboard_security_mode_accepts_spanish_values(self):
        for dashboard_value, expected_value in (
            (b"armar", "on"),
            (b"desarmar", "off"),
        ):
            with self.subTest(dashboard_value=dashboard_value):
                message = FakeMessage(
                    config.AIO_USERNAME + "/feeds/security-mode",
                    dashboard_value,
                )
                self.service.on_adafruit_message(None, None, message)

                _topic, payload, _qos = self.clients[0].published[-1]
                command = json.loads(payload)
                self.assertEqual(command["command"], "monitoring")
                self.assertEqual(command["value"], expected_value)

    def test_unsynced_device_command_ack_uses_backend_time(self):
        self.service.on_adafruit_message(
            None,
            None,
            FakeMessage(config.AIO_USERNAME + "/feeds/fan-control", b"on"),
        )
        command = get_commands()[0]
        backend_time = "2026-12-01T16:55:00+00:00"
        acknowledgement = {
            "command_id": command["command_id"],
            "command": "fan",
            "status": "executed",
            "executed_at": "2026-12-01T16:51:38Z",
            "clock_synced": 0,
        }

        with patch("backend.database._utc_now", return_value=backend_time):
            self.service.on_broker_message(
                None,
                None,
                FakeMessage(
                    config.MQTT_BASE_TOPIC + "/commands/ack",
                    json.dumps(acknowledgement).encode(),
                ),
            )

        self.assertEqual(get_commands()[0]["executed_at"], backend_time)


if __name__ == "__main__":
    unittest.main()
