"""The copies of `require_loopback` and `require_port` agree, and `parse_range` has one use. The Workshop imports nothing of the reader's (apps/workshop/CONTRACT.md),
so `apps/workshop/seam.py` and `server.py` keep their own copies of what `libs/sensor` has in `net.py`; VIEWER-PLATFORM-PLAN step 7 makes them one. Until then this
table, run through each copy, is what stops them drifting: the same inputs, the same answers (an exception counts by its type, the wording is each copy's own).
`parse_range` is the reader's recordings server's alone (the Workshop no longer serves a recording, ADR-0042 decision 5): its table is kept, against `net.parse_range`."""
import importlib
import sys
import unittest
from pathlib import Path

from outpost_sensor import net, recordings

WORKSHOP_SRC = Path(__file__).resolve().parents[3] / "apps" / "workshop" / "src"
sys.path.insert(0, str(WORKSHOP_SRC))
for lib in ("modelgate", "worlds", "harness", "runfile", "navcore", "worldmodel", "gate"):  # what the Workshop's server imports and this venv does not install
    sys.path.insert(0, str(WORKSHOP_SRC.parents[2] / "libs" / lib / "src"))
seam = importlib.import_module("outpost_workshop.seam")
server = importlib.import_module("outpost_workshop.server")

RANGES = (None, "", "bytes=0-", "bytes=0-0", "bytes=0-9", "bytes=5-", "bytes=5-5", "bytes=9-9", "bytes=10-", "bytes=10-20", "bytes=0-99", "bytes=-1", "bytes=-5",
          "bytes=-10", "bytes=-100", "bytes=-0", "bytes=-", "bytes=", "bytes=5-2", "bytes=1-2,4-5", "items=0-1", "bytes = 0-1", " bytes=0-3 ", "BYTES=0-3", "bytes=a-b",
          "bytes=0--1", "bytes=00-01", "bytes=9999999999999999999-")
SIZES = (0, 1, 10, 4096)
HOSTS = ("127.0.0.1", "127.0.0.2", "127.255.255.254", "localhost", "LOCALHOST", "::1", "0:0:0:0:0:0:0:1", "0.0.0.0", "::", "192.168.1.5", "10.0.0.1", "example.com", "",
         "127.0.0.1 ", "localhost.", "[::1]", "::ffff:127.0.0.1", "2130706433")
PORTS = (0, 1, 80, 8080, 65535, 65536, -1, 70000, True, False, None, "80", 80.0, 1.5, [], b"80")


def outcome(fn, *args):
    try:
        return ("ok", fn(*args))
    except Exception as e:  # the type is the answer
        return ("raised", type(e).__name__)


class CopiesAgree(unittest.TestCase):
    def test_parse_range_is_the_one_the_recordings_server_uses_and_the_workshop_has_none(self):
        self.assertIs(recordings.parse_range, net.parse_range)
        self.assertFalse(hasattr(seam, "parse_range"))
        self.assertEqual(outcome(net.parse_range, "bytes=0-9", 100), ("ok", (0, 9)))
        self.assertEqual(outcome(net.parse_range, "bytes=-5", 100), ("ok", (95, 99)))
        self.assertEqual(outcome(net.parse_range, "bytes=100-", 100), ("raised", "ValueError"))

    def test_require_loopback_in_net_and_in_the_workshops_seam_accept_the_same_hosts(self):
        for host in HOSTS:
            self.assertEqual(outcome(net.require_loopback, host), outcome(seam.require_loopback, host), repr(host))
        self.assertEqual(outcome(net.require_loopback, "127.0.0.1"), ("ok", "127.0.0.1"))
        self.assertEqual(outcome(net.require_loopback, "192.168.1.5"), ("raised", "ValueError"))

    def test_require_port_in_net_and_in_the_workshops_server_accept_the_same_ports(self):
        for port in PORTS:
            self.assertEqual(outcome(net.require_port, port), outcome(server.require_port, port), repr(port))
        self.assertEqual(outcome(net.require_port, 0), ("ok", 0))
        self.assertEqual(outcome(net.require_port, 65536), ("raised", "ValueError"))

    def test_the_token_rule_in_the_reader_and_in_the_workshops_server_accepts_the_same_tokens(self):
        from outpost_sensor import entrance
        for token in ("", "short", "x" * 15, "x" * 16, "x" * 128, "x" * 129, "a.b_c~d-0123456789", "with space 0123456789", "quote\"0123456789abcde", "naïve-0123456789abcdef", "example-token-aaaaaaaaaaaaaaaa"):
            env = {entrance.TOKEN_ENV: token}
            self.assertEqual(outcome(entrance.read_token, env), outcome(server.read_token, env), repr(token))
        self.assertEqual(entrance.TOKEN_ENV, server.TOKEN_ENV)
        self.assertEqual(outcome(entrance.read_token, {entrance.TOKEN_ENV: "short"}), ("raised", "ValueError"))
        self.assertEqual(outcome(entrance.read_token, {entrance.TOKEN_ENV: "x" * 16}), ("ok", "x" * 16))

    def test_the_table_is_not_empty_of_both_kinds_of_answer(self):
        answers = {outcome(net.parse_range, h, s)[0] for h in RANGES for s in SIZES}
        self.assertEqual(answers, {"ok", "raised"})
        self.assertIn(("ok", None), {outcome(net.parse_range, h, 10) for h in RANGES})


if __name__ == "__main__":
    unittest.main()
