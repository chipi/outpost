"""V5a in the Workshop: the control proxy passes record.start, record.stop and snapshot to the controller's connection (with the run header the Workshop
builds, test_runs.py) and record.status and record.list as reads; `record.read` is gone from the seam and the proxy passes nothing of the kind, and the Workshop has no recordings route: the
reader serves its own recordings (ADR-0042 decision 5) and the Workshop only tells a page where. A fake reader on the control seam holds the answers.
Standard library only."""
import threading
import urllib.error
import urllib.request

from test_app import page, unit
from test_desk import ControlFake, Desk

NAME = "cam-20261216T101500Z.mcap"


class RecFake(ControlFake):
    """ControlFake with the record methods' controller rule, recording to `folder`."""

    folder = "/x"

    def answer(self, me, req):
        method, params = req["method"], req.get("params") or {}
        if method in ("record.start", "record.stop", "snapshot"):
            with self.lock:
                self.log.append((me, method))
                if self.controller != me:
                    return {"jsonrpc": "2.0", "id": req["id"], "error": {"code": -32000, "message": "needs the controller", "data": {"code": "not_controller"}}}
            return {"jsonrpc": "2.0", "id": req["id"], "result": {"recording": method == "record.start", "params": params}}
        if method in ("record.status", "record.list"):
            with self.lock:
                self.log.append((me, method))
            return {"jsonrpc": "2.0", "id": req["id"], "result": {"recording": False, "folder": self.folder} if method == "record.status" else {"folder": self.folder, "recordings": []}}
        return super().answer(me, req)


def get(base, path, headers=None):
    req = urllib.request.Request(base + path, headers=headers or {})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


class Proxy(Desk):
    def setUp(self):
        super().setUp()
        self.put_page(page("tst", driver="fake", match={"model": "FakeCam"}))
        self.put_units({"T-1": unit("tst", serial="SER-1")})

    def test_record_methods_pass_with_the_controller_taken_by_the_workshop_and_the_reads_without_it(self):
        fake = RecFake()
        self.start_with(fake, observatory=self.new_observatory().url)
        self.assertEqual(self.rpc("r1", "record.status")[1]["result"], {"recording": False, "folder": "/x"})
        self.assertEqual(self.rpc("r1", "record.list")[1]["result"]["recordings"], [])
        self.assertEqual(fake.methods(), ["record.status", "record.list"])
        started = self.rpc("r1", "record.start", streams=["depth"], decimate_hz=5, note="n", unit="T-1")[1]["result"]
        run = started["params"].pop("run")   # the header the Workshop built (test_runs.py)
        self.assertEqual((started["params"], run["session"]["note"]), ({"streams": ["depth"], "decimate_hz": 5}, "n"))
        self.assertEqual(self.rpc("r1", "snapshot", streams=["depth"], unit="T-1")[1]["result"]["recording"], False)
        self.assertEqual(self.rpc("r1", "record.stop")[1]["result"]["recording"], False)
        self.assertEqual(fake.methods()[2:], ["controller.acquire", "record.start", "snapshot", "record.stop"])

    def test_a_page_cannot_read_the_reader_s_disk_through_the_proxy(self):
        fake = RecFake()
        self.start_with(fake)
        reply = self.post("/api/v1/readers/r1/rpc", {"jsonrpc": "2.0", "id": 1, "method": "record.read", "params": {"name": NAME, "offset": 0, "length": 10}})[1]
        self.assertEqual(reply["error"]["code"], -32601)
        self.assertEqual(fake.methods(), [])


class NoRecordingsRoute(Desk):
    def test_the_workshop_serves_no_recording_and_forwards_none(self):
        fake = RecFake()
        self.start_with(fake)
        for path in (f"/api/v1/readers/r1/recordings/{NAME}", "/api/v1/readers/r1/recordings", f"/recordings/{NAME}"):
            status, _, body = get(self.base, path)
            self.assertEqual(status, 404, path)
        self.assertEqual(fake.methods(), [])  # nothing was asked of the reader


class LiveCarriesTheRecordingsAddress(Desk):
    def setUp(self):
        super().setUp()
        self.put_page(page("tst", driver="fake", match={"model": "FakeCam"}))
        self.put_units({"T-1": unit("tst", serial="SER-1")})

    def test_the_live_answer_names_the_readers_own_recordings_address(self):
        self.start_with(ControlFake(), ws={"r1": 6}, recordings={"r1": 7})
        reader = self.j("/api/v1/units/T-1/live")[1]["reader"]
        self.assertEqual((reader["recordings"], reader["ws"]), ("http://127.0.0.1:7/", "ws://127.0.0.1:6"))
        self.assertNotIn("api/v1", reader["recordings"])  # not a route of the Workshop

    def test_the_live_answer_has_no_recordings_folder_check_any_more(self):
        fake = RecFake()
        fake.folder = "/somewhere/else"
        self.start_with(fake, recordings={"r1": 7})
        reader = self.j("/api/v1/units/T-1/live")[1]["reader"]
        self.assertNotIn("recordings_folder", reader)   # RFC-0042's amendment of 2026-12-22, A6: a recording is a run under the data folder
        self.assertNotIn("record.status", fake.methods())   # and the Workshop asks the reader nothing to compare folders

    def test_a_reader_given_no_recordings_port_has_no_recordings_address(self):
        self.start_with(ControlFake())
        self.assertIsNone(self.j("/api/v1/units/T-1/live")[1]["reader"]["recordings"])
