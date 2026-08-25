"""Reusable person-trajectory detection for cameras facing a gate."""

from __future__ import annotations

import math
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
from ultralytics import YOLO


class GateApproachMonitor:
    """Track people and alert when their motion is sustained toward a gate.

    Geometry is normalized to the frame (0.0-1.0), making the monitor reusable
    across camera resolutions and projects. ``gate_target`` should be placed at
    the visual destination inside the gate, while ``approach_region`` limits
    where a person's trajectory may generate an alert.
    """

    def __init__(self, config: dict, repository_dir: Path) -> None:
        model_path = Path(config["model_path"])
        if not model_path.is_absolute():
            model_path = repository_dir / model_path
        if not model_path.is_file():
            raise FileNotFoundError(f"Gate approach model not found: {model_path}")

        self.model = YOLO(str(model_path))
        self.device = config.get("device", "cpu")
        self.confidence = float(config.get("confidence_threshold", 0.35))
        self.gate_target = self._point(config.get("gate_target", [0.5, 0.2]))
        self.approach_region = self._region(
            config.get("approach_region", [0.1, 0.15, 0.9, 0.95])
        )
        self.movement_window = max(3, int(config.get("movement_window_frames", 6)))
        self.minimum_progress = float(config.get("minimum_progress_ratio", 0.04))
        self.directional_ratio = float(config.get("minimum_directional_ratio", 0.7))
        self.maximum_tracking_distance = float(
            config.get("maximum_tracking_distance_ratio", 0.12)
        )
        self.maximum_missed = max(1, int(config.get("maximum_missed_frames", 12)))
        self.alert_cooldown = float(config.get("alert_cooldown_seconds", 10))

        if not 0 < self.minimum_progress <= 1:
            raise ValueError("minimum_progress_ratio must be between 0 and 1.")
        if not 0.5 <= self.directional_ratio <= 1:
            raise ValueError("minimum_directional_ratio must be between 0.5 and 1.")

        self.tracks: dict[int, dict[str, Any]] = {}
        self.next_track_id = 1
        self._last_alert_time = 0.0
        self._pending_alert: dict[str, Any] | None = None

    @staticmethod
    def _point(value: Any) -> tuple[float, float]:
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise ValueError("gate_target must contain normalized [x, y].")
        point = (float(value[0]), float(value[1]))
        if not all(0 <= coordinate <= 1 for coordinate in point):
            raise ValueError("gate_target coordinates must be between 0 and 1.")
        return point

    @staticmethod
    def _region(value: Any) -> tuple[float, float, float, float]:
        if not isinstance(value, (list, tuple)) or len(value) != 4:
            raise ValueError("approach_region must contain normalized [x1, y1, x2, y2].")
        region = tuple(float(coordinate) for coordinate in value)
        x1, y1, x2, y2 = region
        if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
            raise ValueError("approach_region must be ordered and between 0 and 1.")
        return region

    def _detect_people(self, frame) -> list[dict[str, Any]]:
        result = self.model.predict(
            frame, classes=[0], conf=self.confidence, device=self.device, verbose=False
        )[0]
        height, width = frame.shape[:2]
        detections = []
        for box in result.boxes:
            x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
            detections.append(
                {
                    "bbox": (x1, y1, x2, y2),
                    "point": (((x1 + x2) / 2) / width, y2 / height),
                    "confidence": float(box.conf.item()),
                }
            )
        return detections

    def _update_tracks(self, detections: list[dict[str, Any]]) -> list[dict[str, Any]]:
        unmatched = set(self.tracks)
        assignments = []
        for detection in detections:
            best_id = None
            best_distance = self.maximum_tracking_distance
            for track_id in unmatched:
                distance = math.dist(detection["point"], self.tracks[track_id]["point"])
                if distance < best_distance:
                    best_id, best_distance = track_id, distance
            if best_id is None:
                best_id = self.next_track_id
                self.next_track_id += 1
                self.tracks[best_id] = {
                    "point": detection["point"],
                    "history": deque(maxlen=self.movement_window),
                    "missed": 0,
                    "alerted": False,
                }
            else:
                unmatched.remove(best_id)
            track = self.tracks[best_id]
            track.update(detection)
            track["id"] = best_id
            track["missed"] = 0
            track["history"].append(detection["point"])
            assignments.append(track)
        for track_id in unmatched:
            self.tracks[track_id]["missed"] += 1
            if self.tracks[track_id]["missed"] > self.maximum_missed:
                del self.tracks[track_id]
        return assignments

    def _is_approaching(self, track: dict[str, Any]) -> tuple[bool, float]:
        history = list(track["history"])
        if len(history) < self.movement_window:
            return False, 0.0
        x1, y1, x2, y2 = self.approach_region
        current_x, current_y = history[-1]
        if not (x1 <= current_x <= x2 and y1 <= current_y <= y2):
            return False, 0.0
        distances = [math.dist(point, self.gate_target) for point in history]
        progress = distances[0] - distances[-1]
        toward_steps = sum(
            current < previous for previous, current in zip(distances, distances[1:])
        )
        required_steps = math.ceil((len(distances) - 1) * self.directional_ratio)
        return progress >= self.minimum_progress and toward_steps >= required_steps, progress

    def process(self, frame):
        """Annotate tracked people and queue one alert per approach trajectory."""
        tracks = self._update_tracks(self._detect_people(frame))
        now = time.monotonic()
        height, width = frame.shape[:2]
        target = (round(self.gate_target[0] * width), round(self.gate_target[1] * height))
        x1, y1, x2, y2 = self.approach_region
        cv2.rectangle(
            frame,
            (round(x1 * width), round(y1 * height)),
            (round(x2 * width), round(y2 * height)),
            (0, 200, 255),
            2,
        )
        cv2.drawMarker(frame, target, (0, 0, 255), cv2.MARKER_CROSS, 24, 2)
        cv2.putText(frame, "GATE TARGET", (target[0] + 8, max(20, target[1] - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2, cv2.LINE_AA)

        for track in tracks:
            approaching, progress = self._is_approaching(track)
            if approaching and not track["alerted"] and now - self._last_alert_time >= self.alert_cooldown:
                track["alerted"] = True
                self._last_alert_time = now
                self._pending_alert = {
                    "track_id": track["id"],
                    "maximum_confidence": track["confidence"],
                    "progress_ratio": progress,
                    "gate_target": self.gate_target,
                    "detected_at": datetime.now().astimezone().isoformat(),
                }
                print(f"[GATE APPROACH] Person {track['id']} moving toward gate", flush=True)
            x1b, y1b, x2b, y2b = track["bbox"]
            color = (0, 0, 255) if approaching else (0, 255, 0)
            label = f"Person {track['id']} {'TOWARD GATE' if approaching else 'tracking'}"
            cv2.rectangle(frame, (x1b, y1b), (x2b, y2b), color, 2)
            cv2.arrowedLine(frame, (round(track["point"][0] * width), round(track["point"][1] * height)), target, color, 2, tipLength=0.08)
            cv2.putText(frame, label, (x1b, max(22, y1b - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2, cv2.LINE_AA)
        return frame

    def pop_alert(self) -> dict[str, Any] | None:
        """Return and clear the latest queued approach alert."""
        alert = self._pending_alert
        self._pending_alert = None
        return alert
