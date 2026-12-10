# Road Accident and Traffic Blockage Monitoring System

Team project for Benha University, Faculty of Computers and AI (BFCAI).
Takes a live traffic-camera feed or a recorded video, detects vehicles, tracks
them, and turns that into two things: **possible accidents** and **traffic
blockages / congestion**. Incidents go into a database, alerts fire, and a
dashboard shows what is happening.

**Status: skeleton.** This repository holds the folder structure, the module
interfaces and this README. The code is not written yet. Each owner fills in
their own module.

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

Nothing runs yet. When module 1 lands, add the real commands here.

Dependencies (unpinned on purpose, agree versions as a team):
`pip install -r requirements.txt`

## Ground rules

- **No video or datasets in git.** `data/` holds a README and small samples only.
- **Stay inside your module.** Import the contracts, not each other's internals.
- **Modules 3 and 4 are placeholders** until Mark pushes his code. Do not
  fill them in for him.
- Keep this README true. If a module lands, update its row and the status line.
