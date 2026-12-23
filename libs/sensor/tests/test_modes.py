"""A mode for each stream (WORKSHOP-FROM-THE-VIEWERS R8, R16: resolution, rate and format): a driver declares the modes it has, `streams.start`
chooses one for each stream, the frames, the calibration and the recording follow it."""

import json
import time
import unittest
from dataclasses import replace

from outpost_sensor.conformance import check_device
from outpost_sensor.device import StreamMode, validate_available_modes
from outpost_sensor.drivers.fake import FakeDevice
from outpost_sensor.reader import Reader

from helpers import FoxgloveClient, decode_camera_calibration, decode_image_annotations, decode_raw_image
from test_control import ControlCase
from test_recorder import RecorderCase, read


class TestDeclaration(unittest.TestCase):
    def test_the_fake_offers_two_modes_for_each_image_stream_and_one_for_detections(self):
        d = FakeDevice()
        d.open()
        avail = d.available_modes()
        self.assertEqual({n: len(v) for n, v in avail.items()}, {"depth": 2, "color": 2, "detections": 1, "model_input": 1})
        self.assertEqual([(m.width, m.height, m.fps) for m in avail["depth"]], [(64, 48, 30), (32, 24, 15)])
        validate_available_modes(d.streams(), avail)

    def test_the_conformance_kit_runs_each_alternate_mode(self):
        check_device(FakeDevice(), timeout=5.0)

    def test_a_declaration_that_breaks_a_rule_is_refused_saying_which(self):
        d = FakeDevice()
        offered = d.streams()
        depth = offered[0]
        cases = {
            "first mode": {**d.available_modes(), "depth": [replace(depth, width=8), depth]},
            "format": {**d.available_modes(), "depth": [depth, replace(depth, width=8, encoding="rgb888")]},
            "kind": {**d.available_modes(), "depth": [depth, replace(depth, kind="image", width=8)]},
            "twice": {**d.available_modes(), "depth": [depth, depth]},
            "size": {**d.available_modes(), "depth": [depth, replace(depth, fps=0)]},
            "missing": {k: v for k, v in d.available_modes().items() if k != "depth"},
            "detections": {**d.available_modes(), "detections": [offered[2], replace(offered[2], width=8)]},
        }
        for label, available in cases.items():
            with self.subTest(label), self.assertRaises(ValueError):
                validate_available_modes(offered, available)

    def test_a_reader_refuses_a_device_whose_declaration_breaks_a_rule(self):
        class Bad(FakeDevice):
            def available_modes(self):
                return {**super().available_modes(), "depth": []}

        with self.assertRaises(ValueError):
            Reader(Bad(), "cam", 0)


class TestChoosingAMode(ControlCase):
    def setUp(self):
        super().setUp()
        self.c = self.client()
        self.c.call("controller.acquire")

    def wait_frame(self, stream, count=3):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            s = self.c.call("stats.compare")["result"]
            if self.reader.stats_message()["streams"].get(stream, {}).get("frames", 0) >= count:
                return
            time.sleep(0.05)
        self.fail(f"no frames of {stream}")

    def test_streams_list_says_which_modes_exist_and_which_one_each_stream_has_now(self):
        r = self.c.call("streams.list")["result"]
        self.assertEqual([m["width"] for m in r["available"]["depth"]], [64, 32])
        self.assertEqual(r["available"]["depth"][0], next(m for m in r["offered"] if m["name"] == "depth"))

    def test_a_chosen_mode_is_what_runs_and_what_is_offered_while_it_runs(self):
        out = self.c.call("streams.start", names=["depth", "color"], modes={"depth": {"width": 32, "height": 24, "fps": 15}})
        self.assertEqual(out["result"]["active"], ["depth", "color"])
        offered = {m["name"]: m for m in self.c.call("streams.list")["result"]["offered"]}
        self.assertEqual((offered["depth"]["width"], offered["depth"]["fps"], offered["color"]["width"]), (32, 15, 64))
        self.wait_frame("depth", 5)
        self.assertEqual(self.reader.latest_frame("depth").data.shape, (24, 32))
        self.assertEqual(self.reader.latest_frame("color").data.shape, (48, 64, 3))
        self.assertEqual(self.reader._intrinsics["depth"].width, 32)
        self.assertEqual(self.reader._intrinsics["depth"].fx, 30.0)  # the lens is the same: its pixels are half as many
        rate = self.reader.stats_message()["streams"]["depth"]["rate_hz"]
        self.assertLess(rate, 20)  # 15, not 30

    def test_starting_again_without_a_mode_is_the_default_again(self):
        self.c.call("streams.start", names=["depth"], modes={"depth": {"width": 32, "height": 24, "fps": 15}})
        self.c.call("streams.start", names=["depth"])
        self.assertEqual(next(m for m in self.c.call("streams.list")["result"]["offered"] if m["name"] == "depth")["width"], 64)

    def test_a_mode_that_is_not_one_of_the_streams_is_refused_naming_the_ones_it_has(self):
        e = self.c.call("streams.start", names=["depth"], modes={"depth": {"width": 100, "height": 24, "fps": 15}})["error"]
        self.assertEqual(e["data"]["code"], "device_error")
        self.assertIn("32 x 24, 15 fps", e["message"])
        self.assertEqual(self.c.call("streams.list")["result"]["active"], [])

    def test_a_mode_for_a_stream_not_started_or_for_detections_or_of_the_wrong_shape_is_refused(self):
        for modes, text in (({"color": {"width": 32, "height": 24, "fps": 15}}, "not among the streams"),
                            ({"detections": {"width": 32, "height": 24, "fps": 15}}, "detections stream")):
            e = self.c.call("streams.start", names=["depth", "detections"], modes=modes)["error"]
            self.assertIn(text, e["message"], modes)
        self.assertEqual(self.c.call("streams.start", names=["depth"], modes=[1])["error"]["code"], -32602)

    def test_a_format_that_is_not_the_modes_is_refused(self):
        e = self.c.call("streams.start", names=["depth"], modes={"depth": {"width": 32, "height": 24, "fps": 15, "encoding": "rgb8"}})["error"]
        self.assertEqual(e["data"]["code"], "device_error")

    def test_a_partial_stop_keeps_the_mode_of_the_stream_that_stays(self):
        self.c.call("streams.start", names=["depth", "color"], modes={"depth": {"width": 32, "height": 24, "fps": 15}})
        self.c.call("streams.stop", names=["color"])
        self.wait_frame("depth", 3)
        self.assertEqual(self.reader.latest_frame("depth").data.shape, (24, 32))

    def test_the_calibration_channel_carries_the_chosen_size_and_the_boxes_follow_the_colour_image(self):
        ws = FoxgloveClient(self.reader.ws_port)
        self.addCleanup(ws.close)
        ws.subscribe("/cam/calibration", "/cam/detections", "/cam/depth")
        self.c.call("streams.start", names=["depth", "color", "detections"], modes={"depth": {"width": 32, "height": 24, "fps": 15}, "color": {"width": 32, "height": 24, "fps": 15}})
        seen, boxes, depth = {}, [], []
        deadline = time.monotonic() + 8
        while (len(seen) < 2 or not boxes or not depth) and time.monotonic() < deadline:
            kind, *rest = ws.next(2.0)
            if kind != "data":
                continue
            topic, _, payload = rest
            if topic == "/cam/calibration":
                m = decode_camera_calibration(payload)
                seen[m["frame_id"]] = m
            elif topic == "/cam/detections":
                boxes.append(decode_image_annotations(payload))
            else:
                depth.append(decode_raw_image(payload))
        self.assertEqual({k: (v["width"], v["height"]) for k, v in seen.items()}, {"cam_depth": (32, 24), "cam_color": (32, 24)})
        self.assertEqual((depth[-1]["width"], depth[-1]["height"]), (32, 24))
        xs = [x for b in boxes for box in b["boxes"] for x, _ in box]
        self.assertTrue(xs and max(xs) <= 32.0, max(xs))  # in the image's pixels: 32 wide, not 64


class TestRecordingsKeepTheMode(RecorderCase):
    def test_the_header_says_what_was_started_and_a_mode_change_during_a_recording_is_refused(self):
        c = self.client()
        c.call("controller.acquire")
        c.call("streams.start", names=["depth"], modes={"depth": {"width": 32, "height": 24, "fps": 15}})
        time.sleep(0.4)
        c.call("record.start", streams=["depth"], decimate_hz=0)
        e = c.call("streams.start", names=["depth"], modes={"depth": {"width": 64, "height": 48, "fps": 30}})["error"]
        self.assertIn("recording is running", e["message"])
        time.sleep(0.6)
        c.call("record.stop")
        (path,) = self.files()
        _, meta, _ = read(path)
        self.assertEqual(json.loads(meta["outpost.recording"]["modes"]), {"depth": {"name": "depth", "kind": "depth_image", "width": 32, "height": 24, "fps": 15, "encoding": "16UC1", "image": None}})


if __name__ == "__main__":
    unittest.main()
