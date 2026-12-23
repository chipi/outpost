"""RFC-0049 (the camera-image lesson): how a camera forms an image, for the OAK-D Lite's and the D435f's colour cameras and the iPhone 15 Pro's main camera.
The lesson lints with its examples, follows the other lessons in the Learn list, renders for each sensor with its own numbers and its sources, and the two
field-of-view checks state what the maker's figures agree with."""
import json
import math
import unittest
from pathlib import Path

from outpost_workshop import lesson as L
from test_lesson_api import Served

REPO = Path(__file__).resolve().parents[3]
SENSORS, LESSONS = REPO / "sensors", REPO / "lessons"
ID = "camera-image"
APPLE = "https://support.apple.com/en-us/111829"
OAK_DS = "https://github.com/luxonis/oak-hardware/blob/master/DM9095_OAK-D-LITE_DepthAI_USB3C/Datasheet/OAK-D-Lite_Datasheet.pdf"
D400 = "https://www.realsenseai.com/wp-content/uploads/2026/03/RealSense-D400-Series-Datasheet-Mar-2026.pdf"
FACTS = {"oak": dict(hfov=69, vfov=54, W=4208, H=3120, fps=60), "d435": dict(hfov=69, vfov=42, W=1920, H=1080, fps=30)}


def prose(body):
    """The levels' text before each Sources heading: the sources list credits all three makers on every sensor's render, the prose is the sensor's own."""
    return "".join(lv["markdown"].split("\n## Sources")[0] for lv in body["levels"])


def pinhole(sid):
    p = FACTS[sid]
    f = p["W"] / (2 * math.tan(math.radians(p["hfov"]) / 2))
    return p, f


class CameraLesson(Served):
    def lesson(self, sensor):
        status, body = self.j(f"/api/v1/lessons/{ID}?sensor={sensor}")
        self.assertEqual(status, 200, body)
        return body

    def test_the_real_lesson_lints_clean_with_its_examples_and_the_order_names_it(self):
        self.assertEqual(L.lint(LESSONS, SENSORS), [])
        order = json.loads((LESSONS / "order.json").read_text())["order"]
        self.assertIn(ID, order)
        self.assertEqual(order[:4], ["stereo-depth", "scanning-lidar", "echo-ranging", "tof-zones"])

    def test_it_is_in_the_learn_list_with_three_sensors_and_three_levels(self):
        (x,) = [x for x in self.j("/api/v1/lessons")[1]["lessons"] if x["id"] == ID]
        self.assertEqual([s["id"] for s in x["sensors"]], ["oak", "d435", "iphone15pro"])
        self.assertEqual([lv["id"] for lv in x["levels"]], ["basics", "geometry", "uncertainty"])

    def test_the_oak_and_the_d435f_render_with_their_own_numbers_and_every_number_is_the_formulas(self):
        for sid in ("oak", "d435"):
            with self.subTest(sid):
                v = self.lesson(sid)["values"]
                p, f = pinhole(sid)
                half = math.tan(math.radians(p["hfov"]) / 2)
                self.assertAlmostEqual(v["f"]["value"], f, places=6)
                self.assertEqual(v["f"]["unit"], "px")
                for n, d in ((1, 1), (2, 2), (4, 4)):
                    self.assertAlmostEqual(v[f"foot{n}"]["value"], d / f * 1000, places=6)
                    self.assertEqual(v[f"foot{n}"]["unit"], "mm")
                    self.assertAlmostEqual(v[f"scene{n}"]["value"], 2 * d * half, places=6)
                self.assertAlmostEqual(v["size1"]["value"], f * 0.1 / 1, places=6)
                self.assertAlmostEqual(v["size4"]["value"], f * 0.1 / 4, places=6)
                self.assertAlmostEqual(v["blur1"]["value"], 0.5 * 0.010 * f / 1, places=6)
                self.assertAlmostEqual(v["blur4"]["value"], 0.5 * 0.010 * f / 4, places=6)
                self.assertAlmostEqual(v["frame_t"]["value"], 1000 / p["fps"], places=6)
                self.assertEqual(v["frame_t"]["unit"], "ms")
                self.assertAlmostEqual(v["skew2"]["value"], 0.5 * (1 / p["fps"]) * f / 2, places=6)
                self.assertAlmostEqual(v["res1"]["value"], 2 / f * 1000, places=6)
                self.assertAlmostEqual(v["res4"]["value"], 2 * 4 / f * 1000, places=6)
                self.assertAlmostEqual(v["vfov_calc"]["value"], 2 * math.degrees(math.atan(half * p["H"] / p["W"])), places=6)
                for name in ("W_p", "H_p", "f_p", "hfov_p", "foot1_p"):
                    self.assertNotIn(name, v)

    def test_a_pixels_footprint_is_in_proportion_to_the_distance_and_the_oaks_is_finer_than_the_d435fs(self):
        o, d = self.lesson("oak")["values"], self.lesson("d435")["values"]
        for v in (o, d):
            self.assertAlmostEqual(v["foot4"]["value"] / v["foot1"]["value"], 4, places=9)
            self.assertAlmostEqual(v["foot2"]["value"] / v["foot1"]["value"], 2, places=9)
        self.assertAlmostEqual(d["foot1"]["value"] / o["foot1"]["value"], 4208 / 1920, places=9)

    def test_the_iphone_renders_with_apples_two_numbers_and_the_assumptions_it_needs_and_no_shutter_figure(self):
        body = self.lesson("iphone15pro")
        v = body["values"]
        w = math.sqrt(48e6 * 4 / 3)
        frame = 43.27 * (4 / 3) / math.sqrt(1 + (4 / 3) ** 2)   # the 4:3 frame whose diagonal is the 35 mm film frame's 43.27 mm
        hf = 2 * math.degrees(math.atan(frame / (2 * 24)))
        f = w * 24 / frame
        self.assertAlmostEqual(hf, 71.6, places=1)
        self.assertAlmostEqual(f, 5547, delta=1)
        self.assertAlmostEqual(v["W_p"]["value"], 8000, places=6)
        self.assertAlmostEqual(v["H_p"]["value"], 6000, places=6)
        self.assertAlmostEqual(v["hfov_p"]["value"], hf, places=6)
        self.assertAlmostEqual(v["f_p"]["value"], f, places=6)
        self.assertAlmostEqual(v["foot2_p"]["value"], 2 / f * 1000, places=6)
        self.assertAlmostEqual(v["blur1_p"]["value"], 0.5 * 0.010 * f, places=6)
        self.assertAlmostEqual(v["res4_p"]["value"], 8 / f * 1000, places=6)
        for name, label in (("focal", "nominal"), ("pixels", "nominal"), ("shape", "assumed"), ("diag", "assumed")):
            self.assertEqual(v[name]["label"], label, name)
        self.assertIn("equivalent", v["diag"]["evidence"]["why"])
        self.assertAlmostEqual(v["frame"]["value"], frame, places=9)
        md = " ".join(" ".join(lv["markdown"].split()) for lv in body["levels"])
        self.assertIn("the usual convention is by the diagonal", md)
        self.assertIn("4:3", v["shape"]["evidence"]["why"])
        for name in ("f", "hfov", "W", "fps", "frame_t", "skew2", "vfov_calc"):
            self.assertNotIn(name, v)
        text = "".join(lv["markdown"] for lv in body["levels"])
        self.assertNotIn("{{", text)
        self.assertIn("does not publish", text)
        self.assertNotIn("IMX214", prose(body))

    def test_the_inputs_resolve_to_the_pages_facts_with_their_sources_quotes_and_places(self):
        for sid, source, keys in (("oak", OAK_DS, {"W": "colour_width_px", "H": "colour_height_px", "fps": "colour_fps_at_max_res"}),
                                  ("d435", D400, {"hfov": "colour_hfov_deg", "vfov": "colour_vfov_deg", "W": "colour_width_px", "fps": "colour_fps_at_max_res"})):
            v = self.lesson(sid)["values"]
            for name, key in keys.items():
                ev = v[name]["evidence"]
                self.assertEqual((v[name]["label"], ev["kind"], ev["sensor"], ev["key"], ev["source"]), ("nominal", "fact", sid, key, source), (sid, name))
                self.assertTrue(ev["quote"] and ev["locator"] and ev["read_at"], (sid, name))
        phone = self.lesson("iphone15pro")["values"]
        for name, key in (("focal", "main_camera_focal_length_mm"), ("pixels", "main_camera_pixels")):
            ev = phone[name]["evidence"]
            self.assertEqual((ev["key"], ev["source"]), (key, APPLE))
            self.assertIn("24 mm", ev["quote"])
        self.assertEqual(self.lesson("oak")["values"]["hfov"]["evidence"]["key"], "colour_hfov_deg")

    def test_the_sources_credit_each_input_each_sensor_uses_and_the_makers_words_with_url_title_place_and_date(self):
        oak, d435, phone = self.lesson("oak"), self.lesson("d435"), self.lesson("iphone15pro")
        named = lambda b: {s["name"] for s in b["sources"] if s["kind"] == "input"}  # noqa: E731
        self.assertTrue({"hfov", "vfov", "W", "H", "fps", "one", "d1", "speed", "exposure", "across"} <= named(oak))
        self.assertTrue({"focal", "pixels", "shape", "diag", "one", "d1"} <= named(phone))
        self.assertFalse({"hfov", "W", "fps"} & named(phone))
        self.assertFalse({"focal", "pixels", "diag"} & named(oak))
        self.assertNotIn("focal", named(d435))
        texts = " ".join(s["text"] for s in oak["sources"] if s["kind"] == "text")
        for words in (OAK_DS, "OAK-D Lite (default USB boot)", "1x center 4-lane MIPI connects IMX214 13.1 MP color rolling shutter camera",
                      "2x 1-lane MIPI connects OV7251 0.31MP global shutter cameras with no IR filter", "Active pixels 4208x3120 @60fps", "section 5.1", "read 2026-12-22",
                      "https://docs.luxonis.com/hardware/products/OAK-D%20Lite", "IMX214 Type Color DFOV / HFOV / VFOV 81° / 69° / 54°",
                      D400, "Table 3-49", "Color Camera FOV H:69 /V:42 /D:77", "Table 4-2", "1920 x 1080 6, 15, 30", "Table 3-18", "Shutter Type Rolling Shutter",
                      APPLE, "48MP Main: 24 mm, ƒ/1.78 aperture"):
            self.assertIn(words, texts, words)
        for body in (oak, d435, phone):
            self.assertTrue(any(s["kind"] == "text" for s in body["sources"]))
            self.assertIn("Sources", "".join(lv["markdown"] for lv in body["levels"]))
            self.assertNotIn("{{", "".join(lv["markdown"] for lv in body["levels"]))

    def test_the_prose_says_what_the_makers_say_and_stops_where_they_stop(self):
        oak = prose(self.lesson("oak"))
        d435 = prose(self.lesson("d435"))
        phone = prose(self.lesson("iphone15pro"))
        self.assertIn("rolling", oak)
        self.assertIn("global", oak)
        self.assertIn("Table 3-18", d435)
        self.assertIn("does not state", d435)
        self.assertIn("does not publish", phone)
        self.assertNotIn("Table 3-18", oak)
        self.assertNotIn("OV2740", phone)

    def test_the_two_checks_state_that_the_vertical_field_of_view_follows_from_the_horizontal_and_the_image_shape(self):
        for sid, want in (("oak", 54), ("d435", 42)):
            (c,) = self.lesson(sid)["checks"]
            p, _ = pinhole(sid)
            got = 2 * math.degrees(math.atan(math.tan(math.radians(p["hfov"]) / 2) * p["H"] / p["W"]))
            self.assertEqual((c["fact"], c["verdict"], c["rule"], c["unit"], c["fact_value"]), ("colour_vfov_deg", "agrees", "fact_precision", "deg", want), sid)
            self.assertAlmostEqual(c["computed"], got, places=6)
        self.assertEqual(self.lesson("iphone15pro")["checks"], [])

    def test_a_vertical_field_of_view_the_picture_shape_does_not_give_disagrees(self):
        self.edit_page("oak", lambda d: d["facts"]["colour_vfov_deg"].update(value=60))
        (c,) = self.lesson("oak")["checks"]
        self.assertEqual(c["verdict"], "disagrees")

    def test_each_sensors_page_lists_the_lesson(self):
        for sid in ("oak", "d435", "iphone15pro"):
            ids = [x["id"] for x in self.j(f"/api/v1/sensors/{sid}")[1]["lessons"]]
            self.assertIn(ID, ids, sid)
        self.assertEqual([c["lesson"] for c in self.j("/api/v1/sensors/oak")[1]["checks"] if c["lesson"] == ID], [ID])
        self.assertEqual([c["lesson"] for c in self.j("/api/v1/sensors/iphone15pro")[1]["checks"]], [])

    def test_a_sensor_the_lesson_does_not_cover_is_refused(self):
        status, body = self.j(f"/api/v1/lessons/{ID}?sensor=lidar")
        self.assertNotEqual(status, 200, body)

    def test_the_lesson_has_no_comparison_because_the_comparison_is_stereo_shaped(self):
        status, body = self.j(f"/api/v1/lessons/{ID}/compare")
        self.assertEqual((status, body["error"]["code"]), (404, "no_comparison"))

    def test_a_camera_whose_page_lost_its_width_is_refused_with_the_reason(self):
        self.edit_page("d435", lambda d: d["facts"].pop("colour_width_px"))
        status, body = self.j(f"/api/v1/lessons/{ID}?sensor=d435")
        self.assertEqual((status, body["error"]["code"]), (422, "lesson_unresolved"))
        self.assertIn("colour_width_px", body["error"]["message"])


if __name__ == "__main__":
    unittest.main()
