"""Cliente MQTT del dispositivo con TLS, cola de telemetría y confirmaciones."""

import errno
import json
import ssl
import time

from mqtt import MQTTClient, MQTTException, pem_certificate_to_der

import config
import storage


class BrokerMQTTClient:
    """Adapta el cliente MQTT ligero al flujo de MineGuard."""

    def __init__(self, message_handler):
        self.message_handler = message_handler
        self.client = None
        self.connected = False
        self.last_ping = time.ticks_ms()

    def connect(self):
        """Abre la sesión TLS, suscribe comandos y anuncia el estado en línea."""
        client = MQTTClient(
            client_id=config.DEVICE_ID,
            server=config.MQTT_HOST,
            port=config.MQTT_PORT,
            user=config.MQTT_USERNAME,
            password=config.MQTT_PASSWORD,
            keepalive=60,
            ssl=True,
            ssl_params={
                "server_hostname": config.MQTT_HOST,
                "cert_reqs": ssl.CERT_REQUIRED,
                "cadata": pem_certificate_to_der(config.MQTT_CA_CERT),
            },
        )
        self.client = client
        client.set_callback(self._on_message)
        client.set_last_will(
            (config.MQTT_BASE_TOPIC + "/status").encode(),
            b"offline",
            retain=True,
        )
        try:
            client.connect(timeout=10)
            self.connected = True
            client.subscribe(
                (config.MQTT_BASE_TOPIC + "/commands").encode(),
                qos=1,
            )
            client.subscribe(
                (config.MQTT_BASE_TOPIC + "/telemetry/ack").encode(),
                qos=1,
            )
            client.publish(
                (config.MQTT_BASE_TOPIC + "/status").encode(),
                b"online",
                retain=True,
            )
        except (OSError, MQTTException, ValueError):
            self.connected = False
            if client.sock is not None:
                try:
                    client.sock.close()
                except OSError:
                    pass
            raise
        self.last_ping = time.ticks_ms()
        print("Conexión al broker MQTT establecida mediante TLS.")

    def _on_message(self, topic, payload):
        self.message_handler(topic.decode(), payload)

    def publish_telemetry(self, record):
        """Publica una lectura con su contenido JSON."""
        if not self.connected:
            raise OSError("La conexión con el broker MQTT no está activa.")
        payload = json.dumps(record).encode()
        self.client.publish(
            (config.MQTT_BASE_TOPIC + "/telemetry").encode(),
            payload,
        )

    def publish_command_ack(self, acknowledgement):
        """Confirma al backend el resultado de un comando remoto."""
        if not self.connected:
            raise OSError("La conexión con el broker MQTT no está activa.")
        self.client.publish(
            (config.MQTT_BASE_TOPIC + "/commands/ack").encode(),
            json.dumps(acknowledgement).encode(),
            qos=1,
        )

    def check_messages(self):
        """Procesa mensajes entrantes y envía un ping periódico."""
        if not self.connected:
            return
        try:
            self.client.check_msg()
        except OSError as error:
            no_data_errors = (
                getattr(errno, "EAGAIN", 11),
                getattr(errno, "EWOULDBLOCK", 11),
            )
            if error.args and error.args[0] in no_data_errors:
                return
            self.connected = False
            raise

        now = time.ticks_ms()
        if time.ticks_diff(now, self.last_ping) >= 25000:
            self.client.ping()
            self.last_ping = now

    def acknowledge_telemetry(self, event_id):
        """Retira de la cola local la lectura confirmada por el backend."""
        return storage.acknowledge(event_id)

    def disconnect(self):
        if self.connected and self.client is not None:
            self.client.publish(
                (config.MQTT_BASE_TOPIC + "/status").encode(),
                b"offline",
                retain=True,
            )
            self.client.disconnect()
        self.connected = False
