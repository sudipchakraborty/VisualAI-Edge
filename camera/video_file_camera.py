"""Reusable OpenCV reader for recorded video files."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2


class VideoFileCamera:
    """Read a recorded video and loop it when the end is reached."""

    def __init__(self, path: str, *, loop: bool = True) -> None:
        self.path = Path(path).expanduser()
        self.loop = bool(loop)
        self._capture: Any = None

    def open(self) -> None:
        self.release()
        if not self.path.is_file():
            raise ConnectionError(f"Recorded video was not found: {self.path}")
        capture = cv2.VideoCapture(str(self.path))
        if not capture.isOpened():
            capture.release()
            raise ConnectionError(f"Could not open recorded video: {self.path}")
        self._capture = capture

    def read(self) -> tuple[bool, Any]:
        if self._capture is None or not self._capture.isOpened():
            try:
                self.open()
            except ConnectionError:
                return False, None
        success, frame = self._capture.read()
        if success or not self.loop:
            return success, frame
        self._capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
        return self._capture.read()

    def release(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None
