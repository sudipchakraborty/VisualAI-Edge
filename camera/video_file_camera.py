"""Reusable OpenCV reader for recorded video files."""

from __future__ import annotations

from pathlib import Path
import math
import threading
from typing import Any

import cv2


class VideoFileCamera:
    """Read a recorded video and loop it when the end is reached."""

    def __init__(self, path: str, *, loop: bool = True) -> None:
        self.path = Path(path).expanduser()
        self.loop = bool(loop)
        self._capture: Any = None
        self._lock = threading.RLock()

    def open(self) -> None:
        with self._lock:
            self.release()
            if not self.path.is_file():
                raise ConnectionError(f"Recorded video was not found: {self.path}")
            capture = cv2.VideoCapture(str(self.path))
            if not capture.isOpened():
                capture.release()
                raise ConnectionError(f"Could not open recorded video: {self.path}")
            self._capture = capture

    def read(self) -> tuple[bool, Any]:
        with self._lock:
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
        with self._lock:
            if self._capture is not None:
                self._capture.release()
                self._capture = None

    def playback_position(self) -> tuple[int, int, float]:
        """Return displayed frame index, frame count and frames per second."""
        with self._lock:
            if self._capture is None:
                return 0, 0, 0.0
            count = self._capture.get(cv2.CAP_PROP_FRAME_COUNT)
            fps = self._capture.get(cv2.CAP_PROP_FPS)
            position = self._capture.get(cv2.CAP_PROP_POS_FRAMES)
            if not all(math.isfinite(value) for value in (count, fps, position)):
                return 0, 0, 0.0
            return max(0, int(position) - 1), max(0, int(count)), max(0.0, fps)

    def seek(self, frame_index: int) -> tuple[bool, Any]:
        """Seek and read a preview atomically with respect to playback reads."""
        with self._lock:
            _, count, _ = self.playback_position()
            if count <= 0:
                return False, None
            target = max(0, min(count - 1, int(frame_index)))
            if not self._capture.set(cv2.CAP_PROP_POS_FRAMES, target):
                return False, None
            return self._capture.read()
