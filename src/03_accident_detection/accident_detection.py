"""Module 3: accident detection.

Input:  track records, docs/data-contracts.md section 2.
Output: accident events, docs/data-contracts.md section 3.

No pixels and no model of its own: a possible accident is decided from track
behaviour only. Four signals are used, all of them relative, so one set of
thresholds survives a change of camera angle or zoom:

    merge_stop    two or more tracks overlap and both come to a stop
    stopped_lane  a track sits still while the traffic around it keeps moving
    deceleration  a track's speed collapses to a fraction of what it was
    vanish        a fast track disappears abruptly instead of exiting the frame

Guards against the usual false alarms:

    parked cars    a track only counts as stopped in a lane if it was moving
                   earlier in its life, so a car parked all along never fires
    red lights     a whole lane stopping produces no incident: stopped_lane
                   needs other traffic still moving, and merge_stop needs two
                   tracks to merge, so a queue at a light stays quiet
    pulling over   a vehicle that stops and stays stopped without another
                   track merging into it only fires at stopped_lane confidence,
                   and a single slow track is not an accident on its own

One event per incident. An incident opens on its first evidence and its event
is emitted when it closes: no new evidence for close_after_frames, or the
incident has run for max_open_frames. That way the event carries a real
first_frame/last_frame span and module 5 is not re-alerted every frame.

Run it on its own for a synthetic demo:

    python src/03_accident_detection/accident_detection.py
"""

import math
from collections import defaultdict, deque


DEFAULT_SETTINGS = {
    # windows, in frames
    "fast_window": 5,           # frames used to measure the speed before braking
    "slow_window": 3,           # frames used to measure the speed after braking
    "history_frames": 30,       # per-track memory
    "stationary_frames": 25,    # how long "stopped" must last to count
    "vanish_gap": 12,           # frames missing before a track counts as gone
    # speeds are per-frame pixel displacement
    "moving_speed_px": 3.0,     # above this a track counts as moving
    "stopped_speed_px": 1.2,    # below this a track counts as stopped
    "decel_ratio": 0.4,         # after/before speed ratio that counts as braking
    "decel_min_speed_px": 4.0,  # must have been doing at least this to brake hard
    "decel_min_speed_norm": 0.10,  # and at least this many vehicle lengths per frame
    "max_step_norm": 1.0,       # a jump bigger than this is an ID switch, not motion
    "merge_factor": 1.6,        # centroids closer than this many diagonals
    "merge_speed_px": 2.0,      # both tracks at or below this: merged and stopped
    "border_margin_px": 10,     # lost this close to the edge = drove out of frame
    # incident handling
    "close_after_frames": 45,   # quiet frames before an incident is reported
    "max_open_frames": 300,     # longest an incident can stay open
}

# How much each signal on its own makes us believe there was an accident.
SIGNAL_SCORES = {
    "merge_stop": 0.72,
    "stopped_lane": 0.55,
    "deceleration": 0.45,
    "vanish": 0.40,
}

SIGNAL_ORDER = ["merge_stop", "stopped_lane", "deceleration", "vanish"]


def normalise_track(record, frame_id, timestamp):
    """Read one track record into the fields this module works with.

    Accepts the contract shape (section 2) and also the keys module 2 emits
    today ("position" for centroid, "frame" for frame_id), so this module runs
    against the tracker as it stands without anyone having to change the
    contract first. Returns None for a record we cannot place.
    """
    if not isinstance(record, dict):
        return None

    track_id = record.get("track_id")
    if track_id is None:
        return None

    centre = record.get("centroid")
    if centre is None:
        centre = record.get("position")
    if centre is None:
        centre = record.get("centre")

    diagonal = 0.0
    bbox = record.get("bbox")
    if bbox is not None and len(bbox) == 4:
        x1, y1, x2, y2 = (float(value) for value in bbox)
        diagonal = math.hypot(x2 - x1, y2 - y1)
        if centre is None:
            centre = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)

    if centre is None or len(centre) != 2:
        return None

    frame = record.get("frame_id")
    if frame is None:
        frame = record.get("frame", frame_id)

    stamp = record.get("timestamp")
    if stamp is None:
        stamp = timestamp if timestamp is not None else 0.0

    return {
        "track_id": int(track_id),
        "frame_id": int(frame),
        "timestamp": float(stamp),
        "centre": (float(centre[0]), float(centre[1])),
        "diagonal": diagonal,
        "class_id": record.get("class_id"),
    }


class AccidentDetector:
    """Watches the track stream and emits accident events.

    Feed it every frame with update(); it returns the events that closed on
    that frame (usually none). Call flush() at the end of a stream to close
    whatever is still open.
    """

    def __init__(self, frame_size=None, **settings):
        self.settings = dict(DEFAULT_SETTINGS)
        self.settings.update(settings)
        self.frame_size = frame_size      # (width, height) or None
        self.history = defaultdict(lambda: deque(maxlen=self.settings["history_frames"]))
        self.gone = set()
        self.incidents = []
        self.last_frame = -1

    # ------------------------------------------------------------------ input

    def update(self, tracks, frame_id=None, timestamp=None):
        """Take one frame of track records and return the events that closed."""
        records = list(tracks)
        frame = self._frame_of(records, frame_id)
        if frame <= self.last_frame:
            frame = self.last_frame + 1
        self.last_frame = frame

        seen = set()
        current = []
        for record in records:
            track = normalise_track(record, frame, timestamp)
            if track is None:
                continue
            self._remember(track)
            seen.add(track["track_id"])
            current.append(track)

        self.gone -= seen

        stamp = timestamp
        if stamp is None:
            stamp = current[0]["timestamp"] if current else 0.0

        evidence = self._collect_evidence(current, frame)
        evidence += self._vanished(frame)
        self._apply(evidence, frame, float(stamp))
        return self._close(frame)

    def flush(self):
        """Close every open incident now. Call at the end of a video."""
        events = [self._event(incident) for incident in self.incidents]
        self.incidents = []
        return events

    # -------------------------------------------------------------- track state

    def _frame_of(self, records, frame_id):
        if frame_id is not None:
            return int(frame_id)
        for record in records:
            if not isinstance(record, dict):
                continue
            frame = record.get("frame_id")
            if frame is None:
                frame = record.get("frame")
            if frame is not None:
                return int(frame)
        return self.last_frame + 1

    def _remember(self, track):
        """Append this sighting and work out how fast the track moved."""
        trail = self.history[track["track_id"]]
        speed = 0.0
        if trail:
            previous = trail[-1]
            gap = max(1, track["frame_id"] - previous["frame_id"])
            step = math.hypot(
                track["centre"][0] - previous["centre"][0],
                track["centre"][1] - previous["centre"][1],
            )
            # A box that jumps more than its own length in one frame is the
            # tracker handing the id to another vehicle, not a vehicle moving.
            # Start the trail again instead of reading it as a violent stop.
            if previous["diagonal"] > 0 and step > self.settings["max_step_norm"] * previous["diagonal"]:
                trail.clear()
            else:
                speed = step / gap
        trail.append({
            "frame_id": track["frame_id"],
            "timestamp": track["timestamp"],
            "centre": track["centre"],
            "diagonal": track["diagonal"],
            "speed": speed,
        })
        return speed

    def _speeds(self, track_id):
        return [sample["speed"] for sample in self.history.get(track_id, ())]

    def _was_moving(self, track_id):
        return max(self._speeds(track_id) or [0.0]) >= self.settings["moving_speed_px"]

    def _stopped_for(self, track_id):
        """How many trailing frames this track has been at or below stop speed."""
        count = 0
        for speed in reversed(self._speeds(track_id)):
            if speed > self.settings["stopped_speed_px"]:
                break
            count += 1
        return count

    # ---------------------------------------------------------------- evidence

    def _collect_evidence(self, current, frame):
        evidence = []
        speeds = {track["track_id"]: self._speeds(track["track_id"]) for track in current}
        moving = [
            track_id for track_id, trail in speeds.items()
            if trail and trail[-1] > self.settings["moving_speed_px"]
        ]

        stopped = []
        for track in current:
            track_id = track["track_id"]
            trail = speeds[track_id]
            if not trail:
                continue
            if trail[-1] <= self.settings["merge_speed_px"]:
                stopped.append(track)
            evidence += self._deceleration(track_id, trail, frame)

        evidence += self._merge_stop(stopped, frame)
        evidence += self._stopped_lane(stopped, moving, frame)
        return evidence

    def _deceleration(self, track_id, trail, frame):
        fast = self.settings["fast_window"]
        slow = self.settings["slow_window"]
        if len(trail) < fast + slow + 1:
            return []

        before = sum(trail[-fast - slow:-slow]) / float(fast)
        after = sum(trail[-slow:]) / float(slow)

        if before < self.settings["decel_min_speed_px"]:
            return []

        # scale-free floor too, so a slow crawl that stops is not "hard braking"
        diagonals = [sample["diagonal"] for sample in list(self.history[track_id])[-fast - slow:-slow]]
        size = sum(diagonals) / float(len(diagonals)) if diagonals else 0.0
        if size > 0 and before / size < self.settings["decel_min_speed_norm"]:
            return []

        if after > self.settings["decel_ratio"] * before:
            return []
        # a crash ends with the vehicle stopped, not merely slower
        if after > max(self.settings["stopped_speed_px"], 0.25 * before):
            return []

        return [{
            "track_ids": [track_id],
            "signal": "deceleration",
            "start_frame": frame - fast - slow,
            "key": "deceleration:%d" % track_id,
            "note": "track %d braked hard (%.1f to %.1f px/frame)" % (track_id, before, after),
        }]

    def _merge_stop(self, stopped, frame):
        if len(stopped) < 2:
            return []

        evidence = []
        pairs_done = set()
        for index, first in enumerate(stopped):
            for second in stopped[index + 1:]:
                first_id = first["track_id"]
                second_id = second["track_id"]
                if (first_id, second_id) in pairs_done:
                    continue

                # both have to be stopped, not just slow, and for a moment
                if self._stopped_for(first_id) < 3 or self._stopped_for(second_id) < 3:
                    continue

                distance = math.hypot(
                    first["centre"][0] - second["centre"][0],
                    first["centre"][1] - second["centre"][1],
                )
                diagonal = (first["diagonal"] + second["diagonal"]) / 2.0
                if diagonal <= 0:
                    diagonal = 1.0
                if distance > self.settings["merge_factor"] * diagonal:
                    continue

                pairs_done.add((first_id, second_id))
                evidence.append({
                    "track_ids": sorted([first_id, second_id]),
                    "signal": "merge_stop",
                    "start_frame": frame - self._stopped_for(first_id),
                    "key": "merge_stop:%d,%d" % (first_id, second_id),
                    "note": "tracks %d and %d merged and both stopped" % (first_id, second_id),
                })
        return evidence

    def _stopped_lane(self, stopped, moving, frame):
        evidence = []
        for track in stopped:
            track_id = track["track_id"]
            held = self._stopped_for(track_id)
            if held < self.settings["stationary_frames"]:
                continue
            # a car that never moved is parked, not crashed
            if not self._was_moving(track_id):
                continue
            # a lane that all stopped together is a red light, not an accident
            others_moving = len([other for other in moving if other != track_id])
            if others_moving < 2:
                continue
            evidence.append({
                "track_ids": [track_id],
                "signal": "stopped_lane",
                "start_frame": frame - held,
                "key": "stopped_lane:%d" % track_id,
                "note": "track %d stopped in a live lane for %d frames" % (track_id, held),
            })
        return evidence

    def _vanished(self, frame):
        evidence = []
        gap = self.settings["vanish_gap"]
        for track_id, trail in self.history.items():
            if not trail or track_id in self.gone:
                continue
            last = trail[-1]
            if frame - last["frame_id"] < gap:
                continue
            if last["speed"] < self.settings["decel_min_speed_px"]:
                self.gone.add(track_id)
                continue
            if self._left_the_frame(last["centre"], last["diagonal"]):
                self.gone.add(track_id)
                continue
            self.gone.add(track_id)
            evidence.append({
                "track_ids": [track_id],
                "signal": "vanish",
                "start_frame": last["frame_id"],
                "key": "vanish:%d" % track_id,
                "note": "track %d disappeared after a fast approach" % track_id,
            })
        return evidence

    def _left_the_frame(self, centre, diagonal):
        if not self.frame_size:
            return False
        width, height = self.frame_size
        margin = self.settings["border_margin_px"] + diagonal * 0.25
        x, y = centre
        return x <= margin or y <= margin or x >= width - margin or y >= height - margin

    # --------------------------------------------------------------- incidents

    def _apply(self, evidence, frame, timestamp):
        """Fold this frame's evidence into the open incidents.

        Evidence that touches an incident joins it. Two incidents that this
        frame's evidence connects are folded together, so one crash stays one
        event instead of splitting into a per-track event and a per-pair one.
        """
        for item in evidence:
            wanted = set(item["track_ids"])
            matches = [incident for incident in self.incidents if incident["track_ids"] & wanted]

            if matches:
                incident = matches[0]
                for extra in matches[1:]:
                    incident["track_ids"] |= extra["track_ids"]
                    incident["first_frame"] = min(incident["first_frame"], extra["first_frame"])
                    incident["last_frame"] = max(incident["last_frame"], extra["last_frame"])
                    incident["last_evidence"] = max(incident["last_evidence"], extra["last_evidence"])
                    for name in extra["signals"]:
                        if name not in incident["signals"]:
                            incident["signals"].append(name)
                    incident["notes"].update(extra["notes"])
                    self.incidents.remove(extra)
            else:
                incident = {
                    "track_ids": set(),
                    "first_frame": item["start_frame"],
                    "last_frame": frame,
                    "timestamp": timestamp,
                    "last_evidence": frame,
                    "signals": [],
                    "notes": {},
                }
                self.incidents.append(incident)

            incident["track_ids"].update(wanted)
            incident["first_frame"] = min(incident["first_frame"], item["start_frame"])
            incident["last_frame"] = max(incident["last_frame"], frame)
            incident["last_evidence"] = frame
            incident["timestamp"] = timestamp

            if item["signal"] not in incident["signals"]:
                incident["signals"].append(item["signal"])
            incident["notes"][item["key"]] = item["note"]

    def _score(self, incident):
        scores = [SIGNAL_SCORES[name] for name in incident["signals"]]
        if not scores:
            return 0.0
        bonus = 0.05 * (len(scores) - 1)
        return min(0.95, max(scores) + bonus)

    def _notes(self, incident):
        parts = []
        for name in SIGNAL_ORDER:
            prefix = name + ":"
            for key, note in incident["notes"].items():
                if key.startswith(prefix) and note not in parts:
                    parts.append(note)
        return "; ".join(parts)

    def _event(self, incident):
        return {
            "event_type": "accident",
            "confidence": round(self._score(incident), 2),
            "status": "suspected",
            "track_ids": sorted(incident["track_ids"]),
            "first_frame": int(incident["first_frame"]),
            "last_frame": int(incident["last_frame"]),
            "timestamp": round(float(incident["timestamp"]), 3),
            "notes": self._notes(incident),
        }

    def _close(self, frame):
        events = []
        still_open = []
        for incident in self.incidents:
            quiet = frame - incident["last_evidence"]
            if quiet >= self.settings["close_after_frames"]:
                events.append(self._event(incident))
            elif frame - incident["first_frame"] >= self.settings["max_open_frames"]:
                events.append(self._event(incident))
            else:
                still_open.append(incident)
        self.incidents = still_open
        return events


def detect_accidents(frames, frame_size=None, **settings):
    """Generator over a whole stream: frames is an iterable of track lists."""
    detector = AccidentDetector(frame_size=frame_size, **settings)
    for frame in frames:
        for event in detector.update(frame):
            yield event
    for event in detector.flush():
        yield event


if __name__ == "__main__":
    # Synthetic demo: two cars approach, merge and stop. No video needed.
    detector = AccidentDetector()
    events = []
    for frame in range(80):
        first_x = 100 + max(0, 60 - frame) * 4
        second_x = 200 - max(0, 60 - frame) * 4
        stopped = frame >= 60
        tracks = [
            {"frame_id": frame, "timestamp": frame / 30.0, "track_id": 1,
             "bbox": [first_x, 300, first_x + 60, 340], "centroid": [first_x + 30.0, 320.0]},
            {"frame_id": frame, "timestamp": frame / 30.0, "track_id": 2,
             "bbox": [second_x, 300, second_x + 60, 340], "centroid": [second_x + 30.0, 320.0]},
        ]
        if stopped:
            tracks = [
                {"frame_id": frame, "timestamp": frame / 30.0, "track_id": 1,
                 "bbox": [160, 300, 220, 340], "centroid": [190.0, 320.0]},
                {"frame_id": frame, "timestamp": frame / 30.0, "track_id": 2,
                 "bbox": [196, 300, 256, 340], "centroid": [226.0, 320.0]},
            ]
        events += detector.update(tracks, timestamp=frame / 30.0)
    events += detector.flush()
    print("accident events:", len(events))
    for event in events:
        print(" ", event)
