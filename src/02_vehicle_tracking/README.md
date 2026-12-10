# Module 2: Vehicle Tracking

**Tech:** ByteTrack + movement history. **Owner:** _unassigned_.

## What belongs here

Turning per-frame detections into stable tracks: assign and keep a `track_id`
across frames, and keep a short movement history (centroid trail and velocity)
for each vehicle.

## Input

Detection records from module 1 (`docs/data-contracts.md` section 1).

## Output

Track records (`docs/data-contracts.md` section 2), one per tracked vehicle
per frame. This stream is what modules 3 and 4 consume, in parallel.

## Notes

- `track_id` must stay stable while a vehicle is visible; IDs may be lost when
  a vehicle leaves and comes back. Say so in the README when you know how the
  tracker behaves on our footage.
- Movement history is not optional: modules 3 and 4 both read it.
