"""A thing the camera's model has seen is in the way of the route from its first sighting (docs/wip/NAVIGATION-PLAN.md step 6), and out of it again when later pictures from other places show its place
without it. No model, no simulator.
Run: `uv run python tests/test_sighted.py` in libs/navcore."""

import math
import threading
import types

from navcore.grid import CostGrid, plan
from navcore.navigator import Navigator
from navcore.perception import Intake, PoseTrail, look
from navcore.server import GoalRun
from worldmodel.objects import Limits
from worldmodel.semantic_map import SemanticMap, Tracked

from support import check, finish

S = 1_000_000_000
W, H, RES = 60, 40, 0.05        # 3 m by 2 m of free floor in a wall
GRID = {"res_m": RES, "origin": [0.0, 0.0], "width": W, "height": H, "cells": "".join("#" if x in (0, W - 1) or y in (0, H - 1) else "." for y in range(H) for x in range(W))}
LIMITS = Limits(walk_over_m=0.01, overhead_m=0.3, stand_m=0.25, assoc_m=0.15, unique_m=1.5, vantage_m=0.25, vantage_rad=0.26)
INFO = {"period_s": 3.0, "range_m": 4.0, "max_answer_age_s": 8.0, "segment": "vision.point", "budget": None}


def robot(sighted=True):
    nav = Navigator.__new__(Navigator)
    nav.semantic, nav._sem_lock, nav.blocked, nav.keepout, nav._map_raw = SemanticMap({"blue_cube": {}}, limits=LIMITS), threading.Lock(), [], [], GRID
    nav.sighted_costs, nav.frames_on, nav._t0, nav.said = sighted, False, 0.0, []
    nav.record = lambda **e: nav.said.append(e)
    nav._trail = PoseTrail(1000.0)
    nav.intake, nav.seq = Intake(INFO, nav._trail, 0), 0
    nav.localisation = types.SimpleNamespace(pose=lambda: (0.0, 0.0, 0.0), to_map=lambda p: p)
    nav.loc = types.SimpleNamespace(memory_pending=lambda: False)
    return nav


def picture(nav, pose, *cubes, cut=False):
    """One answered picture taken standing at `pose` that has the cubes at these places of the map; `cut`: by the picture's side."""
    nav.seq += 1
    t = nav.seq * 10 * S
    for k in range(-2, 3):
        nav._trail.add(t + k * S // 20, pose, 0)
    c, s = math.cos(pose[2]), math.sin(pose[2])
    found = []
    for x, y in cubes:
        dx, dy = x - pose[0], y - pose[1]
        found.append({"kind": "blue_cube", "x": c * dx + s * dy, "y": -s * dx + c * dy, "radius": 0.05, "z0": 0.0, "z1": 0.1, "range_m": math.hypot(dx, dy), "confidence": 0.5,
                      "source": "perception:stand-in", "evidence": {"ranged_by": "depth", **({"cut": True} if cut else {})}})
    answer = {"wall_ns": t + 3 * S, "seq": nav.seq, "status": "answer", "final": False, "captured_at_ns": t, "answered_at_ns": t + 2 * S, "detections": found, "dropped": []}
    look(nav, types.SimpleNamespace(detect=lambda: answer), nav.intake, 69.0)


def nearest(nav, start=(0.4, 1.0), goal=(2.6, 1.0), cube=(1.5, 1.0)) -> float:
    """How near the planned way passes to the cube's place."""
    costs = CostGrid.from_map_grid(GRID, lethal_m=0.15, inflate_m=0.31).with_points(nav.semantic_points())
    return min(math.dist(p, cube) for p in plan(costs, start, goal))


CUBE = (1.5, 1.0)
nav = robot()
check("with nothing seen the way goes straight", nearest(nav) < 0.06, nearest(nav))
picture(nav, (0.4, 1.0, 0.0), CUBE)
check("seen once and not confirmed, the way goes round it", not nav.semantic.confirmed() and nearest(nav) > 0.18, nearest(nav))
picture(nav, (0.4, 1.0, 0.0))
picture(nav, (0.4, 1.0, 0.0))
picture(nav, (0.4, 1.0, 0.0))
check("missed again and again from one place, it is still in the way: one hidden or misread view is no proof", nearest(nav) > 0.18, nearest(nav))
picture(nav, (0.5, 0.6, 0.3))
check("missed from two places, it is not in the way any more", nearest(nav) < 0.06, nearest(nav))
check("... and the run says so", [c for e in nav.said if e["event"] == "semantic" for c in e["changes"]][-1] == ["gone", "blue_cube_1"], [e for e in nav.said if e["event"] == "semantic"])
picture(nav, (0.5, 0.6, 0.3), CUBE)
check("seen again, it is in the way again", nearest(nav) > 0.18, nearest(nav))

nav = robot()
picture(nav, (0.4, 1.0, 0.0), CUBE)
for pose in ((0.4, 1.0, math.pi), (0.6, 1.0, math.pi / 2), (0.9, 0.4, -math.pi / 2), (0.4, 1.4, math.pi)):
    picture(nav, pose)
check("pictures that do not show its place say nothing of it", nearest(nav) > 0.18, nearest(nav))

nav = robot()
for _ in range(3):
    picture(nav, (0.4, 1.0, 0.0), CUBE)
for pose in ((0.5, 0.6, 0.3), (0.4, 1.4, -0.3), (0.8, 1.0, 0.0)):
    picture(nav, pose)
check("a confirmed one is not dropped by a few misses", nav.semantic.confirmed() and nearest(nav) > 0.18, nearest(nav))

# close by, a cube is cut from about 25 degrees off the middle, well inside the field a miss is counted in: a picture that has a part of it is no miss of it
AT_SIDE = ((1.17, 0.86, -0.05), (1.51, 0.64, 1.15), (1.37, 1.34, -1.65))        # 0.36 m from the cube, 25 degrees off the middle, three places apart
for much, times in (("seen once", 1), ("confirmed", 3)):
    nav = robot()
    for _ in range(times):
        picture(nav, (0.4, 1.0, 0.0), CUBE)
    for pose in AT_SIDE:
        picture(nav, pose, (1.52, 1.02), cut=True)
    o = nav.semantic.objects
    check(f"a cube {much} and then cut by the picture's side from three places is not missed, and not counted or moved by it", len(o) == 1 and not o[0].gone and o[0].misses == 0 and o[0].n == times
          and math.dist((o[0].x, o[0].y), CUBE) < 1e-6, [(q.x, q.y, q.n, q.misses, q.gone) for q in o])
nav = robot()
picture(nav, (0.4, 1.0, 0.0), CUBE)
for pose in AT_SIDE:
    picture(nav, pose, (2.4, 1.5), cut=True)
check("... a cut one somewhere else is no reason to keep it", nav.semantic.objects[0].gone, [(q.x, q.n, q.misses) for q in nav.semantic.objects])

nav = robot(sighted=False)
picture(nav, (0.4, 1.0, 0.0), CUBE)
check("a navigator that reads no answers of a model plans as before", nearest(nav) < 0.06 and not nav.semantic_points(), nearest(nav))

# what Mission Control is told: a thing found not to be there is news, though it was seen no more often and has not moved
told = GoalRun.__new__(GoalRun)
told.nav, told.seed_ids, told.kinds, told._lock, told.decisions, told.anomalies = types.SimpleNamespace(semantic=SemanticMap({"ball": {}}, limits=LIMITS), _sem_lock=threading.Lock()), {}, {}, threading.Lock(), [], []
told.state = told.reason = told.result = told.broken = told.run_key = None
told._progress = dict
told.nav.semantic.objects.append(Tracked("ball_1", "ball", 1.0, 1.0, []))
first = told.snapshot()
check("the same map is not sent twice", told.snapshot(objects_since=first["objects_v"])["objects"] is None)
told.nav.semantic.drop("ball_1")
again = told.snapshot(objects_since=first["objects_v"])["objects"]
check("a guess the robot ruled out is told, as gone", again is not None and again[0]["gone"] is True, again)
finish("SIGHTED")
