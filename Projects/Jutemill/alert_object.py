"""Project-specific alert payload construction for Jutemill."""

from __future__ import annotations

import time
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any


class JutemillAlert:
    """Build consistently structured Jutemill alert JSON objects."""

    VALID_STATUSES = {"PASS", "FAIL", "WARNING", "UNKNOWN"}

    def __init__(
        self,
        *,
        site_id: str,
        section_id: str,
        camera_id: str,
        minimum_interval_seconds: float = 2.0,
    ) -> None:
        self.site_id = self._required_text("site_id", site_id)
        self.section_id = self._required_text("section_id", section_id)
        self.camera_id = self._required_text("camera_id", camera_id)
        self.minimum_interval_seconds = max(
            0.0,
            float(minimum_interval_seconds),
        )
        self._last_created_at = 0.0

    @staticmethod
    def _required_text(field_name: str, value: Any) -> str:
        normalized = str(value).strip()
        if not normalized:
            raise ValueError(f"{field_name} is required.")
        return normalized

    def build(
        self,
        *,
        event_type: str,
        status: str,
        captured_data: Mapping[str, Any] | None = None,
        confidence: float | None = None,
        comments: str | None = None,
        remarks: str | None = None,
        **additional_fields: Any,
    ) -> dict[str, Any]:
        """Return one JSON-compatible alert payload."""
        normalized_status = self._required_text("status", status).upper()
        if normalized_status not in self.VALID_STATUSES:
            allowed = ", ".join(sorted(self.VALID_STATUSES))
            raise ValueError(f"status must be one of: {allowed}.")

        payload: dict[str, Any] = {
            "site_id": self.site_id,
            "section_id": self.section_id,
            "camera_id": self.camera_id,
            "event_id": f"{self.camera_id}-{uuid.uuid4().hex}",
            "event_type": self._required_text("event_type", event_type),
            "status": normalized_status,
            "captured_data": (
                dict(captured_data) if captured_data is not None else None
            ),
            "confidence": confidence,
            "comments": comments,
            "remarks": remarks,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        payload.update(additional_fields)
        return payload

    def build_if_due(
        self,
        **dynamic_parameters: Any,
    ) -> dict[str, Any] | None:
        """Build an alert only when its configured interval has elapsed."""
        current_time = time.monotonic()
        if (
            current_time - self._last_created_at
            < self.minimum_interval_seconds
        ):
            return None

        payload = self.build(**dynamic_parameters)
        self._last_created_at = current_time
        return payload
