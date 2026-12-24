"""RFC-0049 step L-7: the lidar's page carries the scan facts the lesson needs, each quoted from the maker's spec page; the lesson `scanning-lidar` recomputes
them. Standard library only."""
import json
import math
import unittest
from pathlib import Path

from outpost_workshop import lesson as L, sensorpage as sp
from test_lesson_api import Served

REPO = Path(__file__).resolve().parents[3]
LESSONS, SENSORS = REPO / "lessons", REPO / "sensors"
SPEC = "https://www.slamtec.com/en/c1/spec"


class LidarFacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((SENSORS / "lidar" / "sensor.json").read_text())
        cls.facts = cls.raw["facts"]

    def test_the_page_still_validates(self):
        sp.validate_sensor(self.raw)

    def test_the_spec_page_is_a_document_of_the_page(self):
        self.assertIn(SPEC, [d["url"] for d in self.raw["documents"]])

    def test_each_new_fact_is_the_makers_cell_with_its_row_named(self):
        want = {"scan_frequency_typ_hz": (10, "Hz", "10Hz (Typical)", "Sample Frequency"),
                "scan_frequency_min_hz": (8, "Hz", "8~12Hz", "Sample Frequency"),
                "scan_frequency_max_hz": (12, "Hz", "8~12Hz", "Sample Frequency"),
                "angular_resolution_deg": (0.72, "deg", "0.72°", "Angle Resolution"),
                "range_accuracy_mm": (30, "mm", "±30mm", "Range Accuracy"),
                "range_resolution_mm": (15, "mm", "15mm", "Ranging Resolution")}
        for key, (value, unit, in_quote, row) in want.items():
            f = self.facts[key]
            self.assertEqual((f["value"], f["unit"], f["source"], f["official"]), (value, unit, SPEC, True), key)
            self.assertIn(in_quote, f["quote"], key)
            self.assertIn(row, f["locator"], key)
            self.assertEqual(f["read_at"], "2026-12-22", key)

    def test_the_new_facts_name_no_term_so_that_promote_cannot_call_them_unreported(self):
        for key in ("scan_frequency_typ_hz", "angular_resolution_deg", "range_accuracy_mm", "range_resolution_mm"):
            self.assertNotIn("term", self.facts[key], key)


class ScanningLidar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lesson = L.load_lesson(LESSONS / "scanning-lidar")
        cls.constants = L.load_constants(LESSONS / "constants.json")
        cls.facts = json.loads((SENSORS / "lidar" / "sensor.json").read_text())["facts"]
        cls.given = {}
        for name, spec in cls.lesson["inputs"].items():
            if spec["from"] == "fact":
                f = cls.facts[spec["key"]]
                cls.given[name] = L.convert(f["value"], f["unit"], spec["unit"])
        cls.got = L.compute(cls.lesson, cls.given, cls.constants)

    def test_it_covers_the_lidar_in_three_levels_and_follows_stereo_depth(self):
        self.assertEqual(self.lesson["sensors"], ["lidar"])
        self.assertEqual([lv["id"] for lv in self.lesson["levels"]], ["basics", "geometry", "uncertainty"])
        order = json.loads((LESSONS / "order.json").read_text())["order"]
        self.assertEqual(order[order.index("stereo-depth") + 1], "scanning-lidar")

    def test_it_credits_every_input_and_its_text_and_lints_clean(self):
        srcs = self.lesson["sources"]
        self.assertEqual({s["input"] for s in srcs if "input" in s}, set(self.lesson["inputs"]))
        self.assertEqual(len([s for s in srcs if "text" in s]), 1)
        self.assertEqual([str(p) for p in L.lint(LESSONS, SENSORS, REPO / "robots") if p.lesson == "scanning-lidar"], [])

    def test_the_light_round_trip_at_the_farthest_range_is_about_eighty_nanoseconds(self):
        self.assertAlmostEqual(self.got["t_max"], 2 * 12 / 299792458 * 1e9, places=6)
        self.assertAlmostEqual(self.got["t_max"], 80.055, places=3)
        self.assertAlmostEqual(self.got["t_res"], 2 * 0.015 / 299792458 * 1e12, places=4)  # 100 ps for 15 mm

    def test_the_angular_step_is_the_coverage_over_the_points_of_a_turn(self):
        self.assertAlmostEqual(self.got["points"], 500)
        self.assertAlmostEqual(self.got["step"], 0.72)
        self.assertAlmostEqual(self.got["step_slow"], 360 / (5000 / 8))
        self.assertAlmostEqual(self.got["step_fast"], 360 / (5000 / 12))

    def test_neighbouring_points_thin_with_distance(self):
        for key, d in (("gap1", 1), ("gap4", 4), ("gap12", 12)):
            self.assertAlmostEqual(self.got[key], 2 * d * math.tan(math.radians(0.72) / 2) * 1000, places=6, msg=key)
        self.assertAlmostEqual(self.got["gap4"] / self.got["gap1"], 4.0)
        self.assertAlmostEqual(self.got["gap12"], 150.80, places=1)

    def test_half_the_spacing_grows_and_the_range_accuracy_is_flat_until_they_are_equal(self):
        self.assertAlmostEqual(self.got["half12"], self.got["gap12"] / 2)
        cross = 0.030 / math.tan(math.radians(0.72) / 2)
        self.assertAlmostEqual(self.got["cross"], cross, places=6)
        self.assertAlmostEqual(self.got["cross"], 4.77, places=2)
        self.assertAlmostEqual(self.got["half_at_cross"], 30.0, places=6)

    def test_the_lesson_names_no_radial_or_axial_error(self):
        text = " ".join((LESSONS / "scanning-lidar" / lv["file"]).read_text() for lv in self.lesson["levels"]) + json.dumps(self.lesson["formulas"]) + json.dumps(self.lesson["charts"])
        for word in ("radial", "axial"):
            self.assertNotIn(word, text.lower())

    def test_a_tilted_wall_has_a_wider_gap_by_one_over_cosine_squared(self):
        theta = math.radians(60)
        self.assertAlmostEqual(self.got["tilt_ratio"], 1 / math.cos(theta) ** 2, places=9)
        self.assertAlmostEqual(self.got["range_tilt"], 4 / math.cos(theta), places=9)
        self.assertAlmostEqual(self.got["gap_tilt4"], 2 * 4000 * math.tan(math.radians(0.72) / 2) / math.cos(theta) ** 2, places=6)   # the gap4 of the lesson, over cos squared
        self.assertEqual(self.lesson["formulas"]["gap_tilt4"]["expr"], "gap4 * tilt_ratio")
        self.assertAlmostEqual(self.got["gap_tilt4"] / self.got["gap4"], self.got["tilt_ratio"], places=3)

    def test_the_farthest_range_is_for_a_white_target_and_a_black_one_gives_half_of_it(self):
        self.assertEqual((self.facts["range_max_m"]["value"], self.facts["range_black_m"]["value"]), (12, 6))
        for k in ("range_max_m", "range_black_m", "range_white_reflectivity_pct", "range_black_reflectivity_pct"):
            self.assertIn("White\uff1a0.05~12m (70% Reflectivity)", self.facts[k]["quote"], k)
            self.assertIn("Black\uff1a0.05~6m (10% Reflectivity)", self.facts[k]["quote"], k)
            self.assertEqual(self.facts[k]["source"], SPEC, k)
        self.assertEqual((self.facts["range_white_reflectivity_pct"]["value"], self.facts["range_black_reflectivity_pct"]["value"]), (70, 10))

    def test_the_declared_examples_recompute_with_the_lint(self):
        self.assertGreaterEqual(len(self.lesson["examples"]), 1)


class LidarOverTheApi(Served):
    def test_the_lesson_renders_with_its_numbers_and_every_source_resolved(self):
        status, body = self.j("/api/v1/lessons/scanning-lidar")
        self.assertEqual((status, body["sensor"]), (200, "lidar"))
        self.assertEqual([lv["id"] for lv in body["levels"]], ["basics", "geometry", "uncertainty"])
        for lv in body["levels"]:
            self.assertNotIn("{{", lv["markdown"], lv["id"])
        self.assertIn("0.72 deg", body["levels"][1]["markdown"])
        self.assertIn("500", body["levels"][1]["markdown"])
        srcs = body["sources"]
        by = {s["name"]: s for s in srcs if s["kind"] == "input"}
        self.assertEqual(set(by), set(L.load_lesson(LESSONS / "scanning-lidar")["inputs"]))
        self.assertIn(SPEC, json.dumps(by["freq"]))
        self.assertIn("8~12Hz, 10Hz (Typical)", json.dumps(by["freq"]))
        self.assertIn("physics.nist.gov", json.dumps(by["c"]))
        self.assertEqual(len([s for s in srcs if s["kind"] == "text"]), 1)

    def test_the_sensor_page_lists_the_lesson_and_its_two_checks(self):
        body = self.j("/api/v1/sensors/lidar")[1]
        (x,) = body["lessons"]
        self.assertEqual((x["id"], [lv["id"] for lv in x["levels"]]), ("scanning-lidar", ["basics", "geometry", "uncertainty"]))
        by = {c["fact"]: c for c in body["checks"]}
        step = by["angular_resolution_deg"]
        self.assertEqual((step["verdict"], step["unit"], step["fact_value"], step["compared"]), ("agrees", "deg", 0.72, 0.72))
        self.assertAlmostEqual(step["computed"], 0.72)
        res = by["range_resolution_mm"]
        self.assertEqual((res["verdict"], res["unit"]), ("implies", "ps"))
        self.assertAlmostEqual(res["computed"], 100.069, places=2)

    def test_a_changed_angular_resolution_disagrees(self):
        self.edit_page("lidar", lambda d: d["facts"]["angular_resolution_deg"].update(value=0.9))
        by = {c["fact"]: c for c in self.j("/api/v1/sensors/lidar")[1]["checks"]}
        self.assertEqual(by["angular_resolution_deg"]["verdict"], "disagrees")


if __name__ == "__main__":
    unittest.main()
