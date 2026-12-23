"""The reader end to end with the fake device: frames reach the Foxglove channels, the stats report
the injected drops, and a connection's region comes back in the stats channel."""

import json
import time
import unittest



import io

import numpy as np
from PIL import Image

from helpers import FoxgloveClient, Rpc, decode_camera_calibration, decode_compressed_image, decode_raw_image, decode_sensor_stats, free_reader

FPS = 30


class TestReaderEndToEnd(unittest.TestCase):
    def test_frames_reach_the_channels_and_stats_report_the_drops(self):
        dropped = {3, 4, 9}
        reader, server = free_reader(drop={"depth": dropped}, fps=FPS)
        rpc = Rpc(server.port)
        ws = FoxgloveClient(reader.ws_port)
        self.addCleanup(lambda: (ws.close(), rpc.close(), server.close(), reader.close()))
        fake = reader.device
        topics = ["/cam/depth", "/cam/color", "/cam/calibration", "/cam/stats"]
        ws.subscribe(*topics)
        schemas = {c["topic"]: c for c in ws.channels.values()}
        self.assertEqual(schemas["/cam/depth"]["schemaName"], "foxglove.RawImage")
        self.assertEqual(schemas["/cam/color"]["schemaName"], "foxglove.CompressedImage")  # decision 8
        self.assertEqual(schemas["/cam/calibration"]["schemaName"], "foxglove.CameraCalibration")
        self.assertEqual((schemas["/cam/stats"]["encoding"], schemas["/cam/stats"]["schemaName"], schemas["/cam/stats"]["schemaEncoding"]),
                         ("protobuf", "outpost.SensorStats", "protobuf"))  # decision 4: protobuf, as the record is

        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["depth", "color"])
        # (8, 8)-(24, 24) is the fake's hole; (30, 30)-(50, 40) is wall
        hole = rpc.call("stats.region", stream="depth", x0=8, y0=8, x1=24, y1=24)["result"]["id"]

        depth, color, calib, stats = [], [], [], []
        deadline = time.monotonic() + 1.2
        while time.monotonic() < deadline or not stats:
            kind, *rest = ws.next(2.0)
            if kind != "data":
                continue
            topic, stamp, payload = rest
            {"/cam/depth": depth, "/cam/color": color, "/cam/calibration": calib, "/cam/stats": stats}[topic].append(payload)

        self.assertGreater(len(depth), 10)
        self.assertGreater(len(color), 10)
        for payload in depth:
            img = decode_raw_image(payload)
            seq = round(img["device_ns"] * FPS / 1e9)
            self.assertNotIn(seq, dropped)
            self.assertEqual((img["width"], img["height"], img["encoding"], img["step"]), (64, 48, "16UC1", 128))
            self.assertEqual(img["frame_id"], "cam_depth")
            self.assertEqual(img["data"], fake.depth(seq).tobytes())
        for payload in color:
            img = decode_compressed_image(payload)
            seq = round(img["device_ns"] * FPS / 1e9)
            self.assertEqual((img["format"], img["frame_id"], img["data"][:3]), ("jpeg", "cam_color", b"\xff\xd8\xff"))
            decoded = np.asarray(Image.open(io.BytesIO(img["data"])).convert("RGB"), dtype=int)
            self.assertEqual(decoded.shape, (48, 64, 3))
            self.assertLess(np.abs(decoded - fake.color(seq).astype(int)).mean(), 20)  # lossy, and the same picture
        self.assertTrue(calib)

        last = decode_sensor_stats(stats[-1])
        self.assertEqual(last["sensor"], "cam")
        self.assertEqual(last["streams"]["depth"]["drops"], len(dropped))
        self.assertEqual(last["streams"]["color"]["drops"], 0)
        self.assertGreater(last["streams"]["depth"]["rate_hz"], 15)
        self.assertAlmostEqual(last["streams"]["depth"]["fill"], 1 - 256 / (64 * 48), places=5)  # the message rounds to 6 digits
        self.assertNotIn("fill", last["streams"]["color"])
        (region,) = last["regions"]
        self.assertEqual((region["id"], region["stream"], region["pixels"], region["valid"]), (hole, "depth", 256, 0))
        self.assertNotIn("mean_mm", region)  # no reading: the optional field is off the wire

    def test_a_region_on_the_wall_reads_the_walls_distance(self):
        reader, server = free_reader(wall_mm=1500, noise_mm=0.0)
        rpc = Rpc(server.port)
        self.addCleanup(lambda: (rpc.close(), server.close(), reader.close()))
        rpc.call("stats.region", stream="depth", x0=30, y0=30, x1=50, y1=40)
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["depth"])
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            msg = reader.stats_message()
            if msg["regions"]:
                break
            time.sleep(0.05)
        (region,) = msg["regions"]
        self.assertEqual((region["mean_mm"], region["std_mm"], region["fill"], region["pixels"]), (1500.0, 0.0, 1.0, 200))

    def test_only_the_named_streams_run_and_stopping_clears_them(self):
        reader, server = free_reader()
        self.addCleanup(lambda: (server.close(), reader.close()))
        reader.start_streams(["depth"])
        time.sleep(0.3)
        self.assertEqual(list(reader.stats_message()["streams"]), ["depth"])
        reader.stop_streams()
        self.assertEqual(reader.stats_message()["streams"], {})

    def test_the_colour_stream_states_the_frames_exposure_and_the_depth_stream_does_not(self):
        reader, server = free_reader(fps=FPS)
        self.addCleanup(lambda: (server.close(), reader.close()))
        reader.start_streams(["depth", "color"])
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and "exposure_us" not in reader.stats_message()["streams"].get("color", {}):
            time.sleep(0.02)
        streams = reader.stats_message()["streams"]
        self.assertEqual(streams["color"]["exposure_us"], reader.device.exposure_us)
        self.assertNotIn("exposure_us", streams["depth"])
        self.assertEqual(decode_sensor_stats(reader.face._stats.encode(reader.stats_message()))["streams"]["color"]["exposure_us"], float(reader.device.exposure_us))

    def test_a_stream_kept_through_a_partial_stop_is_not_charged_a_gap_for_a_counter_that_jumped_on_the_restart(self):
        reader, server = free_reader(fps=FPS, restart_jump=500)
        self.addCleanup(lambda: (server.close(), reader.close()))
        reader.start_streams(["depth", "color"])
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and reader.stats_message()["streams"].get("color", {}).get("frames", 0) < 3:
            time.sleep(0.02)
        reader.stop_streams(["depth"])
        before = reader.stats_message()["streams"]["color"]["frames"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and reader.stats_message()["streams"]["color"]["frames"] < before + 3:
            time.sleep(0.02)
        color = reader.stats_message()["streams"]["color"]
        self.assertGreaterEqual(color["frames"], before + 3)
        self.assertEqual(color["drops"], 0)

    def test_a_setting_that_restarts_the_streams_resets_their_baseline_too(self):
        reader, server = free_reader(fps=FPS, restart_jump=500)
        self.addCleanup(lambda: (server.close(), reader.close()))
        device = reader.device
        original = device.apply

        def apply_with_restart(values):  # a device that rebuilds its pipeline for a setting, as the OAK does for the stereo preset
            original(values)
            device.start(list(device._names))
            return True

        device.apply = apply_with_restart
        reader.start_streams(["depth"])
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and reader.stats_message()["streams"]["depth"]["frames"] < 3:
            time.sleep(0.02)
        reader.apply_settings({"fake.noise_mm": 1.0})
        before = reader.stats_message()["streams"]["depth"]["frames"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and reader.stats_message()["streams"]["depth"]["frames"] < before + 3:
            time.sleep(0.02)
        self.assertEqual(reader.stats_message()["streams"]["depth"]["drops"], 0)

    def test_close_releases_the_device(self):
        reader, server = free_reader()
        server.close()
        reader.start_streams(["depth"])
        reader.close()
        self.assertFalse(reader.device._opened)
        self.assertEqual(reader.device._names, [])


if __name__ == "__main__":
    unittest.main()


class TestCalibrationChannel(unittest.TestCase):
    """ADR-0042 decision 8: `/<sensor>/calibration` carries the sensor's calibration, one message for each image stream with its frame_id, and the
    device's own distortion model, coefficients and rectification rotation: the fake's are not zero, so a constant in the face would be caught."""

    def test_each_image_stream_has_its_own_message_with_the_devices_lens(self):
        reader, server = free_reader()
        rpc = Rpc(server.port)
        ws = FoxgloveClient(reader.ws_port)
        self.addCleanup(lambda: (ws.close(), rpc.close(), server.close(), reader.close()))
        ws.subscribe("/cam/calibration")
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["depth", "color"])
        seen = {}
        deadline = time.monotonic() + 5
        while len(seen) < 2 and time.monotonic() < deadline:
            kind, *rest = ws.next(2.0)
            if kind == "data":
                message = decode_camera_calibration(rest[2])
                seen[message["frame_id"]] = message
        self.assertEqual(sorted(seen), ["cam_color", "cam_depth"])
        for stream in ("depth", "color"):
            k = reader.device.intrinsics(stream)
            m = seen[f"cam_{stream}"]
            self.assertEqual((m["distortion_model"], m["D"], m["R"]), (k.distortion_model, list(k.distortion), list(k.rotation)))
            self.assertEqual((m["K"][0], m["K"][4], m["K"][2], m["K"][5]), (k.fx, k.fy, k.cx, k.cy))
        self.assertNotEqual(seen["cam_depth"]["D"], seen["cam_color"]["D"])
        self.assertNotEqual(seen["cam_color"]["R"], [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0])

    def test_a_device_that_does_not_say_publishes_no_model_no_coefficients_and_the_identity(self):
        from outpost_sensor.device import Intrinsics
        from outpost_sensor.stream import camera_calibration

        m = camera_calibration("cam", "depth", Intrinsics(64, 48, 60.0, 60.0, 32.0, 24.0))
        d = decode_camera_calibration(m.encode())
        self.assertEqual((d["distortion_model"], d["D"], d["R"]), ("", [], [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]))

    def test_intrinsics_refuse_coefficients_without_a_model_and_a_rotation_of_the_wrong_size(self):
        from outpost_sensor.device import Intrinsics

        with self.assertRaises(ValueError):
            Intrinsics(1, 1, 1.0, 1.0, 0.0, 0.0, None, (0.1,))
        with self.assertRaises(ValueError):
            Intrinsics(1, 1, 1.0, 1.0, 0.0, 0.0, "pinhole")
        with self.assertRaises(ValueError):
            Intrinsics(1, 1, 1.0, 1.0, 0.0, 0.0, "plumb_bob", (0.1,), (1.0, 0.0))
