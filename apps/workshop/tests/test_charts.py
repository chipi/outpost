"""The chart builder (RFC-0049 amendment of 2026-12-23): where a value lands on the canvas, the ticks, the SVG it draws, and that every chart of every lesson draws for each sensor of its lesson."""
import math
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


class Attributes(unittest.TestCase):
    """What a chart's data puts into an attribute is quoted and escaped: a value with a quote in it stays inside its attribute (and the SVG still parses)."""

    EVIL = 'x" onload="alert(1)'

    @staticmethod
    def attrs(svg):
        return {(e.tag.split("}")[1], k) for e in ET.fromstring(svg).iter() for k in e.attrib}

    def test_a_mark_anchor_with_a_quote_stays_inside_its_attribute(self):
        chart = {"alt": "t", "id": "t", "x": {"label": "x", "unit": "m", "lo": 0, "hi": 10, "ticks": [0, 10]},
                 "panels": [{"y": {"label": "y", "unit": "m", "lo": 0, "hi": 100, "ticks": [0, 100]}, "series": [{"points": [(0, 0), (10, 100)], "tone": 0}],
                             "marks": [{"x": 5, "y": 50, "text": "mid", "anchor": self.EVIL}]}]}
        svg = C.render(chart)
        self.assertFalse([a for a in self.attrs(svg) if a[1] == "onload"])
        self.assertIn("&quot;", C._q(self.EVIL))

    def test_a_3d_marks_anchor_with_a_quote_stays_inside_its_attribute(self):
        ax = {"label": "x", "unit": "m", "lo": 0, "hi": 1, "ticks": [0, 1]}
        chart = {"kind": "3d", "alt": "t", "x": ax, "y": ax, "z": ax, "marks": [{"at": (0, 0, 0), "text": "m", "anchor": self.EVIL}]}
        self.assertFalse([a for a in self.attrs(C.render(chart)) if a[1] == "onload"])

    def test_a_chart_id_with_a_quote_stays_inside_its_attribute(self):
        chart = {"alt": "t", "id": self.EVIL, "x": {"label": "x", "unit": "m", "lo": 0, "hi": 10, "ticks": [0, 10]},
                 "panels": [{"y": {"label": "y", "unit": "m", "lo": 0, "hi": 100, "ticks": [0, 100]}, "series": [{"points": [(0, 0), (10, 100)], "tone": 0}]}]}
        self.assertFalse([a for a in self.attrs(C.render(chart)) if a[1] == "onload"])

    def test_a_dots_r_with_a_quote_stays_inside_its_attribute(self):
        ax = {"label": "x", "unit": "m", "lo": 0, "hi": 1, "ticks": [0, 1]}
        chart = {"kind": "3d", "alt": "t", "x": ax, "y": ax, "z": ax, "dots": [{"points": [(0, 0, 0)], "r": self.EVIL}]}
        self.assertFalse([a for a in self.attrs(C.render(chart)) if a[1] == "onload"])


if __name__ == "__main__":
    unittest.main()


class Hole(unittest.TestCase):
    """A hole cut in a synthetic plane of points is a box: it takes a point only when the point is inside it on all three axes, the depth too."""

    def points(self, hole_z):
        axis = lambda: {"label": "a", "unit": "mm", "from": -2, "to": 2}  # noqa: E731
        spec = {"alt": "t", "x": axis(), "y": axis(), "z": {"label": "z", "unit": "mm", "from": 0, "to": 20},
                "dots": [{"grid": {"from": [-1, -1, 10], "to": [1, 1, 10], "axes": [0, 1], "n": 2, "m": 2, "hole": {"from": [-0.5, -0.5, hole_z[0]], "to": [0.5, 0.5, hole_z[1]]}}}]}
        return D._build_3d(spec, {}, {})["dots"][0]["points"]

    def test_a_hole_that_contains_the_plane_in_depth_takes_the_centre_point_out(self):
        pts = self.points((5, 15))
        self.assertEqual(len(pts), 8)
        self.assertNotIn((0.0, 0.0, 10.0), pts)

    def test_a_hole_in_front_of_the_plane_takes_nothing_out(self):
        self.assertEqual(len(self.points((12, 20))), 9)
        self.assertEqual(len(self.points((0, 8))), 9)

    def test_the_depth_edge_counts(self):
        self.assertEqual(len(self.points((10, 10))), 8)


class LabelsNearTheirDots(unittest.TestCase):
    """A mark's label is within 24 px of its dot, or a leader line joins them (the reviewer, 2026-12-23: 34.36 / 8.591 mm sat far from the dots they name)."""

    NEAR = 24.5

    @staticmethod
    def gap(dot, box):
        dx = max(box[0] - dot[0], 0, dot[0] - box[2])
        dy = max(box[1] - dot[1], 0, dot[1] - box[3])
        return (dx * dx + dy * dy) ** 0.5

    def test_every_label_of_every_chart_is_near_its_dot_or_has_a_leader(self):
        pages, constants = L.sensor_pages(SENSORS), V.read(LESSONS)[2]
        ns = "{http://www.w3.org/2000/svg}"
        marks = far = led = 0
        for lid, x in V.read(LESSONS)[0].items():
            for sid in x["sensors"]:
                d = V.render(LESSONS / lid, x, pages[sid], constants, pages)
                for name, c in d["charts"].items():
                    root = ET.fromstring(c["svg"])
                    dots = {e.get("data-m"): (float(e.get("cx")), float(e.get("cy"))) for e in root.iter(ns + "circle") if e.get("data-m")}
                    leaders = {e.get("data-m") for e in root.iter(ns + "path") if e.get("class") == "leader"}
                    for g in root.iter(ns + "g"):
                        k = g.get("data-label")
                        if k is None or k not in dots:
                            continue
                        t = g.find(ns + "text")
                        w, x0, y0 = 7.0 * len(t.text), float(t.get("x")), float(t.get("y"))
                        x0 = x0 - w if t.get("text-anchor") == "end" else x0 - w / 2 if t.get("text-anchor") == "middle" else x0
                        gap = self.gap(dots[k], (x0, y0 - 11, x0 + w, y0 + 3))
                        marks += 1
                        if gap > self.NEAR:
                            far += 1
                            self.assertIn(k, leaders, (lid, sid, name, t.text, round(gap, 1)))
                        if k in leaders:
                            led += 1
                            self.assertGreater(gap, self.NEAR - 0.6, (lid, sid, name, t.text, "a leader for a label that is near its dot"))
        self.assertGreater(marks, 40)
        print("marks", marks, "far", far, "with leaders", led)


class EqualAspect(unittest.TestCase):
    """A chart that claims a true angle is drawn with the same pixels per unit on both axes (review E1: the half field of view was drawn as 24.3 degrees for 36.5)."""

    def _path(self, svg, n):
        paths = re.findall(r'<path d="(M[^"]+)" stroke="var\(--(?:accent|data-plan)\)"', svg)
        return [tuple(map(float, p)) for p in re.findall(r"(-?[\d.]+) (-?[\d.]+)", paths[n])]

    def test_the_drawn_half_angle_is_the_true_one_for_each_sensor(self):
        pages, constants = L.sensor_pages(SENSORS), V.read(LESSONS)[2]
        x = V.read(LESSONS)[0]["stereo-depth"]
        for sid in x["sensors"]:
            d = V.render(LESSONS / "stereo-depth", x, pages[sid], constants, pages)
            c = d["charts"]["half-fov"]
            self.assertTrue(c["data"]["equal"])
            tri, axis = self._path(c["svg"], 0), self._path(c["svg"], 1)
            (ox, oy), (ex, ey) = tri[0], tri[1]
            drawn = math.degrees(math.atan2(abs(ey - oy), abs(ex - ox)))
            self.assertAlmostEqual(axis[1][1], axis[0][1])
            true = d["values"]["hfov"]["value"] / 2
            self.assertAlmostEqual(drawn, true, delta=0.5, msg=sid)

    def test_a_chart_with_two_units_cannot_be_equal(self):
        spec = {"alt": "t", "equal": True, "x": {"label": "x", "unit": "m", "from": 0, "to": 1}, "panels": [{"y": {"label": "y", "unit": "mm", "from": 0, "to": 1}, "series": [{"points": [[0, 0], [1, 1]]}]}]}
        with self.assertRaises(L.LessonError):
            D.build(spec, {})

    def test_equal_pixels_per_unit_on_a_plain_render(self):
        chart = {"alt": "t", "id": "t", "equal": True, "x": {"label": "x", "unit": "px", "lo": 0, "hi": 100, "ticks": [0, 100]},
                 "panels": [{"y": {"label": "y", "unit": "px", "lo": -100, "hi": 100, "ticks": [-100, 100]}, "series": [{"points": [(0, 0), (100, 100)], "tone": 0}]}]}
        pts = self._path(C.render(chart), 0)
        self.assertAlmostEqual(abs(pts[1][0] - pts[0][0]), abs(pts[1][1] - pts[0][1]), places=1)
