"""The Workshop's sample units file keeps, for the OAK, the hash the reader computes of the calibration it reads: `canonical_hash` of the
device's `eepromToJson()` dict, which is what the operator's saved file holds. The file is the operator's, on one machine, so CI skips this."""
import json
import unittest
from pathlib import Path

from outpost_sensor.device import canonical_hash

FIXTURE = Path(__file__).resolve().parents[3] / "apps" / "workshop" / "tests" / "fixtures" / "units.json"
SAVED = Path("/home/marko/cameras/mac/oakd-lite-calibration.json")


class SampleUnits(unittest.TestCase):
    @unittest.skipUnless(SAVED.is_file(), f"{SAVED} is the operator's saved file and is absent here (as on CI)")
    def test_the_oak_hash_is_the_readers_hash_of_the_saved_calibration(self):
        units = json.loads(FIXTURE.read_text())
        self.assertEqual(units["OAK-1"]["factory_calibration"]["sha256"], canonical_hash(json.loads(SAVED.read_text())))

    def test_the_d435f_hash_is_not_recorded_with_its_reason(self):
        fc = json.loads(FIXTURE.read_text())["D435F-1"]["factory_calibration"]
        self.assertIsNone(fc["sha256"])
        self.assertIn("not yet read by the reader", fc["sha256_reason"])


if __name__ == "__main__":
    unittest.main()
