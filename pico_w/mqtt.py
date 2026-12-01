"""Cliente MQTT ligero con TLS usado por el firmware MicroPython."""

import binascii
import socket
import struct


def pem_certificate_to_der(certificate):
    """Convierte un certificado PEM a DER para el socket TLS de MicroPython."""
    if isinstance(certificate, bytes):
        certificate = certificate.decode()
    certificate = certificate.replace("\\n", "\n")

    begin = "-----BEGIN CERTIFICATE-----"
    end = "-----END CERTIFICATE-----"
    if begin in certificate or end in certificate:
        if begin not in certificate or end not in certificate:
            raise ValueError("El certificado CA tiene marcadores PEM incompletos")
        certificate = certificate.split(begin, 1)[1].split(end, 1)[0]

    certificate = "".join(certificate.split())
    if not certificate:
        raise ValueError("El certificado CA está vacío")
    return binascii.a2b_base64(certificate.encode())


def _as_bytes(value):
    if isinstance(value, str):
        return value.encode()
    return value


class MQTTException(Exception):
    pass


def _encode_len(pkt, sz):
    """Codifica la longitud variable que requiere el formato de paquetes MQTT."""
    i = 1
    while sz > 0x7F:
        pkt[i] = (sz & 0x7F) | 0x80
        sz >>= 7
        i += 1
    pkt[i] = sz
    return i


class MQTTClient:
    """Implementa las operaciones MQTT necesarias para la Pico W."""

    def __init__(
        self,
        client_id,
        server,
        port=0,
        user=None,
        password=None,
        keepalive=0,
        ssl=None,
        ssl_params={},
    ):
        if port == 0:
            port = 8883 if ssl else 1883
        self.client_id = _as_bytes(client_id)
        self.sock = None
        self.server = server
        self.port = port
        self.ssl = ssl
        self.ssl_params = ssl_params
        self.pid = 0
        self.cb = None
        self.user = _as_bytes(user) if user is not None else None
        self.pswd = _as_bytes(password) if password is not None else None
        self.keepalive = keepalive
        self.lw_topic = None
        self.lw_msg = None
        self.lw_qos = 0
        self.lw_retain = False

    def _send_str(self, s):
        s = _as_bytes(s)
        self.sock.write(struct.pack("!H", len(s)))
        self.sock.write(s)

    def _recv_len(self):
        n = 0
        sh = 0
        while 1:
            b = self.sock.read(1)[0]
            n |= (b & 0x7F) << sh
            if not b & 0x80:
                return n
            sh += 7

    def set_callback(self, f):
        self.cb = f

    def set_last_will(self, topic, msg, retain=False, qos=0):
        assert 0 <= qos <= 2
        assert topic
        self.lw_topic = _as_bytes(topic)
        self.lw_msg = _as_bytes(msg)
        self.lw_qos = qos
        self.lw_retain = retain

    def connect(self, clean_session=True, timeout=None):
        """Abre la conexión y negocia el paquete CONNECT con el broker."""
        if self.sock:
            self.sock.close()
        self.sock = socket.socket()
        self.sock.settimeout(timeout)
        addr = socket.getaddrinfo(self.server, self.port)[0][-1]
        self.sock.connect(addr)
        if self.ssl is True:
            # Compatibilidad con el formato ssl=True y ssl_params.
            import ssl

            self.sock = ssl.wrap_socket(self.sock, **self.ssl_params)
        elif self.ssl:
            self.sock = self.ssl.wrap_socket(self.sock, server_hostname=self.server)
        premsg = bytearray(b"\x10\0\0\0\0\0")
        # El encabezado variable incluye protocolo, versión, autenticación y keepalive.
        msg = bytearray(b"\x00\x04MQTT\x04\x02\0\0")

        sz = 10 + 2 + len(self.client_id)
        msg[7] = clean_session << 1
        if self.user:
            sz += 2 + len(self.user) + 2 + len(self.pswd)
            msg[7] |= 0xC0
        if self.keepalive:
            assert self.keepalive < 65536
            msg[8] |= self.keepalive >> 8
            msg[9] |= self.keepalive & 0x00FF
        if self.lw_topic:
            sz += 2 + len(self.lw_topic) + 2 + len(self.lw_msg)
            msg[7] |= 0x4 | (self.lw_qos & 0x1) << 3 | (self.lw_qos & 0x2) << 3
            msg[7] |= self.lw_retain << 5

        i = _encode_len(premsg, sz)

        self.sock.write(premsg, i + 1)
        self.sock.write(msg)

        self._send_str(self.client_id)
        if self.lw_topic:
            self._send_str(self.lw_topic)
            self._send_str(self.lw_msg)
        if self.user:
            self._send_str(self.user)
            self._send_str(self.pswd)
        resp = self.sock.read(4)
        r = -1
        if resp and len(resp) > 3 and resp[0] == 0x20 and resp[1] == 0x02:
            r = resp[3]
            if not r:
                return resp[2] & 1
        raise MQTTException(
            "El broker rechazó CONNECT (CONNACK=%s, código=%d)"
            % (binascii.hexlify(resp).decode(), r)
        )

    def disconnect(self):
        self.sock.write(b"\xe0\0")
        self.sock.close()

    def ping(self):
        self.sock.write(b"\xc0\0")

    def publish(self, topic, msg, retain=False, qos=0):
        """Construye y envía un paquete PUBLISH con el QoS solicitado."""
        topic = _as_bytes(topic)
        msg = _as_bytes(msg)
        pkt = bytearray(b"\x30\0\0\0")
        pkt[0] |= qos << 1 | retain
        sz = 2 + len(topic) + len(msg)
        if qos > 0:
            sz += 2
        assert sz < 2097152
        i = _encode_len(pkt, sz)
        self.sock.write(pkt, i + 1)
        self._send_str(topic)
        if qos > 0:
            self.pid += 1
            pid = self.pid
            struct.pack_into("!H", pkt, 0, pid)
            self.sock.write(pkt, 2)
        self.sock.write(msg)
        if qos == 1:
            while 1:
                op = self.wait_msg()
                if op == 0x40:
                    sz = self.sock.read(1)
                    assert sz == b"\x02"
                    rcv_pid = self.sock.read(2)
                    rcv_pid = rcv_pid[0] << 8 | rcv_pid[1]
                    if pid == rcv_pid:
                        return
        elif qos == 2:
            assert 0

    def _send_subunsub(self, topic, typ, ack_op, ack_n, qos=0):
        """Envía una suscripción o cancelación y espera su confirmación."""
        pkt = bytearray(4)
        pkt[0] = typ
        self.pid += 1
        pid = self.pid
        i = _encode_len(pkt, 4 + len(topic) + (ack_n > 3))
        self.sock.write(pkt, i + 1)
        struct.pack_into("!H", pkt, 0, pid)
        self.sock.write(pkt, 2)
        self._send_str(topic)
        if ack_n > 3:
            self.sock.write(bytes((qos,)))
        while 1:
            op = self.wait_msg()
            if op == ack_op:
                resp = self.sock.read(ack_n)
                assert (resp[1] << 8 | resp[2]) == pid
                if ack_n > 3 and resp[3] == 0x80:
                    topic_name = topic.decode() if isinstance(topic, bytes) else str(topic)
                    raise MQTTException(
                        "El broker rechazó SUBSCRIBE (tema=%s, SUBACK=%s, código=%d)"
                        % (
                            topic_name,
                            binascii.hexlify(resp).decode(),
                            resp[3],
                        )
                    )
                return

    def subscribe(self, topic, qos=0):
        assert self.cb is not None, "No se configuró la función callback de suscripción"
        self._send_subunsub(_as_bytes(topic), 0x82, 0x90, 4, qos)

    def unsubscribe(self, topic):
        self._send_subunsub(topic, 0xA2, 0xB0, 3)

    # Procesa un mensaje MQTT entrante; los mensajes suscritos se entregan
    # a la función registrada con set_callback y los paquetes internos se atienden aquí.
    def wait_msg(self):
        """Lee un paquete entrante y despacha las publicaciones suscritas."""
        try:
            res = self.sock.read(1)
        except OSError as error:
            try:
                self.sock.setblocking(True)
            except OSError:
                pass
            raise error
        self.sock.setblocking(True)
        if res is None:
            return None
        if res == b"":
            raise OSError(-1)
        if res == b"\xd0":  # Respuesta al ping MQTT.
            sz = self.sock.read(1)[0]
            assert sz == 0
            return None
        op = res[0]
        if op & 0xF0 != 0x30:
            return op
        sz = self._recv_len()
        topic_len = self.sock.read(2)
        topic_len = (topic_len[0] << 8) | topic_len[1]
        topic = self.sock.read(topic_len)
        sz -= topic_len + 2
        if op & 6:
            pid = self.sock.read(2)
            pid = pid[0] << 8 | pid[1]
            sz -= 2
        msg = self.sock.read(sz)
        self.cb(topic, msg)
        if op & 6 == 2:
            pkt = bytearray(b"\x40\x02\0\0")
            struct.pack_into("!H", pkt, 2, pid)
            self.sock.write(pkt)
        elif op & 6 == 4:
            assert 0
        return op

    # Revisa sin bloqueo si hay un mensaje pendiente y lo procesa si existe.
    def check_msg(self):
        self.sock.setblocking(False)
        return self.wait_msg()