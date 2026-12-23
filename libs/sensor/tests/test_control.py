import socketserver
import time
import unittest

from outpost_sensor import CONTRACT
from outpost_sensor.control import ControlServer
from outpost_sensor.drivers.fake import FakeDevice
from outpost_sensor.net import require_port
from outpost_sensor.reader import Reader
from outpost_sensor.stream import BrowserFace

from helpers import Rpc, free_reader


class ControlCase(unittest.TestCase):
    def setUp(self):
        self.reader, self.server = free_reader()
        self.clients = []
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for c in self.clients:
            c.close()
        self.server.close()
        self.reader.close()

    def client(self) -> Rpc:
        c = Rpc(self.server.port)
        self.clients.append(c)
        return c

    def wait_until_free(self, client, timeout=5.0):
        """Acquire the controller as soon as its holder's connection has been noticed closed (the revert is under the same lock)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if "result" in client.call("controller.acquire"):
                return
            time.sleep(0.01)
        self.fail(f"the controller was not released within {timeout} s")


class TestControlSeam(ControlCase):
    def test_a_method_that_raises_answers_a_generic_message_with_a_reference_and_the_reader_logs_the_detail(self):
        def boom():
            raise RuntimeError("secret /srv/someone/state/path")

        self.reader.current_capabilities = boom
        with self.assertLogs("outpost_sensor", level="ERROR") as logs:
            err = self.client().call("device.capabilities")["error"]
        self.assertEqual(err["code"], -32603)
        self.assertNotIn("secret", err["message"])
        self.assertNotIn("RuntimeError", err["message"])
        ref = err["data"]["ref"]
        self.assertRegex(ref, r"^[0-9a-f]{8}$")
        self.assertIn(ref, err["message"])
        self.assertIn("internal error", err["message"])
        logged = "\n".join(logs.output)
        self.assertIn(ref, logged)
        self.assertIn("secret /srv/someone/state/path", logged)

    def test_drivers_list_is_a_read_that_gives_the_readers_own_drivers_with_their_kinds_api_and_sdk_status(self):
        c = self.client()
        listed = c.call("drivers.list")["result"]
        by = {d["name"]: d for d in listed}
        self.assertEqual([d["name"] for d in listed], sorted(by))
        self.assertEqual({"fake", "oak", "realsense"} - set(by), set())
        fake = by["fake"]
        self.assertEqual((fake["status"], fake["detail"], fake["api"], fake["hardware"]), ("ok", "", 1, False))
        self.assertEqual(fake["kinds"], ["depth_image", "image", "detections"])
        for d in listed:
            self.assertEqual(set(d), {"name", "status", "detail", "api", "kinds", "hardware"})
            self.assertIn(d["status"], ("ok", "sdk missing", "refused", "broken"))
        self.assertNotIn("error", c.call("controller.acquire"))  # a read: it needed none of that

    def test_hello_gives_the_protocol_and_contract(self):
        r = self.client().call("hello")["result"]
        self.assertEqual((r["protocol"], r["contract"]), ("outpost-sensor", CONTRACT))
        self.assertEqual(CONTRACT, 1)

    def test_reads_need_no_controller(self):
        c = self.client()
        ident = c.call("device.identity")["result"]
        self.assertEqual(ident["serial"], "FAKE0001")
        self.assertEqual(set(ident), {"maker", "model", "serial", "firmware", "hardware_revision", "sdk", "usb_vid", "usb_pid"})
        self.assertEqual(c.call("device.link")["result"], {"kind": "usb", "usb_speed": "3.2", "port_path": "fake-1-2", "through_hub": False, "address": None})
        cal = c.call("calibration.read")["result"]
        self.assertEqual(len(cal["sha256"]), 64)
        self.assertEqual(c.call("devices.list")["result"][0]["identity"]["serial"], "FAKE0001")
        self.assertEqual([m["name"] for m in c.call("streams.list")["result"]["offered"]], ["depth", "color", "detections", "model_input"])

    def test_a_second_client_cannot_acquire_the_controller(self):
        a, b = self.client(), self.client()
        self.assertTrue(a.call("controller.acquire")["result"]["controller"])
        err = b.call("controller.acquire")["error"]
        self.assertEqual((err["code"], err["data"]["code"]), (-32000, "held"))
        self.assertTrue(a.call("controller.acquire")["result"]["controller"])  # the holder asking again is fine

    def test_start_is_refused_without_the_controller(self):
        a, b = self.client(), self.client()
        err = a.call("streams.start", names=["depth"])["error"]
        self.assertEqual((err["code"], err["data"]["code"]), (-32000, "not_controller"))
        a.call("controller.acquire")
        self.assertEqual(b.call("streams.start", names=["depth"])["error"]["data"]["code"], "not_controller")
        self.assertEqual(b.call("streams.stop")["error"]["data"]["code"], "not_controller")
        self.assertEqual(b.call("settings.apply", settings={})["error"]["data"]["code"], "not_controller")
        self.assertEqual(self.reader.active(), [])

    def test_the_controller_starts_and_stops(self):
        a = self.client()
        a.call("controller.acquire")
        self.assertEqual(a.call("streams.start", names=["depth", "color"])["result"]["active"], ["depth", "color"])
        self.assertEqual(self.reader.active(), ["depth", "color"])
        self.assertEqual(a.call("streams.stop", names=["color"])["result"]["active"], ["depth"])
        self.assertEqual(a.call("streams.stop")["result"]["active"], [])
        self.assertEqual(a.call("streams.start", names=["infra"])["error"]["data"]["code"], "device_error")

    def test_capabilities_and_settings_are_reads(self):
        c = self.client()  # no controller
        caps = c.call("device.capabilities")["result"]
        self.assertEqual(caps, self.reader.device.capabilities())
        self.assertEqual(caps["depth.method"], "passive_stereo")
        self.assertIs(caps["emitter.present"], False)
        settings = c.call("device.settings")["result"]
        self.assertEqual([s["name"] for s in settings], ["fake.preset", "fake.noise_mm", "detections.threshold"])
        self.assertEqual(settings[0]["values"], ["default", "high_accuracy", "high_density"])
        self.assertEqual(settings[1]["unit"], "mm")
        self.assertEqual(settings[0]["term"], "depth.preset")

    def test_vocabulary_terms_is_a_read_that_gives_each_terms_meaning(self):
        c = self.client()  # no controller
        own = c.call("vocabulary.terms")["result"]
        self.assertEqual(own["depth.preset"], [{"type": "text", "meaning": "The depth preset in use, by the maker's name.", "values": [], "unit": None}])
        self.assertEqual(own["emitter.power"][0]["unit"], "fraction")
        self.assertEqual(own["filters.spatial"][0]["values"], ["device", "host"])
        self.assertIn("identity.serial", own)  # the common block is always there
        self.assertNotIn("scan.method", own)  # a kind the device does not have is not
        self.assertEqual(c.call("vocabulary.terms", kinds=["scan2d"])["result"]["scan.method"][0]["type"], "enum")
        both = c.call("vocabulary.terms", kinds=["depth_image", "image"])["result"]
        self.assertEqual(len(both["exposure.auto"]), 2)  # a name two kinds define lists each definition
        for declared in self.reader.settings:
            if declared.term:
                self.assertIn(declared.term, own, declared.name)

    def test_vocabulary_terms_refuses_a_kind_it_has_no_vocabulary_for(self):
        c = self.client()
        for kinds in (["laser_pointer"], "depth_image", [3]):
            err = c.call("vocabulary.terms", kinds=kinds)["error"]
            self.assertEqual(err["code"], -32602, kinds)

    def test_settings_apply_names_the_setting_that_is_wrong(self):
        a = self.client()
        a.call("controller.acquire")
        err = a.call("settings.apply", settings={"fake.preset": "turbo"})["error"]
        self.assertEqual((err["code"], err["data"]), (-32602, {"setting": "fake.preset"}))
        self.assertIn("'fake.preset'", err["message"])
        self.assertIn("high_accuracy", err["message"])
        err = a.call("settings.apply", settings={"fake.noise_mm": 0.3})["error"]
        self.assertEqual((err["code"], err["data"]), (-32602, {"setting": "fake.noise_mm"}))
        self.assertIn("step", err["message"])
        err = a.call("settings.apply", settings={"fake.noise_mm": 99})["error"]
        self.assertIn("outside", err["message"])
        err = a.call("settings.apply", settings={"nope": 1})["error"]
        self.assertEqual((err["code"], err["data"]), (-32602, {"setting": "nope"}))
        self.assertIn("fake.preset", err["message"])
        self.assertEqual(a.call("settings.apply", settings=[1])["error"]["code"], -32602)

    def values(self, client) -> dict:
        return {s["name"]: s["value"] for s in client.call("device.settings")["result"]}

    def test_settings_apply_reaches_the_device_and_reads_back(self):
        a, reader = self.client(), self.client()
        a.call("controller.acquire")
        reply = a.call("settings.apply", settings={"fake.preset": "high_density", "fake.noise_mm": 1.5})["result"]
        self.assertEqual({s["name"]: s["value"] for s in reply["settings"]}, {"fake.preset": "high_density", "fake.noise_mm": 1.5, "detections.threshold": 0.25})
        self.assertEqual(self.values(reader), {"fake.preset": "high_density", "fake.noise_mm": 1.5, "detections.threshold": 0.25})  # a read client sees it too
        self.assertEqual(self.reader.device.noise_mm, 1.5)
        self.assertEqual(reader.call("device.capabilities")["result"]["depth.preset"], "high_density")
        quiet = self.reader.device.depth(3)
        a.call("settings.apply", settings={"fake.noise_mm": 10.0})
        self.assertGreater(float(self.reader.device.depth(3).astype("f8").std()), float(quiet.astype("f8").std()))  # the depth reflects noise

    def test_settings_revert_when_the_controller_releases(self):
        a, b = self.client(), self.client()
        a.call("controller.acquire")
        a.call("settings.apply", settings={"fake.noise_mm": 8.0, "fake.preset": "high_accuracy"})
        a.call("controller.release")
        self.assertEqual(self.values(b), {"fake.preset": "default", "fake.noise_mm": 2.0, "detections.threshold": 0.25})
        self.assertEqual(self.reader.device.noise_mm, 2.0)

    def test_settings_revert_when_the_controller_disconnects(self):
        a, b = self.client(), self.client()
        a.call("controller.acquire")
        a.call("settings.apply", settings={"fake.noise_mm": 8.0})
        self.assertEqual(self.values(b)["fake.noise_mm"], 8.0)
        a.close()
        self.wait_until_free(b)  # acquiring succeeds only after the revert, which is done under the same lock
        self.assertEqual(self.values(b)["fake.noise_mm"], 2.0)

    def test_a_setting_applied_twice_still_reverts_to_what_the_device_had_at_open(self):
        a = self.client()
        a.call("controller.acquire")
        a.call("settings.apply", settings={"fake.noise_mm": 4.0})
        a.call("settings.apply", settings={"fake.noise_mm": 6.0})
        a.call("controller.release")
        self.assertEqual(self.values(a)["fake.noise_mm"], 2.0)

    def test_settings_apply_is_refused_without_the_controller_and_changes_nothing(self):
        a, b = self.client(), self.client()
        err = b.call("settings.apply", settings={"fake.noise_mm": 8.0})["error"]
        self.assertEqual(err["data"]["code"], "not_controller")
        a.call("controller.acquire")
        err = b.call("settings.apply", settings={"fake.noise_mm": 8.0})["error"]
        self.assertEqual(err["data"]["code"], "not_controller")
        self.assertEqual(self.values(b)["fake.noise_mm"], 2.0)

    def test_a_refused_apply_changes_nothing(self):
        a = self.client()
        a.call("controller.acquire")
        self.assertEqual(a.call("settings.apply", settings={"fake.noise_mm": 8.0, "fake.preset": "turbo"})["error"]["code"], -32602)
        self.assertEqual(self.values(a)["fake.noise_mm"], 2.0)

    def test_release_lets_another_acquire(self):
        a, b = self.client(), self.client()
        a.call("controller.acquire")
        self.assertIn("error", b.call("controller.acquire"))
        a.call("controller.release")
        self.assertTrue(b.call("controller.acquire")["result"]["controller"])
        self.assertEqual(a.call("streams.start", names=["depth"])["error"]["data"]["code"], "not_controller")

    def test_a_closed_connection_gives_up_the_controller(self):
        a, b = self.client(), self.client()
        a.call("controller.acquire")
        a.close()
        self.wait_until_free(b)

    def test_the_region_is_any_clients_and_per_connection(self):
        a, b = self.client(), self.client()
        ra = a.call("stats.region", stream="depth", x0=0, y0=0, x1=4, y1=4)["result"]["id"]
        rb = b.call("stats.region", stream="depth", x0=8, y0=8, x1=24, y1=24)["result"]["id"]
        self.assertNotEqual(ra, rb)
        self.assertEqual(sorted(self.reader._regions), sorted([ra, rb]))
        a.call("stats.region", clear=True)
        self.assertEqual(list(self.reader._regions), [rb])
        self.assertEqual(b.call("stats.region", stream="color", x0=0, y0=0, x1=1, y1=1)["error"]["data"]["code"], "device_error")

    def test_the_calibration_is_a_file_whose_bytes_hash_to_the_hash_calibration_read_gives(self):
        import base64
        import hashlib
        import json

        c = self.client()
        read, f = c.call("calibration.read")["result"], c.call("calibration.file")["result"]
        data = base64.b64decode(f["data"])
        self.assertEqual((hashlib.sha256(data).hexdigest(), f["sha256"], f["size"]), (read["sha256"], read["sha256"], len(data)))
        self.assertEqual(json.loads(data), read["calibration"])
        self.assertEqual((f["name"], f["media_type"]), ("FAKE0001-calibration.json", "application/json"))
        self.assertNotIn("controller", json.dumps(c.call("calibration.file")))  # a read: no controller was taken

    def test_a_device_with_no_calibration_has_no_hash_for_it(self):
        # a hash of `{}` is a real-looking 64 hex digits that says nothing: a page showed it as the calibration of a phone
        from outpost_sensor.control import ControlServer
        from outpost_sensor.device import canonical_hash
        from outpost_sensor.drivers.fake import FakeDevice
        from outpost_sensor.reader import Reader

        class Bare(FakeDevice):
            def calibration(self):
                return {}, canonical_hash({})

        reader = Reader(Bare(), "cam", 0)
        server = ControlServer(reader, 0)
        self.addCleanup(lambda: (server.close(), reader.close()))
        c = Rpc(server.port)
        self.addCleanup(c.close)
        self.assertEqual(c.call("calibration.read")["result"], {"calibration": {}, "sha256": ""})
        self.assertEqual(reader.calibration_sha256, "")

    def test_json_rpc_errors(self):
        c = self.client()
        self.assertEqual(c.raw(b"not json")["error"]["code"], -32700)
        self.assertEqual(c.raw(b"[1]")["error"]["code"], -32600)
        self.assertEqual(c.raw(b'{"jsonrpc":"2.0","id":9,"method":"hello","params":[1]}')["error"]["code"], -32600)
        reply = c.raw(b'{"jsonrpc":"2.0","id":7,"method":"nope"}')
        self.assertEqual((reply["error"]["code"], reply["id"]), (-32601, 7))
        c.call("controller.acquire")
        self.assertEqual(c.call("streams.start", names="depth")["error"]["code"], -32602)


class TestLoopbackAndPorts(unittest.TestCase):
    def test_non_loopback_bind_is_refused_by_both_faces(self):
        reader, server = free_reader()
        self.addCleanup(reader.close)
        self.addCleanup(server.close)
        for host in ("0.0.0.0", "192.168.1.5", "example.com", "::"):
            with self.assertRaisesRegex(ValueError, "loopback only"):
                ControlServer(reader, 0, host=host)
            with self.assertRaisesRegex(ValueError, "loopback only"):
                BrowserFace("cam", reader.device.streams(), 0, host=host)

    def test_the_reader_refuses_a_non_loopback_face_and_releases_the_device(self):
        dev = FakeDevice()
        with self.assertRaisesRegex(ValueError, "loopback only"):
            Reader(dev, "cam", 0, host="0.0.0.0")
        self.assertFalse(dev._opened)

    def test_there_is_no_default_port(self):
        for bad in (None, "0", -1, 70000, True):
            with self.assertRaises(ValueError):
                require_port(bad)
        with self.assertRaises(TypeError):
            ControlServer(None)  # type: ignore[call-arg]

    def test_port_zero_gives_a_free_port_and_two_readers_get_different_ones(self):
        r1, s1 = free_reader()
        r2, s2 = free_reader()
        for x in (s1, s2, r1, r2):
            self.addCleanup(x.close)
        ports = {r1.ws_port, r2.ws_port, s1.port, s2.port}
        self.assertEqual(len(ports), 4)
        self.assertTrue(all(p > 0 and p != 8050 for p in ports))

    def test_address_reuse_is_the_control_servers_own_not_the_standard_librarys(self):
        reader, server = free_reader()
        self.addCleanup(reader.close)
        self.addCleanup(server.close)
        self.assertFalse(socketserver.ThreadingTCPServer.allow_reuse_address)
        self.assertTrue(server._server.allow_reuse_address)


if __name__ == "__main__":
    unittest.main()
