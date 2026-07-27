"""Jutemill application entry point."""

from __future__ import annotations
import json
import sys
from pathlib import Path
import cv2
########################################################################################
PROJECT_DIR = Path(__file__).resolve().parent
REPOSITORY_DIR = PROJECT_DIR.parents[1]
# Allows this file to be run directly: python Projects/Jutemill/main.py
if str(REPOSITORY_DIR) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_DIR))
from camera import RTSPCamera  # noqa: E402
from Camera_Objects import BathroomEntryMonitor, FlameMonitor  # noqa: E402
from alertSender import AlertSender  # noqa: E402
from alertServer import AlertServer  # noqa: E402
from alert_object import JutemillAlert  # noqa: E402
############################################################################################
def load_config() -> dict:
    config_path = PROJECT_DIR / "config.json"
    with config_path.open("r", encoding="utf-8") as config_file:
        return json.load(config_file)
############################################################################################
def main() -> int:
    config = load_config()
    camera_config = config["camera"]
    monitor_config = config.get("bathroom_monitor", {})
    flame_config = config.get("flame_monitor", {})
    alert_server_config = config.get("alert_server", {})

    camera = RTSPCamera(
        camera_config["rtsp_url"],
        transport=camera_config.get("transport", "tcp"),
        buffer_size=camera_config.get("buffer_size", 1),
        reconnect_delay=camera_config.get("reconnect_delay_seconds", 2.0),
        read_timeout=camera_config.get("read_timeout_seconds", 2.0),
        hardware_acceleration=camera_config.get(
            "hardware_acceleration",
            True,
        ),
    )
    ###########
    monitor = (
        BathroomEntryMonitor(monitor_config, REPOSITORY_DIR)
        if monitor_config.get("enabled", False)
        else None
    )
    ###########
    flame_monitor = (
        FlameMonitor(flame_config)
        if flame_config.get("enabled", False)
        else None
    )
    ###########
    alert_server = None
    if alert_server_config.get("enabled", False):
        alert_server_host = alert_server_config.get("host", "127.0.0.1")
        alert_server_port = int(alert_server_config.get("port", 5000))
        alert_server = AlertServer(
            host=alert_server_host,
            port=alert_server_port,
        )
        alert_server.start_background()
        alert_sender = AlertSender(
            f"http://127.0.0.1:{alert_server_port}"
        )
    else:
        alert_sender = AlertSender.from_env()
    alert_object = JutemillAlert(
        site_id="SITE-001",
        section_id="GATE-1",
        camera_id="CAM-1",
        minimum_interval_seconds=2.0,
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

            alert_payload = alert_object.build_if_due(
                event_type="test_alert",
                status="WARNING",
                captured_data={
                    "message": "Test JSON from Jutemill camera loop",
                    "frame_width": frame.shape[1],
                    "frame_height": frame.shape[0],
                },
            )
            if alert_payload is not None:
                alert_sender.send(alert_payload)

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
        alert_sender.close()
        if alert_server is not None:
            alert_server.stop()
        camera.release()
        cv2.destroyAllWindows()
    return 0
############################################################################################
if __name__ == "__main__":
    raise SystemExit(main())
############################################################################################
