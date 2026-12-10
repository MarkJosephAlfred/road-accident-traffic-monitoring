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

## Open questions to settle before the code lands

- Which signals are in, and what thresholds? (pixel units depend on camera
  angle, so thresholds may need to be per-camera or normalised by vehicle size)
- How do we avoid firing on parked cars, a red light, or a vehicle legitimately
  pulling over?
- What separates `suspected` from `confirmed`? Proposal: everything the module
  emits is `suspected`; a person confirms in the dashboard.

## Status

Empty. Mark's code goes here. The folder and this contract exist so module 5
can be built against the event shape before module 3 is finished.
