"""The chart builder (RFC-0049 amendment of 2026-12-23): where a value lands on the canvas, the ticks, the SVG it draws, and that every chart of every lesson draws for each sensor of its lesson."""
import re
import unittest
import xml.etree.ElementTree as ET

from outpost_workshop import charts as C, chartdata as D, lesson as L, lessonview as V
from test_lessons import LESSONS, SENSORS


class Ticks(unittest.TestCase):
    def test_round_values_inside_the_range(self):
        self.assertEqual(C.tick_values(0, 10), [0, 2, 4, 6, 8, 10])
        self.assertEqual(C.tick_values(0, 1), [0, 0.2, 0.4, 0.6, 0.8, 1])
        self.assertEqual(C.tick_values(30.6, 34.3), [31, 32, 33, 34])
        self.assertEqual(C.tick_values(-100, 0)[0], -100)
        self.assertTrue(all(0.4 <= t <= 8.5 for t in C.tick_values(0.4, 8.5)))

    def test_a_value_formats_without_trailing_zeros_and_minus_zero(self):
        self.assertEqual((C.fmt(2.0), C.fmt(0.25), C.fmt(-0.0), C.fmt(1000)), ("2", "0.25", "0", "1000"))


class Scales(unittest.TestCase):
    def test_a_value_maps_to_its_pixel(self):
        s = C.Scale(0, 10, 50, 150)
        self.assertEqual((s(0), s(10), s(5), s(2.5)), (50, 150, 100, 75))

    def test_an_inverted_axis_runs_downward(self):
        s = C.Scale(0, 480, 10, 130, invert=True)
        self.assertEqual((s(0), s(480), s(240)), (130, 10, 70))

    def test_a_drawn_point_is_at_the_pixel_the_scale_gives(self):
        chart = {"alt": "t", "id": "t", "x": {"label": "x", "unit": "m", "lo": 0, "hi": 10, "ticks": [0, 10]},
                 "panels": [{"y": {"label": "y", "unit": "m", "lo": 0, "hi": 100, "ticks": [0, 100]}, "series": [{"points": [(0, 0), (10, 100)], "tone": 0}],
                             "marks": [{"x": 5, "y": 50, "text": "mid", "guides": False}]}]}
        svg = C.render(chart)
        circle = re.search(r'<circle cx="([\d.]+)" cy="([\d.]+)"', svg)
        self.assertEqual((float(circle.group(1)), float(circle.group(2))), (50 + (360 - 12 - 50) / 2, 10 + 130 / 2))
        self.assertIn("mid", svg)

    def test_the_svg_is_well_formed_and_takes_its_colours_from_the_page(self):
        chart = {"alt": "a <b> & c", "id": "t", "x": {"label": "x", "unit": "", "lo": 0, "hi": 1, "ticks": [0, 1]},
                 "panels": [{"y": {"label": "y", "unit": "", "lo": 0, "hi": 1, "ticks": [0, 1]}, "series": [{"points": [(0, 0), (1, 1)], "label": "a"}, {"points": [(0, 1), (1, 0)], "label": "b", "style": "dashed", "tone": 1}]}]}
        root = ET.fromstring(C.render(chart))
        self.assertTrue(root.get("viewBox"))
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,6}\b|rgb\(", C.render(chart)))


class LessonCharts(unittest.TestCase):
    def test_every_chart_draws_for_each_sensor_whose_levels_show_it(self):
        pages, constants = L.sensor_pages(SENSORS), V.read(LESSONS)[2]
        drawn = 0
        for lid, x in V.read(LESSONS)[0].items():
            for sid in x["sensors"]:
                d = V.render(LESSONS / lid, x, pages[sid], constants, pages)
                for name, c in d["charts"].items():
                    root = ET.fromstring(c["svg"])
                    self.assertTrue(root.get("viewBox"), (lid, sid, name))
                    self.assertNotIn("nan", re.sub(r"<title>.*?</title>", "", c["svg"]).lower(), (lid, sid, name))
                    drawn += 1
        self.assertGreater(drawn, 30)

    def test_the_stereo_charts_use_each_sensors_own_baseline_and_focal_length(self):
        pages, constants = L.sensor_pages(SENSORS), V.read(LESSONS)[2]
        x = V.read(LESSONS)[0]["stereo-depth"]
        got = {}
        for sid in ("oak", "d435"):
            d = V.render(LESSONS / "stereo-depth", x, pages[sid], constants, pages)
            top = d["charts"]["disparity-depth"]["data"]["panels"][0]
            got[sid] = [m["y"] for m in top["marks"]]
            self.assertAlmostEqual(got[sid][0], d["values"]["d"]["value"], places=6)
        self.assertNotEqual(got["oak"], got["d435"])
        self.assertAlmostEqual(got["oak"][1], got["oak"][0] / 2, places=6)  # doubling the depth halves the disparity
        self.assertAlmostEqual(got["oak"][3], got["oak"][0] / 8, places=6)

    def test_the_relative_change_per_step_falls_with_the_depth_and_the_pixels_lost_are_the_discrete_difference(self):
        pages, constants = L.sensor_pages(SENSORS), V.read(LESSONS)[2]
        d = V.render(LESSONS / "stereo-depth", V.read(LESSONS)[0]["stereo-depth"], pages["oak"], constants, pages)["charts"]["disparity-depth"]["data"]
        lost, rel = d["panels"][1]["marks"], d["panels"][2]["marks"]
        d1 = d["panels"][0]["marks"][0]["y"]  # the disparity at 1 m; the step is 0.1 m
        self.assertAlmostEqual(lost[0]["y"], d1 - d1 / 1.1, places=6)
        self.assertAlmostEqual(rel[0]["y"], 100 * (1 - 1 / 1.1), places=6)
        self.assertTrue(all(a["y"] > b["y"] for a, b in zip(rel, rel[1:])))

    def test_a_chart_the_lesson_does_not_have_is_unresolved(self):
        with self.assertRaises(L.LessonError):
            V._charts("x", {"charts": {}}, [{"id": "basics", "markdown": ":::chart ghost\ncap\n:::\n"}], {})


if __name__ == "__main__":
    unittest.main()
