"""The phone's measurement views (the operator's answer 7 of 2026-12-23): measured facts kept apart from the maker's (`GET /sensors/{id}/measured`, `POST /units/{label}/measured`), the
bench and smallest-object plan (`GET /units/{label}/measure`) and the camera ruler (`GET /units/{label}/camera-ruler`). Standard library only, over temporary copies of the real `sensors/`."""
import copy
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


class Phone(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.sensors, self.state = self.root / "sensors", self.root / "state"
        for sid in ("iphone15pro", "oak"):
            shutil.copytree(REPO / "sensors" / sid, self.sensors / sid)
        self.state.mkdir()
        units = json.loads(FIXTURE_UNITS.read_text())
        base = units["OAK-1"]
        phone = {k: v for k, v in base.items() if k != "factory_calibration"}
        self.units = {"OAK-1": base, "PHONE-1": {**phone, "sensor": "iphone15pro", "serial": "10.0.0.7:7000", "firmware": "18.2"}}
        (self.root / "units.json").write_text(json.dumps(self.units))
        (self.root / "oakd-lite-calibration.json").write_bytes(b"{}")
        self.start()

    def start(self):
        self.server = WorkshopServer(0, api.Workshop(self.sensors, self.root / "units.json", state=self.state, lessons=REPO / "lessons"))
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"

    def j(self, path, body=None):
        req = urllib.request.Request(self.base + "/api/v1" + path, data=None if body is None else json.dumps(body).encode(), headers={"content-type": "application/json"} if body is not None else {})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def keep_stream(self, **over):
        return self.j("/units/PHONE-1/measured", {"from": "stream", "width": 256, "height": 192, "rate_hz": 29.8, "valid_pct": 88.0, "conditions": "a desk, daylight", **over})


class Wanted(Phone):
    def test_a_sensor_page_with_things_to_measure_lists_each_as_not_measured_until_one_is_kept(self):
        s, a = self.j("/sensors/iphone15pro/measured")
        self.assertEqual(s, 200)
        keys = [w["key"] for w in a["wanted"]]
        self.assertEqual(keys, ["lidar_range_m", "lidar_error_mm", "lidar_depth_size_px", "lidar_depth_rate_hz", "lidar_depth_valid_pct", "main_camera_hfov_deg", "main_camera_pixel_angle_mrad"])
        self.assertTrue(all(w["label"] == "not measured" and w["measured"] is None for w in a["wanted"]))
        self.assertEqual(a["facts"], [])

    def test_the_stream_rate_and_the_valid_pixels_are_measured_as_the_reader_delivers_them_and_the_why_says_it_is_not_the_sensors_own(self):
        _, a = self.j("/sensors/iphone15pro/measured")
        w = {x["key"]: x for x in a["wanted"]}
        for k in ("lidar_depth_rate_hz", "lidar_depth_valid_pct"):
            self.assertEqual(w[k]["basis"], "as delivered by the reader", k)
            self.assertIn("not the sensor's own", w[k]["basis_why"], k)
        self.assertIn("rate", w["lidar_depth_rate_hz"]["basis_why"])
        self.assertIsNone(w["lidar_range_m"].get("basis"))
        self.assertIsNone(w["lidar_depth_size_px"].get("basis"))   # the size is what the stream declares itself
        self.assertEqual(self.keep_stream()[0], 201)
        _, b = self.j("/sensors/iphone15pro/measured?unit=PHONE-1")
        f = {x["key"]: x for x in b["facts"]}
        self.assertEqual((f["lidar_depth_rate_hz"]["label"], f["lidar_depth_rate_hz"]["basis"]), ("measured", "as delivered by the reader"))
        self.assertIn("not the sensor's own", f["lidar_depth_rate_hz"]["basis_why"])
        self.assertNotIn("basis", f["lidar_depth_size_px"])
        self.assertEqual(f["lidar_depth_size_px"]["label"], "device")   # the size is what the device declares of its stream, not a reading taken here

    def test_what_the_maker_says_is_the_pages_own_fact_or_that_the_page_states_none(self):
        _, a = self.j("/sensors/iphone15pro/measured")
        w = {x["key"]: x for x in a["wanted"]}
        self.assertIsNone(w["lidar_range_m"]["maker"])
        self.assertIn("no", w["lidar_range_m"]["maker_says"])
        self.assertEqual({x["how"] for x in a["wanted"]}, {"bench", "stream", "ruler"})

    def test_a_sensor_with_nothing_to_measure_has_an_empty_list_and_an_unknown_one_is_a_404(self):
        s, a = self.j("/sensors/oak/measured")
        self.assertEqual((s, a["wanted"], a["facts"]), (200, [], []))
        self.assertEqual(self.j("/sensors/nope/measured")[0], 404)


class KeepStream(Phone):
    def test_keeping_the_streams_numbers_writes_measured_facts_beside_the_page_never_into_it(self):
        before = (self.sensors / "iphone15pro" / "sensor.json").read_bytes()
        s, a = self.keep_stream()
        self.assertEqual(s, 201)
        self.assertEqual(sorted(f["key"] for f in a["kept"]), ["lidar_depth_rate_hz", "lidar_depth_size_px", "lidar_depth_valid_pct"])
        self.assertEqual((self.sensors / "iphone15pro" / "sensor.json").read_bytes(), before)   # the maker's facts are untouched
        self.assertTrue((self.state / "measured" / "iphone15pro.json").is_file())
        _, m = self.j("/sensors/iphone15pro/measured")
        w = {x["key"]: x for x in m["wanted"]}
        self.assertEqual((w["lidar_depth_size_px"]["label"], w["lidar_depth_size_px"]["measured"]["value"]), ("device", [256, 192]))
        self.assertEqual(w["lidar_depth_rate_hz"]["measured"]["value"], 29.8)
        self.assertEqual(w["lidar_range_m"]["label"], "not measured")

    def test_each_fact_carries_its_unit_its_date_its_conditions_and_how_it_was_found(self):
        self.keep_stream()
        _, m = self.j("/sensors/iphone15pro/measured")
        f = next(x for x in m["facts"] if x["key"] == "lidar_depth_rate_hz")
        self.assertEqual((f["unit"], f["unit_label"], f["conditions"], f["how"]), ("Hz", "PHONE-1", "a desk, daylight", "stream"))
        self.assertRegex(f["date"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(f["device"], {"serial": "10.0.0.7:7000", "firmware": "18.2"})
        self.assertEqual(f["label"], "measured")

    def test_a_second_keep_is_a_second_fact_the_latest_is_shown_and_the_first_is_kept(self):
        self.keep_stream()
        self.keep_stream(rate_hz=30.0)
        _, m = self.j("/sensors/iphone15pro/measured")
        self.assertEqual(len([f for f in m["facts"] if f["key"] == "lidar_depth_rate_hz"]), 2)
        self.assertEqual({x["key"]: x for x in m["wanted"]}["lidar_depth_rate_hz"]["measured"]["value"], 30.0)

    def test_facts_can_be_listed_for_one_unit(self):
        self.keep_stream()
        self.assertEqual(len(self.j("/sensors/iphone15pro/measured?unit=PHONE-1")[1]["facts"]), 3)
        self.assertEqual(self.j("/sensors/iphone15pro/measured?unit=OTHER-1")[1]["facts"], [])

    def test_bad_numbers_and_other_units_are_refused_and_nothing_is_written(self):
        for over in ({"width": 0}, {"width": 1.5}, {"height": 100000}, {"rate_hz": 0}, {"rate_hz": "x"}, {"valid_pct": 101}, {"valid_pct": -1}, {"conditions": 5}):
            self.assertEqual(self.keep_stream(**over)[0], 400, over)
        self.assertEqual(self.j("/units/OAK-1/measured", {"from": "stream", "width": 1, "height": 1, "rate_hz": 1, "valid_pct": 1})[0], 422)   # the OAK's page has nothing to keep
        self.assertEqual(self.j("/units/NOPE/measured", {"from": "stream"})[0], 404)
        self.assertEqual(self.j("/units/PHONE-1/measured", {"from": "bench"})[0], 400)
        self.assertFalse((self.state / "measured").exists())

    def test_without_a_state_folder_a_keep_is_a_503(self):
        self.server.shutdown()
        self.server.server_close()
        self.server = WorkshopServer(0, api.Workshop(self.sensors, self.root / "units.json", lessons=REPO / "lessons"))
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"
        self.assertEqual(self.keep_stream()[0], 503)


class Hardened(Phone):
    """A body that is not an object, a fact in the file that lacks what a fact has, and a file that has grown past its cap (the reviewer, 2026-12-23): each is a stated answer, never a 500."""

    def raw_post(self, body_text):
        req = urllib.request.Request(self.base + "/api/v1/units/PHONE-1/measured", data=body_text.encode(), headers={"content-type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_a_body_that_is_not_an_object_is_a_400_for_each_type(self):
        for text in ("[]", "[1, 2]", "null", '"stream"', "5", "true"):
            s, a = self.raw_post(text)
            self.assertEqual(s, 400, text)
            self.assertIn("object", a["error"]["message"], text)

    def write_facts(self, facts):
        (self.state / "measured").mkdir(exist_ok=True)
        (self.state / "measured" / "iphone15pro.json").write_text(json.dumps({"measured_version": 1, "sensor": "iphone15pro", "facts": facts}))

    GOOD = {"key": "lidar_depth_rate_hz", "value": 29.8, "unit": "Hz", "unit_label": "PHONE-1", "date": "2026-12-23T10:00:00Z", "conditions": "", "how": "stream", "device": {}}

    def test_a_fact_without_its_unit_label_or_key_is_skipped_with_a_reason_and_the_rest_is_listed(self):
        no_label = {k: v for k, v in self.GOOD.items() if k != "unit_label"}
        no_key = {k: v for k, v in self.GOOD.items() if k != "key"}
        self.write_facts([self.GOOD, no_label, no_key, "not a fact"])
        for path in ("/sensors/iphone15pro/measured", "/sensors/iphone15pro/measured?unit=PHONE-1"):
            s, a = self.j(path)
            self.assertEqual(s, 200, a)
            self.assertEqual(len(a["facts"]), 1)
            self.assertEqual([x["index"] for x in a["skipped"]], [1, 2, 3])
            self.assertIn("unit_label", a["skipped"][0]["why"])
            self.assertIn("key", a["skipped"][1]["why"])
            self.assertIn("not an object", a["skipped"][2]["why"])
        self.assertEqual(a["wanted"][3]["count"], 1)

    def test_a_good_listing_has_no_skipped_facts(self):
        self.write_facts([self.GOOD])
        self.assertEqual(self.j("/sensors/iphone15pro/measured")[1]["skipped"], [])

    def test_keeping_does_not_drop_a_fact_it_could_not_read(self):
        no_label = {k: v for k, v in self.GOOD.items() if k != "unit_label"}
        self.write_facts([no_label])
        self.assertEqual(self.keep_stream()[0], 201)
        kept = json.loads((self.state / "measured" / "iphone15pro.json").read_text())["facts"]
        self.assertEqual(len(kept), 4)
        self.assertEqual(kept[0], no_label)

    def test_a_file_at_1000_facts_takes_no_more_and_says_why(self):
        self.write_facts([self.GOOD] * 1000)
        s, a = self.keep_stream()
        self.assertEqual(s, 400)
        self.assertIn("1000", a["error"]["message"])
        self.assertIn("at most", a["error"]["message"])
        self.assertEqual(len(json.loads((self.state / "measured" / "iphone15pro.json").read_text())["facts"]), 1000)

    def test_999_facts_take_one_more_fact_but_not_the_three_a_stream_keep_makes(self):
        self.write_facts([self.GOOD] * 998)
        self.assertEqual(self.keep_stream()[0], 400)   # 998 + 3 is past 1000: all or none
        self.write_facts([self.GOOD] * 997)
        self.assertEqual(self.keep_stream()[0], 201)


class Ruler(Phone):
    Q = "?ruler_mm=400&distance_mm=1000&x1=100&y1=200&x2=700&y2=200&width=1920&height=1440"

    def test_the_field_of_view_and_the_pixel_footprint_come_from_the_ruler_the_tape_and_the_pixel_span(self):
        s, a = self.j("/units/PHONE-1/camera-ruler" + self.Q)
        self.assertEqual(s, 200)
        self.assertTrue(a["available"])
        self.assertEqual(a["span_px"], 600)
        self.assertAlmostEqual(a["scene_mm"]["width"], 1280, places=9)
        self.assertAlmostEqual(a["hfov_deg"], 2 * math.degrees(math.atan(0.64)), places=9)
        self.assertAlmostEqual(a["vfov_deg"], 2 * math.degrees(math.atan(0.48)), places=9)
        self.assertAlmostEqual(a["footprint_mm"], 400 / 600, places=12)
        self.assertAlmostEqual(a["pixel_angle_mrad"], 400 / 600 / 1000 * 1000, places=12)
        self.assertAlmostEqual(a["focal_px"], 1500, places=9)

    def test_the_numbers_agree_with_the_camera_image_lessons_forward_formula(self):
        _, a = self.j("/units/PHONE-1/camera-ruler" + self.Q)
        scene = 2 * 1000 * math.tan(math.radians(a["hfov_deg"]) / 2)   # the lesson's `scene = 2 * d * tan(hfov / 2)`
        self.assertAlmostEqual(scene, 1280, places=6)

    def test_every_input_and_result_is_marked_measured_and_the_page_computes_nothing(self):
        _, a = self.j("/units/PHONE-1/camera-ruler" + self.Q)
        self.assertEqual({a["inputs"][k]["label"] for k in ("ruler_mm", "distance_mm", "span_px")}, {"measured"})
        self.assertEqual(a["label"], "measured")

    def test_a_tilted_ruler_is_the_distance_between_the_points(self):
        _, a = self.j("/units/PHONE-1/camera-ruler?ruler_mm=400&distance_mm=1000&x1=0&y1=0&x2=360&y2=480&width=1920&height=1440")
        self.assertAlmostEqual(a["span_px"], 600, places=9)

    def test_keeping_the_ruler_stores_the_field_of_view_and_the_pixel_angle_as_measured_facts(self):
        body = {"from": "ruler", "ruler_mm": 400, "distance_mm": 1000, "x1": 100, "y1": 200, "x2": 700, "y2": 200, "width": 1920, "height": 1440, "conditions": "a 400 mm ruler at 1 m"}
        s, a = self.j("/units/PHONE-1/measured", body)
        self.assertEqual(s, 201)
        self.assertEqual(sorted(f["key"] for f in a["kept"]), ["main_camera_hfov_deg", "main_camera_pixel_angle_mrad"])
        _, m = self.j("/sensors/iphone15pro/measured")
        w = {x["key"]: x for x in m["wanted"]}
        self.assertAlmostEqual(w["main_camera_hfov_deg"]["measured"]["value"], 2 * math.degrees(math.atan(0.64)), places=9)
        self.assertEqual(w["main_camera_hfov_deg"]["measured"]["how"], "ruler")
        self.assertEqual(w["lidar_range_m"]["label"], "not measured")

    def test_bad_requests_are_refused(self):
        for q in ("?ruler_mm=0&distance_mm=1000&x1=1&y1=1&x2=5&y2=5&width=10&height=10", "?ruler_mm=400&distance_mm=-1&x1=1&y1=1&x2=5&y2=5&width=10&height=10",
                  "?ruler_mm=400&distance_mm=1000&x1=1&y1=1&x2=1&y2=1&width=10&height=10", "?ruler_mm=400&distance_mm=1000&x1=1&y1=1&x2=50&y2=5&width=10&height=10",
                  "?ruler_mm=400&distance_mm=1000&x1=a&y1=1&x2=5&y2=5&width=10&height=10", "?ruler_mm=400&distance_mm=1000&x1=1&y1=1&x2=5&y2=5", ""):
            self.assertEqual(self.j("/units/PHONE-1/camera-ruler" + q)[0], 400, q)
        self.assertEqual(self.j("/units/NOPE/camera-ruler" + self.Q)[0], 404)

    def test_a_unit_whose_page_has_no_main_camera_to_measure_is_not_available_with_a_200(self):
        s, a = self.j("/units/OAK-1/camera-ruler" + self.Q)
        self.assertEqual((s, a["available"]), (200, False))


class Plan(Phone):
    def test_the_bench_is_tape_distances_by_target_and_light_every_cell_not_measured(self):
        s, a = self.j("/units/PHONE-1/measure")
        self.assertEqual(s, 200)
        self.assertTrue(a["available"])
        b = a["bench"]
        self.assertEqual((b["role"], b["distances_m"]), ("bench", [0.5, 1, 2, 3, 4]))
        self.assertEqual([c["id"] for c in b["conditions"]], ["matte-indoors", "matte-daylight", "dark-indoors", "dark-daylight"])
        self.assertEqual(len(b["rows"]), 5)
        self.assertTrue(all(c is None for r in b["rows"] for c in r["cells"].values()))
        self.assertEqual(b["label"], "not measured")

    def test_the_smallest_object_rows_are_assumed_sizes_with_every_result_not_measured(self):
        _, a = self.j("/units/PHONE-1/measure")
        o = a["smallest"]
        self.assertEqual(([r["object_mm"] for r in o["rows"]], o["label"]), ([100, 50, 25], "assumed"))
        self.assertTrue(all(r["at_1m_px"] is None and r["at_2m_px"] is None and r["gone_at_m"] is None for r in o["rows"]))

    def test_a_unit_with_nothing_to_measure_is_not_available_with_a_200(self):
        s, a = self.j("/units/OAK-1/measure")
        self.assertEqual((s, a["available"]), (200, False))


if __name__ == "__main__":
    unittest.main()
