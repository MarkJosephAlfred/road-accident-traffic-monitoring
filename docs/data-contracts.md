# Data contracts

Proposed interfaces between the six modules. These are the only shapes that
cross module boundaries. If a module needs a new field, change it here first
and tell the team, so the other modules can adapt.

Everything is plain Python dicts / JSON so modules stay independent.

## 1. Detection record (module 1 -> module 2)

```json
{
  "frame_id": 1287,
  "timestamp": 42.35,
  "bbox": [412, 300, 508, 377],
  "class": "car",
  "confidence": 0.87
}
```

- `bbox` is `[x1, y1, x2, y2]` in pixels, top-left origin.
- `timestamp` is seconds from the start of the stream, not wall clock.

## 2. Track record (module 2 -> modules 3, 4, 5, 6)

```json
{
  "frame_id": 1287,
  "timestamp": 42.35,
  "track_id": 17,
  "bbox": [412, 300, 508, 377],
  "centroid": [460.0, 338.5],
  "velocity_px": [3.2, -0.4],
  "history": [[455.0, 339.0], [457.0, 338.7], [460.0, 338.5]]
}
```

- `track_id` is stable for the life of one tracked vehicle.
- `velocity_px` is per-frame pixel displacement; `history` is a short recent
  centroid trail (the last N frames).
- This stream is the **only** input to modules 3 and 4.

> Note (modules 3 and 4, Dec 2026): module 2 currently emits `position`,
> `frame` and `speed` instead of `centroid`, `frame_id` and `velocity_px`.
> Modules 3 and 4 accept either shape so nothing is blocked, but module 2
> should be brought in line with this contract when its owner is next in it.

## 3. Accident event (module 3 -> module 5)

```json
{
  "event_type": "accident",
  "confidence": 0.72,
  "status": "suspected",
  "track_ids": [17, 23],
  "first_frame": 1287,
  "last_frame": 1310,
  "timestamp": 42.35,
  "notes": "two tracks merged and both stopped"
}
```

- `status` is `suspected` or `confirmed`. Nothing in the pipeline can truly
  confirm an accident from video alone; the dashboard lets a person confirm.

## 4. Traffic event (module 4 -> module 5)

```json
{
  "event_type": "blockage",
  "level": "high",
  "zone_id": "lane_north",
  "track_ids": [17, 23, 31],
  "mean_speed_px": 0.4,
  "queue_length": 12,
  "first_frame": 1300,
  "last_frame": 1400,
  "timestamp": 43.2
}
```

- `event_type` is `blockage` or `congestion`.
- `zone_id` names a region of the frame (per-camera zones, defined by module 4
  or configured by module 6).

## 5. Storage (module 5)

Module 5 writes both event types into SQLite and raises alerts. Its schema is
module 5's call, but it must be able to store every field above, plus a
`source` (camera id or video file) and a `created_at`.

## 6. Dashboard (module 6)

Module 6 reads the SQLite database and shows live events. It also starts and
stops the pipeline. It does not read the track stream directly.
