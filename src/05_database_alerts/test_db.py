"""Tests for Module 5 (database). Each test uses its own temporary DB file."""
import sqlite3

import pytest

from database import get_connection, initialize_database

EXPECTED_TABLES = {
    "roads", "incidents", "accident_details",
    "blockage_details", "status_history", "alerts",
}


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "test.db"
    initialize_database(path)
    return path


def _tables(db_path):
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    return {r["name"] for r in rows}


# ---------- initialize_database ----------
def test_initialize_creates_all_tables(db_path):
    assert _tables(db_path) == EXPECTED_TABLES


def test_initialize_is_idempotent(db_path):
    initialize_database(db_path)
    initialize_database(db_path)
    assert _tables(db_path) == EXPECTED_TABLES


def test_initialize_creates_parent_folder(tmp_path):
    path = tmp_path / "nested" / "dir" / "x.db"
    initialize_database(path)
    assert path.exists()


# ---------- get_connection ----------
def test_foreign_keys_enabled(db_path):
    with get_connection(db_path) as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_rows_behave_like_dicts(db_path):
    with get_connection(db_path) as conn:
        conn.execute("INSERT INTO roads (name) VALUES ('Road A')")
        row = conn.execute("SELECT * FROM roads").fetchone()
    assert row["name"] == "Road A"


def test_rollback_on_error(db_path):
    with pytest.raises(RuntimeError):
        with get_connection(db_path) as conn:
            conn.execute("INSERT INTO roads (name) VALUES ('Road B')")
            raise RuntimeError("boom")
    with get_connection(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM roads").fetchone()[0] == 0


# ---------- schema constraints ----------
def _insert_incident(conn, **over):
    data = {"type": "accident", "location": "Road A",
            "timestamp": "2026-12-03 17:30:00", "source": "cam1"}
    data.update(over)
    cols = ", ".join(data)
    marks = ", ".join("?" for _ in data)
    return conn.execute(
        f"INSERT INTO incidents ({cols}) VALUES ({marks})", tuple(data.values())
    )


def test_default_status_is_open(db_path):
    with get_connection(db_path) as conn:
        _insert_incident(conn)
        assert conn.execute("SELECT status FROM incidents").fetchone()[0] == "open"


@pytest.mark.parametrize("field,value", [
    ("type", "fire"),
    ("status", "pending"),
    ("severity", "extreme"),
])
def test_invalid_enum_values_rejected(db_path, field, value):
    with pytest.raises(sqlite3.IntegrityError):
        with get_connection(db_path) as conn:
            _insert_incident(conn, **{field: value})


def test_incident_requires_source(db_path):
    with pytest.raises(sqlite3.IntegrityError):
        with get_connection(db_path) as conn:
            conn.execute(
                "INSERT INTO incidents (type, location, timestamp) "
                "VALUES ('accident', 'Road A', '2026-12-03 17:30:00')"
            )


def test_cascade_delete_removes_children(db_path):
    with get_connection(db_path) as conn:
        iid = _insert_incident(conn).lastrowid
        conn.execute("INSERT INTO accident_details (incident_id, confidence) VALUES (?, 0.8)", (iid,))
        conn.execute("INSERT INTO alerts (incident_id, level, message) VALUES (?, 'critical', 'x')", (iid,))
        conn.execute("DELETE FROM incidents WHERE id = ?", (iid,))
        assert conn.execute("SELECT COUNT(*) FROM accident_details").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0] == 0


def test_confidence_must_be_between_0_and_1(db_path):
    with pytest.raises(sqlite3.IntegrityError):
        with get_connection(db_path) as conn:
            iid = _insert_incident(conn).lastrowid
            conn.execute("INSERT INTO accident_details (incident_id, confidence) VALUES (?, 1.5)", (iid,))