"""Person-in-front-of-forklift safety monitoring."""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
from ultralytics import YOLO


class ForkliftProximityMonitor:
    """Alert when a person persists inside a forklift front danger zone."""

    def __init__(self, config: dict, repository_dir: Path) -> None:
        model_path = Path(config["model_path"])
        if not model_path.is_absolute():
            model_path = repository_dir / model_path
        if not model_path.is_file():
            raise FileNotFoundError(f"Forklift detection model not found: {model_path}")
        self.model = YOLO(str(model_path))
        self.device = config.get("device", "cpu")
        self.confidence = float(config.get("confidence_threshold", 0.3))
        self.image_size = max(320, int(config.get("image_size", 640)))
        self.front_direction = str(config.get("front_direction", "both")).casefold()
        if self.front_direction not in {"left", "right", "both"}:
            raise ValueError("forklift front_direction must be left, right, or both")
        self.front_distance = max(0.1, float(config.get("front_distance_scale", 1.0)))
        self.vertical_margin = max(0.0, float(config.get("vertical_margin_scale", 0.2)))
        self.minimum_frames = max(1, int(config.get("minimum_consecutive_frames", 3)))
        self.absence_frames_to_reset = max(1, int(config.get("absence_frames_to_reset", 8)))
        self.alert_cooldown = float(config.get("alert_cooldown_seconds", 10))
        available = {str(name).casefold() for name in self.model.names.values()}
        if not {"forklift", "person"}.issubset(available):
            raise ValueError(f"Forklift model must contain forklift and person classes; found {sorted(available)}")
        self._detection_frames = 0
        self._absence_frames = 0
        self._alert_active = False
        self._last_alert_time = 0.0
        self._pending_alert: dict[str, Any] | None = None

    def _danger_zone(self, box: tuple[int, int, int, int], frame_width: int, frame_height: int) -> tuple[int, int, int, int]:
        x1, y1, x2, y2 = box
        width, height = max(1, x2 - x1), max(1, y2 - y1)
        margin_y = int(height * self.vertical_margin)
        if self.front_direction == "left":
            zone_x1, zone_x2 = x1 - int(width * self.front_distance), x1
        elif self.front_direction == "right":
            zone_x1, zone_x2 = x2, x2 + int(width * self.front_distance)
        else:
            zone_x1, zone_x2 = x1 - int(width * self.front_distance), x2 + int(width * self.front_distance)
        return max(0, zone_x1), max(0, y1 - margin_y), min(frame_width - 1, zone_x2), min(frame_height - 1, y2 + margin_y)

    def process(self, frame):
        result = self.model.predict(frame, conf=self.confidence, imgsz=self.image_size, device=self.device, verbose=False)[0]
        forklifts: list[dict[str, Any]] = []
        people: list[dict[str, Any]] = []
        for box in result.boxes:
            name = str(self.model.names[int(box.cls.item())]).casefold()
            detection = {"bbox": tuple(map(int, box.xyxy[0].tolist())), "confidence": float(box.conf.item())}
            if name == "forklift":
                forklifts.append(detection)
            elif name == "person":
                people.append(detection)

        frame_height, frame_width = frame.shape[:2]
        zones: list[tuple[int, int, int, int]] = []
        for forklift in forklifts:
            bbox = forklift["bbox"]
            zone = self._danger_zone(bbox, frame_width, frame_height)
            zones.append(zone)
            cv2.rectangle(frame, bbox[:2], bbox[2:], (255, 120, 0), 2)
            cv2.putText(frame, f"Forklift {forklift['confidence']:.2f}", (bbox[0], max(22, bbox[1] - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 120, 0), 2, cv2.LINE_AA)
            cv2.rectangle(frame, zone[:2], zone[2:], (0, 165, 255), 2)
            cv2.putText(frame, "FORKLIFT FRONT DANGER", (zone[0] + 5, max(22, zone[1] + 22)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 165, 255), 2, cv2.LINE_AA)

        violations: list[dict[str, Any]] = []
        for person in people:
            x1, y1, x2, y2 = person["bbox"]
            foot_point = ((x1 + x2) // 2, y2)
            inside = any(zx1 <= foot_point[0] <= zx2 and zy1 <= foot_point[1] <= zy2 for zx1, zy1, zx2, zy2 in zones)
            color = (0, 0, 255) if inside else (0, 200, 0)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(frame, "PERSON IN FORKLIFT PATH" if inside else "Person", (x1, max(22, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2, cv2.LINE_AA)
            if inside:
                violations.append({"bbox": [x1, y1, x2, y2], "confidence": person["confidence"], "foot_point": list(foot_point)})

        now = time.monotonic()
        if violations:
            self._absence_frames = 0
            self._detection_frames += 1
            if self._detection_frames >= self.minimum_frames and not self._alert_active and now - self._last_alert_time >= self.alert_cooldown:
                self._last_alert_time = now
                self._alert_active = True
                self._pending_alert = {
                    "person_count": len(violations),
                    "forklift_count": len(forklifts),
                    "maximum_confidence": max(item["confidence"] for item in violations),
                    "front_direction": self.front_direction,
                    "detected_at": datetime.now().astimezone().isoformat(),
                    "detections": violations,
                }
        else:
            self._detection_frames = 0
            self._absence_frames += 1
            if self._absence_frames >= self.absence_frames_to_reset:
                self._alert_active = False
        return frame

    def pop_alert(self) -> dict[str, Any] | None:
        alert = self._pending_alert
        self._pending_alert = None
        return alert
