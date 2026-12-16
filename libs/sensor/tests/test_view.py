"""`outpost-sensor view`: the page and its assets, the control proxy, loopback only, no default port."""

import http.client
import io
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from contextlib import redirect_stderr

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
        self.assertEqual(cfg, {"ws": f"ws://127.0.0.1:{self.reader.ws_port}", "control": True, "recordings": None})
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

    def test_view_serves_no_recording_it_only_says_where_the_reader_does(self):
        server = self.serve()
        for path in ("/recordings/cam-20261216T101500Z.mcap", "/recordings/", "/recordings"):
            self.assertEqual(request(server, "GET", path)[0], 404, path)
        self.assertEqual(request(server, "POST", "/recordings/cam-20261216T101500Z.mcap", "{}")[0], 404)
        self.assertIsNone(json.loads(request(server, "GET", "/config.json")[2])["recordings"])
        wired = ViewServer(f"ws://127.0.0.1:{self.reader.ws_port}", None, 0, recordings="http://127.0.0.1:41999")
        self.addCleanup(wired.server_close)
        threading.Thread(target=wired.serve_forever, daemon=True).start()
        self.addCleanup(wired.shutdown)
        self.assertEqual(json.loads(request(wired, "GET", "/config.json")[2])["recordings"], "http://127.0.0.1:41999/")
        self.assertEqual(request(wired, "GET", "/recordings/cam-20261216T101500Z.mcap")[0], 404)  # still nothing here: the page opens the reader's address

    def test_the_recordings_address_is_the_readers_and_on_loopback(self):
        for bad in ("http://10.0.0.1:9/", "ftp://127.0.0.1:9/", "http://127.0.0.1/", "http://127.0.0.1:9/x", "127.0.0.1:9"):
            with self.subTest(bad), self.assertRaises(ValueError):
                ViewServer("ws://127.0.0.1:9", None, 0, recordings=bad)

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


class TestViewHardening(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
