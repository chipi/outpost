"""A scene's drop is a hole in the simulated floor: a camera sees it, a robot whose middle is over it falls, and a drive that stays off it is the drive it was on a whole floor.

    uv run --frozen python tests/test_mj_drop.py
"""

import json
import math
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("MUJOCO_GL", "egl")
import mujoco
import numpy as np

from outpost_mujoco import mj_scene
from outpost_mujoco.mj_world import MjWorld
from outpost_mujoco.render import Camera, OffscreenRenderer
from outpost_mujoco.world import Box, WorldParams, load_scene
from runfile.profile import load_profile

REPO = Path(__file__).resolve().parents[3]
FAILS = []


def check(what, ok, got=""):
    print(("ok   " if ok else "FAIL ") + what + ("" if ok else f"  got {got}"))
    if not ok:
        FAILS.append(what)


def area(rects):
    return sum((x1 - x0) * (y1 - y0) for x0, x1, y0, y1 in rects)


HOLE = (0.5, 0.9, -0.35, 0.35)
whole = mj_scene.floor_round([HOLE], (-2.0, 2.0, -2.0, 2.0))
check("the floor in pieces is the floor less the hole", abs(area(whole) - (16.0 - 0.28)) < 1e-9, whole)
check("and no piece reaches into it", all(x1 <= HOLE[0] or x0 >= HOLE[1] or y1 <= HOLE[2] or y0 >= HOLE[3] for x0, x1, y0, y1 in whole), whole)
two = mj_scene.floor_round([HOLE, (-1.0, 0.7, 0.0, 1.0), (1.5, 3.0, -3.0, -1.0)], (-2.0, 2.0, -2.0, 2.0))
check("two that overlap and one over the edge are taken off once", abs(area(two) - (16.0 - (0.28 + 1.7 - 0.2 * 0.35) - 0.5)) < 1e-9, area(two))

apart = load_scene(REPO / "scenes" / "apartment" / "scene.json")
check("Pollen's home gives its stairwell", apart[2].get("drops") == [(-0.4, 0.0, -1.4, -0.7)], apart[2].get("drops"))
check("a home without one says nothing, and is built as it was", "drops" not in load_scene(REPO / "scenes" / "open-floor" / "scene.json")[2])

with tempfile.TemporaryDirectory() as tmp:
    room = json.loads((REPO / "scenes" / "apartment" / "scene.json").read_text())
    (Path(tmp) / "scene.json").write_text(json.dumps({**room, "kind": "challenge"}))
    check("a challenge room keeps its flat floor", "drops" not in load_scene(Path(tmp) / "scene.json")[2])


def depth_down(drops, at):
    spec = mj_scene.scene_spec([Box("step", 0.7, 0.0, -0.5, -0.3, 0.2, 0.35)], [-2, 2, -2, 2], drops=drops)
    m = spec.compile()
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    cam = Camera(pos=(at[0], at[1], 1.0), rot=np.array([[1.0, 0, 0], [0, -1.0, 0], [0, 0, -1.0]]), fovy_deg=20.0, width=64, height=64)
    with OffscreenRenderer(m, 64, 64, d) as r:
        return float(r.render(cam)[1][32, 32])


check("a camera over the hole sees the step 0.3 m down", abs(depth_down([HOLE], (0.7, 0.0)) - 1.3) < 0.01, depth_down([HOLE], (0.7, 0.0)))
check("over the floor beside it, the floor", abs(depth_down([HOLE], (0.0, 0.0)) - 1.0) < 0.01, depth_down([HOLE], (0.0, 0.0)))
check("a scene with no drop: the whole floor, over the same place", abs(depth_down([], (0.7, 0.0)) - 1.0) < 0.01, depth_down([], (0.7, 0.0)))


ROBOT = REPO / "robots" / "ev3-base-oak"
PROFILE = load_profile(str(ROBOT / "profile.json"), "sim")
PARAMS = WorldParams.from_profile(PROFILE)
if not (REPO / "robots" / "ev3-base" / "meshes" / "chassis_collision.stl").is_file():
    print("SKIP the drives: no meshes in robots/ev3-base/meshes")
    sys.exit(1 if FAILS else 0)


def drive(drops, start, seconds, left=60, right=60, boxes=()):
    w = MjWorld(list(boxes), [-3, 3, -3, 3], PARAMS, start, robot=(ROBOT / "robot.xml").resolve(), drops=drops)
    rest = w.height()
    trace = []
    for _ in range(round(seconds / 0.02)):
        w.step(left, right, 0.02)
        trace.append((*w.pose(), w.height(), w.range_cm()))
    return w, rest, trace


w, rest, trace = drive([HOLE], (0.0, 0.0, 0.0), 6.0)
check("driven over the hole it falls", w.height() < rest - 0.1, (rest, w.height()))
before = [t for t in trace if t[0] < HOLE[0]]
check("and not before its middle is over it", before and min(t[3] for t in before) > rest - 0.01, min((t[3] for t in before), default=None))
w.reset((0.0, 0.0, 0.0))
for _ in range(50):
    w.step(0, 0, 0.02)
check("a reset puts it back on the floor, which carries it again", abs(w.height() - rest) < 0.002, (rest, w.height()))

top = Box("stair_1", 0.7, 0.0, -0.5, -0.1, 0.2, 0.35)
w, rest, _ = drive([HOLE], (0.0, 0.0, 0.0), 6.0, boxes=[top])
check("on the top step, 10 cm down, it counts as fallen by its own limit", w.height() < PROFILE.evaluator.fall_z_m, w.height())

beside = (0.0, -1.2, 0.0)
_, _, with_hole = drive([HOLE], beside, 6.0, 60, 52)
_, _, without = drive([], beside, 6.0, 60, 52)
check("a drive that stays off the hole is the same drive, to the last bit", with_hole == without, max(math.dist(a[:2], b[:2]) for a, b in zip(with_hole, without)))

print("FAIL" if FAILS else "PASS", len(FAILS))
sys.exit(1 if FAILS else 0)
