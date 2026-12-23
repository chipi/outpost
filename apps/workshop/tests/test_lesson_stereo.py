"""RFC-0049 step L-1: the stereo lesson (`lessons/stereo-depth`) recomputes the handbook's figures, from the OAK page's own facts, nominal values only."""
import json
import math
import unittest
from pathlib import Path

from outpost_workshop import lesson as L

REPO = Path(__file__).resolve().parents[3]
LESSONS, SENSORS = REPO / "lessons", REPO / "sensors"


class StereoDepth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lesson = L.load_lesson(LESSONS / "stereo-depth")
        cls.constants = L.load_constants(LESSONS / "constants.json")
        cls.facts = json.loads((SENSORS / "oak" / "sensor.json").read_text())["facts"]
        cls.got = L.compute(cls.lesson, {
            "B": cls.facts["stereo_baseline_m"]["value"],
            "hfov": cls.facts["mono_hfov_deg"]["value"],
            "maker_pct": cls.facts["depth_error_below_4m_pct"]["value"],
        }, cls.constants)

    def test_it_applies_to_the_oak_and_the_d435_and_has_the_three_levels(self):
        self.assertEqual(self.lesson["sensors"], ["oak", "d435"])
        self.assertEqual([lv["id"] for lv in self.lesson["levels"]], ["basics", "uncertainty", "3d"])

    def test_the_catalogs_facts_are_the_lessons_inputs_and_nothing_is_typed_in_the_lesson(self):
        ins = self.lesson["inputs"]
        self.assertEqual({n for n, s in ins.items() if s["from"] == "fact"}, {"B", "hfov", "maker_pct"})
        self.assertEqual({s["from"] for s in ins.values()} - {"fact"}, {"assumed"})
        self.assertTrue(all(s["why"] for s in ins.values() if s["from"] == "assumed"))

    def test_the_lesson_credits_every_input_and_its_text(self):
        srcs = self.lesson["sources"]
        self.assertEqual({s["input"] for s in srcs if "input" in s}, set(self.lesson["inputs"]))
        (credit,) = [s["text"] for s in srcs if "text" in s]
        self.assertIn("Stereo vision: from first principles to 3D robotics", credit)
        self.assertIn("PRD-009", credit)

    def test_the_declared_examples_recompute_with_the_lint(self):
        self.assertEqual(len(self.lesson["examples"]), 2)
        self.assertEqual([p for p in L.lint(LESSONS, SENSORS, REPO / "robots") if p.lesson == "stereo-depth"], [])

    def test_the_figures_recompute_by_plain_arithmetic(self):
        f = 640 / (2 * math.tan(math.radians(73) / 2))
        self.assertAlmostEqual(f, 432.455, places=3)
        for key, z, want in (("dZ", 1000, 3.854), ("dZ2", 2000, 15.416), ("dZ4", 4000, 61.663), ("dZ8", 8000, 246.654)):
            self.assertAlmostEqual(z * z * 0.125 / (f * 75), want, places=3)
            self.assertAlmostEqual(self.got[key], want, places=3, msg=key)

    def test_the_handbooks_rounded_focal_length_gives_its_printed_figures(self):
        self.assertAlmostEqual(432.5 * 75 / 1000, 32.4375, places=4)
        self.assertAlmostEqual(1000 ** 2 * 0.125 / (432.5 * 75), 3.85, places=2)
        self.assertAlmostEqual(8000 ** 2 * 0.125 / (432.5 * 75), 246.63, places=2)  # the lesson's 246.654 uses 432.455
        self.assertAlmostEqual(self.got["f"], 432.5, delta=0.05)

    def test_the_error_grows_with_the_square_of_the_distance(self):
        self.assertAlmostEqual(self.got["dZ2"] / self.got["dZ"], 4.0)
        self.assertAlmostEqual(self.got["dZ8"] / self.got["dZ4"], 4.0)

    def test_the_one_pixel_case_is_asymmetric_and_the_tangent_is_between_the_two(self):
        g = self.got
        self.assertLess(1000 - g["Z_plus"], g["Z_minus"] - 1000)
        self.assertAlmostEqual(g["slope"], 30.83, places=2)

    def test_the_makers_two_percent_needs_matching_to_about_a_sixth_of_a_pixel_and_nothing_else_adding_error(self):
        self.assertAlmostEqual(self.got["dd_maker"], 0.162, places=3)
        self.assertAlmostEqual(1 / self.got["dd_maker"], 6.17, places=1)   # 0.16 px is a sixth, not a fifth
        text = " ".join((LESSONS / "stereo-depth" / "uncertainty.md").read_text().split())
        self.assertIn("about a sixth of a pixel", text)
        self.assertIn("nothing else adds error", text)
        self.assertNotIn("fifth", text)

    def test_the_depth_is_in_the_colour_frame_only_when_alignment_is_on(self):
        text = " ".join((LESSONS / "stereo-depth" / "3d.md").read_text().split())
        self.assertIn("only when the device's alignment to it is switched on", text)
        self.assertIn("frame of the stereo reference camera", text)
        self.assertNotIn("The depth image of this sensor is aligned", text)

    def test_the_pixel_becomes_the_handbooks_point(self):
        g = self.got
        self.assertAlmostEqual(g["X"], 184.97, delta=0.05)
        self.assertAlmostEqual(g["Y"], -92.49, delta=0.05)
        self.assertAlmostEqual(g["range"], 1021.16, delta=0.05)
        self.assertGreater(g["range"], 1000)
        self.assertAlmostEqual(g["Z_back"], 1000.0)


if __name__ == "__main__":
    unittest.main()
