"""The angle of a one-distance sensor, the maker's and each robot's: which robots are listed, what is a width, and that nothing is guessed."""
import http.server
import json
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps" / "workshop" / "src"))
from outpost_workshop import api, carried  # noqa: E402
from runfile import installation  # noqa: E402


def lab(tmp: Path, *robots):
    f = tmp / "installation.json"
    f.write_text(json.dumps({"installation": 1, "data": str(tmp / "data"), "index": str(tmp / "index"), "state": str(tmp / "state"),
                             "robots": {r: {"registration": str(ROOT / "robots" / r / "registration.json")} for r in robots}}))
    return installation.load(f)


class Carried(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)

    def workshop(self, rows):
        units = self.tmp / "units.json"
        units.write_text("{}\n")
        return api.Workshop(ROOT / "sensors", units, carried=rows)

    def test_a_robot_is_listed_under_the_page_its_profile_names(self):
        rows = carried.of(lab(self.tmp, "bench-rig"))
        want = json.loads((ROOT / "robots" / "bench-rig" / "profile.json").read_text())["sensors"]["range"]
        self.assertEqual(list(rows), ["ev3-us"])
        row = rows["ev3-us"][0]
        self.assertEqual((row["robot"], row["entry"], row["sim"]["angle_deg"], row["sim"]["from"]), ("bench-rig", "range", want["fov_deg"], want["provenance"]["fov_deg"]))
        self.assertEqual(row["real"], row["sim"])

    def test_a_range_sensor_that_names_no_page_is_not_guessed(self):
        profile = json.loads((ROOT / "robots" / "ev3-track3r" / "profile.json").read_text())
        self.assertNotIn("sensor", profile["sensors"]["infrared"])
        self.assertEqual(carried.of(lab(self.tmp, "ev3-track3r")), {})

    def test_the_page_gives_the_makers_width_and_the_robots_apart(self):
        got = self.workshop(lambda: {"ev3-us": [{"robot": "r"}]}).sensor("ev3-us")["carried"]
        self.assertEqual([(m["key"], m["angle_deg"]) for m in got["maker"]], [("receive_beam_angle_deg", 90)])
        self.assertEqual(got["robots"], [{"robot": "r"}])

    def test_how_a_part_is_turned_is_not_a_width(self):
        w = self.workshop(None)
        self.assertIn("emitter_angle_deg", w.sensor("ev3-ir")["sensor"]["facts"])
        self.assertEqual(w.sensor("ev3-ir")["carried"], {"maker": [], "robots": []})

    def test_a_sensor_that_is_no_one_distance_sensor_has_none(self):
        self.assertIsNone(self.workshop(None).sensor("oak")["carried"])


WIDTH = [{"distance_m": 1.0, "side": "left", "last_seen_deg": 14.44, "first_lost_deg": 15.49, "gaps": []}]


class Benched(unittest.TestCase):
    """The newest width bench of a sensor, read through a stand-in Observatory: `runs` is {unit: [(key, session)]}, the newest first."""

    setUp = Carried.setUp

    def observatory(self, runs, status=200):
        asked = []
        full = {key: {"key": key, "started_at_ns": 5, "session": session} for rows in runs.values() for key, session in rows}

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                asked.append(self.path)
                url = urllib.parse.urlsplit(self.path)
                unit = urllib.parse.parse_qs(url.query).get("unit", [None])[0]
                doc = [{"key": key} for key, _ in runs.get(unit, [])] if url.path == "/api/v1/runs" else full[urllib.parse.unquote(url.path.removeprefix("/api/v1/runs/"))]
                body = json.dumps(doc).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_address[1]}", asked

    def width(self, observatory, units=None):
        f = self.tmp / "units.json"
        f.write_text(json.dumps(units or {}))
        return api.Workshop(ROOT / "sensors", f, observatory=observatory).sensor_width("ev3-us")

    def test_the_newest_width_bench_is_given_as_the_run_says_it(self):
        made = {"measures": "width", "mode": "sim", "bench": "b", "target_is": {"width_m": 0.2, "material": None}, "width": WIDTH, "notes": []}
        url, _ = self.observatory({"ev3-us-sim": [("bench-rig/s/dist", {"measures": "distance"}), ("bench-rig/s/new", made), ("bench-rig/s/old", {**made, "bench": "older"})]})
        got = self.width(url)
        self.assertEqual([(s["key"], s["unit"], s["robot"], s["bench"], s["width"], s["at_ns"]) for s in got["sessions"]], [("bench-rig/s/new", "ev3-us-sim", "bench-rig", "b", WIDTH, 5)])
        self.assertTrue(got["sessions"][0]["href"].startswith(url + "/web/three/#scene=s&run=bench-rig%2Fs%2Fnew"))

    def test_your_own_sensors_bench_is_beside_the_simulated_one(self):
        real = {"measures": "width", "mode": "real", "bench": "b", "width": WIDTH}
        url, asked = self.observatory({"My EV3": [("bench-rig/s/mine", real)]})
        got = self.width(url, {"My EV3": {"sensor": "ev3-us"}})
        self.assertEqual([(s["unit"], s["mode"]) for s in got["sessions"]], [("My EV3", "real")])
        self.assertEqual(len([a for a in asked if "/runs?" in a]), 2)

    def test_none_yet_no_observatory_and_one_that_fails_are_three_answers(self):
        url, _ = self.observatory({})
        self.assertEqual(self.width(url), {"sensor": "ev3-us", "sessions": [], "why": None})
        self.assertIn("no Observatory is named", self.width(None)["why"])
        broken, _ = self.observatory({}, status=500)
        with self.assertRaises(api.ApiError) as e:
            self.width(broken)
        self.assertEqual((e.exception.status, e.exception.code), (502, "observatory_unreachable"))

    def test_a_page_that_is_not_there_is_a_404(self):
        with self.assertRaises(api.ApiError) as e:
            api.Workshop(ROOT / "sensors", self.tmp / "none.json").sensor_width("nope")
        self.assertEqual(e.exception.status, 404)


if __name__ == "__main__":
    unittest.main()
