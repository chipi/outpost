"""RFC-0049 step L-6: the D435f's page carries the stereo facts the stereo lesson needs, each quoted from the maker's datasheet."""
import json
import unittest
from pathlib import Path

from outpost_workshop import sensorpage as sp

REPO = Path(__file__).resolve().parents[3]
SENSORS = REPO / "sensors"
DATASHEET = "https://www.realsenseai.com/wp-content/uploads/2026/03/RealSense-D400-Series-Datasheet-Mar-2026.pdf"


class D435Facts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((SENSORS / "d435" / "sensor.json").read_text())
        cls.facts = cls.raw["facts"]

    def test_the_page_still_validates(self):
        sp.validate_sensor(self.raw)

    def test_the_baseline_is_the_datasheets_50_mm_for_the_d435f_column(self):
        f = self.facts["stereo_baseline_m"]
        self.assertEqual((f["value"], f["unit"], f["term"]), (0.05, "m", "depth.baseline_m"))
        self.assertEqual(f["source"], DATASHEET)
        self.assertIn("50mm", f["quote"])
        self.assertIn("D435f", f["locator"])
        self.assertIn("Table 3-49", f["locator"])
        self.assertTrue(f["official"])

    def test_the_depth_hfov_is_the_vga_row_for_the_same_column(self):
        f = self.facts["depth_hfov_vga_deg"]
        self.assertEqual((f["value"], f["unit"]), (75, "deg"))
        self.assertEqual(f["source"], DATASHEET)
        self.assertIn("VGA (4:3)", f["quote"])
        self.assertIn("H:75", f["quote"])
        self.assertIn("Table 3-49", f["locator"])
        self.assertIn("2 m", f["locator"])

    def test_the_d435_columns_cover_the_d435f_is_stated_on_the_page(self):
        for key in ("stereo_baseline_m", "depth_hfov_vga_deg"):
            self.assertIn("D435/D435i/D435f/D435if", self.facts[key]["locator"], key)


if __name__ == "__main__":
    unittest.main()
