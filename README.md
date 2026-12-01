# MineGuard - Seguridad y ventilación en minas

Sistema ciberfísico para una mina simulada con Raspberry Pi Pico W, MicroPython, MQTT, EMQX Cloud Serverless, SQLite y Adafruit IO.

## Alcance implementado

- Sensores: PIR (movimiento), HC-SR04 (distancia), DHT22 (temperatura/humedad) y MQ-2 (gas, lectura analógica relativa).
- Actuadores: LED y buzzer de alarma, más un relé. En el circuito Wokwi el relé conmuta un LED azul que representa el estado del extractor; no se conecta un motor real.
- Respuesta local: el sistema activa alarma y ventilación simulada ante temperatura o lectura de gas sobre el umbral. La detección PIR/distancia también activa la alarma cuando el monitoreo está armado.
- Un fallo de lectura del DHT22 se trata como condición de seguridad: activa alarma y ventilación hasta recuperar la lectura.
- MQTT: Pico W publica en EMQX Cloud Serverless con TLS, recibe comandos y conserva lecturas pendientes en el archivo local `pending.jsonl` hasta que el backend confirma su persistencia.
- Backend: conecta EMQX con Adafruit IO, registra lecturas, eventos y comandos ejecutados en SQLite y expone una consulta de historial.
- Lectura de sensores cada segundo; telemetría MQTT cada 15 segundos. El DHT22 se mide como máximo cada 2 segundos.

El MQ-2 publica un valor ADC relativo, no una concentración calibrada en ppm. Ajusta `GAS_ALERT_THRESHOLD` en `pico_w/config.py` probando el sensor en Wokwi. El umbral de temperatura inicial es 45 °C.
Los divisores resistivos protegen las entradas GP26 (MQ-2) y GP18 (ECHO del HC-SR04) de señales de 5 V; conserva esta adaptación si se monta hardware real.

## Configuración privada

No escribas claves en archivos versionados ni en este README. La antigua clave de Adafruit ya no debe usarse.

### Pico W / Wokwi

1. Copia `pico_w/secrets.py.example` a `pico_w/secrets.py`.
2. Completa el host, las credenciales MQTT del dispositivo, el ID y el certificado CA PEM descargado de tu instancia EMQX.
3. Completa el SSID/contraseña Wi-Fi si no estás usando `Wokwi-GUEST`.
4. Mantén `secrets.py` fuera de GitHub, Teams y del ZIP compartido de Wokwi. Cada integrante configura su copia privada.
5. Si NTP falla repetidamente en Wokwi, consulta el respaldo opcional de reloj manual en la sección siguiente.

Pega el PEM completo, incluidos `BEGIN CERTIFICATE` y `END CERTIFICATE`, en `MQTT_CA_CERT`. El firmware lo convierte al formato DER que requiere `cadata` en MicroPython. `pico_w/mqtt_client.py` mantiene la validación del certificado del servidor; no la desactives para evitar errores TLS.

#### Respaldo de hora para Wokwi

Wokwi puede no entregar una respuesta NTP estable. Para probar MQTT/TLS sin esperar a NTP, se puede configurar una hora UTC actual solo para la simulación:

1. En PowerShell ejecuta `[DateTime]::UtcNow.ToString("yyyy-MM-dd HH:mm:ss")` y copia el resultado.
2. En tu archivo privado `pico_w/secrets.py`, agrega o actualiza `SIMULATOR_UTC_TIME = "2026-12-01 05:03:59"` usando el valor que acabas de copiar, no el ejemplo.
3. Inicia la simulación. Para una simulación nueva, vuelve a copiar la hora UTC actual y actualiza esa línea.

Esta opción no desactiva TLS ni cambia `CERT_REQUIRED`. El dispositivo marca la hora como no sincronizada por NTP; el backend usa su hora de recepción para las lecturas, eventos y confirmaciones de comandos, y conserva el contenido original del mensaje (`payload`) para diagnóstico. Deja `SIMULATOR_UTC_TIME = ""` en una Pico W física para usar NTP.

### Backend (servicio puente)

En PowerShell, define las variables en la terminal que usará el proceso (no las pegues en el código):

```powershell
$env:MQTT_BROKER_HOST = "<host de la instancia>"
$env:MQTT_BROKER_PORT = "8883"
$env:MQTT_BACKEND_USERNAME = "<usuario MQTT del backend>"
$env:MQTT_BACKEND_PASSWORD = "<contraseña MQTT del backend>"
$env:AIO_USERNAME = "<usuario Adafruit IO>"
$env:AIO_KEY = "<clave nueva de Adafruit IO>"
$env:DEVICE_ID = "mineguard-pico-01"
```

Instala dependencias y ejecuta:

```powershell
python -m pip install -r requirements.txt
python -m backend.main
```

Para una instalación en un entorno virtual, activa primero ese entorno. La clave nueva de Adafruit no se ha incorporado al proyecto.

## Servicios y panel de control

1. En [EMQX Cloud](https://cloud-intl.emqx.com/console/), crea un proyecto y una instancia sin servidor (`Serverless`) siguiendo la [guía oficial](https://docs.emqx.com/en/cloud/latest/create/serverless.html). Mantén el límite de gasto (`Spend Limit`) en `0` para limitar el uso a la cuota gratuita; anota el host, usa TLS en el puerto 8883 y descarga el certificado CA para el firmware. En **Control de acceso (Access Control) > Autenticación (Authentication)**, crea credenciales independientes para el dispositivo y el backend. En **Autorización (Authorization) > Autorización predeterminada (Default Authorization) > Usuario (Username)**, añade las reglas de permiso (`Allow`) de publicación/suscripción de la matriz en la arquitectura. Serverless no admite el cambio directo de modo de lista negra (`Blacklist`) a lista blanca (`Whitelist`); después de las reglas específicas, agrega en **Todos los usuarios (All Users)** una regla final de denegación (`Deny`) para el tema `#` y las acciones de publicación y suscripción (`Publish and Subscribe`), como regla de respaldo para bloquear temas no autorizados. Consulta la [guía oficial de autorización predeterminada](https://docs.emqx.com/en/cloud/latest/deployments/default_authz.html) y verifica las reglas antes de conectar clientes.
2. En Adafruit IO crea estos diez canales de datos (`feeds`): `temperature`, `humidity`, `gas`, `motion`, `distance`, `alarm`, `fan-state`, `monitoring-state`, `security-mode` y `fan-control`. Los nombres entre código son identificadores y deben conservarse. El resultado de los comandos se guarda en SQLite; no se necesita un canal separado `command-status`.
3. Añade al panel gráficos/indicadores para los primeros ocho canales y controles para `security-mode` y `fan-control`. `security-mode` acepta `armed`/`disarmed`, `armar`/`desarmar` y `on`/`off`; `fan-control` acepta `on`/`off`.
4. Ejecuta el backend mientras el dispositivo está en línea. El backend sirve de puente entre EMQX y Adafruit IO; el dispositivo no publica directamente en Adafruit.

La cuota gratuita de EMQX Serverless es limitada. Consulta las condiciones vigentes antes de desplegar; no aumentes el límite de gasto (`Spend Limit`) por encima de cero para este proyecto.

El backend limita el reenvío a Adafruit IO a una actualización de cada canal cada 20 segundos para respetar los límites de publicación del servicio. Los controles del panel envían comandos a través del backend y el Pico confirma su ejecución por MQTT.

## Base de datos y pruebas

El esquema está en `database/schema.sql`. SQLite se crea en `database/mineguard.db`; el firmware no usa SQLite, sino una cola local de hasta 100 registros que se confirma después de persistirse en el backend. Normalmente el dispositivo sincroniza el reloj por NTP en segundo plano, rotando entre `pool.ntp.org`, `time.cloudflare.com` y `time.google.com` cada 10 segundos. Usa un socket UDP no bloqueante y mantiene la seguridad local activa mientras espera; MQTT/TLS se conecta después de que NTP sincroniza o se configura el respaldo manual para Wokwi. Cuando `clock_synced` es cero, el backend usa su hora de recepción para lecturas, eventos y confirmaciones de comandos, y conserva la marca de tiempo original de telemetría en el contenido JSON.

Consultas de historial disponibles:

```sql
SELECT captured_at, temperature_c, humidity_pct, gas_raw, alarm, fan
FROM telemetry
ORDER BY captured_at DESC;

SELECT occurred_at, event_type, event_value
FROM events
ORDER BY id DESC;

SELECT command, value_json, status, issued_at, executed_at
FROM commands
ORDER BY issued_at DESC;
```

Ejecuta las pruebas enfocadas con:

```powershell
python -m unittest backend.test_database backend.test_mqtt_service
Push-Location pico_w
python -m unittest test_mqtt
Pop-Location
```

## Entregables restantes para la sustentación

El código y `pico_w/diagram.json` son la base del circuito. Aún debes abrirlo y probarlo en Wokwi, guardar capturas reales de la simulación, generar el ZIP del proyecto Wokwi y añadir los nombres/aportes del equipo en esta documentación. Si cargas credenciales en el editor de Wokwi, mantén el proyecto privado y excluye `pico_w/secrets.py` del ZIP compartido. No incluyas claves en capturas ni entregables.

## Aportes del equipo

| Integrante | Aporte |
|---|---|
| Completar con el equipo | Completar con el equipo |

Más detalles del flujo, temas MQTT, datos y límites de seguridad: `documentation/architecture.md`.
