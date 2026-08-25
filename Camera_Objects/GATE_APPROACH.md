# Gate Approach Monitor

`GateApproachMonitor` is a reusable OpenCV/YOLO object that detects people and
tracks whether they are moving toward a configurable gate target.

```python
from pathlib import Path
from Camera_Objects import GateApproachMonitor

monitor = GateApproachMonitor(config, Path.cwd())
annotated_frame = monitor.process(frame)
event = monitor.pop_alert()
```

The reusable configuration contract is:

- `model_path`: YOLO model containing the `person` class at class ID 0.
- `gate_target`: normalized `[x, y]` destination point inside the gate.
- `approach_region`: normalized `[x1, y1, x2, y2]` monitoring area.
- `movement_window_frames`: number of tracked positions used for direction.
- `minimum_progress_ratio`: required reduction in distance to the gate.
- `minimum_directional_ratio`: fraction of movements that must approach it.
- `maximum_tracking_distance_ratio`: per-frame person association distance.
- `maximum_missed_frames`: frames retained when a detection disappears.
- `alert_cooldown_seconds`: minimum time between approach alerts.

All coordinates are normalized from `0.0` to `1.0`, so the same module works
at different frame resolutions. Calibrate `gate_target` and `approach_region`
for each camera installation using the target cross and region shown in the
annotated live view.
