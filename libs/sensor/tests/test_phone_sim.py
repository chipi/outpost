"""The phone simulator (tests/phone_sim.py) over a real WebSocket: a websockets client reads its
messages through the codec, and the control messages start, stop and are refused as WIRE.md says."""

import json
import unittest

from websockets.sync.client import connect

from outpost_sensor import phonewire
from phone_sim import COLOR, DEPTH, PhoneSim

ALL = ["color", "depth", "depth_confidence", "imu", "pose"]


def read(ws, until, limit=300):
    """Messages (decoded) until `until(got)` is true."""
    got = []
    for _ in range(limit):
        raw = ws.recv(timeout=5)
        got.append(raw if isinstance(raw, str) else phonewire.unpack(raw))
        if until(got):
            return got
    raise AssertionError(f"not satisfied in {limit} messages")


def types(got):
    return [m[0]["type"] for m in got if not isinstance(m, str)]


class PhoneSimTest(unittest.TestCase):
    def setUp(self):
        self.sim = PhoneSim().__enter__()
        self.addCleanup(self.sim.__exit__, None, None, None)
        self.ws = self.enterContext(connect(f"ws://127.0.0.1:{self.sim.port}"))

    def test_hello_first_then_nothing_until_start(self):
        header, payload = phonewire.unpack(self.ws.recv(timeout=5))
        self.assertEqual((header["type"], header["seq"], payload), ("hello", 0, b""))
        self.assertEqual(header["platform"], "ios")
        self.assertEqual(set(header["streams"]), set(ALL))
        with self.assertRaises(TimeoutError):
            self.ws.recv(timeout=0.3)

    def test_start_sends_every_type_and_the_codec_accepts_them(self):
        self.ws.recv(timeout=5)
        self.ws.send(json.dumps({"start": ALL}))
        got = read(self.ws, lambda g: set(types(g)) >= set(ALL) and types(g).count("pose") >= 2)
        by = {}
        for header, payload in got:
            by.setdefault(header["type"], []).append((header, payload))
        self.assertEqual((by["color"][0][0]["width"], by["color"][0][0]["height"]), COLOR)
        self.assertTrue(by["color"][0][1].startswith(b"\xff\xd8"))
        self.assertEqual(len(by["depth"][0][1]), DEPTH[0] * DEPTH[1] * 2)
        self.assertEqual(len(by["depth_confidence"][0][1]), DEPTH[0] * DEPTH[1])
        for name, msgs in by.items():
            self.assertEqual([h["seq"] for h, _ in msgs], list(range(len(msgs))), f"{name}: seq per type from 0")
            stamps = [h["t_ns"] for h, _ in msgs]
            self.assertEqual(stamps, sorted(stamps), f"{name}: t_ns does not go back")
        self.assertEqual(by["depth"][0][0]["t_ns"], by["depth_confidence"][0][0]["t_ns"])
        self.assertNotEqual(by["pose"][0][0]["transform"], by["pose"][-1][0]["transform"])

    def test_only_started_types_and_stop(self):
        self.ws.recv(timeout=5)
        self.ws.send(json.dumps({"start": ["imu"]}))
        got = read(self.ws, lambda g: len(g) >= 5)
        self.assertEqual(set(types(got)), {"imu"})
        self.ws.send(json.dumps({"stop": ["imu"]}))
        # messages already in flight may still arrive; then it goes quiet
        with self.assertRaises(TimeoutError):
            for _ in range(200):
                self.ws.recv(timeout=0.3)

    def test_restart_counts_seq_from_zero(self):
        self.ws.recv(timeout=5)
        self.ws.send(json.dumps({"start": ["imu"]}))
        read(self.ws, lambda g: len(g) >= 3)
        self.ws.send(json.dumps({"stop": ["imu"]}))
        with self.assertRaises(TimeoutError):
            for _ in range(200):
                self.ws.recv(timeout=0.3)
        self.ws.send(json.dumps({"start": ["imu"]}))
        self.assertEqual(phonewire.unpack(self.ws.recv(timeout=5))[0]["seq"], 0)

    def test_unknown_and_malformed_control_is_answered_with_an_error(self):
        self.ws.recv(timeout=5)
        for bad in ('{"start": ["gps"]}', '{"start": ["hello"]}', "nope", '{"go": []}'):
            with self.subTest(bad):
                self.ws.send(bad)
                reply = json.loads(self.ws.recv(timeout=5))
                self.assertEqual(list(reply), ["error"])
        with self.assertRaises(TimeoutError):  # none of them started anything
            self.ws.recv(timeout=0.3)


if __name__ == "__main__":
    unittest.main()
