"""The detections view's numbers of an OAK unit (the operator's answer 10 of 2026-12-23): `GET` and `POST /units/{label}/detections-view`, the detections lesson's own formulas over the
sensor page's facts. Each box's expected width for a known class at its depth beside the drawn width, the two distance readings with their errors, the margin over the camera's threshold,
the flicker over a window of messages, and the model's picture scale; every value marked source, measured, derived or assumed. Standard library only, over temporary copies of the real
`sensors/` and `lessons/`."""
import json
import math
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from outpost_workshop import api
from outpost_workshop.server import WorkshopServer

REPO = Path(__file__).resolve().parents[3]
FIXTURE_UNITS = Path(__file__).resolve().parent / "fixtures" / "units.json"
F = 640 / (2 * math.tan(math.radians(69) / 2))   # the lesson's `W / (2 * tan(radians(hfov) / 2))` at the colour image's width of 640 px, in px
BOX = {"label": "block", "confidence": 0.9, "distance_m": 2.0, "x0": 100, "y0": 80, "x1": 240, "y1": 220}   # 140 px wide, 2 m away


class Detections(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.sensors = self.root / "sensors"
        for sid in ("oak", "lidar", "tof"):
            shutil.copytree(REPO / "sensors" / sid, self.sensors / sid)
        base = json.loads(FIXTURE_UNITS.read_text())["OAK-1"]
        plain = {k: v for k, v in base.items() if k != "factory_calibration"}
        (self.root / "units.json").write_text(json.dumps({"OAK-1": base, "LIDAR-1": {**plain, "sensor": "lidar", "serial": "L1"}}))
        (self.root / "oakd-lite-calibration.json").write_bytes(b"{}")
        self.server = WorkshopServer(0, api.Workshop(self.sensors, self.root / "units.json", lessons=REPO / "lessons"))
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"

    def call(self, path, body=None):
        req = urllib.request.Request(self.base + "/api/v1" + path, data=None if body is None else json.dumps(body).encode(), method="GET" if body is None else "POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def view(self, body=None, unit="OAK-1"):
        s, a = self.call(f"/units/{unit}/detections-view", body)
        self.assertEqual(s, 200, a)
        return a


class Static(Detections):
    def test_without_a_request_it_is_the_lessons_numbers_with_their_labels(self):
        a = self.view()
        self.assertTrue(a["available"])
        self.assertEqual((a["unit"], a["sensor"], a["lesson"]), ("OAK-1", "oak", "detections"))
        self.assertAlmostEqual(a["f"]["px"], F, places=9)
        self.assertEqual((a["f"]["label"], a["image"]["width_px"], a["image"]["label"]), ("derived", 640, "assumed"))   # the lesson's own W, until the page says the stream's
        self.assertEqual((a["maker"]["pct"], a["maker"]["label"], a["maker"]["key"]), (2.0, "source", "depth_error_below_4m_pct"))
        self.assertEqual((a["dw"]["px"], a["dw"]["label"]), (2, "assumed"))
        self.assertEqual((a["boxes"], a["flicker"]["state"], a["threshold"]["state"]), ([], "not_measured", "not_given"))
        self.assertEqual([round(e["width_px"], 1) for e in a["examples"]], [232.8, 116.4, 58.2])   # the lesson says 233 px at 1 m and 58 px at 4 m for 0.5 m (four figures)
        self.assertEqual([e["z_m"] for e in a["examples"]], [1, 2, 4])

    def test_the_crossing_of_the_two_errors_is_the_lessons_formula_for_a_width(self):
        a = self.view({"object_m": {"block": 0.5}})
        (c,) = a["crossing"]
        self.assertEqual((c["label"], c["object_m"], c["object_label"]), ("derived", 0.5, "assumed"))
        self.assertAlmostEqual(c["z_m"], 2.0 / 100 * F * 0.5 / 2, places=9)   # maker_pct (as a fraction) * f * S / dw
        self.assertAlmostEqual(c["z_m"], 2.328, places=3)

    def test_a_unit_of_another_sensor_is_unavailable_with_a_reason_and_an_unknown_unit_is_404(self):
        a = self.view(unit="LIDAR-1")
        self.assertFalse(a["available"])
        self.assertIn("detections", a["why"])
        self.assertEqual(self.call("/units/NOPE/detections-view")[0], 404)


class Boxes(Detections):
    def test_the_expected_width_is_the_lessons_f_times_the_width_over_the_depth_beside_the_drawn_one(self):
        a = self.view({"width": 640, "object_m": {"block": 0.5}, "boxes": [BOX]})
        (b,) = a["boxes"]
        exp = F * 0.5 / 2.0
        self.assertAlmostEqual(b["expected"]["width_px"], exp, places=9)
        self.assertEqual((b["width_px"], b["expected"]["label"], b["expected"]["object_m"], b["expected"]["object_label"]), (140, "derived", 0.5, "assumed"))
        self.assertAlmostEqual(b["expected"]["ratio"], 140 / exp, places=9)
        self.assertEqual((a["image"]["width_px"], a["image"]["label"]), (640, "measured"))

    def test_a_class_with_no_width_or_a_box_with_no_distance_has_no_expected_width_and_says_why(self):
        a = self.view({"width": 640, "object_m": {"block": 0.5}, "boxes": [{**BOX, "label": "cup"}, {**BOX, "distance_m": None}]})
        cup, far = a["boxes"]
        self.assertEqual((cup["expected"]["state"], far["expected"]["state"]), ("no_width", "no_depth"))
        self.assertIn("width", cup["expected"]["why"])
        self.assertIn("distance", far["expected"]["why"])

    def test_two_readings_of_the_distance_each_with_its_error_and_the_makers_two_percent_only_below_four_metres(self):
        a = self.view({"width": 640, "object_m": {"block": 0.5}, "boxes": [BOX, {**BOX, "distance_m": 5.0}]})
        near, far = a["boxes"]
        z_size = F * 0.5 / 140
        self.assertAlmostEqual(near["by_size"]["z_m"], z_size, places=9)
        self.assertAlmostEqual(near["by_size"]["error_mm"], z_size ** 2 * 2 / (F * 0.5) * 1000, places=6)   # Z^2 * dw / (f * S), the lesson's own, in mm
        self.assertEqual((near["by_size"]["label"], near["by_depth"]["label"]), ("derived", "source"))
        self.assertAlmostEqual(near["by_depth"]["z_m"], 2.0)
        self.assertAlmostEqual(near["by_depth"]["error_mm"], 40.0, places=9)   # 2 % of 2 m
        self.assertEqual((far["by_depth"]["state"], far["by_depth"]["z_m"]), ("beyond_claim", 5.0))   # the maker's claim stops at 4 m
        self.assertIn("4", far["by_depth"]["why"])

    def test_a_focal_length_the_device_declared_is_used_and_marked_measured(self):
        a = self.view({"width": 640, "fx": 500.0, "object_m": {"block": 0.5}, "boxes": [BOX]})
        self.assertEqual((a["f"]["px"], a["f"]["label"]), (500.0, "measured"))
        self.assertAlmostEqual(a["boxes"][0]["expected"]["width_px"], 500.0 * 0.5 / 2.0, places=9)

    def test_the_boxes_width_in_the_model_picture_uses_the_pictures_own_size_or_the_lessons_assumed_one(self):
        a = self.view({"width": 640, "model_px": [512, 384], "boxes": [BOX]})
        self.assertEqual((a["model"]["scale"], a["model"]["label"], a["boxes"][0]["model_width_px"]), (0.8, "measured", 112.0))
        b = self.view({"width": 640, "boxes": [BOX]})
        self.assertEqual((b["model"]["scale"], b["model"]["label"], b["boxes"][0]["model_width_px"]), (0.8, "assumed", 112.0))   # the lesson's Wm 512 over W 640

    def test_the_view_says_the_scale_and_f_assume_a_full_field_4_3_picture_and_a_square_input_crops_or_stretches(self):
        a = self.view({"width": 640, "model_px": [512, 384], "boxes": [BOX]})
        self.assertEqual(a["model"]["shape"]["state"], "4_3")
        self.assertIn("if the colour stream is the camera's full 4:3 field", a["model"]["shape"]["why"])
        self.assertIn("rests on the model's aspect alone", a["model"]["shape"]["why"])   # no height was given for the colour stream
        self.assertIn("a 4:3 shape", self.view({"width": 640, "height": 480, "model_px": [512, 384], "boxes": [BOX]})["model"]["shape"]["why"])
        self.assertIn("not 4:3", self.view({"width": 640, "height": 640, "model_px": [512, 384], "boxes": [BOX]})["model"]["shape"]["why"])
        self.assertIn("full-field 4:3 colour image only", self.view({"width": 640})["f"]["why"])
        sq = self.view({"width": 640, "model_px": [512, 512], "boxes": [BOX]})
        self.assertEqual(sq["model"]["shape"]["state"], "not_4_3")
        self.assertIn("crop the view", sq["model"]["shape"]["why"])
        self.assertIn("stretch it", sq["model"]["shape"]["why"])

    def test_the_curve_is_the_expected_width_against_depth_for_each_width_entered(self):
        a = self.view({"width": 640, "object_m": {"block": 0.5, "disc": 0.2}})
        self.assertEqual([c["object_m"] for c in a["curves"]], [0.2, 0.5])
        c = next(c for c in a["curves"] if c["object_m"] == 0.5)
        self.assertEqual((c["label"], c["classes"]), ("derived", ["block"]))
        for z, w in c["points"]:
            self.assertAlmostEqual(w, F * 0.5 / z, places=9)
        self.assertEqual((c["points"][0][0], c["points"][-1][0]), (0.5, 6.0))


class Confidence(Detections):
    def test_the_margin_is_the_confidence_minus_the_threshold_and_a_box_close_to_it_is_flagged(self):
        a = self.view({"width": 640, "threshold": 0.5, "boxes": [BOX, {**BOX, "confidence": 0.55}, {**BOX, "confidence": 0.5}]})
        self.assertEqual((a["threshold"]["value"], a["threshold"]["state"], a["threshold"]["label"]), (0.5, "given", "measured"))
        m = [b["margin"] for b in a["boxes"]]
        self.assertEqual([round(x["value"], 2) for x in m], [0.4, 0.05, 0.0])
        self.assertEqual([x["near"] for x in m], [False, True, True])
        self.assertEqual(m[0]["label"], "derived")
        self.assertEqual(a["near_margin"], {"value": 0.1, "label": "assumed", "why": a["near_margin"]["why"]})

    def test_without_a_threshold_a_box_has_no_margin(self):
        a = self.view({"width": 640, "boxes": [BOX]})
        self.assertEqual((a["threshold"]["state"], a["boxes"][0]["margin"]["state"]), ("not_given", "not_given"))

    def test_flicker_counts_a_class_appearing_and_vanishing_between_messages_over_the_window(self):
        def frame(t, *labels):
            return [t, [{"label": l, "confidence": 0.6} for l in labels]]
        history = [frame(0.0, "block"), frame(0.1, "block"), frame(0.2), frame(0.3, "block"), frame(0.4, "block", "disc"), frame(0.5, "block"), frame(0.6, "block")]
        a = self.view({"width": 640, "history": history})
        f = a["flicker"]
        self.assertEqual((f["state"], f["label"], f["frames"]), ("measured", "derived", 7))
        self.assertAlmostEqual(f["window_s"], 0.6)
        self.assertEqual(f["classes"]["block"], {"appeared": 1, "vanished": 1, "frames_with": 6})
        self.assertEqual(f["classes"]["disc"], {"appeared": 1, "vanished": 1, "frames_with": 1})
        self.assertEqual(f["total"], {"appeared": 2, "vanished": 2})

    def test_too_few_messages_are_not_measured(self):
        a = self.view({"width": 640, "history": [[0.0, []]]})
        self.assertEqual(a["flicker"]["state"], "not_measured")


class Refused(Detections):
    def test_a_request_that_is_not_the_shape_is_a_400_that_names_what_is_wrong(self):
        for body, word in (({"width": 0}, "width"), ({"width": 1.5}, "width"), ({"width": "x"}, "width"), ({"fx": -1}, "fx"), ({"threshold": 1.5}, "threshold"),
                           ({"object_m": {"block": -1}}, "object_m"), ({"object_m": [1]}, "object_m"), ({"boxes": "x"}, "boxes"), ({"boxes": [{"label": "a"}]}, "boxes"),
                           ({"boxes": [{**BOX, "x1": 50}]}, "boxes"), ({"boxes": [BOX] * 201}, "boxes"), ({"history": [[0.0]]}, "history"), ({"history": [[0.0, [{"label": 1}]]]}, "history"),
                           ({"history": [[1.0, []], [0.5, []]]}, "history"), ({"model_px": [0, 5]}, "model_px"), ({"dw_px": 0}, "dw_px"), ({"nothing": 1}, "nothing"), ([1], "body")):
            s, a = self.call("/units/OAK-1/detections-view", body)
            self.assertEqual(s, 400, (body, a))
            self.assertIn(word, a["error"]["message"], body)


if __name__ == "__main__":
    unittest.main()
