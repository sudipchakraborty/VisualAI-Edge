"""Reusable OpenCV camera for built-in and USB camera devices."""

from __future__ import annotations

from typing import Any

import cv2


def list_available_cameras(max_index: int = 10) -> list[tuple[str, int]]:
    """Return display names and indexes for USB cameras that can be opened."""
    cameras: list[tuple[str, int]] = []
    for index in range(max(0, int(max_index))):
        capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        if not capture.isOpened():
            capture.release()
            continue
        cameras.append((f"USB Camera {index}", index))
        capture.release()
    return cameras


class LocalCamera:
    """Read frames from one local camera device."""

    def __init__(
        self,
        index: int = 0,
        *,
        width: int = 1280,
        height: int = 720,
        fps: int = 30,
    ) -> None:
        self.index = int(index)
        self.width = int(width)
        self.height = int(height)
        self.fps = int(fps)
        self._capture: Any = None

    @property
    def is_opened(self) -> bool:
        return bool(self._capture is not None and self._capture.isOpened())

    def open(self) -> None:
        self.release()
        capture = cv2.VideoCapture(self.index, cv2.CAP_DSHOW)
        if not capture.isOpened():
            capture.release()
            capture = cv2.VideoCapture(self.index)
        if not capture.isOpened():
            capture.release()
            raise ConnectionError(f"Could not open local camera {self.index}")
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        capture.set(cv2.CAP_PROP_FPS, self.fps)
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self._capture = capture

    def read(self) -> tuple[bool, Any]:
        if not self.is_opened:
            try:
                self.open()
            except ConnectionError:
                return False, None
        return self._capture.read()

    def release(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None

    def __enter__(self) -> "LocalCamera":
        self.open()
        return self

    def __exit__(self, *_: object) -> None:
        self.release()
