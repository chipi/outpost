"""`outpost.PhoneStatus`, the message of a sensor's `/<sensor>/phone_status` channel (ADR-0042's amendment of 2026-12-20, RFC-0042's amendment of 2026-12-22, A8).

libs/sensor writes it (`outpost_sensor/phonestatusproto.py`, `PhoneStatus.proto`) and imports nothing of the repository, so this is a copy of its table,
built with sensorstats.py's functions; `tests/test_phone_channels.py` loads that file by path and holds the descriptor set, the `.proto` text and the table
equal, byte for byte. Change one and the test fails until the other is changed.
"""

# Never load this file's descriptor into one DescriptorPool with another channel's: each defines outpost.Header, outpost.Timestamp and the rest (duplicate symbols); every channel has its own schema.
from runfile import sensorstats
from runfile.sensorstats import BOOL, DOUBLE, INT64, MESSAGE, STRING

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
    return sensorstats.proto_text(MESSAGES, "phonestatusproto.py")


def descriptor_set() -> bytes:
    return sensorstats.descriptor_set(MESSAGES, FILE)


def decode(data: bytes) -> dict:
    return sensorstats.decode(data, MESSAGES, FILE, NAME)
