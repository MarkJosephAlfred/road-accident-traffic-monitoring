"""Module 5: database + alerts. Standard library only.

Public functions (agreed names):
    initialize_database, save_incident, get_all_incidents,
    update_incident_status, generate_alert
Extra: save_traffic_status, get_all_traffic, get_incident_history
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_FILE = Path(__file__).with_name("schema.sql")
DEFAULT_DB = "data/roadsense.db"      # never commit *.db
NEXT_STATUS = {"open": "acknowledged", "acknowledged": "closed"}
ALIASES = {"pending": "open"}         # modules may send "pending"

_conn = None


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def initialize_database(path=DEFAULT_DB):
    """Create the DB (and folder) if needed. Use ':memory:' for tests."""
    global _conn
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    _conn = sqlite3.connect(path)
    _conn.row_factory = sqlite3.Row
    _conn.execute("PRAGMA foreign_keys = ON")
    _conn.executescript(SCHEMA_FILE.read_text())
    return _conn


def _db():
    return _conn if _conn is not None else initialize_database()


def save_incident(incident, source="unknown"):
    """Store an incident dict, log history, raise an alert. Returns new id."""
    db, t = _db(), _now()
    status = ALIASES.get(incident.get("status") or "open", incident.get("status") or "open")
    with db:
        cur = db.execute(
            """INSERT INTO incidents(type,location,timestamp,duration,severity,status,
               source,payload_json,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (incident["type"], incident.get("location"), incident["timestamp"],
             incident.get("duration"), incident.get("severity"), status,
             incident.get("source", source), json.dumps(incident), t, t))
        iid = cur.lastrowid
        db.execute("""INSERT INTO incident_history(incident_id,from_status,to_status,
                      changed_by,changed_at) VALUES (?,?,?,?,?)""",
                   (iid, None, status, "system", t))
    incident["id"] = iid
    generate_alert(incident)
    return iid


def save_traffic_status(status, source="unknown"):
    db = _db()
    with db:
        return db.execute(
            """INSERT INTO traffic_events(vehicle_count,traffic_level,blockage_detected,
               blockage_duration,source,payload_json,created_at) VALUES (?,?,?,?,?,?,?)""",
            (status.get("vehicle_count"), status.get("traffic_level"),
             int(bool(status.get("blockage_detected"))), status.get("blockage_duration"),
             status.get("source", source), json.dumps(status), _now())).lastrowid


def get_all_incidents(status=None):
    q, args = "SELECT * FROM incidents", ()
    if status:
        q, args = q + " WHERE status=?", (status,)
    return [dict(r) for r in _db().execute(q + " ORDER BY id", args)]


def get_all_traffic():
    return [dict(r) for r in _db().execute("SELECT * FROM traffic_events ORDER BY id")]


def get_incident_history(incident_id):
    return [dict(r) for r in _db().execute(
        "SELECT * FROM incident_history WHERE incident_id=? ORDER BY id", (incident_id,))]


def update_incident_status(incident_id, status, changed_by="system"):
    """open -> acknowledged -> closed only. Saves who and when."""
    status = ALIASES.get(status, status)
    db = _db()
    row = db.execute("SELECT status FROM incidents WHERE id=?", (incident_id,)).fetchone()
    if row is None:
        raise KeyError(f"no incident {incident_id}")
    if NEXT_STATUS.get(row["status"]) != status:
        raise ValueError(f"cannot go {row['status']} -> {status}")
    t = _now()
    with db:
        db.execute("UPDATE incidents SET status=?, updated_at=? WHERE id=?", (status, t, incident_id))
        db.execute("""INSERT INTO incident_history(incident_id,from_status,to_status,
                      changed_by,changed_at) VALUES (?,?,?,?,?)""",
                   (incident_id, row["status"], status, changed_by, t))


def generate_alert(incident):
    """Team decision: console line + a row in the alerts table."""
    msg = (f"NEW {str(incident.get('type')).upper()} at {incident.get('location')} "
           f"(severity: {incident.get('severity')}) - needs human verification")
    print(f"[ALERT] incident #{incident.get('id')}: {msg}")
    if incident.get("id") is not None:
        db = _db()
        with db:
            db.execute("INSERT INTO alerts(incident_id,channel,message,created_at) VALUES (?,?,?,?)",
                       (incident["id"], "console", msg, _now()))
    return msg