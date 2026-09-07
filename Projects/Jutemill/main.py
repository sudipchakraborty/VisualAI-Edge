"""Jutemill application entry point."""

from __future__ import annotations
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from dotenv import load_dotenv
########################################################################################
if getattr(sys, "frozen", False):
    REPOSITORY_DIR = Path(sys._MEIPASS)  # type: ignore[attr-defined]
    PROJECT_DIR = REPOSITORY_DIR / "Projects" / "Jutemill"
else:
    PROJECT_DIR = Path(__file__).resolve().parent
    REPOSITORY_DIR = PROJECT_DIR.parents[1]
# Allows this file to be run directly: python Projects/Jutemill/main.py
if str(REPOSITORY_DIR) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_DIR))
load_dotenv(REPOSITORY_DIR / ".env")
from camera import (  # noqa: E402
    LocalCamera,
    RTSPCamera,
    StillImageCamera,
    VideoFileCamera,
    list_available_cameras,
)
from Camera_Objects import (  # noqa: E402
    BathroomEntryMonitor,
    CycleDetectionMonitor,
    FlameMonitor,
    ForkliftProximityMonitor,
    GateApproachMonitor,
    GlovesDetectionMonitor,
    GunDetectionMonitor,
    HelmetDetectionMonitor,
    MaskDetectionMonitor,
    PPEComplianceMonitor,
    PeoplePresenceMonitor,
    SmokeDetectionMonitor,
)
from alertSender import AlertSender  # noqa: E402
from alertServer import AlertServer  # noqa: E402
from alert_object import JutemillAlert  # noqa: E402
from videoSender import VideoSender  # noqa: E402
from webVideoSender import MediaMTXPublisher  # noqa: E402
from mqtt import MqttAlertPublisher  # noqa: E402
from modules.whatsapp import (  # noqa: E402
    WhatsAppClient,
    WhatsAppError,
    load_twilio_env,
    normalize_mobile_number,
)
from modules.email import EmailConfigStore, EmailSender  # noqa: E402
from modules.alert_evidence import AlertEvidenceClient  # noqa: E402
from ui import LiveViewWindow  # noqa: E402

# Reuse the working backend Twilio credentials without duplicating secrets.
# Existing Edge environment values take priority.
load_twilio_env(REPOSITORY_DIR.parent / "VisualAI-BackEnd" / ".env")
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
    people_monitor_config = config.get("people_presence_monitor", {})
    gate_approach_config = config.get("gate_approach_monitor", {})
    mask_monitor_config = config.get("mask_detection_monitor", {})
    ppe_monitor_config = config.get("ppe_compliance_monitor", {})
    smoke_monitor_config = config.get("smoke_detection_monitor", {})
    gloves_monitor_config = config.get("gloves_detection_monitor", {})
    gun_monitor_config = config.get("gun_detection_monitor", {})
    helmet_monitor_config = config.get("helmet_detection_monitor", {})
    cycle_monitor_config = config.get("cycle_detection_monitor", {})
    flame_config = config.get("flame_monitor", {})
    forklift_config = config.get("forklift_proximity_monitor", {})
    alert_server_config = config.get("alert_server", {})
    alert_history_config = config.get("alert_history", {})
    video_sender_config = config.get("video_sender", {})
    media_publisher_config = config.get("media_publisher", {})
    mqtt_config = config.get("mqtt", {})
    alert_delivery_config = config.setdefault(
        "alert_delivery",
        {
            "email": {"enabled": False, "recipients": ""},
            "whatsapp": {"enabled": False, "mobile_number": ""},
        },
    )

    def create_camera(source_type: str, source_value: str):
        if source_type == "rtsp":
            return RTSPCamera(source_value, transport=camera_config.get("transport", "tcp"), buffer_size=camera_config.get("buffer_size", 1), reconnect_delay=camera_config.get("reconnect_delay_seconds", 2.0), read_timeout=camera_config.get("read_timeout_seconds", 2.0), hardware_acceleration=camera_config.get("hardware_acceleration", True))
        if source_type == "usb":
            return LocalCamera(int(source_value), width=camera_config.get("usb_width", 1280), height=camera_config.get("usb_height", 720), fps=camera_config.get("usb_fps", 30))
        if source_type == "video":
            return VideoFileCamera(source_value)
        if source_type == "image":
            return StillImageCamera(source_value)
        raise ValueError("Source type must be rtsp, usb, video, or image.")

    source_type = camera_config.get("source_type", "rtsp")
    source_value = str(camera_config.get("source_value", camera_config.get("rtsp_url", "")))
    camera_ref = {"camera": create_camera(source_type, source_value)}
    # Keep startup independent of camera availability. The window is created
    # first, then playback attempts the configured source from the Qt event
    # loop so a failed source still leaves the selector available.
    playback_state = {"stopped": True}
    ###########
    monitor_specs = {
        "bathroom_monitor": ("Bathroom Entry", monitor_config, lambda: BathroomEntryMonitor(monitor_config, REPOSITORY_DIR)),
        "people_presence_monitor": ("Night Person Presence", people_monitor_config, lambda: PeoplePresenceMonitor(people_monitor_config, REPOSITORY_DIR)),
        "gate_approach_monitor": ("Person Moving Toward Gate", gate_approach_config, lambda: GateApproachMonitor(gate_approach_config, REPOSITORY_DIR)),
        "mask_detection_monitor": ("Face Mask", mask_monitor_config, lambda: MaskDetectionMonitor(mask_monitor_config, REPOSITORY_DIR)),
        "ppe_compliance_monitor": ("PPE Compliance", ppe_monitor_config, lambda: PPEComplianceMonitor(ppe_monitor_config, REPOSITORY_DIR)),
        "smoke_detection_monitor": ("Smoke", smoke_monitor_config, lambda: SmokeDetectionMonitor(smoke_monitor_config, REPOSITORY_DIR)),
        "gloves_detection_monitor": ("Protective Gloves", gloves_monitor_config, lambda: GlovesDetectionMonitor(gloves_monitor_config, REPOSITORY_DIR)),
        "gun_detection_monitor": ("Gun / Weapon", gun_monitor_config, lambda: GunDetectionMonitor(gun_monitor_config, REPOSITORY_DIR)),
        "helmet_detection_monitor": ("Helmet Compliance", helmet_monitor_config, lambda: HelmetDetectionMonitor(helmet_monitor_config, REPOSITORY_DIR)),
        "cycle_detection_monitor": ("Cycle", cycle_monitor_config, lambda: CycleDetectionMonitor(cycle_monitor_config, REPOSITORY_DIR)),
        "flame_monitor": ("Flame", flame_config, lambda: FlameMonitor(flame_config)),
        "forklift_proximity_monitor": ("Person in Front of Forklift", forklift_config, lambda: ForkliftProximityMonitor(forklift_config, REPOSITORY_DIR)),
    }
    monitor_instances = {
        key: factory() if feature_config.get("enabled", False) else None
        for key, (_, feature_config, factory) in monitor_specs.items()
    }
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
        minimum_interval_seconds=2,
    )
    evidence_client = (
        AlertEvidenceClient(
            alert_history_config.get(
                "api_url",
                "http://127.0.0.1:3000/api/alert-evidence",
            ),
            jpeg_quality=int(alert_history_config.get("jpeg_quality", 90)),
        )
        if alert_history_config.get("enabled", True)
        else None
    )
    video_sender = (
        VideoSender(
            host=video_sender_config.get("host", "0.0.0.0"),
            port=int(video_sender_config.get("port", 8000)),
            fps=float(video_sender_config.get("fps", 10.0)),
            target_width=video_sender_config.get("target_width"),
            target_height=video_sender_config.get("target_height"),
            copy_frames=video_sender_config.get("copy_frames", True),
            ice_servers=video_sender_config.get("ice_servers", []),
            preferred_codec=video_sender_config.get(
                "preferred_codec",
                "video/H264",
            ),
        )
        if video_sender_config.get("enabled", False)
        else None
    )
    media_publisher = (
        MediaMTXPublisher(
            media_publisher_config["url"],
            fps=float(media_publisher_config.get("fps", 10.0)),
            bitrate=int(media_publisher_config.get("bitrate", 1_500_000)),
            codec=media_publisher_config.get("codec", "libx264"),
            transport=media_publisher_config.get("transport", "tcp"),
            reconnect_delay_seconds=float(
                media_publisher_config.get(
                    "reconnect_delay_seconds",
                    3.0,
                )
            ),
            copy_frames=media_publisher_config.get("copy_frames", True),
        )
        if media_publisher_config.get("enabled", False)
        else None
    )
    mqtt_publisher = (
        MqttAlertPublisher.from_config(mqtt_config)
        if mqtt_config.get("enabled", False)
        else None
    )
    email_config_path = REPOSITORY_DIR / "config" / "email_config.json"
    email_store = EmailConfigStore(email_config_path)
    email_sender = EmailSender()
    saved_email_config = email_store.load()
    email_delivery_preferences = alert_delivery_config.setdefault("email", {})
    if not str(email_delivery_preferences.get("recipients", "")).strip():
        email_delivery_preferences["recipients"] = ", ".join(
            saved_email_config.recipients
        )
    delivery_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="alert-delivery")

    window_name = camera_config.get("window_name", "RTSP Camera Test")
    window_width = int(camera_config.get("window_width", 640))
    window_height = int(camera_config.get("window_height", 360))

    print("Opening RTSP camera. Close the live-view window to stop.")

    try:
        if video_sender is not None:
            video_sender.start()
        if media_publisher is not None:
            media_publisher.start()
        if mqtt_publisher is not None:
            mqtt_publisher.start()

        def format_alert_message(alert: dict) -> str:
            confidence = alert.get("confidence")
            confidence_text = (
                f"{float(confidence) * 100:.1f}%"
                if isinstance(confidence, (int, float))
                else "Not available"
            )
            return "\n".join(
                (
                    "VisualAI Edge alert",
                    f"Event: {alert.get('event_type', 'Unknown')}",
                    f"Status: {alert.get('status', 'UNKNOWN')}",
                    f"Confidence: {confidence_text}",
                    f"Time: {alert.get('timestamp', '')}",
                    f"Details: {alert.get('comments') or alert.get('remarks') or ''}",
                )
            )

        def deliver_email(alert: dict, recipients: list[str]) -> None:
            try:
                email_config = replace(email_store.load(), recipients=recipients)
                email_sender.send(
                    email_config,
                    subject=f"VisualAI alert: {alert.get('event_type', 'Unknown')}",
                    message=format_alert_message(alert),
                )
            except Exception as error:
                print(f"[Email] Alert delivery failed: {error}", flush=True)

        def deliver_whatsapp(alert: dict, mobile_number: str) -> None:
            try:
                with WhatsAppClient.from_env() as client:
                    result = client.send(
                        format_alert_message(alert),
                        to=mobile_number,
                    )
                print(
                    f"[WhatsApp] Alert accepted: sid={result.sid} status={result.status}",
                    flush=True,
                )
            except Exception as error:
                print(f"[WhatsApp] Alert delivery failed: {error}", flush=True)

        def publish_alert(alert: dict, evidence_frame) -> None:
            window.add_alert(alert)
            if evidence_client is not None:
                evidence_client.send(alert, evidence_frame)
            alert_sender.send(alert)
            if mqtt_publisher is not None:
                mqtt_publisher.send(alert)
            email_preferences = alert_delivery_config.get("email", {})
            if email_preferences.get("enabled", False):
                recipients = [
                    address.strip()
                    for address in str(email_preferences.get("recipients", "")).split(",")
                    if address.strip()
                ]
                if recipients:
                    delivery_executor.submit(deliver_email, alert, recipients)
            whatsapp_preferences = alert_delivery_config.get("whatsapp", {})
            mobile_number = str(whatsapp_preferences.get("mobile_number", "")).strip()
            if whatsapp_preferences.get("enabled", False) and mobile_number:
                delivery_executor.submit(deliver_whatsapp, alert, mobile_number)

        def process_frame(frame):
            flame_monitor = monitor_instances["flame_monitor"]
            forklift_monitor = monitor_instances["forklift_proximity_monitor"]
            monitor = monitor_instances["bathroom_monitor"]
            people_monitor = monitor_instances["people_presence_monitor"]
            gate_approach_monitor = monitor_instances["gate_approach_monitor"]
            mask_monitor = monitor_instances["mask_detection_monitor"]
            ppe_monitor = monitor_instances["ppe_compliance_monitor"]
            smoke_monitor = monitor_instances["smoke_detection_monitor"]
            gloves_monitor = monitor_instances["gloves_detection_monitor"]
            gun_monitor = monitor_instances["gun_detection_monitor"]
            helmet_monitor = monitor_instances["helmet_detection_monitor"]
            cycle_monitor = monitor_instances["cycle_detection_monitor"]

            if flame_monitor is not None:
                frame = flame_monitor.process(frame)

            if forklift_monitor is not None:
                frame = forklift_monitor.process(frame)
                forklift_event = forklift_monitor.pop_alert()
                if forklift_event is not None:
                    forklift_alert = alert_object.build(
                        event_type="person_in_front_of_forklift",
                        status="WARNING",
                        confidence=forklift_event["maximum_confidence"],
                        captured_data=forklift_event,
                        comments="A person was detected inside the forklift front danger area.",
                    )
                    publish_alert(forklift_alert, frame)

            if monitor is not None:
                frame = monitor.process(frame)

            if people_monitor is not None:
                frame = people_monitor.process(frame)
                presence_event = people_monitor.pop_alert()
                if presence_event is not None:
                    presence_alert = alert_object.build(
                        event_type="night_person_present",
                        status="WARNING",
                        confidence=presence_event["maximum_confidence"],
                        captured_data=presence_event,
                        comments="Person detected at the gate during night hours.",
                    )
                    publish_alert(presence_alert, frame)

            if gate_approach_monitor is not None:
                frame = gate_approach_monitor.process(frame)
                gate_event = gate_approach_monitor.pop_alert()
                if gate_event is not None:
                    gate_alert = alert_object.build(
                        event_type="person_moving_toward_gate",
                        status="WARNING",
                        confidence=gate_event["maximum_confidence"],
                        captured_data=gate_event,
                        comments="A person is moving toward the gate.",
                    )
                    publish_alert(gate_alert, frame)

            if mask_monitor is not None:
                frame = mask_monitor.process(frame)
                mask_event = mask_monitor.pop_alert()
                if mask_event is not None:
                    mask_alert = alert_object.build(
                        event_type="mask_worn",
                        status="WARNING",
                        confidence=mask_event["maximum_confidence"],
                        captured_data=mask_event,
                        comments="A person wearing a face mask was detected.",
                    )
                    publish_alert(mask_alert, frame)

            if ppe_monitor is not None:
                frame = ppe_monitor.process(frame)
                ppe_event = ppe_monitor.pop_alert()
                if ppe_event is not None:
                    missing_items = ", ".join(ppe_event["missing_items"])
                    ppe_alert = alert_object.build(
                        event_type="ppe_non_compliance",
                        status="WARNING",
                        confidence=ppe_event["maximum_confidence"],
                        captured_data=ppe_event,
                        comments=f"PPE missing: {missing_items}.",
                    )
                    publish_alert(ppe_alert, frame)

            if smoke_monitor is not None:
                frame = smoke_monitor.process(frame)
                smoke_event = smoke_monitor.pop_alert()
                if smoke_event is not None:
                    smoke_alert = alert_object.build(
                        event_type="smoke_detected",
                        status="WARNING",
                        confidence=smoke_event["maximum_confidence"],
                        captured_data=smoke_event,
                        comments="Smoke was detected in the camera feed.",
                    )
                    publish_alert(smoke_alert, frame)

            if gloves_monitor is not None:
                frame = gloves_monitor.process(frame)
                gloves_event = gloves_monitor.pop_alert()
                if gloves_event is not None:
                    gloves_alert = alert_object.build(
                        event_type="gloves_worn",
                        status="WARNING",
                        confidence=gloves_event["maximum_confidence"],
                        captured_data=gloves_event,
                        comments="Protective gloves were detected.",
                    )
                    publish_alert(gloves_alert, frame)

            if gun_monitor is not None:
                frame = gun_monitor.process(frame)
                gun_event = gun_monitor.pop_alert()
                if gun_event is not None:
                    gun_alert = alert_object.build(
                        event_type="person_with_gun",
                        status="WARNING",
                        confidence=gun_event["maximum_confidence"],
                        captured_data=gun_event,
                        comments="A visible gun was detected in the camera feed.",
                    )
                    publish_alert(gun_alert, frame)

            if helmet_monitor is not None:
                frame = helmet_monitor.process(frame)
                helmet_event = helmet_monitor.pop_alert()
                if helmet_event is not None:
                    helmet_alert = alert_object.build(
                        event_type="person_without_helmet",
                        status="WARNING",
                        confidence=helmet_event["maximum_confidence"],
                        captured_data=helmet_event,
                        comments="A person without a safety helmet was detected in the focus area.",
                    )
                    publish_alert(helmet_alert, frame)

            if cycle_monitor is not None:
                frame = cycle_monitor.process(frame)
                cycle_event = cycle_monitor.pop_alert()
                if cycle_event is not None:
                    cycle_alert = alert_object.build(
                        event_type="cycle_detected",
                        status="WARNING",
                        confidence=cycle_event["maximum_confidence"],
                        captured_data=cycle_event,
                        comments="A cycle was detected in the camera feed.",
                    )
                    publish_alert(cycle_alert, frame)

            if video_sender is not None:
                video_sender.publish(frame)
            if media_publisher is not None:
                media_publisher.publish(frame)
            return frame

        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance() or QApplication(sys.argv)
        config_path = PROJECT_DIR / "config.json"

        def save_config() -> None:
            config_path.write_text(json.dumps(config, indent=4), encoding="utf-8")

        def change_camera_source(next_type: str, next_value: str) -> str | None:
            try:
                candidate = create_camera(next_type, next_value)
                candidate.open()
            except (ConnectionError, ValueError) as error:
                return f"Source not changed: {error}"
            previous = camera_ref["camera"]
            camera_ref["camera"] = candidate
            playback_state["stopped"] = False
            previous.release()
            camera_config["source_type"] = next_type
            camera_config["source_value"] = next_value
            if next_type == "rtsp":
                camera_config["rtsp_url"] = next_value
            elif next_type == "usb":
                camera_config["usb_index"] = int(next_value)
            elif next_type == "video":
                camera_config["video_file"] = next_value
            elif next_type == "image":
                camera_config["image_file"] = next_value
            save_config()
            return None

        def control_playback(action: str) -> str | None:
            if action == "stop":
                camera_ref["camera"].release()
                playback_state["stopped"] = True
                return None
            if action == "play" and playback_state["stopped"]:
                try:
                    camera_ref["camera"].open()
                except (ConnectionError, ValueError) as error:
                    return f"Could not resume source: {error}"
                playback_state["stopped"] = False
            return None

        def change_detection_feature(feature_key: str, enabled: bool) -> str | None:
            if feature_key not in monitor_specs:
                return f"Unknown detection feature: {feature_key}"
            label, feature_config, factory = monitor_specs[feature_key]
            try:
                if enabled and monitor_instances[feature_key] is None:
                    monitor_instances[feature_key] = factory()
                feature_config["enabled"] = enabled
                if not enabled:
                    monitor = monitor_instances[feature_key]
                    close_monitor = getattr(monitor, "close", None)
                    if callable(close_monitor):
                        close_monitor()
                    monitor_instances[feature_key] = None
                save_config()
            except Exception as error:
                feature_config["enabled"] = False
                monitor_instances[feature_key] = None
                return f"Could not enable {label}: {error}"
            return None

        def change_alert_preferences(preferences: dict) -> str | None:
            email_preferences = preferences.get("email", {})
            recipients = [
                address.strip()
                for address in str(email_preferences.get("recipients", "")).split(",")
                if address.strip()
            ]
            whatsapp_preferences = preferences.get("whatsapp", {})
            mobile_number = str(whatsapp_preferences.get("mobile_number", "")).strip()
            if mobile_number:
                try:
                    mobile_number = normalize_mobile_number(mobile_number)
                except WhatsAppError:
                    # Keep partially entered values so users can enable a channel
                    # first and finish its destination without losing either edit.
                    pass
            alert_delivery_config.clear()
            alert_delivery_config.update(
                {
                    "email": {
                        "enabled": bool(email_preferences.get("enabled", False)),
                        "recipients": ", ".join(recipients),
                    },
                    "whatsapp": {
                        "enabled": bool(whatsapp_preferences.get("enabled", False)),
                        "mobile_number": mobile_number,
                    },
                }
            )
            save_config()
            return None

        detection_features = {
            key: (label, bool(feature_config.get("enabled", False)))
            for key, (label, feature_config, _) in monitor_specs.items()
        }

        def read_frame():
            camera = camera_ref["camera"]
            read_latest = getattr(camera, "read_latest", None)
            return read_latest() if callable(read_latest) else camera.read()

        def playback_position():
            camera = camera_ref["camera"]
            return camera.playback_position() if isinstance(camera, VideoFileCamera) else (0, 0, 0.0)

        def seek_video(frame_index):
            camera = camera_ref["camera"]
            return camera.seek(frame_index) if isinstance(camera, VideoFileCamera) else (False, None)

        window = LiveViewWindow(
            read_frame,
            process_frame,
            source_type=source_type,
            source_value=source_value,
            source_changer=change_camera_source,
            usb_cameras=[],
            usb_camera_provider=list_available_cameras,
            playback_controller=control_playback,
            playback_position_provider=playback_position,
            video_seeker=seek_video,
            saved_rtsp_url=str(camera_config.get("rtsp_url", "")),
            saved_file_path=str(camera_config.get("video_file", "")),
            saved_image_path=str(camera_config.get("image_file", "")),
            saved_usb_index=str(camera_config.get("usb_index", 0)),
            detection_features=detection_features,
            feature_changer=change_detection_feature,
            alert_preferences=alert_delivery_config,
            alert_preferences_changer=change_alert_preferences,
            email_config_path=email_config_path,
            evidence_loader=(evidence_client.fetch_image if evidence_client else None),
            title=window_name,
            width=window_width,
            height=window_height,
        )
        window.show()
        if evidence_client is not None:
            def load_previous_alerts() -> None:
                try:
                    records = evidence_client.fetch_latest(
                        int(alert_history_config.get("history_limit", 100))
                    )
                    window.load_alert_history(records)
                    print(f"[EVIDENCE] Loaded {len(records)} previous alerts", flush=True)
                except Exception as error:
                    print(f"[EVIDENCE] History load failed: {error}", flush=True)

            threading.Thread(
                target=load_previous_alerts,
                name="alert-history-loader",
                daemon=True,
            ).start()
        QTimer.singleShot(0, window.start)
        app.exec()
    except (
        ConnectionError,
        KeyError,
        ValueError,
        WhatsAppError,
        json.JSONDecodeError,
    ) as error:
        print(f"Camera test failed: {error}")
        return 1
    except KeyboardInterrupt:
        print("\nCamera test stopped.")
    finally:
        for monitor in monitor_instances.values():
            close_monitor = getattr(monitor, "close", None)
            if callable(close_monitor):
                close_monitor()
        if video_sender is not None:
            video_sender.close()
        if media_publisher is not None:
            media_publisher.close()
        if mqtt_publisher is not None:
            mqtt_publisher.close()
        delivery_executor.shutdown(wait=False, cancel_futures=True)
        if evidence_client is not None:
            evidence_client.close()
        alert_sender.close()
        if alert_server is not None:
            alert_server.stop()
        camera_ref["camera"].release()
    return 0
############################################################################################
if __name__ == "__main__":
    raise SystemExit(main())
############################################################################################
