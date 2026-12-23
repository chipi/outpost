"""The inertial view's numbers of a unit (the operator's answer 9 of 2026-12-23): `GET` and `POST /units/{label}/imu-view`, the inertial lesson's own formulas over the sensor page's facts and, with
the samples the page sends (a window the operator marked as still): the integrated angle of each axis against the assumed bias, the bias and the noise of the window, the gravity check, the
saturation against the range, and the unit's orientation beside the raw integration. A panel with no data says what it needs. Standard library only, over temporary copies of `sensors/` and `lessons/`."""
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
DPS = math.degrees(1)   # a rad/s in deg/s


def still(seconds=10, hz=100, bias_dps=(0.2, -0.1, 0.1), accel=(0.0, 0.0, 9.81), noise=0.0, quaternion=None):
    """Samples [t, wx, wy, wz, ax, ay, az (, qx, qy, qz, qw)] of a unit held still: the gyro reads its bias (in rad/s) plus a +/- `noise` (deg/s) square wave, the accelerometer gravity."""
    out = []
    for i in range(int(seconds * hz) + 1):
        t = i / hz
        n = noise * (1 if i % 2 else -1)
        w = [(b + n) / DPS for b in bias_dps]
        row = [t, *w, *accel]
        if quaternion:
            row += quaternion(t)
        out.append(row)
    return out


class Imu(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.sensors = self.root / "sensors"
        for sid in ("imu", "iphone15pro", "ev3-gyro", "lidar"):
            shutil.copytree(REPO / "sensors" / sid, self.sensors / sid)
        base = json.loads(FIXTURE_UNITS.read_text())["OAK-1"]
        plain = {k: v for k, v in base.items() if k != "factory_calibration"}
        self.units = {"PHONE-1": {**plain, "sensor": "iphone15pro", "serial": "P1"}, "IMU-1": {**plain, "sensor": "imu", "serial": "I1"},
                      "GYRO-1": {**plain, "sensor": "ev3-gyro", "serial": "G1"}, "LIDAR-1": {**plain, "sensor": "lidar", "serial": "L1"}}
        (self.root / "units.json").write_text(json.dumps(self.units))
        self.server = WorkshopServer(0, api.Workshop(self.sensors, self.root / "units.json", lessons=REPO / "lessons"))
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

    def view(self, unit="PHONE-1", samples=None, **more):
        s, a = self.j(f"/units/{unit}/imu-view", None if samples is None else {"samples": samples, **more})
        self.assertEqual(s, 200, a)
        return a


class Assumed(Imu):
    def test_the_assumed_bias_is_a_tenth_of_a_degree_a_second_labelled_assumed_with_the_lessons_errors(self):
        a = self.view()
        self.assertTrue(a["available"])
        self.assertEqual((a["unit"], a["sensor"], a["lesson"]), ("PHONE-1", "iphone15pro", "inertial"))
        b = a["assumed"]["bias_dps"]
        self.assertEqual((b["value"], b["label"]), (0.1, "assumed"))
        self.assertIn("no maker", b["why"])
        self.assertEqual([(e["t_s"], round(e["deg"], 6)) for e in a["assumed"]["errors"]], [(10, 1.0), (60, 6.0), (600, 60.0)])

    def test_a_bias_the_request_sets_stays_assumed_and_says_it_was_set(self):
        a = self.view(samples=still(2), bias_dps=0.5)
        self.assertEqual((a["assumed"]["bias_dps"]["value"], a["assumed"]["bias_dps"]["label"]), (0.5, "assumed"))
        self.assertEqual([round(e["deg"], 6) for e in a["assumed"]["errors"]], [5.0, 30.0, 300.0])
        self.assertIn("set by the request", a["assumed"]["bias_dps"]["why"])

    def test_every_panel_without_samples_says_what_it_needs_and_no_number_is_made_up(self):
        p = self.view()["panels"]
        self.assertEqual({k: v["state"] for k, v in p.items()}, {"drift": "no_data", "bias": "no_data", "gravity": "no_data", "noise_bias": "no_data", "fusion": "no_data", "saturation": "no_data"})
        self.assertIn("still window", p["drift"]["needs"])
        self.assertIn("range", p["saturation"]["needs"])


class Window(Imu):
    def test_the_bias_of_a_still_window_is_the_mean_rate_of_each_axis_and_its_spread_the_noise(self):
        a = self.view(samples=still(10, noise=0.05))
        b = a["bias"]
        self.assertEqual(b["label"], "measured")
        for ax, mean in zip("xyz", (0.2, -0.1, 0.1)):
            self.assertAlmostEqual(b["axes"][ax]["mean_dps"], mean, places=3)
            self.assertAlmostEqual(b["axes"][ax]["std_dps"], 0.05, places=3)
        self.assertEqual(b["headline"]["axis"], "x")
        mean = 0.2 - 0.05 / 1001   # the square wave of the noise has one more low sample than high ones in 1001 samples
        self.assertAlmostEqual(b["headline"]["mean_dps"], mean, delta=mean * 1e-6)
        self.assertAlmostEqual(b["headline"]["error_1min_deg"], mean * 60, delta=mean * 60 * 1e-6)
        self.assertAlmostEqual(b["headline"]["error_10min_deg"], mean * 600, delta=mean * 600 * 1e-6)
        self.assertEqual(a["window"]["n"], 1001)
        self.assertAlmostEqual(a["window"]["seconds"], 10, places=6)
        self.assertAlmostEqual(a["window"]["rate_hz"], 100, places=6)
        self.assertEqual(a["panels"]["bias"]["state"], "data")

    def test_only_the_windows_mean_and_spread_are_measured_what_follows_from_them_is_derived(self):
        a = self.view(samples=still(10, noise=0.05))
        h = a["bias"]["headline"]
        self.assertEqual(h["labels"]["mean_dps"], "measured")
        self.assertEqual(h["labels"]["std_dps"], "measured")
        for k in ("error_1min_deg", "error_10min_deg", "walk_1min_deg", "walk_10min_deg"):
            self.assertEqual(h["labels"][k], "derived", k)
        self.assertIn("window's bias", h["whys"]["error_1min_deg"])
        self.assertIn("window's spread", h["whys"]["walk_1min_deg"])
        self.assertEqual(a["noise_bias"]["label"], "derived")
        self.assertIn("window's", a["noise_bias"]["why"])
        self.assertEqual(a["bias"]["label"], "measured")   # the axes' means and spreads

    def test_the_noise_walk_after_a_minute_is_the_lessons_sigma_times_root_of_period_and_time(self):
        a = self.view(samples=still(10, noise=0.05))
        w = a["bias"]["headline"]["walk_1min_deg"]
        self.assertAlmostEqual(w, a["bias"]["axes"]["x"]["std_dps"] * math.sqrt(0.01 * 60), places=6)

    def test_the_integrated_angle_is_the_rate_added_up_a_straight_line_from_zero(self):
        a = self.view(samples=still(10))
        x = a["drift"]["axes"]["x"]
        self.assertEqual(x["points"][0], [0, 0])
        self.assertAlmostEqual(x["points"][-1][0], 10, places=6)
        self.assertAlmostEqual(x["points"][-1][1], 2.0, places=3)
        self.assertAlmostEqual(x["end_deg"], 2.0, places=3)
        self.assertLessEqual(len(x["points"]), 200)
        self.assertEqual(a["drift"]["label"], "measured")
        self.assertEqual(a["drift"]["assumed_line"], [[0, 0], [10, 1.0]])

    def test_gravity_at_rest_is_checked_against_the_standard_and_flagged_when_far_off(self):
        g = self.view(samples=still(2, accel=(0, 0, 9.81)))["gravity"]
        self.assertAlmostEqual(g["mean_ms2"], 9.81, places=6)
        self.assertEqual((g["expected_ms2"]["value"], g["expected_ms2"]["label"], g["expected_ms2"]["key"]), (9.80665, "source", "standard_gravity"))
        self.assertAlmostEqual(g["deviation_pct"], (9.81 - 9.80665) / 9.80665 * 100, places=6)
        self.assertEqual(g["level"], "ok")
        self.assertEqual(g["tolerance_pct"]["label"], "assumed")
        off = self.view(samples=still(2, accel=(0, 0, 98.1)))["gravity"]
        self.assertEqual(off["level"], "warning")
        self.assertIn("unit", off["note"])
        tilted = self.view(samples=still(2, accel=(9.81 * math.sin(0.5), 0, 9.81 * math.cos(0.5))))["gravity"]
        self.assertEqual(tilted["level"], "ok")   # the length is the same whatever the tilt

    def test_a_bad_window_is_a_400(self):
        for body in ({"samples": []}, {"samples": [[0, 0, 0, 0, 0, 0, 0]]}, {"samples": [[0, 1, 2]] * 3}, {"samples": [[1] * 7, [0] * 7]}, {"samples": "x"}, {"bias_dps": 1}, {"samples": still(1), "bias_dps": -1}):
            self.assertEqual(self.j("/units/PHONE-1/imu-view", body)[0], 400, body)

    def test_a_window_too_long_is_refused(self):
        self.assertEqual(self.j("/units/PHONE-1/imu-view", {"samples": still(200, 100)[:6001]})[0], 400)


class Judged(Imu):
    """The API judges the window before it gives a bias: a unit that was turning has no bias, and a zero spread is no noise (the coordinator, 2026-12-23)."""

    def test_a_window_the_unit_turned_in_is_not_still_and_gives_no_bias_drift_or_noise(self):
        a = self.view(samples=still(10, bias_dps=(0, 0, 28.6)))
        self.assertFalse(a["still"]["is_still"])
        self.assertAlmostEqual(a["still"]["turned_dps"], 28.6, places=1)
        self.assertIn("not still: the unit turned at 28.6", a["still"]["verdict"])
        self.assertIn("deg/s during the window", a["still"]["verdict"])
        for k in ("bias", "drift", "noise_bias", "gravity"):
            self.assertEqual(a[k]["state"], "not_still", k)
            self.assertEqual(set(a[k]), {"state", "why", "label"}, k)
            self.assertEqual(a["panels"][k]["state"], "not_still")
        self.assertEqual(a["fusion"]["state"], "no_data")   # the phone sent no orientation in this window: not a stillness matter
        self.assertIsNotNone(a["saturation"]["max_abs_dps"])   # the rate against the range needs no still unit

    def test_a_noisy_window_is_not_still_either(self):
        a = self.view(samples=still(10, bias_dps=(0, 0, 0), noise=4.0))
        self.assertFalse(a["still"]["is_still"])
        self.assertIn("spread", a["still"]["verdict"])
        self.assertEqual(a["bias"]["state"], "not_still")

    def test_the_still_threshold_is_stated_and_assumed(self):
        t = self.view(samples=still(2))["still"]
        self.assertTrue(t["is_still"])
        self.assertEqual((t["mean_limit_dps"]["value"], t["mean_limit_dps"]["label"]), (1.0, "assumed"))
        self.assertEqual((t["spread_limit_dps"]["value"], t["spread_limit_dps"]["label"]), (1.0, "assumed"))

    def test_a_zero_spread_is_no_noise_and_gives_no_outdoes_after_number(self):
        a = self.view(samples=still(10, noise=0.0))
        h = a["bias"]["headline"]
        self.assertIs(h["noise_measurable"], False)
        self.assertEqual(h["std_dps"], 0)
        self.assertIsNone(h["walk_1min_deg"])
        self.assertIsNone(h["walk_10min_deg"])
        self.assertIsNone(a["noise_bias"]["bias_dominates_after_s"])
        self.assertEqual(a["noise_bias"]["why"], "noise not measurable: zero spread (a simulated source?)")
        self.assertEqual(a["bias"]["headline"]["noise_why"], "noise not measurable: zero spread (a simulated source?)")
        self.assertAlmostEqual(h["error_1min_deg"], 12.0, places=1)   # the bias itself is still a number

    def test_a_measurable_spread_keeps_its_numbers(self):
        h = self.view(samples=still(10, noise=0.05))["bias"]["headline"]
        self.assertIs(h["noise_measurable"], True)
        self.assertIsNotNone(h["walk_1min_deg"])


class Saturation(Imu):
    def test_the_phone_states_no_range_so_the_panel_says_so_and_nothing_is_invented(self):
        s = self.view(samples=still(2))["saturation"]
        self.assertIsNone(s["range_dps"])
        self.assertIn("Apple", s["why"])
        self.assertAlmostEqual(s["max_abs_dps"], math.sqrt(0.2**2 + 0.1**2 + 0.1**2) , places=2)
        self.assertIsNone(s["reached"])

    def test_a_pages_range_is_the_makers_and_a_rate_that_reaches_it_is_flagged(self):
        fast = still(2, bias_dps=(2100, 0, 0))
        s = self.view("IMU-1", fast)["saturation"]
        self.assertEqual((s["range_dps"]["value"], s["range_dps"]["label"], s["range_dps"]["key"]), (2000, "source", "gyroscope_range_dps"))
        self.assertTrue(s["reached"])
        self.assertEqual(s["samples_at_range"], 201)
        e = self.view("GYRO-1", still(2, bias_dps=(100, 0, 0)))["saturation"]
        self.assertEqual((e["range_dps"]["value"], e["range_dps"]["key"]), (440, "rate_max_dps"))
        self.assertFalse(e["reached"])


class Fusion(Imu):
    @staticmethod
    def turning(t):
        a = 0.5 * t   # radians about z, the gyro reading 0.5 rad/s
        return [0.0, 0.0, math.sin(a / 2), math.cos(a / 2)]

    def test_the_orientation_beside_the_raw_integration_of_the_gyro_and_how_far_they_have_come_apart(self):
        samples = still(10, bias_dps=(0, 0, 0.5 * DPS * 1.02), quaternion=self.turning)   # the raw rate is 2 % too fast: the raw angle runs ahead of the orientation
        f = self.view(samples=samples)["fusion"]
        self.assertEqual(f["state"], "data")
        self.assertAlmostEqual(f["raw"][-1][1], 0.5 * DPS * 1.02 * 10, places=1)
        self.assertAlmostEqual(f["orientation"][-1][1], 0.5 * DPS * 10, places=1)
        self.assertAlmostEqual(f["separation_deg"], 0.5 * DPS * 10 * 0.02, places=1)
        self.assertEqual(f["label"], "measured")
        self.assertIn("angle", f["what"])

    def test_without_an_orientation_in_the_window_the_panel_says_what_it_needs(self):
        f = self.view(samples=still(2))["fusion"]
        self.assertEqual(f["state"], "no_data")
        self.assertIn("orientation", f["needs"])

    def test_the_imu_pages_fused_figures_are_the_makers_with_the_lessons_crossing_times(self):
        m = self.view("IMU-1")["maker_fusion"]
        self.assertEqual((m["rot_dyn_deg"]["value"], m["rot_dyn_deg"]["label"]), (3.5, "source"))
        self.assertAlmostEqual(m["t_cross_s"], 35, places=6)
        self.assertAlmostEqual(m["t_cross_typ_s"], 50, places=6)
        self.assertAlmostEqual(m["t_game_s"], 420, places=6)
        self.assertEqual(m["label"], "derived")
        self.assertIsNone(self.view("PHONE-1")["maker_fusion"])


class NoReaderYet(Imu):
    def test_the_bno085_has_no_driver_and_each_panel_says_so(self):
        p = self.view("IMU-1")["panels"]
        self.assertTrue(all(v["state"] == "no_data" for v in p.values()))
        self.assertIn("BNO085 driver", p["drift"]["needs"])
        self.assertIn("BNO085 driver", p["fusion"]["needs"])

    def test_the_ev3_gyro_needs_its_rate_through_the_connector_and_shows_the_reset_budget(self):
        a = self.view("GYRO-1")
        self.assertIn("connector", a["panels"]["drift"]["needs"])
        self.assertIn("reset", a["panels"]["saturation"]["needs"] + a["ev3"]["why"])
        self.assertEqual((a["ev3"]["accuracy_deg"]["value"], a["ev3"]["span_deg"]["value"]), (3, 90))
        self.assertAlmostEqual(a["ev3"]["budget_s"], 30, places=6)
        self.assertEqual(a["ev3"]["time_since_reset"]["state"], "no_data")
        self.assertTrue(a["ev3"]["why"].endswith("."), a["ev3"]["why"])   # the page puts a sentence of its own after it
        self.assertIsNone(self.view("PHONE-1")["ev3"])


class Elsewhere(Imu):
    def test_a_unit_of_another_sensor_is_available_false_a_200(self):
        a = self.view("LIDAR-1")
        self.assertFalse(a["available"])
        self.assertIn("inertial", a["why"])

    def test_an_unknown_unit_is_a_404(self):
        self.assertEqual(self.j("/units/NOPE/imu-view")[0], 404)


if __name__ == "__main__":
    unittest.main()
