"""Cola local en archivo para reintentar telemetría sin conexión MQTT."""

import json
import os

import config


def read_pending():
    """Carga las lecturas pendientes; si no existe el archivo, la cola está vacía."""
    try:
        with open(config.SPOOL_PATH, "r") as spool:
            return [json.loads(line) for line in spool if line.strip()]
    except OSError as error:
        if error.args and error.args[0] == 2:
            return []
        raise


def enqueue(record):
    """Añade un registro sin borrar los anteriores cuando se alcanza el límite."""
    pending = read_pending()
    if len(pending) >= config.MAX_PENDING_RECORDS:
        raise OSError("La cola de telemetría está llena; no se borraron registros.")
    with open(config.SPOOL_PATH, "a") as spool:
        spool.write(json.dumps(record) + "\n")
        spool.flush()


def acknowledge(event_id):
    """Retira solo el registro confirmado y reemplaza la cola de forma segura."""
    pending = read_pending()
    remaining = [record for record in pending if record["event_id"] != event_id]
    if len(remaining) == len(pending):
        return False

    # Se escribe primero un archivo temporal para conservar la cola si falla el reemplazo.
    temp_path = config.SPOOL_PATH + ".tmp"
    with open(temp_path, "w") as spool:
        for record in remaining:
            spool.write(json.dumps(record) + "\n")
        spool.flush()

    try:
        os.remove(config.SPOOL_PATH)
    except OSError as error:
        if not (error.args and error.args[0] == 2):
            raise
    os.rename(temp_path, config.SPOOL_PATH)
    return True
