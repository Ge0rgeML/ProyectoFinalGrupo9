"""Pruebas del estado inicial y la salida del relé del ventilador."""

import importlib
import sys
import types
import unittest
from unittest.mock import patch


class FakePin:
    OUT = 1
    instances = []

    def __init__(self, pin, mode=None):
        self.pin = pin
        self.current_value = None
        self.instances.append(self)

    def value(self, new_value=None):
        if new_value is not None:
            self.current_value = new_value
        return self.current_value


class FakePWM:
    def __init__(self, pin):
        self.pin = pin

    def duty_u16(self, _value):
        pass

    def freq(self, _value):
        pass


class FanActuatorTests(unittest.TestCase):
    def test_relay_is_off_at_start_and_tracks_fan_state(self):
        FakePin.instances = []
        machine = types.ModuleType("machine")
        machine.Pin = FakePin
        machine.PWM = FakePWM
        config = types.ModuleType("config")
        config.LED_PIN = 2
        config.BUZZER_PIN = 19
        config.FAN_RELAY_PIN = 20

        with patch.dict(sys.modules, {"machine": machine, "config": config}):
            sys.modules.pop("actuators", None)
            actuator_module = importlib.import_module("actuators")
            actuators = actuator_module.Actuators()
            relay = next(pin for pin in FakePin.instances if pin.pin == 20)

            self.assertEqual(relay.value(), 0)
            actuators.set_fan(True)
            self.assertEqual(relay.value(), 1)
            actuators.set_fan(False)
            self.assertEqual(relay.value(), 0)

        sys.modules.pop("actuators", None)


if __name__ == "__main__":
    unittest.main()
