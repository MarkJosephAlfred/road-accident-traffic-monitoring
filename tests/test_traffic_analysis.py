"""Tests for module 4 (traffic analysis).

Hand-made track records only: no video, no GPU, no ultralytics.

    pytest tests/test_traffic_analysis.py
    python tests/test_traffic_analysis.py
"""

import importlib.util
import json
import tempfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

CONTRACT_KEYS = {
    "event_type", "level", "zone_id", "track_ids", "mean_speed_px",
    "queue_length", "first_frame", "last_frame", "timestamp",
}


def load_module(relative_path, name):
    spec = importlib.util.spec_from_file_location(name, ROOT_DIR / relative_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


traffic_analysis = load_module("src/04_traffic_analysis/traffic_analysis.py", "traffic_analysis")
TrafficAnalyzer = traffic_analysis.TrafficAnalyzer
load_zones = traffic_analysis.load_zones
point_in_zone = traffic_analysis.point_in_zone


def track(frame, track_id, x, y, width=60.0, height=42.0):
    return {
        "frame_id": frame,
        "timestamp": round(frame / 30.0, 3),
        "track_id": track_id,
        "bbox": [x, y, x + width, y + height],
        "centroid": [x + width / 2.0, y + height / 2.0],
        "velocity_px": [0.0, 0.0],
        "history": [],
    }


def run(analyzer, frames):
    events = []
    for frame in frames:
        events += analyzer.update(frame, timestamp=frame[0].get("timestamp") if frame else None)
    events += analyzer.flush()
    return events


def lane_frames(frames, count, speed, start=0, lane_x=200, lane_y=300, spacing=110, stop_after=None):
    """count vehicles driving down one lane, optionally stopping at stop_after."""
    rows = []
    for offset in range(frames):
        travelled = offset if stop_after is None else min(offset, stop_after)
        row = []
        for index in range(count):
            x = lane_x + index * spacing - travelled * speed
            row.append(track(start + offset, index + 1, x, lane_y + index * 24))
        rows.append(row)
    return rows


def test_free_flow_is_quiet():
    frames = lane_frames(200, count=6, speed=8)
    assert run(TrafficAnalyzer(), frames) == []


def test_a_stopped_cluster_is_a_blockage():
    frames = lane_frames(240, count=6, speed=8, stop_after=60)
    events = run(TrafficAnalyzer(), frames)
    assert len(events) == 1, events
    event = events[0]
    assert set(event.keys()) == CONTRACT_KEYS
    assert event["event_type"] == "blockage"
    assert event["level"] in ("low", "medium", "high")
    assert event["zone_id"] == "full_frame"
    assert event["queue_length"] >= 3
    assert event["mean_speed_px"] <= 1.2
    assert event["first_frame"] < event["last_frame"]


def test_slow_dense_traffic_is_congestion():
    # free flow first, so the zone learns what normal looks like here
    frames = lane_frames(150, count=6, speed=12)
    frames += lane_frames(240, count=8, speed=3.5, start=150)
    analyzer = TrafficAnalyzer()
    events = run(analyzer, frames)
    assert len(events) == 1, events
    event = events[0]
    assert event["event_type"] == "congestion"
    assert event["level"] in ("low", "medium", "high")
    assert event["queue_length"] >= 5
    assert event["mean_speed_px"] > 1.2


def test_congestion_needs_some_dense_traffic():
    # one slow car on an empty road is not congestion
    frames = lane_frames(240, count=1, speed=3.0)
    assert run(TrafficAnalyzer(), frames) == []


def test_reference_speed_lets_a_camera_start_congested():
    frames = lane_frames(240, count=8, speed=3.0)
    events = run(TrafficAnalyzer(reference_speed_px=12.0), frames)
    assert len(events) == 1, events
    assert events[0]["event_type"] == "congestion"


def test_vehicles_outside_the_zone_do_not_count():
    zones = {"lane": {"bbox": [0, 0, 400, 200]}}
    frames = lane_frames(240, count=6, speed=8, lane_x=100, lane_y=600, stop_after=60)
    assert run(TrafficAnalyzer(zones=zones), frames) == []


def test_each_zone_reports_separately():
    zones = {
        "north": {"bbox": [0, 0, 640, 240]},
        "south": {"bbox": [0, 240, 640, 480]},
    }
    frames = []
    for frame in range(240):
        north = [
            track(frame, index + 1, 100 + index * 110 - (frame % 60) * 8, 60)
            for index in range(5)
        ]
        south = [
            track(frame, 100 + index, 300 + index * 60 - min(frame, 60) * 3, 320)
            for index in range(5)
        ]
        frames.append(north + south)

    events = run(TrafficAnalyzer(zones=zones), frames)
    assert len(events) == 1, events
    assert events[0]["zone_id"] == "south"
    assert events[0]["event_type"] == "blockage"


def test_zone_config_file_is_read():
    config = {
        "zones": {
            "lane_north": {"polygon": [[0, 0], [640, 0], [640, 200], [0, 200]]},
            "junction": [200, 200, 400, 400],
        }
    }
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "zones.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        zones = load_zones(path)

    assert set(zones.keys()) == {"lane_north", "junction"}
    assert point_in_zone(zones["lane_north"], (320, 100)) is True
    assert point_in_zone(zones["lane_north"], (320, 300)) is False
    assert point_in_zone(zones["junction"], (300, 300)) is True
    assert point_in_zone(zones["junction"], (100, 100)) is False
    assert point_in_zone(None, (0, 0)) is True


def test_zone_state_is_available_for_the_dashboard():
    analyzer = TrafficAnalyzer()
    for frame in lane_frames(60, count=4, speed=8):
        analyzer.update(frame, timestamp=frame[0]["timestamp"])
    state = analyzer.zone_state()["full_frame"]
    assert state["vehicle_count"] == 4
    assert state["mean_speed_px"] > 0
    assert state["queue_length"] == 0


def test_a_blockage_that_clears_is_reported_on_its_own():
    # traffic stops, then starts moving again: the event comes out mid-stream
    frames = lane_frames(150, count=6, speed=8, stop_after=40)
    frames += lane_frames(200, count=6, speed=8, start=150)
    analyzer = TrafficAnalyzer()
    reported = []
    for frame in frames:
        reported += analyzer.update(frame, timestamp=frame[0]["timestamp"])
    assert len(reported) == 1, reported
    assert reported[0]["event_type"] == "blockage"
    assert reported[0]["last_frame"] < 349


def test_flush_closes_an_open_incident():
    analyzer = TrafficAnalyzer()
    frames = lane_frames(140, count=6, speed=8, stop_after=60)
    reported = []
    for frame in frames:
        reported += analyzer.update(frame, timestamp=frame[0]["timestamp"])
    assert reported == []
    assert len(analyzer.flush()) == 1


def test_accepts_the_keys_module_2_emits_today():
    frames = []
    for frame in range(240):
        row = []
        for index in range(6):
            x = 100 + index * 110 - min(frame, 60) * 8
            row.append({
                "frame": frame,
                "track_id": index + 1,
                "bbox": (x, 300 + index * 24, x + 60, 342 + index * 24),
                "position": (x + 30, 321 + index * 24),
                "speed": 8.0,
                "class_id": 2,
            })
        frames.append(row)

    events = run(TrafficAnalyzer(), frames)
    assert len(events) == 1, events
    assert events[0]["event_type"] == "blockage"


if __name__ == "__main__":
    failures = 0
    for name, test in sorted(globals().items()):
        if name.startswith("test_") and callable(test):
            try:
                test()
                print("ok   ", name)
            except AssertionError as error:
                failures += 1
                print("FAIL ", name, error)
    print("failed:", failures)
    raise SystemExit(1 if failures else 0)
