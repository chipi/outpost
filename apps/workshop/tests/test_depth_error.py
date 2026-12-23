"""The depth view's numbers of a stereo unit (the operator's answers of 2026-12-23, answers 1 to 5): `GET /units/{label}/depth-error`, the per-pixel error model of
the stereo lesson (nominal from the page's facts, calibrated from the unit's saved factory calibration), the useful range from the maker's facts, and the bench
against the maker. Standard library only, over temporary copies of the real `sensors/` and `lessons/`."""
import json
import math
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import hashlib
from pathlib import Path

from outpost_workshop import api
from outpost_workshop.server import WorkshopServer

REPO = Path(__file__).resolve().parents[3]
LESSONS, SENSORS = REPO / "lessons", REPO / "sensors"
FIXTURE_UNITS = Path(__file__).resolve().parent / "fixtures" / "units.json"
SAVED = REPO / "libs" / "sensor" / "tests" / "fixtures" / "oakd-lite-calibration.json"


def err_mm(z_m, dd, f, b_m):
    return z_m * z_m * 1000 * dd / (f * b_m)   # the lesson's `Z * Z * dd / (f * B)`, in mm for Z in m and B in m


class Served(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.sensors, self.lessons = self.root / "sensors", self.root / "lessons"
        for sid in ("oak", "d435", "lidar"):
            shutil.copytree(SENSORS / sid, self.sensors / sid)
        shutil.copytree(LESSONS, self.lessons)
        self.units = json.loads(FIXTURE_UNITS.read_text())
        self.units["LIDAR-1"] = {**self.units["OAK-1"], "sensor": "lidar", "serial": "L1", "factory_calibration": None}
        del self.units["LIDAR-1"]["factory_calibration"]
        self.write_units()
        self.start()

    def write_units(self):
        (self.root / "units.json").write_text(json.dumps(self.units))

    def start(self):
        self.server = WorkshopServer(0, api.Workshop(self.sensors, self.root / "units.json", lessons=self.lessons))
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"

    def j(self, path):
        try:
            with urllib.request.urlopen(self.base + "/api/v1" + path) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def save_calibration(self, data=None):
        """The OAK's saved factory calibration beside the units file, named in the record with the hash of its bytes (what POST /units does)."""
        data = SAVED.read_bytes() if data is None else data
        sha = hashlib.sha256(data).hexdigest()
        (self.root / "oak-cal.json").write_bytes(data)
        self.units["OAK-1"]["factory_calibration"] = {"file": "oak-cal.json", "sha256": sha, "read_at": "2026-12-15"}
        self.write_units()
        return sha


class ErrorModel(Served):
    def test_the_oak_nominal_model_is_the_lessons_own_formula_over_the_pages_facts(self):
        s, a = self.j("/units/OAK-1/depth-error?width=640")
        self.assertEqual(s, 200)
        self.assertTrue(a["available"])
        self.assertEqual((a["unit"], a["sensor"], a["width_px"]), ("OAK-1", "oak", 640))
        f = 640 / (2 * math.tan(math.radians(73) / 2))
        nominal = next(m for m in a["models"] if m["label"] == "nominal")
        self.assertAlmostEqual(nominal["f_px"]["value"], f, places=6)
        self.assertEqual(nominal["B_m"]["value"], 0.075)
        self.assertEqual(nominal["B_m"]["label"], "nominal")
        self.assertAlmostEqual(nominal["error_at_1m_mm"], err_mm(1, 0.125, f, 0.075), places=9)
        self.assertEqual([round(r["error_mm"], 2) for r in nominal["examples"]], [3.85, 15.42, 61.66])
        self.assertEqual([r["z_m"] for r in nominal["examples"]], [1, 2, 4])
        self.assertEqual(a["formula"], "Z * Z * dd / (f * B)")

    def test_dd_defaults_to_an_eighth_of_a_pixel_labelled_assumed_and_the_request_changes_it(self):
        _, a = self.j("/units/OAK-1/depth-error?width=640")
        self.assertEqual((a["dd"]["value"], a["dd"]["unit"], a["dd"]["label"]), (0.125, "px", "assumed"))
        self.assertIn("subpixel", a["dd"]["why"])
        _, b = self.j("/units/OAK-1/depth-error?width=640&dd=0.25")
        self.assertEqual(b["dd"]["value"], 0.25)
        self.assertEqual(b["dd"]["label"], "assumed")
        self.assertAlmostEqual(b["models"][0]["error_at_1m_mm"], 2 * a["models"][0]["error_at_1m_mm"], places=9)

    def test_the_streams_width_sets_the_focal_length(self):
        _, a = self.j("/units/OAK-1/depth-error?width=640")
        _, b = self.j("/units/OAK-1/depth-error?width=1280")
        self.assertAlmostEqual(b["models"][0]["f_px"]["value"], 2 * a["models"][0]["f_px"]["value"], places=6)
        self.assertAlmostEqual(b["models"][0]["error_at_1m_mm"], a["models"][0]["error_at_1m_mm"] / 2, places=9)

    def test_a_calibration_file_that_is_not_beside_the_units_file_is_not_used(self):
        _, a = self.j("/units/OAK-1/depth-error?width=640")
        self.assertEqual([m["label"] for m in a["models"]], ["nominal"])
        self.assertEqual(a["calibration"]["state"], "not_usable")
        self.assertIn("not beside", a["calibration"]["why"])

    def test_without_a_saved_calibration_there_is_only_the_nominal_model_and_the_page_is_told_why(self):
        del self.units["OAK-1"]["factory_calibration"]
        self.write_units()
        _, a = self.j("/units/OAK-1/depth-error?width=640")
        self.assertEqual([m["label"] for m in a["models"]], ["nominal"])
        self.assertEqual(a["calibration"]["state"], "not_read")
        self.assertIn("calibration", a["calibration"]["why"])

    def test_with_the_units_calibration_read_the_calibrated_model_is_there_beside_the_nominal(self):
        sha = self.save_calibration()
        _, a = self.j("/units/OAK-1/depth-error?width=640")
        self.assertEqual([m["label"] for m in a["models"]], ["nominal", "calibrated"])
        cal = a["models"][1]
        self.assertAlmostEqual(cal["f_px"]["value"], 469.084436, places=6)
        self.assertAlmostEqual(cal["B_m"]["value"], 0.07555574, places=9)
        self.assertEqual(cal["B_m"]["label"], "this unit")
        self.assertAlmostEqual(cal["error_at_1m_mm"], err_mm(1, 0.125, 469.084436, 0.07555574), places=9)
        self.assertEqual(cal["evidence"]["sha256"], sha)
        self.assertEqual(cal["evidence"]["unit"], "OAK-1")
        self.assertEqual(a["calibration"]["state"], "read")
        self.assertNotAlmostEqual(cal["error_at_1m_mm"], a["models"][0]["error_at_1m_mm"], places=3)

    def test_the_calibrated_focal_length_follows_the_streams_width(self):
        self.save_calibration()
        _, a = self.j("/units/OAK-1/depth-error?width=320")
        self.assertAlmostEqual(a["models"][1]["f_px"]["value"], 469.084436 / 2, places=6)

    def test_a_calibration_file_that_is_not_the_one_the_record_hashed_is_not_used(self):
        self.save_calibration()
        self.units["OAK-1"]["factory_calibration"]["sha256"] = "0" * 64
        self.write_units()
        _, a = self.j("/units/OAK-1/depth-error?width=640")
        self.assertEqual([m["label"] for m in a["models"]], ["nominal"])
        self.assertEqual(a["calibration"]["state"], "not_usable")
        self.assertIn("hash", a["calibration"]["why"])

    def test_a_file_that_is_not_the_depthai_layout_is_not_used(self):
        self.save_calibration(b'{"cameraData": []}')
        _, a = self.j("/units/OAK-1/depth-error?width=640")
        self.assertEqual([m["label"] for m in a["models"]], ["nominal"])
        self.assertEqual(a["calibration"]["state"], "not_usable")

    def test_a_record_that_names_a_file_outside_its_folder_is_not_read(self):
        self.units["OAK-1"]["factory_calibration"] = {"file": "../units.json", "sha256": "0" * 64, "read_at": "2026-12-15"}
        self.write_units()
        _, a = self.j("/units/OAK-1/depth-error?width=640")
        self.assertEqual(a["calibration"]["state"], "not_usable")

    def test_the_d435f_has_the_nominal_model_only_its_calibration_is_a_text_dump_with_no_hash(self):
        _, a = self.j("/units/D435F-1/depth-error?width=640")
        f = 640 / (2 * math.tan(math.radians(75) / 2))
        self.assertEqual([m["label"] for m in a["models"]], ["nominal"])
        self.assertAlmostEqual(a["models"][0]["f_px"]["value"], f, places=6)
        self.assertEqual(a["models"][0]["B_m"]["value"], 0.05)
        self.assertAlmostEqual(a["models"][0]["error_at_1m_mm"], err_mm(1, 0.125, f, 0.05), places=9)
        self.assertEqual(a["calibration"]["state"], "not_usable")

    def test_the_oaks_useful_range_is_the_makers_both_ends_with_their_quotes(self):
        _, a = self.j("/units/OAK-1/depth-error?width=640")
        r = a["range"]
        self.assertEqual((r["near_m"], r["far_m"]), (0.8, 12))
        self.assertEqual(r["near"]["key"], "stereo_ideal_range_m")
        self.assertEqual(r["far"]["key"], "stereo_ideal_range_m")
        self.assertIn("80cm", r["near"]["quote"])

    def test_the_d435f_has_a_near_limit_and_no_far_limit_none_is_borrowed(self):
        _, a = self.j("/units/D435F-1/depth-error?width=640")
        r = a["range"]
        self.assertEqual(r["near_m"], 0.175)
        self.assertIsNone(r["far_m"])
        self.assertIsNone(r["far"])
        self.assertEqual(r["near"]["key"], "min_z_640x480_m")

    def test_the_bench_rows_are_the_tape_distances_with_the_models_and_the_makers_line_and_nothing_measured(self):
        _, a = self.j("/units/OAK-1/depth-error?width=640")
        rows = a["bench"]["rows"]
        self.assertEqual([r["z_m"] for r in rows], [1, 2, 4])
        self.assertEqual([r["maker_mm"] for r in rows], [20, 40, 80])
        self.assertTrue(all(r["measured_mm"] is None for r in rows))
        self.assertAlmostEqual(rows[2]["models"]["nominal"], 61.66, places=2)
        self.assertEqual(a["bench"]["maker"]["pct"], 2)
        self.assertEqual(a["bench"]["maker"]["below_m"], 4)
        self.assertAlmostEqual(a["bench"]["maker"]["implied_dd_px"], 0.1621707, places=6)
        self.assertEqual(a["bench"]["role"], "bench")

    def test_the_d435f_has_no_makers_line_only_the_model_and_empty_measured_cells(self):
        _, a = self.j("/units/D435F-1/depth-error?width=640")
        self.assertIsNone(a["bench"]["maker"])
        self.assertTrue(all(r["maker_mm"] is None and r["measured_mm"] is None for r in a["bench"]["rows"]))
        self.assertEqual([r["z_m"] for r in a["bench"]["rows"]], [1, 2, 4])

    def test_a_unit_of_a_sensor_with_no_depth_view_is_not_available_and_says_so_with_a_200(self):
        s, a = self.j("/units/LIDAR-1/depth-error?width=640")
        self.assertEqual(s, 200)
        self.assertFalse(a["available"])
        self.assertIn("stereo", a["why"])

    def test_bad_requests_are_refused_and_an_unknown_unit_is_a_404(self):
        for q in ("", "?width=0", "?width=abc", "?width=640&dd=0", "?width=640&dd=-1", "?width=640&dd=nan", "?width=640&dd=abc", "?width=100000"):
            self.assertEqual(self.j("/units/OAK-1/depth-error" + q)[0], 400, q)
        self.assertEqual(self.j("/units/NOPE/depth-error?width=640")[0], 404)

    def test_the_bench_role_is_one_the_runs_route_lists(self):
        s, a = self.j("/units/OAK-1/runs?role=bench")
        self.assertEqual(s, 200)
        self.assertEqual((a["role"], a["runs"]), ("bench", []))


if __name__ == "__main__":
    unittest.main()
