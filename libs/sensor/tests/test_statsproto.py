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

    def test_the_nearest_fields_are_additive_and_round_trip(self):
        self.assertEqual({(m, n): num for m, fields in statsproto.MESSAGES.items() for n, num, *_ in fields if n.startswith("min_")},
                         {("StreamStats", "min_mm"): 6, ("StreamStats", "min_x"): 7, ("StreamStats", "min_y"): 8,
                          ("Region", "min_mm"): 12, ("Region", "min_x"): 13, ("Region", "min_y"): 14})
        message = {"sensor": "cam", "time_ns": 1, "streams": {"depth": {"frames": 3, "drops": 0, "rate_hz": 30.0, "fill": 0.5, "min_mm": 530, "min_x": 12, "min_y": 7}},
                   "regions": [{"id": 1, "stream": "depth", "x0": 0, "y0": 0, "x1": 4, "y1": 4, "pixels": 16, "valid": 3, "fill": 0.1875, "mean_mm": 600.0, "std_mm": 1.0,
                                "min_mm": 540, "min_x": 2, "min_y": 3}]}
        got = decode_sensor_stats(statsproto.encode(message))
        self.assertEqual(got["streams"]["depth"], message["streams"]["depth"])
        self.assertEqual(got["regions"][0], {k: v for k, v in message["regions"][0].items()})

    def test_the_exposure_is_an_additive_optional_field_of_a_stream_and_round_trips(self):
        self.assertEqual({n: (num, kind, opt) for n, num, kind, _, _, opt in statsproto.MESSAGES["StreamStats"] if n == "exposure_us"}, {"exposure_us": (9, statsproto.DOUBLE, True)})
        got = decode_sensor_stats(statsproto.encode({"sensor": "cam", "time_ns": 1, "streams": {"color": {"frames": 3, "drops": 0, "rate_hz": 30.0, "exposure_us": 8000.0}, "depth": {"frames": 3, "drops": 0, "rate_hz": 30.0}}}))
        self.assertEqual(got["streams"]["color"]["exposure_us"], 8000.0)
        self.assertNotIn("exposure_us", got["streams"]["depth"])

    def test_an_old_message_without_them_still_decodes(self):
        old_table = {m: [f for f in fields if not f[0].startswith("min_")] for m, fields in statsproto.MESSAGES.items()}  # the table as it was
        old = {"sensor": "cam", "time_ns": 1, "streams": [{"name": "depth", "frames": 3, "drops": 0, "rate_hz": 30.0, "fill": 0.5}],
               "regions": [{"id": 1, "stream": "depth", "x0": 0, "y0": 0, "x1": 4, "y1": 4, "pixels": 16, "valid": 0, "fill": 0.0}]}
        got = decode_sensor_stats(statsproto.encode_message(old_table, "SensorStats", old))
        self.assertEqual(got["streams"]["depth"], {"frames": 3, "drops": 0, "rate_hz": 30.0, "fill": 0.5})
        self.assertEqual(got["regions"][0], {"id": 1, "stream": "depth", "x0": 0, "y0": 0, "x1": 4, "y1": 4, "pixels": 16, "valid": 0, "fill": 0.0})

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
