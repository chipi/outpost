"""A sensor's channels in the run format (ADR-0042 decisions 8 and 9, VIEWER-PLATFORM-PLAN step 1), and the duck's old depth channels read through a table.

A topic `/<sensor>/<stream>` with `<stream>` in STREAMS is a sensor channel: its messages are written as the reader made them (the device's clock
is a field of the message, never the log time) and read as the `sensor` record kind. `<sensor>` is one path segment, as libs/sensor names it, and
the roots the run format already owns (RESERVED) can never be one, so a sensor cannot shadow `/depth/raw`. This module is in `runfile`, which
imports nothing, because the reader that writes these channels and the Observatory that reads them both need the table.
"""

import re
from typing import NamedTuple

NAME = re.compile(r"[a-z0-9][a-z0-9-]*")         # libs/sensor's name rule (the Workshop's): a name it cannot hold is not a sensor here
STAND = "stand"                                   # the Workshop's desk, the first part of a bench run's key; not a robot's name (registry and installation refuse it)
RESERVED = ("belief", "truth", "depth", "map", "tf", "miniview")      # the run format's channel roots
STREAMS = {                                       # stream -> the schema its messages carry (ADR-0042 decision 8)
    "depth": "foxglove.RawImage",                 # 16UC1, millimetres
    "color": "foxglove.CompressedImage",
    "video": "foxglove.CompressedVideo",          # the OAK's on-device H.264, passed through
    "infra1": "foxglove.RawImage",
    "infra2": "foxglove.RawImage",
    "calibration": "foxglove.CameraCalibration",
    "points": "foxglove.PointCloud",
    "detections": "foxglove.ImageAnnotations",
    "scan": "foxglove.LaserScan",
    "stats": "outpost.SensorStats",               # ours: runfile.sensorstats
    "imu": "outpost.Imu",                         # ours: runfile.imumsg (ROS's Imu and the magnetic field)
    "pose": "foxglove.PoseInFrame",               # the camera's pose, tracking `normal` only
    "depth_confidence": "foxglove.RawImage",      # mono8, the device's per-pixel confidence of its depth
    "phone_status": "outpost.PhoneStatus",        # ours: runfile.phonestatus
}


class SensorChannel(NamedTuple):
    sensor: str
    stream: str
    schema: str


def valid_name(sensor) -> bool:
    return isinstance(sensor, str) and NAME.fullmatch(sensor) is not None and sensor not in RESERVED


def channel(topic) -> SensorChannel | None:
    """The sensor, stream and schema of a sensor channel's topic, or None for any other topic."""
    if not isinstance(topic, str):
        return None
    parts = topic.split("/")
    if len(parts) != 3 or parts[0] != "" or parts[2] not in STREAMS or not valid_name(parts[1]):
        return None
    return SensorChannel(parts[1], parts[2], STREAMS[parts[2]])


def topic(sensor: str, stream: str) -> str:
    if not valid_name(sensor):
        raise ValueError(f"{sensor!r} is not a sensor's name: lower case letters, digits and hyphens, and not one of {', '.join(RESERVED)}")
    if stream not in STREAMS:
        raise ValueError(f"{stream!r} is not a sensor stream: {', '.join(STREAMS)}")
    return f"/{sensor}/{stream}"


class OldChannel(NamedTuple):
    role: str                  # "sensor": a sensor's stream; "sidecar": the message that completes it; "navigator": not a sensor's at all
    sensor: str | None
    stream: str | None
    frame: str | None
    what: str


# The duck's channels, as they were written before it had a reader (ADR-0042 decision 8, with its corrections): a recorded run is never rewritten
# (ADR-0034 decision 4), so the viewer reads these through this table. `/depth/raw`, `/depth/status` and `/miniview/depth_frame` are one record
# of three messages (wire.py, `depth_frame`). `/depth` is NOT a sensor's points: it is the navigator's derived points in frame map, written
# inside a tick, and a viewer that drew it as the device's would draw the navigator's belief as if it were the sensor.
OLD_CHANNELS = {
    "/depth/raw": OldChannel("sensor", "tof", "depth", "tof", "the duck's 8 x 8 depth image, 16UC1 millimetres"),
    "/depth/status": OldChannel("sidecar", "tof", "depth", "tof", "the statuses of that image's cells (mono8; 5 and 9 are valid)"),
    "/miniview/depth_frame": OldChannel("sidecar", "tof", "depth", None, "the frame's pairing with the robot's state, and what the navigator derived from it"),
    "/depth": OldChannel("navigator", None, None, "map", "the navigator's derived depth points in frame map, written inside a tick"),
}


def old_channel(topic) -> OldChannel | None:
    return OLD_CHANNELS.get(topic)
