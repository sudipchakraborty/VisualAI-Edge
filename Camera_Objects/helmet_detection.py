"""Hard-hat compliance detection inside a configurable camera focus area."""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
from ultralytics import YOLO


class HelmetDetectionMonitor:
    """Alert when a no-hardhat detection persists inside the focus area."""

    def __init__(self, config: dict, repository_dir: Path) -> None:
        model_path = Path(config["model_path"])
        if not model_path.is_absolute():
            model_path = repository_dir / model_path
        if not model_path.is_file():
            raise FileNotFoundError(f"Helmet detection model not found: {model_path}")

        self.model = YOLO(str(model_path))
        self.device = config.get("device", "cpu")
        self.confidence = float(config.get("confidence_threshold", 0.35))
        self.image_size = max(320, int(config.get("image_size", 640)))
        self.no_helmet_classes = {
            str(name).strip().casefold()
            for name in config.get(
                "no_helmet_class_names", ["no-hardhat", "no_helmet", "helmet_off"]
            )
        }
        region = config.get("focus_region", [0.0, 0.0, 1.0, 1.0])
        if len(region) != 4 or any(float(value) < 0 or float(value) > 1 for value in region):
            raise ValueError("helmet focus_region must contain four values from 0 to 1")
        self.focus_region = tuple(float(value) for value in region)
        if self.focus_region[0] >= self.focus_region[2] or self.focus_region[1] >= self.focus_region[3]:
            raise ValueError("helmet focus_region must be [left, top, right, bottom]")
        self.minimum_frames = max(1, int(config.get("minimum_consecutive_frames", 3)))
        self.absence_frames_to_reset = max(1, int(config.get("absence_frames_to_reset", 8)))
        self.alert_cooldown = float(config.get("alert_cooldown_seconds", 15))

        available_names = {str(name).casefold() for name in self.model.names.values()}
        if not available_names.intersection(self.no_helmet_classes):
            raise ValueError(
                "The helmet model has none of the configured no-helmet classes. "
                f"Model classes: {sorted(available_names)}"
            )

        self._detection_frames = 0
        self._absence_frames = 0
        self._alert_active = False
        self._last_alert_time = 0.0
        self._pending_alert: dict[str, Any] | None = None

    def process(self, frame):
        """Annotate the focus area and queue a debounced no-helmet alert."""
        height, width = frame.shape[:2]
        left, top, right, bottom = self.focus_region
        focus_box = (
            int(left * width), int(top * height),
            int(right * width), int(bottom * height),
        )
        result = self.model.predict(frame, conf=self.confidence, imgsz=self.image_size, device=self.device, verbose=False)[0]
        cv2.rectangle(frame, focus_box[:2], focus_box[2:], (0, 215, 255), 2)
        cv2.putText(frame, "HELMET FOCUS AREA", (focus_box[0] + 6, max(22, focus_box[1] + 22)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 215, 255), 2, cv2.LINE_AA)
        violations: list[dict[str, Any]] = []
        for box in result.boxes:
            class_id = int(box.cls.item())
            class_name = str(self.model.names[class_id])
            if class_name.casefold() not in self.no_helmet_classes:
                continue
            x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
            center_x, center_y = (x1 + x2) // 2, (y1 + y2) // 2
            inside_focus = focus_box[0] <= center_x <= focus_box[2] and focus_box[1] <= center_y <= focus_box[3]
            color = (0, 0, 255) if inside_focus else (130, 130, 130)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(frame, f"NO HELMET {float(box.conf.item()):.2f}", (x1, max(22, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2, cv2.LINE_AA)
            if inside_focus:
                violations.append({
                    "bbox": [x1, y1, x2, y2],
                    "confidence": float(box.conf.item()),
                    "class_name": class_name,
                })

        now = time.monotonic()
        if violations:
            self._absence_frames = 0
            self._detection_frames += 1
            if self._detection_frames >= self.minimum_frames and not self._alert_active and now - self._last_alert_time >= self.alert_cooldown:
                self._last_alert_time = now
                self._alert_active = True
                self._pending_alert = {
                    "violation_count": len(violations),
                    "maximum_confidence": max(item["confidence"] for item in violations),
                    "focus_region": list(self.focus_region),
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
        """Return and clear the latest queued helmet violation alert."""
        alert = self._pending_alert
        self._pending_alert = None
        return alert
