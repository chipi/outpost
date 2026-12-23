"""RFC-0049 step L-9 (the ultrasonic part): the two ultrasonic sensors' pages carry the facts the lesson needs, each quoted from LEGO's own documents; the
`echo-ranging` lesson over both, its numbers recomputed here from the facts and two constants of physics."""
import json
import math
import unittest
from pathlib import Path

from outpost_workshop import lesson as L, sensorpage as sp
from test_lesson_api import Served

REPO = Path(__file__).resolve().parents[3]
SENSORS, LESSONS = REPO / "sensors", REPO / "lessons"
HDK = "https://le-www-live-s.legocdn.com/sc/media/files/ev3-developer-kit/lego-mindstorms-ev3-hardware-developer-kit-07df94a42c1aacf8f7430deeb35e6c11.zip"
HELP = "https://ev3-help-online.api.education.lego.com/Retail/en-us/UsingSensors_Ultrasonic.html"
NXT = "https://web.archive.org/web/20091005083351/http://mindstorms.lego.com:80/Overview/Ultrasonic_Sensor.aspx"
C20, C40 = 343.0, 355.0

# key -> (value, unit, source, a string the quote must hold, a string the locator must hold)
EV3_FACTS = {
    "resolution_cm": (0.1, "cm", HDK, "returns the value with a 0.1 resolution and with an accuracy of 1 cm", "page 28 of 31"),
    "reports_nearest_object": (True, None, HDK, "continuously measures the distance to the nearest object", "page 28 of 31"),
    "burst_pulses": (12, "1", HDK, "12 sound burst at 40 KHz", "page 28 of 31"),
    "listen_mode": (True, None, HDK, "It also enables a listen mode where the ultrasonic sensor is measuring whether other ultrasonic sensor are active", "page 28 of 31"),
    "min_range_cm": (3, "cm", HELP, "closer than about 3 cm or 1.5 inches", "Using the Ultrasonic Sensor"),
    "hard_surfaces_work_best": (True, None, HELP, "works best to detect objects with hard surfaces that reflect sound well", "Using the Ultrasonic Sensor"),
    "soft_targets_may_be_missed": (True, None, HELP, "Soft objects, such as cloth, may absorb the sound waves and not be detected.", "Using the Ultrasonic Sensor"),
    "rounded_or_angled_targets_harder": (True, None, HELP, "Objects with rounded or angled surfaces are also harder to detect.", "Using the Ultrasonic Sensor"),
    "wide_field_of_view": (True, None, HELP, "may detect a closer object off to the side instead of a farther object straight ahead", "Using the Ultrasonic Sensor"),
}
NXT_FACTS = {
    "range_max_cm": (255, "cm", NXT, "measure distances from 0 to 255 centimeters", "2009"),
    "precision_cm": (3, "cm", NXT, "with a precision of +/- 3 cm", "2009"),
    "measures_echo_time": (True, None, NXT, "the time it takes for a sound wave to hit an object and return", "2009"),
    "large_hard_targets_read_best": (True, None, NXT, "Large sized objects with hard surfaces return the best readings.", "2009"),
    "soft_curved_thin_small_targets_difficult": (True, None, NXT, "that are curved [like a ball] or are very thin or small can be difficult", "2009"),
    "sensors_in_one_room_interrupt": (True, None, NXT, "two or more Ultrasonic Sensors operating in the same room may interrupt each other", "2009"),
}


class PageFacts(unittest.TestCase):
    def pages(self):
        for sid, facts in (("ev3-us", EV3_FACTS), ("nxt-us", NXT_FACTS)):
            yield sid, json.loads((SENSORS / sid / "sensor.json").read_text()), facts

    def test_both_pages_still_validate(self):
        for sid, raw, _ in self.pages():
            with self.subTest(sid):
                sp.validate_sensor(raw)

    def test_each_new_fact_is_legos_with_its_quote_and_place(self):
        for sid, raw, table in self.pages():
            for key, (value, unit, source, quote, place) in table.items():
                with self.subTest(f"{sid} {key}"):
                    f = raw["facts"][key]
                    self.assertEqual((f["value"], f["unit"]), (value, unit))
                    self.assertEqual((f["source"], f["official"], f["read_at"]), (source, True, "2026-12-22"))
                    self.assertIn(quote, f["quote"])
                    self.assertIn(place, f["locator"])

    def test_every_new_source_is_a_document_of_its_page(self):
        for sid, raw, table in self.pages():
            urls = {d["url"] for d in raw["documents"]}
            for key, row in table.items():
                self.assertIn(row[2], urls, f"{sid} {key}")

    def test_the_archived_page_is_marked_archived_and_the_live_ones_are_not(self):
        nxt = json.loads((SENSORS / "nxt-us" / "sensor.json").read_text())
        (doc,) = [d for d in nxt["documents"] if d["url"] == NXT]
        self.assertTrue(doc["archive"])
        ev3 = json.loads((SENSORS / "ev3-us" / "sensor.json").read_text())
        (doc,) = [d for d in ev3["documents"] if d["url"] == HELP]
        self.assertFalse(doc["archive"])

    def test_lego_gives_the_nxt_no_beam_angle_resolution_or_minimum_range_so_the_page_has_none(self):
        nxt = json.loads((SENSORS / "nxt-us" / "sensor.json").read_text())["facts"]
        for key in ("receive_beam_angle_deg", "resolution_cm", "min_range_cm", "carrier_khz", "burst_pulses"):
            self.assertNotIn(key, nxt)


class EchoLesson(Served):
    def lesson(self, sensor="ev3-us"):
        status, body = self.j(f"/api/v1/lessons/echo-ranging?sensor={sensor}")
        self.assertEqual(status, 200, body)
        return body

    def test_the_real_lesson_lints_clean_with_its_examples(self):
        self.assertEqual(L.lint(LESSONS, SENSORS), [])

    def test_it_keeps_its_place_in_the_learn_order_and_has_three_levels_for_two_sensors(self):
        order = json.loads((LESSONS / "order.json").read_text())["order"]
        self.assertEqual(order.index("echo-ranging"), 2)
        (x,) = [x for x in self.j("/api/v1/lessons")[1]["lessons"] if x["id"] == "echo-ranging"]
        self.assertEqual([s["id"] for s in x["sensors"]], ["ev3-us", "nxt-us"])
        self.assertEqual([lv["id"] for lv in x["levels"]], ["basics", "geometry", "uncertainty"])

    def test_the_ev3_renders_with_its_own_numbers_and_every_number_is_the_formulas(self):
        v = self.lesson("ev3-us")["values"]
        self.assertAlmostEqual(v["t"]["value"], 2 * 2.5 / C20 * 1000, places=9)
        self.assertAlmostEqual(v["t40"]["value"], 2 * 2.5 / C40 * 1000, places=9)
        self.assertAlmostEqual(v["shift"]["value"], (C40 - C20) / C20 * 100, places=9)
        self.assertAlmostEqual(v["err40"]["value"], 250 - 250 * C20 / C40, places=9)
        self.assertEqual((v["err40"]["unit"], v["shift"]["unit"]), ("cm", "%"))
        self.assertAlmostEqual(v["burst"]["value"], 12 / 40000 * 1000, places=9)
        self.assertAlmostEqual(v["t_min"]["value"], 2 * 0.03 / C20 * 1e6, places=6)
        self.assertAlmostEqual(v["t_res"]["value"], 2 * 0.001 / C20 * 1e6, places=6)
        self.assertAlmostEqual(v["t_acc"]["value"], 2 * 0.01 / C20 * 1e6, places=6)
        self.assertAlmostEqual(v["acc_steps"]["value"], 10, places=9)
        self.assertAlmostEqual(v["steps"]["value"], 2500, places=6)

    def test_the_90_degrees_is_a_sensitivity_width_and_the_text_says_the_usable_cone_is_narrower(self):
        md = {lv["id"]: lv["markdown"] for lv in self.lesson("ev3-us")["levels"]}
        geo = " ".join(md["geometry"].split())
        for phrase in ("sensitivity width", "not a sharp edge", "narrower", "product of the sent sound's pattern", "unpublished"):
            self.assertIn(phrase, geo)
        self.assertNotIn("wavelengths wide", geo)
        self.assertNotIn("hardly reflected", geo)

    def test_the_accuracy_against_the_resolution_and_the_inferred_unit(self):
        unc = " ".join({lv["id"]: lv["markdown"] for lv in self.lesson("ev3-us")["levels"]}["uncertainty"].split())
        self.assertIn("Absolute readings are good to about 1 cm", unc)
        self.assertIn("lets a small change between two readings show, but not accurately", unc)
        self.assertIn("gives no unit for the 0.1", unc)
        self.assertIn("an inference", unc)

    def test_it_no_longer_cites_the_continuous_wave_camera_book(self):
        self.assertNotIn("Hansard", json.dumps(L.load_lesson(LESSONS / "echo-ranging")["further_reading"]))

    def test_the_ev3s_beam_arithmetic(self):
        v = self.lesson("ev3-us")["values"]
        half = math.tan(math.radians(45))
        self.assertAlmostEqual(v["spot1"]["value"], 2 * 1 * half, places=9)
        self.assertAlmostEqual(v["spot_max"]["value"], 2 * 2.5 * half, places=9)
        self.assertEqual(v["spot_max"]["unit"], "m")
        self.assertAlmostEqual(v["spot_max"]["value"] / v["spot1"]["value"], 2.5, places=9)
        near = 2 * math.degrees(math.atan(0.030 / (2 * 1)))
        self.assertAlmostEqual(v["post_angle"]["value"], near, places=9)
        self.assertAlmostEqual(v["post_share"]["value"], near / 90 * 100, places=9)
        self.assertAlmostEqual(v["post_angle_far"]["value"], 2 * math.degrees(math.atan(0.030 / (2 * 2.5))), places=9)

    def test_a_wall_turned_from_square_reads_nearer_by_the_cosine_and_a_second_sensor_in_sync_reads_half_the_gap(self):
        for sid in ("ev3-us", "nxt-us"):
            v = self.lesson(sid)["values"]
            self.assertAlmostEqual(v["read_tilt"]["value"], 1 * math.cos(math.radians(20)), places=9, msg=sid)
            self.assertAlmostEqual(v["tilt_err"]["value"], (1 - math.cos(math.radians(20))) * 1000, places=6, msg=sid)
            self.assertEqual(v["tilt_err"]["unit"], "mm")
            self.assertAlmostEqual(v["fake"]["value"], 0.5, places=9, msg=sid)

    def test_the_nxt_renders_with_its_own_page_and_borrows_nothing_from_the_ev3(self):
        body = self.lesson("nxt-us")
        v = body["values"]
        self.assertAlmostEqual(v["t"]["value"], 2 * 2.55 / C20 * 1000, places=9)
        self.assertAlmostEqual(v["t_acc"]["value"], 2 * 0.03 / C20 * 1e6, places=6)
        for name in ("update", "res", "minr", "beam", "carrier", "pulses", "spot1", "burst", "t_min", "t_res", "post_angle", "steps", "acc_steps"):
            self.assertNotIn(name, v, name)
        text = "".join(lv["markdown"] for lv in body["levels"])
        self.assertNotIn("{{", text)
        self.assertIn("does not publish", text)

    def test_each_sensors_inputs_resolve_to_its_pages_facts_with_their_sources(self):
        ev3 = self.lesson("ev3-us")["values"]
        for name, key, src in (("range_max", "range_max_cm", HDK), ("update", "update_interval_ms_at_max_range", HDK), ("acc", "accuracy_cm", HDK),
                               ("res", "resolution_cm", HDK), ("beam", "receive_beam_angle_deg", HDK), ("carrier", "carrier_khz", HDK),
                               ("pulses", "burst_pulses", HDK), ("minr", "min_range_cm", HELP)):
            ev = ev3[name]["evidence"]
            self.assertEqual((ev3[name]["label"], ev["kind"], ev["sensor"], ev["key"], ev["source"]), ("nominal", "fact", "ev3-us", key, src), name)
            self.assertTrue(ev["quote"] and ev["locator"] and ev["read_at"], name)
        nxt = self.lesson("nxt-us")["values"]
        for name, key in (("range_max", "range_max_cm"), ("acc", "precision_cm")):
            ev = nxt[name]["evidence"]
            self.assertEqual((ev["sensor"], ev["key"], ev["source"]), ("nxt-us", key, NXT), name)
            self.assertTrue(ev["quote"] and ev["locator"] and ev["read_at"], name)
        for v in (ev3, nxt):
            self.assertEqual((v["c"]["evidence"]["key"], v["c40"]["evidence"]["key"]), ("speed_of_sound_air_20c", "speed_of_sound_air_40c"))

    def test_the_two_temperatures_are_constants_and_the_speed_the_sensor_divides_by_is_assumed_with_its_why(self):
        v = self.lesson("ev3-us")["values"]
        self.assertEqual((v["c"]["label"], v["c40"]["label"], v["c_set"]["label"]), ("constant", "constant", "assumed"))
        self.assertIn("does not publish", v["c_set"]["evidence"]["why"])
        for name in ("d1", "post", "alpha", "apart"):
            self.assertEqual(v[name]["label"], "assumed", name)
            self.assertTrue(v[name]["evidence"]["why"], name)

    def test_the_sources_credit_each_input_each_sensor_uses_and_legos_own_words_for_the_text(self):
        ev3, nxt = self.lesson("ev3-us"), self.lesson("nxt-us")
        named = {s["name"] for s in ev3["sources"] if s["kind"] == "input"}
        self.assertTrue({"c", "c40", "k", "range_max", "beam", "carrier", "minr", "res"} <= named)
        named_nxt = {s["name"] for s in nxt["sources"] if s["kind"] == "input"}
        self.assertTrue({"c", "c40", "k", "range_max", "acc"} <= named_nxt)
        self.assertFalse({"beam", "carrier", "minr", "res", "update"} & named_nxt)
        quoted = " ".join(s["text"] for s in ev3["sources"] if s["kind"] == "text")
        for words in ("Soft objects, such as cloth, may absorb the sound waves and not be detected.", "It also enables a listen mode", HELP, HDK, "page 28 of 31"):
            self.assertIn(words, quoted)
        quoted = " ".join(s["text"] for s in nxt["sources"] if s["kind"] == "text")
        for words in ("two or more Ultrasonic Sensors operating in the same room may interrupt each other’s readings", NXT, "read 2026-12-22"):
            self.assertIn(words, quoted)
        for body in (ev3, nxt):
            self.assertIn("Sources", "".join(lv["markdown"] for lv in body["levels"]))

    def test_the_ev3s_three_checks_one_agrees_and_two_state_what_a_fact_implies(self):
        checks = {c["fact"]: c for c in self.lesson("ev3-us")["checks"]}
        self.assertEqual(set(checks), {"update_interval_ms_at_max_range", "resolution_cm", "min_range_cm"})
        self.assertEqual(checks["update_interval_ms_at_max_range"]["verdict"], "agrees")
        res = checks["resolution_cm"]
        self.assertEqual((res["verdict"], res["rule"], res["unit"]), ("implies", "implication", "us"))
        self.assertAlmostEqual(res["computed"], 2 * 0.001 / C20 * 1e6, places=6)
        m = checks["min_range_cm"]
        self.assertEqual((m["verdict"], m["unit"]), ("implies", "us"))
        self.assertAlmostEqual(m["computed"], 2 * 0.03 / C20 * 1e6, places=6)

    def test_the_nxts_one_check_states_what_its_precision_implies(self):
        (c,) = self.lesson("nxt-us")["checks"]
        self.assertEqual((c["fact"], c["verdict"], c["unit"]), ("precision_cm", "implies", "us"))
        self.assertAlmostEqual(c["computed"], 2 * 0.03 / C20 * 1e6, places=6)

    def test_both_sensor_pages_list_the_lesson_and_carry_their_checks(self):
        for sid, n in (("ev3-us", 3), ("nxt-us", 1)):
            page = self.j(f"/api/v1/sensors/{sid}")[1]
            self.assertEqual([x["id"] for x in page["lessons"]], ["echo-ranging"], sid)
            self.assertEqual(len(page["checks"]), n, sid)

    def test_a_sensor_the_lesson_does_not_cover_is_refused(self):
        status, body = self.j("/api/v1/lessons/echo-ranging?sensor=oak")
        self.assertNotEqual(status, 200, body)

    def test_the_lesson_has_no_comparison_because_the_nxt_page_gives_no_beam_to_compare(self):
        status, body = self.j("/api/v1/lessons/echo-ranging/compare")
        self.assertEqual((status, body["error"]["code"]), (404, "no_comparison"))

    def test_an_ev3_whose_page_lost_its_beam_angle_is_refused_with_the_reason(self):
        self.edit_page("ev3-us", lambda d: d["facts"].pop("receive_beam_angle_deg"))
        status, body = self.j("/api/v1/lessons/echo-ranging?sensor=ev3-us")
        self.assertEqual((status, body["error"]["code"]), (422, "lesson_unresolved"))
        self.assertIn("receive_beam_angle_deg", body["error"]["message"])

    def test_a_changed_beam_angle_changes_the_spot(self):
        self.edit_page("ev3-us", lambda d: d["facts"]["receive_beam_angle_deg"].update(value=60))
        v = self.lesson("ev3-us")["values"]
        self.assertAlmostEqual(v["spot1"]["value"], 2 * math.tan(math.radians(30)), places=9)


if __name__ == "__main__":
    unittest.main()
