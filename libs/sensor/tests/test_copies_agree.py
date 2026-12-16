"""The copies of `parse_range`, `require_loopback` and `require_port` agree. The Workshop imports nothing of the repository (apps/workshop/CONTRACT.md), so
`apps/workshop/seam.py` and `server.py` keep their own copies of what `libs/sensor` has in `view.py` and `net.py`; VIEWER-PLATFORM-PLAN step 7 makes them one.
Until then this table, run through each copy, is what stops them drifting: the same inputs, the same answers (an exception counts by its type, the wording is each
copy's own)."""
import importlib
import sys
import unittest
from pathlib import Path

from outpost_sensor import net, view

WORKSHOP_SRC = Path(__file__).resolve().parents[3] / "apps" / "workshop" / "src"
sys.path.insert(0, str(WORKSHOP_SRC))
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
    def test_parse_range_in_view_and_in_the_workshops_seam_answer_every_header_alike(self):
        for header in RANGES:
            for size in SIZES:
                self.assertEqual(outcome(view.parse_range, header, size), outcome(seam.parse_range, header, size), f"Range {header!r} of {size} bytes")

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

    def test_the_table_is_not_empty_of_both_kinds_of_answer(self):
        answers = {outcome(view.parse_range, h, s)[0] for h in RANGES for s in SIZES}
        self.assertEqual(answers, {"ok", "raised"})
        self.assertIn(("ok", None), {outcome(view.parse_range, h, 10) for h in RANGES})


if __name__ == "__main__":
    unittest.main()
