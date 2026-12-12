import sys
from pathlib import Path

   

import cv2

from ultralytics import YOLO
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from tracking.vehicle_tracking import (
    create_tracker,
    track_vehicles,
    calculate_direction,
    calculate_vehicle_speed,
    vehicle_history
)

# Paths
video_path = Path("videos/traffic.mp4")

if not video_path.exists():
    raise FileNotFoundError(f"Video not found: {video_path}")

# Load YOLO
model = YOLO("yolo11n.pt")

# Create ByteTrack tracker
tracker = create_tracker()

# Get video FPS
cap = cv2.VideoCapture(str(video_path))
fps = cap.get(cv2.CAP_PROP_FPS)
cap.release()

if fps <= 0:
    fps = 30.0

print("Starting RoadSense Vehicle Tracking Integration...")

frame_count = 0
total_tracks = 0
seen_ids = set()

# Process video
results = model.predict(
    source=str(video_path),
    classes=[2, 3, 5, 7],
    conf=0.25,
    stream=True,
    verbose=False
)

for result in results:

    frame_count += 1
    frame = result.orig_img

    if result.boxes is None:
        continue

    detections = result.boxes.cpu().numpy()

    vehicles = track_vehicles(
        frame,
        detections,
        tracker
    )

    total_tracks += len(vehicles)

    for vehicle in vehicles:

        track_id = vehicle["track_id"]
        position = vehicle["position"]

        seen_ids.add(track_id)

        history = vehicle_history[track_id]

        if len(history) >= 2:
            direction = calculate_direction(
                history[-2],
                history[-1]
            )
        else:
            direction = "Unknown"

        speed = calculate_vehicle_speed(vehicle, fps)

        if frame_count % 30 == 0:
            print(
                f"Frame: {frame_count} | "
                f"ID: {track_id} | "
                f"Position: {position} | "
                f"Direction: {direction} | "
                f"Speed: {speed:.2f} px/s"
            )

print("\nTracking Integration Completed!")

print("Total Frames:", frame_count)
print("Total Tracked Objects:", total_tracks)
print("Unique Vehicle IDs:", len(seen_ids))
print("Vehicle IDs:", sorted(seen_ids))
