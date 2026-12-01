"""Sincronización NTP y ajuste opcional del reloj para pruebas en Wokwi."""

import errno
import socket
import struct
import time


def simulator_rtc_datetime(utc_text):
    """Valida una fecha UTC manual y la convierte al formato de RTC."""
    if (
        not isinstance(utc_text, str)
        or len(utc_text) != 19
        or utc_text[4] != "-"
        or utc_text[7] != "-"
        or utc_text[10] != " "
        or utc_text[13] != ":"
        or utc_text[16] != ":"
    ):
        raise ValueError("Usa el formato de hora UTC YYYY-MM-DD HH:MM:SS")

    try:
        parts = (
            int(utc_text[0:4]),
            int(utc_text[5:7]),
            int(utc_text[8:10]),
            int(utc_text[11:13]),
            int(utc_text[14:16]),
            int(utc_text[17:19]),
        )
    except ValueError:
        raise ValueError("Fecha u hora de simulación no válida")

    year, month, day, hour, minute, second = parts
    if not 2000 <= year <= 2099:
        raise ValueError("Fecha u hora de simulación no válida")
    if not 1 <= month <= 12 or not 0 <= hour <= 23:
        raise ValueError("Fecha u hora de simulación no válida")
    if not 0 <= minute <= 59 or not 0 <= second <= 59:
        raise ValueError("Fecha u hora de simulación no válida")

    month_days = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    is_leap_year = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    maximum_day = 29 if month == 2 and is_leap_year else month_days[month - 1]
    if not 1 <= day <= maximum_day:
        raise ValueError("Fecha u hora de simulación no válida")

    adjusted_year = year - (1 if month < 3 else 0)
    month_offsets = (0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4)
    weekday_sunday_first = (
        adjusted_year
        + adjusted_year // 4
        - adjusted_year // 100
        + adjusted_year // 400
        + month_offsets[month - 1]
        + day
    ) % 7
    weekday_monday_first = (weekday_sunday_first + 6) % 7
    return (year, month, day, weekday_monday_first, hour, minute, second, 0)


def set_simulator_clock(utc_text):
    """Ajusta el RTC con una hora UTC manual definida para Wokwi."""
    from machine import RTC

    rtc_datetime = simulator_rtc_datetime(utc_text)
    RTC().datetime(rtc_datetime)
    return rtc_datetime


def decode_ntp_datetime(response):
    """Valida una respuesta NTP y devuelve su fecha UTC."""
    if len(response) < 48:
        raise ValueError("La respuesta NTP tiene menos de 48 bytes")

    mode = response[0] & 0x07
    leap_indicator = response[0] >> 6
    stratum = response[1]
    if mode != 4 or leap_indicator == 3 or stratum == 0:
        raise ValueError("La respuesta NTP no proviene de un servidor sincronizado")

    ntp_seconds = struct.unpack("!I", response[40:44])[0]
    if ntp_seconds < 3913056000:
        ntp_seconds += 0x100000000

    epoch_year = time.gmtime(0)[0]
    if epoch_year == 2000:
        ntp_delta = 3155673600
    elif epoch_year == 1970:
        ntp_delta = 2208988800
    else:
        raise ValueError("Época de tiempo de MicroPython no compatible: " + str(epoch_year))

    return time.gmtime(ntp_seconds - ntp_delta)


async def synchronize_clock(host, timeout_ms=3000):
    """Consulta un servidor NTP sin bloquear el ciclo asíncrono del dispositivo."""
    import uasyncio as asyncio

    address = socket.getaddrinfo(
        host, 123, socket.AF_INET, socket.SOCK_DGRAM
    )[0][-1]
    udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        udp_socket.bind(("0.0.0.0", 0))
        udp_socket.setblocking(False)
        request = bytearray(48)
        request[0] = 0x23
        udp_socket.sendto(request, address)

        deadline = time.ticks_add(time.ticks_ms(), timeout_ms)
        while True:
            if time.ticks_diff(time.ticks_ms(), deadline) >= 0:
                raise OSError(getattr(errno, "ETIMEDOUT", 110))
            try:
                response, source = udp_socket.recvfrom(48)
            except OSError as error:
                no_data_errors = (
                    getattr(errno, "EAGAIN", 11),
                    getattr(errno, "EWOULDBLOCK", 11),
                )
                if error.args and error.args[0] in no_data_errors:
                    await asyncio.sleep_ms(50)
                    continue
                raise

            if source[1] != 123 or source[0] != address[0]:
                continue

            tm = decode_ntp_datetime(response)
            from machine import RTC

            RTC().datetime(
                (tm[0], tm[1], tm[2], tm[6] + 1, tm[3], tm[4], tm[5], 0)
            )
            return tm
    finally:
        udp_socket.close()
