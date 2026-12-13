"""Module 4: traffic analysis.

Input:  track records, docs/data-contracts.md section 2.
Output: traffic events, docs/data-contracts.md section 4.

Per zone, over a sliding window of frames, it measures how many vehicles are
there, how fast they move, how many are slow and how many have stopped, and
turns that into one of two events:

    blockage    vehicles have stopped inside the zone and are not moving
    congestion  vehicles are moving, but slowly and densely

Zones are polygons (or rectangles) in frame pixels, one set per camera, kept
in a JSON file:

    {
      "zones": {
        "lane_north": {"polygon": [[120, 240], [520, 240], [640, 480], [40, 480]]},
        "junction":   {"bbox": [300, 200, 560, 400]}
      }
    }

    analyzer = TrafficAnalyzer(zones=load_zones("zones.json"))

With no zones the whole frame is one zone called "full_frame", which is the
right setting while a camera has not been drawn on yet.

Speeds are per-frame pixel displacement, so the thresholds mean the same thing
at any zoom. If a camera's free-flow speed is already known, pass it as
reference_speed_px and the zone does not have to learn it. Whether traffic is "slow" is judged against the zone's own
free-flow speed, which the module learns as it watches (an exponential moving
average of the zone's mean speed while traffic is moving). That way nobody has
to hand-tune a speed per camera.

One event per incident per zone: it opens on the first qualifying window and is
emitted when the zone has been clear for close_after_frames, or when the
incident has run for max_open_frames. A blockage that lasts for hours therefore
reports in chunks instead of one endless event, and module 5 is not re-alerted
every frame.

Run it on its own for a synthetic demo:

    python src/04_traffic_analysis/traffic_analysis.py
"""

import json
import math
from collections import defaultdict, deque


DEFAULT_SETTINGS = {
    "window_frames": 90,              # sliding window, about 3 s at 30 fps
    "history_frames": 240,            # per-track sample memory, frames
    "slow_speed_px": 2.5,             # at or below this a vehicle is slow
    "slow_ratio": 0.5,                # or this share of the zone's free-flow speed
    "stopped_speed_px": 1.2,          # at or below this a vehicle has stopped
    "blockage_min_vehicles": 3,       # stopped vehicles that make a blockage
    "blockage_stopped_fraction": 0.5, # share of stopped samples in the window
    "blockage_medium_vehicles": 4,    # queue length for level medium
    "blockage_high_vehicles": 8,      # queue length for level high
    "congestion_min_vehicles": 5,     # vehicles that make a zone busy
    "congestion_ratio": 0.5,          # mean speed / free-flow speed to call it slow
    "congestion_medium_ratio": 0.4,
    "congestion_high_ratio": 0.25,
    "baseline_alpha": 0.02,           # how fast the learned free-flow speed moves
    "baseline_floor_ratio": 0.8,      # only learn from windows near free flow
    "baseline_ceiling_ratio": 1.5,    # and never let a one-frame spike inflate it
    "baseline_start_ratio": 2.0,      # clearly flowing traffic before we learn at all
    "reference_speed_px": None,       # free-flow speed for this camera, if known
    "close_after_frames": 90,         # clear frames before an incident is reported
    "max_open_frames": 900,           # longest an incident can stay open
}


def normalise_track(record, frame_id, timestamp):
    """Read one track record into the fields this module works with.

    Accepts the contract shape (section 2) and also the keys module 2 emits
    today ("position" for centroid, "frame" for frame_id), so this module runs
    against the tracker as it stands without anyone changing the contract.
    Returns None for a record we cannot place.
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


def parse_zone(spec):
    """Turn one zone entry from the config file into something we can test.

    None means the whole frame. A list of four numbers is a rectangle, a list
    of [x, y] points is a polygon. A dict may hold either under "bbox" or
    "polygon".
    """
    if spec is None:
        return None

    if isinstance(spec, dict):
        if "polygon" in spec:
            spec = spec["polygon"]
        elif "bbox" in spec:
            spec = spec["bbox"]
        else:
            raise ValueError("zone needs a 'polygon' or a 'bbox'")

    if not isinstance(spec, (list, tuple)) or not spec:
        raise ValueError("zone must be a polygon or a [x1, y1, x2, y2] box")

    if all(isinstance(value, (int, float)) for value in spec):
        if len(spec) != 4:
            raise ValueError("a zone box needs four numbers: x1, y1, x2, y2")
        x1, y1, x2, y2 = (float(value) for value in spec)
        return ("bbox", (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)))

    points = []
    for point in spec:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError("a polygon point needs two numbers: x, y")
        points.append((float(point[0]), float(point[1])))
    if len(points) < 3:
        raise ValueError("a polygon needs at least three points")
    return ("polygon", points)


def load_zones(path):
    """Read a zones config file -> {zone_id: parsed zone}."""
    with open(path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)

    if isinstance(raw, dict) and "zones" in raw:
        raw = raw["zones"]
    if not isinstance(raw, dict):
        raise ValueError("zones file must hold a mapping of zone id to zone")

    zones = {}
    for zone_id, spec in raw.items():
        zones[str(zone_id)] = parse_zone(spec)
    return zones


def point_in_zone(zone, point):
    """Is this centroid inside the zone? zone=None means the whole frame."""
    if zone is None:
        return True

    kind, shape = zone
    x, y = point

    if kind == "bbox":
        x1, y1, x2, y2 = shape
        return x1 <= x <= x2 and y1 <= y <= y2

    inside = False
    count = len(shape)
    previous = count - 1
    for index in range(count):
        xi, yi = shape[index]
        xj, yj = shape[previous]
        if (yi > y) != (yj > y):
            crossing = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < crossing:
                inside = not inside
        previous = index
    return inside


class TrafficAnalyzer:
    """Watches the track stream and emits blockage / congestion events."""

    def __init__(self, zones=None, **settings):
        self.settings = dict(DEFAULT_SETTINGS)
        self.settings.update(settings)

        if zones is None:
            zones = {"full_frame": None}

        self.zones = {}
        for zone_id, spec in zones.items():
            self.zones[zone_id] = {
                "area": parse_zone(spec) if spec is not None and not _is_parsed(spec) else spec,
                "samples": defaultdict(lambda: deque(maxlen=self.settings["history_frames"])),
                "baseline": None,
                "state": None,
            }

        self.incidents = {}
        self.last_frame = -1

    # ------------------------------------------------------------------ input

    def update(self, tracks, frame_id=None, timestamp=None):
        """Take one frame of track records and return the events that closed."""
        records = list(tracks)
        frame = self._frame_of(records, frame_id)
        if frame <= self.last_frame:
            frame = self.last_frame + 1
        self.last_frame = frame

        stamp = timestamp
        placed = []
        for record in records:
            track = normalise_track(record, frame, timestamp)
            if track is None:
                continue
            placed.append(track)
            if stamp is None:
                stamp = track["timestamp"]
        if stamp is None:
            stamp = 0.0

        for zone_id, zone in self.zones.items():
            self._sample(zone, placed, frame)
            state = self._measure(zone, frame)
            zone["state"] = state
            self._decide(zone_id, zone, state, frame, float(stamp))

        return self._close(frame)

    def flush(self):
        """Close every open incident now. Call at the end of a video."""
        events = [self._event(zone_id, incident) for zone_id, incident in self.incidents.items()]
        self.incidents = {}
        return events

    def zone_state(self):
        """Latest measurement per zone, for the dashboard or for debugging."""
        return {
            zone_id: dict(zone["state"]) if zone["state"] else None
            for zone_id, zone in self.zones.items()
        }

    # ---------------------------------------------------------------- sampling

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

    def _sample(self, zone, tracks, frame):
        """Keep this frame's speed for every track inside the zone."""
        for track in tracks:
            if not point_in_zone(zone["area"], track["centre"]):
                continue
            trail = zone["samples"][track["track_id"]]
            speed = 0.0
            if trail:
                previous = trail[-1]
                gap = max(1, track["frame_id"] - previous[0])
                step = math.hypot(
                    track["centre"][0] - previous[2],
                    track["centre"][1] - previous[3],
                )
                speed = step / gap
            trail.append((track["frame_id"], speed, track["centre"][0], track["centre"][1]))

    def _measure(self, zone, frame):
        """Summarise the sliding window for one zone. None when it is empty."""
        window_start = frame - self.settings["window_frames"]
        stopped_speed = self.settings["stopped_speed_px"]
        slow_speed = self._slow_limit(zone)

        speeds = []
        stopped_ids = []
        slow_ids = []
        stopped_samples = 0
        vehicle_count = 0

        for track_id in list(zone["samples"].keys()):
            trail = [sample for sample in zone["samples"][track_id] if sample[0] >= window_start]
            if not trail:
                del zone["samples"][track_id]
                continue
            if len(trail) < 2:
                # one sighting is no speed yet: do not call a new track stopped
                continue

            vehicle_count += 1
            track_speeds = [sample[1] for sample in trail]
            speeds.extend(track_speeds)
            stopped_samples += len([speed for speed in track_speeds if speed <= stopped_speed])

            average = sum(track_speeds) / float(len(track_speeds))
            if average <= stopped_speed:
                stopped_ids.append(track_id)
            if average <= slow_speed:
                slow_ids.append(track_id)

        if not speeds:
            return None

        mean_speed = sum(speeds) / float(len(speeds))

        # Learn what "normal" looks like in this zone, from free-flowing
        # traffic only. A rush hour must not become the new normal, or a
        # congestion that lasts would quietly stop counting as congestion.
        if zone["baseline"] is None:
            if mean_speed > slow_speed * self.settings["baseline_start_ratio"]:
                zone["baseline"] = mean_speed
        elif mean_speed >= zone["baseline"] * self.settings["baseline_floor_ratio"]:
            alpha = self.settings["baseline_alpha"]
            sample = min(mean_speed, zone["baseline"] * self.settings["baseline_ceiling_ratio"])
            zone["baseline"] = (1.0 - alpha) * zone["baseline"] + alpha * sample

        return {
            "frame_id": frame,
            "vehicle_count": vehicle_count,
            "mean_speed_px": round(mean_speed, 3),
            "baseline_speed_px": round(zone["baseline"], 3) if zone["baseline"] else None,
            "stopped_count": len(stopped_ids),
            "stopped_fraction": round(stopped_samples / float(len(speeds)), 3),
            "queue_length": len(slow_ids),
            "stopped_ids": sorted(stopped_ids),
            "slow_ids": sorted(slow_ids),
        }

    # -------------------------------------------------------------- classifying

    def _decide(self, zone_id, zone, state, frame, timestamp):
        kind, level, track_ids = None, None, []

        if state is not None:
            kind, level = self._classify(zone, state)
            if kind == "blockage":
                track_ids = state["stopped_ids"]
            elif kind == "congestion":
                track_ids = state["slow_ids"]

        incident = self.incidents.get(zone_id)

        if kind is None:
            # nothing to report: leave last_frame alone so the quiet frames
            # start counting and the incident closes on its own
            return

        if incident is not None and incident["event_type"] != kind:
            # the zone changed from congestion to blockage, or back: new incident
            self._retire(zone_id)
            incident = None

        if incident is None:
            incident = {
                "event_type": kind,
                "level": level,
                "zone_id": zone_id,
                "track_ids": set(),
                "mean_speed_px": state["mean_speed_px"],
                "queue_length": state["queue_length"],
                "first_frame": frame,
                "last_frame": frame,
                "timestamp": timestamp,
            }
            self.incidents[zone_id] = incident
        else:
            incident["level"] = level
            incident["mean_speed_px"] = state["mean_speed_px"]
            incident["queue_length"] = max(incident["queue_length"], state["queue_length"])
            incident["last_frame"] = max(incident["last_frame"], frame)
            incident["timestamp"] = timestamp

        incident["track_ids"].update(track_ids)

    def _classify(self, zone, state):
        settings = self.settings

        if (state["stopped_count"] >= settings["blockage_min_vehicles"]
                and state["stopped_fraction"] >= settings["blockage_stopped_fraction"]):
            queue = state["queue_length"]
            if queue >= settings["blockage_high_vehicles"]:
                level = "high"
            elif queue >= settings["blockage_medium_vehicles"]:
                level = "medium"
            else:
                level = "low"
            return "blockage", level

        if state["vehicle_count"] >= settings["congestion_min_vehicles"]:
            ratio = self._speed_ratio(zone, state["mean_speed_px"])
            if ratio <= settings["congestion_ratio"]:
                if ratio <= settings["congestion_high_ratio"]:
                    level = "high"
                elif ratio <= settings["congestion_medium_ratio"]:
                    level = "medium"
                else:
                    level = "low"
                return "congestion", level

        return None, None

    def _slow_limit(self, zone):
        """What counts as slow here: absolute floor, or half of free flow."""
        limit = self.settings["slow_speed_px"]
        baseline = self.settings["reference_speed_px"] or zone["baseline"]
        if baseline:
            limit = max(limit, baseline * self.settings["slow_ratio"])
        return limit

    def _speed_ratio(self, zone, mean_speed):
        """Mean speed as a share of this zone's free-flow speed."""
        baseline = self.settings["reference_speed_px"] or zone["baseline"]
        if not baseline or baseline <= self.settings["slow_speed_px"]:
            return 1.0
        return mean_speed / baseline

    # --------------------------------------------------------------- incidents

    def _retire(self, zone_id):
        incident = self.incidents.pop(zone_id, None)
        if incident is None:
            return []
        return [self._event(zone_id, incident)]

    def _event(self, zone_id, incident):
        return {
            "event_type": incident["event_type"],
            "level": incident["level"],
            "zone_id": zone_id,
            "track_ids": sorted(incident["track_ids"]),
            "mean_speed_px": round(float(incident["mean_speed_px"]), 2),
            "queue_length": int(incident["queue_length"]),
            "first_frame": int(incident["first_frame"]),
            "last_frame": int(incident["last_frame"]),
            "timestamp": round(float(incident["timestamp"]), 3),
        }

    def _close(self, frame):
        events = []
        for zone_id in list(self.incidents.keys()):
            incident = self.incidents[zone_id]
            quiet = frame - incident["last_frame"]
            if quiet >= self.settings["close_after_frames"]:
                events += self._retire(zone_id)
            elif frame - incident["first_frame"] >= self.settings["max_open_frames"]:
                events += self._retire(zone_id)
        return events


def _is_parsed(spec):
    """True for a zone already run through parse_zone."""
    if isinstance(spec, tuple) and len(spec) == 2 and spec[0] in ("bbox", "polygon"):
        return True
    return False


def analyse_traffic(frames, zones=None, **settings):
    """Generator over a whole stream: frames is an iterable of track lists."""
    analyzer = TrafficAnalyzer(zones=zones, **settings)
    for frame in frames:
        for event in analyzer.update(frame):
            yield event
    for event in analyzer.flush():
        yield event


if __name__ == "__main__":
    # Synthetic demo: six cars in one lane, then they stop. No video needed.
    zones = {"lane": {"bbox": [0, 250, 640, 480]}}
    analyzer = TrafficAnalyzer(zones=zones)
    events = []
    for frame in range(200):
        tracks = []
        for index in range(6):
            start = 640 - index * 90
            if frame < 60:
                x = start - frame * 4          # free flow
            else:
                x = max(20.0, start - 60 * 4)  # then everyone stops
            tracks.append({
                "frame_id": frame,
                "timestamp": frame / 30.0,
                "track_id": index + 1,
                "bbox": [x, 300 + index * 20, x + 50, 340 + index * 20],
                "centroid": [x + 25.0, 320.0 + index * 20],
            })
        events += analyzer.update(tracks, timestamp=frame / 30.0)
    events += analyzer.flush()
    print("traffic events:", len(events))
    for event in events:
        print(" ", event)
