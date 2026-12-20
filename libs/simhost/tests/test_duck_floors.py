"""The duck's world from a scene file with no `floors`: the floor is the scene's bounds with each drop cut out, so the apartment's
installation entry builds Pollen's apartment (robots/duck/sim/apartment_layout.json's floor_w, floor_e, floor_corridor_s and
floor_corridor_n: the bounds less the stairwell, the treads being the scene's own boxes). A scene's own floors are kept; a drop
turned by a yaw is refused, not guessed. No simulator. Run: cd libs/simhost && uv run python tests/test_duck_floors.py"""

import atexit
import json
import shutil
import tempfile
from pathlib import Path

from outpost_host.drivers import _duck_scene
from outpost_host.service import Refused

REPO = Path(__file__).resolve().parents[3]
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="duck-floors-"))
atexit.register(shutil.rmtree, tmp, True)


def rect(f):
    return (round(f.cx - f.hx, 3), round(f.cx + f.hx, 3), round(f.cy - f.hy, 3), round(f.cy + f.hy, 3), round(f.z0, 3), round(f.z1, 3))


def scene_file(name, raw):
    p = tmp / name / "scene.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(raw))
    return p


# the apartment: the floors are Pollen's four slabs, the stair treads stay boxes
apartment = _duck_scene(REPO / "scenes" / "apartment" / "scene.json")
layout = json.loads((REPO / "robots" / "duck" / "sim" / "apartment_layout.json").read_text())
pollen = sorted((round(g["pos"][0] - g["size"][0], 3), round(g["pos"][0] + g["size"][0], 3), round(g["pos"][1] - g["size"][1], 3),
                 round(g["pos"][1] + g["size"][1], 3), round(g["pos"][2] - g["size"][2], 3), round(g["pos"][2] + g["size"][2], 3))
                for g in layout["geoms"] if g["name"] in ("floor_w", "floor_e", "floor_corridor_s", "floor_corridor_n"))
ours = sorted(rect(f) for f in apartment.floors)
check("the apartment's floors are Pollen's four slabs", ours == pollen, f"{ours} vs {pollen}")
check("the apartment's id is kept", apartment.id == "apartment", apartment.id)
check("the stair treads are boxes, below the floor", sum(1 for b in apartment.boxes if b.name.startswith("stair_") and b.z1 < 0) == 4)

# no drop: one slab over the bounds
flat = _duck_scene(scene_file("flat", {"id": "flat", "bounds": [-1, 2, -3, 4], "boxes": [], "hazards": []}))
check("a scene with no drop has one slab over its bounds", [rect(f) for f in flat.floors] == [(-1, 2, -3, 4, -0.01, 0.0)], [rect(f) for f in flat.floors])

# a scene's own floors are used as they are
own = {"id": "own", "bounds": [0, 1, 0, 1], "boxes": [], "hazards": [],
       "floors": [{"name": "slab", "cx": 0.5, "cy": 0.5, "hx": 0.5, "hy": 0.5, "z0": -0.02, "z1": 0.0, "yaw": 0.0}]}
check("a scene's own floors are kept", [rect(f) for f in _duck_scene(scene_file("own", own)).floors] == [(0, 1, 0, 1, -0.02, 0.0)])

# a drop turned by a yaw: refused, not guessed
turned = {"id": "turned", "bounds": [0, 4, 0, 4], "boxes": [],
          "hazards": [{"name": "hole", "kind": "drop", "x0": 1, "x1": 2, "y0": 1, "y1": 2, "depth": 0.3, "yaw": 0.4}]}
try:
    _duck_scene(scene_file("turned", turned))
    check("a turned drop is refused", False, "no refusal")
except Refused as exc:
    check("a turned drop is refused", exc.code == "no_floors", exc.code)

# no bounds and no floors: still refused
try:
    _duck_scene(scene_file("bare", {"id": "bare", "boxes": [], "hazards": []}))
    check("a scene with neither floors nor bounds is refused", False, "no refusal")
except Refused as exc:
    check("a scene with neither floors nor bounds is refused", exc.code == "no_floors", exc.code)

print("FAIL" if failures else "PASS", f"test_duck_floors ({len(failures)} failed)" if failures else "test_duck_floors")
raise SystemExit(1 if failures else 0)
