"""Module 5 - Database & Alerts: SQLite connection and schema setup."""
import json
import sqlite3
from datetime import datetime
from contextlib import contextmanager
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "roadsense.db"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"

VALID_STATUSES = ("open", "acknowledged", "closed")
VALID_TYPES = ("accident", "blockage")
STATUS_ALIASES = {"pending": "open"}  # the shared dict may say "pending"

# Allowed status changes. "closed" is final.
ALLOWED_TRANSITIONS = {
    "open": {"acknowledged", "closed"},
    "acknowledged": {"closed"},
    "closed": set(),
}

ACCIDENT_FIELDS = ("vehicle_ids", "indicators", "confidence")
BLOCKAGE_FIELDS = ("blocked_area", "vehicle_count", "traffic_level")


@contextmanager
def get_connection(db_path=None):
    """Open a connection, commit on success, roll back on error, always close.

    Usage:
        with get_connection() as conn:
            conn.execute(...)
    Rows come back as sqlite3.Row, so they can be read like dicts.
    """
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # must be set per connection
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize_database(db_path=None):
    """Create all tables and indexes if they do not exist yet.

    Safe to call on every start-up (uses CREATE ... IF NOT EXISTS).
    Returns the path of the database file as a string.
    """
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    with get_connection(path) as conn:
        conn.executescript(schema)
    return str(path)


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _normalize_status(status):
    status = STATUS_ALIASES.get((status or "open").lower(), (status or "open").lower())
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid status {status!r}; use one of {VALID_STATUSES}")
    return status


def _as_list(value):
    """Accept None / list / tuple / comma string and return a list."""
    if value is None or value == "":
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [v.strip() for v in str(value).split(",") if v.strip()]


def get_or_create_road(conn, name):
    """Return road_id for `name`, inserting the road if it is new."""
    row = conn.execute("SELECT road_id FROM roads WHERE name = ?", (name,)).fetchone()
    if row:
        return row["road_id"]
    return conn.execute("INSERT INTO roads (name) VALUES (?)", (name,)).lastrowid


# ----------------------------------------------------------------------
# Function 2: save_incident
# ----------------------------------------------------------------------
def save_incident(incident, db_path=None):
    """Store one incident (accident or blockage) and return its new id.

    Required keys : type, location
    Optional keys : timestamp (default: now), duration (0), severity, status
                    ("open"; "pending" is accepted as an alias), source ("unknown")
    Accident extra: vehicle_ids (list), indicators (list or "a,b"), confidence (0-1)
    Blockage extra: blocked_area, vehicle_count, traffic_level

    Everything is written in ONE transaction: the incident row, its details
    row and the first status_history row. If anything fails nothing is saved.
    """
    itype = incident.get("type")
    if itype not in VALID_TYPES:
        raise ValueError(f"Invalid incident type {itype!r}; use one of {VALID_TYPES}")
    location = incident.get("location")
    if not location:
        raise ValueError("Incident must have a 'location'")
    status = _normalize_status(incident.get("status"))
    timestamp = incident.get("timestamp") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with get_connection(db_path) as conn:
        road_id = get_or_create_road(conn, location)
        incident_id = conn.execute(
            """INSERT INTO incidents
               (type, road_id, location, timestamp, duration, severity, status, source)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (itype, road_id, location, timestamp,
             int(incident.get("duration") or 0), incident.get("severity"),
             status, incident.get("source") or "unknown"),
        ).lastrowid

        if itype == "accident":
            conn.execute(
                """INSERT INTO accident_details
                   (incident_id, vehicle_ids, indicators, confidence)
                   VALUES (?, ?, ?, ?)""",
                (incident_id,
                 json.dumps(_as_list(incident.get("vehicle_ids"))),
                 ",".join(map(str, _as_list(incident.get("indicators")))),
                 incident.get("confidence")),
            )
        else:
            conn.execute(
                """INSERT INTO blockage_details
                   (incident_id, blocked_area, vehicle_count, traffic_level)
                   VALUES (?, ?, ?, ?)""",
                (incident_id, incident.get("blocked_area"),
                 incident.get("vehicle_count"), incident.get("traffic_level")),
            )

        conn.execute(
            "INSERT INTO status_history (incident_id, old_status, new_status) "
            "VALUES (?, NULL, ?)",
            (incident_id, status),
        )
    return incident_id


# ----------------------------------------------------------------------
# Function 3: get_all_incidents
# ----------------------------------------------------------------------
def get_all_incidents(status=None, incident_type=None, db_path=None):
    """Return incidents as a list of dicts, newest first.

    Optional filters: status ("open"...), incident_type ("accident"/"blockage").
    Each dict is flat: the incident columns plus the fields of its type
    (vehicle_ids and indicators come back as Python lists).
    """
    query = """
        SELECT i.*,
               a.vehicle_ids, a.indicators, a.confidence,
               b.blocked_area, b.vehicle_count, b.traffic_level
        FROM incidents i
        LEFT JOIN accident_details a ON a.incident_id = i.id
        LEFT JOIN blockage_details b ON b.incident_id = i.id
    """
    where, params = [], []
    if status:
        where.append("i.status = ?")
        params.append(_normalize_status(status))
    if incident_type:
        where.append("i.type = ?")
        params.append(incident_type)
    if where:
        query += " WHERE " + " AND ".join(where)
    query += " ORDER BY i.timestamp DESC, i.id DESC"

    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()

    results = []
    for row in rows:
        item = dict(row)
        keep = ACCIDENT_FIELDS if item["type"] == "accident" else BLOCKAGE_FIELDS
        for field in ACCIDENT_FIELDS + BLOCKAGE_FIELDS:
            if field not in keep:
                del item[field]
        if item["type"] == "accident":
            item["vehicle_ids"] = json.loads(item["vehicle_ids"] or "[]")
            item["indicators"] = _as_list(item["indicators"])
        results.append(item)
    return results


# ----------------------------------------------------------------------
# Function 4: update_incident_status (+ small readers)
# ----------------------------------------------------------------------
def update_incident_status(incident_id, status, db_path=None):
    """Move an incident to a new status and log the change.

    Allowed: open -> acknowledged -> closed, or open -> closed.
    "closed" is final. Raises ValueError for an unknown incident, an unknown
    status, or a transition that is not allowed. Returns True on success.
    The status update, the new `updated_at` and the status_history row are
    written in one transaction.
    """
    new_status = _normalize_status(status)
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT status FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"Incident {incident_id} not found")
        old_status = row["status"]
        if new_status not in ALLOWED_TRANSITIONS[old_status]:
            raise ValueError(f"Cannot change status from {old_status!r} to {new_status!r}")
        conn.execute(
            "UPDATE incidents SET status = ?, updated_at = datetime('now') WHERE id = ?",
            (new_status, incident_id),
        )
        conn.execute(
            "INSERT INTO status_history (incident_id, old_status, new_status) "
            "VALUES (?, ?, ?)",
            (incident_id, old_status, new_status),
        )
    return True


def get_incident(incident_id, db_path=None):
    """Return one incident as a flat dict, or None if it does not exist."""
    for item in get_all_incidents(db_path=db_path):
        if item["id"] == incident_id:
            return item
    return None


def get_status_history(incident_id, db_path=None):
    """Return the status changes of an incident, oldest first (list of dicts)."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT old_status, new_status, changed_at FROM status_history "
            "WHERE incident_id = ? ORDER BY id",
            (incident_id,),
        ).fetchall()
    return [dict(r) for r in rows]


# ----------------------------------------------------------------------
# Duration tracking (blockages keep growing while they are open)
# ----------------------------------------------------------------------
def update_incident_duration(incident_id, seconds, db_path=None):
    """Set the duration (in seconds) of an incident that is still active.

    Raises ValueError if the incident does not exist, is already closed
    (its duration is final), or `seconds` is not a non-negative number.
    Returns True on success.
    """
    try:
        seconds = int(seconds)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid duration {seconds!r}") from None
    if seconds < 0:
        raise ValueError("Duration cannot be negative")

    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT status FROM incidents WHERE id = ?", (incident_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"Incident {incident_id} not found")
        if row["status"] == "closed":
            raise ValueError(f"Incident {incident_id} is closed; duration is final")
        conn.execute(
            "UPDATE incidents SET duration = ?, updated_at = datetime('now') WHERE id = ?",
            (seconds, incident_id),
        )
    return True


def find_active_incident(location, incident_type, db_path=None):
    """Return the newest NOT-closed incident of this type on this road, or None."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id FROM incidents "
            "WHERE location = ? AND type = ? AND status != 'closed' "
            "ORDER BY id DESC LIMIT 1",
            (location, incident_type),
        ).fetchone()
    return get_incident(row["id"], db_path) if row else None


def save_or_update_incident(incident, db_path=None):
    """Save a detection without creating duplicates.

    The detection modules report the same blockage again and again while it
    lasts. If there is already an active (not closed) incident of the same
    type on the same road, only its duration is updated; otherwise a new
    incident is saved.

    Returns (incident_id, created) where created is True for a new incident.
    """
    existing = None
    if incident.get("location") and incident.get("type") in VALID_TYPES:
        existing = find_active_incident(incident["location"], incident["type"], db_path)
    if existing is None:
        return save_incident(incident, db_path), True
    new_duration = incident.get("duration")
    if new_duration is not None and int(new_duration) != existing["duration"]:
        update_incident_duration(existing["id"], new_duration, db_path)
    return existing["id"], False


if __name__ == "__main__":
    print("Database ready at:", initialize_database())
