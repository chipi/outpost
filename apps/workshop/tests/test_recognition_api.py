"""What a model recognised in a camera's pictures (`GET /sensors/{id}/recognition`, `GET /recognition/{picture}`): the newest set beside the shared pages, shown as tested on its own sensor only, and a thing's
size from a distance by the page's own angle. Standard library only, over temporary copies of the real `sensors/`."""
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
from worlds import build

REPO = Path(__file__).resolve().parents[3]
SETS = Path("benches") / "recognition"


class Recognition(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.sensors = self.root / "sensors"
        for sid in ("oak", "d435", "iphone15pro", "ev3-us"):
            shutil.copytree(REPO / "sensors" / sid, self.sensors / sid)
        shutil.copytree(REPO / "sensors" / SETS, self.sensors / SETS)
        (self.root / "units.json").write_text("{}")
        self.server = WorkshopServer(0, api.Workshop(self.sensors, self.root / "units.json", state=self.root, lessons=REPO / "lessons"))
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.doc = json.loads(next((self.sensors / SETS).glob("*/result.json")).read_text())

    def get(self, path):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.server.port}/api/v1{path}") as r:
                return r.status, r.headers["Content-Type"], r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers["Content-Type"], e.read()

    def of(self, sid):
        status, _, body = self.get(f"/sensors/{sid}/recognition")
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_the_sensor_the_set_was_made_with_shows_what_was_found_and_every_miss_with_its_picture(self):
        t = self.of("oak")["tested"]
        self.assertEqual((t["where"], len(t["things"])), ("simulator", len(self.doc["things"])))
        for x in t["things"]:
            for m in t["models"]:
                self.assertEqual((len(x["looks"]), sum(k["found"][m["id"]] for k in x["looks"])), (x["asked"], x["found"][m["id"]]), (x["id"], m["id"]))
                self.assertEqual(x["asked"] - x["found"][m["id"]], sum(q["model"] == m["id"] for q in x["missed"]), (x["id"], m["id"]))
            for url in (x["picture"], *(q["picture"] for q in x["missed"])):
                status, kind, body = self.get(url.removeprefix("api/v1"))
                self.assertEqual((status, kind, body[:4]), (200, "image/png", b"\x89PNG"), url)

    def test_another_camera_gets_the_sizes_by_its_own_angle_and_no_test_result(self):
        for sid in ("oak", "d435"):
            angle = json.loads((self.sensors / sid / "sensor.json").read_text())["facts"]["colour_hfov_deg"]["value"]
            s = self.of(sid)["seen"]
            self.assertEqual(s["angle_deg"], angle)
            i = s["distances_m"].index(2.0)
            for t in s["things"]:
                self.assertAlmostEqual(t["wide_px"][i], 640 / 2 / math.tan(math.radians(angle) / 2) * t["wide_m"] / 2, delta=0.06, msg=t["id"])
                self.assertEqual(t["wide_px"], sorted(t["wide_px"], reverse=True))
        self.assertIsNone(self.of("d435")["tested"])

    def test_a_page_that_gives_no_colour_angle_gets_no_size(self):
        for sid in ("iphone15pro", "ev3-us"):
            r = self.of(sid)
            self.assertEqual((r["tested"], r["seen"]), (None, None), sid)

    def test_only_a_picture_the_set_names_is_served(self):
        for name in ("result.json", "nothing.png", "..%2F..%2Foak%2Foak-front.webp", "%2Fetc%2Fpasswd"):
            self.assertEqual(self.get(f"/recognition/{name}")[0], 404, name)
        self.assertEqual(self.get("/sensors/nothing/recognition")[0], 404)

    def test_the_tested_things_can_be_put_in_a_world_and_each_colour_has_its_picture(self):
        r = json.loads(self.get("/worlds/things")[2])
        self.assertEqual([t["name"] for t in r["things"]], [t["name"] for t in self.doc["things"]])
        site = {"do": "site", "size": [4, 4], "start": [0.5, 0.5, 0]}
        for t in r["things"]:
            build.build({"world": 1, "name": "one thing", "steps": [site, {"do": "put", "thing": t["thing"], "at": [2, 2], **({"colour": next(iter(t["colours"]))} if t["colours"] else {})}]})
            self.assertEqual(t["picture"], next(iter(t["colours"].values()), t["picture"]), t["name"])
            for url in (t["picture"], *t["colours"].values()):
                self.assertEqual(self.get(url.removeprefix("api/v1"))[:2], (200, "image/png"), url)

    def test_with_no_set_there_is_no_thing_to_pick(self):
        shutil.rmtree(self.sensors / SETS)
        self.assertEqual(json.loads(self.get("/worlds/things")[2]), {"where": None, "models": [], "things": []})

    def test_a_worlds_floor_plan_is_served_whole_and_by_version(self):
        w = self.server.workshop.worlds_post([], {"example": "family-flat"}, [])[1]
        for path in (f"/worlds/{w['id']}/plan.svg", f"/worlds/{w['id']}/plan.svg?version=1", "/worlds/example:family-flat/plan.svg"):
            status, kind, body = self.get(path)
            self.assertEqual((status, kind, body[:4]), (200, "image/svg+xml", b"<svg"), path)
        self.assertEqual(self.get(f"/worlds/{w['id']}/plan.svg?version=9")[0] in (400, 404), True)

    def test_a_picture_that_is_a_link_out_of_the_set_is_not_served(self):
        p = next((self.sensors / SETS).glob("*/ball.png"))
        p.unlink()
        p.symlink_to(self.sensors / "oak" / "oak-front.webp")
        self.assertEqual(self.get("/recognition/ball.png")[0], 404)

    def test_the_newest_set_is_the_one_shown_and_one_that_does_not_read_is_passed_over(self):
        old = next((self.sensors / SETS).glob("*/result.json")).parent
        shutil.copytree(old, self.sensors / SETS / "a-newer")
        (self.sensors / SETS / "a-newer" / "result.json").write_text(json.dumps({**self.doc, "date": "2027-01-01"}))
        (self.sensors / SETS / "broken").mkdir()
        (self.sensors / SETS / "broken" / "result.json").write_text("{")
        self.assertEqual(self.of("oak")["tested"]["date"], "2027-01-01")

    def test_no_set_is_no_parts(self):
        shutil.rmtree(self.sensors / SETS)
        self.assertEqual(self.of("oak"), {"sensor": "oak", "tested": None, "seen": None})


if __name__ == "__main__":
    unittest.main()
