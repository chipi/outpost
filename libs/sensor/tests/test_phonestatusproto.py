"""`outpost.PhoneStatus` as protobuf (ADR-0042's amendment of 2026-12-20, the fourth channel): the `.proto` is the table's, the descriptor lists the table's fields, and a
message written by the encoder is read back by the wire reader of the tests, which does not use the table. The phone's absent values (the battery, the charging state, the
reason) are off the wire, never a zero that reads as a reading."""

import unittest
from pathlib import Path

from outpost_sensor import phonestatusproto

from helpers import _fields, decode_phone_status

FULL = {"type": "status", "seq": 4, "t_ns": 5_123_456_789, "thermal": "fair", "battery": 0.5, "charging": True, "cpu_pct": 120.5,
        "streams": {"imu": {"rate_hz": 50.0, "drops": 0}, "pose": {"rate_hz": 9.5, "drops": 3}}, "tracking": "limited", "reason": "excessive_motion"}
BARE = {"type": "status", "seq": 5, "t_ns": 6_000_000_000, "thermal": "nominal", "battery": None, "charging": None, "cpu_pct": 0.0, "streams": {}, "tracking": "normal", "reason": None}


class TestPhoneStatusProto(unittest.TestCase):
    def test_the_proto_beside_the_module_is_the_tables(self):
        self.assertEqual((Path(phonestatusproto.__file__).parent / "PhoneStatus.proto").read_text(), phonestatusproto.proto_text())

    def test_the_descriptor_names_every_message_and_field_of_the_table(self):
        (file,) = [v for f, v in _fields(phonestatusproto.descriptor_set()) if f == 1]
        parts = _fields(file)
        self.assertEqual(([v.decode() for f, v in parts if f == 1], [v.decode() for f, v in parts if f == 2], [v.decode() for f, v in parts if f == 12]),
                         (["outpost/PhoneStatus.proto"], ["outpost"], ["proto3"]))
        described = {}
        for f, msg in parts:
            if f != 4:
                continue
            m = _fields(msg)
            described[next(v for g, v in m if g == 1).decode()] = [(dict(_fields(v))[1].decode(), dict(_fields(v))[3], dict(_fields(v))[5], dict(_fields(v))[4]) for g, v in m if g == 2]
        self.assertEqual(described, {m: [(n, num, kind, 3 if rep else 1) for n, num, kind, _, rep, _ in fields] for m, fields in phonestatusproto.MESSAGES.items()})

    def test_the_table_names_the_wires_values(self):
        names = [f[0] for f in phonestatusproto.MESSAGES["PhoneStatus"]]
        self.assertEqual(names, ["header", "thermal", "battery", "charging", "cpu_pct", "streams", "tracking", "reason"])

    def test_a_full_status_round_trips_with_the_headers_stamp_from_the_phones_clock(self):
        got = decode_phone_status(phonestatusproto.encode(FULL, "ph_phone"))
        self.assertEqual(got, {"device_ns": 5_123_456_789, "frame_id": "ph_phone", "thermal": "fair", "battery": 0.5, "charging": True, "cpu_pct": 120.5,
                               "streams": {"imu": {"rate_hz": 50.0, "drops": 0}, "pose": {"rate_hz": 9.5, "drops": 3}}, "tracking": "limited", "reason": "excessive_motion"})

    def test_absent_battery_charging_and_reason_are_off_the_wire_and_a_charging_false_is_not_absent(self):
        got = decode_phone_status(phonestatusproto.encode(BARE, "ph_phone"))
        self.assertEqual((got["battery"], got["charging"], got["reason"]), (None, None, None))
        self.assertEqual((got["cpu_pct"], got["streams"]), (0.0, {}))
        got = decode_phone_status(phonestatusproto.encode({**BARE, "battery": 0.0, "charging": False}, "ph_phone"))
        self.assertEqual((got["battery"], got["charging"]), (0.0, False))  # an empty battery and a phone not charging are readings


if __name__ == "__main__":
    unittest.main()
