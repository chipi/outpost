"""`outpost.Imu`, the message of a sensor's `/<sensor>/imu` channel (ADR-0042's amendment of 2026-12-20, RFC-0042's amendment of 2026-12-22, A8).

libs/sensor writes it (`outpost_sensor/imuproto.py`, `Imu.proto`) and imports nothing of the repository, so this is a copy of its table, built with
sensorstats.py's functions; `tests/test_phone_channels.py` loads that file by path and holds the descriptor set, the `.proto` text and the table equal,
byte for byte. Change one and the test fails until the other is changed.
"""

# Never load this file's descriptor into one DescriptorPool with another channel's: each defines outpost.Header, outpost.Timestamp and the rest (duplicate symbols); every channel has its own schema.
from runfile import sensorstats
from runfile.sensorstats import DOUBLE, INT64, MESSAGE, STRING

NAME = "Imu"
FILE = "outpost/Imu.proto"

# message -> [(field name, number, type, message type or None, repeated, optional)]
MESSAGES = {
    "Imu": [
        ("header", 1, MESSAGE, "Header", False, False),
        ("orientation", 2, MESSAGE, "Quaternion", False, False),
        ("orientation_covariance", 3, DOUBLE, None, True, False),
        ("angular_velocity", 4, MESSAGE, "Vector3", False, False),
        ("angular_velocity_covariance", 5, DOUBLE, None, True, False),
        ("linear_acceleration", 6, MESSAGE, "Vector3", False, False),
        ("linear_acceleration_covariance", 7, DOUBLE, None, True, False),
        ("magnetic_field_ut", 8, MESSAGE, "Vector3", False, False),
    ],
    "Header": [
        ("stamp", 1, MESSAGE, "Timestamp", False, False),
        ("frame_id", 2, STRING, None, False, False),
    ],
    "Timestamp": [
        ("sec", 1, INT64, None, False, False),
        ("nsec", 2, INT64, None, False, False),
    ],
    "Vector3": [
        ("x", 1, DOUBLE, None, False, False),
        ("y", 2, DOUBLE, None, False, False),
        ("z", 3, DOUBLE, None, False, False),
    ],
    "Quaternion": [
        ("x", 1, DOUBLE, None, False, False),
        ("y", 2, DOUBLE, None, False, False),
        ("z", 3, DOUBLE, None, False, False),
        ("w", 4, DOUBLE, None, False, False),
    ],
}


def proto_text() -> str:
    return sensorstats.proto_text(MESSAGES, "imuproto.py")


def descriptor_set() -> bytes:
    return sensorstats.descriptor_set(MESSAGES, FILE)


def decode(data: bytes) -> dict:
    return sensorstats.decode(data, MESSAGES, FILE, NAME)
