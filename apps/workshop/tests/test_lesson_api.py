"""RFC-0049 step L-2: the lesson routes (`/lessons`, `/lessons/{id}`), `lessons` and `checks` on `/sensors/{id}`, and the physics checks, over a temporary copy of
the real `sensors/` and `lessons/`. Standard library only; no reader, no browser."""
import copy
import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from outpost_workshop import api, lessonview as V, lesson as L
from outpost_workshop.server import WorkshopServer

REPO = Path(__file__).resolve().parents[3]
LESSONS, SENSORS = REPO / "lessons", REPO / "sensors"


class Served(unittest.TestCase):
    """The Workshop over copies of `oak`, `d435`, `ev3-us`, `nxt-us`, `lidar`, `tof`, `iphone15pro`, `imu`, `ev3-gyro`, `ev3-ir`, `ev3-touch` and `nxt-touch` and of every real lesson, so a test can change a fact or a lesson and see the answer change."""

    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.sensors, self.lessons = self.root / "sensors", self.root / "lessons"
        for sid in ("oak", "d435", "ev3-us", "nxt-us", "lidar", "tof", "iphone15pro", "imu", "ev3-gyro", "ev3-ir", "ev3-touch", "nxt-touch"):
            shutil.copytree(SENSORS / sid, self.sensors / sid)
        shutil.copytree(LESSONS, self.lessons)
        (self.root / "units.json").write_text("{}")
        self.start()

    def start(self, lessons="default"):
        self.server = WorkshopServer(0, api.Workshop(self.sensors, self.root / "units.json", lessons=self.lessons if lessons == "default" else lessons))
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"

    def j(self, path, method="GET"):
        req = urllib.request.Request(self.base + path, method=method, data=b"{}" if method == "POST" else None, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def edit_page(self, sid, fn):
        p = self.sensors / sid / "sensor.json"
        doc = json.loads(p.read_text())
        fn(doc)
        p.write_text(json.dumps(doc))

    def edit_lesson(self, lid, fn):
        p = self.lessons / lid / "lesson.json"
        doc = json.loads(p.read_text())
        fn(doc)
        p.write_text(json.dumps(doc))


class Listing(Served):
    def test_every_lesson_in_the_rfcs_order_with_its_levels_and_its_sensors(self):
        status, body = self.j("/api/v1/lessons")
        self.assertEqual(status, 200)
        self.assertEqual([x["id"] for x in body["lessons"]][:6], ["stereo-depth", "scanning-lidar", "echo-ranging", "tof-zones", "inertial", "detections"])
        stereo, lidar, echo = body["lessons"][:3]
        self.assertEqual((lidar["title"], [lv["id"] for lv in lidar["levels"]], [s["id"] for s in lidar["sensors"]]),
                         ("Scanning lidar: from a pulse's flight to a ring of points", ["basics", "geometry", "uncertainty"], ["lidar"]))
        self.assertEqual(stereo["title"], "Stereo depth: from disparity to a point in space")
        self.assertEqual([lv["id"] for lv in stereo["levels"]], ["basics", "uncertainty", "3d"])
        self.assertEqual([lv["title"] for lv in stereo["levels"]][0], "Beginner")
        self.assertEqual(stereo["sensors"], [{"id": "oak", "name": "Luxonis OAK-D Lite (OAK-D-LITE-AF)", "href": "sensors/oak"},
                                            {"id": "d435", "name": "RealSense Depth Camera D435f", "href": "sensors/d435"}])
        self.assertEqual([s["id"] for s in echo["sensors"]], ["ev3-us", "nxt-us"])
        self.assertEqual(body["problems"], [])

    def test_the_list_follows_lessons_order_json(self):
        (self.lessons / "order.json").write_text(json.dumps({"order": ["echo-ranging", "stereo-depth"]}))
        ids = [x["id"] for x in self.j("/api/v1/lessons")[1]["lessons"]]
        self.assertEqual(ids[:2], ["echo-ranging", "stereo-depth"])
        self.assertEqual(ids[2:], sorted(ids[2:]))

    def test_a_lesson_the_order_forgot_follows_by_id_and_a_bad_order_is_a_problem(self):
        shutil.copytree(self.lessons / "echo-ranging", self.lessons / "aaa-first")
        self.edit_lesson("aaa-first", lambda d: d.update(id="aaa-first"))
        body = self.j("/api/v1/lessons")[1]
        ids = [x["id"] for x in body["lessons"]]
        self.assertEqual(ids[:6], ["stereo-depth", "scanning-lidar", "echo-ranging", "tof-zones", "inertial", "detections"])
        self.assertEqual(ids[-1], "aaa-first")
        (self.lessons / "order.json").write_text("{not json")
        body = self.j("/api/v1/lessons")[1]
        ids = [x["id"] for x in body["lessons"]]
        self.assertEqual(ids, sorted(ids))
        self.assertEqual(ids[0], "aaa-first")
        self.assertEqual(body["problems"][0]["lesson"], "order.json")

    def test_a_sensor_with_no_page_is_named_and_marked_not_a_link(self):
        self.edit_lesson("echo-ranging", lambda d: d.update(sensors=["ev3-us", "ghost"]))
        echo = [x for x in self.j("/api/v1/lessons")[1]["lessons"] if x["id"] == "echo-ranging"][0]
        self.assertEqual(echo["sensors"][1], {"id": "ghost", "name": None, "href": None})

    def test_a_broken_lesson_is_reported_and_hides_no_other(self):
        (self.lessons / "echo-ranging" / "lesson.json").write_text("{not json")
        body = self.j("/api/v1/lessons")[1]
        ids = [x["id"] for x in body["lessons"]]
        self.assertNotIn("echo-ranging", ids)
        self.assertEqual(ids[:5], ["stereo-depth", "scanning-lidar", "tof-zones", "inertial", "detections"])
        (problem,) = body["problems"]
        self.assertEqual(problem["lesson"], "echo-ranging")
        self.assertIn("lesson.json", problem["reason"])

    def test_without_a_lessons_folder_the_route_says_so(self):
        self.start(lessons=None)
        status, body = self.j("/api/v1/lessons")
        self.assertEqual((status, body["error"]["code"]), (503, "no_lessons_folder"))
        self.assertEqual(self.j("/api/v1/lessons/stereo-depth")[0], 503)
        self.assertEqual(self.j("/api/v1/sensors/oak")[1]["lessons"], [])

    def test_a_post_is_not_a_lessons_route(self):
        self.assertEqual(self.j("/api/v1/lessons", "POST")[0], 405)


class Rendering(Served):
    def stereo(self, query=""):
        status, body = self.j("/api/v1/lessons/stereo-depth" + query)
        self.assertEqual(status, 200, body)
        return body

    def test_the_levels_come_filled_with_the_servers_numbers(self):
        body = self.stereo()
        self.assertEqual([lv["id"] for lv in body["levels"]], ["basics", "uncertainty", "3d"])
        basics = body["levels"][0]
        self.assertNotIn("{{", basics["markdown"])
        self.assertIn("432.5 px", basics["markdown"])
        self.assertIn("0.075 m", basics["markdown"])
        self.assertEqual("".join(p["text"] for p in basics["parts"]), basics["markdown"])
        slots = {p["slot"] for p in basics["parts"] if "slot" in p}
        self.assertTrue({"B", "hfov", "f", "d", "sources"} <= slots)
        self.assertEqual(body["sensor"], "oak")

    def test_the_values_are_what_the_evaluator_computes(self):
        body = self.stereo()
        want = L.compute(L.load_lesson(LESSONS / "stereo-depth"), {"B": 0.075, "hfov": 73, "maker_pct": 2}, L.load_constants(LESSONS / "constants.json"))
        for name in ("f", "d", "dZ", "dZ4", "range"):
            self.assertAlmostEqual(body["values"][name]["value"], want[name], places=9, msg=name)
        self.assertEqual(body["values"]["f"]["unit"], "px")
        self.assertEqual(body["values"]["f"]["label"], "derived")
        self.assertEqual(body["values"]["f"]["text"], "432.5 px")
        self.assertEqual(body["values"]["maker_pct"]["text"], "2 %")

    def test_a_fact_input_carries_its_page_key_source_document_and_quote(self):
        fact = json.loads((SENSORS / "oak" / "sensor.json").read_text())["facts"]["stereo_baseline_m"]
        b = self.stereo()["values"]["B"]
        self.assertEqual((b["label"], b["kind"], b["value"], b["unit"]), ("nominal", "input", 0.075, "m"))
        ev = b["evidence"]
        self.assertEqual((ev["kind"], ev["sensor"], ev["key"], ev["page"]), ("fact", "oak", "stereo_baseline_m", "sensors/oak"))
        self.assertEqual((ev["source"], ev["quote"], ev["read_at"]), (fact["source"], fact["quote"], fact["read_at"]))
        self.assertEqual(ev["document"], "OAK-D Lite, Luxonis hardware documentation")
        self.assertEqual(b["href"], "sensors/oak")

    def test_an_assumed_input_says_so_with_its_why(self):
        dd = self.stereo()["values"]["dd"]
        self.assertEqual((dd["label"], dd["evidence"]["kind"]), ("assumed", "assumed"))
        self.assertEqual(dd["evidence"]["why"], "a subpixel matching error, an eighth of a pixel")
        self.assertIsNone(dd["href"])

    def test_a_constant_carries_its_constants_json_source_and_quote(self):
        k = json.loads((LESSONS / "constants.json").read_text())["constants"]["speed_of_sound_air_20c"]
        status, body = self.j("/api/v1/lessons/echo-ranging")
        self.assertEqual(status, 200, body)
        c = body["values"]["c"]
        self.assertEqual((c["label"], c["value"], c["unit"]), ("constant", 343, "m/s"))
        self.assertEqual((c["evidence"]["source"], c["evidence"]["quote"], c["evidence"]["read_at"]), (k["source"], k["quote"], k["read_at"]))
        self.assertEqual(c["href"], k["source"])

    def test_every_computed_number_names_the_numbers_it_came_from(self):
        values = self.stereo()["values"]
        for name, f in L.load_lesson(LESSONS / "stereo-depth")["formulas"].items():
            v = values[name]
            self.assertEqual((v["kind"], v["label"], v["evidence"]["kind"], v["evidence"]["expr"]), ("formula", "derived", "derived", f["expr"]))
            self.assertTrue(v["inputs"], name)
            for i in v["inputs"]:
                self.assertIn(i["name"], values)
                self.assertEqual(i["label"], values[i["name"]]["label"])
        self.assertEqual([i["name"] for i in values["d"]["inputs"]], ["f", "B", "Z"])
        self.assertEqual([i["label"] for i in values["d"]["inputs"]], ["derived", "nominal", "assumed"])

    def test_the_sources_slot_is_filled_and_the_sources_list_is_structured(self):
        body = self.stereo()
        for lv in body["levels"]:
            self.assertNotIn("{{sources}}", lv["markdown"])
            self.assertIn("Stereo vision: from first principles to 3D robotics", lv["markdown"])
        ours = body["levels"][0]["markdown"]
        self.assertIn("below 4m: below 2% absolute depth error", self.stereo()["levels"][1]["markdown"])
        self.assertIn("a subpixel matching error", self.stereo()["levels"][1]["markdown"])
        self.assertIn("https://docs.luxonis.com/hardware/products/OAK-D%20Lite", ours)
        srcs = body["sources"]
        self.assertEqual([s.get("name") for s in srcs if s["kind"] == "input"], [s["input"] for s in L.load_lesson(LESSONS / "stereo-depth")["sources"] if "input" in s])
        (credit,) = [s for s in srcs if s["kind"] == "text"]
        self.assertIn("PRD-009", credit["text"])
        self.assertEqual({s["label"] for s in srcs if s["kind"] == "input"}, {"nominal", "assumed"})

    def test_a_changed_fact_changes_the_sentence(self):
        self.edit_page("oak", lambda d: d["facts"]["stereo_baseline_m"].update(value=0.1))
        body = self.stereo()
        self.assertIn("0.1 m", body["levels"][0]["markdown"])
        self.assertEqual(body["values"]["f"]["text"], "432.5 px")
        self.assertAlmostEqual(body["values"]["d"]["value"], 432.4552 * 0.1 / 1.0, places=3)

    def test_a_fact_in_another_unit_of_the_same_dimension_is_converted_to_the_inputs(self):
        self.edit_page("ev3-us", lambda d: d["facts"]["range_max_cm"].update(value=2.5, unit="m"))
        body = self.j("/api/v1/lessons/echo-ranging")[1]
        r = body["values"]["range_max"]
        self.assertEqual((r["unit"], r["value"], r["evidence"]["unit"], r["evidence"]["value"]), ("cm", 250, "m", 2.5))

    def test_the_sensor_query_picks_the_page_and_must_be_one_the_lesson_covers(self):
        self.assertEqual(self.stereo("?sensor=oak")["sensor"], "oak")
        status, body = self.j("/api/v1/lessons/stereo-depth?sensor=lidar")
        self.assertEqual((status, body["error"]["code"]), (400, "bad_request"))
        self.assertIn("oak", body["error"]["message"])

    def test_an_unknown_lesson_is_a_404_naming_the_lessons(self):
        status, body = self.j("/api/v1/lessons/nope")
        self.assertEqual((status, body["error"]["code"]), (404, "not_found"))
        self.assertIn("stereo-depth", body["error"]["message"])

    def test_a_lesson_whose_fact_the_page_lost_is_refused_with_the_reason(self):
        self.edit_page("oak", lambda d: d["facts"].pop("mono_hfov_deg"))
        status, body = self.j("/api/v1/lessons/stereo-depth")
        self.assertEqual((status, body["error"]["code"]), (422, "lesson_unresolved"))
        self.assertIn("mono_hfov_deg", body["error"]["message"])

    def test_a_lesson_whose_sensor_has_no_page_is_refused(self):
        shutil.rmtree(self.sensors / "oak")
        status, body = self.j("/api/v1/lessons/stereo-depth")
        self.assertEqual((status, body["error"]["code"]), (422, "lesson_unresolved"))

    def test_an_input_that_needs_a_unit_is_refused_until_l3(self):
        self.edit_lesson("stereo-depth", lambda d: d["inputs"].update(W={"from": "stream", "name": "depth.width", "unit": "px"}))
        status, body = self.j("/api/v1/lessons/stereo-depth")
        self.assertEqual((status, body["error"]["code"]), (422, "lesson_unresolved"))
        self.assertIn("'W'", body["error"]["message"])

    def test_a_slot_that_names_nothing_is_refused(self):
        with open(self.lessons / "stereo-depth" / "basics.md", "a") as f:
            f.write("\n{{ghost}}\n")
        self.assertEqual(self.j("/api/v1/lessons/stereo-depth")[0], 422)


class Checks(Served):
    def check_of(self, sid):
        status, body = self.j(f"/api/v1/sensors/{sid}")
        self.assertEqual(status, 200)
        return body

    def update_check(self):
        (c,) = [x for x in self.check_of("ev3-us")["checks"] if x["fact"] == "update_interval_ms_at_max_range"]
        return c

    def test_the_ev3_ultrasonics_update_interval_agrees_with_the_round_trip(self):
        c = self.update_check()
        self.assertEqual((c["lesson"], c["fact"], c["verdict"], c["unit"]), ("echo-ranging", "update_interval_ms_at_max_range", "agrees", "ms"))
        self.assertAlmostEqual(c["computed"], 14.5773, places=3)
        self.assertEqual(c["working"], "2 * range_max / c = 2 * 250 cm / 343 m/s = 14.58 ms")
        self.assertEqual((c["fact_value"], c["fact_unit"], c["compared"]), (15, "ms", 15))
        self.assertEqual([(i["name"], i["label"]) for i in c["inputs"]], [("range_max", "nominal"), ("c", "constant")])

    def test_a_fact_that_the_formula_does_not_give_disagrees_with_its_numbers_and_is_not_applied(self):
        self.edit_page("ev3-us", lambda d: d["facts"]["update_interval_ms_at_max_range"].update(value=30))
        c = self.update_check()
        self.assertEqual(c["verdict"], "disagrees")
        self.assertAlmostEqual(c["computed"], 14.5773, places=3)
        self.assertEqual((c["fact_value"], c["compared"]), (30, 10))  # 30 states one figure: 14.58 ms rounds to 10
        self.assertEqual(self.check_of("ev3-us")["sensor"]["facts"]["update_interval_ms_at_max_range"]["value"], 30)

    def test_the_facts_own_figures_set_the_rounding(self):
        self.edit_page("ev3-us", lambda d: d["facts"]["update_interval_ms_at_max_range"].update(value=14.6))
        self.assertEqual(self.update_check()["verdict"], "agrees")
        self.edit_page("ev3-us", lambda d: d["facts"]["update_interval_ms_at_max_range"].update(value=14.5))
        self.assertEqual(self.update_check()["verdict"], "disagrees")

    def test_the_oaks_two_percent_is_an_implication_not_a_verdict(self):
        c = [x for x in self.check_of("oak")["checks"] if x["fact"] == "depth_error_below_4m_pct"]
        self.assertEqual(len(c), 1)
        c = c[0]
        self.assertEqual((c["lesson"], c["verdict"], c["unit"]), ("stereo-depth", "implies", "px"))
        self.assertAlmostEqual(c["computed"], 0.16217, places=4)
        self.assertNotIn("agrees", json.dumps(c["verdict"]))
        self.assertIn("not a test of the maker's claim", c["note"])
        self.assertTrue(c["working"].endswith("= 0.1622 px"), c["working"])
        self.assertEqual([i["label"] for i in c["inputs"] if i["name"] == "pct"], ["nominal"])

    def test_the_implication_agrees_with_the_lessons_own_formula(self):
        body = self.j("/api/v1/lessons/stereo-depth")[1]
        c = self.check_of("oak")["checks"][0]
        self.assertAlmostEqual(c["computed"], body["values"]["dd_maker"]["value"], places=9)

    def test_the_lessons_answer_carries_its_checks_for_the_sensor(self):
        self.assertEqual([c["verdict"] for c in self.j("/api/v1/lessons/echo-ranging")[1]["checks"]], ["agrees", "implies", "implies"])

    def test_a_sensor_no_lesson_covers_has_none(self):
        shutil.copytree(SENSORS / "ev3-us", self.sensors / "ghost-page")
        self.edit_page("ghost-page", lambda d: d.update(id="ghost-page"))
        body = self.check_of("ghost-page")
        self.assertEqual((body["lessons"], body["checks"]), ([], []))

    def test_the_sensor_answer_lists_the_lessons_that_cover_it_with_their_levels(self):
        x, d, r, _ = self.check_of("oak")["lessons"]
        self.assertEqual((d["id"], r["id"]), ("detections", "recognition"))
        self.assertEqual((x["id"], x["title"]), ("stereo-depth", "Stereo depth: from disparity to a point in space"))
        self.assertEqual([lv["id"] for lv in x["levels"]], ["basics", "uncertainty", "3d"])
        self.assertEqual([x["id"] for x in self.check_of("ev3-us")["lessons"]], ["echo-ranging"])

    def test_a_check_that_cannot_be_computed_says_so_and_does_not_break_the_page(self):
        self.edit_lesson("echo-ranging", lambda d: d["checks"][0]["inputs"]["c"].update(key="no_such_constant"))
        body = self.check_of("ev3-us")
        c = body["checks"][0]
        self.assertEqual((c["verdict"], c["fact"]), ("not_computed", "update_interval_ms_at_max_range"))
        self.assertIn("no_such_constant", c["error"])
        self.assertEqual(body["sensor"]["id"], "ev3-us")

    def test_a_broken_lesson_does_not_break_the_sensor_page(self):
        (self.lessons / "echo-ranging" / "lesson.json").write_text("{not json")
        body = self.check_of("ev3-us")
        self.assertEqual((body["lessons"], body["checks"]), ([], []))

    def test_the_sensor_answer_keeps_its_other_keys(self):
        body = self.check_of("oak")
        for k in ("catalog", "sensor", "stage", "kinds", "status", "badge", "units"):
            self.assertIn(k, body)


class Figures(unittest.TestCase):
    def test_significant_figures_of_a_fact(self):
        for v, n in ((15, 2), (250, 2), (100, 1), (14.6, 3), (0.05, 1), (2.5, 2), (40, 1), (0.075, 2), (73, 2)):
            self.assertEqual(V.sig_figs(v), n, v)

    def test_rounding_to_them_halves_go_up(self):
        for x, n, want in ((14.5773, 2, 15), (14.5, 2, 15), (14.5, 3, 14.5), (0.16217, 2, 0.16), (1234, 2, 1200), (0, 3, 0), (2.5, 1, 3)):
            self.assertEqual(V.round_sig(x, n), want, (x, n))

    def test_a_number_as_text(self):
        for v, u, want in ((432.4552, "px", "432.5 px"), (0.075, "m", "0.075 m"), (2, "%", "2 %"), (4, "1", "4"), (1021.164, "mm", "1021 mm"),
                           (299792458, "m/s", "299800000 m/s"), (0.00001234, "s", "0.00001234 s"), (-92.432, "mm", "-92.43 mm")):
            self.assertEqual(V.text(v, u), want, v)

    def test_the_real_lessons_lint_clean(self):
        self.assertEqual([str(p) for p in L.lint(LESSONS, SENSORS, REPO / "robots")], [])

    def test_the_echo_lessons_example_recomputes_the_ev3_figure(self):
        lesson = L.load_lesson(LESSONS / "echo-ranging")
        got = L.compute(lesson, lesson["examples"][0]["given"], L.load_constants(LESSONS / "constants.json"))
        self.assertAlmostEqual(got["t"], 2 * 2.5 / 343 * 1000, places=9)
        self.assertEqual(lesson["sensors"], ["ev3-us", "nxt-us"])
        self.assertEqual(copy.deepcopy(lesson["checks"][0])["agree"], "fact_precision")


if __name__ == "__main__":
    unittest.main()
