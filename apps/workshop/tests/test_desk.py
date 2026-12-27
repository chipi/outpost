"""The Workshop's V4b writes and reader work: the control proxy, the stale check, the live matching, discovery's four offers, accepting a unit
(the units file, written atomically), and presets by checksum. Standard library only; a fake reader on the control seam that keeps the
controller rule, no camera, no browser."""
import base64
import hashlib
import http.server
import io
import json
import os
import socketserver
import threading
import time
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stderr
from unittest import mock

from outpost_workshop import api, cli, desk, seam
from test_app import Base, page, unit

def wait_until(cond, what, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError(f"not within {timeout} s: {what}")


NEW_KINDS = ["alive", "end", "run", "sensor", "tick"]
SHA_A = "a" * 64
SHA_B = "b" * 64
SETTINGS = [{"name": "x.mode", "type": "enum", "value": "one", "what": "A mode.", "source": "https://x", "values": ["one", "two"], "term": None},
            {"name": "x.level", "type": "range", "value": 1.0, "what": "A level.", "source": "https://x", "unit": "mm", "minimum": 0.0, "maximum": 4.0, "step": 0.5, "term": None}]


class ControlFake(socketserver.ThreadingTCPServer):
    """A reader's control seam as libs/sensor/CONTRACT.md says: reads for anyone, one controller, settings.apply for the controller only.
    `log` is [(connection, method)], `connections` the number of connections ever made, `open` the ones still open."""
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, serial="SER-1", model="FakeCam", firmware="1.0.0", sha=SHA_A, ws_port=4321):
        self.serial, self.model, self.firmware, self.sha, self.ws_port = serial, model, firmware, sha, ws_port
        self.log, self.connections, self.open, self.controller, self.applied = [], 0, 0, None, {}
        self.no_device = False  # a reader that sees no device
        self.calibration = {"fake": 1}  # what calibration.read gives; a device with none (the RPLIDAR) gives {}
        self.file_bytes, self.file_sha, self.file_wrong = b'{"calibration":1}', None, None  # the calibration file this fake gives, a hash it names, bytes it sends that do not hash to it
        self.dump, self.dump_wrong = b'{"fake":true}', None  # the maker's own dump this fake gives, and bytes it sends that do not hash to it
        self.lock = threading.Lock()
        outer = self

        class H(socketserver.StreamRequestHandler):
            def handle(h):
                with outer.lock:
                    outer.connections += 1
                    outer.open += 1
                    me = outer.connections
                try:
                    for line in h.rfile:
                        req = json.loads(line)
                        h.wfile.write(json.dumps(outer.answer(me, req)).encode() + b"\n")
                finally:
                    with outer.lock:
                        outer.open -= 1
                        if outer.controller == me:
                            outer.controller, outer.applied = None, {}  # the reader reverts when the holder's connection closes

        super().__init__(("127.0.0.1", 0), H)
        threading.Thread(target=self.serve_forever, args=(0.01,), daemon=True).start()

    @property
    def port(self):
        return self.server_address[1]

    def answer(self, me, req):
        method, params = req["method"], req.get("params") or {}
        with self.lock:
            self.log.append((me, method))
            err = None
            if method == "hello":
                result = {"protocol": "outpost-sensor", "contract": 1, "version": "0.1.0"}
            elif method == "devices.list":
                result = [] if self.no_device else [{"identity": {"maker": "Fake", "model": self.model, "serial": self.serial, "firmware": self.firmware, "hardware_revision": "A", "sdk": "s-1",
                                        "usb_vid": None, "usb_pid": None},
                           "link": {"usb_speed": "3.2", "port_path": "1-2", "through_hub": False}, "name": "cam", "ws_port": self.ws_port}]
            elif method == "streams.list":
                depth = {"name": "depth", "kind": "depth_image", "width": 4, "height": 4, "fps": 5, "encoding": "16UC1", "image": None}
                result = {"offered": [depth], "available": {"depth": [depth, {**depth, "width": 2, "height": 2, "fps": 2}]}, "active": []}
            elif method == "drivers.list":
                result = [{"name": "fake", "status": "ok", "detail": "", "api": 1, "kinds": ["depth_image"], "hardware": False},
                          {"name": "oak", "status": "sdk missing", "detail": "No module named 'depthai'", "api": 1, "kinds": ["depth_image", "image", "detections"], "hardware": True}]
            elif method == "calibration.read":
                result = {"calibration": self.calibration, "sha256": self.sha}
            elif method == "calibration.file":
                data = self.file_bytes
                result = {"name": "fake-calibration.json", "media_type": "application/json", "sha256": self.file_sha or hashlib.sha256(data).hexdigest(), "size": len(data),
                          "data": base64.b64encode(self.file_wrong or data).decode()}
            elif method == "device.dump":
                dump = self.dump
                result = {"available": False} if dump is None else {"available": True, "format": "fake-json", "name": "fake.json", "media_type": "application/json",
                                                                   "sha256": hashlib.sha256(dump).hexdigest(), "size": len(dump),
                                                                   **({"data": base64.b64encode(self.dump_wrong or dump).decode()} if params.get("data") is True else {})}
            elif method == "device.settings":
                result = [{**s, "value": self.applied.get(s["name"], s["value"])} for s in SETTINGS]
            elif method == "controller.acquire":
                if self.controller not in (None, me):
                    err = {"code": -32000, "message": "another client holds the controller", "data": {"code": "held"}}
                else:
                    self.controller, result = me, {"controller": True}
            elif method == "controller.release":
                if self.controller == me:
                    self.controller, self.applied = None, {}
                result = {"controller": False}
            elif method in ("settings.apply", "streams.start", "streams.stop"):
                if self.controller != me:
                    err = {"code": -32000, "message": "needs the controller", "data": {"code": "not_controller"}}
                else:
                    self.applied.update(params.get("settings", {}))
                    result = {"settings": [{**s, "value": self.applied.get(s["name"], s["value"])} for s in SETTINGS]}
            else:
                result = {}
        return {"jsonrpc": "2.0", "id": req.get("id"), **({"error": err} if err else {"result": result})}

    def methods(self, me=None):
        return [m for c, m in self.log if me in (None, c)]


class StandInObservatory(http.server.ThreadingHTTPServer):
    """A stand-in Observatory: GET /api/v1/runs answers `runs` for any query (`status` is its HTTP status), GET /api/v1/health answers `ok` and, unless `kinds` is None,
    `record_kinds` (an older Observatory has no such field; `health_status` makes the health fail). Keeps the paths it was asked."""
    daemon_threads = True

    def __init__(self, runs=None, status=200, kinds=NEW_KINDS, health_status=200):
        self.paths, self.runs, self.status, self.kinds, self.health_status = [], runs if runs is not None else [], status, kinds, health_status
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.paths.append(self.path)
                if self.path == "/api/v1/health":
                    code, doc = outer.health_status, ({"ok": True, **({"record_kinds": outer.kinds} if outer.kinds is not None else {})} if outer.health_status == 200 else {"error": "boom"})
                else:
                    code, doc = outer.status, outer.runs if outer.status == 200 else {"error": "boom"}
                body = json.dumps(doc).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        super().__init__(("127.0.0.1", 0), H)
        threading.Thread(target=self.serve_forever, args=(0.01,), daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


class Desk(Base):
    def new_observatory(self, **kw):
        """A stand-in Observatory that knows the `alive` record unless `kinds` says otherwise; stopped with the test."""
        o = StandInObservatory(**kw)
        self.addCleanup(o.server_close)
        self.addCleanup(o.shutdown)
        return o

    def start_with(self, *readers, state=None, ws=None, recordings=None, observatory=None, ws_public=None, recordings_public=None):
        """A Workshop over these ControlFakes, named r1, r2 ..."""
        fakes = {f"r{i}": r for i, r in enumerate(readers, 1)}
        for r in readers:
            self.addCleanup(r.server_close)
            self.addCleanup(r.shutdown)
        self.start({n: ("127.0.0.1", r.port) for n, r in fakes.items()}, state=state, ws_ports=ws or {}, recordings_ports=recordings or {}, observatory=observatory,
                   ws_public=ws_public, recordings_public=recordings_public)
        return self

    def start(self, readers=None, state=None, ws_ports=None, recordings_ports=None, observatory=None, ws_public=None, recordings_public=None):
        self.server = __import__("outpost_workshop.server", fromlist=["x"]).WorkshopServer(0, api.Workshop(self.sensors, self.units_file, readers, state, ws_ports, recordings_ports, observatory=observatory,
                                                                                                            ws_public=ws_public, recordings_public=recordings_public))
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"

    def test_a_reader_gives_its_own_drivers_and_the_page_asked_only_for_the_read(self):
        reader = ControlFake()
        self.start_with(reader)
        (r,) = self.j("/api/v1/drivers")[1]["readers"]
        self.assertEqual([(d["name"], d["status"]) for d in r["drivers"]], [("fake", "ok"), ("oak", "sdk missing")])
        self.assertIsNone(r["drivers_why"])
        self.assertIn("drivers.list", reader.methods())
        self.assertNotIn("controller.acquire", reader.methods())  # a read: the Workshop took no controller to ask it
        status, body = self.post("/api/v1/readers/r1/rpc", {"jsonrpc": "2.0", "id": 1, "method": "drivers.list"})
        self.assertEqual((status, [d["name"] for d in body["result"]]), (200, ["fake", "oak"]))

    def test_a_reader_that_is_down_has_no_drivers_and_says_why(self):
        reader = ControlFake()
        port = reader.port
        reader.shutdown()
        reader.server_close()
        self.start({"gone": ("127.0.0.1", port)})
        (r,) = self.j("/api/v1/drivers")[1]["readers"]
        self.assertEqual((r["reachable"], r["drivers"]), (False, None))
        self.assertTrue(r["drivers_why"])

    def post(self, path, body, headers=None, raw=None):
        h = {"Content-Type": "application/json", **(headers or {})}
        req = urllib.request.Request(self.base + path, data=raw if raw is not None else json.dumps(body).encode(), headers=h, method="POST")
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def rpc(self, name, method, **params):
        return self.post(f"/api/v1/readers/{name}/rpc", {"jsonrpc": "2.0", "id": 5, "method": method, **({"params": params} if params else {})})


class InstallationFile(unittest.TestCase):
    """Readers are named by the lab's installation file (ADR-0042 decision 3, runfile.installation), not a flag."""

    def path(self, doc):
        import tempfile

        d = tempfile.mkdtemp(prefix="installation-", dir=os.environ.get("TMPDIR"))
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        path = os.path.join(d, "installation.json")
        with open(path, "w") as f:
            f.write(doc if isinstance(doc, str) else json.dumps(doc))
        return path

    def load(self, doc):
        return seam.from_installation(cli.load(self.path(doc if isinstance(doc, str) else {"installation": 1, **doc})))

    def test_a_reader_carries_the_control_the_browser_and_the_recordings_port(self):
        readers, ws, rec, private, others = self.load({"readers": {"a": {"control": 5, "ws": 6, "recordings": 8}, "b-1": {"host": "localhost", "control": 7}}})
        self.assertEqual(readers, {"a": ("127.0.0.1", 5), "b-1": ("localhost", 7)})
        self.assertEqual((ws, rec, private, others), ({"a": 6}, {"a": 8}, None, []))
        self.assertEqual(self.load({}), ({}, {}, {}, None, []))
        self.assertEqual(seam.from_installation(None), ({}, {}, {}, None, []))

    def test_a_bad_file_is_refused_with_its_reason(self):
        for bad, why in (({"readers": {"A": {"control": 5}}}, "lower-case"), ({"readers": {"a": {"control": 0}}}, r"readers\.a\.control"), ({"readers": {"a": {"control": 5, "ws": 70000}}}, r"readers\.a\.ws"),
                         ({"readers": {"a": {"control": 5, "recordings": "8"}}}, r"readers\.a\.recordings"), ({"readers": {"a": {"control": 5, "port": 9}}}, "unknown keys"),
                         ({"readers": {"a": {"ws": 6}}}, "with `control`"), ({"readers": {"a": {"host": "10.0.0.1", "control": 5}}}, "loopback"), ({"readers": []}, "'readers'"),
                         ({"recordings": ""}, "Delete the line"), ({"recordings": 5}, "Delete the line"), ({"recordings": "/Volumes/Sensors/recordings"}, "Delete the line"), ("not json", "not JSON")):
            with self.subTest(bad), self.assertRaisesRegex(ValueError, why):
                self.load(bad)

    def test_a_named_file_that_is_missing_is_refused(self):
        with self.assertRaisesRegex(ValueError, "no installation file"):
            cli.load("/nonexistent/installation.json")

    def test_no_file_named_and_none_there_is_no_installation(self):
        with mock.patch.dict(os.environ, {"OUTPOST_INSTALLATION": "/nonexistent/installation.json"}):
            self.assertIsNone(cli.load(None))

    def test_the_workshops_file_of_before_integration_is_refused_saying_what_to_add(self):
        path = self.path({"readers": {"a": {"control": 5}}, "recordings": "/r"})
        with self.assertRaisesRegex(ValueError, r'add "installation": 1'):
            cli.load(path)

    def test_with_no_installation_the_command_needs_the_units_and_the_state(self):
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"OUTPOST_INSTALLATION": "/nonexistent/installation.json"}), redirect_stderr(err):
            self.assertEqual(cli.main(["serve", "--port", "0", "--units", __file__]), 2)
        self.assertIn("--state DIR", err.getvalue())


class Proxy(Desk):
    def test_a_read_is_passed_and_takes_no_controller(self):
        fake = ControlFake()
        self.start_with(fake)
        status, reply = self.rpc("r1", "device.settings")
        self.assertEqual((status, reply["id"], reply["result"][0]["name"]), (200, 5, "x.mode"))
        self.assertEqual(fake.methods(), ["device.settings"])

    def test_the_vocabulary_is_a_read_with_its_params_and_takes_no_controller(self):
        fake = ControlFake()
        self.start_with(fake)
        self.assertEqual(self.rpc("r1", "vocabulary.terms", kinds=["depth_image"])[0], 200)
        self.assertEqual(fake.methods(), ["vocabulary.terms"])

    def test_the_workshop_takes_the_controller_for_a_control_call_once_on_one_connection(self):
        fake = ControlFake()
        self.start_with(fake)
        self.rpc("r1", "device.settings")
        reply = self.rpc("r1", "settings.apply", settings={"x.level": 2.0})[1]
        self.assertEqual({s["name"]: s["value"] for s in reply["result"]["settings"]}["x.level"], 2.0)
        self.rpc("r1", "settings.apply", settings={"x.mode": "two"})
        self.assertEqual(fake.methods(), ["device.settings", "controller.acquire", "settings.apply", "settings.apply"])
        self.assertEqual(fake.connections, 1)
        self.assertEqual(fake.controller, 1)

    def test_release_gives_the_controller_up_and_the_reader_reverts_and_the_next_call_acquires_again(self):
        fake = ControlFake()
        self.start_with(fake)
        self.rpc("r1", "settings.apply", settings={"x.level": 2.0})
        self.assertEqual(self.rpc("r1", "controller.release")[1]["result"], {"controller": False})
        self.assertEqual((fake.controller, fake.applied), (None, {}))
        self.rpc("r1", "settings.apply", settings={"x.level": 3.0})
        self.assertEqual(fake.methods().count("controller.acquire"), 2)

    def test_release_without_holding_is_answered_without_asking_the_reader(self):
        fake = ControlFake()
        self.start_with(fake)
        self.assertEqual(self.rpc("r1", "controller.release")[1]["result"], {"controller": False})
        self.assertEqual(fake.methods(), [])

    def test_a_page_cannot_acquire_by_name_or_call_what_is_not_listed(self):
        fake = ControlFake()
        self.start_with(fake)
        for method in ("controller.acquire", "device.reboot", "calibration.write", "x"):
            self.assertEqual(self.rpc("r1", method)[1]["error"]["code"], -32601, method)
        self.assertEqual(fake.methods(), [])

    def test_a_reader_whose_controller_is_held_by_another_client_says_so_to_the_page(self):
        fake = ControlFake()
        self.start_with(fake)
        other = seam.ReaderLink(("127.0.0.1", fake.port))
        self.addCleanup(other.close)
        other.call("settings.apply", {"settings": {"x.level": 1.0}})
        err = self.rpc("r1", "settings.apply", settings={"x.level": 2.0})[1]["error"]
        self.assertEqual(err["data"]["code"], "held")
        self.assertEqual(self.rpc("r1", "device.settings")[1]["result"][1]["value"], 1.0)  # reads still work

    def test_an_unknown_reader_and_a_reader_that_is_down(self):
        fake = ControlFake()
        self.start_with(fake)
        self.assertEqual(self.rpc("nope", "hello")[0], 404)
        fake.shutdown()
        fake.server_close()
        status, body = self.rpc("r1", "hello")
        self.assertEqual((status, body["error"]["code"]), (502, "reader_unreachable"))

    def test_a_connection_gone_stale_is_replaced_once_and_the_controller_is_taken_again(self):
        fake = ControlFake()
        self.start_with(fake)
        self.rpc("r1", "settings.apply", settings={"x.level": 2.0})
        link = self.server.workshop._links["r1"]
        link._sock.shutdown(2)  # the reader restarted: the Workshop's end is dead
        wait_until(lambda: fake.controller is None, "the fake's handler noticed the close and gave the controller up")
        reply = self.rpc("r1", "settings.apply", settings={"x.mode": "two"})[1]
        self.assertIn("result", reply)
        self.assertEqual(fake.connections, 2)

    def test_closing_the_workshop_closes_its_connection_so_the_reader_reverts(self):
        fake = ControlFake()
        self.start_with(fake)
        self.rpc("r1", "settings.apply", settings={"x.level": 2.0})
        self.assertEqual(fake.open, 1)
        self.server.workshop.close()
        wait_until(lambda: fake.open == 0, "the fake's handler noticed the close")
        self.assertEqual((fake.open, fake.controller, fake.applied), (0, None, {}))

    def test_a_post_must_be_json_from_our_own_origin_and_well_formed(self):
        fake = ControlFake()
        self.start_with(fake)
        path = "/api/v1/readers/r1/rpc"
        self.assertEqual(self.post(path, {}, headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.post(path, {}, headers={"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.post(path, {}, headers={"Origin": self.base})[0], 400)  # our origin passes; an empty object is not a request
        self.assertEqual(self.post(path, None, raw=b"not json")[0], 400)
        self.assertEqual(self.post(path, {"method": "hello", "params": [1]})[0], 400)
        self.assertEqual(self.post(path, {}, headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(fake.methods(), [])


class Stale(unittest.TestCase):
    def rec(self, **over):
        return {"firmware": "1.0.0", "factory_calibration": {"file": "f", "sha256": SHA_A, "read_at": "2026-12-15"}, **over}

    def test_the_same_firmware_and_calibration_is_not_stale(self):
        s = desk.stale_check(self.rec(), {"firmware": "1.0.0"}, SHA_A)
        self.assertEqual((s["stale"], s["reasons"], [c["state"] for c in s["checks"]]), (False, [], ["same", "same"]))

    def test_a_different_firmware_or_calibration_is_stale_with_the_reason(self):
        s = desk.stale_check(self.rec(), {"firmware": "1.1.0"}, SHA_B)
        self.assertTrue(s["stale"])
        self.assertIn("firmware is 1.1.0, the unit record says 1.0.0", s["reasons"][0])
        self.assertIn("calibration changed", s["reasons"][1])
        self.assertIn(SHA_B[:12], s["reasons"][1])

    def test_what_the_record_or_the_device_does_not_give_is_not_a_difference(self):
        s = desk.stale_check({"firmware": None}, {"firmware": ""}, None)
        self.assertEqual((s["stale"], [c["state"] for c in s["checks"]]), (False, ["not_recorded", "not_recorded"]))
        s = desk.stale_check(self.rec(), {"firmware": ""}, None)
        self.assertEqual((s["stale"], [c["state"] for c in s["checks"]]), (False, ["not_read", "not_read"]))


class Live(Desk):
    def setUp(self):
        super().setUp()
        self.put_page(page("tst", driver="fake", match={"model": "FakeCam"}))

    def test_the_reader_that_has_the_unit_by_serial_is_named_with_its_browser_address(self):
        self.put_units({"T-1": unit("tst", serial="SER-1", firmware="1.0.0", factory_calibration={"file": "f", "sha256": SHA_A, "read_at": "2026-12-15"})})
        self.start_with(ControlFake(), ControlFake(serial="OTHER"), ws={"r1": 9999})
        body = self.j("/api/v1/units/T-1/live")[1]
        self.assertEqual((body["reader"]["name"], body["reader"]["ws"], body["reader"]["rpc"]), ("r1", "ws://127.0.0.1:9999", "api/v1/readers/r1/rpc"))
        self.assertEqual((body["stale"]["stale"], body["state"]), (False, "live"))

    def test_the_public_bases_are_given_beside_the_loopback_address_which_is_unchanged(self):
        """ADR-0042's amendment of 2026-12-23: the page chooses by where it is; the loopback `ws` and `recordings` are what they were, and a reader with no public base gives none."""
        self.put_units({"T-1": unit("tst", serial="SER-1")})
        self.start_with(ControlFake(), ws={"r1": 9999}, recordings={"r1": 9998}, ws_public={"r1": "wss://reader.example.net/"}, recordings_public={"r1": "https://rec.example.net/"})
        r = self.j("/api/v1/units/T-1/live")[1]["reader"]
        self.assertEqual((r["ws"], r["recordings"]), ("ws://127.0.0.1:9999", "http://127.0.0.1:9998/"))
        self.assertEqual((r["ws_public"], r["recordings_public"]), ("wss://reader.example.net/", "https://rec.example.net/"))

    def test_a_reader_with_no_public_base_gives_none_not_the_loopback_address(self):
        self.put_units({"T-1": unit("tst", serial="SER-1")})
        self.start_with(ControlFake(), ws={"r1": 9999})
        r = self.j("/api/v1/units/T-1/live")[1]["reader"]
        self.assertEqual((r["ws"], r["ws_public"], r["recordings_public"]), ("ws://127.0.0.1:9999", None, None))

    def test_the_public_bases_come_from_the_installation_file(self):
        inst = cli.load(self.installation({"installation": 1, "readers": {"r1": {"control": 5, "ws": 6, "recordings": 7, "ws_public": "wss://reader.example.net/",
                                                                                 "recordings_public": "https://rec.example.net/"}, "r2": {"control": 8}}}))
        self.assertEqual(seam.public_from_installation(inst), ({"r1": "wss://reader.example.net/"}, {"r1": "https://rec.example.net/"}))
        self.assertEqual(seam.public_from_installation(None), ({}, {}))
        self.assertEqual(seam.from_installation(inst)[:3], ({"r1": ("127.0.0.1", 5), "r2": ("127.0.0.1", 8)}, {"r1": 6}, {"r1": 7}))

    def installation(self, doc):
        import tempfile

        d = tempfile.mkdtemp(prefix="installation-", dir=os.environ.get("TMPDIR"))
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        path = os.path.join(d, "installation.json")
        with open(path, "w") as f:
            f.write(json.dumps(doc))
        return path

    def test_the_browser_address_falls_back_to_the_one_the_reader_reports(self):
        self.put_units({"T-1": unit("tst", serial="SER-1")})
        self.start_with(ControlFake(ws_port=4321))
        self.assertEqual(self.j("/api/v1/units/T-1/live")[1]["reader"]["ws"], "ws://127.0.0.1:4321")

    def test_a_changed_calibration_or_firmware_marks_the_unit_stale_and_the_unit_is_still_live(self):
        self.put_units({"T-1": unit("tst", serial="SER-1", firmware="0.9", factory_calibration={"file": "f", "sha256": SHA_B, "read_at": "2026-12-15"})})
        self.start_with(ControlFake())
        body = self.j("/api/v1/units/T-1/live")[1]
        self.assertTrue(body["stale"]["stale"])
        self.assertEqual((body["state"], len(body["stale"]["reasons"])), ("stale", 2))
        self.assertIsNotNone(body["reader"])
        self.assertEqual(self.rpc("r1", "streams.list")[0], 200)  # not refused

    def test_no_reader_has_it_and_why(self):
        self.put_units({"T-1": unit("tst", serial="SER-1"), "T-2": unit("tst", serial=None)})
        self.assertIn("no reader configured", self.j("/api/v1/units/T-1/live")[1]["why"])
        self.assertEqual(self.j("/api/v1/units/T-1/live")[1]["state"], "no_reader")
        self.start_with(ControlFake(serial="OTHER"))
        body = self.j("/api/v1/units/T-1/live")[1]
        self.assertEqual((body["reader"], body["stale"], body["state"]), (None, None, "no_reader"))
        self.assertIn("OTHER", body["why"])
        self.assertIn("no serial", self.j("/api/v1/units/T-2/live")[1]["why"])
        self.assertEqual(self.j("/api/v1/units/T-2/live")[1]["state"], "no_reader")
        self.assertEqual(self.j("/api/v1/units/nope/live")[0], 404)

    def test_the_state_says_unplugged_when_the_reader_answers_with_no_device_and_offline_when_one_does_not_answer(self):
        self.put_units({"T-1": unit("tst", serial="SER-1")})
        empty = ControlFake()
        empty.no_device = True
        self.start_with(empty)
        self.assertEqual(self.j("/api/v1/units/T-1/live")[1]["state"], "unplugged")
        gone = ControlFake()
        gone.server_close()
        self.start({"r1": ("127.0.0.1", empty.port), "r2": ("127.0.0.1", gone.port)})
        body = self.j("/api/v1/units/T-1/live")[1]
        self.assertEqual((body["state"], body["reader"]), ("offline", None))


class Discover(Desk):
    def setUp(self):
        super().setUp()
        self.put_page(page("tst", driver="fake", match={"model": "FakeCam"}))
        self.units_file.write_text(json.dumps({"T-1": unit("tst", serial="KNOWN", firmware="1.0.0")}))

    def offers(self):
        status, body = self.j("/api/v1/discover")
        self.assertEqual(status, 200)
        return body["offers"]

    def test_a_unit_the_inventory_knows_is_offered_nothing_but_its_stale_check(self):
        self.start_with(ControlFake(serial="KNOWN", firmware="2.0.0"))
        (o,) = self.offers()
        self.assertEqual((o["offer"], o["unit"], o["stale"]["stale"]), ("known_unit", "T-1", True))
        self.assertIn("firmware", o["stale"]["reasons"][0])

    def test_a_new_unit_of_a_known_model_comes_with_a_record_filled_from_the_device(self):
        before = self.units_file.read_text()
        self.start_with(ControlFake(serial="NEW", firmware="1.2.3"))
        (o,) = self.offers()
        d = o["draft"]
        self.assertEqual((o["offer"], o["sensor"]["id"], o["needs"]), ("new_unit", "tst", ["label", "where"]))
        self.assertEqual((o["sensor"]["status"], o["sensor"]["badge"]), ("draft", "unknown"))  # a draft's offer is never `ok`: the model has not been checked
        self.assertEqual((d["sensor"], d["serial"], d["firmware"], d["hardware_revision"]), ("tst", "NEW", "1.2.3", "A"))
        self.assertEqual(d["factory_calibration"]["sha256"], SHA_A)
        self.assertIn("USB 3.2 at 1-2, direct", d["notes"])
        self.assertIn("modes offered: depth 4 x 4 at 5 fps (16UC1) or 2 x 2 at 2 fps (16UC1)", d["notes"])  # RFC-0046 section 3.5: the modes are in the record, from the reader
        self.assertNotIn("where", d)
        self.assertEqual(self.units_file.read_text(), before)  # offering writes nothing

    def test_the_model_is_matched_by_the_pages_match_exact_or_by_pattern_and_usb_ids(self):
        self.put_page(page("pat", driver="fake", match={"model": "Fake*", "usb": {"vid": "1234"}}))
        self.put_page(page("tst", driver="fake", match={"model": "Other"}))
        self.start_with(ControlFake(serial="NEW", model="FakeCam"))
        self.assertEqual(self.offers()[0]["sensor"]["id"], "pat")
        self.assertTrue(desk.model_matches({"match": {"model": "OAK-D-LITE-AF"}}, {"model": "oak-d-lite-af"}))
        self.assertFalse(desk.model_matches({"match": {"model": "A", "usb": {"vid": "1234"}}}, {"model": "A", "usb_vid": "9999"}))
        self.assertTrue(desk.model_matches({"match": {"model": "A", "usb": {"vid": "1234"}}}, {"model": "A", "usb_vid": None}))
        self.assertFalse(desk.model_matches({"driver": "x"}, {"model": "A"}))

    def test_a_model_the_catalog_lacks_gets_its_identity_and_the_manual_steps_and_calls_no_agent(self):
        self.start_with(ControlFake(serial="NEW", model="Strange 9"))
        (o,) = self.offers()
        self.assertEqual((o["offer"], o["agent"], o["device"]["identity"]["model"]), ("new_model", False, "Strange 9"))
        self.assertTrue(any("sensor.json" in s for s in o["steps"]))
        self.assertTrue(any("calls no agent" in s for s in o["steps"]))
        urls = [link["url"] for link in o["links"]]
        self.assertEqual(urls[:2], ["https://github.com/chipi/outpost/blob/main/sensors/README.md", "https://github.com/chipi/outpost/blob/main/sensors/oak/sensor.json"])
        self.assertEqual(urls[2], "https://chipi.github.io/outpost/rfc/RFC-0043-sensor-profiles-and-units/#32-the-sensor-page-sensorjson")

    def test_nothing_seen_lists_the_readers_the_drivers_and_how_to_bring_one(self):
        (o,) = self.offers()
        self.assertEqual((o["offer"], o["summary"], o["readers"]), ("nothing", "no reader is configured", []))
        self.assertEqual(o["drivers"], [])
        self.assertIn("outpost-sensor serve", o["how"])
        down = ControlFake()
        port = down.port
        down.shutdown()
        down.server_close()
        self.start({"gone": ("127.0.0.1", port)})
        (o,) = self.offers()
        self.assertEqual((o["offer"], o["readers"][0]["reachable"]), ("nothing", False))
        self.assertEqual(o["drivers"][0]["drivers"], [])
        self.assertIn("Connection refused", o["drivers"][0]["why"])  # a reader that is down lists none, and says why



    def test_counts_say_how_many_of_each_offer_and_how_many_are_stale(self):
        (o,) = self.offers()
        self.assertEqual(self.j("/api/v1/discover")[1]["counts"], {"devices": 0, "known_unit": 0, "new_unit": 0, "new_model": 0, "stale": 0, "nothing": 1})
        self.start_with(ControlFake(serial="KNOWN", firmware="2.0.0"), ControlFake(serial="NEW"), ControlFake(serial="NEW2"), ControlFake(serial="X", model="Strange 9"))
        self.assertEqual(self.j("/api/v1/discover")[1]["counts"], {"devices": 4, "known_unit": 1, "new_unit": 2, "new_model": 1, "stale": 1, "nothing": 0})
        self.start_with(ControlFake(serial="KNOWN", firmware="1.0.0"))
        self.assertEqual(self.j("/api/v1/discover")[1]["counts"]["stale"], 0)

    def test_an_offer_carries_the_pictures_of_its_models_page(self):
        self.start_with(ControlFake(serial="KNOWN"), ControlFake(serial="NEW"), ControlFake(serial="X", model="Strange 9"))
        known, new, model = self.offers()
        self.assertEqual(known["sensor"], {"id": "tst", "name": "Test tst", "pictures": [], "picture_ground": None, "kinds": known["sensor"]["kinds"]})
        self.assertEqual((new["sensor"]["pictures"], new["sensor"]["picture_ground"]), ([], None))
        self.assertEqual(known["sensor"]["kinds"], new["sensor"]["kinds"])
        self.assertEqual(known["sensor"]["kinds"], self.j("/api/v1/sensors")[1]["sensors"][0]["kinds"])
        self.assertNotIn("sensor", model)

    def test_all_four_can_be_offered_at_once_from_several_readers(self):
        self.start_with(ControlFake(serial="KNOWN"), ControlFake(serial="NEW"), ControlFake(serial="X", model="Strange 9"))
        self.assertEqual([o["offer"] for o in self.offers()], ["known_unit", "new_unit", "new_model"])


class Plugged(Desk):
    """The "nothing" offer and the kind page, which list the drivers the running readers have installed (RFC-0046 sections 3.5 and 3.7)."""

    def test_nothing_seen_with_a_reader_up_lists_its_installed_drivers_and_the_kinds_they_read(self):
        reader = ControlFake()
        reader.no_device = True
        self.start_with(reader)
        (o,) = self.post("/api/v1/readers/r1/rpc", {"jsonrpc": "2.0", "id": 1, "method": "hello"}) and self.j("/api/v1/discover")[1]["offers"]
        self.assertEqual(o["offer"], "nothing")
        (r,) = o["drivers"]
        self.assertEqual((r["reader"], r["why"]), ("r1", None))
        self.assertEqual([(d["name"], d["status"], d["kinds"]) for d in r["drivers"]],
                         [("fake", "ok", ["depth_image"]), ("oak", "sdk missing", ["depth_image", "image", "detections"])])

    def test_the_kind_lists_the_drivers_that_read_it_installed_or_not_with_the_sdk_present_or_not(self):
        self.put_page(page("tst", kind="depth_image", driver="realsense"))
        self.start_with(ControlFake())
        kinds = {k["kind"]: k for k in self.j("/api/v1/kinds")[1]["kinds"]}
        depth = {d["name"]: d for d in kinds["depth_image"]["drivers"]}
        self.assertEqual((depth["fake"]["status"], depth["oak"]["status"]), ("ok", "sdk missing"))
        self.assertEqual(depth["oak"]["readers"], [{"reader": "r1", "status": "sdk missing", "detail": "No module named 'depthai'"}])
        self.assertEqual(depth["realsense"]["status"], "not installed")  # a model names it and no running reader lists it
        self.assertEqual([d["name"] for d in kinds["image"]["drivers"]], ["oak"])
        self.assertEqual(kinds["scan2d"]["drivers"], [])

    def test_with_no_reader_answering_the_drivers_are_not_known_and_the_page_says_why(self):
        self.put_page(page("tst", kind="depth_image", driver="realsense"))
        self.start()
        k = next(k for k in self.j("/api/v1/kinds")[1]["kinds"] if k["kind"] == "depth_image")
        self.assertEqual((k["drivers_why"], [(d["name"], d["status"]) for d in k["drivers"]]), ("no reader configured", [("realsense", "unknown")]))


class AddUnit(Desk):
    def setUp(self):
        super().setUp()
        self.record = {**unit("tst", serial="NEW"), "where": {"desk": "the operator's"}, "history": []}

    def add(self, label="N-1", **over):
        return self.post("/api/v1/units", {"label": label, "unit": {**self.record, **over}})

    def file(self):
        return json.loads(self.units_file.read_text())

    def test_a_new_unit_is_written_with_a_history_entry_and_listed(self):
        status, body = self.add()
        self.assertEqual((status, body["unit"]["label"], body["unit"]["badge"]), (201, "N-1", "ok"))
        saved = self.file()
        self.assertEqual(list(saved), ["T-1", "N-1"])
        self.assertEqual(saved["N-1"]["history"], [{"at": desk.today(), "where": {"desk": "the operator's"}, "by": "operator"}])
        self.assertEqual(saved["T-1"], unit("tst"))  # the others are as they were
        self.assertEqual(self.j("/api/v1/units")[1]["total"], 2)

    def test_the_write_is_a_temp_file_in_the_same_folder_synced_then_renamed(self):
        calls = []
        real_replace, real_fsync = os.replace, os.fsync
        with mock.patch("os.replace", side_effect=lambda a, b: (calls.append(("replace", os.path.dirname(a), b)), real_replace(a, b))[1]), \
                mock.patch("os.fsync", side_effect=lambda fd: (calls.append(("fsync",)), real_fsync(fd))[1]):
            self.assertEqual(self.add()[0], 201)
        kinds = [c[0] for c in calls]
        self.assertLess(kinds.index("fsync"), kinds.index("replace"))  # the data is on disk before the rename
        (_, tmp_dir, target) = next(c for c in calls if c[0] == "replace")
        self.assertEqual((tmp_dir, str(target)), (str(self.root), str(self.units_file)))
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.endswith(".tmp")], [])

    def test_a_failed_write_leaves_the_file_as_it_was_and_no_temp_file(self):
        before = self.units_file.read_text()
        with mock.patch("os.replace", side_effect=OSError("disk gone")), self.assertLogs("outpost_workshop", "ERROR"):
            self.assertEqual(self.add()[0], 500)
        self.assertEqual(self.units_file.read_text(), before)
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.endswith(".tmp")], [])

    def with_reader(self, **over):
        reader = ControlFake(serial="NEW", sha=SHA_A)
        for k, v in over.items():
            setattr(reader, k, v)
        self.start_with(reader)
        self.record["factory_calibration"] = {"file": "reader r1: calibration.read (the hash only; no file was saved)", "sha256": SHA_A, "read_at": desk.today()}
        return reader

    def test_with_the_reader_the_factory_calibration_is_saved_beside_the_units_file_named_by_its_sha256(self):
        data = b'{"calibration":1}'
        sha = hashlib.sha256(data).hexdigest()
        reader = self.with_reader(file_sha=sha)
        self.record["factory_calibration"]["sha256"] = sha
        status, body = self.post("/api/v1/units", {"label": "N-1", "unit": self.record, "reader": "r1"})
        self.assertEqual(status, 201, body)
        saved = self.units_file.parent / f"{sha}.json"
        self.assertEqual(saved.read_bytes(), data)
        self.assertEqual(self.file()["N-1"]["factory_calibration"], {"file": f"{sha}.json", "sha256": sha, "read_at": desk.today()})
        self.assertNotIn("controller.acquire", reader.methods())  # a read

    def test_a_device_whose_calibration_is_not_the_offers_is_refused_and_nothing_is_written(self):
        self.with_reader()  # the fake's file hashes to something other than SHA_A, which the record names
        before = self.units_file.read_text()
        status, body = self.post("/api/v1/units", {"label": "N-1", "unit": self.record, "reader": "r1"})
        self.assertEqual((status, body["error"]["code"]), (409, "calibration_changed"))
        self.assertEqual(self.units_file.read_text(), before)
        self.assertEqual(sorted(p.name for p in self.units_file.parent.iterdir() if p.suffix == ".json"), [self.units_file.name])

    def test_bytes_that_do_not_hash_to_what_the_reader_named_and_an_unknown_reader_are_refused(self):
        data = b'{"calibration":1}'
        sha = hashlib.sha256(data).hexdigest()
        self.with_reader(file_sha=sha, file_wrong=b"other")
        self.record["factory_calibration"]["sha256"] = sha
        status, body = self.post("/api/v1/units", {"label": "N-1", "unit": self.record, "reader": "r1"})
        self.assertEqual((status, body["error"]["code"]), (502, "reader_error"))
        self.assertEqual(self.post("/api/v1/units", {"label": "N-1", "unit": self.record, "reader": "nobody"})[0], 404)
        self.assertEqual(list(self.file()), ["T-1"])

    def test_without_a_reader_the_record_is_as_it_was_posted_and_no_file_is_written(self):
        self.with_reader()
        self.assertEqual(self.post("/api/v1/units", {"label": "N-1", "unit": self.record})[0], 201)
        self.assertIn("no file was saved", self.file()["N-1"]["factory_calibration"]["file"])

    def test_a_duplicate_label_or_serial_is_refused_and_writes_nothing(self):
        before = self.units_file.read_text()
        self.assertEqual(self.add("T-1")[1]["error"]["code"], "duplicate_label")
        self.assertEqual(self.add("N-2", serial="1")[1]["error"]["code"], "duplicate_serial")  # unit() in test_app has serial "1"
        self.assertEqual(self.units_file.read_text(), before)
        self.assertEqual(self.add()[0], 201)
        self.assertEqual(self.add("N-3", serial="NEW")[0], 409)

    def test_an_invalid_record_is_refused_with_the_validators_words_and_writes_nothing(self):
        before = self.units_file.read_text()
        for over, words in (({"where": {"garage": "x"}}, "where"), ({"sensor": "ghost"}, "no page"), ({"status": "great"}, "status"), ({"colour": "red"}, "unknown fields"),
                            ({"since": "yesterday"}, "date"), ({"factory_calibration": {"file": "f", "sha256": "xyz", "read_at": "2026-12-15"}}, "sha256")):
            status, body = self.add(**over)
            self.assertEqual((status, body["error"]["code"]), (422, "invalid_unit"), over)
            self.assertIn(words, body["error"]["message"], over)
        for bad in ({"label": "N-1"}, {"label": "N-1", "unit": [], }, {"label": 4, "unit": {}}, {"label": "N-1", "unit": {}, "x": 1}):
            self.assertEqual(self.post("/api/v1/units", bad)[0], 400, bad)
        self.assertEqual(self.post("/api/v1/units", {"label": "  ", "unit": self.record})[0], 422)
        self.assertEqual(self.units_file.read_text(), before)

    def test_no_sensor_page_and_no_profile_is_written(self):
        def snapshot():
            return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in self.sensors.rglob("*") if p.is_file()}
        before = snapshot()
        self.assertEqual(self.add()[0], 201)
        self.assertEqual(snapshot(), before)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["sensors", "units.json"])

    def test_two_adds_at_once_both_land(self):
        results = []
        threads = [threading.Thread(target=lambda i=i: results.append(self.add(f"P-{i}", serial=f"S{i}")[0])) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results, [201] * 6)
        self.assertEqual(len(self.file()), 7)


class Presets(Desk):
    def setUp(self):
        super().setUp()
        self.state = self.root / "state"
        self.start(state=self.state)

    def save(self, settings=None, **over):
        return self.post("/api/v1/presets", {"sensor": "tst", "settings": settings or {"x.level": 2.0, "x.mode": "two"}, **over})

    def test_a_preset_is_a_file_named_by_the_sha256_of_its_bytes(self):
        status, p = self.save(note="bright")
        self.assertEqual(status, 201)
        f = self.state / "presets" / f"{p['sha256']}.json"
        self.assertEqual(hashlib.sha256(f.read_bytes()).hexdigest(), p["sha256"])
        self.assertEqual(json.loads(f.read_bytes()), {"preset_version": 1, "sensor": "tst", "settings": {"x.level": 2.0, "x.mode": "two"}, "note": "bright"})
        self.assertEqual(self.j("/api/v1/presets")[1]["presets"], [{"sha256": p["sha256"], "sensor": "tst", "settings": {"x.level": 2.0, "x.mode": "two"}, "note": "bright", "maker_dump": None}])

    def test_the_same_settings_are_one_file_whatever_their_order(self):
        a = self.save({"x.level": 2.0, "x.mode": "two"})
        b = self.save({"x.mode": "two", "x.level": 2.0})
        self.assertEqual((a[0], b[0], a[1]["sha256"] == b[1]["sha256"]), (201, 200, True))
        self.assertEqual(len(list((self.state / "presets").glob("*.json"))), 1)
        self.assertNotEqual(self.save({"x.level": 3.0})[1]["sha256"], a[1]["sha256"])

    def test_the_list_is_for_a_model_and_a_file_that_does_not_hash_to_its_name_is_a_problem(self):
        self.put_page(page("other"))
        a = self.save()[1]
        self.assertEqual(self.post("/api/v1/presets", {"sensor": "other", "settings": {"y": 1}})[0], 201)
        self.assertEqual([p["sha256"] for p in self.j("/api/v1/presets?sensor=tst")[1]["presets"]], [a["sha256"]])
        self.assertEqual(len(self.j("/api/v1/presets")[1]["presets"]), 2)
        (self.state / "presets" / f"{a['sha256']}.json").write_text('{"sensor":"tst","settings":{"x":1}}')
        body = self.j("/api/v1/presets?sensor=tst")[1]
        self.assertEqual(body["presets"], [])
        self.assertIn("hash", body["problems"][0]["reason"])

    def test_a_bad_preset_is_refused(self):
        for body in ({"sensor": "tst", "settings": {}}, {"sensor": "tst", "settings": {"a": None}}, {"sensor": "tst", "settings": {"a": [1]}},
                     {"sensor": "ghost", "settings": {"a": 1}}, {"sensor": "tst", "settings": {"a": 1}, "note": 4}, {"sensor": "tst", "settings": {"a": float("inf")}}):
            self.assertEqual(self.post("/api/v1/presets", body)[0], 422, body)
        self.assertEqual(self.post("/api/v1/presets", {"sensor": "tst", "settings": {"a": 1}, "extra": 1})[0], 400)
        self.assertFalse((self.state / "presets").exists())

    def test_without_a_state_folder_there_is_nowhere_to_keep_one(self):
        self.start()
        self.assertEqual(self.save()[1]["error"]["code"], "no_state_folder")
        self.assertEqual(self.j("/api/v1/presets")[0], 503)

    def with_reader(self, reader):
        self.start_with(reader, state=self.state)
        return reader

    def test_a_preset_made_with_a_reader_keeps_the_makers_dump_beside_it_by_its_sha256(self):
        reader = self.with_reader(ControlFake())
        status, p = self.save(reader="r1")
        sha = hashlib.sha256(b'{"fake":true}').hexdigest()
        self.assertEqual((status, p["maker_dump"]), (201, {"sha256": sha, "format": "fake-json", "name": "fake.json", "media_type": "application/json"}))
        self.assertEqual((self.state / "presets" / "dumps" / f"{sha}.json").read_bytes(), b'{"fake":true}')
        body = json.loads((self.state / "presets" / f"{p['sha256']}.json").read_bytes())
        self.assertEqual(body["maker_dump"]["sha256"], sha)  # the preset's own hash covers the reference
        self.assertEqual(self.j("/api/v1/presets")[1]["presets"][0]["maker_dump"]["sha256"], sha)
        self.assertEqual(self.save(reader="r1")[0], 200)  # the same settings and the same dump are one preset
        self.assertNotIn("controller.acquire", reader.methods())  # asking for a dump is a read

    def test_a_device_with_no_dump_gives_a_preset_with_none_and_one_without_a_reader_is_as_before(self):
        reader = self.with_reader(ControlFake())
        reader.dump = None
        self.assertIsNone(self.save(reader="r1")[1]["maker_dump"])
        self.assertFalse((self.state / "presets" / "dumps").exists())
        self.assertIsNone(self.save({"x.level": 9.0})[1]["maker_dump"])

    def test_a_dump_that_does_not_hash_to_what_the_reader_said_and_a_reader_that_is_not_there_are_refused_and_nothing_is_kept(self):
        reader = self.with_reader(ControlFake())
        reader.dump_wrong = b"other bytes"
        status, body = self.save(reader="r1")
        self.assertEqual((status, body["error"]["code"]), (502, "reader_error"))
        self.assertEqual(self.save(reader="nobody")[0], 404)
        self.assertFalse((self.state / "presets").exists() and any((self.state / "presets").iterdir()))

    def test_a_preset_whose_dump_file_is_gone_or_changed_is_a_problem_not_a_preset(self):
        self.with_reader(ControlFake())
        p = self.save(reader="r1")[1]
        kept = next((self.state / "presets" / "dumps").iterdir())
        kept.write_bytes(b"changed")
        body = self.j("/api/v1/presets")[1]
        self.assertEqual(body["presets"], [])
        self.assertIn("maker's dump", body["problems"][0]["reason"])
        kept.unlink()
        self.assertIn("missing", self.j("/api/v1/presets")[1]["problems"][0]["reason"])

    def test_a_preset_writes_no_profile_and_no_page(self):
        before = sorted(str(p) for p in self.root.rglob("*") if p.is_file())
        self.save()
        after = sorted(str(p) for p in self.root.rglob("*") if p.is_file())
        self.assertEqual([p for p in after if p not in before], [str(next((self.state / "presets").glob("*.json")))])


class AtomicWrite(unittest.TestCase):
    def setUp(self):
        import tempfile
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        self.root = __import__("pathlib").Path(d.name)

    def test_the_new_file_keeps_the_old_files_mode(self):
        f = self.root / "units.json"
        f.write_text("old")
        os.chmod(f, 0o640)
        desk.atomic_write(f, b"new")
        self.assertEqual((f.read_bytes(), os.stat(f).st_mode & 0o777), (b"new", 0o640))

    def test_a_file_that_is_a_symlink_is_written_through_to_its_target_and_stays_a_link(self):
        real = self.root / "real" / "units.json"
        real.parent.mkdir()
        real.write_text("old")
        os.chmod(real, 0o664)
        link = self.root / "units.json"
        link.symlink_to(real)
        desk.atomic_write(link, b"new")
        self.assertTrue(link.is_symlink())
        self.assertEqual((real.read_bytes(), os.stat(real).st_mode & 0o777), (b"new", 0o664))
        self.assertEqual([p.name for p in real.parent.iterdir()], ["units.json"])  # the temp file was made beside the target and renamed over it
        self.assertEqual([p.name for p in self.root.iterdir() if p.name != "real"], ["units.json"])

    def test_a_file_that_does_not_exist_yet_is_created(self):
        f = self.root / "new.json"
        desk.atomic_write(f, b"x")
        self.assertEqual(f.read_bytes(), b"x")


class RecordFromDevice(Desk):
    """The unit page's "Re-record from the device": the live firmware and calibration hash replace the record's, the old ones kept in a history entry."""

    def setUp(self):
        super().setUp()
        self.put_page(page("tst", driver="fake", match={"model": "FakeCam"}))
        self.stale = unit("tst", serial="SER-1", firmware="0.9", factory_calibration={"file": "factory.json", "sha256": SHA_B, "read_at": "2026-12-01"})
        self.put_units({"T-1": self.stale, "T-2": unit("tst", serial="OTHER")})

    def record(self, label="T-1", body=None, **kw):
        return self.post(f"/api/v1/units/{label}/record", {} if body is None else body, **kw)

    def file(self):
        return json.loads(self.units_file.read_text())

    def test_the_firmware_and_the_calibration_hash_are_replaced_and_the_old_ones_kept_in_a_history_entry(self):
        self.start_with(ControlFake(firmware="1.0.0", sha=SHA_A))
        status, body = self.record()
        self.assertEqual(status, 200)
        saved = self.file()["T-1"]
        self.assertEqual((saved["firmware"], saved["factory_calibration"]["sha256"], saved["factory_calibration"]["read_at"]), ("1.0.0", SHA_A, desk.today()))
        self.assertIn("reader r1", saved["factory_calibration"]["file"])
        entry = saved["history"][-1]
        self.assertEqual((entry["at"], entry["where"]), (desk.today(), self.stale["where"]))
        for kept in ("re-recorded from the device", "0.9", "1.0.0", SHA_B, SHA_A, "factory.json"):
            self.assertIn(kept, entry["by"])
        self.assertEqual(saved["history"][:-1], self.stale["history"])  # what was there is still there
        self.assertEqual(body["recorded"], [{"name": "firmware", "was": "0.9", "now": "1.0.0"}, {"name": "calibration", "was": SHA_B, "now": SHA_A}])
        self.assertEqual(self.file()["T-2"], unit("tst", serial="OTHER"))  # the other units are as they were
        self.assertFalse(self.j("/api/v1/units/T-1/live")[1]["stale"]["stale"])

    def test_no_sensor_page_and_no_profile_is_written(self):
        self.start_with(ControlFake(firmware="1.0.0", sha=SHA_A))
        snapshot = lambda: {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in self.sensors.rglob("*") if p.is_file()}
        before = snapshot()
        self.assertEqual(self.record()[0], 200)
        self.assertEqual(snapshot(), before)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["sensors", "units.json"])

    def test_a_record_that_already_matches_the_device_is_refused_and_nothing_is_written(self):
        self.put_units({"T-1": unit("tst", serial="SER-1", firmware="1.0.0", factory_calibration={"file": "f", "sha256": SHA_A, "read_at": "2026-12-01"})})
        self.start_with(ControlFake(firmware="1.0.0", sha=SHA_A))
        before = self.units_file.read_text()
        status, body = self.record()
        self.assertEqual((status, body["error"]["code"]), (409, "nothing_differs"))
        self.assertEqual(self.units_file.read_text(), before)

    def test_a_value_the_record_never_had_is_recorded_and_one_the_device_did_not_give_is_left(self):
        self.put_units({"T-1": unit("tst", serial="SER-1", firmware=None)})
        self.start_with(ControlFake(firmware="1.0.0", sha=SHA_A))
        self.assertEqual(self.record()[0], 200)
        saved = self.file()["T-1"]
        self.assertEqual((saved["firmware"], saved["factory_calibration"]["sha256"]), ("1.0.0", SHA_A))

    def test_a_unit_no_reader_has_is_refused_with_the_reason(self):
        self.start_with(ControlFake(serial="ELSEWHERE"))
        before = self.units_file.read_text()
        status, body = self.record()
        self.assertEqual((status, body["error"]["code"]), (409, "no_reader"))
        self.assertIn("ELSEWHERE", body["error"]["message"])
        self.assertEqual(self.units_file.read_text(), before)

    def test_an_unknown_unit_a_bad_body_and_the_post_rules(self):
        self.start_with(ControlFake(firmware="1.0.0", sha=SHA_A))
        self.assertEqual(self.record("nope")[0], 404)
        for bad in ([], {"x": 1}, "text"):
            self.assertEqual(self.record(body=bad)[0], 400, bad)
        self.assertEqual(self.record(headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.record(headers={"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.record(headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.j("/api/v1/units/T-1/record")[0], 404)  # a GET is no such route, as for the reader proxy: it writes nothing
        self.assertEqual(json.loads(self.units_file.read_text())["T-1"], self.stale)

    def test_the_write_is_atomic(self):
        self.start_with(ControlFake(firmware="1.0.0", sha=SHA_A))
        with mock.patch("os.replace", side_effect=OSError("disk gone")), self.assertLogs("outpost_workshop", "ERROR"):
            self.assertEqual(self.record()[0], 500)
        self.assertEqual(self.file()["T-1"], self.stale)
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.endswith(".tmp")], [])


class ModesText(unittest.TestCase):
    """The sentence the new unit's record carries of the modes a reader offers: an image stream has a size and a rate, a stream that is no image has its rate only ("imu 0 x 0 at 100 fps" was
    the reader's "no size" printed as a size)."""

    def test_an_image_has_its_size_and_a_stream_that_is_no_image_has_its_rate_only(self):
        mode = lambda name, kind, w, h, fps, enc: {"name": name, "kind": kind, "width": w, "height": h, "fps": fps, "encoding": enc}  # noqa: E731
        text = desk.modes_text({"depth": [mode("depth", "depth_image", 64, 48, 30, "16UC1"), mode("depth", "depth_image", 32, 24, 15, "16UC1")],
                                "imu": [mode("imu", "imu", 0, 0, 100, "outpost.Imu")], "pose": [mode("pose", "odometry", 0, 0, 60, "foxglove.PoseInFrame")],
                                "detections": [mode("detections", "detections", 64, 48, 30, "foxglove.ImageAnnotations")]})
        self.assertEqual(text, "depth 64 x 48 at 30 fps (16UC1) or 32 x 24 at 15 fps (16UC1); imu at 100 fps (outpost.Imu); pose at 60 fps (foxglove.PoseInFrame)")
        self.assertNotIn("0 x 0", text)


if __name__ == "__main__":
    unittest.main()
