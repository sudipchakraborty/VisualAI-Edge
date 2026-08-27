"""Camera-specific object and event monitors."""

from .bathroom import BathroomEntryMonitor
from .flame import FlameMonitor
from .forklift_proximity import ForkliftProximityMonitor
from .people_presence import PeoplePresenceMonitor
from .mask_detection import MaskDetectionMonitor
from .ppe_detection import PPEComplianceMonitor
from .smoke_detection import SmokeDetectionMonitor
from .gloves_detection import GlovesDetectionMonitor
from .gun_detection import GunDetectionMonitor
from .helmet_detection import HelmetDetectionMonitor
from .cycle_detection import CycleDetectionMonitor
from .gate_approach import GateApproachMonitor

__all__ = [
    "BathroomEntryMonitor",
    "CycleDetectionMonitor",
    "FlameMonitor",
    "ForkliftProximityMonitor",
    "GlovesDetectionMonitor",
    "GunDetectionMonitor",
    "HelmetDetectionMonitor",
    "GateApproachMonitor",
    "MaskDetectionMonitor",
    "PPEComplianceMonitor",
    "PeoplePresenceMonitor",
    "SmokeDetectionMonitor",
]
