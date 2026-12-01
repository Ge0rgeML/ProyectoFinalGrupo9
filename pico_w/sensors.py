"""Lectura del PIR, HC-SR04, DHT22 y MQ-2 conectados al Pico W."""

import dht
import time
from machine import ADC, Pin, time_pulse_us

import config


class Sensors:
    """Configura los sensores y expone lecturas normalizadas."""

    def __init__(self):
        self.pir = Pin(config.PIR_PIN, Pin.IN)
        self.pir_event = False
        self.pir.irq(trigger=Pin.IRQ_RISING, handler=self._on_motion)

        self.trig = Pin(config.TRIG_PIN, Pin.OUT)
        self.echo = Pin(config.ECHO_PIN, Pin.IN)
        self.trig.value(0)

        self.dht = dht.DHT22(Pin(config.DHT_PIN))
        self.last_dht_read = time.ticks_add(time.ticks_ms(), -2000)
        self.last_temperature = None
        self.last_humidity = None
        self.last_dht_error = None
        self.gas = ADC(Pin(config.GAS_ADC_PIN))

    def _on_motion(self, pin):
        """Registra el flanco del PIR para procesarlo fuera de la interrupción."""
        self.pir_event = True

    def consume_motion_event(self):
        """Entrega y limpia el indicador de movimiento pendiente."""
        detected = self.pir_event
        self.pir_event = False
        return detected

    def read_motion(self):
        """Lee el nivel actual de la salida digital del PIR."""
        return self.pir.value()

    def measure_distance(self):
        """Calcula la distancia en centímetros a partir del pulso ECHO."""
        self.trig.value(0)
        time.sleep_us(2)
        self.trig.value(1)
        time.sleep_us(10)
        self.trig.value(0)

        try:
            duration = time_pulse_us(self.echo, 1, 30000)
        except OSError:
            return None

        if duration < 0:
            return None
        return (duration * 0.0343) / 2

    def read_environment(self):
        """Lee DHT22 cada dos segundos y MQ-2 en cada ciclo."""
        temperature = self.last_temperature
        humidity = self.last_humidity
        error = self.last_dht_error
        now = time.ticks_ms()
        # El DHT22 requiere espaciar sus mediciones; se reutiliza el último valor.
        if time.ticks_diff(now, self.last_dht_read) >= 2000:
            self.last_dht_read = now
            try:
                self.dht.measure()
                temperature = self.dht.temperature()
                humidity = self.dht.humidity()
                self.last_temperature = temperature
                self.last_humidity = humidity
                self.last_dht_error = None
                error = None
            except OSError as exception:
                temperature = None
                humidity = None
                error = str(exception)
                self.last_dht_error = error

        return {
            "temperature_c": temperature,
            "humidity_pct": humidity,
            "gas_raw": self.gas.read_u16(),
            "sensor_error": error,
        }
