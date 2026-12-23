"""RFC-0049 step L-12 (detections): the OAK-D Lite's page carries the on-camera detection facts the lesson needs, each quoted from Luxonis' own pages; the
`detections` lesson recomputes the box geometry, the two ways to a distance and the confidence threshold's trade-off. Standard library only."""
import json
import math
import unittest
from pathlib import Path

from outpost_workshop import lesson as L, sensorpage as sp
from test_lesson_api import Served

REPO = Path(__file__).resolve().parents[3]
SENSORS, LESSONS = REPO / "sensors", REPO / "lessons"
OAK = "https://docs.luxonis.com/hardware/products/OAK-D%20Lite"
DOCS = "https://docs.luxonis.com/software-v3/depthai/depthai-components"
ZOO = "https://models.luxonis.com/luxonis/yolov6-nano/aim_RFFiRGVUcFAVE894kxRbRm"

# key -> (value, unit, source, a string the quote must hold, a string the locator must hold)
FACTS = {
    "rvc2_tops_total": (4, "TOPS", OAK, "4 TOPS of processing power (1.4 TOPS for AI)", "RVC2 inside"),
    "rvc2_tops_ai": (1.4, "TOPS", OAK, "4 TOPS of processing power (1.4 TOPS for AI)", "RVC2 inside"),
    "colour_vfov_deg": (54, "deg", OAK, "IMX214 Type Color DFOV / HFOV / VFOV 81° / 69° / 54°", "Sensor 2"),
    "detection_model_classes": (80, "1", ZOO, "It is capable of detecting objects of 80 classes.", "Model Description"),
    "detection_confidence_range": ([0, 1], "1", f"{DOCS}/messages/img_detections/", "Score of the detection, from 0 to 1.", "What ImgDetections stores"),
    "detection_threshold_rule": ("greater than", None, f"{DOCS}/nodes/detection_network/",
                                 "Detection confidence must be greater than specified threshold to be added to the list", "setConfidenceThreshold"),
    "detection_depth_method": ("median", None, f"{DOCS}/nodes/spatial_detection_network/",
                               "combined with the selected method (Median by default) to get the final depth value", "Configuring Spatial Detection"),
}

H, W, WM, S = 480, 640, 512, 0.5
HFOV, PCT = 69, 0.02
F = W / (2 * math.tan(math.radians(HFOV) / 2))


class DetectionFacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((SENSORS / "oak" / "sensor.json").read_text())

    def test_the_page_still_validates(self):
        sp.validate_sensor(self.raw)

    def test_each_new_fact_is_luxonis_own_words_with_its_place_and_date(self):
        for key, (value, unit, source, quote, place) in FACTS.items():
            with self.subTest(key):
                f = self.raw["facts"][key]
                self.assertEqual((f["value"], f["unit"], f["source"], f["official"], f["read_at"]), (value, unit, source, True, "2026-12-22"))
                self.assertIn(quote, f["quote"])
                self.assertIn(place, f["locator"])
                self.assertNotIn("term", f, "a fact with no term cannot be called unreported by Promote")

    def test_every_source_of_a_new_fact_is_a_document_of_the_page(self):
        urls = {d["url"] for d in self.raw["documents"]}
        for key, spec in FACTS.items():
            self.assertIn(spec[2], urls, key)

    def test_the_old_facts_are_untouched(self):
        self.assertEqual(self.raw["facts"]["colour_hfov_deg"]["value"], HFOV)
        self.assertEqual(self.raw["facts"]["depth_error_below_4m_pct"]["value"], 2)


class Detections(Served):
    @classmethod
    def setUpClass(cls):
        cls.lesson = L.load_lesson(LESSONS / "detections")

    def body(self):
        status, body = self.j("/api/v1/lessons/detections")
        self.assertEqual((status, body.get("sensor")), (200, "oak"), body)
        return body

    def test_it_covers_the_oak_in_three_levels_and_is_in_the_learn_order(self):
        self.assertEqual(self.lesson["sensors"], ["oak"])
        self.assertEqual([lv["id"] for lv in self.lesson["levels"]], ["basics", "geometry", "uncertainty"])
        self.assertIn("detections", json.loads((LESSONS / "order.json").read_text())["order"])
        self.assertIn("detections", [x["id"] for x in self.j("/api/v1/lessons")[1]["lessons"]])

    def test_it_lints_clean_and_credits_every_input_and_its_text(self):
        self.assertEqual([str(p) for p in L.lint(LESSONS, SENSORS, REPO / "robots") if p.lesson == "detections"], [])
        srcs = self.lesson["sources"]
        self.assertEqual({s["input"] for s in srcs if "input" in s}, set(self.lesson["inputs"]))
        text = " ".join(s["text"] for s in srcs if "text" in s)
        for url in (OAK, f"{DOCS}/nodes/detection_network/", f"{DOCS}/messages/img_detections/", f"{DOCS}/nodes/spatial_detection_network/", ZOO):
            self.assertIn(url, text)

    def test_it_holds_no_model_accuracy_figure_and_no_checksum(self):
        text = "".join((LESSONS / "detections" / lv["file"]).read_text() for lv in self.lesson["levels"])
        self.assertNotRegex(text, r"[0-9a-f]{64}")
        self.assertNotIn("mAP", json.dumps(self.lesson["inputs"]))

    def test_the_examples_recompute(self):
        self.assertGreaterEqual(len(self.lesson["examples"]), 1)

    def test_the_compute_share_is_the_makers_ai_tops_over_its_total(self):
        v = self.body()["values"]
        self.assertAlmostEqual(v["ai_share"]["value"], 1.4 / 4 * 100, places=9)
        self.assertEqual(v["tops"]["unit"], "TOPS")

    def test_the_focal_length_and_the_box_widths_follow_the_pinhole(self):
        v = self.body()["values"]
        self.assertAlmostEqual(v["f"]["value"], F, places=9)
        self.assertAlmostEqual(v["f"]["value"], 465.6, places=1)
        for name, z in (("w1", 1), ("w2", 2), ("w4", 4)):
            self.assertAlmostEqual(v[name]["value"], F * S / z, places=9, msg=name)
            self.assertEqual(v[name]["unit"], "px")
        self.assertAlmostEqual(v["w1"]["value"] / v["w2"]["value"], 2.0, places=9)
        self.assertAlmostEqual(v["w2"]["value"] / v["w4"]["value"], 2.0, places=9)
        self.assertAlmostEqual(v["frac4"]["value"], F * S / 4 / W * 100, places=9)

    def test_the_model_sees_the_frame_shrunk_to_its_input(self):
        v = self.body()["values"]
        self.assertAlmostEqual(v["scale"]["value"], WM / W)
        self.assertAlmostEqual(v["wm4"]["value"], F * S / 4 * WM / W, places=9)

    def test_a_box_of_a_known_object_gives_a_distance_from_its_size(self):
        v = self.body()["values"]
        self.assertAlmostEqual(v["Z_box"]["value"], F * S / 80, places=9)
        self.assertEqual(v["Z_box"]["unit"], "m")

    def test_the_depth_bound_is_the_makers_percentage_of_the_distance(self):
        v = self.body()["values"]
        self.assertAlmostEqual(v["err2"]["value"], PCT * 2000, places=9)
        self.assertEqual(v["err2"]["unit"], "mm")

    def test_the_size_based_error_grows_with_the_square_of_the_distance_and_crosses_the_depth_bound(self):
        v = self.body()["values"]
        for name, z in (("dzb1", 1), ("dzb2", 2), ("dzb4", 4)):
            self.assertAlmostEqual(v[name]["value"], z * z * 2 / (F * S) * 1000, places=6, msg=name)
        self.assertAlmostEqual(v["dzb2"]["value"] / v["dzb1"]["value"], 4.0, places=9)
        cross = PCT * F * S / 2
        self.assertAlmostEqual(v["cross"]["value"], cross, places=9)
        self.assertAlmostEqual(v["cross"]["value"], 2.33, places=2)
        self.assertLess(v["cross"]["value"], 4, "the maker's 2 % holds only below 4 m: the crossing must lie inside it")
        self.assertAlmostEqual(cross * cross * 2 / (F * S), PCT * cross, places=9)  # at the crossing the two errors are equal

    def test_the_threshold_keeps_a_box_by_its_margin(self):
        v = self.body()["values"]
        for name, c, t in (("ma1", 0.87, 0.3), ("ma2", 0.87, 0.5), ("ma3", 0.87, 0.7), ("mb1", 0.55, 0.3), ("mb2", 0.55, 0.5), ("mb3", 0.55, 0.7)):
            self.assertAlmostEqual(v[name]["value"], c - t, places=9, msg=name)
        self.assertGreater(v["mb2"]["value"], 0)
        self.assertLess(v["mb3"]["value"], 0)
        self.assertGreater(v["ma3"]["value"], 0)

    def test_a_calibrated_score_would_mean_this_many_right_and_wrong(self):
        v = self.body()["values"]
        self.assertAlmostEqual(v["right_if"]["value"], 55)
        self.assertAlmostEqual(v["wrong_if"]["value"], 45)

    def test_the_inputs_resolve_to_the_pages_facts_with_their_sources(self):
        v = self.body()["values"]
        for name, key in (("tops", "rvc2_tops_total"), ("tops_ai", "rvc2_tops_ai"), ("classes", "detection_model_classes"), ("hfov", "colour_hfov_deg"),
                          ("maker_pct", "depth_error_below_4m_pct")):
            ev = v[name]["evidence"]
            self.assertEqual((v[name]["label"], ev["kind"], ev["sensor"], ev["key"]), ("nominal", "fact", "oak", key), name)
            self.assertTrue(ev["quote"] and ev["source"] and ev["read_at"], name)
        self.assertIn(ZOO, v["classes"]["evidence"]["source"])
        for name in ("W", "Wm", "S", "Z1", "dw", "c_a", "c_b", "t2", "n", "w_read"):
            self.assertEqual((v[name]["label"], v[name]["evidence"]["kind"]), ("assumed", "assumed"), name)
            self.assertTrue(v[name]["evidence"]["why"], name)
        self.assertIn("Luxonis", v["t2"]["evidence"]["why"])

    def test_every_level_renders_with_no_slot_left_and_the_sources_listed(self):
        body = self.body()
        self.assertEqual([lv["id"] for lv in body["levels"]], ["basics", "geometry", "uncertainty"])
        for lv in body["levels"]:
            self.assertNotIn("{{", lv["markdown"], lv["id"])
            self.assertIn("Luxonis", lv["markdown"], lv["id"])
        srcs = body["sources"]
        self.assertEqual({s["name"] for s in srcs if s["kind"] == "input"}, set(self.lesson["inputs"]))
        self.assertIn("80 classes", json.dumps([s for s in srcs if s.get("name") == "classes"]))
        self.assertTrue([s for s in srcs if s["kind"] == "text"])

    def test_the_oak_page_lists_the_lesson_after_stereo_depth(self):
        body = self.j("/api/v1/sensors/oak")[1]
        ids = [x["id"] for x in body["lessons"]]
        self.assertEqual(ids[0], "stereo-depth")
        self.assertIn("detections", ids)
        x = body["lessons"][ids.index("detections")]
        self.assertEqual([lv["id"] for lv in x["levels"]], ["basics", "geometry", "uncertainty"])

    def test_no_other_sensor_page_lists_it(self):
        for sid in ("d435", "lidar", "tof", "ev3-us", "iphone15pro"):
            self.assertNotIn("detections", [x["id"] for x in self.j(f"/api/v1/sensors/{sid}")[1]["lessons"]], sid)

    def test_the_vertical_field_a_4_to_3_image_implies_is_stated_and_not_judged(self):
        checks = [c for c in self.j("/api/v1/sensors/oak")[1]["checks"] if c["lesson"] == "detections"]
        (c,) = checks
        self.assertEqual((c["fact"], c["verdict"], c["unit"]), ("colour_vfov_deg", "implies", "deg"))
        self.assertAlmostEqual(c["computed"], 2 * math.degrees(math.atan(math.tan(math.radians(HFOV) / 2) * H / W)), places=9)
        self.assertAlmostEqual(c["computed"], 54.5, places=1)
        self.assertEqual(c["fact_value"], 54)

    def test_the_focal_length_holds_for_a_full_field_4_3_image_and_a_square_input_would_crop_to_a_narrower_field(self):
        body = self.j("/api/v1/lessons/detections")[1]
        v = body["values"]
        self.assertAlmostEqual(v["hfov_crop"]["value"], 2 * math.degrees(math.atan(480 / (2 * v["f"]["value"]))), places=9)
        self.assertLess(v["hfov_crop"]["value"], HFOV)
        self.assertAlmostEqual(v["hfov_crop"]["value"], 54.5, places=1)
        self.assertEqual((v["Wm"]["value"] / v["Hm"]["value"], v["W"]["value"] / v["H"]["value"]), (4 / 3, 4 / 3))
        text = " ".join(" ".join(lv["markdown"].split()) for lv in body["levels"])
        self.assertIn("holds only for a full-field 4:3 image", text)
        self.assertIn("crop the middle of it", text)
        self.assertIn("stretch the whole view", text)
        self.assertNotIn("so that no crop is needed", text)
        self.assertIn("Farther, up to", text)
        self.assertIn("beyond it the maker states no depth error", text)

    def test_the_lesson_has_no_comparison_because_the_comparison_is_stereo_shaped(self):
        status, body = self.j("/api/v1/lessons/detections/compare")
        self.assertEqual((status, body["error"]["code"]), (404, "no_comparison"))

    def test_a_page_that_lost_the_class_count_is_refused_with_the_reason(self):
        self.edit_page("oak", lambda d: d["facts"].pop("detection_model_classes"))
        status, body = self.j("/api/v1/lessons/detections")
        self.assertEqual((status, body["error"]["code"]), (422, "lesson_unresolved"))
        self.assertIn("detection_model_classes", body["error"]["message"])

    def test_a_sensor_the_lesson_does_not_cover_is_refused(self):
        status, body = self.j("/api/v1/lessons/detections?sensor=lidar")
        self.assertEqual((status, body["error"]["code"]), (400, "bad_request"))


if __name__ == "__main__":
    unittest.main()
