"""The zone view's numbers of a time-of-flight unit (the operator's answer 8 of 2026-12-23): `GET /units/{label}/tof-view`, the tof-zones lesson's own formulas over the sensor page's
facts: each zone's footprint at its measured distance, the range now against the maker's figures, and the zone grid over the image of the camera recorded on the unit (a new unit
field, `camera`). Standard library only, over temporary copies of the real `sensors/` and `lessons/`."""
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

from outpost_workshop import api, units
from outpost_workshop.server import WorkshopServer

REPO = Path(__file__).resolve().parents[3]
FIXTURE_UNITS = Path(__file__).resolve().parent / "fixtures" / "units.json"
FOOT_PER_M = 2 * math.tan(math.radians(45) / 2) / 8 * 1000   # the lesson's `2 * d * tan(radians(fov) / 2) / per_side`, in mm for d = 1 m: the AVERAGE over a side
STEP = math.radians(45 / 8)
INNER_PER_M = math.tan(STEP) * 1000                           # the innermost zone: from the axis out to one step (the grid is 8 wide, so no zone is centred on the axis)
EDGE_PER_M = (math.tan(math.radians(22.5)) - math.tan(math.radians(22.5) - STEP)) * 1000   # the outermost zone
CAMERA = {"unit": "OAK-1", "mount": {"offset_mm": [30, 0, 0], "yaw_deg": 0, "pitch_deg": 0}, "source": "assumed", "recorded": "2026-12-23"}


class Tof(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.sensors = self.root / "sensors"
        for sid in ("tof", "oak", "lidar"):
            shutil.copytree(REPO / "sensors" / sid, self.sensors / sid)
        base = json.loads(FIXTURE_UNITS.read_text())["OAK-1"]
        plain = {k: v for k, v in base.items() if k != "factory_calibration"}
        self.units = {"OAK-1": base, "TOF-1": {**plain, "sensor": "tof", "serial": "T1", "firmware": "1.0.0", "camera": CAMERA}, "TOF-2": {**plain, "sensor": "tof", "serial": "T2"},
                      "LIDAR-1": {**plain, "sensor": "lidar", "serial": "L1"}}
        (self.root / "oakd-lite-calibration.json").write_bytes(b"{}")
        self.write()
        self.start()

    def write(self):
        (self.root / "units.json").write_text(json.dumps(self.units))

    def start(self):
        self.server = WorkshopServer(0, api.Workshop(self.sensors, self.root / "units.json", lessons=REPO / "lessons"))
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"

    def j(self, path):
        try:
            with urllib.request.urlopen(self.base + "/api/v1" + path) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def view(self, query="", unit="TOF-1"):
        s, a = self.j(f"/units/{unit}/tof-view{query}")
        self.assertEqual(s, 200, a)
        return a


def zones(fill=1200, **special):
    """64 zone distances in mm, row by row; `special` is {index: mm}."""
    z = [fill] * 64
    for k, v in special.items():
        z[int(k[1:])] = v
    return ",".join(str(v) for v in z)


class Footprint(Tof):
    def test_a_zones_footprint_is_the_lessons_formula_per_metre_with_its_examples(self):
        a = self.view()
        self.assertTrue(a["available"])
        self.assertEqual((a["unit"], a["sensor"], a["lesson"]), ("TOF-1", "tof", "tof-zones"))
        self.assertAlmostEqual(a["footprint"]["per_m_mm"], FOOT_PER_M, places=9)
        self.assertEqual([e["d_m"] for e in a["footprint"]["examples"]], [1, 3, 4])
        self.assertEqual([round(e["mm"], 1) for e in a["footprint"]["examples"]], [103.6, 310.7, 414.2])
        self.assertTrue(a["footprint"]["average"])
        self.assertEqual((a["grid"]["per_side"], a["grid"]["step_deg"]), (8, 5.625))
        self.assertEqual((a["grid"]["fov_deg"]["value"], a["grid"]["fov_deg"]["label"], a["grid"]["fov_deg"]["key"]), (45, "source", "fov_horizontal_deg"))

    def test_the_footprint_differs_from_the_centre_to_the_edge_and_the_average_is_labelled_so(self):
        f = self.view()["footprint"]
        self.assertAlmostEqual(f["inner_per_m_mm"], INNER_PER_M, places=9)
        self.assertAlmostEqual(f["edge_per_m_mm"], EDGE_PER_M, places=9)
        self.assertEqual((round(f["inner_per_m_mm"], 1), round(f["edge_per_m_mm"], 1), round(f["per_m_mm"], 1)), (98.5, 110.9, 103.6))
        self.assertIn("average", f["why"])
        self.assertAlmostEqual(f["examples"][1]["inner_mm"], 3 * INNER_PER_M, places=6)
        self.assertAlmostEqual(f["examples"][1]["edge_mm"], 3 * EDGE_PER_M, places=6)

    def test_the_makers_two_fields_of_view_disagree_and_the_view_says_by_how_much(self):
        c = self.view()["footprint"]["fov_check"]
        self.assertAlmostEqual(c["implied_deg"], 48.5, places=1)
        self.assertAlmostEqual(c["gap_deg"], 3.5, places=1)
        self.assertAlmostEqual(c["wider_pct"], (math.tan(math.radians(c["implied_deg"]) / 2) / math.tan(math.radians(22.5)) - 1) * 100, places=6)
        self.assertEqual(c["label"], "derived")
        self.assertIn("do not agree", c["why"])

    def test_a_small_object_fills_a_fraction_of_a_zone_assumed_width(self):
        o = self.view()["object"]
        self.assertEqual((o["width_mm"], o["label"]), (50, "assumed"))
        self.assertAlmostEqual(o["fill_at_1m"], 0.2331, places=3)

    def test_with_the_zones_the_row_is_drawn_at_each_measured_distance_and_its_footprint(self):
        a = self.view("?zones=" + zones(1200, z27=800, z28=0))   # row 3: indexes 24 to 31; the nearest is 27 (800 mm)
        r = a["row"]
        self.assertEqual((r["index"], r["chosen"]), (3, "nearest"))
        z = r["zones"]
        self.assertEqual(len(z), 8)
        self.assertEqual([x["valid"] for x in z], [True, True, True, True, False, True, True, True])
        lo, hi = math.radians((3 - 4) * 5.625), math.radians((3 + 1 - 4) * 5.625)   # the zone's own two edges: it is next to the axis, so narrower than the average
        self.assertAlmostEqual(z[3]["width_mm"], 800 * (math.tan(hi) - math.tan(lo)), places=6)
        self.assertAlmostEqual(z[3]["width_mm"], 800 / 1000 * INNER_PER_M, places=6)   # the innermost zone runs from the axis to one step
        self.assertLess(z[3]["width_mm"], 800 / 1000 * FOOT_PER_M)
        self.assertGreater(z[7]["width_mm"], z[3]["width_mm"])
        centre = 800 * (math.tan(hi) + math.tan(lo)) / 2   # the mid-point of the edge tangents, so zones at one distance abut
        self.assertAlmostEqual(z[3]["centre_mm"], centre, places=6)
        for c in (0, 1, 5, 6):   # at one distance (1200 mm) each zone's drawn span meets its neighbour's
            self.assertAlmostEqual(z[c]["centre_mm"] + z[c]["width_mm"] / 2, z[c + 1]["centre_mm"] - z[c + 1]["width_mm"] / 2, places=6)
        self.assertEqual(z[4]["width_mm"], None)
        self.assertEqual(r["d_label"], "measured")
        self.assertEqual(r["label"], "assumed")   # the width is drawn from a mapping the maker does not give
        self.assertEqual(r["width_label"], "assumed")
        self.assertEqual(r["mapping"], "equal_angle")
        self.assertIn("not given", r["why"])
        self.assertAlmostEqual(z[3]["width_rect_mm"], 800 / 1000 * FOOT_PER_M, places=6)   # the other bound: every zone the average
        self.assertAlmostEqual(z[7]["width_rect_mm"] / z[7]["d_mm"], z[3]["width_rect_mm"] / z[3]["d_mm"], places=9)
        self.assertEqual(z[4]["width_rect_mm"], None)
        for x in (z[3], z[7]):
            self.assertLessEqual(abs(x["width_mm"] - x["width_rect_mm"]), 0.1 * x["width_rect_mm"])

    def test_the_footprint_gives_both_bounds_of_the_unpublished_mapping_as_assumed(self):
        m = self.view()["footprint"]["mapping"]
        self.assertEqual((m["given"], m["label"]), (False, "assumed"))
        self.assertAlmostEqual(m["rectilinear"]["per_m_mm"], FOOT_PER_M, places=9)
        self.assertAlmostEqual(m["equal_angle"]["inner_per_m_mm"], INNER_PER_M, places=9)
        self.assertAlmostEqual(m["equal_angle"]["edge_per_m_mm"], EDGE_PER_M, places=9)
        self.assertIn("does not publish", m["why"])

    def test_the_fov_check_says_it_assumes_rectilinear_and_the_diagonal_is_nearer_equal_angle(self):
        c = self.view()["footprint"]["fov_check"]
        self.assertEqual(c["assumes"], "rectilinear")
        self.assertAlmostEqual(c["diag_rectilinear_deg"], 60.7, places=1)
        self.assertAlmostEqual(c["diag_equal_angle_deg"], 63.6, places=1)
        self.assertEqual(c["nearer_to_makers_diagonal"], "equal_angle")

    def test_a_row_can_be_named(self):
        a = self.view("?zones=" + zones(1200, z0=300) + "&row=5")
        self.assertEqual((a["row"]["index"], a["row"]["chosen"]), (5, "asked"))

    def test_without_the_zones_there_is_no_row_and_nothing_is_made_up(self):
        a = self.view()
        self.assertIsNone(a["row"])
        self.assertIsNone(a["now"])

    def test_a_bad_zone_list_row_or_aspect_is_a_400(self):
        for q in ("?zones=1,2,3", "?zones=" + ",".join(["x"] * 64), "?zones=" + zones(1200, z1=-5), "?zones=" + zones() + "&row=8", "?zones=" + zones() + "&aspect=0"):
            self.assertEqual(self.j("/units/TOF-1/tof-view" + q)[0], 400, q)


class RangeNow(Tof):
    def test_the_makers_three_ranges_and_what_ambient_light_and_a_dark_target_keep(self):
        r = self.view()["range_now"]
        self.assertEqual([(m["id"], m["mm"], m["label"]) for m in r["maker"]], [("white_dark", 4000, "source"), ("gray17_dark", 2450, "source"), ("white_5klux", 1550, "source")])
        self.assertAlmostEqual(r["keep_ambient"], 1550 / 4000, places=6)
        self.assertAlmostEqual(r["keep_gray"], 2450 / 4000, places=6)
        self.assertEqual([(m["target"], m["light"]) for m in r["maker"]], [("white 88 %", "dark"), ("grey 17 %", "dark"), ("white 88 %", "5 klux")])
        self.assertEqual(r["maker"][0]["key"], "range_8x8_white_dark_mm")
        self.assertIn("4000", r["maker"][0]["quote"])

    def test_the_drivers_per_zone_status_is_not_given_and_the_answer_says_so(self):
        s = self.view()["range_now"]["zone_status"]
        self.assertEqual(s["state"], "not_given")
        self.assertIn("status", s["why"])

    def test_now_is_the_nearest_and_the_farthest_valid_zone_measured(self):
        n = self.view("?zones=" + zones(1200, z0=0, z10=3300, z27=800))["now"]
        self.assertEqual((n["nearest_mm"], n["farthest_mm"], n["valid"], n["zones"], n["label"]), (800, 3300, 63, 64, "measured"))

    def test_all_zones_invalid_is_no_range_not_zero(self):
        n = self.view("?zones=" + zones(0))["now"]
        self.assertEqual((n["nearest_mm"], n["farthest_mm"], n["valid"]), (None, None, 0))


class CameraBeside(Tof):
    def test_a_unit_with_a_camera_field_validates_and_a_bad_one_is_refused(self):
        units.validate_units(self.units, "units")
        for bad in ({**CAMERA, "source": "guessed"}, {**CAMERA, "mount": {"offset_mm": [1, 2]}}, {"unit": "OAK-1", "source": "assumed", "recorded": "2026-12-23"}, {**CAMERA, "recorded": "yesterday"}):
            with self.assertRaises(ValueError):
                units.validate_units({"X": {**self.units["TOF-1"], "camera": bad}}, "units")

    def test_the_unit_row_carries_the_camera_with_its_mount_and_source(self):
        s, a = self.j("/units/TOF-1")
        self.assertEqual(a["record"]["camera"]["unit"], "OAK-1")
        self.assertEqual(a["record"]["camera"]["source"], "assumed")

    def test_without_a_camera_field_the_state_says_none_is_recorded(self):
        c = self.view(unit="TOF-2")["camera"]
        self.assertEqual(c["state"], "not_recorded")
        self.assertIn("camera", c["why"])

    def test_the_camera_must_be_a_unit_with_a_field_of_view_on_its_page(self):
        self.units["TOF-1"]["camera"] = {**CAMERA, "unit": "LIDAR-1"}
        self.write()
        self.assertEqual(self.view()["camera"]["state"], "no_field_of_view")
        self.units["TOF-1"]["camera"] = {**CAMERA, "unit": "NOPE-1"}
        self.write()
        self.assertEqual(self.view()["camera"]["state"], "unknown_unit")

    def test_each_zone_is_a_quad_in_the_cameras_image_from_its_field_of_view_and_the_mount(self):
        a = self.view("?zones=" + zones(2000) + "&aspect=1.7778")
        c = a["camera"]
        self.assertEqual((c["state"], c["unit"], c["fov_deg"]["value"], c["fov_deg"]["key"]), ("ok", "OAK-1", 69, "colour_hfov_deg"))
        self.assertEqual(len(c["quads"]), 64)
        # the zone at row 3, column 3 has its lower right corner on the optical axis of the ToF: 0 degrees, offset by the mount
        q = next(x for x in c["quads"] if x["zone"] == 27)["pts"]
        w = 2 * math.tan(math.radians(69) / 2)
        want_u = 0.5 + ((2000 * 0 - 30) / 2000) / w   # the ToF's axis is 30 mm to the camera's left of its own: x = point - offset
        self.assertAlmostEqual(q[2][0], want_u, places=6)
        want_v = 0.5 + (0 / 2000) / w * 1.7778
        self.assertAlmostEqual(q[2][1], want_v, places=6)
        self.assertEqual(c["mount"]["source"], "assumed")
        self.assertIn("aligned", c["note"] + c["mount"]["why"])

    def test_a_zone_with_no_distance_has_no_quad_and_a_nearer_zone_has_a_larger_parallax(self):
        c = self.view("?zones=" + zones(2000, z27=0, z28=500))["camera"]
        self.assertEqual([x["zone"] for x in c["quads"] if x["zone"] in (27, 28)], [28])
        near = next(x for x in c["quads"] if x["zone"] == 28)["pts"][0][0]
        far = next(x for x in c["quads"] if x["zone"] == 29)["pts"][0][0]
        self.assertNotEqual(round(near, 4), round(far, 4))

    def test_the_zones_the_cameras_view_does_not_reach_are_marked_outside(self):
        self.units["TOF-1"]["camera"] = {**CAMERA, "mount": {"offset_mm": [30, 0, 0], "yaw_deg": 40, "pitch_deg": 0}}
        self.write()
        c = self.view("?zones=" + zones(2000))["camera"]
        self.assertTrue(any(x["outside"] for x in c["quads"]))
        self.assertTrue(any(not x["outside"] for x in c["quads"]))


class Elsewhere(Tof):
    def test_a_unit_of_another_sensor_is_available_false_a_200(self):
        a = self.view(unit="LIDAR-1")
        self.assertFalse(a["available"])
        self.assertIn("time-of-flight", a["why"])

    def test_an_unknown_unit_is_a_404(self):
        self.assertEqual(self.j("/units/NOPE/tof-view")[0], 404)


if __name__ == "__main__":
    unittest.main()
