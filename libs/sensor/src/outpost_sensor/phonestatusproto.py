"""`outpost.PhoneStatus` as a protobuf message (ADR-0042's amendment of 2026-12-20, the fourth channel `/<name>/phone_status`): the phone's own state as its `status`
message gives it (apps/phone/WIRE.md), recorded so the onboard-computer evaluation (RFC-0047 section 9) can read what the phone was doing while a run went. Written the way
`outpost.Imu` is (imuproto.py, which uses statsproto.py's table functions): the table below is the schema, `PhoneStatus.proto` beside this file is generated from it
(`proto_text()`, held equal by a test) and the descriptor a viewer decodes with is built from it (`descriptor_set()`).

The values are the wire's: `thermal` and `tracking` are its names as text, `battery` is a fraction of full, `cpu_pct` is percent of one core summed over cores, and `streams` is
a repeated message (a map field would need a generated entry type) of the type's name, the rate the phone measured and the messages it dropped. The battery, the charging state
and the reason are `optional`: a phone that does not say leaves them off the wire, which a zero would not (an empty battery and a phone not charging are readings). The header's
stamp is the message's `t_ns`, the phone's clock."""

from outpost_sensor import statsproto
from outpost_sensor.statsproto import BOOL, DOUBLE, INT64, MESSAGE, PACKAGE, STRING

NAME = "PhoneStatus"
FILE = "outpost/PhoneStatus.proto"

# message -> [(field name, number, type, message type or None, repeated, optional)]
MESSAGES = {
    "PhoneStatus": [
        ("header", 1, MESSAGE, "Header", False, False),
        ("thermal", 2, STRING, None, False, False),
        ("battery", 3, DOUBLE, None, False, True),
        ("charging", 4, BOOL, None, False, True),
        ("cpu_pct", 5, DOUBLE, None, False, False),
        ("streams", 6, MESSAGE, "StreamStatus", True, False),
        ("tracking", 7, STRING, None, False, False),
        ("reason", 8, STRING, None, False, True),
    ],
    "Header": [
        ("stamp", 1, MESSAGE, "Timestamp", False, False),
        ("frame_id", 2, STRING, None, False, False),
    ],
    "Timestamp": [
        ("sec", 1, INT64, None, False, False),
        ("nsec", 2, INT64, None, False, False),
    ],
    "StreamStatus": [
        ("name", 1, STRING, None, False, False),
        ("rate_hz", 2, DOUBLE, None, False, False),
        ("drops", 3, INT64, None, False, False),
    ],
}


def proto_text() -> str:
    return statsproto.proto_text(MESSAGES, "phonestatusproto.py")


def descriptor_set() -> bytes:
    return statsproto.descriptor_set(MESSAGES, FILE)


def message(status: dict, frame_id: str) -> dict:
    """The values of a `status` message (the wire's header, as the driver keeps it) as the table's fields."""
    ns = status["t_ns"]
    return {
        "header": {"stamp": {"sec": ns // 1_000_000_000, "nsec": ns % 1_000_000_000}, "frame_id": frame_id},
        "thermal": status["thermal"], "battery": status.get("battery"), "charging": status.get("charging"), "cpu_pct": status["cpu_pct"],
        "streams": [{"name": n, "rate_hz": v["rate_hz"], "drops": v["drops"]} for n, v in status["streams"].items()],
        "tracking": status["tracking"], "reason": status.get("reason"),
    }


def encode(status: dict, frame_id: str) -> bytes:
    """The wire bytes of a status message."""
    return statsproto.encode_message(MESSAGES, NAME, message(status, frame_id))
