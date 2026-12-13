"""Tests for module 3 (accident detection).

Hand-made track records only: no video, no GPU, no ultralytics. Every case
here is a shape of traffic we care about, so a change in thresholds that
breaks one of them shows up immediately.

    pytest tests/test_accident_detection.py
    python tests/test_accident_detection.py
"""

import importlib.util
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

CONTRACT_KEYS = {
    "event_type", "confidence", "status", "track_ids",
    "first_frame", "last_frame", "timestamp", "notes",
}


def load_module(relative_path, name):
    spec = importlib.util.spec_from_file_location(name, ROOT_DIR / relative_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


accident_detection = load_module("src/03_accident_detection/accident_detection.py", "accident_detection")
AccidentDetector = accident_detection.AccidentDetector


def track(frame, track_id, x, y, width=60.0, height=42.0):
    """One contract-shaped track record (data-contracts section 2)."""
    return {
        "frame_id": frame,
        "timestamp": round(frame / 30.0, 3),
        "track_id": track_id,
        "bbox": [x, y, x + width, y + height],
        "centroid": [x + width / 2.0, y + height / 2.0],
        "velocity_px": [0.0, 0.0],
        "history": [],
    }


def run(detector, frames):
    events = []
    for frame in frames:
        events += detector.update(frame, timestamp=frame[0].get("timestamp") if frame else None)
    events += detector.flush()
    return events


def merge_and_stop_frames(total=120, stop_at=60):
    """Two cars drive at each other, then sit merged and stopped."""
    frames = []
    for frame in range(total):
        if frame < stop_at:
            left = 120 + frame * 6
            right = 460 - frame * 6
        else:
            left, right = 268, 300
        frames.append([
            track(frame, 1, left, 300),
            track(frame, 2, right, 300),
        ])
    return frames


def test_merge_and_stop_is_one_accident():
    events = run(AccidentDetector(), merge_and_stop_frames())
    assert len(events) == 1, events
    event = events[0]
    assert set(event.keys()) == CONTRACT_KEYS
    assert event["event_type"] == "accident"
    assert event["status"] == "suspected"
    assert event["track_ids"] == [1, 2]
    assert 0.0 < event["confidence"] <= 0.95
    assert event["first_frame"] < event["last_frame"]
    assert "merged" in event["notes"]


def test_flowing_traffic_is_quiet():
    frames = []
    for frame in range(150):
        frames.append([
            track(frame, track_id, 40 + (frame * 7) % 900, 200 + track_id * 70)
            for track_id in range(1, 7)
        ])
    assert run(AccidentDetector(), frames) == []


def test_parked_cars_are_quiet():
    # a car park: everything is still, and none of them ever moved
    frames = [
        [track(frame, track_id, 60 + track_id * 120, 240) for track_id in range(1, 6)]
        for frame in range(150)
    ]
    assert run(AccidentDetector(), frames) == []


def test_red_light_is_quiet():
    # everyone stops together in separate lanes: a light, not a crash
    frames = []
    for frame in range(150):
        row = []
        for index in range(4):
            x = 100 + index * 220
            if frame < 40:
                x += (40 - frame) * 5
            row.append(track(frame, index + 1, x, 300))
        frames.append(row)
    assert run(AccidentDetector(), frames) == []


def test_stopped_in_a_live_lane():
    frames = []
    for frame in range(140):
        row = [track(frame, 1, 240 if frame >= 30 else 240 - (30 - frame) * 5, 300)]
        # traffic keeps moving past the stopped car
        for index in range(2, 6):
            row.append(track(frame, index, 40 + (frame * 9 + index * 130) % 800, 380))
        frames.append(row)

    events = run(AccidentDetector(), frames)
    assert len(events) == 1, events
    assert 1 in events[0]["track_ids"]
    assert "live lane" in events[0]["notes"]


def test_hard_braking_is_flagged_but_weaker():
    frames = []
    for frame in range(90):
        x = 100 + frame * 12 if frame < 30 else 460
        frames.append([track(frame, 7, x, 300)])
    events = run(AccidentDetector(), frames)
    assert len(events) == 1, events
    assert events[0]["track_ids"] == [7]
    assert events[0]["confidence"] < 0.6


def test_incident_is_not_reported_twice():
    detector = AccidentDetector()
    events = []
    for frame in range(240):
        row = []
        if frame < 180:
            left, right = (268, 300) if frame >= 60 else (120 + frame * 6, 460 - frame * 6)
            row = [track(frame, 1, left, 300), track(frame, 2, right, 300)]
        events += detector.update(row, timestamp=frame / 30.0)
    events += detector.flush()
    assert len(events) == 1, events


def test_flush_closes_an_open_incident():
    detector = AccidentDetector()
    frames = merge_and_stop_frames(total=90, stop_at=60)
    reported = []
    for frame in frames:
        reported += detector.update(frame)
    assert reported == []
    flushed = detector.flush()
    assert len(flushed) == 1


def test_accepts_the_keys_module_2_emits_today():
    # module 2 sends "frame" and "position" instead of frame_id and centroid
    frames = []
    for frame in range(120):
        if frame < 60:
            left, right = 120 + frame * 6, 460 - frame * 6
        else:
            left, right = 268, 300
        frames.append([
            {"frame": frame, "track_id": 1, "bbox": (left, 300, left + 60, 342),
             "position": (left + 30, 321), "speed": 6.0, "class_id": 2},
            {"frame": frame, "track_id": 2, "bbox": (right, 300, right + 60, 342),
             "position": (right + 30, 321), "speed": 6.0, "class_id": 2},
        ])

    events = run(AccidentDetector(), frames)
    assert len(events) == 1, events
    assert events[0]["track_ids"] == [1, 2]


def test_vanish_after_a_fast_approach():
    frames = []
    for frame in range(60):
        frames.append([track(frame, 3, 60 + frame * 14, 300)])
    for frame in range(60, 140):
        frames.append([])
    events = run(AccidentDetector(), frames)
    assert len(events) == 1, events
    assert "disappeared" in events[0]["notes"]


def test_a_track_leaving_the_frame_is_not_an_accident():
    # same fast track, but the frame is known and it drove out of the edge
    frames = []
    for frame in range(60):
        frames.append([track(frame, 3, 500 + frame * 4, 300)])
    for frame in range(60, 140):
        frames.append([])
    events = run(AccidentDetector(frame_size=(720, 480)), frames)
    assert events == []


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
