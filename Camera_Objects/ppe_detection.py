"""Combined person, face-mask, and two-hand glove compliance monitor."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
from ultralytics import YOLO

from utils.continuous_alert_sound import ContinuousAlertSound


class PPEComplianceMonitor:
    """Sound a continuous alarm while any detected person lacks required PPE."""

    LABEL_ALIASES = {
        "person": "person",
        "mask": "mask",
        "no-mask": "no_mask",
        "no_mask": "no_mask",
        "gloves": "gloves",
        "glove": "gloves",
        "bermasker": "mask",
        "tidak_bermasker": "no_mask",
        "no-gloves": "no_gloves",
        "no_gloves": "no_gloves",
    }

    def __init__(self, config: dict, repository_dir: Path, *, sound=None) -> None:
        model_path = Path(config["model_path"])
        if not model_path.is_absolute():
            model_path = repository_dir / model_path
        if not model_path.is_file():
            raise FileNotFoundError(f"PPE detection model not found: {model_path}")

        person_model_path = Path(config["person_model_path"])
        if not person_model_path.is_absolute():
            person_model_path = repository_dir / person_model_path
        mask_model_path = Path(config["mask_model_path"])
        if not mask_model_path.is_absolute():
            mask_model_path = repository_dir / mask_model_path
        for label, path in (
            ("Person", person_model_path),
            ("Mask", mask_model_path),
        ):
            if not path.is_file():
                raise FileNotFoundError(f"{label} detection model not found: {path}")

        self.ppe_model = YOLO(str(model_path))
        self.person_model = YOLO(str(person_model_path))
        self.mask_model = YOLO(str(mask_model_path))
        self.device = config.get("device", "cpu")
        self.confidence = float(config.get("confidence_threshold", 0.4))
        self.person_confidence = float(config.get("person_confidence_threshold", 0.35))
        self.mask_confidence = float(config.get("mask_confidence_threshold", 0.75))
        self.image_size = int(config.get("image_size", 640))
        self.minimum_violation_frames = max(
            1, int(config.get("minimum_violation_frames", 3))
        )
        self.required_gloves = max(1, int(config.get("required_gloves", 2)))
        self.sound = sound or ContinuousAlertSound(
            frequency=int(config.get("beep_frequency", 1400)),
            duration_ms=int(config.get("beep_duration_ms", 350)),
            gap_seconds=float(config.get("beep_gap_seconds", 0.15)),
        )
        self._violation_frames = 0
        self._alarm_active = False
        self._pending_alert: dict[str, Any] | None = None

        available = {
            self._normalise(str(name)) for name in self.ppe_model.names.values()
        }
        if "gloves" not in available:
            raise ValueError(
                "PPE model must contain a Gloves class. "
                f"Model classes: {sorted(available)}"
            )

    @classmethod
    def _normalise(cls, label: str) -> str:
        value = label.strip().casefold().replace(" ", "_")
        return cls.LABEL_ALIASES.get(value, value)

    @staticmethod
    def _centre_inside(
        item: tuple[int, int, int, int],
        person: tuple[int, int, int, int],
    ) -> bool:
        x1, y1, x2, y2 = item
        px1, py1, px2, py2 = person
        centre_x = (x1 + x2) / 2
        centre_y = (y1 + y2) / 2
        return px1 <= centre_x <= px2 and py1 <= centre_y <= py2

    @classmethod
    def assess_people(
        cls,
        people: list[dict[str, Any]],
        items: list[dict[str, Any]],
        required_gloves: int = 2,
    ) -> list[dict[str, Any]]:
        """Return per-person compliance using PPE boxes located inside each person."""
        assessments: list[dict[str, Any]] = []
        for index, person in enumerate(people, start=1):
            px1, py1, px2, py2 = person["bbox"]
            person_height = max(1, py2 - py1)
            assigned = [
                item
                for item in items
                if cls._centre_inside(item["bbox"], person["bbox"])
            ]
            masks = [
                item
                for item in assigned
                if item["label"] == "mask"
                and (item["bbox"][1] + item["bbox"][3]) / 2
                <= py1 + person_height * 0.45
            ]
            no_masks = [item for item in assigned if item["label"] == "no_mask"]
            gloves = [item for item in assigned if item["label"] == "gloves"]
            no_gloves = [item for item in assigned if item["label"] == "no_gloves"]
            mask_ok = bool(masks) and not no_masks
            gloves_ok = len(gloves) >= required_gloves and not no_gloves
            missing = []
            if not mask_ok:
                missing.append("Face Mask")
            if not gloves_ok:
                missing.append("One or Both Hand Gloves")
            assessments.append(
                {
                    "person": index,
                    "bbox": person["bbox"],
                    "confidence": person["confidence"],
                    "mask_ok": mask_ok,
                    "gloves_ok": gloves_ok,
                    "gloves_detected": len(gloves),
                    "missing": missing,
                }
            )
        return assessments

    def process(self, frame):
        person_result = self.person_model.predict(
            frame,
            classes=[0],
            conf=self.person_confidence,
            imgsz=self.image_size,
            device=self.device,
            verbose=False,
        )[0]
        mask_result = self.mask_model.predict(
            frame,
            conf=self.mask_confidence,
            imgsz=self.image_size,
            device=self.device,
            verbose=False,
        )[0]
        ppe_result = self.ppe_model.predict(
            frame,
            conf=self.confidence,
            imgsz=self.image_size,
            device=self.device,
            verbose=False,
        )[0]
        people: list[dict[str, Any]] = []
        items: list[dict[str, Any]] = []
        predictions = (
            (person_result, self.person_model, {"person"}),
            (mask_result, self.mask_model, {"mask", "no_mask"}),
            (ppe_result, self.ppe_model, {"mask", "no_mask", "gloves", "no_gloves"}),
        )
        for prediction, model, accepted_labels in predictions:
            for box in prediction.boxes:
                class_id = int(box.cls.item())
                label = self._normalise(str(model.names[class_id]))
                if label not in accepted_labels:
                    continue
                detection = {
                    "bbox": tuple(map(int, box.xyxy[0].tolist())),
                    "confidence": float(box.conf.item()),
                    "label": label,
                }
                (people if label == "person" else items).append(detection)

        assessments = self.assess_people(people, items, self.required_gloves)
        violating = [assessment for assessment in assessments if assessment["missing"]]
        if violating:
            self._violation_frames += 1
            if self._violation_frames >= self.minimum_violation_frames:
                if not self._alarm_active:
                    self._alarm_active = True
                    self.sound.start()
                    missing = sorted(
                        {item for person in violating for item in person["missing"]}
                    )
                    self._pending_alert = {
                        "people_count": len(people),
                        "non_compliant_count": len(violating),
                        "missing_items": missing,
                        "maximum_confidence": max(
                            person["confidence"] for person in violating
                        ),
                        "detected_at": datetime.now().astimezone().isoformat(),
                        "assessments": assessments,
                    }
        else:
            self._violation_frames = 0
            if self._alarm_active:
                self._alarm_active = False
                self.sound.stop()

        item_colors = {
            "mask": (0, 190, 0),
            "gloves": (0, 190, 0),
            "no_mask": (0, 0, 255),
            "no_gloves": (0, 0, 255),
        }
        for item in items:
            x1, y1, x2, y2 = item["bbox"]
            color = item_colors[item["label"]]
            label = item["label"].replace("_", " ").title()
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(
                frame,
                f"{label} {item['confidence']:.2f}",
                (x1, max(22, y1 - 7)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                color,
                2,
                cv2.LINE_AA,
            )

        for assessment in assessments:
            x1, y1, x2, y2 = assessment["bbox"]
            compliant = not assessment["missing"]
            color = (0, 190, 0) if compliant else (0, 0, 255)
            status = (
                "PPE OK"
                if compliant
                else "MISSING: " + " + ".join(assessment["missing"])
            )
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 3)
            cv2.putText(
                frame,
                status,
                (x1, max(28, y1 - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65,
                color,
                2,
                cv2.LINE_AA,
            )
        return frame

    def pop_alert(self) -> dict[str, Any] | None:
        alert = self._pending_alert
        self._pending_alert = None
        return alert

    def close(self) -> None:
        self._alarm_active = False
        self._violation_frames = 0
        self.sound.stop()
