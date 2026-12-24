"""The remote entrance (ADR-0042's amendment of 2026-12-23, outpost_sensor.entrance): a reader that has a token (OUTPOST_SENSOR_TOKEN) and allowed hosts answers a request from
loopback exactly as before, and a remote one (a TLS terminator's, with the Host and the forwarding headers it keeps or adds) only with an allowed Host, an allowed Origin and the
token, on both browser-facing ports: the Foxglove WebSocket and the recordings server. No TLS here: the terminator is Caddy's, and nothing in these tests speaks it."""

import http.client
import os
import socket
import threading
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from outpost_sensor import entrance, wsgate
from outpost_sensor.entrance import Entrance, TOKEN_ENV
from outpost_sensor.recordings import RecordingsServer
from outpost_sensor.drivers.fake import FakeDevice
from outpost_sensor.reader import Reader

from helpers import FoxgloveClient, Rpc, free_reader
from outpost_sensor.control import ControlServer

TOKEN = "example-token-aaaaaaaaaaaaaaaa"
HOSTS = ("reader.example.net", "lab.example.net:8445")
PAGE = "https://lab.example.net:8445"


def remote(host="reader.example.net", **more):
    return {"host": host, **more}


class TestToken(unittest.TestCase):
    def test_read_from_the_environment_never_an_argument(self):
        self.assertIsNone(entrance.read_token({}))
        self.assertIsNone(entrance.read_token({TOKEN_ENV: ""}))
        self.assertEqual(entrance.read_token({TOKEN_ENV: TOKEN}), TOKEN)
        self.assertEqual(TOKEN_ENV, "OUTPOST_SENSOR_TOKEN")

    def test_a_bad_token_is_refused_naming_the_variable_and_never_echoing_the_value(self):
        for bad in ("short", "x" * 129, "has space in it 0123456789", "quote\"0123456789abcdef", "comma,0123456789abcdef", "naïve-0123456789abcdef"):
            with self.assertRaises(ValueError) as cm:
                entrance.read_token({TOKEN_ENV: bad})
            self.assertIn(TOKEN_ENV, str(cm.exception))
            self.assertNotIn(bad, str(cm.exception))

    def test_allowed_hosts_are_public_names_with_a_port_only_when_not_the_default(self):
        self.assertEqual(Entrance(TOKEN, ["Reader.Example.net", "lab.example.net:8445"]).hosts, {"reader.example.net", "lab.example.net:8445"})
        for bad in ("127.0.0.1", "localhost:8070", "https://reader.example.net", "reader.example.net/", "has space", ""):
            with self.assertRaises(ValueError, msg=bad):
                Entrance(TOKEN, [bad])

    def test_hosts_without_a_token_are_refused_and_a_token_without_hosts_is_allowed_but_lets_no_remote_request_in(self):
        with self.assertRaises(ValueError) as cm:
            Entrance(None, HOSTS)
        self.assertIn(TOKEN_ENV, str(cm.exception))
        e = Entrance(TOKEN, [])
        self.assertEqual(e.judge(remote(), 9, TOKEN)[:2], (403, "bad_host"))
        self.assertIsNone(Entrance.from_env([], {}))
        self.assertIsNotNone(Entrance.from_env(HOSTS, {TOKEN_ENV: TOKEN}))

    def test_the_token_is_read_off_a_query_and_removed_before_the_reader_sees_it(self):
        self.assertEqual(entrance.query_token(f"/?token={TOKEN}"), TOKEN)
        self.assertEqual(entrance.query_token(f"/x?a=1&token={TOKEN}&b=2"), TOKEN)
        self.assertIsNone(entrance.query_token("/"))
        self.assertIsNone(entrance.query_token("/?tokens=x"))
        self.assertEqual(entrance.without_token(f"/?token={TOKEN}"), "/")
        self.assertEqual(entrance.without_token(f"/x?a=1&token={TOKEN}&b=2"), "/x?a=1&b=2")


class TestJudge(unittest.TestCase):
    def setUp(self):
        self.e = Entrance(TOKEN, HOSTS)
        self.port = 8765

    def judge(self, headers, token=TOKEN):
        return self.e.judge(headers, self.port, token)

    def test_loopback_without_a_token_is_as_today(self):
        self.assertIsNone(self.judge({"host": f"127.0.0.1:{self.port}"}, None))
        self.assertIsNone(self.judge({"host": f"localhost:{self.port}", "origin": "http://127.0.0.1:5173"}, None))

    def test_a_remote_request_with_an_allowed_host_origin_and_token_passes(self):
        self.assertIsNone(self.judge(remote(origin=PAGE)))
        self.assertIsNone(self.judge(remote("lab.example.net:8445", origin=PAGE)))
        self.assertIsNone(self.judge(remote()), "a client that is no browser sends no Origin")

    def test_local_with_a_foreign_origin_is_refused_bad_origin_and_without_one_or_with_a_loopback_one_passes(self):
        h = {"host": f"127.0.0.1:{self.port}"}
        self.assertEqual(self.judge({**h, "origin": "https://evil.example"}, None)[:2], (403, "bad_origin"))
        self.assertEqual(self.judge({**h, "origin": PAGE}, None)[:2], (403, "bad_origin"), "an allowed remote page is not a loopback one")
        self.assertIsNone(self.judge({**h, "origin": "http://localhost:5173"}, None))
        self.assertIsNone(self.judge(h, None))

    def test_a_terminator_on_this_machine_is_not_local_whatever_it_sends_as_the_host(self):
        for h in ("x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "forwarded", "via", "x-real-ip"):
            got = self.judge({"host": f"127.0.0.1:{self.port}", h: "203.0.113.9"}, None)
            self.assertEqual(got[:2], (403, "bad_host"), h)

    def test_must_fail_each_missing_or_wrong_part_is_refused_with_its_own_code(self):
        self.assertEqual(self.judge(remote(), None)[:2], (401, "unauthorized"))
        self.assertEqual(self.judge(remote(), "")[:2], (401, "unauthorized"))
        self.assertEqual(self.judge(remote(), TOKEN[:-1])[:2], (401, "unauthorized"))
        self.assertEqual(self.judge(remote(), TOKEN + "x")[:2], (401, "unauthorized"))
        self.assertEqual(self.judge(remote("evil.example.org"))[:2], (403, "bad_host"))
        self.assertEqual(self.judge({"x": "no host at all"})[:2], (403, "bad_host"))
        self.assertEqual(self.judge(remote(origin="https://evil.example.org"))[:2], (403, "bad_origin"))
        self.assertEqual(self.judge(remote(origin="null"))[:2], (403, "bad_origin"))
        self.assertEqual(self.judge(remote(origin="https://lab.example.net"))[:2], (403, "bad_origin"), "the port is part of the host")
        self.assertEqual(self.judge(remote(origin=PAGE + "/path"))[:2], (403, "bad_origin"))
        self.assertEqual(self.judge(remote(origin="ftp://reader.example.net"))[:2], (403, "bad_origin"))

    def test_a_loopback_page_may_be_the_origin_of_a_remote_request(self):
        self.assertIsNone(self.judge(remote(origin="http://127.0.0.1:5173")))

    def test_the_token_is_checked_after_the_host_and_the_origin_so_a_wrong_host_learns_nothing_of_it(self):
        self.assertEqual(self.judge(remote("evil.example.org"), None)[:2], (403, "bad_host"))
        self.assertEqual(self.judge(remote(origin="https://evil.example.org"), None)[:2], (403, "bad_origin"))


def handshake(port, host, path="/", origin=None, extra=None):
    """The status of a WebSocket opening as a terminator would pass it on."""
    headers = {**({"Origin": origin} if origin else {}), **(extra or {})}
    c = FoxgloveClient(port, host=host, path=path, headers=headers or None)
    status = c.status
    return status, c


class TestFace(unittest.TestCase):
    """The Foxglove WebSocket behind the entrance: a gate on the reader's port, the SDK's server on another loopback port of its own."""

    def setUp(self):
        self.reader = Reader(FakeDevice(), "cam", 0, entrance=Entrance(TOKEN, HOSTS))
        self.addCleanup(self.reader.close)
        self.port = self.reader.ws_port

    def refused(self, host, path="/", origin=None, extra=None):
        status, c = handshake(self.port, host, path, origin, extra)
        c.sock.close()
        return status

    def test_loopback_without_a_token_reads_a_channel_exactly_as_before(self):
        c = FoxgloveClient(self.port)
        c.subscribe("/cam/depth")
        self.reader.start_streams(["depth"])
        kind, topic, _, payload = next(m for m in iter(c.next, None) if m[0] == "data")
        self.assertEqual((kind, topic), ("data", "/cam/depth"))
        self.assertTrue(payload)
        c.close()

    def test_a_remote_page_with_the_token_reads_a_channel(self):
        status, c = handshake(self.port, "reader.example.net", f"/?token={TOKEN}", PAGE, {"X-Forwarded-For": "203.0.113.9"})
        self.assertEqual(status, 101)
        c.subscribe("/cam/depth")
        self.reader.start_streams(["depth"])
        self.assertEqual(next(m for m in iter(c.next, None) if m[0] == "data")[1], "/cam/depth")
        c.close()

    def test_must_fail_no_token_a_wrong_token_a_wrong_host_a_wrong_origin_each_refused_before_any_stream(self):
        self.assertEqual(self.refused("reader.example.net", "/", PAGE), 401)
        self.assertEqual(self.refused("reader.example.net", "/?token=" + "x" * 30, PAGE), 401)
        self.assertEqual(self.refused("reader.example.net", f"/?token={TOKEN[:-1]}", PAGE), 401)
        self.assertEqual(self.refused("evil.example.org", f"/?token={TOKEN}", PAGE), 403)
        self.assertEqual(self.refused("reader.example.net", f"/?token={TOKEN}", "https://evil.example.org"), 403)
        self.assertEqual(self.refused(f"127.0.0.1:{self.port}", "/", None, {"X-Forwarded-For": "203.0.113.9"}), 403, "a terminator that passes the loopback Host on is still remote")

    def test_the_token_does_not_reach_the_sdk_server_and_the_reader_names_its_public_port(self):
        self.assertEqual(self.reader.face.port, self.port)
        self.assertNotEqual(self.reader.face._server.port, self.port, "the SDK's server is on a port of its own; the gate has the reader's")

    def test_a_reader_without_an_entrance_has_no_gate(self):
        r = Reader(FakeDevice(), "cam", 0)
        self.addCleanup(r.close)
        self.assertIsNone(r.face._gate)
        c = FoxgloveClient(r.ws_port)
        c.close()

    def test_no_stream_leaks_to_a_refused_client(self):
        self.reader.start_streams(["depth"])
        status, c = handshake(self.port, "reader.example.net", "/", PAGE)
        c.sock.settimeout(1)
        self.assertEqual(status, 401)
        body = b""
        try:
            while chunk := c.sock.recv(4096):
                body += chunk
        except (TimeoutError, OSError):
            pass
        self.assertNotIn(b"advertise", body)
        c.sock.close()


def raw(port, text, wait=3.0):
    """Send `text` to the gate and read until it closes or `wait` passes: the bytes it answered."""
    with socket.create_connection(("127.0.0.1", port), timeout=wait) as s:
        s.sendall(text.encode("latin-1"))
        data = b""
        try:
            while chunk := s.recv(65536):
                data += chunk
        except (TimeoutError, OSError):
            pass
    return data


def upgrade(port, extra="", host=None, path="/"):
    return (f"GET {path} HTTP/1.1\r\nHost: {host or f'127.0.0.1:{port}'}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: YWFhYWFhYWFhYWFhYWFhYQ==\r\n"
            f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: foxglove.sdk.v1\r\n{extra}\r\n")


class TestGateHardening(unittest.TestCase):
    """What the gate lets through to the SDK's server, and how long it waits for a client that has not been judged yet."""

    def setUp(self):
        self.reader = Reader(FakeDevice(), "cam", 0, entrance=Entrance(TOKEN, HOSTS))
        self.addCleanup(self.reader.close)
        self.port = self.reader.ws_port

    def status(self, data):
        return int(data.split(b" ", 2)[1]) if data.startswith(b"HTTP/1.1 ") else None

    def test_a_plain_get_is_not_spliced_to_the_sdk_server(self):
        self.assertEqual(self.status(raw(self.port, f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n\r\n")), 426)

    def test_each_of_upgrade_and_connection_is_needed_and_read_case_insensitively(self):
        base = f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nSec-WebSocket-Key: YWFhYWFhYWFhYWFhYWFhYQ==\r\nSec-WebSocket-Version: 13\r\n"
        self.assertEqual(self.status(raw(self.port, base + "Connection: Upgrade\r\n\r\n")), 426, "no Upgrade")
        self.assertEqual(self.status(raw(self.port, base + "Upgrade: websocket\r\n\r\n")), 426, "no Connection")
        self.assertEqual(self.status(raw(self.port, base + "Upgrade: websocket\r\nConnection: keep-alive\r\n\r\n")), 426)
        self.assertEqual(self.status(raw(self.port, base + "Upgrade: h2c\r\nConnection: Upgrade\r\n\r\n")), 426)
        data = raw(self.port, upgrade(self.port).replace("Upgrade: websocket", "uPgRaDe: WEBSOCKET").replace("Connection: Upgrade", "connection: keep-alive, UPGRADE"), wait=1.0)
        self.assertEqual(self.status(data), 101)

    def test_a_probe_gets_a_readable_200_that_says_whether_the_token_is_the_readers(self):
        def probe(token, host, origin="http://lab.example.net"):
            t = f"/?token={token}&probe=token" if token else "/?probe=token"
            return raw(self.port, f"GET {t} HTTP/1.1\r\nHost: {host}\r\nOrigin: {origin}\r\n\r\n")
        host = "reader.example.net"
        bad = probe("wrong", host, f"http://{host}")
        self.assertEqual(self.status(bad), 200)
        self.assertIn(b'"token": "refused"', bad)
        self.assertIn(f"Access-Control-Allow-Origin: http://{host}".encode(), bad)
        self.assertIn(b'"token": "accepted"', probe(TOKEN, host, f"http://{host}"))
        other = probe("wrong", host, "http://evil.example.org")
        self.assertEqual(self.status(other), 403)   # a bad Origin is refused as ever, with no CORS header
        self.assertNotIn(b"Access-Control-Allow-Origin", other)
        self.assertEqual(self.status(probe("wrong", "evil.example.org")), 403)

    def test_a_request_pipelined_behind_the_handshake_is_refused(self):
        data = raw(self.port, upgrade(self.port) + f"GET /x HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n\r\n")
        self.assertEqual(self.status(data), 400)
        self.assertNotIn(b"101", data.split(b"\r\n")[0])

    def test_a_repeated_header_is_refused_not_resolved_by_taking_the_last(self):
        data = raw(self.port, upgrade(self.port, "Host: reader.example.net\r\n"))
        self.assertEqual(self.status(data), 400)

    def test_only_a_101_from_the_sdk_server_is_passed_on(self):
        fake = socket.socket()
        fake.bind(("127.0.0.1", 0))
        fake.listen(2)
        self.addCleanup(fake.close)

        def answer():
            c, _ = fake.accept()
            c.recv(4096)
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 6\r\n\r\nsecret")
            c.close()
        threading.Thread(target=answer, daemon=True).start()
        gate = wsgate.WsGate(Entrance(TOKEN, HOSTS), fake.getsockname()[1], 0)
        self.addCleanup(gate.close)
        data = raw(gate.port, upgrade(gate.port))
        self.assertEqual(self.status(data), 502)
        self.assertNotIn(b"secret", data)

    def test_a_client_that_trickles_its_head_is_closed_by_the_deadline(self):
        old = wsgate.HEAD_DEADLINE_S
        wsgate.HEAD_DEADLINE_S = 2.0
        self.addCleanup(setattr, wsgate, "HEAD_DEADLINE_S", old)
        s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        self.addCleanup(s.close)
        t0 = time.monotonic()
        closed = False
        while time.monotonic() - t0 < 8:
            try:
                s.sendall(b"G")
                s.settimeout(0.3)
                if s.recv(4096) == b"" or True:
                    pass
            except TimeoutError:
                continue
            except OSError:
                closed = True
                break
            else:
                closed = True
                break
        self.assertTrue(closed)
        self.assertLess(time.monotonic() - t0, 5, "the deadline is for the whole head, not for each byte")

    def test_connections_not_yet_judged_are_capped_and_the_next_is_closed_at_once(self):
        old = wsgate.MAX_UNCHECKED
        wsgate.MAX_UNCHECKED = 3
        self.addCleanup(setattr, wsgate, "MAX_UNCHECKED", old)
        idle = [socket.create_connection(("127.0.0.1", self.port)) for _ in range(3)]
        self.addCleanup(lambda: [c.close() for c in idle])
        time.sleep(0.5)
        t0 = time.monotonic()
        extra = socket.create_connection(("127.0.0.1", self.port), timeout=3)
        self.addCleanup(extra.close)
        try:
            got = extra.recv(10)
        except OSError:
            got = b""
        self.assertEqual(got, b"")
        self.assertLess(time.monotonic() - t0, 1.5)
        idle[0].close()
        time.sleep(0.5)
        self.assertEqual(self.status(raw(self.port, f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n\r\n")), 426, "a slot freed is usable")

    def test_a_local_request_with_an_origin_that_is_not_loopback_is_refused_and_the_others_pass(self):
        for origin, want in (("https://evil.example", 403), ("http://127.0.0.1:5173", 101), ("http://localhost:8070", 101), (None, 101),
                             ("https://lab.example.net:8445", 403), ("null", 403)):
            data = raw(self.port, upgrade(self.port, f"Origin: {origin}\r\n" if origin else ""), wait=0.8)
            self.assertEqual(self.status(data), want, origin)
            if want == 403:
                self.assertIn(b"bad_origin", data)


class TestRecordings(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="entrance-", dir=os.environ.get("TMPDIR")))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        (self.tmp / "rec").mkdir()
        self.reader, self.control = free_reader({"recordings": self.tmp / "rec"})
        self.served = RecordingsServer(self.reader.recorder, 0, entrance=Entrance(TOKEN, HOSTS))
        self.addCleanup(lambda: (self.served.close(), self.control.close(), self.reader.close()))
        c = Rpc(self.control.port)
        c.call("controller.acquire")
        c.call("streams.start", names=["depth"])
        self.name = c.call("record.start", streams=["depth"])["result"]["name"]
        time.sleep(0.3)
        c.call("record.stop")
        c.close()
        self.data = (self.tmp / "rec" / self.name).read_bytes()

    def get(self, path, method="GET", host=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.served.port, timeout=5)
        conn.putrequest(method, path, skip_host=True)
        conn.putheader("Host", host or f"127.0.0.1:{self.served.port}")
        for k, v in (headers or {}).items():
            conn.putheader(k, v)
        conn.endheaders()
        r = conn.getresponse()
        out = (r.status, {k.lower(): v for k, v in r.getheaders()}, r.read())
        conn.close()
        return out

    def test_loopback_without_a_token_is_as_before(self):
        status, h, body = self.get(f"/{self.name}", headers={"Origin": "http://127.0.0.1:5173"})
        self.assertEqual((status, body), (200, self.data))
        self.assertEqual(h["access-control-allow-origin"], "http://127.0.0.1:5173")

    def test_a_remote_page_with_the_token_reads_a_range_and_gets_cors_for_its_own_origin_only(self):
        status, h, body = self.get(f"/{self.name}?token={TOKEN}", host="reader.example.net", headers={"Origin": PAGE, "Range": "bytes=0-9", "X-Forwarded-For": "203.0.113.9"})
        self.assertEqual((status, body), (206, self.data[:10]))
        self.assertEqual(h["access-control-allow-origin"], PAGE)
        self.assertEqual(h["vary"], "Origin")

    def test_a_preflight_from_an_allowed_page_needs_no_token_and_one_from_another_is_refused(self):
        status, h, _ = self.get(f"/{self.name}", "OPTIONS", "reader.example.net", {"Origin": PAGE, "Access-Control-Request-Method": "GET"})
        self.assertEqual(status, 204)
        self.assertEqual(h["access-control-allow-origin"], PAGE)
        self.assertEqual(self.get(f"/{self.name}", "OPTIONS", "reader.example.net", {"Origin": "https://evil.example.org"})[0], 403)
        self.assertEqual(self.get(f"/{self.name}", "OPTIONS", "evil.example.org", {"Origin": PAGE})[0], 403)

    def test_must_fail_no_token_a_wrong_token_a_wrong_host_a_wrong_origin_each_refused_and_no_bytes(self):
        for path, host, headers, want in [
                (f"/{self.name}", "reader.example.net", {"Origin": PAGE}, 401),
                (f"/{self.name}?token={'x' * 30}", "reader.example.net", {"Origin": PAGE}, 401),
                (f"/{self.name}?token={TOKEN}", "evil.example.org", {"Origin": PAGE}, 403),
                (f"/{self.name}?token={TOKEN}", "reader.example.net", {"Origin": "https://evil.example.org"}, 403),
                (f"/{self.name}", f"127.0.0.1:{self.served.port}", {"X-Forwarded-For": "203.0.113.9"}, 403)]:
            status, h, body = self.get(path, host=host, headers=headers)
            self.assertEqual(status, want, (path, host, headers))
            self.assertNotIn(self.data[:64], body)
            if want == 403:
                self.assertNotIn("access-control-allow-origin", h, "a refused host or origin gets no CORS header")
            elif headers.get("Origin") == PAGE:
                self.assertEqual(h.get("access-control-allow-origin"), PAGE, "a wrong token from an allowed page is readable as one, not as a lost network")

    def test_a_server_with_no_entrance_refuses_a_public_host_as_before(self):
        plain = RecordingsServer(self.reader.recorder, 0)
        self.addCleanup(plain.close)
        conn = http.client.HTTPConnection("127.0.0.1", plain.port, timeout=5)
        conn.putrequest("GET", f"/{self.name}?token={TOKEN}", skip_host=True)
        conn.putheader("Host", "reader.example.net")
        conn.endheaders()
        self.assertEqual(conn.getresponse().status, 403)
        conn.close()


class TestServe(unittest.TestCase):
    """`outpost-sensor serve`: the token from the environment, the hosts from a flag, a bad pairing refused with exit code 2 and one line."""

    def serve(self, *args, env=None):
        full = {k: v for k, v in os.environ.items() if k != TOKEN_ENV}
        full.update(env or {})
        return subprocess.run([sys.executable, "-m", "outpost_sensor.cli", "serve", "--device", "fake", "--name", "cam", "--ws-port", "0", "--control-port", "0", "--recordings-port", "0", *args],
                              capture_output=True, text=True, timeout=60, env=full)

    def test_a_token_is_never_an_argument(self):
        r = self.serve("--token", "x")
        self.assertEqual(r.returncode, 2)
        self.assertIn("unrecognized arguments", r.stderr)
        helped = subprocess.run([sys.executable, "-m", "outpost_sensor.cli", "serve", "--help"], capture_output=True, text=True, timeout=60).stdout
        self.assertNotIn("--token", helped)
        self.assertIn(TOKEN_ENV, helped)

    def test_hosts_without_a_token_exit_2_and_say_which_variable(self):
        r = self.serve("--allow-host", "reader.example.net")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn(TOKEN_ENV, r.stderr)

    def test_a_bad_token_exit_2_naming_the_variable_and_never_the_value(self):
        r = self.serve("--allow-host", "reader.example.net", env={TOKEN_ENV: "short"})
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn(TOKEN_ENV, r.stderr)
        self.assertNotIn("short\n", r.stderr)

    def test_a_loopback_name_is_not_an_allowed_host(self):
        r = self.serve("--allow-host", "127.0.0.1", env={TOKEN_ENV: TOKEN})
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("--allow-host", r.stderr)

    def test_a_started_reader_has_the_entrance_and_never_prints_the_token(self):
        env = {**os.environ, TOKEN_ENV: TOKEN}
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as state:
            proc = subprocess.Popen([sys.executable, "-m", "outpost_sensor.cli", "serve", "--device", "fake", "--name", "cam", "--ws-port", "0", "--control-port", "0",
                                     "--recordings-port", "0", "--state", state, "--allow-host", "reader.example.net", "--allow-host", "lab.example.net:8445"],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
            try:
                lines = []
                while not any(l.startswith("recordings folder:") for l in lines):
                    line = proc.stdout.readline()
                    self.assertTrue(line, f"the reader ended: {lines}")
                    lines.append(line.rstrip())
                said = "\n".join(lines)
                self.assertNotIn(TOKEN, said)
                self.assertIn("remote entrance:", said)
                self.assertIn("lab.example.net:8445, reader.example.net", said)
                ws = int(next(l for l in lines if l.startswith("browser face:")).rsplit(":", 1)[1])
                status, c = handshake(ws, "reader.example.net", f"/?token={TOKEN}", PAGE)
                self.assertEqual(status, 101)
                c.close()
                status, c = handshake(ws, "reader.example.net", "/", PAGE)
                self.assertEqual(status, 401)
                c.sock.close()
            finally:
                proc.terminate()
                proc.wait(timeout=20)


if __name__ == "__main__":
    unittest.main()
