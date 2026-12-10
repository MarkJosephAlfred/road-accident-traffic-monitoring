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

## Open questions to settle before the code lands

- How are zones defined? Proposal: polygons per camera, stored in a config
  file, editable from the dashboard later.
- How does a blockage differ from a normal red light? (duration, queue growth,
  or crossing the stop line)
- What are the `level` values and their thresholds?

## Status

Empty. Mark's code goes here. Same reason as module 3: the contract exists so
the database and dashboard can be built in parallel.
