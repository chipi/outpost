"""The challenge course for a robot that has no live map (the LEGO robots', dead reckoning): the seed's scene sent to the host service says where the robot starts, and the
course hands the navigator the same scene converted to the robot's map (`map_mode: scene`, scenemode.hand_over) with the pose it stands at on it, as the referee does for
a goal; a robot with a live map (the duck's mapd) is handed none. The profiles are the repository's, the scenes the challenges' own; no navigator, no simulator.
Run: cd libs/runner && uv run python tests/test_course_scene_map.py"""

import atexit
import copy
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from outpost_runner import challenge, geometry
from outpost_runner.challenges import build
from outpost_runner.scene import START, miniview_scene, scene_content
from runfile import gridfile
from runfile.profile import Profile, load_profile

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

# challenge 12's drop is deeper than the robot under test's depth sensor can see (RFC-0044): its `sensors.tof8x8.range_m` and 0.5 m, from geometry.profile();
# a robot with no such sensor gets the scene's own fixed depth, 4.5 m. The duck's scene is the one it was before the range came from the profile.
duck = load_profile(REPO / "robots" / "duck" / "profile.json", "sim")
GOLDEN_DUCK_CH12 = {1: "7f085b9f66346678b884393aaffadafb47332db3a9e6b5e4daf2bb6533a00578", 2: "04df07fc91207e189745908ccf0139f8ae72b33e67435adf1430bc1a5745716d",
                    3: "9c1c8d8b9fbf1ecd9ecd208918ab51ed85c22d3e5d99d256c1bf80f9a20b6106"}
ALL100 = "a106ac6e7b8f859dd65e78939675eea8eeb33c1f7993d0475745a577e6208827"


def ch12(profile, seed):
    geometry.profile = lambda: profile
    return scene_content(build("12", seed))


def ch12_digest(sc):
    return hashlib.sha256(json.dumps(sc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def drop_depth(sc):
    return sc["hazards"][0]["depth"]


_real_profile = geometry.profile
all_h = hashlib.sha256()
for seed in range(1, 101):
    all_h.update(json.dumps(ch12(duck, seed), sort_keys=True, separators=(",", ":")).encode())
check("the duck's challenge 12 scenes are byte for byte what they were (seeds 1 to 3 each, and the 100 seeds together)",
      all(ch12_digest(ch12(duck, k)) == v for k, v in GOLDEN_DUCK_CH12.items()) and all_h.hexdigest() == ALL100, all_h.hexdigest())
check("the duck's drop is its tof8x8 range_m + 0.5 deep (4.5 m)", drop_depth(ch12(duck, 1)) == duck.get("sensors.tof8x8.range_m") + 0.5 == 4.5, drop_depth(ch12(duck, 1)))
short = copy.deepcopy(duck.data)
short["sensors"]["tof8x8"]["range_m"] = 2.0
check("a robot whose depth sensor sees 2.0 m gets a drop 2.5 m deep: the range is the robot under test's, not a constant",
      drop_depth(ch12(Profile(short, "sim"), 1)) == 2.5, drop_depth(ch12(Profile(short, "sim"), 1)))
check("a robot with no tof8x8 (the NXT, the EV3) gets the scene's fixed 4.5 m, and the scene says that depth",
      all(drop_depth(ch12(p, 1)) == 4.5 and ch12(p, 1)["hazards"][0]["depth"] == 4.5 for p in (nxt, ev3)) and "tof8x8" not in (nxt.get("sensors") or {}))
geometry.profile = _real_profile

print("\nCOURSE SCENE MAP " + ("FAIL" if failures else "PASS"))
raise SystemExit(1 if failures else 0)
