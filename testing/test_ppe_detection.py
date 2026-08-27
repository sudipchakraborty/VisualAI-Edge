"""Focused PPE compliance and continuous-alarm state tests."""

from __future__ import annotations

import unittest

import numpy as np

from Camera_Objects.ppe_detection import PPEComplianceMonitor


class _Value:
    def __init__(self, value):
        self.value = value

    def item(self):
        return self.value


class _Coordinates:
    def __init__(self, values):
        self.values = values

    def __getitem__(self, _index):
        return self

    def tolist(self):
        return self.values


class _Box:
    def __init__(self, class_id, bounds, confidence=0.9):
        self.cls = _Value(class_id)
        self.xyxy = _Coordinates(bounds)
        self.conf = _Value(confidence)


class _Prediction:
    def __init__(self, boxes):
        self.boxes = boxes


class _Model:
    def __init__(self, names):
        self.names = names
        self.boxes = []

    def predict(self, *_args, **_kwargs):
        return [_Prediction(self.boxes)]


class _Sound:
    def __init__(self):
        self.started = 0
        self.stopped = 0

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1


def _monitor(required_frames=2):
    monitor = PPEComplianceMonitor.__new__(PPEComplianceMonitor)
    monitor.person_model = _Model({0: "Person"})
    monitor.mask_model = _Model({0: "Bermasker", 1: "Tidak_Bermasker"})
    monitor.ppe_model = _Model({0: "Gloves", 1: "NO-Gloves"})
    monitor.device = "cpu"
    monitor.confidence = 0.4
    monitor.person_confidence = 0.35
    monitor.mask_confidence = 0.75
    monitor.image_size = 640
    monitor.minimum_violation_frames = required_frames
    monitor.required_gloves = 2
    monitor.sound = _Sound()
    monitor._violation_frames = 0
    monitor._alarm_active = False
    monitor._pending_alert = None
    return monitor


class PPEComplianceTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((480, 640, 3), dtype=np.uint8)

    def test_mask_and_two_gloves_are_compliant(self):
        monitor = _monitor()
        monitor.person_model.boxes = [_Box(0, [100, 50, 500, 450])]
        monitor.mask_model.boxes = [_Box(0, [250, 90, 350, 160])]
        monitor.ppe_model.boxes = [
            _Box(0, [150, 280, 220, 350]),
            _Box(0, [380, 280, 450, 350]),
        ]
        monitor.process(self.frame.copy())
        self.assertFalse(monitor._alarm_active)
        self.assertEqual(monitor.sound.started, 0)

    def test_one_glove_starts_alarm_after_confirmation(self):
        monitor = _monitor(required_frames=2)
        monitor.person_model.boxes = [_Box(0, [100, 50, 500, 450])]
        monitor.mask_model.boxes = [_Box(0, [250, 90, 350, 160])]
        monitor.ppe_model.boxes = [_Box(0, [150, 280, 220, 350])]
        monitor.process(self.frame.copy())
        self.assertFalse(monitor._alarm_active)
        monitor.process(self.frame.copy())
        self.assertTrue(monitor._alarm_active)
        self.assertEqual(monitor.sound.started, 1)
        self.assertIn("One or Both Hand Gloves", monitor.pop_alert()["missing_items"])

    def test_compliance_stops_active_alarm_immediately(self):
        monitor = _monitor(required_frames=1)
        monitor.person_model.boxes = [_Box(0, [100, 50, 500, 450])]
        monitor.process(self.frame.copy())
        self.assertTrue(monitor._alarm_active)
        monitor.mask_model.boxes = [_Box(0, [250, 90, 350, 160])]
        monitor.ppe_model.boxes = [
            _Box(0, [150, 280, 220, 350]),
            _Box(0, [380, 280, 450, 350]),
        ]
        monitor.process(self.frame.copy())
        self.assertFalse(monitor._alarm_active)
        self.assertEqual(monitor.sound.stopped, 1)

    def test_no_person_stops_active_alarm(self):
        monitor = _monitor(required_frames=1)
        monitor.person_model.boxes = [_Box(0, [100, 50, 500, 450])]
        monitor.process(self.frame.copy())
        monitor.person_model.boxes = []
        monitor.process(self.frame.copy())
        self.assertFalse(monitor._alarm_active)
        self.assertEqual(monitor.sound.stopped, 1)


if __name__ == "__main__":
    unittest.main()
