"""The lease rule on a robot (ADR-0042 decision 7, its amendment of 2026-12-22 (second)): with `--gate`, the controller's methods are refused unless the gate's lease holder is the
Workshop's client. A stub gate answers hello and gate.who on loopback (a TCP one and a Unix socket's), the holder it is told to; the reader's own fake device does the rest."""

import json
import os
import socket
import socketserver
import tempfile
import threading
import time
import unittest
from pathlib import Path

from outpost_sensor import lease
from outpost_sensor.control import ControlServer
from outpost_sensor.lease import WORKSHOP_CLIENT, GateLease

from helpers import Rpc, free_reader

SETTINGS = (("settings.apply", {"settings": {}}),)      # refused unless the Workshop holds the robot (the operator's rule, 2026-12-23)
STOPS = (("streams.stop", {}), ("record.stop", {}))      # never refused by the lease: a goal that takes the gate must not trap a stream or a recording
READS = ("hello", "devices.list", "device.settings", "streams.list", "record.status", "record.list", "stats.compare")


class StubGate:
    """What a gate says to `hello` and `gate.who`: `holder` None is a free robot; `protocol` is the number it names (None: none)."""

    def __init__(self, holder=None, protocol=1, unix: Path | None = None):
        self.holder, self.protocol, self.asked, self.said = holder, protocol, [], []
        outer = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                for line in self.rfile:
                    call = json.loads(line)
                    outer.asked.append((call["method"], call.get("params")))
                    if call["method"] == "hello":
                        result = {"name": "stub-gate", "version": "0", "protocol": outer.protocol}
                    elif call["method"] == "gate.who":
                        result = {"holder": outer.holder, "lease_id": None, **({"protocol": outer.protocol} if outer.protocol is not None else {})}
                    else:
                        self.wfile.write(json.dumps({"jsonrpc": "2.0", "id": call["id"], "error": {"code": -32601, "message": "no"}}).encode() + b"\n")
                        continue
                    self.wfile.write(json.dumps({"jsonrpc": "2.0", "id": call["id"], "result": result}).encode() + b"\n")

        if unix is not None:
            self.server = socketserver.ThreadingUnixStreamServer(str(unix), Handler)
            self.address = str(unix)
        else:
            self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
            self.address = f"127.0.0.1:{self.server.server_address[1]}"
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class LeaseCase(unittest.TestCase):
    def serve(self, gate_address: str | None):
        self.reader, _ = free_reader()
        self.server = ControlServer(self.reader, 0, lease=None if gate_address is None else GateLease(gate_address, timeout=1.0))
        self.client = Rpc(self.server.port)
        self.addCleanup(lambda: (self.client.close(), self.server.close(), self.reader.close()))
        return self.client

    def gate(self, **kw) -> StubGate:
        g = StubGate(**kw)
        self.addCleanup(g.close)
        return g

    def refused(self, reply, code):
        self.assertEqual(reply.get("error", {}).get("code"), -32000, reply)
        self.assertEqual(reply["error"]["data"]["code"], code, reply)


class TestTheLeaseRule(LeaseCase):
    def test_the_workshop_names_itself_workshop_in_one_place(self):
        self.assertEqual(WORKSHOP_CLIENT, "workshop")

    def test_a_gate_held_by_another_client_refuses_a_setting_and_names_the_holder(self):
        c = self.serve(self.gate(holder="mission-control").address)
        for method, params in SETTINGS:
            with self.subTest(method):
                reply = c.call(method, **params)
                self.refused(reply, "lease_held_by_other")
                self.assertIn("mission-control", reply["error"]["message"])

    def test_a_free_gate_refuses_too(self):
        c = self.serve(self.gate(holder=None).address)
        for method, params in SETTINGS:
            with self.subTest(method):
                self.refused(c.call(method, **params), "lease_not_held")

    def test_a_gate_held_by_the_workshops_client_lets_the_controller_work(self):
        g = self.gate(holder=WORKSHOP_CLIENT)
        c = self.serve(g.address)
        self.assertEqual(c.call("controller.acquire")["result"], {"controller": True})
        self.assertIn("depth", c.call("streams.start", names=["depth"])["result"]["active"])
        self.assertEqual(c.call("streams.stop", names=["depth"])["result"]["active"], [])
        self.assertIn("settings", c.call("settings.apply", settings={})["result"])
        self.assertEqual(c.call("controller.release")["result"], {"controller": False})
        asked = [m for m, _ in g.asked]
        self.assertEqual(asked.count("gate.who"), 1, asked)       # the setting is asked about, watching is not
        self.assertEqual(g.asked[0], ("hello", {"client": "outpost-sensor"}))

    def test_the_stops_are_exempt_from_the_lease_like_controller_release(self):
        g = self.gate(holder=WORKSHOP_CLIENT)
        c = self.serve(g.address)
        self.assertEqual(c.call("controller.acquire")["result"], {"controller": True})
        c.call("streams.start", names=["depth"])
        g.holder = "outpost-runner"          # a goal took the gate
        before = len(g.asked)
        self.assertEqual(c.call("streams.stop", names=["depth"])["result"]["active"], [])
        reply = c.call("record.stop")
        self.assertNotEqual(reply.get("error", {}).get("data", {}).get("code", "").startswith("lease_"), True, reply)      # not_recording: the recorder's own answer, not the lease's
        self.assertEqual(len(g.asked), before, "a stop asks the gate nothing")
        self.refused(c.call("settings.apply", settings={}), "lease_held_by_other")

    def test_watching_and_recording_go_on_whoever_holds_the_gate_and_ask_it_nothing(self):
        for holder in ("outpost-runner", None):
            with self.subTest(holder=holder):
                g = self.gate(holder=holder)
                c = self.serve(g.address)
                self.assertEqual(c.call("controller.acquire")["result"], {"controller": True})
                self.assertIn("depth", c.call("streams.start", names=["depth"])["result"]["active"])
                for method in ("record.start", "snapshot"):
                    code = c.call(method).get("error", {}).get("data", {}).get("code", "")
                    self.assertFalse(code.startswith("lease_") or code == "gate_unreachable", (method, code))      # the recorder's own answer, if any, not the lease's
                self.assertEqual(g.asked, [], "watching and recording ask the gate nothing")
                self.refused(c.call("settings.apply", settings={}), "lease_held_by_other" if holder else "lease_not_held")

    def test_a_stop_still_needs_the_controller(self):
        c = self.serve(self.gate(holder="x").address)
        for method, params in STOPS:
            with self.subTest(method):
                self.assertEqual(c.call(method, **params)["error"]["data"]["code"], "not_controller")

    def test_the_timeout_is_a_deadline_for_the_whole_question_not_for_each_read(self):
        class Dribble(socketserver.StreamRequestHandler):
            def handle(self):
                self.rfile.readline()
                for byte in b'{"jsonrpc": "2.0", "id": 1, "result": {}}\n':      # a byte every 0.15 s: no single read waits longer than the timeout
                    self.wfile.write(bytes([byte]))
                    self.wfile.flush()
                    time.sleep(0.15)

        slow = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Dribble)
        threading.Thread(target=slow.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (slow.shutdown(), slow.server_close()))
        check = GateLease(f"127.0.0.1:{slow.server_address[1]}", timeout=1.0)
        t0 = time.monotonic()
        with self.assertRaises(lease.LeaseRefused) as raised:
            check.check()
        self.assertEqual(raised.exception.code, "gate_unreachable")
        self.assertLess(time.monotonic() - t0, 2.0)

    def test_a_lease_that_ends_between_two_calls_refuses_the_second(self):
        g = self.gate(holder=WORKSHOP_CLIENT)
        c = self.serve(g.address)
        self.assertEqual(c.call("controller.acquire")["result"], {"controller": True})
        g.holder = "outpost-runner"
        self.refused(c.call("settings.apply", settings={}), "lease_held_by_other")
        self.assertEqual(c.call("controller.release")["result"], {"controller": False})      # letting go is never refused

    def test_reads_stay_free_whoever_holds_the_gate(self):
        g = self.gate(holder="mission-control")
        c = self.serve(g.address)
        for method in READS:
            with self.subTest(method):
                self.assertNotIn("error", c.call(method))
        self.assertEqual(c.call("controller.release")["result"], {"controller": False})
        self.assertEqual(g.asked, [], "a read asks the gate nothing")

    def test_an_unreachable_gate_refuses(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            dead = f"127.0.0.1:{s.getsockname()[1]}"          # a port nobody listens on once the socket closes
        c = self.serve(dead)
        reply = c.call("settings.apply", settings={})
        self.refused(reply, "gate_unreachable")
        self.assertIn(dead, reply["error"]["message"])
        self.assertNotIn("error", c.call("hello"))

    def test_a_gate_that_answers_what_is_not_a_gate_refuses(self):
        class Junk(socketserver.StreamRequestHandler):
            def handle(self):
                self.rfile.readline()
                self.wfile.write(b"not json\n")

        junk = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Junk)
        threading.Thread(target=junk.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (junk.shutdown(), junk.server_close()))
        self.refused(self.serve(f"127.0.0.1:{junk.server_address[1]}").call("settings.apply", settings={}), "gate_unreachable")

    def test_a_gate_that_speaks_a_newer_protocol_refuses(self):
        self.refused(self.serve(self.gate(holder=WORKSHOP_CLIENT, protocol=99).address).call("settings.apply", settings={}), "gate_unreachable")

    def test_a_gate_that_closes_without_an_answer_refuses(self):
        class Closer(socketserver.StreamRequestHandler):
            def handle(self):
                pass

        closer = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Closer)
        threading.Thread(target=closer.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (closer.shutdown(), closer.server_close()))
        self.refused(self.serve(f"127.0.0.1:{closer.server_address[1]}").call("settings.apply", settings={}), "gate_unreachable")

    def test_a_unix_socket_gate_is_asked_the_same_way(self):
        folder = tempfile.mkdtemp(prefix="ls-", dir=os.environ.get("TMPDIR"))
        path = Path(folder) / "g.sock"
        g = StubGate(holder="x", unix=path)
        self.addCleanup(g.close)
        c = self.serve(str(path))
        self.refused(c.call("settings.apply", settings={}), "lease_held_by_other")
        g.holder = WORKSHOP_CLIENT
        self.assertEqual(c.call("controller.acquire")["result"], {"controller": True})
        self.assertIn("settings", c.call("settings.apply", settings={})["result"])

    def test_with_no_gate_the_reader_behaves_as_it_did(self):
        c = self.serve(None)
        self.assertEqual(c.call("controller.acquire")["result"], {"controller": True})
        self.assertIn("depth", c.call("streams.start", names=["depth"])["result"]["active"])

    def test_the_gate_address_is_checked_when_it_is_given(self):
        for bad in ("", "nohost", "host:", "host:0", "host:99999", "host:port"):
            with self.subTest(bad):
                with self.assertRaises(ValueError):
                    GateLease(bad)
        self.assertEqual(lease.parse_address("127.0.0.1:5000"), ("tcp", ("127.0.0.1", 5000)))
        self.assertEqual(lease.parse_address("/run/g.sock"), ("unix", "/run/g.sock"))

    def test_serve_refuses_a_bad_gate_address_before_it_opens_anything(self):
        from outpost_sensor.cli import main
        self.assertEqual(main(["serve", "--device", "fake", "--name", "cam", "--ws-port", "0", "--control-port", "0", "--recordings-port", "0", "--gate", "nonsense"]), 2)
