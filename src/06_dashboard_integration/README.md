# Module 6: Dashboard & Integration

**Tech:** Tkinter GUI + system control. **Owner:** _unassigned_.

## What belongs here

The operator's window: start and stop the pipeline, pick the video source,
see live incidents from the database, and confirm a suspected accident.

## Input

The SQLite database written by module 5. It does not read the track stream.

## Output

Nothing downstream: this is the end of the pipeline. It can drive the source
(live camera or file) that module 1 reads.

## Notes

- Tkinter is in the standard library, so no install step.
- Keep the dashboard read-only against the database except for incident state
  changes, so two people can run it without fighting.
