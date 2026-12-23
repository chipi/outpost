"""RFC-0049 step L-15 and L-16 (the LEGO infrared and touch sensors): the EV3 infrared and the two touch pages carry the facts the lessons need, each quoted
from LEGO's own documents; the `ir-proximity` lesson over `ev3-ir`, the `touch` lesson over `ev3-touch` and `nxt-touch`."""
import json
import math
import unittest
from pathlib import Path

from outpost_workshop import lesson as L, sensorpage as sp
from test_lesson_api import Served

REPO = Path(__file__).resolve().parents[3]
SENSORS, LESSONS = REPO / "sensors", REPO / "lessons"
HDK = "https://le-www-live-s.legocdn.com/sc/media/files/ev3-developer-kit/lego-mindstorms-ev3-hardware-developer-kit-07df94a42c1aacf8f7430deeb35e6c11.zip"
HELP = "https://ev3-help-online.api.education.lego.com/Retail/en-us"
NXT = "https://web.archive.org/web/20130913202448/http://mindstorms.lego.com:80/en-us/products/9843.aspx"
C = 299792458.0

# key -> (value, unit, source, a string the quote must hold, a string the locator must hold)
IR_FACTS = {
    "proximity_from_reflection": (True, None, HDK, "Following the burst the sensor evaluates the reflected level of IR and translates this into a relative distance.", "page 26 of 31"),
    "peak_sensitivity_nm": (900, "nm", HDK, "As can be seen the sensor is most sensitive around 900 nm.", "page 26 of 31"),
    "beacon_distance_by_amplitude": (True, None, HDK, "The IR sensor determines the relative distance by evaluating the amplitude of the received IR", "page 26 of 31"),
    "blind_range_cm": (1, "cm", f"{HELP}/UsingSensors_Infrared_Proximity.html", "closer than about 1 cm or half an inch", "Tips and Tricks"),
    "proximity_not_a_distance": (True, None, f"{HELP}/UsingSensors_Infrared_Proximity.html",
                                 "The Proximity value does not correspond directly to a specific distance. The value will depend on the color and material of the object", "Tips and Tricks"),
    "light_objects_reflect_better": (True, None, f"{HELP}/UsingSensors_Infrared_Proximity.html", "light colored objects reflect (infrared) light better than dark objects", "Example 1"),
    "beacon_proximity_only_for_beacon": (True, None, f"{HELP}/UsingSensors_Infrared_Proximity.html",
                                         "but only for detecting proximity to the IR Beacon", "Tips and Tricks"),
    "beacon_values_not_distances": (True, None, f"{HELP}/UsingSensors_Infrared_Beacon.html",
                                    "The values for Proximity and Heading do not correspond directly to specific distances and angles.", "Tips and Tricks"),
    "sunlight_interferes": (True, None, f"{HELP}/UsingSensors_Infrared.html", "Sunlight can also interfere with the infrared signals", "Tips and Tricks"),
    "proximity_undetected_value": (100, "1", f"{HELP}/InfraredSensor.html", "The Proximity will be 100 if the beacon or object is not detected at all.", "Outputs table"),
}
EV3_TOUCH_FACTS = {
    "implemented_as_analog": (True, None, HDK, "this sensor is also implemented as a pure analog sensor", "page 23 of 31"),
    "brick_reads_ad_value_continuously": (True, None, HDK, "The EV3 P-brick continuously reads the AD-value on pin 6", "page 23 of 31"),
    "cannot_measure_force_or_travel": (True, None, f"{HELP}/UsingSensors_Touch.html", "It cannot measure how far or how hard the button is pressed in.", "Using the Touch Sensor"),
    "bumped_is_press_then_release": (True, None, f"{HELP}/UsingSensors_Touch.html", "True if the button has been pressed and released in the past.", "Touch Sensor Data"),
    "bumped_remembers": (True, None, f"{HELP}/UsingSensors_Touch.html", "the Touch Sensor remembers that it was pressed and released in the past", "Example 7"),
    "pressed_missed_between_tests": (True, None, f"{HELP}/UsingSensors_Touch.html", "If you press and release the sensor while the Move blocks are running, the Pressed state will not be seen.", "Example 7"),
}
NXT_FACTS = {
    "reacts_to_touch_and_release": (True, None, NXT, "The Touch Sensor reacts to touch and release", "product text"),
}

# the numbers the lessons print: input -> assumed value
IR_ASSUMED = {"k": 2, "d_t": 0.5, "v": 0.3, "d_ref": 10, "d_far": 30, "rho_light": 0.8, "rho_dark": 0.1}
TOUCH_ASSUMED = {"t_bounce": 5, "n_make": 3, "t_press": 80, "t_fast": 1, "t_slow": 500, "window": 10}


def page(sid):
    return json.loads((SENSORS / sid / "sensor.json").read_text())


class Facts(unittest.TestCase):
    def check(self, sid, table):
        raw = page(sid)
        sp.validate_sensor(raw)
        urls = {d["url"] for d in raw["documents"]}
        for key, (value, unit, source, quote, place) in table.items():
            with self.subTest(sid=sid, key=key):
                f = raw["facts"][key]
                self.assertEqual((f["value"], f["unit"], f["source"], f["official"], f["read_at"]), (value, unit, source, True, "2026-12-22"))
                self.assertIn(quote, f["quote"])
                self.assertIn(place, f["locator"])
                self.assertIn(source, urls, "a fact's source is a document of the page")
                self.assertNotIn("term", f)

    def test_the_infrared_page_carries_lego_own_words_with_place_and_date(self):
        self.check("ev3-ir", IR_FACTS)

    def test_the_ev3_touch_page_carries_lego_own_words_with_place_and_date(self):
        self.check("ev3-touch", EV3_TOUCH_FACTS)

    def test_the_nxt_touch_page_carries_lego_own_words_with_place_and_date(self):
        self.check("nxt-touch", NXT_FACTS)

    def test_the_old_facts_are_untouched(self):
        self.assertEqual(page("ev3-ir")["facts"]["proximity_update_interval_ms"]["value"], 50)
        self.assertEqual(page("ev3-ir")["facts"]["emitter_angle_deg"]["value"], 30)
        self.assertEqual(page("ev3-touch")["facts"]["block_states"]["value"], ["Released", "Pressed", "Bumped"])
        self.assertTrue(page("nxt-touch")["facts"]["detects_multiple_presses"]["value"])

    def test_no_lego_range_is_typed_because_the_pages_read_give_none(self):
        raw = page("ev3-ir")
        self.assertFalse([k for k in raw["facts"] if "range" in k and k != "blind_range_cm"], "LEGO's pages read give no maximum range in a length")
        self.assertNotIn("70", json.dumps(raw["facts"]))


class Lessons(Served):
    @classmethod
    def setUpClass(cls):
        cls.ir = L.load_lesson(LESSONS / "ir-proximity")
        cls.touch = L.load_lesson(LESSONS / "touch")

    def lesson(self, lid, sensor):
        status, body = self.j(f"/api/v1/lessons/{lid}?sensor={sensor}")
        self.assertEqual(status, 200, body)
        return body

    def text(self, lid, sensor):
        return " ".join(" ".join(lv["markdown"].split()) for lv in self.lesson(lid, sensor)["levels"])

    def test_900_nm_is_the_receivers_peak_and_the_emitters_wavelength_is_not_stated(self):
        t = self.text("ir-proximity", "ev3-ir")
        self.assertIn("the wavelength the receiver is most sensitive to", t)
        self.assertIn("LEGO does not state the wavelength of the emitter", t)

    def test_the_beacon_paragraph_says_no_more_than_the_quotes(self):
        t = self.text("ir-proximity", "ev3-ir")
        self.assertNotIn("continuously", t)
        self.assertNotIn("blocks the light", t)
        self.assertIn("will depend on the strength of the signal and other factors", t)

    def test_the_bounce_gap_is_over_2n_minus_2_intervals_between_the_first_and_last_change(self):
        t = self.text("touch", "ev3-touch")
        self.assertIn("$2n - 2$ intervals", t)
        self.assertIn("the time from the signal's first change to its last", t)
        self.assertAlmostEqual(self.lesson("touch", "ev3-touch")["values"]["gap"]["value"], 5 / 4, places=9)

    def test_they_lint_clean_with_their_examples(self):
        self.assertEqual([str(p) for p in L.lint(LESSONS, SENSORS, REPO / "robots") if p.lesson in ("ir-proximity", "touch")], [])
        for lesson in (self.ir, self.touch):
            self.assertGreaterEqual(len(lesson["examples"]), 1)

    def test_they_come_last_in_the_learn_order_ir_before_touch_and_after_detections(self):
        order = json.loads((LESSONS / "order.json").read_text())["order"]
        self.assertLess(order.index("detections"), order.index("ir-proximity"))
        self.assertLess(order.index("ir-proximity"), order.index("touch"))
        listed = [x["id"] for x in self.j("/api/v1/lessons")[1]["lessons"]]
        self.assertLess(listed.index("ir-proximity"), listed.index("touch"))
        by = {x["id"]: x for x in self.j("/api/v1/lessons")[1]["lessons"]}
        self.assertEqual([s["id"] for s in by["ir-proximity"]["sensors"]], ["ev3-ir"])
        self.assertEqual([lv["id"] for lv in by["ir-proximity"]["levels"]], ["basics", "geometry", "uncertainty"])
        self.assertEqual([s["id"] for s in by["touch"]["sensors"]], ["ev3-touch", "nxt-touch"])
        self.assertEqual([lv["id"] for lv in by["touch"]["levels"]], ["basics", "uncertainty"])

    def test_every_input_is_credited_and_every_text_source_names_the_makers_documents(self):
        for lesson, urls in ((self.ir, (HDK, f"{HELP}/UsingSensors_Infrared_Proximity.html", f"{HELP}/UsingSensors_Infrared.html", f"{HELP}/InfraredSensor.html")),
                             (self.touch, (HDK, f"{HELP}/UsingSensors_Touch.html", NXT))):
            srcs = lesson["sources"]
            self.assertEqual({s["input"] for s in srcs if "input" in s}, set(lesson["inputs"]))
            text = " ".join(s["text"] for s in srcs if "text" in s)
            for url in urls:
                self.assertIn(url, text)
            self.assertIn("read 2026-12-22", text)

    def test_the_infrared_numbers_are_the_formulas_over_the_pages_facts_and_the_assumed_inputs(self):
        v = self.lesson("ir-proximity", "ev3-ir")["values"]
        self.assertAlmostEqual(v["t_rt"]["value"], 2 * 0.5 / C * 1e9, places=6)
        self.assertEqual(v["t_rt"]["unit"], "ns")
        self.assertAlmostEqual(v["rate"]["value"], 20.0, places=9)
        self.assertEqual(v["rate"]["unit"], "Hz")
        self.assertAlmostEqual(v["travel"]["value"], 0.3 * 0.05 * 1000, places=9)
        self.assertEqual(v["travel"]["unit"], "mm")
        for name, d in (("off1", 10), ("off2", 30)):
            self.assertAlmostEqual(v[name]["value"], d * math.tan(math.radians(30)), places=9, msg=name)
            self.assertEqual(v[name]["unit"], "cm")
        self.assertAlmostEqual(v["off2"]["value"] / v["off1"]["value"], 3, places=9)
        self.assertAlmostEqual(v["keep"]["value"], 0.1 / 0.8, places=9)
        self.assertAlmostEqual(v["reach"]["value"], math.sqrt(0.125), places=9)
        self.assertAlmostEqual(v["dark_d"]["value"], 10 * math.sqrt(0.125), places=9)
        self.assertAlmostEqual(v["fall"]["value"], (10 / 30) ** 2, places=9)

    def test_the_dark_object_reads_as_near_as_a_light_one_at_the_square_root_of_the_reflectance_ratio(self):
        v = self.lesson("ir-proximity", "ev3-ir")["values"]
        light = 0.8 / 10 ** 2
        dark = 0.1 / v["dark_d"]["value"] ** 2
        self.assertAlmostEqual(light, dark, places=12)
        self.assertLess(v["dark_d"]["value"], 10)

    def test_the_infrared_inputs_resolve_to_the_pages_facts_with_their_sources_and_the_rest_are_assumed(self):
        v = self.lesson("ir-proximity", "ev3-ir")["values"]
        for name, key in (("interval", "proximity_update_interval_ms"), ("angle", "emitter_angle_deg"), ("peak", "peak_sensitivity_nm"),
                          ("blind", "blind_range_cm"), ("far", "proximity_undetected_value")):
            ev = v[name]["evidence"]
            self.assertEqual((v[name]["label"], ev["kind"], ev["sensor"], ev["key"]), ("nominal", "fact", "ev3-ir", key), name)
            self.assertTrue(ev["quote"] and ev["source"] and ev["read_at"] and ev["locator"], name)
        self.assertEqual(v["c"]["evidence"]["key"], "speed_of_light_vacuum")
        for name in IR_ASSUMED:
            if name in ("k",):
                continue
            self.assertEqual((v[name]["label"], v[name]["evidence"]["kind"]), ("assumed", "assumed"), name)
            self.assertTrue(v[name]["evidence"]["why"], name)
        self.assertIn("LEGO", v["rho_dark"]["evidence"]["why"])

    def test_the_blind_range_implies_a_round_trip_too_short_to_time_and_the_lesson_judges_nothing(self):
        (c,) = self.lesson("ir-proximity", "ev3-ir")["checks"]
        self.assertEqual((c["fact"], c["verdict"], c["rule"], c["unit"]), ("blind_range_cm", "implies", "implication", "ps"))
        self.assertAlmostEqual(c["computed"], 2 * 0.01 / C * 1e12, places=6)
        self.assertEqual(len(self.j("/api/v1/sensors/ev3-ir")[1]["checks"]), 1)

    def test_the_infrared_levels_render_with_no_slot_left_and_say_what_lego_does_not_give(self):
        body = self.lesson("ir-proximity", "ev3-ir")
        self.assertEqual([lv["id"] for lv in body["levels"]], ["basics", "geometry", "uncertainty"])
        text = "".join(lv["markdown"] for lv in body["levels"])
        self.assertNotIn("{{", text)
        for words in ("does not correspond", "Beacon", "not a distance", "no maximum range"):
            self.assertIn(words, text)
        for lv in body["levels"]:
            self.assertIn("LEGO", lv["markdown"], lv["id"])
        srcs = body["sources"]
        self.assertEqual({s["name"] for s in srcs if s["kind"] == "input"}, set(self.ir["inputs"]))
        self.assertTrue([s for s in srcs if s["kind"] == "text"])

    def test_the_touch_numbers_are_the_formulas_over_assumed_inputs_only(self):
        for sid in ("ev3-touch", "nxt-touch"):
            body = self.lesson("touch", sid)
            v = body["values"]
            self.assertAlmostEqual(v["gap"]["value"], 5 / (2 * 3 - 2), places=9)
            self.assertEqual(v["gap"]["unit"], "ms")
            self.assertAlmostEqual(v["extra"]["value"], 2, places=9)
            self.assertAlmostEqual(v["in_fast"]["value"], 5.0, places=9)
            self.assertAlmostEqual(v["in_slow"]["value"], 1.0, places=9)
            self.assertEqual(v["in_slow"]["unit"], "%")
            self.assertAlmostEqual(v["seen_fast"]["value"], 100.0, places=9)
            self.assertAlmostEqual(v["seen_slow"]["value"], 16.0, places=9)
            self.assertAlmostEqual(v["max_cycles"]["value"], 50.0, places=9)
            self.assertEqual(v["max_cycles"]["unit"], "Hz")
            for name in TOUCH_ASSUMED:
                self.assertEqual((v[name]["label"], v[name]["evidence"]["kind"]), ("assumed", "assumed"), name)
                self.assertIn("LEGO", v[name]["evidence"]["why"], name)
            self.assertEqual([c for c in body["checks"]], [])

    def test_a_press_shorter_than_the_loop_is_seen_with_the_chance_of_its_share_of_the_loop(self):
        v = self.lesson("touch", "ev3-touch")["values"]
        self.assertAlmostEqual(v["seen_slow"]["value"] / 100, 80 / 500, places=9)
        self.assertLessEqual(v["seen_slow"]["value"], v["seen_fast"]["value"])

    def test_the_touch_levels_render_per_sensor_with_the_right_blocks_and_the_sources_listed(self):
        ev3, nxt = self.lesson("touch", "ev3-touch"), self.lesson("touch", "nxt-touch")
        for body in (ev3, nxt):
            self.assertEqual([lv["id"] for lv in body["levels"]], ["basics", "uncertainty"])
            text = "".join(lv["markdown"] for lv in body["levels"])
            self.assertNotIn("{{", text)
            self.assertIn("Sources", text)
            self.assertTrue([s for s in body["sources"] if s["kind"] == "text"])
            self.assertEqual({s["name"] for s in body["sources"] if s["kind"] == "input"}, set(self.touch["inputs"]))
        # the sources list is shared by both sensors (a text entry has no `sensors`), so only the prose above it is compared
        ev3_text = "".join(lv["markdown"].split("## Sources")[0] for lv in ev3["levels"])
        nxt_text = "".join(lv["markdown"].split("## Sources")[0] for lv in nxt["levels"])
        self.assertIn("Bumped", ev3_text)
        self.assertNotIn("Bumped", nxt_text)
        self.assertIn("reacts to touch and release", nxt_text)
        self.assertNotIn("reacts to touch and release", ev3_text)

    def test_the_touch_lesson_says_lego_gives_no_bounce_time_and_no_rate(self):
        text = "".join(lv["markdown"] for lv in self.lesson("touch", "ev3-touch")["levels"])
        self.assertIn("LEGO", text)
        self.assertRegex(text, r"(?i)gives? no (bounce|sample rate|rate)")

    def test_each_page_lists_its_lesson_and_no_other_page_does(self):
        for sid, lid in (("ev3-ir", "ir-proximity"), ("ev3-touch", "touch"), ("nxt-touch", "touch")):
            self.assertIn(lid, [x["id"] for x in self.j(f"/api/v1/sensors/{sid}")[1]["lessons"]], sid)
        for sid in ("ev3-us", "tof", "oak", "imu"):
            for lid in ("ir-proximity", "touch"):
                self.assertNotIn(lid, [x["id"] for x in self.j(f"/api/v1/sensors/{sid}")[1]["lessons"]], (sid, lid))

    def test_neither_lesson_has_a_comparison(self):
        for lid in ("ir-proximity", "touch"):
            status, body = self.j(f"/api/v1/lessons/{lid}/compare")
            self.assertEqual((status, body["error"]["code"]), (404, "no_comparison"), lid)

    def test_a_page_that_lost_the_blind_range_is_refused_with_the_reason(self):
        self.edit_page("ev3-ir", lambda d: d["facts"].pop("blind_range_cm"))
        status, body = self.j("/api/v1/lessons/ir-proximity?sensor=ev3-ir")
        self.assertEqual((status, body["error"]["code"]), (422, "lesson_unresolved"))
        self.assertIn("blind_range_cm", body["error"]["message"])

    def test_a_sensor_a_lesson_does_not_cover_is_refused(self):
        self.assertNotEqual(self.j("/api/v1/lessons/ir-proximity?sensor=ev3-touch")[0], 200)
        self.assertNotEqual(self.j("/api/v1/lessons/touch?sensor=ev3-ir")[0], 200)


if __name__ == "__main__":
    unittest.main()
