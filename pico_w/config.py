"""Pines, umbrales y parámetros del firmware; las credenciales vienen de secrets.py."""

try:
    import secrets
except ImportError as error:
    raise RuntimeError(
        "Crea pico_w/secrets.py desde secrets.py.example e ingresa las credenciales locales."
    ) from error

required_settings = (
    "MQTT_BROKER_HOST",
    "MQTT_BROKER_PORT",
    "MQTT_DEVICE_USERNAME",
    "MQTT_DEVICE_PASSWORD",
    "MQTT_CA_CERT",
    "DEVICE_ID",
    "WIFI_SSID",
    "WIFI_PASSWORD",
)
missing_settings = [name for name in required_settings if not hasattr(secrets, name)]
if missing_settings:
    raise RuntimeError(
        "Faltan estos parámetros en pico_w/secrets.py: " + ", ".join(missing_settings)
    )

# Asignación de GPIO para los sensores y actuadores de Wokwi.
PIR_PIN = 27
TRIG_PIN = 5
ECHO_PIN = 18
DHT_PIN = 16
GAS_ADC_PIN = 26

LED_PIN = 2
BUZZER_PIN = 19
FAN_RELAY_PIN = 20
SWITCH_PIN = 14

# Umbrales de seguridad y frecuencias de lectura/publicación.
DISTANCE_LIMIT_CM = 50
GAS_ALERT_THRESHOLD = 32000
TEMPERATURE_ALERT_C = 45.0
READ_INTERVAL_MS = 1000
TELEMETRY_INTERVAL_MS = 15000
SPOOL_PATH = "pending.jsonl"
MAX_PENDING_RECORDS = 100

MQTT_HOST = secrets.MQTT_BROKER_HOST
MQTT_PORT = secrets.MQTT_BROKER_PORT
MQTT_USERNAME = secrets.MQTT_DEVICE_USERNAME
MQTT_PASSWORD = secrets.MQTT_DEVICE_PASSWORD
MQTT_CA_CERT = secrets.MQTT_CA_CERT
DEVICE_ID = secrets.DEVICE_ID
MQTT_BASE_TOPIC = "mineguard/" + DEVICE_ID
WIFI_SSID = secrets.WIFI_SSID
WIFI_PASSWORD = secrets.WIFI_PASSWORD
SIMULATOR_UTC_TIME = getattr(secrets, "SIMULATOR_UTC_TIME", "")


def validate():
    """Verifica que los parámetros privados obligatorios tengan valor."""
    required = {
        "MQTT_BROKER_HOST": MQTT_HOST,
        "MQTT_DEVICE_USERNAME": MQTT_USERNAME,
        "MQTT_DEVICE_PASSWORD": MQTT_PASSWORD,
        "MQTT_CA_CERT": MQTT_CA_CERT,
        "DEVICE_ID": DEVICE_ID,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise RuntimeError(
            "Configura estos valores en pico_w/secrets.py: " + ", ".join(missing)
        )
    if not isinstance(SIMULATOR_UTC_TIME, str):
        raise RuntimeError("SIMULATOR_UTC_TIME debe ser texto en pico_w/secrets.py.")
