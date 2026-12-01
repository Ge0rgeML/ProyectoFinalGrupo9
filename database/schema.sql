-- Lecturas periódicas y estado del dispositivo, identificados por event_id.
CREATE TABLE IF NOT EXISTS telemetry (
    event_id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    clock_synced INTEGER NOT NULL DEFAULT 0,
    received_at TEXT NOT NULL,
    temperature_c REAL,
    humidity_pct REAL,
    gas_raw INTEGER,
    motion INTEGER,
    distance_cm REAL,
    alarm INTEGER,
    fan INTEGER,
    monitoring_enabled INTEGER,
    hazards_json TEXT NOT NULL,
    raw_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_telemetry_captured_at
    ON telemetry (captured_at);

-- Cambios de estado y riesgos detectados, asociados a su marca de tiempo.
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_key TEXT NOT NULL UNIQUE,
    device_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    event_value TEXT NOT NULL,
    occurred_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_occurred_at
    ON events (occurred_at);

-- Comandos remotos y su estado de ejecución o confirmación.
CREATE TABLE IF NOT EXISTS commands (
    command_id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    command TEXT NOT NULL,
    value_json TEXT NOT NULL,
    source TEXT NOT NULL,
    status TEXT NOT NULL,
    issued_at TEXT NOT NULL,
    executed_at TEXT
);
