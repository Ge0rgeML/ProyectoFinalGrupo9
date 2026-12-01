"""Puente de mensajes entre EMQX, SQLite y Adafruit IO."""

import json
import threading
import time
import uuid

import paho.mqtt.client as mqtt

from . import config
from .database import (
    acknowledge_command,
    get_recent_telemetry,
    save_command,
    save_telemetry,
)


class MQTTService:
    """Gestiona conexiones, persistencia, canales de datos y comandos remotos."""

    def __init__(self):
        self.broker_connected = False
        self.adafruit_connected = False
        self.broker_ready = threading.Event()
        self.adafruit_ready = threading.Event()
        self.last_aio_publish = 0.0
        self.monitoring = False
        self.broker = self._create_client(
            "mineguard-backend",
            config.MQTT_BACKEND_USERNAME,
            config.MQTT_BACKEND_PASSWORD,
        )
        self.adafruit = self._create_client("mineguard-aio-bridge", config.AIO_USERNAME, config.AIO_KEY)
        self.broker.on_connect = self.on_broker_connect
        self.broker.on_message = self.on_broker_message
        self.broker.on_disconnect = self.on_broker_disconnect
        self.adafruit.on_connect = self.on_adafruit_connect
        self.adafruit.on_message = self.on_adafruit_message
        self.adafruit.on_disconnect = self.on_adafruit_disconnect

    @staticmethod
    def _create_client(client_id, username, password):
        """Crea un cliente MQTT autenticado y protegido con TLS."""
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
        )
        client.username_pw_set(username, password)
        client.tls_set()
        client.reconnect_delay_set(min_delay=1, max_delay=30)
        return client

    def connect(self):
        """Conecta ambos servicios y espera la confirmación de conexión."""
        config.validate()
        print("Conectando el backend al broker MQTT y a Adafruit IO mediante TLS...")
        self.broker.connect(config.MQTT_BROKER_HOST, config.MQTT_BROKER_PORT, keepalive=60)
        self.adafruit.connect(config.AIO_HOST, config.AIO_PORT, keepalive=60)
        self.broker.loop_start()
        self.adafruit.loop_start()

        if not self.broker_ready.wait(timeout=15):
            raise TimeoutError("El broker MQTT no confirmó la conexión.")
        if not self.adafruit_ready.wait(timeout=15):
            raise TimeoutError("Adafruit IO no confirmó la conexión.")
        if not self.broker_connected or not self.adafruit_connected:
            raise ConnectionError("El puente MQTT no pudo conectarse a ambos servicios.")

    def on_broker_connect(self, client, _userdata, _flags, reason_code, _properties):
        """Suscribe el backend a lecturas y confirmaciones del dispositivo."""
        self.broker_connected = reason_code == 0
        self.broker_ready.set()
        if not self.broker_connected:
            print("Conexión al broker MQTT rechazada:", reason_code)
            return

        topic = config.MQTT_BASE_TOPIC
        client.subscribe(topic + "/telemetry", qos=1)
        client.subscribe(topic + "/commands/ack", qos=1)
        print("Suscrito a los temas MQTT de telemetría y confirmación de comandos.")

    def on_adafruit_connect(self, client, _userdata, _flags, reason_code, _properties):
        """Suscribe los controles y refresca el panel con la última lectura."""
        self.adafruit_connected = reason_code == 0
        self.adafruit_ready.set()
        if not self.adafruit_connected:
            print("Conexión a Adafruit IO rechazada:", reason_code)
            return

        prefix = config.AIO_USERNAME + "/feeds/"
        client.subscribe(prefix + "security-mode", qos=1)
        client.subscribe(prefix + "fan-control", qos=1)
        print("Suscrito a los canales de comandos del panel de Adafruit IO.")
        latest = get_recent_telemetry(limit=1)
        if latest:
            try:
                self._publish_to_adafruit(latest[0], force=True)
            except ConnectionError as error:
                print("No se pudo actualizar el panel de Adafruit:", error)

    def on_broker_disconnect(
        self, _client, _userdata, _disconnect_flags, reason_code, _properties
    ):
        self.broker_connected = False
        print("Se desconectó el broker MQTT:", reason_code)

    def on_adafruit_disconnect(
        self, _client, _userdata, _disconnect_flags, reason_code, _properties
    ):
        self.adafruit_connected = False
        print("Se desconectó Adafruit IO:", reason_code)

    def _publish(self, client, topic, payload, qos=1):
        result = client.publish(topic, payload, qos=qos)
        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError("Falló la publicación MQTT en el tema " + topic)

    def on_broker_message(self, _client, _userdata, message):
        try:
            payload = json.loads(message.payload.decode("utf-8"))
            if message.topic == config.MQTT_BASE_TOPIC + "/telemetry":
                self._handle_telemetry(payload)
            elif message.topic == config.MQTT_BASE_TOPIC + "/commands/ack":
                self._handle_command_ack(payload)
        except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
            print("Mensaje MQTT inválido del dispositivo:", error)

    def _handle_telemetry(self, payload):
        """Persiste la lectura, la confirma y luego actualiza Adafruit IO."""
        inserted = save_telemetry(payload)
        # La Pico solo debe retirar la muestra local después de guardarla en SQLite.
        acknowledgement = json.dumps({"event_id": payload["event_id"]})
        self._publish(
            self.broker,
            config.MQTT_BASE_TOPIC + "/telemetry/ack",
            acknowledgement,
        )
        if inserted:
            try:
                self._publish_to_adafruit(payload)
            except ConnectionError as error:
                print("Telemetría guardada localmente; falló su publicación en Adafruit:", error)
            if self.monitoring:
                print(
                    "[%s] temperatura=%s C gas_ADC=%s movimiento=%s alarma=%s ventilador=%s"
                    % (
                        payload["captured_at"],
                        payload.get("temperature_c"),
                        payload.get("gas_raw"),
                        payload.get("motion"),
                        payload.get("alarm"),
                        payload.get("fan"),
                    )
                )

    def _publish_to_adafruit(self, payload, force=False):
        """Actualiza los canales de Adafruit respetando el intervalo configurado."""
        now = time.monotonic()
        if (
            not force
            and now - self.last_aio_publish < config.AIO_PUBLISH_INTERVAL_SECONDS
        ):
            return

        feeds = {
            "temperature": payload.get("temperature_c"),
            "humidity": payload.get("humidity_pct"),
            "gas": payload.get("gas_raw"),
            "motion": payload.get("motion"),
            "distance": payload.get("distance_cm"),
            "alarm": payload.get("alarm"),
            "fan-state": payload.get("fan"),
            "monitoring-state": payload.get("monitoring_enabled"),
        }
        prefix = config.AIO_USERNAME + "/feeds/"
        for feed, value in feeds.items():
            if value is not None:
                self._publish(self.adafruit, prefix + feed, str(value), qos=0)
        self.last_aio_publish = now

    def _handle_command_ack(self, payload):
        """Actualiza en SQLite el resultado confirmado por la Pico."""
        command_id = payload["command_id"]
        status = payload["status"]
        executed_at = (
            payload.get("executed_at")
            if payload.get("clock_synced", 0)
            else None
        )
        if not acknowledge_command(command_id, status, executed_at):
            print("Se recibió confirmación de un comando desconocido:", command_id)
            return

    def on_adafruit_message(self, _client, _userdata, message):
        """Normaliza el valor del panel y lo convierte en un comando MQTT."""
        feed = message.topic.rsplit("/", 1)[-1]
        raw_value = message.payload.decode("utf-8").strip().lower()
        if feed == "security-mode":
            command = "monitoring"
            accepted = {
                "armed": "on",
                "disarmed": "off",
                "armar": "on",
                "desarmar": "off",
                "on": "on",
                "off": "off",
            }
        elif feed == "fan-control":
            command = "fan"
            accepted = {"on": "on", "off": "off"}
        else:
            return

        value = accepted.get(raw_value)
        if value is None:
            print("Se ignoró un comando no compatible del panel:", feed, raw_value)
            return

        command_id = str(uuid.uuid4())
        body = {
            "command_id": command_id,
            "command": command,
            "value": value,
            "issued_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        save_command(command_id, config.DEVICE_ID, command, value)
        try:
            self._publish(
                self.broker,
                config.MQTT_BASE_TOPIC + "/commands",
                json.dumps(body),
            )
        except ConnectionError as error:
            acknowledge_command(command_id, "failed")
            print("No se pudo reenviar el comando del panel:", error)
            return
        command_label = {"monitoring": "monitoreo", "fan": "ventilador"}.get(
            command, command
        )
        value_label = {"on": "encendido", "off": "apagado"}.get(value, value)
        print("Comando del panel reenviado:", command_label, value_label)

    def set_monitoring(self, enabled):
        """Activa o desactiva la impresión de telemetría recibida."""
        self.monitoring = enabled

    def disconnect(self):
        for client in (self.broker, self.adafruit):
            client.disconnect()
            client.loop_stop()
