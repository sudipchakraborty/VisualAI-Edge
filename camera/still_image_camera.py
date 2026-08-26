"""Reusable still-image source for the camera detection pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2


class StillImageCamera:
    """Repeatedly provide a clean copy of one image as a detection source."""

    def __init__(self, path: str) -> None:
        self.path = Path(path).expanduser()
        self._image: Any = None

    def open(self) -> None:
        self.release()
        if not self.path.is_file():
            raise ConnectionError(f"Still image was not found: {self.path}")
        image = cv2.imread(str(self.path), cv2.IMREAD_COLOR)
        if image is None:
            raise ConnectionError(f"Could not open still image: {self.path}")
        self._image = image

    def read(self) -> tuple[bool, Any]:
        if self._image is None:
            try:
                self.open()
            except ConnectionError:
                return False, None
        return True, self._image.copy()

    def release(self) -> None:
        self._image = None
