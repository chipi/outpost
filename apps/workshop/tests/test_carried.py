"""The angle of a one-distance sensor, the maker's and each robot's: which robots are listed, what is a width, and that nothing is guessed."""
import json
import sys
import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
