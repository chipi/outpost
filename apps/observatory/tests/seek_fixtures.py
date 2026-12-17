"""The sensor messages a seek-path fixture is made of, shared by test_stream_routes.py and make_seek_fixture.py."""

import random

from helpers import T0_NS
from runfile import schemas, sensorstats

DEVICE_S = 1_000.0                    # the device's clock: unrelated to the log time, as the recorded messages carry it


def image(i: int, rng: random.Random, size: int = 40_000) -> bytes:
    msg = schemas.message_class("CompressedImage")()
    msg.timestamp.seconds, msg.timestamp.nanos = int(DEVICE_S) + i, 123
    msg.frame_id, msg.format, msg.data = "cam", "jpeg", rng.randbytes(size)      # random bytes do not compress: the chunks fill
    return msg.SerializeToString()


def raw_image(i: int, rng: random.Random, width: int = 64, height: int = 48) -> bytes:
    """A 16UC1 depth image, millimetres."""
    msg = schemas.message_class("RawImage")()
    msg.timestamp.seconds, msg.timestamp.nanos = int(DEVICE_S) + i, 123
    msg.frame_id, msg.encoding, msg.width, msg.height, msg.step = "cam_depth", "16UC1", width, height, width * 2
    msg.data = rng.randbytes(width * height * 2)
    return msg.SerializeToString()


def calibration(i: int) -> bytes:
    m = schemas.message_class("CameraCalibration")()
    m.frame_id, m.width, m.height = f"cam-{i}", 640, 400
    return m.SerializeToString()


def stats(i: int) -> bytes:
    msg = sensorstats.message_class()()
    msg.sensor, msg.time_ns = "cam", 5_000 + i
    s = msg.streams.add()
    s.name, s.frames, s.drops, s.rate_hz, s.fill = "color", 30 + i, i, 29.9, 0.5
    return msg.SerializeToString()


def sensor(topic, schema, data, **kw):
    return {"topic": topic, "schema": schema, "data": data, **kw}


def at_ns(t):
    return T0_NS + round(t * 1e9)
