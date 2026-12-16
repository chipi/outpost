"""`outpost.SensorStats` as protobuf (ADR-0042 decision 4): the `.proto` is the table's, the descriptor lists the table's fields, and a message written by the
encoder is read back by the wire reader of the tests, which does not use the table."""

import unittest
from pathlib import Path

from outpost_sensor import statsproto

from helpers import _fields, decode_sensor_stats

STATS = {
    "sensor": "cam", "time_ns": 1_765_000_000_123_456_789,
    "streams": {"depth": {"frames": 300, "drops": 3, "rate_hz": 29.5, "fill": 0.875}, "color": {"frames": 301, "drops": 0, "rate_hz": 30.0}},
    "regions": [{"id": 2, "stream": "depth", "x0": 8, "y0": 8, "x1": 24, "y1": 24, "pixels": 256, "valid": 0, "fill": 0.0, "mean_mm": None, "std_mm": None},
                {"id": 3, "stream": "depth", "x0": 30, "y0": 30, "x1": 50, "y1": 40, "pixels": 200, "valid": 200, "fill": 1.0, "mean_mm": 1000.5, "std_mm": 0.25}],
    "fault": {"reason": "RuntimeError: usb transfer timed out", "time_ns": 1_765_000_000_999_000_000},
}


class TestStatsProto(unittest.TestCase):
    def test_the_proto_beside_the_module_is_the_tables(self):
        self.assertEqual((Path(statsproto.__file__).parent / "SensorStats.proto").read_text(), statsproto.proto_text())

    def test_the_descriptor_names_every_message_and_field_of_the_table(self):
        (file,) = [v for f, v in _fields(statsproto.descriptor_set()) if f == 1]
        parts = _fields(file)
        self.assertEqual(([v.decode() for f, v in parts if f == 2], [v.decode() for f, v in parts if f == 12]), (["outpost"], ["proto3"]))
        described = {}
        for f, msg in parts:
            if f != 4:
                continue
            m = _fields(msg)
            name = next(v for g, v in m if g == 1).decode()
            described[name] = [(dict(_fields(v))[1].decode(), dict(_fields(v))[3], dict(_fields(v))[5]) for g, v in m if g == 2]
        self.assertEqual(described, {m: [(n, num, kind) for n, num, kind, *_ in fields] for m, fields in statsproto.MESSAGES.items()})

    def test_a_message_round_trips_through_the_wire_with_optionals_off_when_none(self):
        got = decode_sensor_stats(statsproto.encode(STATS))
        self.assertEqual(got["sensor"], "cam")
        self.assertEqual(got["time_ns"], STATS["time_ns"])
        self.assertEqual(got["streams"], {"depth": {"frames": 300, "drops": 3, "rate_hz": 29.5, "fill": 0.875}, "color": {"frames": 301, "drops": 0, "rate_hz": 30.0}})
        self.assertEqual(got["regions"][0], {"id": 2, "stream": "depth", "x0": 8, "y0": 8, "x1": 24, "y1": 24, "pixels": 256, "valid": 0, "fill": 0.0})
        self.assertEqual(got["regions"][1]["mean_mm"], 1000.5)
        self.assertEqual(got["fault"], STATS["fault"])

    def test_no_fault_and_no_streams_is_a_short_message(self):
        got = decode_sensor_stats(statsproto.encode({"sensor": "c", "time_ns": 1, "streams": {}, "regions": []}))
        self.assertEqual(got, {"sensor": "c", "time_ns": 1, "streams": {}, "regions": []})

    def test_the_readers_own_message_encodes(self):
        from helpers import free_reader

        reader, server = free_reader()
        self.addCleanup(lambda: (server.close(), reader.close()))
        reader.start_streams(["depth", "color"])
        message = reader.stats_message()
        got = decode_sensor_stats(statsproto.encode(message))
        self.assertEqual((got["sensor"], got["time_ns"], sorted(got["streams"])), ("cam", message["time_ns"], ["color", "depth"]))


if __name__ == "__main__":
    unittest.main()
