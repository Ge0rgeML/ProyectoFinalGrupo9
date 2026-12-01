# Arquitectura y flujo de datos

## Escenario

MineGuard representa seguridad y ventilación en una mina subterránea. La Pico W conserva una respuesta local: los umbrales de gas y temperatura activan alarma y extractor aunque Internet o el backend estén fuera de servicio. El interruptor y los comandos MQTT controlan el modo de monitoreo; los comandos manuales del ventilador no pueden anular una condición ambiental peligrosa.

## Diagrama lógico

```mermaid
flowchart LR
    PIR[PIR] --> PICO[Raspberry Pi Pico W<br/>MicroPython]
    DIST[HC-SR04] --> PICO
    DHT[DHT22] --> PICO
    GAS[MQ-2] --> PICO
    PICO --> ALARM[LED + buzzer]
    PICO --> RELAY[Relé + LED indicador de extractor]
    PICO <-->|MQTTS TLS<br/>telemetría, comandos y confirmaciones| BROKER[EMQX Cloud Serverless]
    BROKER <-->|Paho MQTT sobre TLS| BACKEND[Servicio backend Python]
    BACKEND --> DB[(SQLite<br/>telemetry (telemetría), events (eventos), commands (comandos))]
    BACKEND <-->|MQTT/TLS: telemetría y comandos| AIO[Panel de Adafruit IO]
```

El backend es necesario para enlazar el broker requerido y la plataforma de visualización. EMQX Cloud no reemplaza el panel de control de Adafruit IO; Adafruit IO tampoco es el broker del dispositivo en esta arquitectura.

## Secuencia de datos

1. La Pico W toma PIR, distancia, MQ-2 y DHT22. El DHT22 se consulta cada dos segundos; las otras entradas se leen en el ciclo de un segundo. Un error de lectura del DHT22 se registra y activa la respuesta preventiva.
2. La rutina de interrupción del PIR registra el flanco de movimiento. La lógica local calcula alarmas y ventilación.
3. Cada 15 segundos el dispositivo crea un registro UTC con ID único, lecturas, estado de actuadores, eventos recientes y el indicador `clock_synced`. Lo añade a `pending.jsonl`. En Wokwi, una hora UTC manual opcional puede habilitar TLS si NTP no responde; el indicador sigue en cero y el backend usa su hora de recepción para `captured_at` y los eventos.
4. EMQX recibe el mensaje en `mineguard/<DEVICE_ID>/telemetry`. El backend lo guarda con `event_id` único y confirma después de SQLite mediante `mineguard/<DEVICE_ID>/telemetry/ack`.
5. El dispositivo quita de la cola local únicamente el registro cuyo ID fue confirmado. Reintenta registros pendientes al recuperar MQTT. La cola limita el uso de flash a 100 registros; cuando se llena se informa el error, no se borran registros antiguos.
6. El backend publica las lecturas más recientes en los canales de Adafruit IO, respetando un intervalo mínimo de 20 segundos.
7. El panel de control publica `armed`/`disarmed`, `armar`/`desarmar` o `on`/`off` en `security-mode`, y `on`/`off` en `fan-control`. El backend normaliza esos valores a comandos `on`/`off`, los registra y los reenvía a `mineguard/<DEVICE_ID>/commands`.
8. La Pico ejecuta el comando, publica su resultado en `mineguard/<DEVICE_ID>/commands/ack`, y el backend actualiza el estado del comando en SQLite. Si el reloj del dispositivo no está sincronizado, el backend usa su hora de recepción para `executed_at`. El resultado no consume un canal separado de Adafruit IO.

## Temas MQTT

| Tema | Dirección | Contenido |
|---|---|---|
| `mineguard/<DEVICE_ID>/telemetry` | dispositivo → broker | JSON con marca de tiempo, lecturas, salidas, eventos e ID |
| `mineguard/<DEVICE_ID>/telemetry/ack` | backend → dispositivo | ID guardado en SQLite |
| `mineguard/<DEVICE_ID>/commands` | backend → dispositivo | comando JSON identificado con `command_id` |
| `mineguard/<DEVICE_ID>/commands/ack` | dispositivo → backend | comando ejecutado y marca de tiempo |
| `mineguard/<DEVICE_ID>/status` | dispositivo → broker | estado `online`/`offline` (Last Will) |

## Permisos MQTT para EMQX Serverless

Crea dos credenciales separadas en **Access Control > Authentication**. En **Authorization > Default Authorization > Username**, agrega reglas `Allow` para cada topic, acción y username:

| Cliente | Acción | Tema |
|---|---|---|
| username del dispositivo | Publish | `mineguard/<DEVICE_ID>/telemetry` |
| username del dispositivo | Publish | `mineguard/<DEVICE_ID>/commands/ack` |
| username del dispositivo | Publish | `mineguard/<DEVICE_ID>/status` |
| username del dispositivo | Subscribe | `mineguard/<DEVICE_ID>/commands` |
| username del dispositivo | Subscribe | `mineguard/<DEVICE_ID>/telemetry/ack` |
| username del backend | Subscribe | `mineguard/<DEVICE_ID>/telemetry` |
| username del backend | Subscribe | `mineguard/<DEVICE_ID>/commands/ack` |
| username del backend | Publish | `mineguard/<DEVICE_ID>/commands` |
| username del backend | Publish | `mineguard/<DEVICE_ID>/telemetry/ack` |

La instancia Serverless no admite el cambio directo de lista negra (`Blacklist`) a lista blanca (`Whitelist`). Cuando termines las nueve reglas específicas por nombre de usuario (`username`), agrega en **Todos los usuarios (All Users)** una regla de denegación (`Deny`) para el tema `#` con las acciones de publicación y suscripción (`Publish and Subscribe`). Esa regla de respaldo bloquea operaciones no autorizadas; no la uses como filtro de suscripción del cliente. EMQX evalúa reglas por nombre de usuario/ID de cliente (`Client ID`) antes de las reglas **All Users**. Consulta la [documentación oficial de autorización](https://docs.emqx.com/en/cloud/latest/deployments/default_authz.html).

EMQX Cloud Serverless admite MQTT sobre TLS en el puerto 8883. El cliente Paho del backend valida certificados con el almacén CA del sistema. El cliente MicroPython solicita `CERT_REQUIRED`, SNI y el certificado CA descargado de la instancia; la compatibilidad de `cadata` debe confirmarse en el entorno de ejecución concreto de Wokwi.

## Persistencia

- `telemetry`: una fila idempotente por `event_id`, marca de tiempo de captura confiable (del dispositivo si NTP sincronizó; del backend en caso contrario), indicador de sincronización, hora de recepción y valores estructurados. El contenido del mensaje (`payload`) conserva la marca de tiempo original del dispositivo para diagnóstico.
- `events`: transiciones y alertas generadas localmente, identificadas por evento y posición en el registro.
- `commands`: origen, valor, estado pendiente/ejecutado/fallido y timestamps de emisión y respuesta.
- SQLite activa WAL y usa índices temporales; `database/schema.sql` es el esquema entregable.

## Seguridad y límites

- Las contraseñas y claves se configuran localmente; `pico_w/secrets.py` y las bases SQLite se excluyen de Git mediante `.gitignore`.
- No se debe publicar la clave nueva de Adafruit en GitHub, Teams, documentación, capturas ni el ZIP de Wokwi.
- La instancia debe autenticar clientes y aplicar las nueve reglas por nombre de usuario (`username`), además de la regla de respaldo `Deny #` descrita arriba; verifica los permisos con una prueba antes de conectar la simulación.
- Configura el límite de gasto (`Spend Limit`) en `0` en EMQX Serverless para mantener el uso dentro de la cuota gratuita. Revisa las condiciones y cuotas vigentes en la consola.
- El valor ADC del MQ-2 es relativo y requiere calibración. La simulación del relé usa un LED azul como indicador; no representa potencia real de un ventilador.
- Las salidas analógicas del MQ-2 y ECHO de HC-SR04 se reducen con divisores resistivos antes de GP26/GP18, ya que el Pico W no admite señales de 5 V en GPIO.
- La cola local es finita y se basa en el sistema de archivos de MicroPython, no en una garantía de almacenamiento transaccional industrial.
- El respaldo `SIMULATOR_UTC_TIME` es solo para simulación: requiere la hora UTC actual y no reemplaza NTP en hardware real. TLS conserva `CERT_REQUIRED`.
