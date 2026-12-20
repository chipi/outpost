"""`outpost.Imu` as a protobuf message (ADR-0042 decision 8, amended 2026-12-20): ROS's sensor_msgs/Imu (a header, the orientation, the angular velocity and the
linear acceleration, each with a covariance) with the magnetic field beside it, which ROS keeps in another message. Written the way `outpost.SensorStats` is
(statsproto.py, whose table functions this file uses): the table below is the schema, `Imu.proto` beside this file is generated from it (`proto_text()`, held
equal by a test) and the descriptor a viewer decodes with is built from it (`descriptor_set()`).

Units are ROS's: metres per second squared, radians per second; the field is in microtesla (`magnetic_field_ut`), not ROS's tesla, and its name says so.
The covariances are what the device does not give: all zeros ("unknown" in ROS), except `orientation_covariance[0]`, which is -1 where the device gave no
orientation (ROS's convention: the orientation is then to be ignored). A device that gives no magnetic field leaves the field off the wire."""

from outpost_sensor import statsproto
from outpost_sensor.device import ImuSample
from outpost_sensor.statsproto import DOUBLE, INT64, MESSAGE, STRING, PACKAGE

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

UNKNOWN = [0.0] * 9


def proto_text() -> str:
    return statsproto.proto_text(MESSAGES, "imuproto.py")


def descriptor_set() -> bytes:
    return statsproto.descriptor_set(MESSAGES, FILE)


def message(sample: ImuSample, frame_id: str) -> dict:
    """The values of a sample as the table's fields: the header stamps the device's clock; an orientation the device did not give is the zero quaternion
    and the covariance's -1."""
    vec = lambda v: dict(zip("xyz", v))
    ns = sample.device_ns
    return {
        "header": {"stamp": {"sec": ns // 1_000_000_000, "nsec": ns % 1_000_000_000}, "frame_id": frame_id},
        "orientation": dict(zip("xyzw", sample.orientation)) if sample.orientation is not None else {"x": 0.0, "y": 0.0, "z": 0.0, "w": 0.0},
        "orientation_covariance": list(UNKNOWN) if sample.orientation is not None else [-1.0] + [0.0] * 8,
        "angular_velocity": vec(sample.angular_velocity),
        "angular_velocity_covariance": list(UNKNOWN),
        "linear_acceleration": vec(sample.acceleration),
        "linear_acceleration_covariance": list(UNKNOWN),
        **({"magnetic_field_ut": vec(sample.magnetic_ut)} if sample.magnetic_ut is not None else {}),
    }


def encode(sample: ImuSample, frame_id: str) -> bytes:
    """The wire bytes of a sample."""
    return statsproto.encode_message(MESSAGES, NAME, message(sample, frame_id))
