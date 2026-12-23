"""A POST that reaches the Workshop through the Observatory's `/workshop/` mount from a Host that is not loopback needs the reader's token (ADR-0042's amendment of 2026-12-23, the
operator's decision Q4). The Observatory's own request to the Workshop is always from loopback, so it passes the Host the browser used as `X-Forwarded-Host` (it replaces any the client sent)
and the page's `X-Workshop-Token`; the Workshop decides. A request with no `X-Forwarded-Host` (a script on this machine, the Workshop's own pages on loopback) and one forwarded from a loopback Host
are answered exactly as before. The route the POSTs are aimed at is `POST /api/v1/units` with an empty body: 400 means the gate let it through and the route refused it, 401 and 403 mean it did not."""
import json
import os
import socket
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from outpost_workshop import api, server as server_mod
from outpost_workshop.server import WorkshopServer

from test_app import page, unit

TOKEN = "example-token-aaaaaaaaaaaaaaaa"


class RemotePost(unittest.TestCase):
    token = TOKEN

    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        root = Path(d.name)
        (root / "sensors" / "tst").mkdir(parents=True)
        (root / "sensors" / "tst" / "sensor.json").write_text(json.dumps(page("tst")))
        (root / "units.json").write_text(json.dumps({"T-1": unit("tst")}))
        self.server = WorkshopServer(0, api.Workshop(root / "sensors", root / "units.json"), token=self.token)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"

    def send(self, method="POST", path="/api/v1/units", headers=None, body=b"{}"):
        req = urllib.request.Request(self.base + path, data=body if method == "POST" else None, method=method,
                                     headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_a_post_with_no_forwarded_host_is_answered_as_before(self):
        self.assertEqual(self.send()[0], 400)

    def test_a_post_forwarded_from_a_loopback_host_is_answered_as_before(self):
        for h in ("127.0.0.1:8070", "localhost:8070", "[::1]:8070", "127.0.0.1", "LOCALHOST:8070"):
            self.assertEqual(self.send(headers={"X-Forwarded-Host": h})[0], 400, h)

    def test_must_fail_a_post_forwarded_from_another_host_without_the_token_is_refused_and_never_reaches_the_route(self):
        for h in ("lab.example.net:8445", "lab.example.net", "127.0.0.1.evil.example:8070", "evil.example/127.0.0.1", "10.0.0.5:8070", "", "127.0.0.1:garbage", "127.0.0.1:", "localhost:80x", "127.0.0.1:99999999", "[::1]:x"):
            status, body = self.send(headers={"X-Forwarded-Host": h})
            self.assertEqual((status, body["error"]["code"]), (401, "unauthorized"), h)

    def test_must_fail_a_wrong_token_is_refused_whole_or_cut(self):
        for t in ("x" * 30, TOKEN[:-1], TOKEN + "x", ""):
            status, body = self.send(headers={"X-Forwarded-Host": "lab.example.net:8445", "X-Workshop-Token": t})
            self.assertEqual((status, body["error"]["code"]), (401, "unauthorized"), repr(t))
            self.assertNotIn(TOKEN, json.dumps(body))

    def test_a_post_forwarded_from_another_host_with_the_token_reaches_the_route(self):
        self.assertEqual(self.send(headers={"X-Forwarded-Host": "lab.example.net:8445", "X-Workshop-Token": TOKEN})[0], 400)

    def test_a_get_is_not_asked_for_a_token(self):
        status, _ = self.send("GET", "/api/v1/sensors", headers={"X-Forwarded-Host": "lab.example.net:8445"})
        self.assertEqual(status, 200)

    def test_a_repeated_forwarding_or_token_header_is_refused_whichever_one_http_server_would_read(self):
        host = f"127.0.0.1:{self.server.port}"
        for dup in ("X-Forwarded-Host: 127.0.0.1:8070\r\nX-Forwarded-Host: lab.example.net\r\n", "X-Forwarded-Host: lab.example.net\r\nX-Workshop-Token: a\r\nX-Workshop-Token: b\r\n"):
            raw = f"POST /api/v1/units HTTP/1.1\r\nHost: {host}\r\nContent-Type: application/json\r\nContent-Length: 2\r\n{dup}\r\n{{}}"
            with socket.create_connection(("127.0.0.1", self.server.port), timeout=2) as s:
                s.sendall(raw.encode())
                data = s.recv(65536)
            self.assertIn(b" 400 ", data.split(b"\r\n")[0], dup)

    def test_a_refusal_closes_the_connection_so_the_unread_body_is_not_taken_for_a_request(self):
        host = f"127.0.0.1:{self.server.port}"
        smuggled = f"GET /api/v1/sensors HTTP/1.1\r\nHost: {host}\r\n\r\n"
        raw = (f"POST /api/v1/units HTTP/1.1\r\nHost: {host}\r\nContent-Type: application/json\r\nX-Forwarded-Host: lab.example.net\r\nContent-Length: {len(smuggled)}\r\n\r\n{smuggled}")
        with socket.create_connection(("127.0.0.1", self.server.port), timeout=2) as s:
            s.sendall(raw.encode())
            data = b""
            try:
                while chunk := s.recv(65536):
                    data += chunk
            except socket.timeout:
                pass
        self.assertEqual(data.count(b"HTTP/1.1 "), 1, data[:300])
        self.assertIn(b"401" if self.token else b"403", data.split(b"\r\n")[0])


class NoTokenSet(RemotePost):
    token = None

    def test_must_fail_a_remote_post_is_refused_whatever_it_sends_when_the_workshop_has_no_token(self):
        for h in ({"X-Forwarded-Host": "lab.example.net:8445"}, {"X-Forwarded-Host": "lab.example.net:8445", "X-Workshop-Token": TOKEN}):
            status, body = self.send(headers=h)
            self.assertEqual((status, body["error"]["code"]), (403, "remote_posts_off"), h)
            self.assertIn("OUTPOST_SENSOR_TOKEN", body["error"]["message"])

    # a Workshop with no token has nothing to compare with: the tests of the class above that need one do not apply
    test_must_fail_a_post_forwarded_from_another_host_without_the_token_is_refused_and_never_reaches_the_route = None
    test_must_fail_a_wrong_token_is_refused_whole_or_cut = None
    test_a_post_forwarded_from_another_host_with_the_token_reaches_the_route = None


class TheToken(unittest.TestCase):
    def test_it_is_read_from_the_environment_by_the_same_rule_as_the_readers(self):
        self.assertIsNone(server_mod.read_token({}))
        self.assertIsNone(server_mod.read_token({"OUTPOST_SENSOR_TOKEN": ""}))
        self.assertEqual(server_mod.read_token({"OUTPOST_SENSOR_TOKEN": TOKEN}), TOKEN)
        with self.assertRaises(ValueError) as cm:
            server_mod.read_token({"OUTPOST_SENSOR_TOKEN": "short"})
        self.assertIn("OUTPOST_SENSOR_TOKEN", str(cm.exception))
        self.assertNotIn("short", str(cm.exception).replace("OUTPOST_SENSOR_TOKEN", ""))


if __name__ == "__main__":
    unittest.main()
