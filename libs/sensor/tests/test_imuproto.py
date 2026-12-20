"""`outpost.Imu` as protobuf (ADR-0042 decision 8, amended 2026-12-20): the `.proto` is the table's, the descriptor lists the table's fields, and a message written by the
encoder is read back by the wire reader of the tests, which does not use the table. The ROS conventions for what the device does not give are the rest."""

import unittest
from pathlib import Path

from outpost_sensor import imuproto
from outpost_sensor.device import ImuSample

from helpers import _fields, decode_imu

FULL = ImuSample("imu", 7, 5_123_456_789, (0.1, -0.2, -9.81), (0.01, 0.02, 0.5), (20.0, 5.0, -40.0), (0.0, 0.0, 0.25, 0.9682458365518543))
BARE = ImuSample("imu", 8, 5_200_000_000, (0.0, 0.0, -9.8), (0.0, 0.0, 0.0), None, None)


class TestImuProto(unittest.TestCase):
    def test_the_proto_beside_the_module_is_the_tables(self):
        self.assertEqual((Path(imuproto.__file__).parent / "Imu.proto").read_text(), imuproto.proto_text())

    def test_the_descriptor_names_every_message_and_field_of_the_table(self):
        (file,) = [v for f, v in _fields(imuproto.descriptor_set()) if f == 1]
        parts = _fields(file)
        self.assertEqual(([v.decode() for f, v in parts if f == 1], [v.decode() for f, v in parts if f == 2], [v.decode() for f, v in parts if f == 12]),
                         (["outpost/Imu.proto"], ["outpost"], ["proto3"]))
        described = {}
        for f, msg in parts:
            if f != 4:
                continue
            m = _fields(msg)
            described[next(v for g, v in m if g == 1).decode()] = [(dict(_fields(v))[1].decode(), dict(_fields(v))[3], dict(_fields(v))[5], dict(_fields(v))[4]) for g, v in m if g == 2]
        self.assertEqual(described, {m: [(n, num, kind, 3 if rep else 1) for n, num, kind, _, rep, _ in fields] for m, fields in imuproto.MESSAGES.items()})

    def test_a_full_sample_round_trips_with_the_headers_stamp_and_frame(self):
        got = decode_imu(imuproto.encode(FULL, "ph_imu"))
        self.assertEqual((got["device_ns"], got["frame_id"]), (5_123_456_789, "ph_imu"))
        self.assertEqual((got["linear_acceleration"], got["angular_velocity"], got["magnetic_field_ut"]), (FULL.acceleration, FULL.angular_velocity, FULL.magnetic_ut))
        self.assertEqual(got["orientation"], FULL.orientation)
        for key in ("orientation_covariance", "angular_velocity_covariance", "linear_acceleration_covariance"):
            self.assertEqual(got[key], [0.0] * 9, key)  # the device gives none: ROS's "unknown"

    def test_no_orientation_is_ros_minus_one_and_no_magnetic_field_is_off_the_wire(self):
        got = decode_imu(imuproto.encode(BARE, "ph_imu"))
        self.assertEqual(got["orientation_covariance"], [-1.0] + [0.0] * 8)
        self.assertEqual(got["orientation"], (0.0, 0.0, 0.0, 0.0))
        self.assertIsNone(got["magnetic_field_ut"])
        self.assertEqual(got["linear_acceleration"], BARE.acceleration)


if __name__ == "__main__":
    unittest.main()
