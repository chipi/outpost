"""`outpost.Reading` as protobuf (ADR-0042's amendment of 2026-12-23): the `.proto` is the table's, and a message the encoder writes is read back by the wire reader of the
tests, which does not use the table."""

import unittest
from pathlib import Path

from outpost_sensor import readingproto
from outpost_sensor.device import ReadingSample

from helpers import decode_reading


class TestReadingProto(unittest.TestCase):
    def test_the_proto_beside_the_module_is_the_tables(self):
        self.assertEqual((Path(readingproto.__file__).parent / "Reading.proto").read_text(), readingproto.proto_text())

    def test_a_reading_round_trips_with_its_values_in_order(self):
        sample = ReadingSample("range4", 7, 1_765_000_000_123_456_789, "US-DIST-CM", True, (("distance", 123.4, "cm", None),))
        got = decode_reading(readingproto.encode(sample, "robot_range4", "range"))
        self.assertEqual(got, {"device_ns": 1_765_000_000_123_456_789, "frame_id": "robot_range4", "kind": "range", "mode": "US-DIST-CM", "valid": True,
                               "values": [{"name": "distance", "value": 123.4, "unit": "cm", "text": None}]})

    def test_a_text_value_and_a_reading_that_is_not_valid_are_said(self):
        sample = ReadingSample("colour3", 1, 5, "", False, (("colour_id", 5.0, None, "red"),))
        got = decode_reading(readingproto.encode(sample, "r_colour3", "colour"))
        self.assertEqual((got["valid"], got["mode"], got["values"]), (False, "", [{"name": "colour_id", "value": 5.0, "unit": None, "text": "red"}]))

    def test_a_reading_with_no_value_is_a_header_and_its_kind(self):
        got = decode_reading(readingproto.encode(ReadingSample("range4", 1, 0, "US-DIST-CM", False, ()), "r_range4", "range"))
        self.assertEqual((got["valid"], got["values"]), (False, []))


if __name__ == "__main__":
    unittest.main()
