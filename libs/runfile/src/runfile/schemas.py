"""The schemas of a format 2 run (ADR-0007): Foxglove's protobuf schemas (the foxglove-schemas-protobuf package) for the
standard shapes, our own `miniview.*` JSON schemas for the rest, and `outpost.SensorStats` (protobuf, runfile.sensorstats) for a
sensor's stats. The run record's `parts` (a run's merged sources) is not in `miniview.run`: that schema stays as it was, so a run written
without them is written byte for byte as before (tests/test_old_runs_identical.py); `validate` checks them. Foxglove's published JSON schemas stay copied in schemas/
(MIT, github.com/foxglove/schemas) as the reference the tests check the protobuf messages against."""

import json
from pathlib import Path

from runfile import imumsg, modelcallmsg, perceptionmsg, phonestatus, sensorstats

HERE = Path(__file__).resolve().parent / "schemas"
FOXGLOVE = ("PoseInFrame", "FrameTransform", "Grid", "PointCloud", "RawImage",
            "CompressedImage", "CompressedVideo", "CameraCalibration", "ImageAnnotations", "LaserScan")      # the last five: a sensor's channels (runfile.sensors)


def _obj(required: list, **props) -> dict:
    return {"type": "object", "properties": props, "required": required}


_NUM, _INT, _STR = {"type": "number"}, {"type": "integer"}, {"type": "string"}
_ARR = {"type": "array", "items": _NUM}
# Points as objects, never arrays of arrays, and every array with its item type: Lichtblick's reader
# of JSON schemas rejects both (checked 2026-11-15 on the Lichtblick of `make viewers`).
_POINTS = {"type": "array", "items": {"type": "object", "properties": {"x": _NUM, "y": _NUM}, "required": ["x", "y"]}}
_RAW = {"type": "object", "description": "every source field the record has no field of its own for"}
_DECISION = _obj(["rule", "reason", "values"], rule=_STR, reason=_STR, values={"type": "object"})
# What a replay needs of the robot's state to re-derive a depth frame's points (ADR-0014): the trunk's orientation, its height
# from odometry and the sensor's pose in the trunk; and what the navigator derived and decided on from that frame.
_STATE = _obj(["quat", "odom_z", "tof"], quat=_ARR, odom_z=_NUM, tof=_obj(["pos", "quat"], pos=_ARR, quat=_ARR))
_XYZK = {"type": "array", "items": _obj(["x", "y", "z", "k"], x=_NUM, y=_NUM, z=_NUM, k=_STR)}
_DROPS = {"type": "array", "items": _obj(["ahead", "left", "h"], ahead=_NUM, left=_NUM, h=_NUM)}
_DERIVED = _obj(["points"], points=_XYZK, drop_points=_DROPS, block_m=_NUM)
# Where a frame was placed (navcore.capture, docs/wip/EV3-NOPATH.md): the time it describes (the stamp less the sensor's latency), whether a pose could be had for it
# and why, and the odometry's own poses of the states round it, in the odometry's frame. Optional: a run before it has none, and is read as it was, with the paired state's pose.
_CAPTURE = _obj(["ns", "placed"], ns=_INT, latency_ms=_NUM, placed={"type": "boolean"}, why=_STR,
                states={"type": "array", "items": _obj(["t_ns", "odom"], t_ns=_INT, odom=_ARR)})

# The semantic map (RFC-0016): an object's parts are boxes in plan with a bottom and a top, in the map frame; a sighting's detections
# are relative to the robot (x ahead, y left). Both record kinds stay our own schemas: Foxglove has none for them.
_PART = _obj(["x", "y", "hx", "hy", "yaw", "z0", "z1"], x=_NUM, y=_NUM, hx=_NUM, hy=_NUM, yaw=_NUM, z0=_NUM, z1=_NUM)
_OBJECT = _obj(["id", "kind", "x", "y", "confirmed", "parts"], id=_STR, kind=_STR, x=_NUM, y=_NUM, n=_INT, confirmed={"type": "boolean"},
               landmark=_NUM, permanence=_STR, first_t=_NUM, last_t=_NUM, confidence=_NUM,
               sources={"type": "array", "items": _STR}, evidence={"type": "array", "items": {"type": "object"}},
               parts={"type": "array", "items": _PART})
_SEEN = _obj(["kind", "x", "y"], kind=_STR, x=_NUM, y=_NUM, radius=_NUM, z0=_NUM, z1=_NUM, range_m=_NUM, confidence=_NUM, source=_STR,
             evidence={"type": "object"})
_SPOT = {"type": ["object", "null"], "properties": {"x": _NUM, "y": _NUM}, "required": ["x", "y"]}

MINIVIEW = {
    "run": _obj(["format", "key", "uuid", "robot", "scene", "kind", "started_at_ns", "started_at_source", "writer"],
                format=_INT, key=_STR, uuid=_STR, robot={"type": "object"}, scene=_STR, kind=_STR,
                started_at_ns=_INT, started_at_source=_STR, writer={"type": "object"}, source={"type": "object"}),
    "segment": _obj(["index", "t_start", "t_end"], index=_INT, goal=_ARR, outcome=_STR, origin_src=_NUM,
                    t_start=_NUM, t_end=_NUM),
    "event": _obj(["kind", "text"], kind=_STR, text=_STR, notable={"type": "boolean"}, t_src=_NUM, raw=_RAW,
                  decision=_DECISION, room={"type": ["string", "null"]}, votes={"type": "object"}),
    "objects": _obj(["objects", "changes"], objects={"type": "array", "items": _OBJECT},
                    changes={"type": "array", "items": _obj(["change", "id"], change=_STR, id=_STR)}, t_src=_NUM, raw=_RAW),
    "sighting": _obj(["pose", "hfov_deg", "range_m", "seen"], pose=_ARR, hfov_deg=_NUM, range_m=_NUM,
                 seen={"type": "array", "items": _SEEN}, t_src=_NUM, raw=_RAW),
    "depth_frame": _obj(["rows", "cols", "frame_t_ns"], rows=_INT, cols=_INT, seq=_INT, frame_t_ns=_INT, state_t_ns=_INT,
                        pair_dt_ms=_NUM, t_src=_NUM, state=_STATE, pose=_ARR, derived=_DERIVED, capture=_CAPTURE),
    "range_frame": _obj(["range_m", "frame_t_ns"], range_m={"type": ["number", "null"]}, frame_t_ns=_INT, seq=_INT, state_t_ns=_INT,
                        pair_dt_ms=_NUM, t_src=_NUM, pose=_ARR, derived=_DERIVED, capture=_CAPTURE),
    # what the navigator did with one echo of a 1-D range sensor (docs/wip/SENSOR-SCAN.md): the frame by `sensor` and `seq`, who read it (the obstacle memory or the
    # safety stop: one frame may have one of each), the pose it was placed with (null: none), where it was stored (the point already there for already_known), and
    # for a known wall the map's cell nearest in range, at equal range the one nearest the axis. x, y in map metres.
    "echo": _obj(["seq", "sensor", "range_m", "by", "outcome", "pose", "stored", "wall"], seq=_INT, sensor=_STR, range_m=_NUM, by=_STR, outcome=_STR,
                 pose={"type": ["array", "null"], "items": _NUM}, stored=_SPOT, wall=_SPOT, t_src=_NUM),
    "plan": _obj(["path"], path=_POINTS, t_src=_NUM, raw=_RAW),
    "command": _obj(["vx", "vyaw"], vx=_NUM, vyaw=_NUM),
    "tilt": _obj(["pitch_deg", "roll_deg"], pitch_deg=_NUM, roll_deg=_NUM),
    "memory": _obj(["obstacles", "drops"], obstacles=_POINTS, drops=_POINTS, raw=_RAW),
    "tick_extra": _obj(["t_src", "raw"], t_src=_NUM, raw=_RAW),
    "end": _obj(["verdict"], verdict=_STR, source_sha256=_STR),
    "alive": _obj([]),
}


def foxglove(name: str) -> dict:
    return json.loads((HERE / f"foxglove.{name}.json").read_text())


def message_class(short: str):
    """The protobuf class of a Foxglove schema ("PoseInFrame"), from the foxglove-schemas-protobuf package."""
    import importlib

    return getattr(importlib.import_module(f"foxglove_schemas_protobuf.{short}_pb2"), short)


def descriptor_set(short: str) -> bytes:
    """The FileDescriptorSet of a Foxglove message: its file and every file it imports, dependencies first."""
    from google.protobuf import descriptor_pb2

    out, seen = descriptor_pb2.FileDescriptorSet(), set()

    def add(fd):
        if fd.name in seen:
            return
        seen.add(fd.name)
        for dep in fd.dependencies:
            add(dep)
        fd.CopyToProto(out.file.add())

    add(message_class(short).DESCRIPTOR.file)
    return out.SerializeToString()


def schema_for(name: str) -> tuple:
    """(encoding, data) of a schema as the file stores it: `foxglove.X` is a protobuf descriptor set, `miniview.x` a JSON schema."""
    ns, _, short = name.partition(".")
    if ns == "foxglove":
        return "protobuf", descriptor_set(short)
    if name == "outpost.SensorStats":
        return "protobuf", sensorstats.descriptor_set()
    if name == "outpost.Imu":
        return "protobuf", imumsg.descriptor_set()
    if name == "outpost.ModelCall":
        return "protobuf", modelcallmsg.descriptor_set()
    if name == "outpost.PerceptionAnswer":
        return "protobuf", perceptionmsg.descriptor_set()
    if name == "outpost.PhoneStatus":
        return "protobuf", phonestatus.descriptor_set()
    return "jsonschema", json.dumps(dict(MINIVIEW[short], title=name), separators=(",", ":")).encode()


def schema_bytes(name: str) -> bytes:
    """The JSON schema for `foxglove.X` (the published one, kept for the tests) or `miniview.x`."""
    ns, _, short = name.partition(".")
    obj = foxglove(short) if ns == "foxglove" else dict(MINIVIEW[short], title=name)
    return json.dumps(obj, separators=(",", ":")).encode()
