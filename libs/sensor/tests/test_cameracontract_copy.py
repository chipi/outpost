"""The reader's `cameracontract` is a byte-equal copy of `runfile.cameracontract` (outpost_sensor imports nothing of the repository's): the real face is held to
the same check as the simulated one (seam 7)."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


class TestCopy(unittest.TestCase):
    def test_byte_equal(self):
        source = ROOT / "libs/runfile/src/runfile/cameracontract.py"
        copy = ROOT / "libs/sensor/src/outpost_sensor/cameracontract.py"
        self.assertEqual(copy.read_bytes(), source.read_bytes(), f"copy {source} over {copy}")


if __name__ == "__main__":
    unittest.main()
