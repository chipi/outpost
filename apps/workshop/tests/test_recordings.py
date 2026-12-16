"""V5a in the Workshop: the control proxy passes record.start, record.stop and snapshot to the controller's connection and record.status and
record.list as reads (record.read it does not pass: the Workshop's own route uses it), and `GET /api/v1/readers/{name}/recordings/{file}`
serves a reader's recording by byte range, built from the reader's `record.read`: the Workshop never opens a reader's disk. A fake reader on
the control seam holds the bytes. Standard library only."""
import base64
import http.client
import json
import os
import time
import urllib.error
import urllib.request

from outpost_workshop import seam
from test_app import page, unit
from test_desk import ControlFake, Desk

NAME = "cam-20261216T101500Z.mcap"
BLOB = bytes(range(256)) * 40  # 10 240 bytes: more than one piece when the pieces are made small


class RecFake(ControlFake):
    """ControlFake with a recordings folder in memory: record.read, and the record methods' controller rule."""

    def __init__(self, files=None, **kw):
        super().__init__(**kw)
        self.files = {NAME: BLOB} if files is None else files
        self.reads = []

    def answer(self, me, req):
        method, params = req["method"], req.get("params") or {}
        if method == "record.read":
            with self.lock:
                self.log.append((me, method))
                self.reads.append((params["offset"], params["length"]))
            data = self.files.get(params["name"])
            if data is None:
                return {"jsonrpc": "2.0", "id": req["id"], "error": {"code": -32000, "message": f"no recording {params['name']!r}", "data": {"code": "no_such_recording"}}}
            chunk = data[params["offset"]:params["offset"] + params["length"]]
            return {"jsonrpc": "2.0", "id": req["id"], "result": {"name": params["name"], "size": len(data), "offset": params["offset"], "length": len(chunk),
                                                                   "data": base64.b64encode(chunk).decode()}}
        if method in ("record.start", "record.stop", "snapshot"):
            with self.lock:
                self.log.append((me, method))
                if self.controller != me:
                    return {"jsonrpc": "2.0", "id": req["id"], "error": {"code": -32000, "message": "needs the controller", "data": {"code": "not_controller"}}}
            return {"jsonrpc": "2.0", "id": req["id"], "result": {"recording": method == "record.start", "params": params}}
        if method in ("record.status", "record.list"):
            with self.lock:
                self.log.append((me, method))
            return {"jsonrpc": "2.0", "id": req["id"], "result": {"recording": False} if method == "record.status" else {"folder": "/x", "recordings": []}}
        return super().answer(me, req)


def get(base, path, headers=None):
    req = urllib.request.Request(base + path, headers=headers or {})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


class Proxy(Desk):
    def test_record_methods_pass_with_the_controller_taken_by_the_workshop_and_the_reads_without_it(self):
        fake = RecFake()
        self.start_with(fake)
        self.assertEqual(self.rpc("r1", "record.status")[1]["result"], {"recording": False})
        self.assertEqual(self.rpc("r1", "record.list")[1]["result"]["recordings"], [])
        self.assertEqual(fake.methods(), ["record.status", "record.list"])
        started = self.rpc("r1", "record.start", streams=["depth"], decimate_hz=5, note="n")[1]["result"]
        self.assertEqual(started["params"], {"streams": ["depth"], "decimate_hz": 5, "note": "n"})
        self.assertEqual(self.rpc("r1", "snapshot", streams=["depth"])[1]["result"]["recording"], False)
        self.assertEqual(self.rpc("r1", "record.stop")[1]["result"]["recording"], False)
        self.assertEqual(fake.methods()[2:], ["controller.acquire", "record.start", "snapshot", "record.stop"])

    def test_a_page_cannot_read_the_reader_s_disk_through_the_proxy(self):
        fake = RecFake()
        self.start_with(fake)
        reply = self.post("/api/v1/readers/r1/rpc", {"jsonrpc": "2.0", "id": 1, "method": "record.read", "params": {"name": NAME, "offset": 0, "length": 10}})[1]
        self.assertEqual(reply["error"]["code"], -32601)
        self.assertEqual(fake.methods(), [])


class Recordings(Desk):
    def setUp(self):
        super().setUp()
        self.fake = RecFake()
        self.start_with(self.fake)

    def url(self, name=NAME, reader="r1"):
        return f"/api/v1/readers/{reader}/recordings/{name}"

    def test_the_whole_file_without_a_range(self):
        status, headers, body = get(self.base, self.url())
        self.assertEqual((status, body, headers["Accept-Ranges"]), (200, BLOB, "bytes"))
        self.assertEqual(headers["Content-Type"], "application/octet-stream")

    def test_a_byte_range_is_206_with_its_content_range(self):
        status, headers, body = get(self.base, self.url(), {"Range": "bytes=10-19"})
        self.assertEqual((status, body, headers["Content-Range"]), (206, BLOB[10:20], f"bytes 10-19/{len(BLOB)}"))
        status, headers, body = get(self.base, self.url(), {"Range": f"bytes={len(BLOB) - 5}-"})
        self.assertEqual((status, body, headers["Content-Range"]), (206, BLOB[-5:], f"bytes {len(BLOB) - 5}-{len(BLOB) - 1}/{len(BLOB)}"))
        status, headers, body = get(self.base, self.url(), {"Range": "bytes=-37"})  # the footer's range, which the viewer asks first
        self.assertEqual((status, body, headers["Content-Range"]), (206, BLOB[-37:], f"bytes {len(BLOB) - 37}-{len(BLOB) - 1}/{len(BLOB)}"))
        status, _, body = get(self.base, self.url(), {"Range": f"bytes=0-{len(BLOB) * 5}"})  # past the end is the end
        self.assertEqual((status, body), (206, BLOB))

    def test_a_range_that_cannot_be_satisfied_is_416_with_the_size(self):
        for rng in (f"bytes={len(BLOB)}-", "bytes=5-2", "bytes=-0"):
            status, headers, _ = get(self.base, self.url(), {"Range": rng})
            self.assertEqual((status, headers["Content-Range"]), (416, f"bytes */{len(BLOB)}"), rng)

    def test_a_range_larger_than_one_piece_is_read_in_pieces(self):
        seam.MAX_PIECE, old = 4096, seam.MAX_PIECE
        self.addCleanup(lambda: setattr(seam, "MAX_PIECE", old))
        status, _, body = get(self.base, self.url(), {"Range": "bytes=100-9999"})
        self.assertEqual((status, body), (206, BLOB[100:10000]))
        self.assertEqual(self.fake.reads, [(0, 0), (100, 4096), (4196, 4096), (8292, 1708)])

    def request(self, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=5)
        self.addCleanup(conn.close)
        conn.request("GET", self.url(), headers={"Host": f"127.0.0.1:{self.server.port}", **(headers or {})})
        return conn.getresponse()

    def test_a_whole_file_request_is_streamed_a_piece_at_a_time_not_assembled(self):
        size = 64 << 20
        self.fake.files[NAME] = b"x" * size
        seam.MAX_PIECE, old = 1 << 20, seam.MAX_PIECE
        self.addCleanup(lambda: setattr(seam, "MAX_PIECE", old))
        resp = self.request()
        self.assertEqual((resp.status, int(resp.getheader("Content-Length"))), (200, size))
        self.assertEqual(resp.read(1024), b"x" * 1024)  # and then the client stops reading
        seen, deadline = -1, time.monotonic() + 5
        while time.monotonic() < deadline:
            time.sleep(0.2)
            with self.fake.lock:
                now = len(self.fake.reads)
            if now == seen:
                break
            seen = now
        with self.fake.lock:
            asked = max(offset for offset, _ in self.fake.reads)
        self.assertLess(asked, size // 2, f"the Workshop read as far as {asked} of {size} bytes for a client that read 1 KiB")

    def test_a_file_that_ends_before_the_reader_said_it_would_aborts_the_response_rather_than_sending_a_short_one_as_whole(self):
        class Liar(bytes):
            def __len__(self):
                return 10_000

        self.fake.files[NAME] = Liar(b"x" * 4000)
        resp = self.request()
        with self.assertRaises(http.client.IncompleteRead):
            resp.read()

    def test_nothing_is_written_and_only_gets_reach_it(self):
        for method in ("POST", "PUT", "DELETE"):
            req = urllib.request.Request(self.base + self.url(), data=b"{}" if method != "DELETE" else None, method=method, headers={"Content-Type": "application/json"})
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(req)
            self.assertIn(e.exception.code, (404, 405), method)
        self.assertEqual(self.fake.files, {NAME: BLOB})

    def test_a_missing_recording_a_bad_name_an_unknown_reader_and_a_reader_that_is_down(self):
        self.assertEqual(get(self.base, self.url("absent.mcap"))[0], 404)
        for bad in ("notes.txt", "..%2Fx.mcap", ".hidden.mcap", "a%2Fb.mcap"):
            self.assertEqual(get(self.base, self.url(bad))[0], 404, bad)
        self.assertEqual(get(self.base, self.url(reader="nope"))[0], 404)
        self.fake.shutdown()
        self.fake.server_close()
        status, _, body = get(self.base, self.url())
        self.assertEqual((status, json.loads(body)["error"]["code"]), (502, "reader_unreachable"))

    def test_the_host_header_is_checked_like_everything_else(self):
        self.assertEqual(get(self.base, self.url(), {"Host": "evil.example"})[0], 403)


class LiveCarriesTheRecordingsAddress(Desk):
    def test_the_live_answer_names_the_recordings_route_of_the_reader(self):
        self.put_page(page("tst", driver="fake", match={"model": "FakeCam"}))
        self.put_units({"T-1": unit("tst", serial="SER-1")})
        self.start_with(ControlFake())
        self.assertEqual(self.j("/api/v1/units/T-1/live")[1]["reader"]["recordings"], "/api/v1/readers/r1/recordings")
