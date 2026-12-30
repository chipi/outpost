"""RFC-0049 step L-6: the stereo lesson for the D435f (`?sensor=d435`) and the comparison (`/lessons/{id}/compare`), over a temporary copy of the real pages and lessons."""
import math
import shutil
import unittest

from test_lesson_api import Served

DS = "https://www.realsenseai.com/wp-content/uploads/2026/03/RealSense-D400-Series-Datasheet-Mar-2026.pdf"


def focal(width, hfov):
    return width / (2 * math.tan(math.radians(hfov) / 2))


def error_mm(z_mm, dd, f, b_m):
    return z_mm * z_mm * dd / (f * b_m * 1000)


class RenderD435(Served):
    def stereo(self, sensor):
        status, body = self.j(f"/api/v1/lessons/stereo-depth?sensor={sensor}")
        self.assertEqual(status, 200, body)
        return body

    def test_the_lesson_covers_both_sensors_and_lists_them(self):
        lst = self.j("/api/v1/lessons")[1]["lessons"]
        stereo = next(x for x in lst if x["id"] == "stereo-depth")
        self.assertEqual([s["id"] for s in stereo["sensors"]], ["oak", "d435"])
        self.assertEqual(stereo["sensors"][1]["href"], "sensors/d435")

    def test_it_renders_with_the_d435s_own_numbers(self):
        body = self.stereo("d435")
        v = body["values"]
        f = focal(640, 75)
        self.assertEqual(body["sensor"], "d435")
        self.assertEqual((v["B"]["value"], v["B"]["unit"], v["hfov"]["value"], v["hfov"]["unit"]), (0.05, "m", 75, "deg"))
        self.assertAlmostEqual(v["f"]["value"], f, places=6)
        self.assertAlmostEqual(v["dZ"]["value"], error_mm(1000, 0.125, f, 0.05), places=6)
        self.assertAlmostEqual(v["d"]["value"], f * 0.05 * 1000 / 1000, places=6)
        text = "".join(lv["markdown"] for lv in body["levels"])
        self.assertIn("0.05 m", text)
        self.assertIn("75 deg", text)
        self.assertNotIn("{{", text)

    def test_the_inputs_resolve_to_the_d435s_facts_with_their_sources(self):
        v = self.stereo("d435")["values"]
        for name, key, quote in (("B", "stereo_baseline_m", "50mm"), ("hfov", "depth_hfov_vga_deg", "H:75")):
            ev = v[name]["evidence"]
            self.assertEqual((v[name]["label"], ev["kind"], ev["sensor"], ev["key"], ev["source"]), ("nominal", "fact", "d435", key, DS), name)
            self.assertIn(quote, ev["quote"])
            self.assertIn("Table 3-49", ev["locator"])
            self.assertIn("D400 Series", ev["document"])
        self.assertEqual((v["W"]["label"], v["W"]["value"]), ("assumed", 640))

    def test_the_sources_list_credits_what_the_d435_uses_and_none_it_does_not(self):
        body = self.stereo("d435")
        named = {s["name"] for s in body["sources"] if s["kind"] == "input"}
        self.assertIn("B", named)
        self.assertIn("hfov", named)
        self.assertNotIn("maker_pct", named)
        self.assertIn("Table 3-49", "".join(lv["markdown"] for lv in body["levels"]))

    def test_the_oaks_makers_percentage_stays_on_the_oak_and_is_not_on_the_d435(self):
        oak, d435 = self.stereo("oak"), self.stereo("d435")
        self.assertIn("maker_pct", oak["values"])
        self.assertIn("dd_maker", oak["values"])
        self.assertNotIn("maker_pct", d435["values"])
        self.assertNotIn("dd_maker", d435["values"])
        self.assertIn("implication", "".join(lv["markdown"] for lv in oak["levels"]))
        self.assertNotIn("implication", "".join(lv["markdown"] for lv in d435["levels"]))
        self.assertEqual(oak["values"]["f"]["text"], "432.5 px")

    def test_a_d435_whose_page_lost_its_baseline_is_refused_with_the_reason(self):
        self.edit_page("d435", lambda d: d["facts"].pop("stereo_baseline_m"))
        status, body = self.j("/api/v1/lessons/stereo-depth?sensor=d435")
        self.assertEqual((status, body["error"]["code"]), (422, "lesson_unresolved"))
        self.assertIn("depth.baseline_m", body["error"]["message"])

    def test_the_d435_page_lists_the_lesson(self):
        page = self.j("/api/v1/sensors/d435")[1]
        self.assertEqual([x["id"] for x in page["lessons"]], ["stereo-depth", "recognition", "camera-image"])
        self.assertEqual([c["lesson"] for c in page["checks"]], ["camera-image"])


class Compare(Served):
    def compare(self, query="?sensors=oak,d435", expect=200):
        status, body = self.j("/api/v1/lessons/stereo-depth/compare" + query)
        self.assertEqual(status, expect, body)
        return body

    def by_sensor(self, body):
        return {s["sensor"]: s for s in body["sensors"]}

    def test_the_same_formula_side_by_side_at_one_disparity_error(self):
        body = self.compare()
        self.assertEqual([s["sensor"] for s in body["sensors"]], ["oak", "d435"])
        self.assertEqual(body["lesson"], "stereo-depth")
        for sid, (b, hfov) in {"oak": (0.075, 73), "d435": (0.05, 75)}.items():
            s = self.by_sensor(body)[sid]
            f = focal(640, hfov)
            self.assertAlmostEqual(s["focal_px"]["value"], f, places=6)
            self.assertEqual(s["focal_px"]["unit"], "px")
            self.assertEqual([r["z"]["value"] for r in s["rows"]], [1000, 2000, 4000])
            for r in s["rows"]:
                z = r["z"]["value"]
                self.assertAlmostEqual(r["error"]["value"], error_mm(z, 0.125, f, b), places=6)
                self.assertEqual(r["error"]["unit"], "mm")
                self.assertAlmostEqual(r["disparity"]["value"], f * b * 1000 / z, places=6)
                self.assertAlmostEqual(r["error_pct"], 100 * error_mm(z, 0.125, f, b) / z, places=6)

    def test_the_d435s_error_is_larger_at_the_same_dd_because_its_baseline_is_shorter(self):
        s = self.by_sensor(self.compare())
        self.assertGreater(s["d435"]["rows"][2]["error"]["value"], s["oak"]["rows"][2]["error"]["value"])

    def test_the_depth_at_a_given_disparity(self):
        body = self.compare("?sensors=oak,d435&d=20")
        for sid, (b, hfov) in {"oak": (0.075, 73), "d435": (0.05, 75)}.items():
            r = self.by_sensor(body)[sid]["depth_at_disparity"]
            self.assertEqual((r["disparity"]["value"], r["disparity"]["unit"], r["depth"]["unit"]), (20, "px", "mm"))
            self.assertAlmostEqual(r["depth"]["value"], focal(640, hfov) * b * 1000 / 20, places=6)

    def test_the_assumptions_are_shared_and_named_with_their_why(self):
        body = self.compare("?sensors=oak,d435&z=0.5,3&dd=0.25")
        self.assertEqual([r["z"]["value"] for r in self.by_sensor(body)["oak"]["rows"]], [500, 3000])
        shared = body["assumed"]
        self.assertEqual((shared["dd"]["value"], shared["dd"]["unit"]), (0.25, "px"))
        self.assertEqual(shared["W"]["value"], 640)
        for a in shared.values():
            self.assertTrue(a["why"])
        for s in body["sensors"]:
            self.assertAlmostEqual(s["rows"][0]["error"]["value"], error_mm(500, 0.25, s["focal_px"]["value"], next(f for f in s["facts"] if f["name"] == "B")["value"]), places=6)

    def test_each_sensors_facts_and_assumptions_are_told_apart_with_sources(self):
        s = self.by_sensor(self.compare())
        for sid, doc in (("oak", "docs.luxonis.com"), ("d435", DS)):
            facts, assumed = s[sid]["facts"], s[sid]["assumed"]
            self.assertEqual({f["name"] for f in facts}, {"B", "hfov"})
            for f in facts:
                self.assertEqual((f["label"], f["evidence"]["kind"]), ("nominal", "fact"))
                self.assertIn(doc, f["evidence"]["source"])
                self.assertTrue(f["evidence"]["quote"] and f["evidence"]["read_at"])
            self.assertTrue({"W", "dd"} <= {a["name"] for a in assumed})
            self.assertTrue(all(a["label"] == "assumed" and a["evidence"]["why"] for a in assumed))
            self.assertNotIn("maker_pct", {x["name"] for x in facts + assumed})

    def test_a_sensor_whose_page_lacks_an_input_is_named_missing_and_not_drawn(self):
        self.edit_page("d435", lambda d: d["facts"].pop("stereo_baseline_m"))
        body = self.compare()
        s = self.by_sensor(body)
        self.assertEqual(s["d435"], {"id": "d435", "sensor": "d435", "name": "RealSense Depth Camera D435f", "href": "sensors/d435", "missing": ["depth.baseline_m"]})
        self.assertIn("rows", s["oak"])

    def test_a_sensor_with_no_page_is_missing_its_page(self):
        shutil.rmtree(self.sensors / "d435")
        s = self.by_sensor(self.compare())
        self.assertEqual(s["d435"]["missing"], ["the sensor's page"])

    def test_the_defaults_are_every_sensor_of_the_lesson_at_one_two_and_four_metres(self):
        body = self.compare("")
        self.assertEqual([s["sensor"] for s in body["sensors"]], ["oak", "d435"])
        self.assertEqual([r["z"]["value"] for r in body["sensors"][0]["rows"]], [1000, 2000, 4000])

    def test_a_bad_request_is_refused_with_its_reason(self):
        for query, code in (("?sensors=lidar", "bad_request"), ("?sensors=oak,oak", "bad_request"), ("?sensors=oak,,d435", "bad_request"),
                            ("?z=0", "bad_request"), ("?z=a", "bad_request"), ("?z=1,2,3,4,5,6,7,8,9,10,11,12,13", "bad_request"),
                            ("?dd=-1", "bad_request"), ("?d=0", "bad_request"), ("?dd=nan", "bad_request")):
            with self.subTest(query):
                status, body = self.j("/api/v1/lessons/stereo-depth/compare" + query)
                self.assertEqual((status, body["error"]["code"]), (400, code))

    def test_a_lesson_with_no_comparison_or_no_lesson_says_so(self):
        status, body = self.j("/api/v1/lessons/echo-ranging/compare")
        self.assertEqual((status, body["error"]["code"]), (404, "no_comparison"))
        status, body = self.j("/api/v1/lessons/nothing/compare")
        self.assertEqual((status, body["error"]["code"]), (404, "not_found"))

    def test_compare_is_a_get_route_only(self):
        self.assertEqual(self.j("/api/v1/lessons/stereo-depth/compare", method="POST")[0], 405)


if __name__ == "__main__":
    unittest.main()
