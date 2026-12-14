"""Tests for Module 5 (database). Each test uses its own temporary DB file."""
import sqlite3

import pytest

from database import (
    acknowledge_alert,
    generate_alert,
    get_alerts,
    get_all_incidents,
    get_connection,
    get_incident,
    find_active_incident,
    get_status_history,
    initialize_database,
    save_or_update_incident,
    save_incident,
    update_incident_duration,
    update_incident_status,
)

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


# ======================================================================
# Step 3: save_incident / get_all_incidents
# ======================================================================
def make_accident(**over):
    data = {"type": "accident", "location": "Road A",
            "timestamp": "2026-12-03 17:30:00", "duration": 30,
            "severity": "high", "source": "cam1",
            "vehicle_ids": [12, 15], "indicators": ["sudden_stop", "collision"],
            "confidence": 0.85}
    data.update(over)
    return data


def make_blockage(**over):
    data = {"type": "blockage", "location": "Road B",
            "timestamp": "2026-12-03 18:00:00", "duration": 120,
            "severity": "medium", "source": "cam2",
            "blocked_area": "lane 2", "vehicle_count": 25,
            "traffic_level": "heavy"}
    data.update(over)
    return data


def test_save_accident_returns_id_and_roundtrips(db_path):
    iid = save_incident(make_accident(), db_path)
    assert iid == 1
    inc = get_all_incidents(db_path=db_path)[0]
    assert inc["type"] == "accident"
    assert inc["status"] == "open"
    assert inc["vehicle_ids"] == [12, 15]
    assert inc["indicators"] == ["sudden_stop", "collision"]
    assert inc["confidence"] == 0.85
    assert "blocked_area" not in inc


def test_save_blockage_roundtrips(db_path):
    save_incident(make_blockage(), db_path)
    inc = get_all_incidents(db_path=db_path)[0]
    assert inc["type"] == "blockage"
    assert inc["vehicle_count"] == 25
    assert inc["traffic_level"] == "heavy"
    assert "vehicle_ids" not in inc


def test_save_writes_first_history_row(db_path):
    iid = save_incident(make_accident(), db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT old_status, new_status FROM status_history WHERE incident_id=?", (iid,)
        ).fetchone()
    assert row["old_status"] is None and row["new_status"] == "open"


def test_pending_is_stored_as_open(db_path):
    save_incident(make_accident(status="pending"), db_path)
    assert get_all_incidents(db_path=db_path)[0]["status"] == "open"


def test_same_location_reuses_road(db_path):
    save_incident(make_accident(), db_path)
    save_incident(make_accident(timestamp="2026-12-03 19:00:00"), db_path)
    with get_connection(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM roads").fetchone()[0] == 1


def test_defaults_for_optional_fields(db_path):
    save_incident({"type": "blockage", "location": "Road C"}, db_path)
    inc = get_all_incidents(db_path=db_path)[0]
    assert inc["source"] == "unknown"
    assert inc["duration"] == 0
    assert inc["timestamp"]  # filled with "now"


@pytest.mark.parametrize("bad", [
    {"type": "fire", "location": "Road A"},
    {"type": "accident"},
    {"type": "accident", "location": "Road A", "status": "weird"},
    {"location": "Road A"},
])
def test_invalid_input_raises_value_error(db_path, bad):
    with pytest.raises(ValueError):
        save_incident(bad, db_path)


def test_failed_save_leaves_nothing_behind(db_path):
    with pytest.raises(sqlite3.IntegrityError):
        save_incident(make_accident(severity="extreme"), db_path)
    with get_connection(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM status_history").fetchone()[0] == 0


def test_get_all_empty_db(db_path):
    assert get_all_incidents(db_path=db_path) == []


def test_get_all_newest_first(db_path):
    save_incident(make_accident(timestamp="2026-12-03 10:00:00"), db_path)
    save_incident(make_accident(timestamp="2026-12-03 12:00:00"), db_path)
    stamps = [i["timestamp"] for i in get_all_incidents(db_path=db_path)]
    assert stamps == sorted(stamps, reverse=True)


def test_get_all_filters(db_path):
    save_incident(make_accident(), db_path)
    save_incident(make_blockage(), db_path)
    save_incident(make_blockage(status="closed"), db_path)
    assert len(get_all_incidents(incident_type="blockage", db_path=db_path)) == 2
    assert len(get_all_incidents(status="closed", db_path=db_path)) == 1
    assert len(get_all_incidents(status="open", incident_type="accident", db_path=db_path)) == 1


# ======================================================================
# Step 4: update_incident_status / history
# ======================================================================
def test_update_status_changes_status_and_logs(db_path):
    iid = save_incident(make_accident(), db_path)
    assert update_incident_status(iid, "acknowledged", db_path) is True
    assert get_incident(iid, db_path)["status"] == "acknowledged"
    history = get_status_history(iid, db_path)
    assert [(h["old_status"], h["new_status"]) for h in history] == [
        (None, "open"), ("open", "acknowledged")]


def test_full_lifecycle(db_path):
    iid = save_incident(make_blockage(), db_path)
    update_incident_status(iid, "acknowledged", db_path)
    update_incident_status(iid, "closed", db_path)
    assert get_incident(iid, db_path)["status"] == "closed"
    assert len(get_status_history(iid, db_path)) == 3


def test_open_can_close_directly(db_path):
    iid = save_incident(make_blockage(), db_path)
    assert update_incident_status(iid, "closed", db_path) is True


def test_closed_is_final(db_path):
    iid = save_incident(make_blockage(), db_path)
    update_incident_status(iid, "closed", db_path)
    with pytest.raises(ValueError):
        update_incident_status(iid, "open", db_path)


def test_same_status_rejected(db_path):
    iid = save_incident(make_blockage(), db_path)
    with pytest.raises(ValueError):
        update_incident_status(iid, "open", db_path)


def test_update_unknown_incident_or_status(db_path):
    iid = save_incident(make_blockage(), db_path)
    with pytest.raises(ValueError):
        update_incident_status(999, "closed", db_path)
    with pytest.raises(ValueError):
        update_incident_status(iid, "weird", db_path)


def test_get_incident_missing_returns_none(db_path):
    assert get_incident(42, db_path) is None


# ======================================================================
# Step 5: alerts
# ======================================================================
def test_high_severity_accident_is_critical(db_path, capsys):
    iid = save_incident(make_accident(), db_path)
    alert = generate_alert({"id": iid}, db_path)
    assert alert["level"] == "critical"
    assert alert["incident_id"] == iid
    assert alert["acknowledged"] == 0
    assert "Human verification" in alert["message"]
    assert "[CRITICAL]" in capsys.readouterr().out


def test_alert_levels(db_path):
    a = save_incident(make_accident(severity="low"), db_path)
    b = save_incident(make_blockage(severity="low", traffic_level="light"), db_path)
    c = save_incident(make_blockage(severity="low", traffic_level="heavy"), db_path)
    assert generate_alert({"id": a}, db_path)["level"] == "warning"
    assert generate_alert({"id": b}, db_path)["level"] == "info"
    assert generate_alert({"id": c}, db_path)["level"] == "warning"


def test_duplicate_alert_is_skipped(db_path):
    iid = save_incident(make_accident(), db_path)
    assert generate_alert({"id": iid}, db_path) is not None
    assert generate_alert({"id": iid}, db_path) is None
    assert len(get_alerts(db_path=db_path)) == 1


def test_escalation_creates_new_alert(db_path):
    iid = save_incident(make_accident(severity="medium"), db_path)
    assert generate_alert({"id": iid}, db_path)["level"] == "warning"
    assert generate_alert({"id": iid, "severity": "high"}, db_path)["level"] == "critical"
    assert len(get_alerts(db_path=db_path)) == 2


def test_console_channel_can_be_disabled(db_path, capsys):
    iid = save_incident(make_accident(), db_path)
    generate_alert({"id": iid}, db_path, channels=("dashboard",))
    assert capsys.readouterr().out == ""


def test_alert_requires_saved_incident(db_path):
    with pytest.raises(ValueError):
        generate_alert({"type": "accident", "location": "Road A"}, db_path)
    with pytest.raises(ValueError):
        generate_alert({"id": 999}, db_path)


def test_get_and_acknowledge_alerts(db_path):
    iid = save_incident(make_accident(), db_path)
    alert = generate_alert({"id": iid}, db_path)
    assert len(get_alerts(unacknowledged_only=True, db_path=db_path)) == 1
    assert acknowledge_alert(alert["id"], db_path) is True
    assert get_alerts(unacknowledged_only=True, db_path=db_path) == []
    assert acknowledge_alert(999, db_path) is False


# ======================================================================
# Duration tracking
# ======================================================================
def test_update_duration(db_path):
    iid = save_incident(make_blockage(duration=10), db_path)
    assert update_incident_duration(iid, 300, db_path) is True
    assert get_incident(iid, db_path)["duration"] == 300


@pytest.mark.parametrize("bad", [-1, "abc", None])
def test_update_duration_rejects_bad_values(db_path, bad):
    iid = save_incident(make_blockage(), db_path)
    with pytest.raises(ValueError):
        update_incident_duration(iid, bad, db_path)


def test_update_duration_unknown_or_closed(db_path):
    with pytest.raises(ValueError):
        update_incident_duration(999, 5, db_path)
    iid = save_incident(make_blockage(), db_path)
    update_incident_status(iid, "closed", db_path)
    with pytest.raises(ValueError):
        update_incident_duration(iid, 5, db_path)


def test_find_active_incident(db_path):
    assert find_active_incident("Road B", "blockage", db_path) is None
    iid = save_incident(make_blockage(), db_path)
    assert find_active_incident("Road B", "blockage", db_path)["id"] == iid
    assert find_active_incident("Road B", "accident", db_path) is None
    update_incident_status(iid, "closed", db_path)
    assert find_active_incident("Road B", "blockage", db_path) is None


def test_save_or_update_creates_then_updates(db_path):
    first_id, created = save_or_update_incident(make_blockage(duration=10), db_path)
    assert created is True
    second_id, created = save_or_update_incident(make_blockage(duration=60), db_path)
    assert (second_id, created) == (first_id, False)
    incidents = get_all_incidents(db_path=db_path)
    assert len(incidents) == 1
    assert incidents[0]["duration"] == 60


def test_save_or_update_new_incident_after_close(db_path):
    first_id, _ = save_or_update_incident(make_blockage(), db_path)
    update_incident_status(first_id, "closed", db_path)
    second_id, created = save_or_update_incident(make_blockage(), db_path)
    assert created is True and second_id != first_id


def test_save_or_update_other_road_is_separate(db_path):
    save_or_update_incident(make_blockage(location="Road B"), db_path)
    _, created = save_or_update_incident(make_blockage(location="Road C"), db_path)
    assert created is True


def test_save_or_update_still_validates(db_path):
    with pytest.raises(ValueError):
        save_or_update_incident({"type": "fire", "location": "Road A"}, db_path)