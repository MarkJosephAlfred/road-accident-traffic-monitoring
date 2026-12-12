# Module 1: Vehicle Detection

**Tech:** YOLO + OpenCV. **Owner:** _Kirollos Remon_.

## What belongs here

Reading the video source (live camera or file), running YOLO on each frame,
and emitting one detection record per vehicle per frame.

## Input

Video frames: a camera stream or a file path.

## Output

Detection records, exactly as in `docs/data-contracts.md` section 1, one per
vehicle per frame, handed to module 2.

## Notes

- Keep the video reading and the model call separate, so module 6 can drive
  the source and the rest can run on a file for testing.
- Decide early which YOLO weights the team uses and put the choice in the
  root README. Do not commit weights.
