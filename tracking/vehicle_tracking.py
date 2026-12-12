
from collections import defaultdict, deque
import math

from ultralytics.trackers import BYTETracker
from ultralytics.utils import YAML, IterableSimpleNamespace
from ultralytics.utils.checks import check_yaml


# Store the last 30 positions of each vehicle
vehicle_history = defaultdict(lambda: deque(maxlen=30))


def create_tracker():
    config = YAML.load(check_yaml("bytetrack.yaml"))
    args = IterableSimpleNamespace(**config)

    tracker = BYTETracker(args)

    return tracker


def track_vehicles(frame, detections, tracker):
    tracks = tracker.update(detections, frame)

    vehicles = []

    for track in tracks:
        x1, y1, x2, y2 = track[:4]

        track_id = int(track[4])
        confidence = float(track[5])
        class_id = int(track[6])

        position = (
            int((x1 + x2) / 2),
            int((y1 + y2) / 2)
        )

        vehicle = {
            "track_id": track_id,
            "class_id": class_id,
            "bbox": (
                int(x1), int(y1),
                int(x2), int(y2)
            ),
            "position": position,
            "confidence": confidence
        }

        update_vehicle_history(track_id, position)

        vehicles.append(vehicle)

    return vehicles


def get_vehicle_position(track):
    return track["position"]


def update_vehicle_history(track_id, position):
    vehicle_history[track_id].append(position)

    return list(vehicle_history[track_id])


def calculate_direction(previous, current):
    dx = current[0] - previous[0]
    dy = current[1] - previous[1]

    if dx == 0 and dy == 0:
        return "Stationary"

    angle = math.degrees(math.atan2(-dy, dx))

    if -22.5 <= angle < 22.5:
        return "Right"

    elif 22.5 <= angle < 67.5:
        return "Up-Right"

    elif 67.5 <= angle < 112.5:
        return "Up"

    elif 112.5 <= angle < 157.5:
        return "Up-Left"

    elif angle >= 157.5 or angle < -157.5:
        return "Left"

    elif -157.5 <= angle < -112.5:
        return "Down-Left"

    elif -112.5 <= angle < -67.5:
        return "Down"

    else:
        return "Down-Right"


def calculate_vehicle_speed(track, fps):
    track_id = track["track_id"]

    history = list(vehicle_history[track_id])

    if len(history) < 2:
        return 0.0

    previous = history[-2]
    current = history[-1]

    dx = current[0] - previous[0]
    dy = current[1] - previous[1]

    distance = math.sqrt(dx ** 2 + dy ** 2)

    speed = distance * fps

    return speed

def prepare_tracking_output(vehicles, fps):
    tracking_data = []

    for vehicle in vehicles:
        track_id = vehicle["track_id"]

        history = list(vehicle_history[track_id])

        if len(history) >= 2:
            direction = calculate_direction(
                history[-2],
                history[-1]
            )
        else:
            direction = "Unknown"

        speed = calculate_vehicle_speed(
            vehicle,
            fps
        )

        data = {
            "track_id": track_id,
            "class_id": vehicle["class_id"],
            "bbox": vehicle["bbox"],
            "position": vehicle["position"],
            "confidence": vehicle["confidence"],
            "direction": direction,
            "speed": speed,
            "history": history
        }

        tracking_data.append(data)

    return tracking_data
