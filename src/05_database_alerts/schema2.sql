-- Module 5 schema (SQLite). Field names follow the team's shared dicts.
PRAGMA foreign_keys = ON;

-- incident dict: id, type, location, timestamp, duration, severity, status
CREATE TABLE IF NOT EXISTS incidents (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    type         TEXT NOT NULL,              -- 'accident' | 'blockage'
    location     TEXT,
    timestamp    TEXT NOT NULL,              -- when detected (from modules 3/4)
    duration     REAL,                       -- seconds
    severity     TEXT,                       -- low | medium | high
    status       TEXT NOT NULL DEFAULT 'open'
                 CHECK (status IN ('open','acknowledged','closed')),
    source       TEXT NOT NULL,              -- camera id or video file
    payload_json TEXT NOT NULL,              -- full original dict, nothing lost
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

-- traffic_status dict: vehicle_count, traffic_level, blockage_detected, blockage_duration
CREATE TABLE IF NOT EXISTS traffic_events (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_count     INTEGER,
    traffic_level     TEXT,                  -- light | moderate | heavy
    blockage_detected INTEGER,               -- 0 / 1
    blockage_duration REAL,                  -- seconds
    source            TEXT NOT NULL,
    payload_json      TEXT NOT NULL,
    created_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS incident_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL REFERENCES incidents(id),
    from_status TEXT,
    to_status   TEXT NOT NULL,
    changed_by  TEXT NOT NULL,
    changed_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alerts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL REFERENCES incidents(id),
    channel     TEXT NOT NULL,
    message     TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents(status);
CREATE INDEX IF NOT EXISTS idx_traffic_source   ON traffic_events(source, created_at);
