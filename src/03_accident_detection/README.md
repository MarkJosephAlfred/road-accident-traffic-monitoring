# Module 3: Accident Detection

**Tech:** track behaviour analysis in Python. **Owner:** **Mark**.

## What belongs here

The logic that decides a set of tracks is a **possible accident**, and emits
an accident event. It reads only the track stream: no pixels, no model of its
own.

Signals it is expected to use, from the track records:
- sudden deceleration (velocity dropping fast over a few frames)
- two or more tracks merging or overlapping and then stopping
- a vehicle stationary inside a traffic lane, where traffic normally flows
- a track that disappears abruptly after a fast approach

## Input

Track records, `docs/data-contracts.md` section 2.

## Output

Accident events, `docs/data-contracts.md` section 3, to module 5.

## How it works

`accident_detection.py` keeps a short motion history per track and looks for
the four signals above. All four are relative (speed is measured in vehicle
lengths per frame, and braking is a ratio of speed before and after), so the
thresholds survive a change of camera angle or zoom.

| signal | fires when | alone gives |
|---|---|---|
| `merge_stop` | two stopped tracks overlap (centroids closer than 1.6 vehicle lengths) | 0.72 |
| `stopped_lane` | a track that was moving sits still for 25 frames while 2+ others keep moving | 0.55 |
| `deceleration` | speed drops to 40% of its value 8 frames earlier, from at least 0.1 vehicle lengths per frame, and ends near zero | 0.45 |
| `vanish` | a track going fast disappears and did not exit at the frame edge | 0.40 |

Signals that land on the same tracks are folded into one incident, and each
extra signal adds 0.05 to the confidence (capped at 0.95). Everything the
module emits is `status: "suspected"`; a person confirms in the dashboard.

One event per incident. The incident opens on its first evidence and the event
is emitted when it closes: 45 frames (1.5 s) with no new evidence, or 300
frames (10 s) open, whichever comes first. So the event carries a real
`first_frame`/`last_frame` span, and module 5 is not re-alerted every frame.
Call `flush()` at the end of a video to close whatever is still open.

## The open questions, answered

- **Which signals and what thresholds?** The four above. Speeds are per-frame
  pixel displacement, and every threshold that matters is either a ratio or
  divided by the vehicle's own diagonal, so no per-camera tuning is needed to
  start. All of them can be overridden: `AccidentDetector(stopped_speed_px=2.0)`.
- **Parked cars, red lights, pulling over?** A track only counts as stopped in
  a lane if it was moving earlier in its life, so a car park never fires. A
  lane that stops all together fires nothing: `stopped_lane` needs other
  traffic still moving, and `merge_stop` needs two tracks to merge. A vehicle
  that stops on its own away from traffic only reaches 0.45 confidence.
- **`suspected` vs `confirmed`?** Everything the module emits is `suspected`.
  Confirmation belongs to a person in the dashboard.

## Wiring it to module 2

```python
# the folder name starts with a digit, so load the file by path
import importlib.util
spec = importlib.util.spec_from_file_location("accident_detection", "src/03_accident_detection/accident_detection.py")
accident_detection = importlib.util.module_from_spec(spec)
spec.loader.exec_module(accident_detection)
AccidentDetector = accident_detection.AccidentDetector

detector = AccidentDetector(frame_size=(1280, 720))
for frame_id, frame in enumerate(video):
    tracks = prepare_tracking_output(track_vehicles(frame, detections, tracker), fps)
    for event in detector.update(tracks, frame_id=frame_id, timestamp=frame_id / fps):
        save_event(event)          # module 5
for event in detector.flush():
    save_event(event)
```

Module 2's `prepare_tracking_output` sends `position`, `frame` and `speed`
today; the contract says `centroid`, `frame_id` and `velocity_px`. This module
reads either shape, so it works against the tracker as it stands.

## Running it

```bash
python src/03_accident_detection/accident_detection.py    # synthetic demo, no video
python tests/test_accident_detection.py                   # 11 cases, no video or GPU
```

## Known limits

- Thresholds are in pixels per frame at the source resolution. A camera that
  is zoomed very differently from the test footage may need
  `moving_speed_px` and `stopped_speed_px` adjusted.
- An ID switch (the tracker handing one vehicle's id to another) is treated as
  a fresh track, not as a crash. That costs a little recall on crashes where
  the tracker drops a vehicle, and it stops a whole class of false alarms.
- Two vehicles that collide and keep moving are not caught; every signal here
  ends in something stopping.
