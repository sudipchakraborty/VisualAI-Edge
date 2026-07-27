"""Jutemill application entry point."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2


PROJECT_DIR = Path(__file__).resolve().parent
REPOSITORY_DIR = PROJECT_DIR.parents[1]

# Allows this file to be run directly: python Projects/Jutemill/main.py
if str(REPOSITORY_DIR) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_DIR))

from camera import RTSPCamera  # noqa: E402
from Camera_Objects import BathroomEntryMonitor, FlameMonitor  # noqa: E402


def load_config() -> dict:
    config_path = PROJECT_DIR / "config.json"
    with config_path.open("r", encoding="utf-8") as config_file:
        return json.load(config_file)


def main() -> int:
    config = load_config()
    camera_config = config["camera"]
    monitor_config = config.get("bathroom_monitor", {})
    flame_config = config.get("flame_monitor", {})

    camera = RTSPCamera(
        camera_config["rtsp_url"],
        transport=camera_config.get("transport", "tcp"),
        buffer_size=camera_config.get("buffer_size", 1),
        reconnect_delay=camera_config.get("reconnect_delay_seconds", 2.0),
    )
    monitor = (
        BathroomEntryMonitor(monitor_config, REPOSITORY_DIR)
        if monitor_config.get("enabled", False)
        else None
    )
    flame_monitor = (
        FlameMonitor(flame_config)
        if flame_config.get("enabled", False)
        else None
    )

    window_name = camera_config.get("window_name", "RTSP Camera Test")
    window_width = int(camera_config.get("window_width", 640))
    window_height = int(camera_config.get("window_height", 360))

    print("Opening RTSP camera. Press Q or Esc in the preview window to stop.")

    try:
        camera.open()
        cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(window_name, window_width, window_height)

        while True:
            success, frame = camera.read()
            if not success:
                print("No frame received; retrying...")
                continue

            if flame_monitor is not None:
                frame = flame_monitor.process(frame)

            if monitor is not None:
                frame = monitor.process(frame)

            cv2.imshow(window_name, frame)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
    except (ConnectionError, KeyError, ValueError, json.JSONDecodeError) as error:
        print(f"Camera test failed: {error}")
        return 1
    except KeyboardInterrupt:
        print("\nCamera test stopped.")
    finally:
        camera.release()
        cv2.destroyAllWindows()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
