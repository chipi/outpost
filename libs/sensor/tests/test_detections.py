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
from outpost_sensor.stream import label_text

from helpers import FoxgloveClient, Rpc, decode_image_annotations, free_reader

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

    def test_the_order_of_the_boxes_is_no_reason_to_refuse_a_set(self):
        a, b = Box("a", 0.5, 0.1, 0.1, 0.2, 0.2, None), Box("b", 0.9, 0.5, 0.5, 0.2, 0.2, None)
        check_detection_set(DetectionSet("detections", 0, 0, 0, (a, b), "a" * 64, "m", 0.5))

    def test_the_fake_orders_its_boxes_whatever_order_its_table_has(self):
        from outpost_sensor.drivers import fake

        dev = FakeDevice(realtime=False, threshold=0.0)
        saved = fake.FAKE_BOXES
        self.addCleanup(lambda: setattr(fake, "FAKE_BOXES", saved))
        fake.FAKE_BOXES = tuple(reversed(saved))
        for seq in range(10):  # the first block's confidence wobbles with the sequence
            confidences = [b.confidence for b in dev.detections(seq)]
            self.assertEqual(len(confidences), 3)
            self.assertEqual(confidences, sorted(confidences, reverse=True))

    def test_a_device_that_gives_its_boxes_unordered_is_flagged_by_the_kit_and_not_failed(self):
        class Unordered(FakeDevice):
            def read(self, timeout):
                f = super().read(timeout)
                return replace(f, boxes=tuple(reversed(f.boxes))) if isinstance(f, DetectionSet) else f

        facts = []
        run = conformance.Run(on_fact=lambda label, value: facts.append((label, value)))
        conformance.run_device_checks(Unordered(), FakeDriver(), timeout=2.0, run=run)
        self.assertEqual([r.name for r in run.failed], [])
        self.assertTrue([f for f in facts if "not best first" in f[0]], facts)
        check_device(Unordered(), FakeDriver(), timeout=2.0)  # strict: nothing raised either
        facts.clear()
        conformance.run_device_checks(FakeDevice(), FakeDriver(), timeout=2.0, run=conformance.Run(on_fact=lambda label, value: facts.append(label)))
        self.assertFalse([f for f in facts if "not best first" in f], facts)  # the fake sends them best first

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


class TestTheReaderOrdersTheBoxes(ReaderCase):
    def published(self, boxes, **fake):
        """The texts of the first detections message the reader publishes for a device that sends `boxes` in that order."""
        class Sends(FakeDevice):
            def detections(self, sequence):
                return tuple(boxes)

        from outpost_sensor.control import ControlServer
        from outpost_sensor.reader import Reader

        reader = self.reader = Reader(Sends(**fake), "cam", 0)
        self.server = ControlServer(reader, 0)
        self.addCleanup(lambda: ([c.close() for c in self.clients], self.server.close(), self.reader.close()))
        self.clients = []
        ws = FoxgloveClient(reader.ws_port)
        self.clients.append(ws)
        ws.subscribe("/cam/detections")
        rpc = self.rpc()
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["color", "detections"])
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            kind, *rest = ws.next(2.0)
            if kind == "data":
                return decode_image_annotations(rest[2])["texts"], reader

    def test_an_unordered_set_is_published_sorted_and_not_refused(self):
        low, mid, high = (Box("low", 0.30, 0.1, 0.1, 0.2, 0.2, None), Box("mid", 0.55, 0.4, 0.4, 0.2, 0.2, None), Box("high", 0.90, 0.6, 0.1, 0.2, 0.2, None))
        texts, reader = self.published([low, high, mid])
        self.assertEqual([t.split(" ")[0] for t in texts], ["high", "mid", "low"])
        self.assertEqual(reader.refused, {})
        self.assertEqual([b.label for b in reader._latest["detections"].boxes], ["high", "mid", "low"])  # what the navigator's face reads is the same set

    def test_ties_keep_the_devices_order(self):
        boxes = [Box(n, 0.5, 0.1 * i, 0.1, 0.05, 0.05, None) for i, n in enumerate("cab", 1)] + [Box("top", 0.9, 0.7, 0.7, 0.1, 0.1, None)]
        texts, _ = self.published(boxes)
        self.assertEqual([t.split(" ")[0] for t in texts], ["top", "c", "a", "b"])

    def test_a_recording_holds_the_sorted_boxes(self):
        low, high = Box("low", 0.30, 0.1, 0.1, 0.2, 0.2, None), Box("high", 0.90, 0.6, 0.1, 0.2, 0.2, None)
        _, reader = self.published([low, high])
        self.assertEqual([b.label for b in reader._latest["detections"].boxes], ["high", "low"])
        sent = []
        reader.recorder.on_frame = lambda frame: sent.append(frame) if isinstance(frame, DetectionSet) else None  # the frame the pump hands the recorder is the sorted one
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not sent:
            time.sleep(0.02)
        self.assertEqual([b.label for b in sent[0].boxes], ["high", "low"])


class TestTheChannels(ReaderCase):
    def test_the_detections_channel_is_foxglove_image_annotations_and_names_its_model_in_its_metadata(self):
        self.build(noise_mm=0.0, wall_mm=1000)
        rpc, ws = self.rpc(), FoxgloveClient(self.reader.ws_port)
        self.clients.append(ws)
        ws.subscribe("/cam/detections", "/cam/color")
        by_topic = {c["topic"]: c for c in ws.channels.values()}
        self.assertEqual((by_topic["/cam/detections"]["encoding"], by_topic["/cam/detections"]["schemaName"]), ("protobuf", "foxglove.ImageAnnotations"))
        self.assertEqual(by_topic["/cam/detections"]["metadata"], {"model.sha256": MODEL_SHA256, "model.name": MODEL_NAME})
        self.assertNotIn("/cam/annotations", by_topic)
        self.assertFalse([c for c in by_topic.values() if c.get("schemaName") == "outpost.Detections"])
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["color", "detections"])
        got = {"/cam/detections": [], "/cam/color": []}
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and len(got["/cam/detections"]) < 8:
            kind, *rest = ws.next(2.0)
            if kind == "data":
                got[rest[0]].append(rest[2])
        self.assertGreaterEqual(len(got["/cam/detections"]), 8)
        for payload in got["/cam/detections"]:
            m = decode_image_annotations(payload)
            self.assertEqual(len(m["boxes"]), 3)
            self.assertTrue(all(len(box) == 4 for box in m["boxes"]))
            self.assertEqual([t.split(" ")[0] for t in m["texts"]], ["block", "disc", "block"])
            texts = {t.split(" ")[0]: t for t in m["texts"]}
            self.assertRegex(texts["disc"], r"^disc \d\.\d\d$")  # the disc is in the depth hole: no distance in its label
            self.assertRegex(texts["block"], r"^block \d\.\d\d \u00b7 1\.00 m$")
            x0, y0 = m["boxes"][0][0]
            self.assertTrue(0 <= x0 <= 64 and 0 <= y0 <= 48)  # in the image's pixels, 64 x 48
            self.assertGreater(max(x for x, _ in m["boxes"][0]), 1.0)
        self.assertTrue(got["/cam/color"])

    def test_a_label_carries_the_class_the_confidence_and_the_distance(self):
        self.assertEqual(label_text("person", 0.87, 1.42), "person 0.87 \u00b7 1.42 m")
        self.assertEqual(label_text("person", 0.875, None), "person 0.88")
        self.assertEqual(label_text("traffic light", 1.0, 0.5), "traffic light 1.00 \u00b7 0.50 m")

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
            self.channel_meta = {c.topic: dict(c.metadata) for c in summary.channels.values()}
        return meta, msgs, schemas

    def test_a_recording_has_the_boxes_as_annotations_and_the_model_in_the_channel_and_the_header(self):
        self.build_with_folder()
        a = self.rpc()
        a.call("controller.acquire")
        a.call("streams.start", names=["color", "detections"])
        a.call("record.start", streams=["color", "detections"], decimate_hz=0, note="boxes")
        self.assertTrue(wait_for(lambda: a.call("record.status")["result"]["frames"].get("detections", 0) >= 10))
        status = a.call("record.stop")["result"]
        (path,) = self.folder.glob("cam-*.mcap")
        meta, msgs, schemas = self.read(path)
        self.assertEqual(set(msgs), {"/cam/color", "/cam/detections", "/cam/stats", "/cam/calibration"})
        self.assertEqual(schemas["/cam/detections"], "foxglove.ImageAnnotations")
        self.assertNotIn("outpost.Detections", schemas.values())
        n = status["last"]["frames"]["detections"]
        self.assertEqual(len(msgs["/cam/detections"]), n)
        self.assertGreaterEqual(n, 10)
        self.assertEqual(self.channel_meta["/cam/detections"], {"model.sha256": MODEL_SHA256, "model.name": MODEL_NAME})
        for data in msgs["/cam/detections"]:
            self.assertEqual([t.split(" ")[0] for t in decode_image_annotations(data)["texts"]], ["block", "disc", "block"])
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
        self.assertEqual(set(msgs), {"/cam/color", "/cam/stats", "/cam/calibration"})
        self.assertNotIn("model.sha256", meta["outpost.recording"])

    def test_a_snapshot_takes_the_current_boxes_too(self):
        self.build_with_folder()
        a = self.rpc()
        a.call("controller.acquire")
        a.call("streams.start", names=["color", "detections"])
        self.assertTrue(wait_for(lambda: self.reader.latest_frame("detections") is not None))
        snap = a.call("snapshot", streams=["color", "detections"])["result"]
        meta, msgs, schemas = self.read(self.folder / snap["name"])
        self.assertEqual({t: len(v) for t, v in msgs.items() if t != "/cam/stats"}, {"/cam/color": 1, "/cam/detections": 1, "/cam/calibration": 1})
        self.assertEqual(self.channel_meta["/cam/detections"]["model.sha256"], MODEL_SHA256)
        self.assertEqual(meta["outpost.recording"]["model.sha256"], MODEL_SHA256)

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
