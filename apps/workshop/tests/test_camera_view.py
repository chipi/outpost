"""The camera image view's numbers of a colour camera's unit (the operator's answer 11 of 2026-12-23): `GET /units/{label}/camera-view`, the camera-image lesson's own formulas over the
sensor page's facts. The patch of scene one pixel covers (the page multiplies the metre coefficient by the depth under the pointer), and the motion blur from the frame's exposure time and
an assumed speed. The two-camera comparison is not built, by the operator's answer. Standard library only, over temporary copies of the real `sensors/` and `lessons/`."""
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
F640 = 640 / (2 * math.tan(math.radians(69) / 2))   # the lesson's `W / (2 * tan(radians(hfov) / 2))` at 640 px, the OAK's and the D435f's colour field of view being 69 degrees
F_PHONE = 640 * 24 / (43.27 * (4 / 3) / math.sqrt(1 + (4 / 3) ** 2))   # the lesson's `W_p * focal / frame` at 640 px: Apple's 24 mm read as a 35 mm equivalent by the diagonal (an assumption)


class Camera(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.sensors = self.root / "sensors"
        for sid in ("oak", "d435", "iphone15pro", "lidar"):
            shutil.copytree(REPO / "sensors" / sid, self.sensors / sid)
        units = json.loads(FIXTURE_UNITS.read_text())
        plain = {k: v for k, v in units["OAK-1"].items() if k != "factory_calibration"}
        units["PHONE-1"] = {**plain, "sensor": "iphone15pro", "serial": "P1"}
        units["LIDAR-1"] = {**plain, "sensor": "lidar", "serial": "L1"}
        (self.root / "units.json").write_text(json.dumps(units))
        (self.root / "oakd-lite-calibration.json").write_bytes(b"{}")
        self.server = WorkshopServer(0, api.Workshop(self.sensors, self.root / "units.json", lessons=REPO / "lessons"))
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"

    def call(self, path):
        try:
            with urllib.request.urlopen(self.base + "/api/v1" + path) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def view(self, query="?width=640", unit="OAK-1"):
        s, a = self.call(f"/units/{unit}/camera-view{query}")
        self.assertEqual(s, 200, a)
        return a


class Footprint(Camera):
    def test_the_oak_and_the_d435f_give_f_from_the_makers_field_of_view_and_the_streams_width(self):
        for unit in ("OAK-1", "D435F-1"):
            a = self.view(unit=unit)
            self.assertTrue(a["available"])
            self.assertEqual((a["lesson"], a["width_px"]), ("camera-image", 640))
            self.assertAlmostEqual(a["f"]["px"], F640, places=9)
            self.assertEqual((a["f"]["label"], a["f"]["hfov_deg"]["value"], a["f"]["hfov_deg"]["label"]), ("derived", 69, "source"))
            self.assertAlmostEqual(a["footprint"]["mm_per_m"], 1000 / F640, places=9)   # the lesson's `d1 * one / f` for 1 m, in mm
            self.assertEqual(a["footprint"]["label"], "derived")

    def test_the_footprint_at_the_lessons_three_distances_is_the_apis_not_the_pages(self):
        a = self.view()
        self.assertEqual([e["z_m"] for e in a["footprint"]["examples"]], [1, 2, 4])
        self.assertAlmostEqual(a["footprint"]["examples"][2]["mm"], 4000 / F640, places=9)

    def test_the_phones_f_is_the_lessons_assumption_chain_at_the_streams_width(self):
        a = self.view(unit="PHONE-1")
        self.assertAlmostEqual(a["f"]["px"], F_PHONE, places=9)
        self.assertEqual(a["f"]["label"], "assumed")
        self.assertIn("35", a["f"]["why"])   # the 24 mm read as an equivalent focal length: the lesson's own assumption
        self.assertAlmostEqual(a["footprint"]["mm_per_m"], 1000 / F_PHONE, places=9)

    def test_a_focal_length_the_device_declared_is_used_and_measured_for_every_unit(self):
        for unit in ("OAK-1", "D435F-1", "PHONE-1"):
            a = self.view("?width=640&fx=500", unit)
            self.assertEqual((a["f"]["px"], a["f"]["label"]), (500.0, "measured"))
            self.assertAlmostEqual(a["footprint"]["mm_per_m"], 2.0, places=9)
            self.assertEqual(a["f"]["nominal"]["label"], "derived" if unit != "PHONE-1" else "assumed")   # both are shown: the device's and the nominal one
            self.assertAlmostEqual(a["f"]["nominal"]["px"], F_PHONE if unit == "PHONE-1" else F640, places=9)
            self.assertTrue("focal_mm" in a["f"] if unit == "PHONE-1" else a["f"]["hfov_deg"]["label"] == "source")   # and the fact it rests on, to link

    def test_the_footprint_at_a_distance_and_the_fallback_distance_assumed_from_the_lesson(self):
        a = self.view("?width=640&distance_m=2")
        self.assertAlmostEqual(a["footprint"]["at"]["mm"], 2000 / F640, places=9)
        self.assertEqual((a["footprint"]["at"]["z_m"], a["footprint"]["at"]["label"]), (2.0, "derived"))   # the distance is the page's: typed, not measured
        b = self.view()
        self.assertEqual((b["fallback"]["z_m"], b["fallback"]["label"]), (2, "assumed"))   # the lesson's middle distance
        self.assertIsNone(b["footprint"]["at"])


class Blur(Camera):
    def test_with_no_exposure_the_blur_is_not_given_and_says_why(self):
        a = self.view()
        self.assertEqual(a["exposure"]["state"], "not_given")
        self.assertEqual(a["blur"]["state"], "not_given")
        self.assertIn("exposure", a["blur"]["why"])
        self.assertEqual((a["speed"]["mps"], a["speed"]["label"]), (0.5, "assumed"))   # the lesson's own speed to try

    def test_the_blur_is_speed_times_exposure_over_what_a_pixel_covers_at_that_distance(self):
        a = self.view("?width=640&exposure_us=10000&distance_m=1")
        foot_mm = 1000 / F640
        self.assertEqual((a["exposure"]["state"], a["exposure"]["us"], a["exposure"]["label"]), ("given", 10000.0, "measured"))
        self.assertAlmostEqual(a["blur"]["px"], 0.5 * 0.010 * 1000 / foot_mm, places=9)   # 0.5 m/s for 10 ms is 5 mm, over the pixel's footprint
        self.assertEqual((a["blur"]["label"], a["blur"]["z_m"]), ("derived", 1.0))
        far = self.view("?width=640&exposure_us=10000&distance_m=4")
        self.assertAlmostEqual(far["blur"]["px"], a["blur"]["px"] / 4, places=9)   # a pixel covers four times as much, so the same motion blurs a quarter as many

    def test_a_speed_the_operator_sets_stays_assumed(self):
        a = self.view("?width=640&exposure_us=10000&distance_m=1&speed_mps=1")
        self.assertEqual((a["speed"]["mps"], a["speed"]["label"]), (1.0, "assumed"))
        self.assertAlmostEqual(a["blur"]["px"], 2 * self.view("?width=640&exposure_us=10000&distance_m=1")["blur"]["px"], places=9)

    def test_a_blur_with_no_distance_uses_the_fallback_one_and_says_so(self):
        a = self.view("?width=640&exposure_us=10000")
        self.assertEqual(a["blur"]["z_m"], 2)
        self.assertEqual(a["blur"]["z_label"], "assumed")


class Refused(Camera):
    def test_a_unit_of_another_sensor_is_unavailable_with_a_reason_and_an_unknown_unit_is_404(self):
        a = self.view(unit="LIDAR-1")
        self.assertFalse(a["available"])
        self.assertIn("camera-image", a["why"])
        self.assertEqual(self.call("/units/NOPE/camera-view?width=640")[0], 404)

    def test_a_request_that_is_not_the_shape_is_a_400_that_names_what_is_wrong(self):
        for q, word in (("", "width"), ("?width=0", "width"), ("?width=1.5", "width"), ("?width=x", "width"), ("?width=640&fx=0", "fx"), ("?width=640&fx=x", "fx"),
                        ("?width=640&exposure_us=0", "exposure_us"), ("?width=640&exposure_us=1e9", "exposure_us"), ("?width=640&speed_mps=0", "speed_mps"),
                        ("?width=640&speed_mps=1000", "speed_mps"), ("?width=640&distance_m=0", "distance_m"), ("?width=640&distance_m=nan", "distance_m")):
            s, a = self.call(f"/units/OAK-1/camera-view{q}")
            self.assertEqual(s, 400, (q, a))
            self.assertIn(word, a["error"]["message"], q)


if __name__ == "__main__":
    unittest.main()
