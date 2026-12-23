"""`outpost.Reading` as a protobuf message (ADR-0042's amendment of 2026-12-23): what a LEGO sensor gives through its robot's gate, a few named numbers. Written the way
`outpost.Imu` is (imuproto.py, whose table functions this file uses): the table below is the schema, `Reading.proto` beside this file is generated from it (`proto_text()`,
held equal by a test) and the descriptor a viewer decodes with is built from it (`descriptor_set()`).

`kind` is the stream's kind (`range`, `colour`, `touch`), `mode` the sensor's own word for what it measures now, `valid` false where the sensor gave nothing, and `values` the
named numbers, each with its unit and, where the gate names it, a text (a colour's name). A value's `value` is a double; a unit or a text that is absent is left off the wire."""

from outpost_sensor import statsproto
from outpost_sensor.device import ReadingSample
from outpost_sensor.statsproto import BOOL, DOUBLE, INT64, MESSAGE, PACKAGE, STRING

NAME = "Reading"
FILE = "outpost/Reading.proto"

# message -> [(field name, number, type, message type or None, repeated, optional)]
MESSAGES = {
    "Reading": [
        ("header", 1, MESSAGE, "Header", False, False),
        ("kind", 2, STRING, None, False, False),
        ("mode", 3, STRING, None, False, False),
        ("valid", 4, BOOL, None, False, False),
        ("values", 5, MESSAGE, "Value", True, False),
    ],
    "Header": [
        ("stamp", 1, MESSAGE, "Timestamp", False, False),
        ("frame_id", 2, STRING, None, False, False),
    ],
    "Timestamp": [
        ("sec", 1, INT64, None, False, False),
        ("nsec", 2, INT64, None, False, False),
    ],
    "Value": [
        ("name", 1, STRING, None, False, False),
        ("value", 2, DOUBLE, None, False, False),
        ("unit", 3, STRING, None, False, False),
        ("text", 4, STRING, None, False, False),
    ],
}


def proto_text() -> str:
    return statsproto.proto_text(MESSAGES, "readingproto.py")


def descriptor_set() -> bytes:
    return statsproto.descriptor_set(MESSAGES, FILE)


def message(sample: ReadingSample, frame_id: str, kind: str) -> dict:
    ns = sample.device_ns
    return {
        "header": {"stamp": {"sec": ns // 1_000_000_000, "nsec": ns % 1_000_000_000}, "frame_id": frame_id},
        "kind": kind, "mode": sample.mode, "valid": sample.valid,
        "values": [{"name": n, "value": v, "unit": u, "text": t} for n, v, u, t in sample.values],
    }


def encode(sample: ReadingSample, frame_id: str, kind: str) -> bytes:
    """The wire bytes of a sample."""
    return statsproto.encode_message(MESSAGES, NAME, message(sample, frame_id, kind))
