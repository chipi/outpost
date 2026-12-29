"""A search counts the floor its pictures showed: along the heading the robot stopped at, not the one it was asked to turn to (docs/wip/SENSOR-SCAN.md, 1d). The robot here stops each turn a few
degrees short; every picture is then answered. No simulator, no model.

    uv run --frozen python tests/test_search_floor.py"""

import math
import sys
from types import SimpleNamespace

from navcore.grid import CostGrid
from navcore.seen import Seeker
from navcore.viewpoints import Viewpoints

failed = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failed.append(name)


SHORT = math.radians(4.5)       # how far before the heading asked each turn stops: inside `face_tol` for this camera
HFOV = 70.0
N = 160                         # an open room of 8 m a side, cells of 0.05 m
RAW = {"res_m": 0.05, "origin": (-4.0, -4.0), "width": N, "height": N, "cells": "".join("#" if x in (0, N - 1) or y in (0, N - 1) else "." for y in range(N) for x in range(N))}


class Robot(Seeker):
    """A seeker whose turns stop short and whose picture along look k is answered when `answered(k)`; it keeps where each answered look was really taken."""

    def __init__(self, answered, confirmed_after=None, start=(-2.5, -2.5, 0.3)):
        self.pose, self.answered, self.confirmed_after, self.n, self.taken = start, answered, confirmed_after, 0, []
        grid = CostGrid(0.05, (-4.0, -4.0), N, N, [math.inf if c == "#" else 0.0 for c in RAW["cells"]])
        grid.with_points = lambda points: grid
        nav = SimpleNamespace(perception_info={"period_s": 1.0, "max_answer_age_s": 1.0, "range_m": 3.0}, perception_hfov_deg=HFOV, _map_raw=RAW, pivot_obstacle_m=0.2, blocked=[], abort=None,
                              semantic_points=list, grid=lambda: grid, go_to=self.drive, loc=SimpleNamespace(pose=lambda: self.pose), state=SimpleNamespace(latest={"t_ns": 0}),
                              intake=SimpleNamespace(final=None, placed=[], counts={"placed": 1, "unavailable": {}}, far=[], moving=False, why=None))
        super().__init__(nav, SimpleNamespace(note=lambda **kw: None), "red_cube", "red cube", 60.0, search=True)

    def drive(self, to, seconds):
        if self.n:
            return {"status": "stalled"}        # one place is enough
        self.pose = (*to, self.pose[2])
        return {"status": "reached"}

    def face(self, heading):
        self.pose = (*self.pose[:2], heading - SHORT)
        return True

    def look_here(self):
        k, self.n = self.n, self.n + 1
        if not self.answered(k):
            return 0
        self.taken.append(self.pose)
        return 1

    def known(self):
        return [1] if self.confirmed_after is not None and self.n >= self.confirmed_after else []


def shown(poses) -> set:
    """The floor in the pictures really taken."""
    v = Viewpoints(RAW, 0.75 * 3.0, 0.2)
    return set().union(*(v.sector(p[:2], p[2], math.radians(HFOV) / 2) for p in poses))


r = Robot(lambda k: k == 1)     # the look after the first turn is the one answered
check("the turn's error is one the seeker accepts", SHORT < r.face_tol, (SHORT, r.face_tol))
r.search(0)
extra = r.views.seen - r.views.view((-2.5, -2.5)) - shown(r.taken)
check("a search counts no floor that was in no picture: the robot stopped 4.5 degrees short of the heading asked", len(r.taken) == 1 and not extra, (len(r.taken), len(extra)))
missing = shown(r.taken) - r.views.seen
check("... and all of the floor that was", len(shown(r.taken)) > 20 and not missing, len(missing))

r = Robot(lambda k: True, confirmed_after=2)
ok, _ = r.look_round()
r.confirmed_after = None
check("a look round left for an object keeps the headings the robot stopped at", ok and [p[2] for p in r.looked_from] == [p[2] for p in r.taken], (r.looked_from, r.taken))

if failed:
    sys.exit(f"{len(failed)} failed: {failed}")
