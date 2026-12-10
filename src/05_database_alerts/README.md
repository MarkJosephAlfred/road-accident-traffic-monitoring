# Module 5: Database & Alerts

**Tech:** SQLite + incident management. **Owner:** _unassigned_.

## What belongs here

Storing what modules 3 and 4 report, managing incident state (open,
acknowledged, closed), and raising alerts when a new incident arrives.

## Input

Accident events (`docs/data-contracts.md` section 3) and traffic events
(section 4).

## Output

A SQLite database that module 6 reads. Schema is yours to design, but it must
hold every field of both event types plus `source` and `created_at`.

## Notes

- `*.db` and `*.sqlite` are gitignored: the schema goes in code or a `.sql`
  file, never the database file.
- Alerts: decide what "alert" means for us (console, sound, dashboard banner)
  before wiring anything external.
