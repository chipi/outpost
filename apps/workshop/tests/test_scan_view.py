"""The scan view's numbers of a lidar unit (the operator's answer 6 of 2026-12-23): `GET /units/{label}/scan-view`, the scanning-lidar lesson's own formulas over the sensor page's facts: the
point spacing at a range, the blind range, the maker's range accuracy against half the spacing between samples with the distance where they are equal, the three zoom distances and the spin rate against the maker's.
Standard library only, over temporary copies of the real `sensors/` and `lessons/`."""
import math
import unittest

from test_depth_error import Served

GAP_PER_M = lambda step_deg: 2 * math.tan(math.radians(step_deg) / 2) * 1000   # the lesson's `2 * d * tan(step / 2)` for d = 1 m, in mm


class ScanView(Served):
    def view(self, query=""):
        s, a = self.j("/units/LIDAR-1/scan-view" + query)
        self.assertEqual(s, 200, a)
        return a

    def test_without_a_measured_point_count_the_step_is_the_makers_and_says_so(self):
        a = self.view()
        self.assertTrue(a["available"])
        self.assertEqual((a["unit"], a["sensor"], a["lesson"]), ("LIDAR-1", "lidar", "scanning-lidar"))
        self.assertEqual((a["step"]["deg"], a["step"]["source"], a["step"]["label"]), (0.72, "maker", "source"))
        self.assertEqual(a["step"]["fact"], "angular_resolution_deg")
        self.assertAlmostEqual(a["gap_at_1m_mm"], GAP_PER_M(0.72), places=9)
        self.assertAlmostEqual(a["gap_at_1m_mm"], 12.566536, places=6)

    def test_a_point_count_the_reader_gives_makes_the_step_measured_and_says_so(self):
        a = self.view("?points=450")
        self.assertEqual((a["step"]["source"], a["step"]["label"]), ("measured", "measured"))
        self.assertAlmostEqual(a["step"]["deg"], 0.8, places=12)
        self.assertEqual(a["step"]["points"], 450)
        self.assertAlmostEqual(a["gap_at_1m_mm"], GAP_PER_M(0.8), places=9)

    def test_a_measured_spin_rate_alone_does_not_move_the_rings_it_is_not_a_point_count(self):
        self.assertAlmostEqual(self.view("?rate_hz=11.2")["gap_at_1m_mm"], GAP_PER_M(0.72), places=9)

    def test_the_blind_range_the_range_and_the_along_beam_error_are_the_pages_facts_with_their_quotes(self):
        a = self.view()
        self.assertEqual((a["blind"]["m"], a["blind"]["label"], a["blind"]["key"]), (0.05, "source", "blind_range_m"))
        self.assertIn("0.05 meters", a["blind"]["quote"])
        self.assertEqual((a["range_max"]["m"], a["range_max"]["label"]), (12, "source"))
        self.assertEqual((a["along"]["mm"], a["along"]["label"], a["along"]["key"]), (30, "source", "range_accuracy_mm"))
        self.assertEqual(a["along"]["quote"], "±30mm")

    def test_the_two_errors_cross_where_the_lessons_formula_says_and_that_is_the_apis_number(self):
        a = self.view()
        self.assertAlmostEqual(a["crossing"]["m"], 0.030 / math.tan(math.radians(0.72) / 2), places=9)
        self.assertAlmostEqual(a["crossing"]["m"], 4.7745855, places=6)
        self.assertEqual(a["crossing"]["label"], "derived")
        self.assertIn("the maker's", a["crossing"]["why"])
        b = self.view("?points=450")
        self.assertAlmostEqual(b["crossing"]["m"], 0.030 / math.tan(math.radians(0.8) / 2), places=9)
        self.assertEqual(b["crossing"]["label"], "derived")
        self.assertIn("measured", b["crossing"]["why"])   # the step it rests on is measured; the crossing is a calculation from it

    def test_three_zoom_distances_near_the_crossing_and_the_maximum_with_each_error_and_which_dominates(self):
        a = self.view()
        z = a["zoom"]
        self.assertEqual([x["id"] for x in z], ["near", "crossing", "max"])
        self.assertEqual([x["d_m"] for x in z][0::2], [1, 12])
        self.assertAlmostEqual(z[1]["d_m"], a["crossing"]["m"], places=9)
        for x in z:
            self.assertEqual(x["along_mm"], 30)
            self.assertAlmostEqual(x["gap_mm"], GAP_PER_M(0.72) * x["d_m"], places=6)
            self.assertAlmostEqual(x["half_gap_mm"], x["gap_mm"] / 2, places=9)
        self.assertEqual([x["larger"] for x in z], ["accuracy", "equal", "spacing"])
        self.assertAlmostEqual(z[1]["half_gap_mm"], 30, places=6)
        self.assertAlmostEqual(z[2]["half_gap_mm"], 75.399216, places=5)

    def test_the_range_is_for_a_white_target_and_a_black_one_gives_less(self):
        a = self.view()
        self.assertEqual((a["range_max"]["m"], a["range_max"]["target"]), (12, "white, 70 % reflectivity"))
        self.assertEqual((a["range_black"]["m"], a["range_black"]["target"]), (6, "black, 10 % reflectivity"))
        self.assertIn("White", a["range_max"]["quote"])

    def test_without_a_measured_rate_the_spin_panel_has_the_makers_figures_and_says_not_measured(self):
        s = self.view()["spin"]
        self.assertIsNone(s["measured"])
        self.assertEqual((s["level"], s["verdict"]), ("not_measured", "not measured"))
        m = s["maker"]
        self.assertEqual((m["typical_hz"], m["min_hz"], m["max_hz"], m["sample_rate_hz"]), (10, 8, 12, 5000))
        self.assertEqual((m["points_typical"], m["points_slow"], round(m["points_fast"])), (500, 625, 417))
        self.assertEqual((m["step_typical_deg"], m["step_slow_deg"], m["step_fast_deg"]), (0.72, 0.576, 0.864))
        self.assertEqual(m["label"], "source")
        self.assertIn("8~12Hz", m["quote"])

    def test_the_typical_rate_is_the_same_as_the_makers_no_note_and_no_warning(self):
        s = self.view("?rate_hz=10.02")["spin"]
        self.assertEqual((s["level"], s["measured"]["label"], s["measured"]["rate_hz"]), ("same", "measured", 10.02))

    def test_a_rate_inside_the_makers_8_to_12_that_is_not_the_typical_is_a_note_not_a_warning(self):
        s = self.view("?rate_hz=11.2")["spin"]
        self.assertEqual(s["level"], "note")
        self.assertIn("inside", s["verdict"])
        self.assertNotIn("warning", s["verdict"])
        self.assertAlmostEqual(s["points_per_turn"]["value"], 5000 / 11.2, places=9)
        self.assertEqual((s["points_per_turn"]["label"], "maker's sample rate" in s["points_per_turn"]["why"]), ("assumed", True))
        self.assertAlmostEqual(s["step_at_rate"]["deg"], 360 / (5000 / 11.2), places=9)
        self.assertAlmostEqual(s["gap_ratio"], (360 / (5000 / 11.2)) / 0.72, places=9)
        self.assertEqual(s["step_at_rate"]["label"], "assumed")

    def test_a_rate_outside_the_makers_range_is_a_warning(self):
        for rate in ("7.5", "12.6", "20"):
            s = self.view("?rate_hz=" + rate)["spin"]
            self.assertEqual(s["level"], "warning", rate)
            self.assertIn("outside", s["verdict"])

    def test_the_makers_limits_belong_to_the_range_not_the_note(self):
        self.assertEqual(self.view("?rate_hz=8")["spin"]["level"], "note")
        self.assertEqual(self.view("?rate_hz=12")["spin"]["level"], "note")

    def test_a_sensor_the_lesson_does_not_cover_is_not_available_with_a_200(self):
        s, a = self.j("/units/OAK-1/scan-view")
        self.assertEqual(s, 200)
        self.assertFalse(a["available"])
        self.assertIn("scanning", a["why"])

    def test_bad_requests_are_refused_and_an_unknown_unit_is_a_404(self):
        for q in ("?rate_hz=0", "?rate_hz=-1", "?rate_hz=abc", "?rate_hz=nan", "?rate_hz=1000", "?points=0", "?points=abc", "?points=1.5", "?points=100000000"):
            self.assertEqual(self.j("/units/LIDAR-1/scan-view" + q)[0], 400, q)
        self.assertEqual(self.j("/units/NOPE/scan-view")[0], 404)


if __name__ == "__main__":
    unittest.main()
