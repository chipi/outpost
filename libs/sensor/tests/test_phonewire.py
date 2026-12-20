"""The phone wire's codec (apps/phone/WIRE.md): a round trip per type, and each malformed case
refused with a ValueError that names the field."""

import json
import struct
import unittest

from outpost_sensor import phonewire

INTR = {"fx": 500.0, "fy": 500.0, "cx": 2.0, "cy": 1.5}
JPEG = b"\xff\xd8\xff\xe0jpegbytes\xff\xd9"
HEADERS = {
    "hello": ({"type": "hello", "seq": 0, "t_ns": 1, "wire": 1, "platform": "ios", "model": "iPhone16,1",
               "os": "18.2", "app": "0.1",
               "streams": {"color": {"width": 4, "height": 3, "hz": 30}, "depth": {"width": 4, "height": 3, "hz": 30},
                           "imu": {"hz": 100}}}, b""),
    "color": ({"type": "color", "seq": 0, "t_ns": 2, "width": 4, "height": 3, **INTR}, JPEG),
    "depth": ({"type": "depth", "seq": 0, "t_ns": 3, "width": 4, "height": 3, **INTR}, bytes(24)),
    "depth_confidence": ({"type": "depth_confidence", "seq": 0, "t_ns": 3, "width": 4, "height": 3}, bytes([0, 1, 2] * 4)),
    "imu": ({"type": "imu", "seq": 0, "t_ns": 4, "accel_mps2": [0, 0, -9.81], "gyro_rps": [0, 0, 0.1],
             "mag_ut": None, "attitude_q": [0, 0, 0, 1]}, b""),
    "pose": ({"type": "pose", "seq": 0, "t_ns": 5, "transform": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1],
              "tracking": "limited", "reason": "excessive_motion"}, b""),
    "status": ({"type": "status", "seq": 0, "t_ns": 6, "thermal": "fair", "battery": 0.8, "charging": False, "cpu_pct": 142.5,
                "streams": {"color": {"rate_hz": 14.8, "drops": 2}, "imu": {"rate_hz": 100.0, "drops": 0}},
                "tracking": "limited", "reason": "excessive_motion"}, b""),
}


def refused(header, payload=b"") -> str:
    with unittest.TestCase().assertRaises(ValueError) as cm:
        phonewire.pack(header, payload)
    return str(cm.exception)


class RoundTrip(unittest.TestCase):
    def test_every_type(self):
        self.assertEqual(set(HEADERS), set(phonewire.TYPES))
        for name, (header, payload) in HEADERS.items():
            with self.subTest(name):
                self.assertEqual(phonewire.unpack(phonewire.pack(header, payload)), (header, payload))

    def test_layout_is_length_json_payload(self):
        header, payload = HEADERS["depth"]
        msg = phonewire.pack(header, payload)
        (n,) = struct.unpack(">I", msg[:4])
        self.assertEqual(json.loads(msg[4 : 4 + n]), header)
        self.assertEqual(msg[4 + n :], payload)

    def test_optional_nulls_and_missing_reason(self):
        pose = dict(HEADERS["pose"][0], tracking="normal")
        del pose["reason"]
        self.assertEqual(phonewire.unpack(phonewire.pack(pose))[0], pose)


class Malformed(unittest.TestCase):
    def mutate(self, name, **kw):
        header, payload = HEADERS[name]
        return {**header, **kw}, payload

    def test_fields_are_named(self):
        cases = [
            ("color", {"type": "gps"}, "type"),
            ("color", {"seq": -1}, "seq"),
            ("color", {"seq": True}, "seq"),
            ("color", {"t_ns": "1"}, "t_ns"),
            ("color", {"width": 0}, "width"),
            ("color", {"fx": None}, "fx"),
            ("color", {"cy": float("nan")}, "cy"),
            ("hello", {"wire": 2}, "wire"),
            ("hello", {"platform": "windows"}, "platform"),
            ("hello", {"model": 3}, "model"),
            ("hello", {"streams": []}, "streams"),
            ("hello", {"streams": {"gps": {"hz": 1}}}, "streams"),
            ("hello", {"streams": {"imu": {}}}, "streams.imu.hz"),
            ("hello", {"streams": {"depth": {"hz": 1}}}, "width"),
            ("imu", {"accel_mps2": [0, 0]}, "accel_mps2"),
            ("imu", {"gyro_rps": [0, 0, "x"]}, "gyro_rps"),
            ("imu", {"mag_ut": [1]}, "mag_ut"),
            ("imu", {"attitude_q": [0, 0, 1]}, "attitude_q"),
            ("pose", {"transform": [1] * 15}, "transform"),
            ("pose", {"tracking": "lost"}, "tracking"),
            ("pose", {"reason": 4}, "reason"),
            ("status", {"thermal": "hot"}, "thermal"),
            ("status", {"thermal": None}, "thermal"),
            ("status", {"battery": 1.5}, "battery"),
            ("status", {"battery": -0.1}, "battery"),
            ("status", {"battery": "full"}, "battery"),
            ("status", {"charging": 1}, "charging"),
            ("status", {"cpu_pct": -1}, "cpu_pct"),
            ("status", {"cpu_pct": None}, "cpu_pct"),
            ("status", {"cpu_pct": float("nan")}, "cpu_pct"),
            ("status", {"streams": []}, "streams"),
            ("status", {"streams": {"gps": {"rate_hz": 1, "drops": 0}}}, "streams"),
            ("status", {"streams": {"hello": {"rate_hz": 1, "drops": 0}}}, "streams"),
            ("status", {"streams": {"imu": {"rate_hz": -1, "drops": 0}}}, "streams.imu.rate_hz"),
            ("status", {"streams": {"imu": {"rate_hz": 1, "drops": -1}}}, "drops"),
            ("status", {"streams": {"imu": {"rate_hz": 1}}}, "drops"),
            ("status", {"tracking": "lost"}, "tracking"),
            ("status", {"reason": 4}, "reason"),
        ]
        for name, change, field in cases:
            with self.subTest(name=name, change=change):
                header, payload = self.mutate(name, **change)
                self.assertIn(field, refused(header, payload))

    def test_missing_field_is_named(self):
        header = dict(HEADERS["imu"][0])
        del header["gyro_rps"]
        self.assertIn("gyro_rps", refused(header))

    def test_payload_sizes(self):
        self.assertIn("payload", refused(*self.mutate("depth")[:1], bytes(23)))
        self.assertIn("payload", refused(HEADERS["depth_confidence"][0], bytes(11)))
        self.assertIn("payload", refused(HEADERS["depth_confidence"][0], bytes([3] * 12)))
        self.assertIn("payload", refused(HEADERS["color"][0], b"notajpeg"))
        self.assertIn("payload", refused(HEADERS["imu"][0], b"x"))
        self.assertIn("payload", refused(HEADERS["hello"][0], b"x"))
        self.assertIn("payload", refused(HEADERS["status"][0], b"x"))

    def test_status_optional_nulls_and_empty_streams(self):
        header = {**HEADERS["status"][0], "battery": None, "charging": None, "streams": {}, "tracking": "normal"}
        del header["reason"]
        self.assertEqual(phonewire.unpack(phonewire.pack(header))[0], header)
        header["reason"] = None
        self.assertEqual(phonewire.unpack(phonewire.pack(header))[0], header)

    def test_status_is_startable_and_hello_is_not(self):
        self.assertIn("status", phonewire.STARTABLE)
        self.assertEqual(phonewire.control('{"start": ["status"]}'), ("start", ["status"]))

    def test_header_not_an_object(self):
        self.assertIn("header", refused([1]))

    def test_unpack_framing(self):
        for raw, field in [
            (b"\x00\x00", "message"),
            (struct.pack(">I", 99) + b"{}", "header length"),
            (struct.pack(">I", 2) + b"\xff\xfe", "header"),
            (struct.pack(">I", 3) + b"{x}", "header"),
            (struct.pack(">I", 2) + b"[]", "header"),
            (struct.pack(">I", 8) + b'{"a":NaN', "header"),
        ]:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError) as cm:
                    phonewire.unpack(raw)
                self.assertIn(field, str(cm.exception))

    def test_unpack_validates_the_header(self):
        body = json.dumps({"type": "pose", "seq": 0, "t_ns": 0}).encode()
        with self.assertRaises(ValueError) as cm:
            phonewire.unpack(struct.pack(">I", len(body)) + body)
        self.assertIn("transform", str(cm.exception))

    def test_nan_in_a_header_is_refused_when_packing(self):
        header = dict(HEADERS["imu"][0], accel_mps2=[0, 0, float("inf")])
        self.assertIn("accel_mps2", refused(header))


class Control(unittest.TestCase):
    def test_start_and_stop(self):
        self.assertEqual(phonewire.control('{"start": ["color", "imu"]}'), ("start", ["color", "imu"]))
        self.assertEqual(phonewire.control('{"stop": []}'), ("stop", []))

    def test_refused(self):
        for raw, field in [
            ("nope", "control"),
            ('{"go": ["imu"]}', "control"),
            ('{"start": ["imu"], "stop": []}', "control"),
            ('{"start": "imu"}', "start"),
            ('{"start": ["hello"]}', "start"),
            ('{"stop": ["gps"]}', "stop"),
        ]:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError) as cm:
                    phonewire.control(raw)
                self.assertIn(field, str(cm.exception))


if __name__ == "__main__":
    unittest.main()
