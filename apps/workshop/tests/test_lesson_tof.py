"""RFC-0049 step L-8 (the iPhone and time-of-flight part): the VL53L8CX's page carries the zone facts the lesson needs, each quoted from ST's datasheet; the
iPhone's page carries only what Apple publishes; the `tof-zones` lesson over both."""
import json
import math
import unittest
from pathlib import Path

from outpost_workshop import lesson as L, sensorpage as sp
from test_lesson_api import Served

REPO = Path(__file__).resolve().parents[3]
SENSORS, LESSONS = REPO / "sensors", REPO / "lessons"
DS = "https://www.st.com/resource/en/datasheet/vl53l8cx.pdf"
APPLE = "https://support.apple.com/en-us/111829"
C = 299792458.0

# key -> (value, unit, a string the quote must hold, a string the locator must hold)
ST_FACTS = {
    "range_min_cm": (2, "cm", "2 to 400 cm per zone", "Table 1"),
    "fov_horizontal_deg": (45, "deg", "Detection volume 45° 45° 65°", "Table 2"),
    "fov_vertical_deg": (45, "deg", "Detection volume 45° 45° 65°", "Table 2"),
    "zones_8x8_total": (64, "1", "There are 64 zones in total.", "8.1.2"),
    "frame_rate_8x8_hz": (15, "Hz", "when ranging continuously at 15 Hz", "Table 19"),
    "frame_rate_4x4_hz": (30, "Hz", "when ranging continuously at 30 Hz", "Table 18"),
    "accuracy_8x8_near_mm": (11, "mm", "White target (88%) ±11 mm ±10 mm", "Table 20"),
    "accuracy_8x8_far_pct": (5, "%", "White target (88%) ±5% ±5%", "Table 20"),
    "range_8x8_white_dark_mm": (4000, "mm", "White target (88%) Inner Typical 4000 mm Minimum 4000 mm Typical 1550 mm Minimum 1100 mm", "Table 19"),
    "range_8x8_white_5klux_mm": (1550, "mm", "White target (88%) Inner Typical 4000 mm Minimum 4000 mm Typical 1550 mm Minimum 1100 mm", "Table 19"),
    "range_8x8_gray17_dark_mm": (2450, "mm", "Gray target (17%) Inner Typical 2450 mm Minimum 1500 mm Typical 1150 mm Minimum 900 mm", "Table 19"),
    "spad_receiver": (True, None, "Receiving array of SPADS (single photon avalanche diodes)", "Features"),
}


class TofFacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((SENSORS / "tof" / "sensor.json").read_text())

    def test_the_page_still_validates(self):
        sp.validate_sensor(self.raw)

    def test_each_new_fact_is_the_datasheets_with_its_quote_and_place(self):
        for key, (value, unit, quote, place) in ST_FACTS.items():
            with self.subTest(key):
                f = self.raw["facts"][key]
                self.assertEqual((f["value"], f["unit"]), (value, unit))
                self.assertEqual((f["source"], f["official"], f["read_at"]), (DS, True, "2026-12-22"))
                self.assertIn(quote, f["quote"])
                self.assertIn(place, f["locator"])

    def test_the_page_names_the_part_as_the_datasheet_does(self):
        self.assertIn("VL53L8CX", self.raw["name"])
        self.assertEqual(self.raw["documents"][0]["url"], DS)


class IphoneFacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((SENSORS / "iphone15pro" / "sensor.json").read_text())

    def test_the_page_still_validates(self):
        sp.validate_sensor(self.raw)

    def test_apple_publishes_no_lidar_range_resolution_or_field_of_view_so_the_page_has_none(self):
        lidar = [k for k in self.raw["facts"] if "lidar" in k]
        self.assertEqual(sorted(lidar), ["lidar_night_mode_portraits", "lidar_scanner"])
        f = self.raw["facts"]["lidar_night_mode_portraits"]
        self.assertEqual((f["value"], f["source"], f["official"]), (True, APPLE, True))
        self.assertEqual(f["quote"], "Night mode portraits enabled by LiDAR Scanner")
        self.assertIn("Camera", f["locator"])

    def test_every_fact_of_the_page_is_apples_own_page(self):
        for k, f in self.raw["facts"].items():
            self.assertEqual((f["source"], f["official"]), (APPLE, True), k)


class TofLesson(Served):
    def lesson(self, sensor):
        status, body = self.j(f"/api/v1/lessons/tof-zones?sensor={sensor}")
        self.assertEqual(status, 200, body)
        return body

    def test_the_real_lesson_lints_clean_with_its_examples(self):
        self.assertEqual(L.lint(LESSONS, SENSORS), [])

    def test_it_follows_echo_ranging_in_the_learn_order(self):
        order = json.loads((LESSONS / "order.json").read_text())["order"]
        self.assertEqual(order[:4], ["stereo-depth", "scanning-lidar", "echo-ranging", "tof-zones"])
        listed = [x["id"] for x in self.j("/api/v1/lessons")[1]["lessons"]]
        self.assertEqual(listed[3], "tof-zones")
        x = self.j("/api/v1/lessons")[1]["lessons"][3]
        self.assertEqual([s["id"] for s in x["sensors"]], ["tof", "iphone15pro"])
        self.assertEqual([lv["id"] for lv in x["levels"]], ["basics", "geometry", "uncertainty"])

    def test_the_tof_renders_with_its_own_numbers_and_every_number_is_the_formulas(self):
        v = self.lesson("tof")["values"]
        side = math.sqrt(64)
        half = math.tan(math.radians(45) / 2)
        self.assertAlmostEqual(v["t_max"]["value"], 2 * 4 / C * 1e9, places=6)
        self.assertEqual(v["t_max"]["unit"], "ns")
        self.assertAlmostEqual(v["t_min"]["value"], 2 * 0.02 / C * 1e12, places=6)
        self.assertAlmostEqual(v["t_acc"]["value"], 2 * 0.011 / C * 1e12, places=6)
        self.assertEqual(v["per_side"]["value"], side)
        self.assertAlmostEqual(v["step"]["value"], 45 / side, places=9)
        for name, d in (("foot1", 1), ("foot3", 3), ("foot_max", 4)):
            self.assertAlmostEqual(v[name]["value"], 2 * d * half / side * 1000, places=6, msg=name)
            self.assertEqual(v[name]["unit"], "mm")
        self.assertAlmostEqual(v["fill"]["value"], 50 ** 2 / (2 * half / side * 1000) ** 2, places=6)
        self.assertAlmostEqual(v["err_far"]["value"], 20, places=9)
        self.assertAlmostEqual(v["keep_dark"]["value"], 2450 / 4000)
        self.assertAlmostEqual(v["keep_amb"]["value"], 1550 / 4000)
        self.assertNotIn("t_phone", v)

    def test_the_inner_and_edge_zones_differ_and_the_average_is_between_them(self):
        v = self.lesson("tof")["values"]
        step = math.radians(45 / 8)
        self.assertAlmostEqual(v["foot1_inner"]["value"], math.tan(step) * 1000, places=6)
        self.assertAlmostEqual(v["foot1_edge"]["value"], (math.tan(math.radians(22.5)) - math.tan(math.radians(22.5) - step)) * 1000, places=6)
        self.assertEqual((round(v["foot1_inner"]["value"], 1), round(v["foot1_edge"]["value"], 1), round(v["foot1"]["value"], 1)), (98.5, 110.9, 103.6))
        self.assertTrue(v["foot1_inner"]["value"] < v["foot1"]["value"] < v["foot1_edge"]["value"])
        self.assertAlmostEqual(v["fov_implied"]["value"], 48.5, places=1)
        self.assertAlmostEqual(v["fov_gap"]["value"], 3.5, places=1)
        self.assertAlmostEqual(v["foot_wide"]["value"], 8.75, places=2)

    def test_the_makers_65_degree_diagonal_is_nearer_the_equal_angle_diagonal_than_the_rectilinear_one(self):
        v = self.lesson("tof")["values"]
        self.assertAlmostEqual(v["diag_rect"]["value"], 60.7, places=1)
        self.assertAlmostEqual(v["diag_equal"]["value"], 45 * math.sqrt(2), places=6)
        self.assertEqual(round(v["diag_equal"]["value"], 1), 63.6)
        self.assertLess(abs(65 - v["diag_equal"]["value"]), abs(65 - v["diag_rect"]["value"]))
        self.assertAlmostEqual(v["diag_azel"]["value"], 62.8, places=1)   # the azimuth and elevation convention
        self.assertLess(abs(65 - v["diag_azel"]["value"]), abs(65 - v["diag_rect"]["value"]))

    def test_the_zone_mapping_is_said_not_to_be_given_with_both_bounds_and_each_assumption_named(self):
        text = " ".join(" ".join(lv["markdown"].split()) for lv in self.lesson("tof")["levels"])
        self.assertNotIn("the zones are equal in angle, not in width", text)
        self.assertNotIn("the real zones are equal in angle", text)
        self.assertIn("does not publish how the zones map", text)
        for bound in ("103.6 mm", "98.49 mm", "110.9 mm"):
            self.assertIn(bound, text)
        self.assertIn("rectilinear", text)
        self.assertIn("equal-angle", text)
        self.assertIn("63.64 deg", text)
        self.assertIn("60.72 deg", text)
        self.assertIn("assumes the rectilinear mapping", text)

    def test_the_text_says_the_two_fields_disagree_and_the_5_klux_is_not_direct_sun(self):
        text = " ".join(" ".join(lv["markdown"].split()) for lv in self.lesson("tof")["levels"])
        self.assertIn("The two fields disagree", text)
        self.assertNotIn("agree to", text)
        self.assertIn("5 kLux is bright overcast daylight, or a place by a window, not direct sun, which is tens of kLux, up to about 100", text)
        self.assertIn("average", text)

    def test_the_phones_time_of_flight_is_an_inference_and_says_so(self):
        text = " ".join(" ".join(lv["markdown"].split()) for lv in self.lesson("iphone15pro")["levels"])
        self.assertIn("That the scanner times light is an inference", text)
        self.assertIn("Apple's pages do not say so", text)
        self.assertNotIn("describe time of flight", text)

    def test_the_footprint_grows_in_proportion_to_the_distance(self):
        v = self.lesson("tof")["values"]
        self.assertAlmostEqual(v["foot3"]["value"] / v["foot1"]["value"], 3, places=9)
        self.assertAlmostEqual(v["foot_max"]["value"] / v["foot1"]["value"], 4, places=9)

    def test_the_iphone_renders_with_light_and_apples_one_published_range_and_no_zone_number(self):
        body = self.lesson("iphone15pro")
        v = body["values"]
        self.assertAlmostEqual(v["t_phone"]["value"], 2 * 5 / C * 1e9, places=6)
        self.assertEqual(v["range_phone"]["label"], "assumed")
        self.assertIn("iPad Pro", v["range_phone"]["evidence"]["why"])
        for name in ("t_max", "fov", "zones", "foot1", "per_side", "step"):
            self.assertNotIn(name, v)
        text = "".join(lv["markdown"] for lv in body["levels"])
        self.assertNotIn("{{", text)
        self.assertIn("does not publish", text)

    def test_the_tofs_inputs_resolve_to_the_pages_facts_with_their_sources(self):
        v = self.lesson("tof")["values"]
        for name, key in (("range_max", "range_max_cm"), ("range_min", "range_min_cm"), ("fov", "fov_horizontal_deg"), ("zones", "zones_8x8_total"),
                          ("acc_near", "accuracy_8x8_near_mm"), ("acc_far", "accuracy_8x8_far_pct"), ("range_white_dark", "range_8x8_white_dark_mm"),
                          ("range_white_amb", "range_8x8_white_5klux_mm"), ("range_gray_dark", "range_8x8_gray17_dark_mm")):
            ev = v[name]["evidence"]
            self.assertEqual((v[name]["label"], ev["kind"], ev["sensor"], ev["key"], ev["source"]), ("nominal", "fact", "tof", key, DS), name)
            self.assertTrue(ev["quote"] and ev["locator"] and ev["read_at"], name)
        self.assertEqual(v["c"]["evidence"]["key"], "speed_of_light_vacuum")

    def test_the_sources_credit_each_input_each_sensor_uses_and_the_makers_words_for_the_text(self):
        tof, phone = self.lesson("tof"), self.lesson("iphone15pro")
        named = {s["name"] for s in tof["sources"] if s["kind"] == "input"}
        self.assertTrue({"c", "k", "range_max", "fov", "zones", "acc_near"} <= named)
        self.assertNotIn("range_phone", named)
        self.assertIn("range_phone", {s["name"] for s in phone["sources"] if s["kind"] == "input"})
        self.assertNotIn("fov", {s["name"] for s in phone["sources"] if s["kind"] == "input"})
        for body in (tof, phone):
            texts = [s["text"] for s in body["sources"] if s["kind"] == "text"]
            self.assertTrue(texts)
        quoted = " ".join(s["text"] for s in tof["sources"] if s["kind"] == "text")
        for words in ("Multitarget detection and distance measurement in each zone", "histograms ensure a cover glass crosstalk immunity above 60 cm"):
            self.assertIn(words, quoted)
        apple = " ".join(s["text"] for s in phone["sources"] if s["kind"] == "text")
        self.assertIn(APPLE, apple)
        self.assertIn("Night mode portraits enabled by LiDAR Scanner", apple)
        self.assertIn("Sources", "".join(lv["markdown"] for lv in tof["levels"]))

    def test_the_fov_check_finds_the_45_and_the_65_diagonal_disagree_and_the_accuracy_check_judges_nothing(self):
        checks = {c["fact"]: c for c in self.lesson("tof")["checks"]}
        self.assertEqual(set(checks), {"fov_horizontal_deg", "accuracy_8x8_near_mm"})
        fov = checks["fov_horizontal_deg"]
        self.assertEqual((fov["verdict"], fov["rule"], fov["unit"]), ("disagrees", "fact_precision", "deg"))
        self.assertAlmostEqual(fov["computed"], 2 * math.degrees(math.atan(math.tan(math.radians(65) / 2) / math.sqrt(2))), places=6)
        acc = checks["accuracy_8x8_near_mm"]
        self.assertEqual((acc["verdict"], acc["unit"]), ("implies", "ps"))
        self.assertAlmostEqual(acc["computed"], 2 * 0.011 / C * 1e12, places=6)
        self.assertEqual(self.lesson("iphone15pro")["checks"], [])

    def test_both_sensor_pages_list_the_lesson(self):
        for sid, ids in (("tof", ["tof-zones"]), ("iphone15pro", ["tof-zones", "camera-image"])):
            page = self.j(f"/api/v1/sensors/{sid}")[1]
            self.assertIn("tof-zones", [x["id"] for x in page["lessons"]], sid)
        self.assertEqual(len(self.j("/api/v1/sensors/tof")[1]["checks"]), 2)

    def test_a_sensor_the_lesson_does_not_cover_is_refused(self):
        status, body = self.j("/api/v1/lessons/tof-zones?sensor=oak")
        self.assertNotEqual(status, 200, body)

    def test_the_lesson_has_no_comparison_because_the_comparison_is_stereo_shaped(self):
        status, body = self.j("/api/v1/lessons/tof-zones/compare")
        self.assertEqual((status, body["error"]["code"]), (404, "no_comparison"))

    def test_a_tof_whose_page_lost_its_field_of_view_is_refused_with_the_reason(self):
        self.edit_page("tof", lambda d: d["facts"].pop("fov_horizontal_deg"))
        status, body = self.j("/api/v1/lessons/tof-zones?sensor=tof")
        self.assertEqual((status, body["error"]["code"]), (422, "lesson_unresolved"))
        self.assertIn("fov_horizontal_deg", body["error"]["message"])


if __name__ == "__main__":
    unittest.main()
