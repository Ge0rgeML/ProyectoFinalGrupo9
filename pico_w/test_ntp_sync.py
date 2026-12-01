"""Pruebas de validación y conversión de tiempos NTP y Wokwi."""

import calendar
import struct
import unittest

from ntp_sync import decode_ntp_datetime, simulator_rtc_datetime


class NtpResponseTests(unittest.TestCase):
    """Verifica respuestas UTC aceptadas o rechazadas del servidor NTP."""

    def test_decodes_server_response_to_utc_datetime(self):
        response = bytearray(48)
        response[0] = 0x24
        response[1] = 2
        timestamp = calendar.timegm((2026, 12, 1, 4, 0, 0)) + 2208988800
        struct.pack_into("!I", response, 40, timestamp)

        result = decode_ntp_datetime(response)

        self.assertEqual(result[:6], (2026, 12, 1, 4, 0, 0))

    def test_rejects_unsynchronized_ntp_server(self):
        response = bytearray(48)
        response[0] = 0xE4
        response[1] = 0

        with self.assertRaisesRegex(ValueError, "servidor sincronizado"):
            decode_ntp_datetime(response)


class SimulatorClockTests(unittest.TestCase):
    """Verifica el formato manual de hora y las fechas del RTC simulado."""

    def test_parses_utc_text_into_rtc_datetime(self):
        result = simulator_rtc_datetime("2026-12-01 05:03:59")

        self.assertEqual(result, (2026, 12, 1, 1, 5, 3, 59, 0))

    def test_rejects_invalid_date(self):
        with self.assertRaisesRegex(ValueError, "Fecha u hora de simulación no válida"):
            simulator_rtc_datetime("2026-02-30 05:03:59")

    def test_rejects_unexpected_format(self):
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD HH:MM:SS"):
            simulator_rtc_datetime("2026-12-01T05:03:59Z")


if __name__ == "__main__":
    unittest.main()
