# Module 4: Traffic Analysis

**Tech:** track behaviour analysis in Python. **Owner:** **Mark**.

## What belongs here

Turning the track stream into traffic state: **blockages** (traffic not moving
where it should) and **congestion** (moving, but slowly and densely), reported
per zone.

Signals it is expected to use, from the track records:
- count of vehicles inside a zone over a time window
- mean speed of those vehicles (from `velocity_px`)
- stationary clusters: many tracks with near-zero velocity in one area
- queue length: how far back the slow vehicles stack up

## Input

Track records, `docs/data-contracts.md` section 2.

## Output

Traffic events, `docs/data-contracts.md` section 4, to module 5.

## How it works

`traffic_analysis.py` keeps a sliding window per zone (90 frames, about 3 s at
30 fps) and measures, from that window: vehicle count, mean speed, how many
vehicles have stopped, how many are slow, and queue length (the number of
vehicles whose mean speed in the window is at or below the slow limit).

| event | fires when | level |
|---|---|---|
| `blockage` | 3+ vehicles stopped and at least half the window's samples are stopped | by queue length: 8+ `high`, 4+ `medium`, else `low` |
| `congestion` | 5+ vehicles and mean speed at or below half the zone's free-flow speed | by that ratio: 0.25 or less `high`, 0.4 or less `medium`, else `low` |

"Slow" and "free flow" are per zone. The zone learns its own free-flow speed
as an exponential moving average of the window mean, learned only from windows
that are near or above free flow, so a rush hour does not become the new
normal. If a camera's normal speed is already known, pass it as
`reference_speed_px` and skip the learning.

One event per incident per zone. The incident opens on the first qualifying
window and is emitted when the zone has been clear for 90 frames, or when the
incident has run for 900 frames. A blockage that lasts all morning therefore
reports in chunks instead of one endless event.

## The open questions, answered

- **How are zones defined?** Polygons or rectangles in frame pixels, in a JSON
  file, one set per camera: `TrafficAnalyzer(zones=load_zones("zones.json"))`.
  A zone may be `{"polygon": [[x, y], ...]}`, `{"bbox": [x1, y1, x2, y2]}` or a
  bare `[x1, y1, x2, y2]`. With no zones, the whole frame is one zone called
  `full_frame`.
- **Blockage vs a normal red light?** A red light clears in tens of seconds and
  usually only holds one lane. The 90-frame window and the 3-vehicle minimum
  ignore short stops; a light that leaves 3+ vehicles stopped for more than
  about a second and a half will be reported as a blockage, and the dashboard
  can label it. If that turns out to be noisy on real footage, raise
  `window_frames` or `blockage_min_vehicles` for that camera.
- **What are the `level` values and thresholds?** `low`, `medium`, `high`, as
  in the table above. They are settings, so the team can retune them.

```json
{
  "zones": {
    "lane_north": {"polygon": [[120, 240], [520, 240], [640, 480], [40, 480]]},
    "junction": {"bbox": [300, 200, 560, 400]}
  }
}
```

## Wiring it to module 2

```python
# the folder name starts with a digit, so load the file by path
import importlib.util
spec = importlib.util.spec_from_file_location("traffic_analysis", "src/04_traffic_analysis/traffic_analysis.py")
traffic_analysis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(traffic_analysis)
TrafficAnalyzer = traffic_analysis.TrafficAnalyzer
load_zones = traffic_analysis.load_zones

analyzer = TrafficAnalyzer(zones=load_zones("zones.json"))
for frame_id, frame in enumerate(video):
    tracks = prepare_tracking_output(track_vehicles(frame, detections, tracker), fps)
    for event in analyzer.update(tracks, frame_id=frame_id, timestamp=frame_id / fps):
        save_event(event)          # module 5
for event in analyzer.flush():
    save_event(event)
```

`analyzer.zone_state()` returns the latest measurement per zone, which module 6
can show as a live readout. Module 2's `prepare_tracking_output` sends
`position`, `frame` and `speed` today; the contract says `centroid`,
`frame_id` and `velocity_px`. This module reads either shape.

## Running it

```bash
python src/04_traffic_analysis/traffic_analysis.py    # synthetic demo, no video
python tests/test_traffic_analysis.py                 # 12 cases, no video or GPU
```

## Known limits

- Queue length counts slow vehicles in the zone, not metres of queue. It says
  how many vehicles are held up, not how far the tail reaches.
- Zones are static polygons: a camera that pans, or a zone that has to follow a
  road, needs the zone redrawn.
- Congestion needs the zone to have seen free-flowing traffic at least once
  (or a `reference_speed_px`), because it is judged against that camera's own
  normal speed.
