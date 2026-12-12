
import sys
import cv2
import json

from pathlib import Path
from ultralytics import YOLO

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from tracking.vehicle_tracking import (
    create_tracker,
    track_vehicles,
    prepare_tracking_output,
    vehicle_history
)

# Paths
video_path = ROOT_DIR / "videos" / "traffic.mp4"
model_path = ROOT_DIR / "yolo11n.pt"

output_dir = ROOT_DIR / "runs" / "tracking"
output_dir.mkdir(parents=True, exist_ok=True)

output_file = output_dir / "tracking_output.json"

# Load model and tracker
model = YOLO(str(model_path))
tracker = create_tracker()

cap = cv2.VideoCapture(str(video_path))

if not cap.isOpened():
    raise RuntimeError("Cannot open traffic video")

fps = cap.get(cv2.CAP_PROP_FPS)

if fps <= 0:
    fps = 30.0

frame_count = 0
total_observations = 0
vehicle_ids = set()

all_tracking_data = []

print("Starting Final Integration Test...")

while True:

    ret, frame = cap.read()

    if not ret:
        break

    frame_count += 1

    result = model.predict(
        frame,
        classes=[2, 3, 5, 7],
        conf=0.25,
        verbose=False
    )[0]

    detections = result.boxes.cpu().numpy()

    vehicles = track_vehicles(
        frame,
        detections,
        tracker
    )

    tracking_data = prepare_tracking_output(
        vehicles,
        fps
    )

    for vehicle in tracking_data:
        vehicle_ids.add(vehicle["track_id"])

    total_observations += len(tracking_data)

    all_tracking_data.append({
        "frame": frame_count,
        "vehicles": tracking_data
    })

    if frame_count % 50 == 0:
        print(
            f"Processed Frames: {frame_count} | "
            f"Active Vehicles: {len(vehicles)}"
        )

cap.release()

# Save results
with open(output_file, "w", encoding="utf-8") as file:
    json.dump(
        all_tracking_data,
        file,
        indent=4
    )

print("\nFinal Integration Test Completed!")
print("Total Frames:", frame_count)
print("Total Observations:", total_observations)
print("Unique Vehicle IDs:", len(vehicle_ids))
print("Output File:", output_file)
