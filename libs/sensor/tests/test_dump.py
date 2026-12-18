"""WORKSHOP-FROM-THE-VIEWERS R10, decided by the operator on 2026-12-16: the maker's own dump of the settings in force is kept beside ours, with its sha256: the
reader returns it (`device.dump`), a recording has it as an attachment with the hash in its header, a snapshot too."""

import base64
import hashlib
import json
import time
import unittest
from types import SimpleNamespace as NS
from unittest import mock

from mcap.reader import make_reader

from outpost_sensor.drivers.fake import FakeDevice

from test_control import ControlCase
from test_recorder import RecorderCase, read


def attachments(path):
    with open(path, "rb") as f:
        return {a.name: (a.media_type, a.data) for a in make_reader(f).iter_attachments()}


class TestTheReadersMethod(ControlCase):
    def test_the_dump_says_what_it_is_and_the_bytes_hash_to_the_sha256_it_names(self):
        c = self.client()
        r = c.call("device.dump")["result"]
        self.assertEqual((r["available"], r["format"], r["name"], r["media_type"]), (True, "fake-settings-json", "fake0001-settings.json", "application/json"))
        self.assertNotIn("data", r)  # the hash and the size are a read; the bytes are asked for
        full = c.call("device.dump", data=True)["result"]
        data = base64.b64decode(full["data"])
        self.assertEqual((hashlib.sha256(data).hexdigest(), len(data)), (r["sha256"], r["size"]))
        self.assertEqual(json.loads(data)["noise_mm"], 2.0)

    def test_the_same_settings_are_the_same_bytes_and_another_setting_is_another_hash(self):
        c = self.client()
        before = c.call("device.dump")["result"]["sha256"]
        self.assertEqual(c.call("device.dump")["result"]["sha256"], before)
        c.call("controller.acquire")
        c.call("settings.apply", settings={"fake.noise_mm": 8.0})
        self.assertNotEqual(c.call("device.dump")["result"]["sha256"], before)

    def test_a_device_with_no_dump_says_so(self):
        class NoDump(FakeDevice):
            def settings_dump(self):
                return None

        from outpost_sensor.control import ControlServer
        from outpost_sensor.reader import Reader
        from helpers import Rpc

        reader = Reader(NoDump(), "cam", 0)
        server = ControlServer(reader, 0)
        c = Rpc(server.port)
        self.addCleanup(lambda: (c.close(), server.close(), reader.close()))
        self.assertEqual(c.call("device.dump")["result"], {"available": False})

    def test_a_dump_that_raises_is_logged_and_is_none_not_a_failure_of_the_asker(self):
        self.reader.device.settings_dump = mock.Mock(side_effect=RuntimeError("serialize failed"))
        with self.assertLogs("outpost_sensor", level="ERROR"):
            self.assertEqual(self.client().call("device.dump")["result"], {"available": False})


class TestRecordingsKeepTheDump(RecorderCase):
    def test_a_recording_has_the_dump_as_an_attachment_and_its_hash_in_the_header(self):
        c = self.client()
        c.call("controller.acquire")
        c.call("streams.start", names=["depth"])
        want = c.call("device.dump", data=True)["result"]
        c.call("record.start", streams=["depth"])
        time.sleep(0.5)
        c.call("record.stop")
        (path,) = self.files()
        _, meta, _ = read(path)
        head = meta["outpost.recording"]
        self.assertEqual((head["settings_dump.sha256"], head["settings_dump.format"], head["settings_dump.name"]), (want["sha256"], "fake-settings-json", "fake0001-settings.json"))
        media_type, data = attachments(path)["fake0001-settings.json"]
        self.assertEqual((media_type, hashlib.sha256(data).hexdigest(), base64.b64encode(data).decode()), ("application/json", head["settings_dump.sha256"], want["data"]))
        listed = c.call("record.list")["result"]["recordings"][0]
        self.assertEqual(listed["settings_dump"], {"sha256": want["sha256"], "format": "fake-settings-json"})
        self.assertEqual(json.loads(head["settings"]), {"fake.preset": "default", "fake.noise_mm": 2.0, "detections.threshold": 0.25})  # ours, beside it

    def test_a_snapshot_has_it_too(self):
        c = self.client()
        c.call("controller.acquire")
        c.call("streams.start", names=["depth"])
        time.sleep(0.5)
        out = c.call("snapshot", streams=["depth"])["result"]
        _, meta, _ = read(self.folder / out["name"])
        self.assertEqual(meta["outpost.recording"]["settings_dump.sha256"], hashlib.sha256(attachments(self.folder / out["name"])["fake0001-settings.json"][1]).hexdigest())

    def test_a_recording_of_a_device_with_no_dump_has_neither_the_hash_nor_an_attachment(self):
        self.reader.device.settings_dump = lambda: None
        c = self.client()
        c.call("controller.acquire")
        c.call("streams.start", names=["depth"])
        c.call("record.start", streams=["depth"])
        time.sleep(0.4)
        c.call("record.stop")
        (path,) = self.files()
        _, meta, _ = read(path)
        self.assertNotIn("settings_dump.sha256", meta["outpost.recording"])
        self.assertEqual(attachments(path), {})
        self.assertIsNone(c.call("record.list")["result"]["recordings"][0]["settings_dump"])


class TestRealDrivers(unittest.TestCase):
    def test_the_realsense_dump_is_the_advanced_modes_json_and_none_when_advanced_mode_is_off(self):
        import test_realsense_driver as t

        d = t.device(t.Sensor(150.0))
        rs = d._mod.rs
        rs.rs400_advanced_mode = lambda dev: NS(is_enabled=lambda: True, serialize_json=lambda: '{"param-autoexposure-setpoint": "1536"}')
        dump = d.settings_dump()
        self.assertEqual((dump.format, dump.name, dump.data), ("realsense-advanced-mode-json", "SER1-advanced-mode.json", b'{"param-autoexposure-setpoint": "1536"}'))
        self.assertEqual(dump.sha256, hashlib.sha256(dump.data).hexdigest())
        rs.rs400_advanced_mode = lambda dev: NS(is_enabled=lambda: False, serialize_json=lambda: "never")
        self.assertIsNone(d.settings_dump())
        def refuses(dev):
            raise RuntimeError("not an advanced-mode device")
        rs.rs400_advanced_mode = refuses
        self.assertIsNone(d.settings_dump())

    def test_the_oak_dump_is_the_serialised_pipeline_without_assets_sorted_and_none_when_no_pipeline_runs(self):
        import test_oak_driver as t

        dai = t.make_dai()
        d = t.make_device(dai)
        self.assertIsNone(d.settings_dump())
        d.start(["depth"])
        d._pipeline.serializeToJson.return_value = {"nodes": [{"id": 1, "name": "StereoDepth"}], "connections": []}
        dump = d.settings_dump()
        d._pipeline.serializeToJson.assert_called_with(False)
        self.assertEqual((dump.format, dump.name), ("depthai-pipeline-json", "0000000000000000AA-pipeline.json"))
        self.assertEqual(json.loads(dump.data), {"connections": [], "nodes": [{"id": 1, "name": "StereoDepth"}]})
        self.assertEqual(d.settings_dump().sha256, dump.sha256)


if __name__ == "__main__":
    unittest.main()
