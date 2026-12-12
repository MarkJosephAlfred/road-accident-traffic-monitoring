
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import cv2
from ultralytics import YOLO

from tracking.vehicle_tracking import (
    create_tracker,
    track_vehicles
)

video_path = ROOT_DIR / "videos" / "traffic.mp4"

model = YOLO(str(ROOT_DIR / "yolo11n.pt"))
tracker = create_tracker()

cap = cv2.VideoCapture(str(video_path))

fps = cap.get(cv2.CAP_PROP_FPS)

frame_number = 0
vehicle_ids = set()

print("Starting ID Consistency Test...")

while True:
    ret, frame = cap.read()

    if not ret:
        break

    frame_number += 1

    if frame_number > 300:
        break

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

    for vehicle in vehicles:
        vehicle_ids.add(vehicle["track_id"])

    if frame_number % 50 == 0:
        print(
            f"Frame {frame_number} | "
            f"Active Vehicles: {len(vehicles)} | "
            f"Unique IDs: {len(vehicle_ids)}"
        )

cap.release()

print("\nID Consistency Test Completed!")
print("Processed Frames:", frame_number)
print("Unique Vehicle IDs:", len(vehicle_ids))
print("IDs:", sorted(vehicle_ids))
