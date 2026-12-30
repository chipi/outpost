"""An echo a confirmed object explains is remembered at that object, not on the sensor's axis (docs/wip/SENSOR-SCAN.md 1c, 2026-12-29): a cube off to
the side answered, and its echo stood in the open way ahead: 1,294 of the 1,708 false points of 242 saved camera robot runs. No robot, no simulator.

    uv run python tests/test_echo_object.py"""

import math
import threading
from types import SimpleNamespace

from navcore import plugins
from navcore.navigator import Navigator
from worldmodel.objects import Limits, Part
from worldmodel.semantic_map import CONFIRM_N, Detection, SemanticMap

from support import check, finish, profile

RES, W, H = 0.05, 60, 40
OPEN = {"res_m": RES, "origin": [0.0, 0.0], "width": W, "height": H, "cells": "." * (W * H)}
POSE = (1.0, 1.0, 0.0)
SX = 1.0 + plugins.load(profile("ev3"))["range_sensing"].mount_x_m


def cube(range_m, deg, side=0.10, confirmed=True):
    """A cube whose centre is range_m from the sensor, deg to the left of its axis."""
    x, y = SX + range_m * math.cos(math.radians(deg)), 1.0 + range_m * math.sin(math.radians(deg))
    return SimpleNamespace(confirmed=confirmed, x=x, y=y, parts=[Part(x, y, side / 2, side / 2, 0.0, 0.0, side)])


def remembered(range_m, *objects, stop=False, grid=OPEN, tag="ev3", semantic=None):
    nav = Navigator.__new__(Navigator)
    nav.range, nav.fp, nav.goal_clearance_m = plugins.load(profile(tag))["range_sensing"], profile(tag).footprint, None
    nav.blocked, nav._seen, nav._map_raw, nav._reread, nav._low_counts, nav.layer_m = [], set(), grid, [], False, 0.8
    nav.semantic = SimpleNamespace(answered=lambda: [o for o in objects if o.confirmed]) if objects else None
    nav.semantic = semantic or nav.semantic
    nav._sem_lock = threading.RLock()
    view = nav.range.derive({"range_m": range_m, "t_ns": 1, "seq": 1}, {"t_ns": 1}, 0.0, POSE)
    view.placed, nav._block = True, view.block
    nav._newest_view = lambda: view
    if stop:
        nav._remember_stop(range_m * 1000.0, POSE)
    else:
        nav._remember_frame(view, POSE)
    return nav.blocked


def on_axis(got):
    return len(got) == 1 and math.isclose(got[0][1], 1.0, abs_tol=0.01)


for stop in (False, True):
    by, m = ("a stop", 0.30) if stop else ("the memory", 0.55)
    side = cube(m + 0.05, 12)
    got = remembered(m, side, stop=stop)
    check(f"{by}: a confirmed cube 12 degrees off the axis gave the echo: it is remembered at the cube, and nothing in the way ahead", len(got) == 1 and side.parts[0].distance(got[0]) < 0.03 and abs(got[0][1] - (side.y - 0.05)) < 0.02, (got, side.y - 0.05))      # the corner nearest to the sensor
    check(f"{by}: with no object known the echo stays on the axis, as before", on_axis(remembered(m, stop=stop)))
    check(f"{by}: a cube seen and not confirmed explains nothing", on_axis(remembered(m, cube(m + 0.05, 12, confirmed=False), stop=stop)))
    check(f"{by}: a cube much farther than the echo did not give it: something stands before it", on_axis(remembered(m, cube(m + 0.45, 8), stop=stop)))
    check(f"{by}: a cube much nearer than the echo did not give it either", on_axis(remembered(m, cube(m - 0.25, 12), stop=stop)))
    check(f"{by}: a cube outside the cone did not", on_axis(remembered(m, cube(m + 0.05, 40), stop=stop)))
got = remembered(0.55, cube(0.60, 12), cube(0.72, -10))
check("of two cubes in the cone the one at the echo's range has it", len(got) == 1 and got[0][1] > 1.04, got)
got = remembered(0.55, cube(0.60, 0))
check("one straight ahead is remembered straight ahead", on_axis(got), got)
wall = {**OPEN, "cells": "".join("#" if 1.55 <= (i % W + 0.5) * RES <= 1.65 and 1.05 <= (i // W + 0.5) * RES <= 1.60 else "." for i in range(W * H))}
check("a wall the map has comes first: its echo is not remembered at all", remembered(0.50, cube(0.60, 12), grid=wall) == [], remembered(0.50, cube(0.60, 12), grid=wall))
m = SemanticMap({"cube": {}}, limits=Limits(walk_over_m=0.01, overhead_m=0.3, stand_m=0.25, assoc_m=0.15, unique_m=1.5, vantage_m=0.25, vantage_rad=0.26))
m.places_needed = 2
side = cube(0.60, 12)
for n in range(1, CONFIRM_N + 1):
    m.integrate([Detection("cube", side.x - POSE[0], side.y - POSE[1], 0.05, 0.0, 0.1, 0.6)], POSE)
    got = remembered(0.55, semantic=m)
    check(f"a cube a remote model saw {n} times from one place, so not sure yet: its echo is " + ("at the cube" if n == CONFIRM_N else "on the axis"),
          not m.confirmed() and (got[0][1] > 1.04 and m.objects[0].parts[0].distance(got[0]) < 0.03 if n == CONFIRM_N else on_axis(got)), got)
finish("ECHO OBJECT")
