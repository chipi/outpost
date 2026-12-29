"""A safety stop asks the wall rule before it remembers its echo (2026-12-29, docs/wip/SENSOR-SCAN.md 1b): of 669 stops of the camera robot 445 had
a known wall to explain the echo, and every one was stored on the axis all the same; 94 stood 0.10 m or more from anything real. The memory asks the
rule for every other frame. No robot, no simulator.

    uv run python tests/test_stop_known_wall.py"""

import math

from navcore import plugins
from navcore.navigator import Navigator

from support import check, finish, profile

RES, W, H = 0.05, 60, 40


def world(*walls):
    """The planner's map: walls as (x0, x1, y0, y1)."""
    cells = ["#" if any(x0 <= (i % W + 0.5) * RES <= x1 and y0 <= (i // W + 0.5) * RES <= y1 for x0, x1, y0, y1 in walls) else "." for i in range(W * H)]
    return {"res_m": RES, "origin": [0.0, 0.0], "width": W, "height": H, "cells": "".join(cells)}


POSE = (1.0, 1.0, 0.0)
WALL_BESIDE = world((1.25, 1.35, 1.05, 1.60))         # its end 10 degrees to the left of the axis: heard, though the way ahead is open


def after_stop(grid, range_m, placed=True, tag="ev3"):
    """What the memory holds after a stop on an echo at range_m."""
    nav = Navigator.__new__(Navigator)
    nav.range, nav.fp, nav.goal_clearance_m = plugins.load(profile(tag))["range_sensing"], profile(tag).footprint, None
    nav.blocked, nav._seen, nav._map_raw = [], set(), grid
    view = nav.range.derive({"range_m": range_m, "t_ns": 1, "seq": 1}, {"t_ns": 1}, 0.0, POSE)
    view.placed, nav._block = placed, view.block
    nav._newest_view = lambda: view
    nav._remember_stop(range_m * 1000.0, POSE)
    return nav.blocked


check("a wall the map has, off the axis, made the stop: nothing is put in the open way ahead", after_stop(WALL_BESIDE, 0.22) == [], after_stop(WALL_BESIDE, 0.22))
got = after_stop(world(), 0.22)
check("nothing on the map there: the obstacle is remembered straight ahead", len(got) == 1 and math.isclose(got[0][1], 1.0, abs_tol=0.01) and got[0][0] > 1.2, got)
got = after_stop(world((2.0, 2.1, 0.5, 1.5)), 0.22)
check("the map's wall is farther than the echo: something stands before it, and it is remembered", len(got) == 1, got)
got = after_stop(WALL_BESIDE, 0.22, placed=False)
check("a frame with no place cannot be put to the map: the return is remembered straight ahead, as before", len(got) == 1, got)
finish("STOP KNOWN WALL")
