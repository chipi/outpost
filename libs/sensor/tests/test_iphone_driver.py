"""The `iphone` driver against the phone simulator (tests/phone_sim.py, which speaks apps/phone/WIRE.md): it opens at an address, the hello maps to the device's identity
and capabilities, each started stream arrives with the phone's clock as `device_ns`, the reader publishes the five channels (decoded here from what a Foxglove client
receives, as the other stream tests do) and records them, a stop stops, a dropped connection is the reader's fault with a reason, and `outpost-sensor check` passes."""

import contextlib
import io
import json
import math
import re
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path

import numpy as np
from mcap.reader import make_reader
from PIL import Image
from websockets.sync.server import serve

from outpost_sensor import cli, phonewire, registry
from outpost_sensor.device import DeviceError, base_kind, canonical_hash, validate_available_modes, validate_origins
from outpost_sensor.drivers.iphone import IPhoneDevice, IPhoneDriver
from outpost_sensor.reader import Reader
from outpost_sensor.stream import rotation_quaternion
from outpost_sensor.vocabulary import validate_capabilities

from helpers import FoxgloveClient, Rpc, decode_imu, decode_phone_status, decode_pose_in_frame, decode_raw_image, decode_compressed_image
from phone_sim import COLOR, DEPTH, PhoneSim

ALL = ["color", "depth", "depth_confidence", "imu", "pose"]


def address(sim: PhoneSim) -> str:
    return f"127.0.0.1:{sim.port}"


def wait_for(test, condition, what, seconds=5):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and not condition():
        time.sleep(0.02)
    test.assertTrue(condition(), what)


class Base(unittest.TestCase):
    def sim(self, **kw) -> PhoneSim:
        sim = PhoneSim(**kw).__enter__()
        self.addCleanup(sim.__exit__, None, None, None)
        return sim

    def device(self, sim: PhoneSim) -> IPhoneDevice:
        device = IPhoneDevice(address(sim))
        device.open()
        self.addCleanup(device.close)
        return device

    def reader(self, sim: PhoneSim, **kw):
        # the control seam is what a controller uses to start streams and a recording: the reader starts nothing itself
        from outpost_sensor.control import ControlServer

        reader = Reader(IPhoneDevice(address(sim)), "ph", 0, **kw)
        server = ControlServer(reader, 0)
        rpc = Rpc(server.port)
        self.addCleanup(lambda: (rpc.close(), server.close(), reader.close()))
        return reader, rpc


class TestDeclaration(Base):
    def test_it_is_registered_and_lists_no_device_and_says_why(self):
        entry = registry.discover(only="iphone")["iphone"]
        self.assertEqual((entry.status, entry.driver.hardware), ("ok", True))
        self.assertEqual(entry.driver.detect(), [])
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(["list", "--device", "iphone"])
        self.assertEqual(code, 1)
        self.assertIn("lists no device", err.getvalue())
        self.assertIn("--serial HOST:PORT", err.getvalue())

    def test_a_serial_that_is_not_an_address_is_refused_saying_so(self):
        for bad in ("nope", "127.0.0.1", "127.0.0.1:0", "127.0.0.1:99999", ":80", "http://h:80"):
            with self.subTest(bad), self.assertRaisesRegex(registry.DriverUnavailable, "HOST:PORT"):
                registry.find("iphone", bad)
        self.assertIsInstance(registry.find("iphone", "192.168.1.20:8765"), IPhoneDevice)
        self.assertIsInstance(registry.find("iphone", "[::1]:8765"), IPhoneDevice)
        with self.assertRaisesRegex(registry.DriverUnavailable, "--serial HOST:PORT"):
            registry.find("iphone")

    def test_the_hello_maps_to_the_identity_the_capabilities_and_the_modes(self):
        device = self.device(self.sim())
        ident = device.identity()
        self.assertEqual((ident.maker, ident.model, ident.firmware, ident.serial), ("Apple", "iPhone16,1 (sim)", "18.2", device.serial))
        self.assertEqual([m.to_dict() for m in device.streams()], [
            {"name": "color", "kind": "image", "width": COLOR[0], "height": COLOR[1], "fps": 33, "encoding": "jpeg", "image": None},
            {"name": "depth", "kind": "depth_image", "width": DEPTH[0], "height": DEPTH[1], "fps": 33, "encoding": "16UC1", "image": None},
            {"name": "depth_confidence", "kind": "depth_confidence", "width": DEPTH[0], "height": DEPTH[1], "fps": 33, "encoding": "mono8", "image": None},
            {"name": "imu", "kind": "imu", "width": 0, "height": 0, "fps": 100, "encoding": "outpost.Imu", "image": None},
            {"name": "pose", "kind": "odometry", "width": 0, "height": 0, "fps": 50, "encoding": "foxglove.PoseInFrame", "image": None},
        ])
        validate_available_modes(device.streams(), device.available_modes())
        caps = device.capabilities()
        self.assertEqual(caps, {"identity.maker": "Apple", "identity.model": "iPhone16,1 (sim)", "identity.serial": device.serial, "firmware.version": "18.2",
                                "depth.confidence": True, "imu.rate_hz": 100, "odometry.source": "visual", "odometry.rate_hz": 50})
        validate_capabilities(caps, sorted({base_kind(m.kind) for m in device.streams()}))
        validate_origins(caps, device.capability_origins())
        self.assertEqual(set(device.capability_origins().values()), {"device"})
        self.assertEqual(device.calibration(), ({}, canonical_hash({})))  # a phone has no calibration to read; the lens is in each image message
        self.assertIn("named by the address", device.found_by)
        self.assertEqual(device.link().to_dict(), {"kind": "network", "usb_speed": None, "port_path": None, "through_hub": None, "address": device.serial})

    def test_a_hello_of_another_wire_is_refused_naming_it(self):
        def handler(ws):
            header = json.dumps({"type": "hello", "seq": 0, "t_ns": 1, "wire": 2, "platform": "ios", "model": "m", "os": "1", "app": "a", "streams": {}}).encode()
            ws.send(struct.pack(">I", len(header)) + header)
            time.sleep(1)

        server = serve(handler, "127.0.0.1", 0)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with self.assertRaises(DeviceError) as ctx:
            IPhoneDevice(f"127.0.0.1:{server.socket.getsockname()[1]}").open()
        self.assertIn("wire: expected 1, got 2", str(ctx.exception))

    def test_a_phone_that_is_not_there_is_a_device_error_naming_the_address(self):
        with self.assertRaisesRegex(DeviceError, "cannot connect to the phone at 127.0.0.1:1"):
            IPhoneDevice("127.0.0.1:1").open()


class TestDriverStreams(Base):
    def test_every_stream_arrives_with_the_phones_clock_its_sequence_and_the_sizes(self):
        sim = self.sim()
        device = self.device(sim)
        wire = []
        recv = device._ws.recv
        device._ws.recv = lambda *a, **k: wire.append(phonewire.unpack(m := recv(*a, **k))[0]) or m  # what the phone said, beside what the driver made of it
        device.start(ALL)
        got = {n: [] for n in ALL}
        deadline = time.monotonic() + 10
        while any(len(v) < 4 for v in got.values()) and time.monotonic() < deadline:
            f = device.read(0.1)
            if f is not None:
                got[f.stream].append(f)
        self.assertTrue(all(len(v) >= 4 for v in got.values()), {n: len(v) for n, v in got.items()})
        said = {(h["type"], h["seq"]): h["t_ns"] for h in wire}
        for n, frames in got.items():
            self.assertEqual([f.sequence for f in frames], list(range(len(frames))), f"{n}: the phone's seq")
            for f in frames:
                self.assertEqual(f.device_ns, said[(n, f.sequence)], f"{n} #{f.sequence}: device_ns is the header's t_ns")
        self.assertGreater(got["imu"][0].device_ns, 4_000_000_000)  # the phone's uptime, nowhere near the host's wall clock
        self.assertEqual(got["depth"][0].device_ns, got["depth_confidence"][0].device_ns)
        c, d, q = got["color"][0], got["depth"][0], got["depth_confidence"][0]
        self.assertEqual((c.encoding, c.data.dtype, bytes(c.data[:2])), ("jpeg", np.uint8, b"\xff\xd8"))
        self.assertEqual((d.encoding, d.data.shape, d.data.dtype), ("16UC1", (DEPTH[1], DEPTH[0]), np.dtype("<u2")))
        self.assertEqual((q.encoding, q.data.shape, q.data.dtype), ("mono8", (DEPTH[1], DEPTH[0]), np.dtype("u1")))
        self.assertEqual(set(np.unique(q.data)), {0, 2})
        k = device.intrinsics("color")
        self.assertEqual((k.width, k.height, k.fx, k.cx), (COLOR[0], COLOR[1], 1.2 * COLOR[0], COLOR[0] / 2))
        self.assertEqual(device.intrinsics("depth").width, DEPTH[0])
        self.assertIsNone(device.intrinsics("imu"))

    def test_start_replaces_the_set_and_a_stop_stops(self):
        device = self.device(self.sim())
        device.start(["imu", "pose"])
        self.assertEqual({device.read(1.0).stream for _ in range(10)}, {"imu", "pose"})
        device.start(["imu"])
        for _ in range(20):  # what was in flight of the pose is dropped, not delivered
            device.read(0.05)
        seen = {device.read(0.5).stream for _ in range(10)}
        self.assertEqual(seen, {"imu"})
        device.stop()
        self.assertIsNone(device.read(0.3))
        device.start(["imu"])
        self.assertEqual(device.read(2.0).sequence, 0)  # a start again counts from zero, and what was in flight before it is not that first message
        with self.assertRaisesRegex(DeviceError, "no stream 'gps'"):
            device.start(["gps"])

    def test_a_dropped_connection_is_a_device_error_not_a_hang(self):
        sim = self.sim()
        device = self.device(sim)
        device.start(["imu"])
        device.read(1.0)
        sim.drop()
        with self.assertRaisesRegex(DeviceError, "closed the connection"):
            for _ in range(200):
                device.read(0.1)
        device.stop()  # a stop on a connection that is gone says nothing
        with self.assertRaisesRegex(DeviceError, "closed"):
            device.start(["imu"])


class TestPublished(Base):
    def test_the_reader_publishes_the_five_channels_and_the_calibration(self):
        sim = self.sim()
        reader, rpc = self.reader(sim)
        ws = FoxgloveClient(reader.ws_port)
        self.addCleanup(ws.close)
        topics = ["/ph/color", "/ph/depth", "/ph/depth_confidence", "/ph/imu", "/ph/pose", "/ph/calibration"]
        ws.subscribe(*topics)
        by_topic = {c["topic"]: c for c in ws.channels.values()}
        self.assertEqual({t: (c["encoding"], c["schemaName"]) for t, c in by_topic.items() if t != "/ph/stats"}, {
            "/ph/phone_status": ("protobuf", "outpost.PhoneStatus"),
            "/ph/color": ("protobuf", "foxglove.CompressedImage"), "/ph/depth": ("protobuf", "foxglove.RawImage"), "/ph/depth_confidence": ("protobuf", "foxglove.RawImage"),
            "/ph/imu": ("protobuf", "outpost.Imu"), "/ph/pose": ("protobuf", "foxglove.PoseInFrame"), "/ph/calibration": ("protobuf", "foxglove.CameraCalibration")})
        self.assertEqual(by_topic["/ph/imu"]["schemaEncoding"], "protobuf")
        self.assertEqual(by_topic["/ph/pose"]["metadata"]["frame_id"], "ph_world")
        self.assertEqual(by_topic["/ph/pose"]["metadata"]["tracking.published"], "normal")
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=ALL)
        got = {t: [] for t in topics}
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and any(len(got[t]) < 3 for t in ("/ph/color", "/ph/depth", "/ph/depth_confidence", "/ph/imu", "/ph/pose")) or not got["/ph/calibration"]:
            kind, *rest = ws.next(3.0)
            if kind == "data" and rest[0] in got:
                got[rest[0]].append(rest[2])
        self.assertTrue(all(got.values()), {t: len(v) for t, v in got.items()})

        color = decode_compressed_image(got["/ph/color"][0])
        self.assertEqual((color["format"], color["frame_id"], color["data"][:2]), ("jpeg", "ph_color", b"\xff\xd8"))
        self.assertEqual(Image.open(io.BytesIO(color["data"])).size, COLOR)  # the phone's JPEG, as it came: its size is the phone's
        depth = decode_raw_image(got["/ph/depth"][0])
        self.assertEqual((depth["width"], depth["height"], depth["encoding"], depth["step"], len(depth["data"])), (DEPTH[0], DEPTH[1], "16UC1", DEPTH[0] * 2, DEPTH[0] * DEPTH[1] * 2))
        conf = decode_raw_image(got["/ph/depth_confidence"][0])
        self.assertEqual((conf["width"], conf["height"], conf["encoding"], conf["step"], conf["frame_id"]), (DEPTH[0], DEPTH[1], "mono8", DEPTH[0], "ph_depth_confidence"))
        self.assertEqual((len(conf["data"]), set(conf["data"])), (DEPTH[0] * DEPTH[1], {0, 2}))
        imu = decode_imu(got["/ph/imu"][0])
        self.assertEqual(imu["frame_id"], "ph_imu")
        self.assertGreater(imu["device_ns"], 4_000_000_000)
        self.assertAlmostEqual(imu["linear_acceleration"][2], 9.81)
        self.assertEqual(imu["angular_velocity"], (0.0, 0.0, 0.5))
        self.assertEqual(imu["magnetic_field_ut"], (20.0, 5.0, -40.0))
        self.assertEqual(imu["angular_velocity_covariance"], [0.0] * 9)
        self.assertEqual(imu["orientation_covariance"], [0.0] * 9)  # the phone gave an orientation: its covariance is unknown (zeros), not -1
        self.assertAlmostEqual(math.sqrt(sum(v * v for v in imu["orientation"])), 1.0)
        pose = decode_pose_in_frame(got["/ph/pose"][0])
        self.assertEqual(pose["frame_id"], "ph_world")
        self.assertAlmostEqual(math.hypot(pose["position"][0], pose["position"][2]), 0.5)  # the circle of 0.5 m
        self.assertEqual(pose["position"][1], 0.0)
        self.assertEqual(pose["orientation"], (0.0, 0.0, 0.0, 1.0))
        self.assertGreater(pose["device_ns"], 4_000_000_000)
        self.assertLessEqual(pose["device_ns"], decode_pose_in_frame(got["/ph/pose"][-1])["device_ns"])
        self.assertEqual(rpc.call("streams.list")["result"]["active"], ALL)

    def test_depth_and_its_confidence_carry_the_same_device_time(self):
        sim = self.sim()
        reader, rpc = self.reader(sim)
        ws = FoxgloveClient(reader.ws_port)
        self.addCleanup(ws.close)
        ws.subscribe("/ph/depth", "/ph/depth_confidence")
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["depth", "depth_confidence"])
        stamps = {"/ph/depth": [], "/ph/depth_confidence": []}
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and min(len(v) for v in stamps.values()) < 3:
            kind, *rest = ws.next(3.0)
            if kind == "data":
                stamps[rest[0]].append(decode_raw_image(rest[2])["device_ns"])
        self.assertEqual(stamps["/ph/depth"][:3], stamps["/ph/depth_confidence"][:3])

    def test_a_stop_stops_the_stream_and_the_others_run_on(self):
        reader, rpc = self.reader(self.sim())
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["imu", "pose"])
        time.sleep(0.5)
        rpc.call("streams.stop", names=["imu"])
        self.assertEqual(rpc.call("streams.list")["result"]["active"], ["pose"])
        time.sleep(0.3)
        before = reader.stats_message()["streams"]
        time.sleep(0.5)
        after = reader.stats_message()["streams"]
        self.assertEqual(list(after), ["pose"])
        self.assertGreater(after["pose"]["frames"], before["pose"]["frames"])

    def test_a_pose_that_is_not_normal_is_not_published_and_streams_list_says_why(self):
        sim = self.sim(tracking="limited", reason="excessive_motion")
        reader, rpc = self.reader(sim)
        ws = FoxgloveClient(reader.ws_port)
        self.addCleanup(ws.close)
        ws.subscribe("/ph/pose", "/ph/imu")
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["imu", "pose"])
        topics = set()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not topics:
            kind, *rest = ws.next(3.0)
            if kind == "data":
                topics.add(rest[0])
        time.sleep(0.5)
        refused = rpc.call("streams.list")["result"]["refused"]
        self.assertIn("tracking is limited (excessive_motion)", refused["pose"])
        self.assertNotIn("/ph/pose", topics)
        self.assertGreater(reader.stats_message()["streams"]["pose"]["frames"], 0)  # received and counted, withheld from the channel

    def test_the_phones_status_is_published_as_the_fourth_channel_and_follows_the_streams(self):
        sim = self.sim()
        reader, rpc = self.reader(sim)
        ws = FoxgloveClient(reader.ws_port)
        self.addCleanup(ws.close)
        ws.subscribe("/ph/phone_status")
        (channel,) = [c for c in ws.channels.values() if c["topic"] == "/ph/phone_status"]
        self.assertEqual((channel["encoding"], channel["schemaEncoding"], channel["schemaName"]), ("protobuf", "protobuf", "outpost.PhoneStatus"))  # advertised before any stream runs
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["imu", "pose"])  # no switch of its own: the status comes with the streams
        message = None
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline and message is None:
            kind, *rest = ws.next(3.0)
            if kind == "data" and rest[0] == "/ph/phone_status":
                message = decode_phone_status(rest[2])
        self.assertIsNotNone(message, "no phone_status within 6 s")
        self.assertEqual((message["frame_id"], message["thermal"], message["battery"], message["charging"], message["cpu_pct"]), ("ph_phone", "nominal", 0.8, False, 35.0))
        self.assertEqual(sorted(message["streams"]), ["imu", "pose"])
        self.assertGreater(message["streams"]["imu"]["rate_hz"], 0)
        self.assertEqual((message["tracking"], message["reason"]), ("normal", None))
        self.assertGreater(message["device_ns"], 4_000_000_000)  # the phone's clock, as the other channels'
        self.assertIsNotNone(rpc.call("streams.list")["result"]["telemetry"])  # still in streams.list as before
        self.assertNotIn("phone_status", [m["name"] for m in rpc.call("streams.list")["result"]["offered"]])  # a channel, not a stream the operator switches

    def test_a_phone_that_does_not_list_status_has_no_phone_status_channel(self):
        sim = self.sim(status=False)
        reader, rpc = self.reader(sim)
        ws = FoxgloveClient(reader.ws_port)
        self.addCleanup(ws.close)
        ws.subscribe("/ph/imu")
        self.assertNotIn("/ph/phone_status", {c["topic"] for c in ws.channels.values()})

    def test_a_status_while_the_pose_is_limited_carries_the_state_the_pose_channel_withholds(self):
        sim = self.sim(tracking="limited", reason="excessive_motion")
        reader, rpc = self.reader(sim)
        ws = FoxgloveClient(reader.ws_port)
        self.addCleanup(ws.close)
        ws.subscribe("/ph/phone_status")
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["imu", "pose"])
        message = None
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline and message is None:
            kind, *rest = ws.next(3.0)
            if kind == "data" and rest[0] == "/ph/phone_status":
                message = decode_phone_status(rest[2])
        self.assertIsNotNone(message, "no phone_status within 6 s")
        self.assertEqual((message["tracking"], message["reason"]), ("limited", "excessive_motion"))

    def test_the_phones_status_is_asked_for_with_the_first_stream_and_surfaces_in_streams_list_as_telemetry_and_as_its_channel(self):
        sim = self.sim()
        reader, rpc = self.reader(sim)
        self.assertEqual(rpc.call("streams.list")["result"]["telemetry"], None)  # nothing started, nothing received
        ws = FoxgloveClient(reader.ws_port)
        self.addCleanup(ws.close)
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["imu"])
        wait_for(self, lambda: sim.started == {"imu", "status"}, f"the phone was asked for {sim.started}")
        deadline = time.monotonic() + 5
        telemetry = None
        while time.monotonic() < deadline and telemetry is None:
            time.sleep(0.1)
            telemetry = rpc.call("streams.list")["result"]["telemetry"]
        self.assertIsNotNone(telemetry, "no status within 5 s")
        status = telemetry["phone_status"]
        self.assertEqual(sorted(status), ["battery", "charging", "cpu_pct", "reason", "streams", "t_ns", "thermal", "tracking"])
        self.assertEqual(list(status["streams"]), ["imu"])
        self.assertNotIn("status", rpc.call("streams.list")["result"]["active"])
        self.assertNotIn("status", [m["name"] for m in rpc.call("streams.list")["result"]["offered"]])
        self.assertNotIn("status", reader.stats_message()["streams"])
        rpc.call("streams.stop")
        time.sleep(0.3)
        wait_for(self, lambda: sim.started == set(), f"still started: {sim.started}")  # the status stopped with the last stream

    def test_a_phone_that_does_not_list_status_is_not_asked_for_it(self):
        sim = self.sim(status=False)
        device = self.device(sim)
        device.start(["imu"])
        for _ in range(5):
            self.assertEqual(device.read(1).stream, "imu")
        self.assertEqual(sim.started, {"imu"})  # the five reads came after the start was handled
        self.assertIsNone(device.telemetry())

    def test_a_dropped_phone_is_the_readers_fault_with_a_reason(self):
        sim = self.sim()
        reader, rpc = self.reader(sim)
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["imu"])
        time.sleep(0.3)
        sim.drop()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and reader.fault is None:
            time.sleep(0.05)
        listed = rpc.call("streams.list")["result"]
        self.assertEqual(listed["active"], [])
        self.assertRegex(listed["fault"]["reason"], r"^DeviceError: the phone closed the connection")
        self.assertEqual(reader.stats_message()["fault"]["reason"], listed["fault"]["reason"])


class TestRecording(Base):
    def test_a_recording_of_every_stream_has_the_five_channels_and_the_phones_status(self):
        sim = self.sim()
        with tempfile.TemporaryDirectory() as folder:
            reader, rpc = self.reader(sim, recordings=Path(folder), min_free_bytes=0)
            reader.start_streams(ALL)
            time.sleep(0.8)
            reader.recorder.start(ALL, decimate_hz=0)
            time.sleep(2.5)  # the phone's status is about 1 Hz
            last = reader.recorder.stop()["last"]
            self.assertEqual((last["reason"], last["error"]), ("stopped", None))  # a status written must not end the recording (it ended it with write_error once)
            (path,) = Path(folder).glob("ph-*.mcap")
            with open(path, "rb") as f:
                summary = make_reader(f).get_summary()
                channels = {c.topic: (summary.schemas[c.schema_id].name, dict(c.metadata)) for c in summary.channels.values()}
                counts = {c.topic: summary.statistics.channel_message_counts[cid] for cid, c in summary.channels.items()}
                f.seek(0)
                status = [decode_phone_status(m.data) for _, _, m in make_reader(f).iter_messages(topics=["/ph/phone_status"])]
        for topic, schema in (("/ph/color", "foxglove.CompressedImage"), ("/ph/depth", "foxglove.RawImage"), ("/ph/depth_confidence", "foxglove.RawImage"),
                              ("/ph/imu", "outpost.Imu"), ("/ph/pose", "foxglove.PoseInFrame")):
            self.assertEqual(channels[topic][0], schema, topic)
            self.assertGreater(counts[topic], 0, topic)
        self.assertEqual(channels["/ph/phone_status"][0], "outpost.PhoneStatus")  # the telemetry is recorded for the onboard-computer evaluation
        self.assertGreaterEqual(counts["/ph/phone_status"], 1)
        self.assertEqual((status[0]["thermal"], status[0]["battery"], status[0]["cpu_pct"], sorted(status[0]["streams"])), ("nominal", 0.8, 35.0, sorted(ALL)))
        self.assertEqual(channels["/ph/pose"][1]["tracking.published"], "normal")
        self.assertGreater(counts["/ph/imu"], 20)  # decimate 0 records every sample: the IMU is not cut to 5 Hz


    def test_a_status_written_as_the_first_message_after_a_flush_is_written(self):
        # `_write` stamps the flush clock from the message's log time, whichever kind of message it is: a status is the first message after a flush about once in a while
        # (the Workshop's page test failed with write_error on it), which a recording's own stats ticks make rare enough that a timed test does not meet it
        sim = self.sim()
        with tempfile.TemporaryDirectory() as folder:
            reader, rpc = self.reader(sim, recordings=Path(folder), min_free_bytes=0)
            reader.start_streams(["pose"])
            reader.recorder.start(["pose"], decimate_hz=0.2)
            session = reader.recorder._session
            session.unflushed_ns = None
            status = {"type": "status", "seq": 0, "t_ns": 5_000_000_000, "thermal": "nominal", "battery": None, "charging": None, "cpu_pct": 1.0, "streams": {}, "tracking": "normal",
                      "reason": None}
            reader.recorder._write(session, ("phone_status", status, time.time_ns()))
            self.assertIsNotNone(session.unflushed_ns)
            reader.recorder.stop()


class TestRotation(unittest.TestCase):
    def test_a_rotation_matrix_gives_its_quaternion_in_each_branch(self):
        h = math.sqrt(0.5)
        cases = {  # column-major: the matrix's columns
            "identity": ([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1], (0, 0, 0, 1)),
            "90 about z": ([0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1], (0, 0, h, h)),
            "90 about y": ([0, 0, -1, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1], (0, h, 0, h)),
            "90 about x": ([1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1], (h, 0, 0, h)),
            "180 about x": ([1, 0, 0, 0, 0, -1, 0, 0, 0, 0, -1, 0, 0, 0, 0, 1], (1, 0, 0, 0)),
            "180 about y": ([-1, 0, 0, 0, 0, 1, 0, 0, 0, 0, -1, 0, 0, 0, 0, 1], (0, 1, 0, 0)),
            "180 about z": ([-1, 0, 0, 0, 0, -1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1], (0, 0, 1, 0)),
        }
        for label, (m, want) in cases.items():
            got = rotation_quaternion(tuple(float(v) for v in m))
            self.assertTrue(all(abs(a - b) < 1e-9 for a, b in zip(got, want)), f"{label}: {got} is not {want}")


class TestCheck(Base):
    def test_check_against_the_simulator_passes_and_prints_the_count(self):
        sim = self.sim()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["check", "--device", "iphone", "--serial", address(sim)])
        text = out.getvalue()
        self.assertEqual(code, 0, text)
        self.assertRegex(text, r"(?m)^CHECK iphone: \d+ passed, 0 failed$")
        self.assertNotIn("FAIL", text)
        for line in ("stream imu: a message is an ImuSample", "stream pose: a message is a PoseSample", "stream color: a jpeg frame is bytes that begin as a JPEG",
                     "stream depth_confidence: frame shape"):
            self.assertIn(f"PASS {line}", text)
        self.assertTrue(re.search(r"PASS the device starts again after stop\(\)", text))


if __name__ == "__main__":
    unittest.main()
