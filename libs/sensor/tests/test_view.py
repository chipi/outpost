"""`outpost-sensor view`: the page and its assets, the control proxy, loopback only, no default port."""

import base64
import http.client
import io
import json
import os
import socketserver
import tempfile
import threading
import time
import unittest
from pathlib import Path
from contextlib import redirect_stderr
from unittest import mock

from helpers import Rpc, free_reader
from outpost_sensor import cli
from outpost_sensor import view as view_module
from outpost_sensor.view import ViewServer


def request(server, method, path, body=None, host=None, headers=None, full=False):
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
    headers = {"Host": host or f"127.0.0.1:{server.port}", **(headers or {})}
    if body is not None:
        headers["Content-Type"] = "application/json"
    conn.request(method, path, body=body, headers=headers)
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return (resp.status, resp.getheader("Content-Type"), data, dict(resp.getheaders())) if full else (resp.status, resp.getheader("Content-Type"), data)


class ViewTest(unittest.TestCase):
    def setUp(self):
        self.recordings = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(self.recordings.cleanup)
        self.reader, self.control = free_reader({"recordings": self.recordings.name})
        self.addCleanup(self.reader.close)
        self.addCleanup(self.control.close)

    def serve(self, control=True):
        server = ViewServer(f"ws://127.0.0.1:{self.reader.ws_port}", f"127.0.0.1:{self.control.port}" if control else None, 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def rpc(self, server, method, **params):
        msg = {"jsonrpc": "2.0", "id": 7, "method": method}
        if params:
            msg["params"] = params
        status, _, data = request(server, "POST", "/rpc", json.dumps(msg))
        return status, json.loads(data)

    def test_page_and_assets(self):
        server = self.serve()
        status, ctype, body = request(server, "GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertIn(b'"/npm/": "./lib/vendor/npm/"', body)
        for path in ("/lib/viewer/viewer.js", "/lib/viewer/foxglove.js", "/lib/viewer/viewer.css", "/lib/tokens.css", "/lib/stage/stage.js",
                     "/lib/vendor/three.module.js", "/lib/vendor/controls/OrbitControls.js"):
            status, _, _ = request(server, "GET", path)
            self.assertEqual(status, 200, path)
        status, ctype, _ = request(server, "GET", "/lib/vendor/npm/protobufjs@7.5.4/ext/descriptor/+esm")
        self.assertEqual((status, ctype.split(";")[0]), (200, "text/javascript"))
        self.assertEqual(request(server, "GET", "/lib/viewer/viewer.js")[1].split(";")[0], "text/javascript")

    def test_only_the_viewers_files(self):
        server = self.serve()
        for path in ("/lib/brand.js", "/lib/../../sensor/pyproject.toml", "/lib/%2e%2e/%2e%2e/sensor/pyproject.toml", "/lib/viewer/../brand.js", "/etc/passwd", "/lib/vendor/renderers/CSS2DRenderer.js"):
            self.assertEqual(request(server, "GET", path)[0], 404, path)

    def test_lib_serves_the_extensions_a_page_needs_and_not_the_readmes_and_licences_beside_them(self):
        server = self.serve()
        for path in ("/lib/vendor/npm/README.md", "/lib/vendor/npm/LICENSE-protobufjs.txt", "/lib/viewer/CONTRACT.md", "/lib/viewer/standalone.html"):
            self.assertEqual(request(server, "GET", path)[0], 404, path)
        for path in ("/lib/viewer/viewer.js", "/lib/viewer/viewer.css", "/lib/tokens.css", "/lib/vendor/npm/protobufjs@7.5.4/ext/descriptor/+esm"):
            self.assertEqual(request(server, "GET", path)[0], 200, path)
        fonts = sorted((view_module.WEB / "fonts").glob("*.woff2"))
        self.assertTrue(fonts)
        self.assertEqual(request(server, "GET", "/lib/fonts/" + fonts[0].name)[:2], (200, "font/woff2"))

    def test_config_says_where_the_reader_is(self):
        server = self.serve()
        cfg = json.loads(request(server, "GET", "/config.json")[2])
        self.assertEqual(cfg, {"ws": f"ws://127.0.0.1:{self.reader.ws_port}", "control": True})
        self.assertFalse(json.loads(request(self.serve(control=False), "GET", "/config.json")[2])["control"])

    def test_proxy_forwards_hello_and_reads(self):
        server = self.serve()
        status, reply = self.rpc(server, "hello")
        self.assertEqual(status, 200)
        self.assertEqual(reply["id"], 7)
        self.assertEqual(reply["result"]["protocol"], "outpost-sensor")
        self.assertEqual(self.rpc(server, "device.identity")[1]["result"]["serial"], "FAKE0001")

    def test_a_region_lives_as_long_as_the_page_server(self):
        server = self.serve()
        self.reader.start_streams(["depth"])
        first = self.rpc(server, "stats.region", stream="depth", x0=0, y0=0, x1=8, y1=8)[1]["result"]["id"]
        again = self.rpc(server, "stats.region", stream="depth", x0=0, y0=0, x1=4, y1=4)[1]["result"]["id"]
        self.assertEqual(first, again)

    def test_the_page_never_takes_the_controller(self):
        server = self.serve()
        for method in ("controller.acquire", "streams.start", "settings.apply", "record.start", "record.stop", "snapshot", "record.status", "record.list", "record.read"):
            status, reply = self.rpc(server, method)
            self.assertEqual(reply["error"]["code"], -32601, method)

    def record_one(self):
        c = Rpc(self.control.port)
        self.addCleanup(c.close)
        c.call("controller.acquire")
        c.call("streams.start", names=["depth"])
        c.call("record.start", streams=["depth"])
        time.sleep(0.5)
        c.call("record.stop")
        (path,) = Path(self.recordings.name).glob("*.mcap")
        return path.name, path.read_bytes()

    def test_a_recording_is_served_by_byte_range_from_the_readers_record_read_and_nothing_else(self):
        server = self.serve()
        name, data = self.record_one()
        status, ctype, body, headers = request(server, "GET", f"/recordings/{name}", full=True)
        self.assertEqual((status, body, headers["Accept-Ranges"]), (200, data, "bytes"))
        status, _, body, headers = request(server, "GET", f"/recordings/{name}", headers={"Range": "bytes=-37"}, full=True)
        self.assertEqual((status, body, headers["Content-Range"]), (206, data[-37:], f"bytes {len(data) - 37}-{len(data) - 1}/{len(data)}"))
        status, _, body, headers = request(server, "GET", f"/recordings/{name}", headers={"Range": "bytes=100-199"}, full=True)
        self.assertEqual((status, body, headers["Content-Range"]), (206, data[100:200], f"bytes 100-199/{len(data)}"))
        status, _, _, headers = request(server, "GET", f"/recordings/{name}", headers={"Range": f"bytes={len(data)}-"}, full=True)
        self.assertEqual((status, headers["Content-Range"]), (416, f"bytes */{len(data)}"))
        for bad in ("absent.mcap", "notes.txt", "..%2Fx.mcap", "a%2Fb.mcap", ""):
            self.assertEqual(request(server, "GET", f"/recordings/{bad}")[0], 404, bad)
        self.assertEqual(request(server, "POST", f"/recordings/{name}", "{}")[0], 404)
        self.assertEqual(request(server, "GET", f"/recordings/{name}", host="evil.example:80")[0], 403)
        self.assertEqual(request(self.serve(control=False), "GET", f"/recordings/{name}")[0], 404)  # no seam, no recordings

    def test_no_control_address_means_no_proxy(self):
        server = self.serve(control=False)
        self.assertEqual(request(server, "POST", "/rpc", json.dumps({"method": "hello"}))[0], 404)

    def test_a_dead_control_seam_is_a_502_with_a_reason(self):
        server = self.serve()
        self.control.close()
        status, reply = self.rpc(server, "hello")
        self.assertEqual(status, 502)
        self.assertEqual(reply["error"]["code"], -32000)

    def test_a_foreign_host_header_is_refused(self):
        server = self.serve()
        self.assertEqual(request(server, "GET", "/", host="evil.example:80")[0], 403)
        self.assertEqual(request(server, "POST", "/rpc", json.dumps({"method": "hello"}), host="evil.example:80")[0], 403)

    def test_bad_body_is_a_400(self):
        server = self.serve()
        self.assertEqual(request(server, "POST", "/rpc", "[1]")[0], 400)
        self.assertEqual(request(server, "POST", "/rpc", "nope")[0], 400)

    def test_loopback_only(self):
        ws = f"ws://127.0.0.1:{self.reader.ws_port}"
        with self.assertRaisesRegex(ValueError, "loopback"):
            ViewServer("ws://192.168.1.5:9", None, 0)
        with self.assertRaisesRegex(ValueError, "loopback"):
            ViewServer(ws, "10.0.0.1:5", 0)
        with self.assertRaisesRegex(ValueError, "loopback"):
            ViewServer(ws, None, 0, host="0.0.0.0")
        with self.assertRaisesRegex(ValueError, "ws://"):
            ViewServer("http://127.0.0.1:9", None, 0)

    def test_cli_has_no_default_port(self):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            cli.main(["view", "--ws", "ws://127.0.0.1:9"])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("--port", err.getvalue())

    def test_cli_refuses_a_non_loopback_ws(self):
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(cli.main(["view", "--port", "0", "--ws", "ws://10.1.1.1:9"]), 2)
        self.assertIn("loopback", err.getvalue())


class SeamWithAFile(socketserver.ThreadingTCPServer):
    """A control seam that only answers record.read, for a file of `size` bytes of x that may end sooner than it says (`really`)."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, size, really=None):
        class Handler(socketserver.StreamRequestHandler):
            def handle(h):
                for line in h.rfile:
                    call = json.loads(line)
                    p = call["params"]
                    have = size if really is None else really
                    data = b"x" * max(0, min(p["length"], have - p["offset"]))
                    with self.lock:
                        self.reads.append(p["offset"])
                    reply = {"jsonrpc": "2.0", "id": call["id"], "result": {"name": p["name"], "size": size, "offset": p["offset"], "length": len(data),
                                                                            "data": base64.b64encode(data).decode()}}
                    h.wfile.write(json.dumps(reply).encode() + b"\n")

        super().__init__(("127.0.0.1", 0), Handler)
        self.lock, self.reads = threading.Lock(), []
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def port(self):
        return self.server_address[1]


class TestViewHardening(unittest.TestCase):
    NAME = "cam-20261216T101500Z.mcap"

    def view(self, seam):
        server = ViewServer("ws://127.0.0.1:9", f"127.0.0.1:{seam.port}", 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def seam(self, *a, **kw):
        seam = SeamWithAFile(*a, **kw)
        self.addCleanup(seam.server_close)
        self.addCleanup(seam.shutdown)
        return seam

    def test_a_notification_is_refused_at_once_and_does_not_cost_the_proxy_its_connection(self):
        reader, control = free_reader()
        self.addCleanup(reader.close)
        self.addCleanup(control.close)
        server = ViewServer(f"ws://127.0.0.1:{reader.ws_port}", f"127.0.0.1:{control.port}", 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        t0 = time.monotonic()
        status, _, _ = request(server, "POST", "/rpc", json.dumps({"jsonrpc": "2.0", "method": "hello"}))
        self.assertEqual(status, 400)
        self.assertLess(time.monotonic() - t0, 2.0, "the proxy waited for a reply a notification never gets")
        status, _, body = request(server, "POST", "/rpc", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "hello"}))
        self.assertEqual((status, json.loads(body)["result"]["protocol"]), (200, "outpost-sensor"))

    def test_a_file_shorter_than_the_reader_said_ends_the_request_and_does_not_loop(self):
        seam = self.seam(10_000, really=4_000)
        server = self.view(seam)
        conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=3)
        conn.request("GET", f"/recordings/{self.NAME}", headers={"Host": f"127.0.0.1:{server.port}"})
        resp = conn.getresponse()
        with self.assertRaises(http.client.IncompleteRead):
            resp.read()
        self.assertLess(len(seam.reads), 20)

    def test_a_file_that_gives_nothing_at_all_is_a_502(self):
        seam = self.seam(10_000, really=0)
        status, _, _ = request(self.view(seam), "GET", f"/recordings/{self.NAME}")
        self.assertEqual(status, 502)

    def test_a_whole_file_request_is_streamed_a_piece_at_a_time_not_assembled(self):
        size, piece = 256 << 20, 1 << 20
        seam = self.seam(size)
        with mock.patch.object(view_module, "MAX_READ", piece):
            server = self.view(seam)
            conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
            conn.request("GET", f"/recordings/{self.NAME}", headers={"Host": f"127.0.0.1:{server.port}"})
            resp = conn.getresponse()
            self.assertEqual((resp.status, int(resp.getheader("Content-Length"))), (200, size))
            self.assertEqual(resp.read(1024), b"x" * 1024)  # and then the client stops reading
            seen, deadline = -1, time.monotonic() + 5
            while time.monotonic() < deadline:
                time.sleep(0.2)
                with seam.lock:
                    now = len(seam.reads)
                if now == seen:
                    break
                seen = now
            with seam.lock:
                asked = max(seam.reads)
            conn.close()
        self.assertLess(asked, size // 2, f"the server read as far as {asked} of {size} bytes for a client that read 1 KiB")


if __name__ == "__main__":
    unittest.main()
