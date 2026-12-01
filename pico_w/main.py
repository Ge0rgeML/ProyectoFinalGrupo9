"""Coordina sensores, respuesta local, MQTT y telemetría de MineGuard."""

import json
import time
import urandom
import uasyncio as asyncio
from machine import Pin

import config
import storage
from actuators import Actuators
from mqtt import MQTTException
from mqtt_client import BrokerMQTTClient
from ntp_sync import set_simulator_clock, synchronize_clock
from security import Security
from sensors import Sensors
from wifi import connect_wifi


def timestamp_utc():
    """Formatea el reloj del dispositivo como una marca UTC ISO 8601."""
    parts = time.gmtime()
    return "%04d-%02d-%02dT%02d:%02d:%02dZ" % (
        parts[0], parts[1], parts[2], parts[3], parts[4], parts[5]
    )


def parse_bool(value):
    """Convierte los valores admitidos por MQTT a un booleano."""
    if isinstance(value, bool):
        return value
    if value in (1, "1", "on", "ON", "armed", "ARMED"):
        return True
    if value in (0, "0", "off", "OFF", "disarmed", "DISARMED"):
        return False
    raise ValueError("Se esperaba un booleano o un valor on/off o armed/disarmed")


class MineGuard:
    """Mantiene el estado y coordina las tareas principales del dispositivo."""

    def __init__(self, clock_synced):
        self.switch = Pin(config.SWITCH_PIN, Pin.IN)
        self.last_switch_value = self.switch.value()
        self.remote_monitoring = None
        self.remote_fan = False
        self.monitoring_enabled = bool(self.last_switch_value)
        self.sensors = Sensors()
        self.actuators = Actuators()
        self.security = Security()
        self.mqtt = BrokerMQTTClient(self.handle_mqtt_message)
        self.clock_synced = clock_synced
        self.clock_ready = clock_synced
        self.ntp_hosts = (
            "pool.ntp.org",
            "time.cloudflare.com",
            "time.google.com",
        )
        self.ntp_host_index = 0
        self.sequence = 0
        self.boot_id = urandom.getrandbits(32)
        self.pending_events = []
        self.previous_alarm = None
        self.previous_fan = None
        self.previous_hazards = ()
        self.last_telemetry = time.ticks_ms()
        self.last_pending_send = time.ticks_ms()
        self.last_connect_attempt = time.ticks_add(time.ticks_ms(), -5000)

    def _event(self, event_type, value):
        """Añade un cambio de estado para incluirlo en la siguiente telemetría."""
        self.pending_events.append({
            "type": event_type,
            "value": value,
            "occurred_at": timestamp_utc(),
        })

    def handle_mqtt_message(self, topic, payload):
        """Procesa confirmaciones de telemetría y comandos del backend."""
        if topic == config.MQTT_BASE_TOPIC + "/telemetry/ack":
            try:
                acknowledgement = json.loads(payload.decode())
                self.mqtt.acknowledge_telemetry(acknowledgement["event_id"])
            except (ValueError, KeyError) as error:
                print("Confirmación de telemetría no válida:", error)
            return

        try:
            command = json.loads(payload.decode())
            command_id = command["command_id"]
            name = command["command"]
            value = command["value"]
            if name == "monitoring":
                self.remote_monitoring = parse_bool(value)
            elif name == "fan":
                self.remote_fan = parse_bool(value)
            else:
                raise ValueError("Comando no compatible: " + str(name))
            sample = self.read_inputs()
            status = "executed"
            if name == "fan" and not self.remote_fan and sample["fan"]:
                status = "blocked_by_safety"
            acknowledgement = {
                "command_id": command_id,
                "command": name,
                "value": value,
                "status": status,
                "executed_at": timestamp_utc(),
                "clock_synced": int(self.clock_synced),
            }
            self.mqtt.publish_command_ack(acknowledgement)
            command_label = {"monitoring": "monitoreo", "fan": "ventilador"}.get(
                name, name
            )
            status_label = {
                "executed": "ejecutado",
                "blocked_by_safety": "bloqueado por seguridad",
            }.get(status, status)
            print("Resultado del comando remoto:", command_label, status_label)
        except (ValueError, KeyError, OSError) as error:
            print("Comando remoto rechazado:", error)

    def read_inputs(self):
        """Lee sensores, calcula riesgos y actualiza los actuadores."""
        physical_switch = self.switch.value()
        if physical_switch != self.last_switch_value:
            # Un cambio local devuelve la autoridad del monitoreo al interruptor.
            self.remote_monitoring = None
            self.last_switch_value = physical_switch
            self._event("local_control", "switch_changed")

        self.monitoring_enabled = (
            bool(physical_switch)
            if self.remote_monitoring is None
            else self.remote_monitoring
        )
        motion_event = self.sensors.consume_motion_event()
        movement = int(bool(self.sensors.read_motion() or motion_event))
        distance = self.sensors.measure_distance()
        environment = self.sensors.read_environment()
        hazards = self.security.environmental_hazards(
            environment["temperature_c"],
            environment["gas_raw"],
            environment["sensor_error"],
        )

        # Los riesgos ambientales siempre activan la alarma, incluso desarmado.
        alarm = self.security.should_activate_alarm(
            self.monitoring_enabled,
            movement,
            distance,
            hazards,
        )
        fan = self.security.should_run_fan(hazards, self.remote_fan)
        self.actuators.set_alarm(alarm)
        self.actuators.set_fan(fan)

        if alarm != self.previous_alarm:
            self._event("alarm", "on" if alarm else "off")
            self.previous_alarm = alarm
        if fan != self.previous_fan:
            self._event("fan", "on" if fan else "off")
            self.previous_fan = fan
        if tuple(hazards) != self.previous_hazards:
            self._event("hazards", ",".join(hazards) if hazards else "clear")
            self.previous_hazards = tuple(hazards)

        if environment["sensor_error"]:
            print("Falló la lectura del DHT22:", environment["sensor_error"])

        return {
            "motion": movement,
            "distance_cm": round(distance, 2) if distance is not None else None,
            "temperature_c": environment["temperature_c"],
            "humidity_pct": environment["humidity_pct"],
            "gas_raw": environment["gas_raw"],
            "alarm": int(alarm),
            "fan": int(fan),
            "monitoring_enabled": int(self.monitoring_enabled),
            "hazards": hazards,
            "events": self.pending_events,
            "sensor_error": environment["sensor_error"],
        }

    def enqueue_telemetry(self, sample):
        """Asigna un ID único y guarda la muestra en la cola local."""
        self.sequence += 1
        record = {
            "event_id": "%s-%s-%s-%s" % (
                config.DEVICE_ID,
                self.boot_id,
                int(time.time()),
                self.sequence,
            ),
            "device_id": config.DEVICE_ID,
            "captured_at": timestamp_utc(),
            "clock_synced": int(self.clock_synced),
        }
        record.update(sample)
        try:
            storage.enqueue(record)
        except (OSError, ValueError) as error:
            print("Falló el guardado en la cola local:", error)
            return
        self.pending_events = []

    def send_pending_telemetry(self):
        """Envía el registro pendiente más antiguo cuando MQTT está conectado."""
        if not self.mqtt.connected:
            return
        now = time.ticks_ms()
        if time.ticks_diff(now, self.last_pending_send) < 5000:
            return
        pending = storage.read_pending()
        if pending:
            self.mqtt.publish_telemetry(pending[0])
            self.last_pending_send = now

    async def sensor_task(self):
        """Lee entradas cada segundo y programa telemetría periódica."""
        while True:
            sample = self.read_inputs()
            now = time.ticks_ms()
            if time.ticks_diff(now, self.last_telemetry) >= config.TELEMETRY_INTERVAL_MS:
                self.enqueue_telemetry(sample)
                self.last_telemetry = now
            try:
                self.send_pending_telemetry()
            except OSError as error:
                self.mqtt.connected = False
                print("Falló la publicación de telemetría; se reintentará:", error)
            except ValueError as error:
                print("No se pudieron decodificar datos de la cola local:", error)
            await asyncio.sleep_ms(config.READ_INTERVAL_MS)

    async def mqtt_task(self):
        """Conecta MQTT, atiende mensajes y mantiene la sesión activa."""
        while True:
            if not self.clock_ready:
                await asyncio.sleep_ms(250)
                continue

            now = time.ticks_ms()
            if not self.mqtt.connected and time.ticks_diff(
                now, self.last_connect_attempt
            ) >= 5000:
                self.last_connect_attempt = now
                try:
                    self.mqtt.connect()
                except (OSError, MQTTException, ValueError) as error:
                    print(
                        "Falló la conexión MQTT; la protección local sigue activa:",
                        type(error).__name__,
                        repr(error),
                    )
            elif self.mqtt.connected:
                try:
                    self.mqtt.check_messages()
                except (OSError, MQTTException) as error:
                    print("Se perdió MQTT; se intentará reconectar:", error)
            await asyncio.sleep_ms(100)

    async def clock_sync_task(self):
        """Prueba servidores NTP en secuencia sin detener la protección local."""
        while not self.clock_ready:
            host = self.ntp_hosts[self.ntp_host_index]
            self.ntp_host_index = (self.ntp_host_index + 1) % len(self.ntp_hosts)
            try:
                await synchronize_clock(host)
                self.clock_synced = True
                self.clock_ready = True
                print("Hora sincronizada por NTP usando", host, timestamp_utc())
                return
            except (OSError, ValueError) as error:
                print("Falló la sincronización NTP con", host, ":", error, "- reintentando")
            await asyncio.sleep_ms(10000)


async def main():
    """Inicializa la red y ejecuta las tareas concurrentes del dispositivo."""
    config.validate()
    wlan = connect_wifi()
    if wlan is None:
        print("Se inicia la protección local sin Wi-Fi.")

    app = MineGuard(False)
    use_simulator_time = bool(config.SIMULATOR_UTC_TIME)
    if use_simulator_time:
        set_simulator_clock(config.SIMULATOR_UTC_TIME)
        app.clock_ready = True
        print("Reloj de Wokwi ajustado con hora UTC local:", timestamp_utc(), "- sin sincronización NTP")

    print("MineGuard listo: la respuesta local ante riesgos está activa.")
    tasks = [app.sensor_task(), app.mqtt_task()]
    if wlan is not None and not use_simulator_time:
        tasks.append(app.clock_sync_task())
    await asyncio.gather(*tasks)


asyncio.run(main())
