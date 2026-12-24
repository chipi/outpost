"""RFC-0049 step L-9 (light and colour): the EV3 colour sensor's page and the NXT light sensor's page carry the facts the lesson needs, each quoted from LEGO's own documents;
the NXT colour sensor's page carries only what LEGO's product page says; the `light-and-colour` lesson over the three."""
import json
import math
import shutil
import unittest
from pathlib import Path

from outpost_workshop import lesson as L, sensorpage as sp
from test_lesson_api import Served

REPO = Path(__file__).resolve().parents[3]
SENSORS, LESSONS = REPO / "sensors", REPO / "lessons"
HDK = "https://le-www-live-s.legocdn.com/sc/media/files/ev3-developer-kit/lego-mindstorms-ev3-hardware-developer-kit-07df94a42c1aacf8f7430deeb35e6c11.zip"
USE = "https://ev3-help-online.api.education.lego.com/Retail/en-us/UsingSensors_Color.html"
BLK = "https://ev3-help-online.api.education.lego.com/Retail/en-us/ColorSensor.html"
RAW = "https://ev3-help-online.api.education.lego.com/Retail/en-us/RawSensorValue.html"
NXH = "https://web.archive.org/web/20140109101751/http://cache.lego.com/r/www/r/mindstorms/-/media/Franchises/Mindstorms/Retail/Downloads/NXT/ts.20131014T002144.HDK_Download1.zip"
LID = "light-and-colour"
THREE = ("ev3-col", "nxt-col", "nxt-light")

# key -> (value, unit, source, a string the quote must hold, a string the locator must hold)
EV3_FACTS = {
    "optimal_distance_min_modules": (0.5, "1", HDK, "The optimal reading distance is between 0.5 and 1.5 LEGO module distance.", "page 24 of 31"),
    "optimal_distance_max_modules": (1.5, "1", HDK, "The optimal reading distance is between 0.5 and 1.5 LEGO module distance.", "page 24 of 31"),
    "peak_sensitivity_nm": (900, "nm", HDK, "most sensitive around 900 nm", "page 24 of 31"),
    "angular_diagram": (True, None, HDK, "color sensor angular displacement and relative sensitivity", "page 24 of 31"),
    "reflected_mode_led": ("red", None, HDK, "turns on the red led and measures the reflected light intensity", "page 24 of 31"),
    "ambient_mode_led": ("blue", None, HDK, "turns on the blue led in this mode", "page 24 of 31"),
    "backlight_cancel_rate_hz": (1000, "Hz", HDK, "This is continuously done 1000 times/sec in order to enable 1000 sample/sec.", "page 24 of 31"),
    "colour_mode_reads": (["red", "green", "blue", "backlight"], None, HDK, "reads the individual reflected light intensity for red, green, blue and the backlight", "page 25 of 31"),
    "colours_distinguished": (7, "1", HDK, "determine between 7 different colors and whether no object is observable", "page 25 of 31"),
    "reflected_light_max": (100, "1", HDK, "100 equals full light reflection", "page 24 of 31"),
    "reflected_includes_room_light": (True, None, USE, "This includes the reflection of the red LED, plus any lights in the room.", "Reflected Light Intensity Mode"),
    "reflected_close_to_surface": (True, None, USE, "close to (but not touching) the surface being measured, to reduce the effect of outside light sources", "Reflected Light Intensity Mode"),
    "darker_reflects_less": (True, None, USE, "darker shades of color will reflect less of the red light back to the sensor", "Reflected Light Intensity Mode"),
    "unlisted_colour_reads_as_similar": (True, None, USE, "may be detected as “No Color”, or it may be detected as a similar color", "Color Mode"),
    "calibration_minimum_reports_zero": (True, None, BLK, "report this light intensity as 0 or the value specified", "Calibrate - Minimum"),
    "calibration_maximum_reports_full": (True, None, BLK, "report this light intensity as 100 or the value specified", "Calibrate - Maximum"),
    "raw_value_max": (4095, "1", RAW, "a value in the range 0 to 4095", "Raw Sensor Value Block"),
}
NXT_LIGHT_FACTS = {
    "analog_sample_rate_hz": (333, "Hz", NXH, "The sampling rate used for all analog sensors is 333 Hz.", "page 6"),
    "analog_adc_bits": (10, "1", NXH, "connected to a 10-bit A/D converter", "page 6"),
    "analog_sample_interval_ms": (3, "ms", NXH, "These sensors are also sampled every 3 mS", "page 7"),
    "led_colour": ("red", None, NXH, "Red", "Appendix 3"),
    "receiver_part": ("SFH309-4", None, NXH, "SFH309-4", "Appendix 3"),
}


def raw(sid):
    return json.loads((SENSORS / sid / "sensor.json").read_text())


class LightFacts(unittest.TestCase):
    def check_facts(self, sid, table):
        page = raw(sid)
        sp.validate_sensor(page)
        for key, (value, unit, source, quote, place) in table.items():
            with self.subTest(sid=sid, key=key):
                f = page["facts"][key]
                self.assertEqual((f["value"], f["unit"]), (value, unit))
                self.assertEqual((f["source"], f["official"], f["read_at"]), (source, True, "2026-12-22"))
                self.assertIn(quote, f["quote"])
                self.assertIn(place, f["locator"])
                self.assertIn(source, [d["url"] for d in page["documents"]], "the fact's source is a document of the page")

    def test_the_ev3_colour_sensor_facts_are_legos_with_quote_and_place(self):
        self.check_facts("ev3-col", EV3_FACTS)

    def test_the_nxt_light_sensor_facts_are_legos_with_quote_and_place(self):
        self.check_facts("nxt-light", NXT_LIGHT_FACTS)

    def test_the_nxt_colour_sensor_page_holds_only_what_the_product_page_says(self):
        page = raw("nxt-col")
        sp.validate_sensor(page)
        self.assertEqual(list(page["facts"]), ["distinguishes_more_than_black_and_white"])

    def test_the_old_facts_are_kept(self):
        self.assertEqual(raw("ev3-col")["facts"]["sample_rate_hz"]["value"], 1000)
        self.assertEqual(raw("ev3-col")["facts"]["reflected_light_range"]["value"], [0, 100])


class LightLesson(Served):
    def setUp(self):
        super().setUp()
        for sid in THREE:
            shutil.copytree(SENSORS / sid, self.sensors / sid)

    def lesson(self, sensor):
        status, body = self.j(f"/api/v1/lessons/{LID}?sensor={sensor}")
        self.assertEqual(status, 200, body)
        return body

    def test_the_inverse_square_fall_states_its_assumption_and_the_near_field_window(self):
        t = " ".join(" ".join(lv["markdown"].split()) for lv in self.lesson("ev3-col")["levels"])
        self.assertIn("the detector's field of view is filled by the patch the lamp lights", t)
        self.assertIn("near-field window", t)
        self.assertIn("flat, or may peak", t)
        self.assertIn("shows the shape of the law and is not what a sensor does at those heights", t)
        self.assertIn("the spot may be smaller than the offset between the lamp and the detector", t)
        self.assertIn("a figure of the receiver and not of the lamp", t)

    def test_the_real_lesson_lints_clean_with_its_examples(self):
        self.assertEqual(L.lint(LESSONS, SENSORS), [])

    def test_it_is_in_the_learn_order_after_the_time_of_flight_lesson_with_three_levels_and_three_sensors(self):
        order = json.loads((LESSONS / "order.json").read_text())["order"]
        self.assertGreater(order.index(LID), order.index("tof-zones"))
        listed = {x["id"]: x for x in self.j("/api/v1/lessons")[1]["lessons"]}
        x = listed[LID]
        self.assertEqual([s["id"] for s in x["sensors"]], list(THREE))
        self.assertEqual([lv["id"] for lv in x["levels"]], ["basics", "geometry", "uncertainty"])

    def test_the_ev3_colour_sensor_renders_with_its_own_numbers_and_every_number_is_the_formulas(self):
        v = self.lesson("ev3-col")["values"]
        self.assertAlmostEqual(v["period"]["value"], 1.0, places=9)
        self.assertEqual(v["period"]["unit"], "ms")
        self.assertAlmostEqual(v["backlight_period"]["value"], 1.0, places=9)
        self.assertAlmostEqual(v["rec_min"]["value"], 0.5 * 8, places=9)
        self.assertAlmostEqual(v["rec_max"]["value"], 1.5 * 8, places=9)
        self.assertEqual(v["rec_max"]["unit"], "mm")
        self.assertEqual(v["raw_levels"]["value"], 4096)
        self.assertEqual(v["outcomes"]["value"], 8)
        for name in ("nperiod", "nrate", "nbits"):
            self.assertNotIn(name, v)

    def test_the_geometry_numbers_are_the_idealised_formulas_the_same_for_every_sensor(self):
        for sid in THREE:
            v = self.lesson(sid)["values"]
            self.assertAlmostEqual(v["h_ratio"]["value"], 3, places=9, msg=sid)
            self.assertAlmostEqual(v["drop"]["value"], 9, places=9, msg=sid)
            self.assertAlmostEqual(v["keep"]["value"], 100 / 9, places=9, msg=sid)
            self.assertEqual(v["keep"]["unit"], "%")
            self.assertAlmostEqual(v["spot1"]["value"], 2 * 4 * math.tan(math.radians(10)), places=9, msg=sid)
            self.assertAlmostEqual(v["spot2"]["value"], 2 * 12 * math.tan(math.radians(10)), places=9, msg=sid)
            self.assertAlmostEqual(v["tilt_keep"]["value"], 100 * math.cos(math.radians(30)), places=9, msg=sid)

    def test_the_calibration_example_is_the_same_for_every_sensor_and_a_stale_reference_is_wrong_by_the_ambient_light(self):
        for sid in THREE:
            v = self.lesson(sid)["values"]
            self.assertEqual(v["span"]["value"], 64, sid)
            self.assertAlmostEqual(v["cal"]["value"], 50, places=9, msg=sid)
            self.assertAlmostEqual(v["cal_stale"]["value"], (40 + 10 - 8) / 64 * 100, places=9, msg=sid)
            self.assertAlmostEqual(v["cal_err"]["value"], v["cal_stale"]["value"] - v["cal"]["value"], places=9, msg=sid)

    def test_a_calibration_in_the_same_light_cancels_the_ambient_light(self):
        v = self.lesson("nxt-col")["values"]
        black, white, reading, amb = (v[n]["value"] for n in ("black", "white", "reading", "amb"))
        redone = ((reading + amb) - (black + amb)) / ((white + amb) - (black + amb)) * v["scale"]["value"]
        self.assertAlmostEqual(redone, v["cal"]["value"], places=9)

    def test_the_nxt_light_sensor_renders_with_the_brick_input_facts_and_none_of_the_evs(self):
        body = self.lesson("nxt-light")
        v = body["values"]
        self.assertAlmostEqual(v["nperiod"]["value"], 1000 / 333, places=9)
        self.assertEqual(v["nperiod"]["unit"], "ms")
        self.assertEqual(v["nbits"]["value"], 10)
        self.assertEqual(v["ninterval"]["value"], 3)
        for name in ("period", "rec_min", "raw_levels", "outcomes", "rate", "module"):
            self.assertNotIn(name, v)
        text = "".join(lv["markdown"] for lv in body["levels"])
        self.assertNotIn("{{", text)

    def test_the_nxt_colour_sensor_has_no_fact_number_and_the_lesson_says_what_lego_gives_it(self):
        body = self.lesson("nxt-col")
        self.assertEqual({e["evidence"]["kind"] for e in body["values"].values() if e["kind"] == "input"}, {"assumed"})
        text = "".join(lv["markdown"] for lv in body["levels"])
        self.assertNotIn("{{", text)
        self.assertIn("a range of bright and pastel colors", " ".join(s["text"] for s in body["sources"] if s["kind"] == "text"))
        self.assertIn("gives no figure", text)

    def test_every_assumed_input_says_why_and_the_module_and_the_spot_are_marked_not_lego_figures(self):
        v = self.lesson("ev3-col")["values"]
        for name, e in v.items():
            if e["kind"] == "input" and e["label"] == "assumed":
                self.assertTrue(e["evidence"]["why"], name)
        self.assertIn("does not give", v["module"]["evidence"]["why"])
        self.assertIn("gives none", v["half"]["evidence"]["why"])

    def test_the_ev3s_inputs_resolve_to_the_pages_facts_with_their_sources(self):
        v = self.lesson("ev3-col")["values"]
        for name, key, source in (("rate", "sample_rate_hz", HDK), ("backlight", "backlight_cancel_rate_hz", HDK), ("d_min", "optimal_distance_min_modules", HDK),
                                  ("d_max", "optimal_distance_max_modules", HDK), ("peak", "peak_sensitivity_nm", HDK), ("full", "reflected_light_max", HDK),
                                  ("ncol", "colours_distinguished", HDK), ("raw_max", "raw_value_max", RAW)):
            ev = v[name]["evidence"]
            self.assertEqual((v[name]["label"], ev["kind"], ev["sensor"], ev["key"], ev["source"]), ("nominal", "fact", "ev3-col", key, source), name)
            self.assertTrue(ev["quote"] and ev["locator"] and ev["read_at"], name)

    def test_the_sources_credit_every_input_a_sensor_uses_and_the_makers_documents_for_the_text(self):
        for sid, must, must_not in (("ev3-col", {"rate", "d_min", "raw_max", "black"}, {"nrate", "nbits"}), ("nxt-light", {"nrate", "nbits", "ninterval", "black"}, {"rate", "module"}),
                                    ("nxt-col", {"black", "white", "half"}, {"rate", "nrate"})):
            body = self.lesson(sid)
            named = {s["name"] for s in body["sources"] if s["kind"] == "input"}
            self.assertTrue(must <= named, sid)
            self.assertFalse(must_not & named, sid)
            self.assertTrue([s for s in body["sources"] if s["kind"] == "text"], sid)
            self.assertIn("Sources", "".join(lv["markdown"] for lv in body["levels"]))
        ev3 = " ".join(s["text"] for s in self.lesson("ev3-col")["sources"] if s["kind"] == "text")
        for words in ("The sensor automatically cancels out any backlight.", "This includes the reflection of the red LED, plus any lights in the room.", HDK, USE, "page 24"):
            self.assertIn(words, ev3)
        nxt = " ".join(s["text"] for s in self.lesson("nxt-light")["sources"] if s["kind"] == "text")
        for words in ("distinguish between light and dark", NXH, "Page 6"):
            self.assertIn(words, nxt)

    def test_the_lesson_shows_that_legos_two_documents_differ_on_the_ambient_light(self):
        text = "".join(lv["markdown"] for lv in self.lesson("ev3-col")["levels"])
        self.assertIn("cancels out any backlight", text)
        self.assertIn("plus any lights in the room", text)

    def test_the_two_checks_state_what_the_fact_implies_and_what_agrees(self):
        c = self.lesson("ev3-col")["checks"]
        self.assertEqual([(x["fact"], x["verdict"], x["rule"], x["unit"]) for x in c], [("sample_rate_hz", "implies", "implication", "ms")])
        self.assertAlmostEqual(c[0]["computed"], 1.0, places=9)
        n = self.lesson("nxt-light")["checks"]
        self.assertEqual([(x["fact"], x["verdict"], x["rule"]) for x in n], [("analog_sample_interval_ms", "agrees", "fact_precision")])
        self.assertAlmostEqual(n[0]["computed"], 1000 / 333, places=9)
        self.assertEqual(self.lesson("nxt-col")["checks"], [])

    def test_the_three_sensor_pages_list_the_lesson(self):
        for sid in THREE:
            page = self.j(f"/api/v1/sensors/{sid}")[1]
            self.assertEqual([x["id"] for x in page["lessons"]], [LID], sid)
        self.assertEqual(len(self.j("/api/v1/sensors/ev3-col")[1]["checks"]), 1)
        self.assertEqual(len(self.j("/api/v1/sensors/nxt-light")[1]["checks"]), 1)

    def test_a_sensor_the_lesson_does_not_cover_is_refused(self):
        status, body = self.j(f"/api/v1/lessons/{LID}?sensor=oak")
        self.assertNotEqual(status, 200, body)

    def test_the_lesson_has_no_comparison_because_the_comparison_is_stereo_shaped(self):
        status, body = self.j(f"/api/v1/lessons/{LID}/compare")
        self.assertEqual((status, body["error"]["code"]), (404, "no_comparison"))

    def test_an_ev3_page_that_lost_its_sample_rate_is_refused_with_the_reason(self):
        self.edit_page("ev3-col", lambda d: d["facts"].pop("sample_rate_hz"))
        status, body = self.j(f"/api/v1/lessons/{LID}?sensor=ev3-col")
        self.assertEqual((status, body["error"]["code"]), (422, "lesson_unresolved"))
        self.assertIn("sample_rate_hz", body["error"]["message"])


if __name__ == "__main__":
    unittest.main()
