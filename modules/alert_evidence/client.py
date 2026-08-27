"""Queue alert frames for backend file storage and PostgreSQL metadata."""

from __future__ import annotations

import base64
import queue
import threading
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote, urljoin

import cv2
import requests


class AlertEvidenceClient:
    """Persist evidence without blocking detection or frame display."""

    def __init__(
        self,
        api_url: str,
        *,
        jpeg_quality: int = 90,
        queue_size: int = 100,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.api_url = str(api_url).rstrip("/")
        if not self.api_url:
            raise ValueError("Alert evidence API URL is required.")
        self.jpeg_quality = min(100, max(40, int(jpeg_quality)))
        self.timeout_seconds = float(timeout_seconds)
        self._queue: queue.Queue[tuple[dict[str, Any], Any]] = queue.Queue(
            maxsize=max(1, int(queue_size))
        )
        self._stop_event = threading.Event()
        self._session = requests.Session()
        self._worker = threading.Thread(
            target=self._worker_loop,
            name="alert-evidence-writer",
            daemon=True,
        )
        self._worker.start()

    def send(self, alert: Mapping[str, Any], frame: Any) -> bool:
        if frame is None:
            return False
        item = (dict(alert), frame.copy())
        try:
            self._queue.put_nowait(item)
            return True
        except queue.Full:
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(item)
                print("[EVIDENCE] Queue full; oldest evidence discarded", flush=True)
                return True
            except queue.Full:
                return False

    def fetch_latest(self, limit: int = 100) -> list[dict[str, Any]]:
        response = self._session.get(
            self.api_url,
            params={"limit": max(1, min(1000, int(limit)))},
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
        if not payload.get("success"):
            raise RuntimeError(payload.get("message") or "History request failed.")
        return list(payload.get("data") or [])

    def fetch_record(self, event_id: str) -> dict[str, Any]:
        response = self._session.get(
            f"{self.api_url}/event/{quote(str(event_id), safe='')}",
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
        if not payload.get("success"):
            raise RuntimeError(payload.get("message") or "Evidence lookup failed.")
        return dict(payload["data"])

    def fetch_image(self, record: Mapping[str, Any]) -> bytes:
        evidence_url = str(record.get("evidence_url") or "").strip()
        if not evidence_url:
            event_id = str(record.get("event_id") or "").strip()
            if not event_id:
                raise ValueError("This alert has no evidence reference.")
            evidence_url = str(self.fetch_record(event_id).get("evidence_url") or "")
        if not evidence_url:
            raise RuntimeError("The evidence record has no image URL.")
        response = self._session.get(
            urljoin(self.api_url, evidence_url),
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        return response.content

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set() or not self._queue.empty():
            try:
                alert, frame = self._queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                ok, encoded = cv2.imencode(
                    ".jpg",
                    frame,
                    [cv2.IMWRITE_JPEG_QUALITY, self.jpeg_quality],
                )
                if not ok:
                    raise RuntimeError("OpenCV could not encode the evidence frame.")
                response = self._session.post(
                    self.api_url,
                    json={
                        "alert": alert,
                        "image_base64": base64.b64encode(encoded.tobytes()).decode("ascii"),
                    },
                    timeout=self.timeout_seconds,
                )
                response.raise_for_status()
                print(f"[EVIDENCE] Saved {alert.get('event_id', '')}", flush=True)
            except Exception as error:
                print(f"[EVIDENCE] Save failed: {error}", flush=True)
            finally:
                self._queue.task_done()

    def close(self, timeout: float = 3.0) -> None:
        self._stop_event.set()
        if self._worker is not threading.current_thread():
            self._worker.join(timeout=max(0.0, float(timeout)))
        self._session.close()
