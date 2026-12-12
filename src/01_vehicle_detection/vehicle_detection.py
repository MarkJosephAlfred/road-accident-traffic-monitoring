
import sys

import cv2
import torch
from ultralytics import YOLO

# COCO class ids -> contract class names
VEHICLE_CLASSES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}


def load_model(weights="yolo11n.pt", device=None):
    """Load YOLO weights. device=None picks GPU if available, else CPU."""
    if device is None:
        device = 0 if torch.cuda.is_available() else "cpu"
    model = YOLO(weights)
    model.to(device)
    return model, device


def read_frames(source):
    """Yield (frame_id, timestamp_seconds, frame) from a file path or camera index."""
    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        raise ValueError(f"Cannot open video source: {source}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_id = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            yield frame_id, frame_id / fps, frame
            frame_id += 1
    finally:
        cap.release()


def detect_frame(model, frame, frame_id, timestamp, conf=0.25, device=None):
    """Run YOLO on one frame -> list of detection records (contract section 1)."""
    result = model.predict(frame, conf=conf, device=device, verbose=False)[0]
    detections = []
    for box in result.boxes:
        class_id = int(box.cls[0])
        if class_id not in VEHICLE_CLASSES:
            continue
        x1, y1, x2, y2 = (int(v) for v in box.xyxy[0].tolist())
        detections.append({
            "frame_id": frame_id,
            "timestamp": round(timestamp, 3),
            "bbox": [x1, y1, x2, y2],
            "class": VEHICLE_CLASSES[class_id],
            "confidence": round(float(box.conf[0]), 3),
        })
    return detections


def detect_video(source, weights="yolo11n.pt", conf=0.25, device=None):
    """Generator: yields the detections list for every frame of the source."""
    model, device = load_model(weights, device)
    for frame_id, timestamp, frame in read_frames(source):
        yield detect_frame(model, frame, frame_id, timestamp, conf, device)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: python vehicle_detection.py <video_path>")
    total = 0
    for i, dets in enumerate(detect_video(sys.argv[1])):
        total += len(dets)
        if i % 50 == 0:
            print(f"frame {i}: {len(dets)} vehicles")
            if dets:
                print("  e.g.", dets[0])
    print("Total detections:", total)
