"""Control de la alarma visual/sonora y del relé del extractor."""

from machine import Pin, PWM

import config


class Actuators:
    """Agrupa las salidas GPIO para mantenerlas sincronizadas con la lógica."""

    def __init__(self):
        self.led = Pin(config.LED_PIN, Pin.OUT)
        self.buzzer = PWM(Pin(config.BUZZER_PIN))
        self.fan_relay = Pin(config.FAN_RELAY_PIN, Pin.OUT)
        self.led.value(0)
        self.buzzer.duty_u16(0)
        self.fan_relay.value(0)

    def set_alarm(self, active):
        """Enciende o apaga juntos el LED y el buzzer de alarma."""
        self.led.value(1 if active else 0)
        if active:
            self.buzzer.freq(1000)
            self.buzzer.duty_u16(32768)
        else:
            self.buzzer.duty_u16(0)

    def set_fan(self, active):
        """Conmuta el relé que representa el extractor en el circuito."""
        self.fan_relay.value(1 if active else 0)
