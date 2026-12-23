"""The LEGO sensors' views (ADR-0042's amendment of 2026-12-23): `legoview` over the real pages of the seven LEGO sensors, and the routes `GET /units/{label}/lego-view` and
`POST /units/{label}/lego-view`. Every number carries its mark; nothing is invented where the page gives too little (the NXT's page gives no beam angle). No reader, no browser."""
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

from outpost_workshop import api, legoview as L
from outpost_workshop.server import WorkshopServer

REPO = Path(__file__).resolve().parents[3]
SENSORS = REPO / "sensors"
PAGES = ("ev3-us", "nxt-us", "ev3-ir", "ev3-col", "nxt-col", "ev3-touch", "nxt-touch")


def page(sid):
    raw = json.loads((SENSORS / sid / "sensor.json").read_text())
    return {**raw, "kinds": [p["kind"] for p in raw["provides"]]}


def win(values, key, dt=0.05, start=100.0, valid=True):
    return [{"t": start + i * dt, "valid": valid, key: v} for i, v in enumerate(values)]


class TestWhichView(unittest.TestCase):
    def test_each_lego_page_has_its_view_and_a_page_with_another_driver_has_none(self):
        self.assertEqual({sid: L.view_of(page(sid)) for sid in PAGES},
                         {"ev3-us": "echo", "nxt-us": "echo", "ev3-ir": "proximity", "ev3-col": "light", "nxt-col": "light", "ev3-touch": "touch", "nxt-touch": "touch"})
        self.assertIsNone(L.view_of({**page("ev3-us"), "driver": "fake"}))
        self.assertIsNone(L.view_of(page("ev3-gyro")))

    def test_every_number_in_every_view_is_marked(self):
        def walk(node, path=""):
            if isinstance(node, dict):
                if "mark" in node:
                    self.assertIn(node["mark"], L.MARKS, path)
                    self.assertIn("value", node, path)
                for k, v in node.items():
                    walk(v, f"{path}.{k}")
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{path}[{i}]")
        for sid in PAGES:
            s = L.spec(page(sid))
            walk(s["facts"], sid)
            self.assertTrue(s["marks"] and s["poll"].startswith("as delivered through the gate"), sid)


class TestEcho(unittest.TestCase):
    def test_the_ev3_cone_is_2_m_wide_at_1_m_and_5_m_at_2_5_m_from_the_pages_90_degrees(self):
        f = L.spec(page("ev3-us"))["facts"]
        self.assertEqual((f["beam_angle_deg"]["value"], f["beam_angle_deg"]["mark"]), (90, "source"))
        self.assertEqual([(c["distance_m"], c["width_m"]) for c in f["cone"]], [(1.0, 2.0), (2.5, 5.0)])
        self.assertEqual((f["dead_zone_cm"]["value"], f["accuracy_cm"]["value"], f["resolution_cm"]["value"]), (3, 1, 0.1))
        self.assertIn("not a sharp edge", f["cone_why"])
        self.assertIn("narrower", f["cone_why"])

    def test_the_nxt_page_gives_no_angle_and_no_dead_zone_and_none_is_made_up(self):
        f = L.spec(page("nxt-us"))["facts"]
        self.assertEqual((f["beam_angle_deg"]["mark"], f["beam_angle_deg"]["value"], f["dead_zone_cm"]["mark"]), ("not_measured", None, "not_measured"))
        self.assertEqual((f["accuracy_cm"]["value"], f["accuracy_cm"]["why"]), (3, "page fact precision_cm"))
        self.assertEqual([c["width_m"] for c in f["cone"]], [None, None])
        out = L.compute(page("nxt-us"), {"window": win([100.0] * 3, "distance")})
        self.assertIsNone(out["cone_now"])

    def test_the_reading_is_shown_to_its_resolution_with_the_last_digit_apart_and_the_dead_zone_flagged(self):
        r = L.compute(page("ev3-us"), {"window": win([123.4], "distance")})["reading"]
        self.assertEqual((r["lead"], r["grey"], r["to_accuracy_cm"], r["inside_dead_zone"]), ("123.", "4", 1, False))
        self.assertEqual(r["cm"]["mark"], "measured")
        near = L.compute(page("ev3-us"), {"window": win([2.0], "distance")})["reading"]
        self.assertTrue(near["inside_dead_zone"])
        nxt = L.compute(page("nxt-us"), {"window": win([87.0], "distance")})["reading"]
        self.assertEqual((nxt["lead"], nxt["grey"]), ("87", ""))

    def test_warm_air_reads_short_8_4_cm_at_2_5_m_and_40_c(self):
        t = L.compute(page("ev3-us"), {"window": win([250.0], "distance"), "temperature_c": 40})["temperature"]
        self.assertEqual((t["speed_m_s"]["value"], t["error_cm"]["value"], t["true_cm"]["value"]), (354.7, 8.4, 258.4))
        self.assertEqual(t["corrects"]["mark"], "not_measured")
        self.assertEqual(L.compute(page("ev3-us"), {"window": win([250.0], "distance")})["temperature"]["error_cm"]["value"], 0.0)

    def test_the_cone_now_follows_the_reading(self):
        c = L.compute(page("ev3-us"), {"window": win([100.0], "distance")})["cone_now"]
        self.assertEqual((c["distance_m"], c["width_m"]["value"], c["width_m"]["mark"]), (1.0, 2.0, "derived"))

    def test_no_valid_reading_gives_no_reading_and_says_how_many_were_seen(self):
        out = L.compute(page("ev3-us"), {"window": win([None] * 4, "distance", valid=False)})
        self.assertEqual((out["reading"], out["cone_now"], out["seen"]["valid"], out["seen"]["of"]), (None, None, 0, 4))

    def test_a_body_that_is_not_a_view_request_is_refused_saying_why(self):
        for body, text in (([], "JSON object"), ({"window": "x"}, "window"), ({"window": [], "temperature_c": 900}, "temperature_c"), ({"window": [{}] * 5001}, "5000")):
            with self.subTest(body), self.assertRaisesRegex(ValueError, text):
                L.compute(page("ev3-us"), body)


class TestProximity(unittest.TestCase):
    def test_100_is_far_or_absent_and_another_level_is_a_level_not_a_distance(self):
        far = L.compute(page("ev3-ir"), {"window": win([100.0], "proximity")})["level"]
        self.assertEqual((far["far_or_absent"], far["says"]), (True, "far or absent"))
        near = L.compute(page("ev3-ir"), {"window": win([37.0], "proximity")})["level"]
        self.assertEqual((near["far_or_absent"], near["says"], near["value"]["mark"]), (False, "a level, not a distance", "measured"))

    def test_an_object_moves_15_mm_between_readings_at_0_3_m_s_and_the_interval_seen_is_the_polls(self):
        out = L.compute(page("ev3-ir"), {"window": win([50.0] * 10, "proximity", dt=0.05)})
        self.assertEqual(out["moved_mm"]["maker"]["value"], 15.0)
        self.assertEqual((out["interval"]["value"], out["interval"]["mark"]), (50.0, "measured"))
        self.assertIn("as delivered through the gate", out["interval"]["why"])
        self.assertEqual(out["moved_mm"]["delivered"]["value"], 15.0)
        fast = L.compute(page("ev3-ir"), {"window": win([50.0] * 10, "proximity", dt=0.1), "speed_m_s": 0.5})
        self.assertEqual((fast["moved_mm"]["delivered"]["value"], fast["speed_m_s"]["mark"]), (50.0, "example"))

    def test_with_too_few_readings_the_interval_is_not_measured(self):
        out = L.compute(page("ev3-ir"), {"window": win([50.0], "proximity")})
        self.assertEqual((out["interval"]["mark"], out["moved_mm"]["delivered"]["mark"]), ("not_measured", "not_measured"))

    def test_the_bench_is_not_built_and_the_dark_target_reads_like_the_light_one_from_0_35_of_the_distance(self):
        b = L.spec(page("ev3-ir"))["facts"]["bench"]
        self.assertEqual((b["same_reading_distance_ratio"], b["measured"]["mark"]), (0.354, "not_measured"))


class TestLight(unittest.TestCase):
    def test_three_times_the_height_is_one_part_in_nine_of_the_light(self):
        h = L.compute(page("ev3-col"), {"window": win([50.0], "reflected")})["heights"]
        self.assertEqual((h["ideal_share"]["value"], h["ideal_share"]["mark"], h["a_mm"]["mark"]), (11.1, "derived", "assumed"))
        self.assertEqual(h["curve"][0]["share"], 100.0)
        self.assertNotIn("measured_share", h)

    def test_the_kept_readings_at_two_heights_give_the_measured_share(self):
        h = L.compute(page("ev3-col"), {"window": [], "height_a": {"value": 60.0}, "height_b": {"value": 9.0}})["heights"]
        self.assertEqual(h["measured_share"], {"value": 15.0, "mark": "measured", "unit": "%", "why": "the kept reading at b over the one at a"})

    def test_lights_on_and_off_are_compared_with_the_spread_and_each_statement(self):
        out = L.compute(page("ev3-col"), {"window": [], "lights_on": {"value": 52.0, "spread": 1.0}, "lights_off": {"value": 40.0, "spread": 1.0}})["lights"]
        self.assertEqual((out["difference"]["value"], out["agrees_with"].split(":")[0]), (12.0, "the help page"))
        same = L.compute(page("ev3-col"), {"window": [], "lights_on": {"value": 40.5, "spread": 1.0}, "lights_off": {"value": 40.0, "spread": 1.0}})["lights"]
        self.assertTrue(same["agrees_with"].startswith("the kit"))
        self.assertIsNone(L.compute(page("ev3-col"), {"window": []})["lights"])

    def test_the_lessons_calibration_example_goes_stale_when_the_room_light_moves_10(self):
        c = L.compute(page("ev3-col"), {"window": []})["calibration"]
        self.assertEqual((c["calibrated"]["value"], c["after_shift"]["value"], c["stale"], c["surface"]["mark"]), (50.0, 65.6, True, "example"))

    def test_the_operators_own_references_replace_the_example_and_the_black_read_again_judges_the_stale_flag(self):
        body = {"window": [], "black": {"value": 5.0, "spread": 1.0}, "white": {"value": 85.0}, "surface": {"value": 45.0}, "black_again": {"value": 11.0, "spread": 1.0}}
        c = L.compute(page("ev3-col"), body)["calibration"]
        self.assertEqual((c["calibrated"]["value"], c["surface"]["mark"], c["black_again"]["stale"], c["black_again"]["moved"]["value"]), (50.0, "measured", True, 6.0))
        body["black_again"] = {"value": 5.5, "spread": 0.0}
        self.assertFalse(L.compute(page("ev3-col"), body)["calibration"]["black_again"]["stale"])

    def test_the_two_statements_are_lego_s_own_sentences_from_the_page_and_the_nxt_page_has_neither(self):
        f = L.spec(page("ev3-col"))["facts"]
        self.assertEqual((f["kit_says"]["mark"], f["kit_says"]["value"]), ("source", "The sensor automatically cancels out any backlight."))
        self.assertEqual(f["help_says"]["mark"], "source")
        self.assertIn("plus any lights in the room", f["help_says"]["value"])
        n = L.spec(page("nxt-col"))["facts"]
        self.assertEqual((n["kit_says"]["mark"], n["help_says"]["mark"], n["kit_says"]["value"]), ("not_measured", "not_measured", None))

    def test_the_ambient_level_is_not_measured_because_the_gate_reads_one_mode(self):
        self.assertEqual(L.spec(page("ev3-col"))["facts"]["ambient"]["mark"], "not_measured")


class TestTouch(unittest.TestCase):
    def press(self, dt=0.05):
        pattern = [0, 0, 1, 1, 1, 0, 0, 1, 0, 0]
        return win(pattern, "pressed", dt=dt)

    def test_the_edges_are_those_of_the_polled_state_with_the_press_lengths(self):
        out = L.compute(page("ev3-touch"), {"window": self.press()})
        self.assertEqual(out["edges"], [{"t_ms": 0, "to": "closed"}, {"t_ms": 150, "to": "open"}, {"t_ms": 250, "to": "closed"}, {"t_ms": 300, "to": "open"}])
        self.assertEqual([p["length_ms"] for p in out["presses"]], [150, 50])
        self.assertEqual(out["poll"]["value"], 50.0)

    def test_a_tap_shorter_than_the_loop_is_seen_by_pressed_in_proportion_and_always_kept_by_bumped(self):
        pb = L.compute(page("ev3-touch"), {"window": self.press(), "loop_ms": 500})["pressed_bumped"]
        self.assertEqual((pb["tap_ms"]["value"], pb["pressed_seen_pct"]["value"], pb["bumped_kept_pct"]["value"], pb["edges_in_log"]), (50, 10.0, 100.0, 4))
        none = L.compute(page("ev3-touch"), {"window": []})["pressed_bumped"]
        self.assertEqual((none["tap_ms"]["mark"], none["tap_ms"]["value"], none["pressed_seen_pct"]["value"]), ("assumed", 80.0, 16.0))
        self.assertEqual(L.compute(page("ev3-touch"), {"window": [], "loop_ms": 1})["pressed_bumped"]["pressed_seen_pct"]["value"], 100.0)

    def test_a_debounce_window_merges_closings_nearer_than_it_and_bounds_the_press_rate(self):
        d = L.compute(page("ev3-touch"), {"window": self.press(dt=0.05), "debounce_ms": 10})["debounce"]
        self.assertEqual((d["presses_counted"], d["most_cycles_per_s"]["value"]), (2, 50.0))
        wide = L.compute(page("ev3-touch"), {"window": self.press(dt=0.05), "debounce_ms": 200})["debounce"]
        self.assertEqual(wide["presses_counted"], 1)

    def test_no_bounce_is_claimed_the_gate_gives_the_polled_state(self):
        f = L.spec(page("ev3-touch"))["facts"]
        self.assertEqual((f["bounce"]["mark"], f["bounce"]["value"]), ("not_measured", None))
        self.assertEqual(len(f["example_press"]), 7)


class Served(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        root = Path(d.name)
        sensors = root / "sensors"
        for sid in ("ev3-us", "ev3-gyro", "oak"):
            shutil.copytree(SENSORS / sid, sensors / sid)
        unit = lambda sensor, label: {"sensor": sensor, "serial": None, "hardware_revision": None, "firmware": None, "where": {"robot": "bench", "port": "4"}, "since": "2026-12-23",
                                      "acquired": None, "status": "ok", "history": [], "calibration": {}, "notes": ""}
        (root / "units.json").write_text(json.dumps({"US-1": unit("ev3-us", "US-1"), "GYRO-1": unit("ev3-gyro", "GYRO-1"), "OAK-1": unit("oak", "OAK-1")}))
        self.server = WorkshopServer(0, api.Workshop(sensors, root / "units.json"))
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"

    def call(self, path, body=None):
        req = urllib.request.Request(self.base + path, method="GET" if body is None else "POST", data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())


class TestRoutes(Served):
    def test_get_gives_the_unit_pages_facts_with_their_marks(self):
        status, body = self.call("/api/v1/units/US-1/lego-view")
        self.assertEqual((status, body["view"], body["sensor"]), (200, "echo", "ev3-us"))
        self.assertEqual(body["facts"]["beam_angle_deg"]["mark"], "source")

    def test_post_gives_the_numbers_of_the_window(self):
        status, body = self.call("/api/v1/units/US-1/lego-view", {"window": win([123.4], "distance")})
        self.assertEqual((status, body["reading"]["lead"], body["reading"]["grey"]), (200, "123.", "4"))

    def test_a_unit_whose_page_has_no_lego_view_is_refused_by_name(self):
        for label in ("GYRO-1", "OAK-1"):
            status, body = self.call(f"/api/v1/units/{label}/lego-view")
            self.assertEqual((status, body["error"]["code"]), (404, "no_view"), label)

    def test_a_bad_body_is_a_400_with_the_reason_and_an_unknown_unit_a_404(self):
        status, body = self.call("/api/v1/units/US-1/lego-view", {"window": "x"})
        self.assertEqual((status, body["error"]["code"]), (400, "bad_request"))
        self.assertIn("window", body["error"]["message"])
        self.assertEqual(self.call("/api/v1/units/NOPE/lego-view")[0], 404)


if __name__ == "__main__":
    unittest.main()


class FakeLegoReader:
    """A reader the way the host service starts one for a robot: named for the robot, its device the robot's gate, `streams.list` giving its ports as telemetry."""

    def __init__(self, ports, name="bench"):
        import socketserver

        outer = self
        self.name = name

        class H(socketserver.StreamRequestHandler):
            def handle(h):
                for line in h.rfile:
                    req = json.loads(line)
                    result = {"hello": {"protocol": "outpost-sensor", "contract": 1, "version": "0.1.0"},
                              "devices.list": [{"identity": {"maker": "LEGO", "model": "sensors on ev3-gate's gate", "serial": "127.0.0.1:8001", "firmware": "0"}, "link": {"kind": "gate", "address": "127.0.0.1:8001"},
                                                "name": outer.name, "ws_port": 9}],
                              "streams.list": {"offered": [{"name": s["stream"], "kind": s["kind"], "width": 0, "height": 0, "fps": 20, "encoding": "outpost.Reading"} for s in ports.values()],
                                               "active": [], "telemetry": {"gate": "ev3-gate", "ports": {p: {"kind": s["ours"], "stream": s["stream"]} for p, s in ports.items()}, "left_out": {}}},
                              "calibration.read": {"calibration": {}, "sha256": None}}.get(req["method"])
                    reply = {"result": result} if result is not None else {"error": {"code": -32601, "message": "no"}}
                    h.wfile.write(json.dumps({"jsonrpc": "2.0", "id": req["id"], **reply}).encode() + b"\n")

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.port = self.server.server_address[1]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


PORTS = {"4": {"stream": "range4", "kind": "range", "ours": "ultrasonic"}, "3": {"stream": "colour3", "kind": "colour", "ours": "colour"}}


class TestLiveByPort(unittest.TestCase):
    """A LEGO sensor has no serial: its unit (the units file's `where {robot, port}`, confirmed by the operator by the label on it) is found on the reader named for its robot, by the
    stream the reader has on that port (ADR-0042's amendment of 2026-12-23)."""

    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        root = Path(d.name)
        sensors = root / "sensors"
        for sid in ("ev3-us", "ev3-col", "ev3-touch", "ev3-gyro"):
            shutil.copytree(SENSORS / sid, sensors / sid)
        unit = lambda sensor, robot, port: {"sensor": sensor, "serial": None, "hardware_revision": None, "firmware": None, "where": {"robot": robot, "port": port}, "since": "2026-12-23",
                                            "acquired": None, "status": "ok", "history": [], "calibration": {}, "notes": ""}
        (root / "units.json").write_text(json.dumps({"US-1": unit("ev3-us", "bench", "4"), "COL-1": unit("ev3-col", "bench", "3"), "COL-2": unit("ev3-col", "bench", "2"), "US-2": unit("ev3-us", "other", "4"),
                                                      "TOUCH-1": unit("ev3-touch", "bench", "4"), "GYRO-1": unit("ev3-gyro", "bench", "4")}))
        self.reader = FakeLegoReader(PORTS)
        self.addCleanup(self.reader.close)
        self.w = api.Workshop(sensors, root / "units.json", {"bench": ("127.0.0.1", self.reader.port)})
        self.addCleanup(self.w.close)

    def test_a_unit_with_no_serial_is_live_on_the_reader_named_for_its_robot_whose_stream_is_on_its_port(self):
        live = self.w.live("US-1")
        self.assertEqual((live["state"], live["reader"]["name"], live["reader"]["stream"], live["reader"]["matched_by"]), ("live", "bench", "range4", "port"))
        self.assertEqual(live["reader"]["device"]["identity"]["maker"], "LEGO")
        self.assertEqual(self.w.live("COL-1")["reader"]["stream"], "colour3")

    def test_the_kind_of_the_port_must_be_the_pages_and_the_robot_the_readers(self):
        for label in ("COL-2", "US-2", "TOUCH-1", "GYRO-1"):
            live = self.w.live(label)
            self.assertEqual((live["state"], live["reader"]), ("no_reader", None), label)
        self.assertIn("port", self.w.live("COL-2")["why"])

    def test_the_inventorys_live_column_says_the_same(self):
        self.w.live_check()
        self.assertEqual({u["label"]: u["live"] for u in self.w.units_list()["units"]},
                         {"US-1": "live", "COL-1": "live", "COL-2": "no_reader", "US-2": "no_reader", "TOUCH-1": "no_reader", "GYRO-1": "no_reader"})

    def test_a_unit_with_a_serial_is_still_matched_by_serial_alone(self):
        raw = json.loads((Path(self.w.units_file)).read_text())
        raw["US-1"]["serial"] = "SN-1"
        Path(self.w.units_file).write_text(json.dumps(raw))
        self.assertEqual(self.w.live("US-1")["state"], "no_reader")
