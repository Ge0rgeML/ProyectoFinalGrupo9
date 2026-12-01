
"""Configuración del puente MQTT, Adafruit IO y la base SQLite."""

import os


MQTT_BROKER_HOST = os.getenv("MQTT_BROKER_HOST", "")
MQTT_BROKER_PORT = int(os.getenv("MQTT_BROKER_PORT", "8883"))
MQTT_BACKEND_USERNAME = os.getenv("MQTT_BACKEND_USERNAME", "")
MQTT_BACKEND_PASSWORD = os.getenv("MQTT_BACKEND_PASSWORD", "")

AIO_HOST = os.getenv("AIO_HOST", "io.adafruit.com")
AIO_PORT = int(os.getenv("AIO_PORT", "8883"))
AIO_USERNAME = os.getenv("AIO_USERNAME", "GeorgeMen")
AIO_KEY = os.getenv("AIO_KEY", "")

DEVICE_ID = os.getenv("DEVICE_ID", "mineguard-pico-01")
MQTT_BASE_TOPIC = "mineguard/" + DEVICE_ID
DATABASE_PATH = os.getenv(
    "MINEGUARD_DATABASE_PATH",
    os.path.join(os.path.dirname(os.path.dirname(__file__)), "database", "mineguard.db"),
)
AIO_PUBLISH_INTERVAL_SECONDS = 20


def validate():
    """Comprueba que las credenciales necesarias estén en el entorno."""
    required = {
        "MQTT_BROKER_HOST": MQTT_BROKER_HOST,
        "MQTT_BACKEND_USERNAME": MQTT_BACKEND_USERNAME,
        "MQTT_BACKEND_PASSWORD": MQTT_BACKEND_PASSWORD,
        "AIO_KEY": AIO_KEY,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise RuntimeError(
            "Configura estas credenciales como variables de entorno: "
            + ", ".join(missing)
        )
