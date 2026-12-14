PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS roads (
    road_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    description TEXT
);

CREATE TABLE IF NOT EXISTS incidents (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    type        TEXT NOT NULL CHECK (type IN ('accident', 'blockage')),
    road_id     INTEGER REFERENCES roads(road_id),
    location    TEXT NOT NULL,
    timestamp   TEXT NOT NULL,                 -- 'YYYY-MM-DD HH:MM:SS'
    duration    INTEGER NOT NULL DEFAULT 0,    -- seconds
    severity    TEXT CHECK (severity IN ('low', 'medium', 'high')),
    status      TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'acknowledged', 'closed')),
    source      TEXT NOT NULL,                 -- camera id / video name
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS accident_details (
    incident_id INTEGER PRIMARY KEY
                REFERENCES incidents(id) ON DELETE CASCADE,
    vehicle_ids TEXT,          -- JSON list, e.g. '[12, 15]'
    indicators  TEXT,          -- e.g. 'sudden_stop,collision'
    confidence  REAL CHECK (confidence BETWEEN 0 AND 1)
);

CREATE TABLE IF NOT EXISTS blockage_details (
    incident_id   INTEGER PRIMARY KEY
                  REFERENCES incidents(id) ON DELETE CASCADE,
    blocked_area  TEXT,
    vehicle_count INTEGER,
    traffic_level TEXT CHECK (traffic_level IN ('light', 'moderate', 'heavy'))
);

CREATE TABLE IF NOT EXISTS status_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL
                REFERENCES incidents(id) ON DELETE CASCADE,
    old_status  TEXT,
    new_status  TEXT NOT NULL,
    changed_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS alerts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id  INTEGER NOT NULL
                 REFERENCES incidents(id) ON DELETE CASCADE,
    level        TEXT NOT NULL CHECK (level IN ('info', 'warning', 'critical')),
    message      TEXT NOT NULL,
    channel      TEXT NOT NULL DEFAULT 'console',
    acknowledged INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents(status);
CREATE INDEX IF NOT EXISTS idx_incidents_time   ON incidents(timestamp);
CREATE INDEX IF NOT EXISTS idx_alerts_incident  ON alerts(incident_id);