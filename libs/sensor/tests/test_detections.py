"""The detections stream (V7): its channels and schema, the model named by its checksum, the threshold as a typed setting, the kit refusing a stream
that does not name its model, the recorder keeping it, and the OAK's pin table. The fake's "model" is a small committed file whose sha256 is its identity."""

import hashlib
import json
import os
import re
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path

from mcap.reader import make_reader

from outpost_sensor import conformance
from outpost_sensor.conformance import check_device
from outpost_sensor.device import Box, DetectionSet, check_detection_set
from outpost_sensor.drivers import oak_models
from outpost_sensor.drivers.fake import MODEL_FILE, MODEL_NAME, MODEL_SHA256, FakeDevice, FakeDriver
from outpost_sensor.stream import DETECTIONS_SCHEMA

from helpers import FoxgloveClient, Rpc, free_reader

FILE_SHA256 = "982053e097bb98f8e1db50f5e908bb0bf80cc8b0ef037b2b14c5b4132fa30e28"  # sha256sum drivers/fake_model.bin; a change to the file must change this line


def wait_for(cond, seconds=5.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(0.02)
    return False


class TestTheFakeModel(unittest.TestCase):
    def test_the_models_identity_is_the_sha256_of_a_committed_file(self):
        self.assertEqual(hashlib.sha256(MODEL_FILE.read_bytes()).hexdigest(), FILE_SHA256)
        self.assertEqual(MODEL_SHA256, FILE_SHA256)
        self.assertRegex(MODEL_SHA256, r"^[0-9a-f]{64}$")

    def test_the_fake_declares_the_inference_terms_and_the_threshold_as_a_typed_range(self):
        dev = FakeDevice()
        caps = dev.capabilities()
        self.assertEqual((caps["compute.inference"], caps["model.sha256"], caps["model.name"]), (True, MODEL_SHA256, MODEL_NAME))
        self.assertEqual((caps["compute.where"], caps["depth.per_box"], caps["model.classes"], caps["model.input_px"]), ("host", True, ["block", "disc"], [64, 48]))
        (s,) = [s for s in dev.settings() if s.term == "threshold"]
        self.assertEqual((s.name, s.type, s.minimum, s.maximum, s.step, s.unit, s.value), ("detections.threshold", "range", 0.0, 1.0, 0.05, "fraction", 0.25))
        with self.assertRaisesRegex(ValueError, "not on the step"):
            s.check(0.33)
        with self.assertRaisesRegex(ValueError, "outside"):
            s.check(1.05)

    def test_a_camera_that_runs_no_model_declares_none_and_offers_no_detections_stream(self):
        dev = FakeDevice(inference=False)
        caps = dev.capabilities()
        self.assertIs(caps["compute.inference"], False)
        self.assertFalse([k for k in caps if k.startswith("model.")])
        self.assertEqual([m.name for m in dev.streams()], ["depth", "color"])
        self.assertFalse([s for s in dev.settings() if s.term == "threshold"])
        check_device(FakeDevice(inference=False), FakeDriver())

    def test_boxes_have_a_distance_from_the_depth_where_it_has_a_reading(self):
        dev = FakeDevice(threshold=0.0, noise_mm=0.0, wall_mm=1200)
        boxes = {b.label + str(i): b for i, b in enumerate(dev.detections(0))}
        self.assertEqual(len(boxes), 3)
        self.assertEqual([b.distance_m for b in dev.detections(0)], [1.2, None, 1.2])  # the disc is in the depth hole: no reading, no distance
        self.assertEqual([b.label for b in dev.detections(0)], ["block", "disc", "block"])
        self.assertEqual([len(FakeDevice(threshold=t).detections(0)) for t in (0.0, 0.3, 0.5, 0.95)], [3, 3, 2, 0])


class TestConformanceRefusesAStreamThatDoesNotNameItsModel(unittest.TestCase):
    def test_the_fake_passes_the_kit_with_a_detections_stream(self):
        check_device(FakeDevice(), FakeDriver())

    def test_messages_without_a_sha256(self):
        class NoShaInMessages(FakeDevice):
            def read(self, timeout):
                f = super().read(timeout)
                return replace(f, model_sha256=None) if isinstance(f, DetectionSet) else f

        with self.assertRaisesRegex(AssertionError, "do not name their model by a sha256"):
            check_device(NoShaInMessages(), FakeDriver(), timeout=2.0)

    def test_a_device_that_declares_no_model_sha256(self):
        with self.assertRaisesRegex(AssertionError, "declares model.sha256"):
            check_device(FakeDevice(model_sha256=None), FakeDriver(), timeout=2.0)

    def test_messages_that_name_another_model_than_the_device_declares(self):
        class OtherModel(FakeDevice):
            def read(self, timeout):
                f = super().read(timeout)
                return replace(f, model_sha256="a" * 64) if isinstance(f, DetectionSet) else f

        with self.assertRaisesRegex(AssertionError, "the messages name the model"):
            check_device(OtherModel(), FakeDriver(), timeout=2.0)

    def test_a_sha256_that_is_not_one(self):
        for bad in ("", "abc", "G" * 64, "A" * 64):
            with self.subTest(bad), self.assertRaisesRegex(ValueError, "sha256"):
                check_detection_set(DetectionSet("detections", 0, 0, 0, (), bad, "m", 0.5))

    def test_a_threshold_or_box_out_of_bounds(self):
        good = DetectionSet("detections", 0, 0, 0, (Box("a", 0.5, 0.1, 0.1, 0.2, 0.2, None),), "a" * 64, "m", 0.5)
        check_detection_set(good)
        for bad, why in ((replace(good, threshold=1.5), "threshold"), (replace(good, boxes=(Box("a", 0.5, 0.9, 0.1, 0.2, 0.2, None),)), "inside the image"),
                         (replace(good, boxes=(Box("", 0.5, 0.1, 0.1, 0.2, 0.2, None),)), "class"), (replace(good, boxes=(Box("a", 0.5, 0.1, 0.1, 0.2, 0.2, -1.0),)), "distance")):
            with self.subTest(why), self.assertRaisesRegex(ValueError, why):
                check_detection_set(bad)

    def test_a_detections_stream_needs_the_inference_capability(self):
        class Lies(FakeDevice):
            def capabilities(self):
                return {**super().capabilities(), "compute.inference": False}

        with self.assertRaisesRegex(AssertionError, "compute.inference"):
            check_device(Lies(), FakeDriver(), timeout=2.0)


class ReaderCase(unittest.TestCase):
    def build(self, **fake):
        self.reader, self.server = free_reader(None, **fake)
        self.clients = []
        self.addCleanup(lambda: ([c.close() for c in self.clients], self.server.close(), self.reader.close()))
        return self.reader

    def rpc(self) -> Rpc:
        c = Rpc(self.server.port)
        self.clients.append(c)
        return c


class TestTheChannels(ReaderCase):
    def test_the_json_channel_and_the_annotations_channel(self):
        self.build(noise_mm=0.0, wall_mm=1000)
        rpc, ws = self.rpc(), FoxgloveClient(self.reader.ws_port)
        self.clients.append(ws)
        ws.subscribe("/cam/detections", "/cam/annotations", "/cam/color")
        by_topic = {c["topic"]: c for c in ws.channels.values()}
        self.assertEqual((by_topic["/cam/detections"]["encoding"], by_topic["/cam/annotations"]["schemaName"]), ("json", "foxglove.ImageAnnotations"))
        self.assertEqual(json.loads(by_topic["/cam/detections"]["schema"]), DETECTIONS_SCHEMA)
        self.assertEqual(DETECTIONS_SCHEMA["title"], "outpost.Detections")
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["color", "detections"])
        got = {"/cam/detections": [], "/cam/annotations": [], "/cam/color": []}
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and min(len(got["/cam/detections"]), len(got["/cam/annotations"])) < 8:
            kind, *rest = ws.next(2.0)
            if kind == "data":
                got[rest[0]].append(rest[2])
        self.assertGreaterEqual(len(got["/cam/detections"]), 8)
        self.assertGreaterEqual(len(got["/cam/annotations"]), 8)
        for payload in got["/cam/detections"]:
            m = json.loads(payload)
            self.assertEqual(set(m), {"sensor", "timestamp_ns", "image", "boxes", "model", "threshold"})
            self.assertEqual(m["model"], {"sha256": MODEL_SHA256, "name": MODEL_NAME})
            self.assertEqual(m["threshold"], 0.25)
            seq = m["image"]["sequence"]
            self.assertEqual(m["image"], {"stream": "color", "sequence": seq, "frame_id": "cam_color", "width": 64, "height": 48})
            self.assertEqual(m["timestamp_ns"], int(seq * 1e9 / 30))
            expected = self.reader.device.detections(seq)
            self.assertEqual([(b["class"], b["confidence"], b["distance_m"]) for b in m["boxes"]], [(b.label, b.confidence, b.distance_m) for b in expected])
            self.assertEqual([b["class"] for b in m["boxes"]], ["block", "disc", "block"])
            self.assertTrue(all(set(b) == {"class", "confidence", "x", "y", "w", "h", "distance_m"} for b in m["boxes"]))
            self.assertIsNone(m["boxes"][1]["distance_m"])
            self.assertAlmostEqual(m["boxes"][0]["distance_m"], 1.0, places=3)
        self.assertTrue(got["/cam/color"])

    def test_a_set_that_does_not_name_its_model_is_never_published_and_the_reader_says_why(self):
        self.build(model_sha256=None)
        rpc, ws = self.rpc(), FoxgloveClient(self.reader.ws_port)
        self.clients.append(ws)
        ws.subscribe("/cam/detections", "/cam/color")
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["color", "detections"])
        self.assertTrue(wait_for(lambda: "detections" in self.reader.refused))
        topics = set()
        deadline = time.monotonic() + 0.6
        while time.monotonic() < deadline:
            kind, *rest = ws.next(2.0)
            if kind == "data":
                topics.add(rest[0])
        self.assertEqual(topics, {"/cam/color"})
        listed = rpc.call("streams.list")["result"]
        self.assertIn("sha256", listed["refused"]["detections"])
        self.assertEqual(self.reader.stats_message()["streams"]["detections"]["frames"], 0)  # the stream is running and counted nothing
        rpc.call("streams.start", names=["color"])
        self.assertEqual(rpc.call("streams.list")["result"]["refused"], {})  # the reason goes when the stream does

    def test_a_reader_refuses_a_device_that_offers_detections_and_declares_no_inference(self):
        class Lies(FakeDevice):
            def capabilities(self):
                return {**super().capabilities(), "compute.inference": False}

        from outpost_sensor.reader import Reader

        with self.assertRaisesRegex(ValueError, "compute.inference"):
            Reader(Lies(), "cam", 0)

    def test_a_device_without_inference_has_no_detections_to_start(self):
        self.build(inference=False)
        rpc = self.rpc()
        rpc.call("controller.acquire")
        self.assertEqual(rpc.call("streams.start", names=["detections"])["error"]["data"]["code"], "device_error")
        self.assertEqual([m["name"] for m in rpc.call("streams.list")["result"]["offered"]], ["depth", "color"])


class TestTheThreshold(ReaderCase):
    def test_it_is_a_typed_range_the_device_applies_and_reverts(self):
        self.build()
        a = self.rpc()
        (s,) = [s for s in a.call("device.settings")["result"] if s["term"] == "threshold"]
        self.assertEqual({k: s[k] for k in ("name", "type", "minimum", "maximum", "step", "unit", "value")},
                         {"name": "detections.threshold", "type": "range", "minimum": 0.0, "maximum": 1.0, "step": 0.05, "unit": "fraction", "value": 0.25})
        a.call("controller.acquire")
        a.call("streams.start", names=["color", "detections"])
        self.assertEqual(a.call("settings.apply", settings={"detections.threshold": 0.6})["result"]["settings"][2]["value"], 0.6)
        self.assertTrue(wait_for(lambda: (f := self.reader.latest_frame("detections")) is not None and f.threshold == 0.6))
        self.assertEqual([b.label for b in self.reader.latest_frame("detections").boxes], ["block"])  # the disc (0.55) and the second block (0.30) are under it
        self.assertEqual(self.reader.current_capabilities()["threshold"], 0.6)
        err = a.call("settings.apply", settings={"detections.threshold": 0.33})["error"]
        self.assertEqual((err["code"], err["data"]["setting"]), (-32602, "detections.threshold"))
        self.assertEqual(a.call("settings.apply", settings={"detections.threshold": 1.5})["error"]["code"], -32602)
        a.call("controller.release")
        self.assertEqual(self.reader.current_capabilities()["threshold"], 0.25)  # a desk session's settings end with the session


class TestTheRecorderKeepsDetections(ReaderCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="detections-", dir=os.environ.get("TMPDIR")))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def read(self, path):
        with open(path, "rb") as f:
            reader = make_reader(f)
            summary = reader.get_summary()
            meta = {m.name: m.metadata for m in reader.iter_metadata()}
            msgs = {}
            for _, ch, m in reader.iter_messages():
                msgs.setdefault(ch.topic, []).append(m.data)
            schemas = {c.topic: summary.schemas[c.schema_id].name for c in summary.channels.values()}
        return meta, msgs, schemas

    def test_a_recording_has_the_boxes_the_annotations_and_the_model_in_every_message_and_the_header(self):
        self.build_with_folder()
        a = self.rpc()
        a.call("controller.acquire")
        a.call("streams.start", names=["color", "detections"])
        a.call("record.start", streams=["color", "detections"], decimate_hz=0, note="boxes")
        self.assertTrue(wait_for(lambda: a.call("record.status")["result"]["frames"].get("detections", 0) >= 10))
        status = a.call("record.stop")["result"]
        (path,) = self.folder.glob("cam-*.mcap")
        meta, msgs, schemas = self.read(path)
        self.assertEqual(set(msgs), {"/cam/color", "/cam/detections", "/cam/annotations", "/cam/stats"})
        self.assertEqual((schemas["/cam/detections"], schemas["/cam/annotations"]), ("outpost.Detections", "foxglove.ImageAnnotations"))
        n = status["last"]["frames"]["detections"]
        self.assertEqual((len(msgs["/cam/detections"]), len(msgs["/cam/annotations"])), (n, n))
        self.assertGreaterEqual(n, 10)
        for data in msgs["/cam/detections"]:
            m = json.loads(data)
            self.assertEqual(m["model"], {"sha256": MODEL_SHA256, "name": MODEL_NAME})
            self.assertEqual(m["image"]["stream"], "color")
        head = meta["outpost.recording"]
        self.assertEqual((head["model.sha256"], head["model.name"]), (MODEL_SHA256, MODEL_NAME))
        self.assertEqual(json.loads(head["capabilities"])["model.sha256"], MODEL_SHA256)
        self.assertEqual(json.loads(head["streams"]), ["color", "detections"])
        self.assertEqual(json.loads(meta["outpost.recording.end"]["frames"])["detections"], n)

    def test_a_recording_without_detections_has_no_model_in_its_header(self):
        self.build_with_folder()
        a = self.rpc()
        a.call("controller.acquire")
        a.call("streams.start", names=["color", "detections"])
        a.call("record.start", streams=["color"], decimate_hz=0)
        self.assertTrue(wait_for(lambda: a.call("record.status")["result"]["frames"].get("color", 0) >= 3))
        a.call("record.stop")
        (path,) = self.folder.glob("cam-*.mcap")
        meta, msgs, _ = self.read(path)
        self.assertEqual(set(msgs), {"/cam/color", "/cam/stats"})
        self.assertNotIn("model.sha256", meta["outpost.recording"])

    def test_a_snapshot_takes_the_current_boxes_too(self):
        self.build_with_folder()
        a = self.rpc()
        a.call("controller.acquire")
        a.call("streams.start", names=["color", "detections"])
        self.assertTrue(wait_for(lambda: self.reader.latest_frame("detections") is not None))
        snap = a.call("snapshot", streams=["color", "detections"])["result"]
        meta, msgs, schemas = self.read(self.folder / snap["name"])
        self.assertEqual({t: len(v) for t, v in msgs.items() if t != "/cam/stats"}, {"/cam/color": 1, "/cam/detections": 1, "/cam/annotations": 1})
        self.assertEqual(json.loads(msgs["/cam/detections"][0])["model"]["sha256"], MODEL_SHA256)

    def test_a_recording_is_decimated_like_any_stream(self):
        self.build_with_folder()
        a = self.rpc()
        a.call("controller.acquire")
        a.call("streams.start", names=["color", "detections"])
        a.call("record.start", streams=["color", "detections"], decimate_hz=5)
        time.sleep(1.6)
        a.call("record.stop")
        (path,) = self.folder.glob("cam-*.mcap")
        _, msgs, _ = self.read(path)
        self.assertTrue(5 <= len(msgs["/cam/detections"]) <= 11, len(msgs["/cam/detections"]))  # 1.6 s at 5 a second, not 48

    def build_with_folder(self):
        self.folder = self.tmp / "rec"
        self.folder.mkdir()
        self.reader, self.server = free_reader({"recordings": self.folder})
        self.clients = []
        self.addCleanup(lambda: ([c.close() for c in self.clients], self.server.close(), self.reader.close()))


class TestTheOakPins(unittest.TestCase):
    """The table the OAK driver pins its model with: read without depthai, so CI checks its shape."""

    def test_every_model_is_pinned_by_a_sha256_and_a_version_never_latest(self):
        self.assertTrue(oak_models.MODELS)
        self.assertIn(oak_models.DEFAULT, oak_models.MODELS)
        self.assertEqual(len({m.zoo_identifier for m in oak_models.MODELS}), len(oak_models.MODELS))
        for m in oak_models.MODELS:
            with self.subTest(m.zoo_identifier):
                self.assertRegex(m.sha256, r"^[0-9a-f]{64}$")
                self.assertNotIn(m.version.lower(), ("", "latest", "newest", "main"))
                self.assertFalse(re.search(r"latest|newest", m.zoo_identifier, re.I))
                self.assertEqual(m.zoo_identifier, f"{m.name}:{m.version}")
                self.assertTrue(m.source.startswith("https://"))
                self.assertGreater(m.size_bytes, 0)
                self.assertTrue(0 <= m.default_threshold <= 1 and round(m.default_threshold / 0.05, 9) == round(m.default_threshold / 0.05))  # on the setting's step

    def test_the_pinned_model_as_pinned_on_2026_12_16(self):
        m = oak_models.DEFAULT
        self.assertEqual((m.name, m.version, m.platform, m.archive, m.size_bytes), ("luxonis/yolov6-nano", "r2-coco-512x384", "RVC2", "YOLOv6_Nano-R2_COCO_512x384.rvc2.tar.xz", 8054568))
        self.assertEqual(m.sha256, "926124b2f926d644e8ce6fd1ea8f90c30ebfe569bdb17105055718299a426a00")


if __name__ == "__main__":
    unittest.main()
