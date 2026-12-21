"""The Workshop's `catalogstatus` is a byte-equal copy of `runfile.catalogstatus` (made when this app imported nothing of the repository's; it may import runfile since 2026-12-21, and the copy is not yet retired): a sensor page and a robot's
registration are held to the same status rules (RFC-0046 amendment A4 and A5.6)."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


class TestCopy(unittest.TestCase):
    def test_byte_equal(self):
        source = ROOT / "libs/runfile/src/runfile/catalogstatus.py"
        copy = ROOT / "apps/workshop/src/outpost_workshop/catalogstatus.py"
        self.assertEqual(copy.read_bytes(), source.read_bytes(), f"copy {source} over {copy}")


if __name__ == "__main__":
    unittest.main()
