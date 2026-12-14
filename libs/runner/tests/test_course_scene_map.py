"""The challenge course for a robot that has no live map (the LEGO robots', dead reckoning): the seed's scene sent to the host service says where the robot starts, and the
course hands the navigator the same scene converted to the robot's map (`map_mode: scene`, scenemode.hand_over) with the pose it stands at on it, as the referee does for
a goal; a robot with a live map (the duck's mapd) is handed none. The profiles are the repository's, the scenes the challenges' own; no navigator, no simulator.
Run: cd libs/runner && uv run python tests/test_course_scene_map.py"""

import atexit
import json
import shutil
import tempfile
from pathlib import Path

from outpost_runner import challenge
from outpost_runner.challenges import build
from outpost_runner.scene import START, miniview_scene, scene_content
from runfile import gridfile
from runfile.profile import load_profile

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="course-map-"))
atexit.register(shutil.rmtree, tmp, True)
nxt = load_profile(REPO / "robots" / "nxt-shooterbot" / "profile.json", "sim")
ev3 = load_profile(REPO / "robots" / "ev3-base" / "profile.json", "sim")

scene = build("1", 1)
content = scene_content(scene)
check("a seed's scene by content says where the robot starts: the challenge frame's origin, facing +x", content["start"] == list(START) == [0.0, 0.0, 0.0], content.get("start"))
check("... and it is still the Observatory's scene beside the floors (the keys it had)", {"boxes", "hazards", "floors", "bounds", "id"} <= set(content), sorted(content))
check("the Observatory's own copy carries no start (it is the host's: a scene file for a page has none)", "start" not in miniview_scene(scene))

sc = tmp / "scenes" / scene.id / "scene.json"
sc.parent.mkdir(parents=True)
sc.write_text(json.dumps(miniview_scene(scene)))
for name, profile in (("the NXT", nxt), ("the EV3", ev3)):
    challenge.robots.declares_map = lambda variant: False
    challenge.robots.profile = lambda variant, p=profile: p
    args = challenge.scene_map_args(sc, tmp / name.replace(" ", ""), "sim")
    flag = dict(zip(args[::2], args[1::2]))
    check(f"{name}, a robot with no live map, is given the scene as its map: a file, its checksum, `scene`, and the pose it stands at", set(flag) == {"--map-file", "--map-sha256", "--map-source", "--start-pose"}
          and flag["--map-source"] == "scene" and flag["--start-pose"] == "0.0,0.0,0.0" and Path(flag["--map-file"]).is_file(), args)
    g = gridfile.read(Path(flag["--map-file"]), flag["--map-sha256"])

    def cell(x, y, g=g):
        i, j = int((x - g.origin[0]) / g.resolution_m), int((y - g.origin[1]) / g.resolution_m)
        return g.cells[j * g.width + i]
    check("... the map holds the scene's walls (the cell at each wall's centre is occupied) and the robot's start and its goal are free", all(cell(b.cx, b.cy) == "#" for b in scene.boxes)
          and cell(*START[:2]) == "." and cell(*scene.goal) == ".", ([b.name for b in scene.boxes if cell(b.cx, b.cy) != "#"], cell(*START[:2]), cell(*scene.goal)))
challenge.robots.declares_map = lambda variant: True
check("a robot with a live map (the duck's mapd) is handed none: its payload has the map socket", challenge.scene_map_args(sc, tmp / "duck", "sim") == [])

print("\nCOURSE SCENE MAP " + ("FAIL" if failures else "PASS"))
raise SystemExit(1 if failures else 0)
