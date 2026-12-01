"""Interfaz de consola para operar el backend y consultar su historial."""

import json

from .database import create_tables, get_commands, get_events, get_recent_telemetry
from .mqtt_service import MQTTService


EVENT_LABELS = {
    "alarm": "alarma",
    "fan": "ventilador",
    "hazards": "riesgos",
    "local_control": "control local",
}
EVENT_VALUE_LABELS = {
    "on": "encendida",
    "off": "apagada",
    "clear": "sin riesgos",
    "high_temperature": "temperatura alta",
    "gas_threshold": "umbral de gas",
    "dht_sensor_fault": "fallo del sensor DHT22",
    "switch_changed": "interruptor cambiado",
}
COMMAND_LABELS = {"monitoring": "monitoreo", "fan": "ventilador"}
COMMAND_VALUE_LABELS = {"on": "encendido", "off": "apagado"}
COMMAND_STATUS_LABELS = {
    "pending": "pendiente",
    "executed": "ejecutado",
    "failed": "fallido",
    "blocked_by_safety": "bloqueado por seguridad",
}


def show_header(title):
    """Imprime un título delimitado para separar secciones de la consola."""
    print("\n" + "=" * 68)
    print("%s" % title)
    print("=" * 68)


def show_history():
    """Muestra lecturas, eventos y comandos guardados en SQLite."""
    show_header("MINEGUARD - HISTORIAL DE LECTURAS")
    readings = get_recent_telemetry()
    if not readings:
        print("Todavía no hay telemetría guardada.")
    for row in readings:
        print(
            "{captured_at} | temperatura={temperature_c} C | humedad={humidity_pct}% "
            "| gas_ADC={gas_raw} | movimiento={motion} | alarma={alarm} | ventilador={fan}".format(**row)
        )

    events = get_events()
    print("\nEventos recientes:")
    for event in events:
        event_type = EVENT_LABELS.get(event["event_type"], event["event_type"])
        event_value = event["event_value"]
        if event["event_type"] == "hazards":
            event_value = ", ".join(
                EVENT_VALUE_LABELS.get(value, value)
                for value in event_value.split(",")
            )
        else:
            event_value = EVENT_VALUE_LABELS.get(event_value, event_value)
        print(
            "{occurred_at} | {event_type}={event_value}".format(
                occurred_at=event["occurred_at"],
                event_type=event_type,
                event_value=event_value,
            )
        )

    commands = get_commands()
    print("\nComandos remotos recientes:")
    for command in commands:
        # Se traducen solo las etiquetas visibles; la base conserva los valores del protocolo.
        command_name = COMMAND_LABELS.get(command["command"], command["command"])
        command_value = json.loads(command["value_json"])
        command_value = COMMAND_VALUE_LABELS.get(
            str(command_value), str(command_value)
        )
        command_status = COMMAND_STATUS_LABELS.get(
            command["status"], command["status"]
        )
        print(
            "{issued_at} | {command}={value} | {status}".format(
                issued_at=command["issued_at"],
                command=command_name,
                value=command_value,
                status=command_status,
            )
        )


def main():
    """Inicia el puente MQTT y ofrece opciones de historial y monitoreo."""
    create_tables()
    service = MQTTService()
    try:
        service.connect()
        show_header("MINEGUARD - PUENTE MQTT")
        print("Broker MQTT <-> SQLite local <-> Adafruit IO")
        print("Canales de datos: temperature, humidity, gas, motion, distance, alarm, fan-state, monitoring-state")
        print("Canales de comandos: security-mode (armed/disarmed), fan-control (on/off)")
        print("\n[1] Ver historial\n[2] Activar/desactivar monitoreo en vivo\n[3] Salir")

        while True:
            option = input("\nSelecciona una opción: ").strip()
            if option == "1":
                show_history()
            elif option == "2":
                service.set_monitoring(not service.monitoring)
                print(
                    "Monitoreo en vivo:",
                    "activado" if service.monitoring else "desactivado",
                )
            elif option == "3":
                break
            else:
                print("Opción no válida.")
    except KeyboardInterrupt:
        print("\nSe solicitó detener el backend.")
    finally:
        service.disconnect()
        print("Puente MQTT detenido.")


if __name__ == "__main__":
    main()
