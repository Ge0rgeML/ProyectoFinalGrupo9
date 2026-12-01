"""Pruebas del formato MQTT y la conversión de certificados TLS."""

import unittest
from unittest.mock import patch

from mqtt import MQTTClient, MQTTException, pem_certificate_to_der


class FakeSocket:
    def __init__(self, response=b"\x20\x02\x00\x00"):
        self.writes = []
        self.timeout = None
        self.response = bytearray(response)

    def settimeout(self, timeout):
        self.timeout = timeout

    def connect(self, address):
        self.address = address

    def write(self, data, length=None):
        self.writes.append(bytes(data if length is None else data[:length]))

    def read(self, length):
        result = self.response[:length]
        del self.response[:length]
        return bytes(result)

    def setblocking(self, blocking):
        pass

    def close(self):
        pass


class MQTTConnectPacketTests(unittest.TestCase):
    """Comprueba paquetes de conexión, autenticación y respuestas del broker."""

    def test_connect_packet_has_valid_mqtt_311_variable_header_and_auth(self):
        fake_socket = FakeSocket()
        with patch("mqtt.socket.socket", return_value=fake_socket), patch(
            "mqtt.socket.getaddrinfo",
            return_value=[(None, None, None, None, ("broker.example", 8883))],
        ):
            client = MQTTClient(
                client_id="mineguard-device",
                server="broker.example",
                port=8883,
                user="device-user",
                password="test-password",
                keepalive=60,
            )
            client.connect(timeout=5)

        packet = b"".join(fake_socket.writes)
        remaining_length = packet[1]
        body = packet[2:]

        self.assertEqual(len(body), remaining_length)
        self.assertEqual(body[:10], b"\x00\x04MQTT\x04\xC2\x00\x3C")
        self.assertEqual(body[10:12], b"\x00\x10")
        self.assertEqual(body[12:28], b"mineguard-device")

    def test_subscription_refusal_reports_topic_and_suback(self):
        fake_socket = FakeSocket(response=b"\x90\x03\x00\x01\x80")
        client = MQTTClient(
            client_id="mineguard-device",
            server="broker.example",
            user="device-user",
            password="test-password",
        )
        client.sock = fake_socket
        client.set_callback(lambda topic, message: None)

        with self.assertRaisesRegex(
            MQTTException,
            "tema=mineguard/device/commands, SUBACK=03000180, código=128",
        ):
            client.subscribe("mineguard/device/commands")

    def test_connection_refusal_reports_connack_bytes(self):
        fake_socket = FakeSocket(response=b"\x20\x02\x00\x80")
        with patch("mqtt.socket.socket", return_value=fake_socket), patch(
            "mqtt.socket.getaddrinfo",
            return_value=[(None, None, None, None, ("broker.example", 8883))],
        ):
            client = MQTTClient(
                client_id="mineguard-device",
                server="broker.example",
                port=8883,
                user="device-user",
                password="test-password",
            )
            with self.assertRaisesRegex(
                MQTTException, "CONNACK=20020080, código=128"
            ):
                client.connect(timeout=5)


class CertificateTests(unittest.TestCase):
    """Comprueba la decodificación de certificados PEM usados por TLS."""

    def test_pem_certificate_is_decoded_to_der(self):
        pem = (
            "-----BEGIN CERTIFICATE-----\r\n"
            "MAMCAQE=\r\n"
            "-----END CERTIFICATE-----\r\n"
        )
        self.assertEqual(
            pem_certificate_to_der(pem),
            b"\x30\x03\x02\x01\x01",
        )

    def test_pem_certificate_accepts_escaped_newlines(self):
        pem = "-----BEGIN CERTIFICATE-----\\nMAMCAQE=\\n-----END CERTIFICATE-----"
        self.assertEqual(
            pem_certificate_to_der(pem),
            b"\x30\x03\x02\x01\x01",
        )


if __name__ == "__main__":
    unittest.main()
