# Road Accident and Traffic Blockage Monitoring System

Team project for Benha University, Faculty of Computers and AI (BFCAI).
Takes a live traffic-camera feed or a recorded video, detects vehicles, tracks
them, and turns that into two things: **possible accidents** and **traffic
blockages / congestion**. Incidents go into a database, alerts fire, and a
dashboard shows what is happening.

**Status: modules 1, 2, 3 and 4 have code.** Detection and tracking are in
place, and accident detection and traffic analysis read the track stream and
emit their events. The database/alerts and dashboard modules are still to come.

## Pipeline

```
traffic camera / video file
        |
        v
[1] Vehicle Detection        YOLO + OpenCV
        |
        v
[2] Vehicle Tracking         ByteTrack + movement history
        |
        +--------------------------+
        |                          |
        v                          v
[3] Accident Detection     [4] Traffic Analysis
    possible accidents         blockages & congestion
        |                          |
        +------------+-------------+
                     v
[5] Database & Alerts        SQLite + incident management
                     |
                     v
[6] Dashboard & Integration  Tkinter GUI + system control
```

Modules 3 and 4 both read the track stream from module 2 and run in parallel.
They do not depend on each other. Both feed module 5.

## Modules and owners

| # | Module | Tech | Owner | Folder |
|---|--------|------|-------|--------|
| 1 | Vehicle Detection | YOLO + OpenCV | _unassigned_ | `src/01_vehicle_detection/` |
| 2 | Vehicle Tracking | ByteTrack + movement history | _unassigned_ | `src/02_vehicle_tracking/` |
| 3 | Accident Detection | track behaviour -> incident events | **Mark** | `src/03_accident_detection/` |
| 4 | Traffic Analysis | track behaviour -> blockage / congestion events | **Mark** | `src/04_traffic_analysis/` |
| 5 | Database & Alerts | SQLite + incident management | _unassigned_ | `src/05_database_alerts/` |
| 6 | Dashboard & Integration | Tkinter GUI + system control | _unassigned_ | `src/06_dashboard_integration/` |

Mark proposed the project and leads the team. Modules 3 and 4 are his.
Fill in the other four owners in this table as the team settles them.

## Interfaces

Modules talk to each other through the data contracts in
[`docs/data-contracts.md`](docs/data-contracts.md): detections, tracks,
accident events and traffic events. Agree any change there before changing
code, so nobody's module breaks silently.

## Running it

Modules 3 and 4 each run on synthetic tracks, so they work without footage:

```bash
python src/03_accident_detection/accident_detection.py    # one synthetic crash
python src/04_traffic_analysis/traffic_analysis.py        # one synthetic blockage
python tests/test_accident_detection.py                   # no video, no GPU
python tests/test_traffic_analysis.py
```

Both read the track stream from module 2, so they drop into the pipeline as
soon as a video path and the YOLO weights are in place.

Dependencies (unpinned on purpose, agree versions as a team):
`pip install -r requirements.txt`

## Ground rules

- **No video or datasets in git.** `data/` holds a README and small samples only.
- **Stay inside your module.** Import the contracts, not each other's internals.
- **Stay out of another owner's module.** Modules 3 and 4 are Mark's and are
  in. Talk to him before changing them.
- Keep this README true. If a module lands, update its row and the status line.
