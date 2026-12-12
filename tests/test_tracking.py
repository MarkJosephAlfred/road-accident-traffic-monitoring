
from ultralytics import YOLO
from pathlib import Path

# Load YOLO model
model = YOLO("yolo11n.pt")

# Video path
video_path = Path("videos/traffic.mp4")

if not video_path.exists():
    raise FileNotFoundError(f"Video not found: {video_path}")

print("Starting Vehicle Tracking...")

# COCO vehicle classes:
# 2 = Car
# 3 = Motorcycle
# 5 = Bus
# 7 = Truck

results = model.track(
    source=str(video_path),
    tracker="bytetrack.yaml",
    persist=True,
    classes=[2, 3, 5, 7],
    conf=0.25,
    show=True,
    save=True,
    stream=True
)

frame_count = 0

for result in results:
    frame_count += 1

    if result.boxes.id is not None:
        track_ids = result.boxes.id.int().cpu().tolist()

        print(
            f"Frame {frame_count} | "
            f"Tracked Vehicles: {track_ids}"
        )

    else:
        print(f"Frame {frame_count} | No vehicles tracked")

print("Tracking completed!")
