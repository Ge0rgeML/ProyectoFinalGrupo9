
"""Conexión Wi-Fi del Pico W con reintentos y mensajes de estado."""

import network
import time
import rp2
import config


def connect_wifi():
    """Conecta a la red configurada y devuelve WLAN o None si falla."""

    print("Configurando Wi-Fi para Panamá...")

    rp2.country("PA")

    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)

    time.sleep(2)

    print("Red:", config.WIFI_SSID)

    wlan.connect(
        config.WIFI_SSID,
        config.WIFI_PASSWORD
    )

    # Los reintentos permiten continuar en modo local si la red no responde.
    for intento in range(60):

        estado = wlan.status()

        print("Intento:", intento + 1, "| Estado:", estado)

        if wlan.isconnected():

            print("Wi-Fi conectado correctamente")
            print("Configuración IP:", wlan.ifconfig())

            return wlan

        if estado < 0:
            print("Error de conexión:", estado)
            break

        time.sleep(1)

    print("No se pudo completar la conexión.")
    print("Estado final:", wlan.status())

    return None
