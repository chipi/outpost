"""A named thing seen from nearer than the depth camera measures has a direction and no place: the robot looks at it again from further off, and only that look counts (the ball of the decide-near
comparison, 2026-12-30: named four times from 0.33 m, and the search drove on). No model, no simulator. Run: `uv run python tests/test_too_near.py` in libs/navcore."""

import math
import threading
import types

from navcore.grid import CostGrid
from navcore.seen import NEAR_LOOKS, Seeker
from worldmodel.objects import Limits
from worldmodel.semantic_map import Detection, SemanticMap

from support import check, finish

LIMITS = Limits(walk_over_m=0.01, overhead_m=0.3, stand_m=0.25, assoc_m=0.15, unique_m=1.5, vantage_m=0.25, vantage_rad=0.26)
DECIDE = types.SimpleNamespace(at_m=1.1, near_m=1.0, far_m=3.8, radius_m=0.08)
BLIND_M = 0.8           # nearer than this the camera has no depth
THING = (3.0, 0.0)


class Robot:
    """The navigator and the explorer a Seeker is given, in one, beside the thing from the start. `says(pose)`: the names the model gives there, each with its place; `free`: where it can stand."""

    def __init__(self, says, free=lambda x, y: True, start=(2.6, 0.0, 0.0), named=True):
        self.pose, self.says, self.free, self.n = start, says, free, 0
        self.semantic = SemanticMap({"ball": {"named": True} if named else {}}, limits=LIMITS)
        self.semantic.places_needed = 2
        self.perception_info, self.perception_hfov_deg, self.limits = {"period_s": 0.02, "max_answer_age_s": 0.1}, 69.0, LIMITS
        self.decide, self._sem_lock, self.abort, self.stood, self.notes = DECIDE, threading.RLock(), None, [], []
        self.loc = types.SimpleNamespace(pose=lambda: self.pose)
        self.intake = types.SimpleNamespace(moving=False, final=None, placed=[], far=set(), why=None, counts={"placed": 1, "unavailable": {}})
        self.state = types.SimpleNamespace(latest={"t_ns": 0})
        self.something_at, self.range = (lambda obj: True), types.SimpleNamespace(half_cone_rad=math.radians(15))

    def keep_lease(self) -> None:
        self.n += 1
        x, y, yaw = self.pose
        view = [(k, a, b) for k, a, b in self.says(self.pose) if abs(math.remainder(math.atan2(b - y, a - x) - yaw, math.tau)) < math.radians(34)]
        far = [q for q in view if math.dist((x, y), q[1:]) >= BLIND_M]
        near = [(k, x + 1.5 * (a - x), y + 1.5 * (b - y)) for k, a, b in view if math.dist((x, y), (a, b)) < BLIND_M]       # the floor it hides, beyond it
        c, s = math.cos(yaw), math.sin(yaw)
        with self._sem_lock:
            self.semantic.integrate([Detection(kind=k, x=c * (a - x) + s * (b - y), y=-s * (a - x) + c * (b - y), radius=0.08, z0=0.0, z1=0.3, range_m=math.dist((x, y), (a, b)), confidence=0.5, source="t")
                                     for k, a, b in far], self.pose)
        self.intake.placed.append({"captured_ns": self.n, "at": far, "toward": [], **({"too_near": near, "stood": (x, y)} if near else {})})

    def go_to_object(self, obj, pose, costs, timeout_s=0.0, face=None, back_m=0.0, apart=(), sees=lambda p: True) -> dict:
        r = LIMITS.stand_m + DECIDE.radius_m + back_m
        ring = [(obj.x + r * math.cos(math.radians(a)), obj.y + r * math.sin(math.radians(a))) for a in range(0, 360, 10)]
        ring = [p for p in ring if self.free(*p) and all(math.dist(p, q[:2]) > LIMITS.vantage_m for q in apart)]
        obj.summary()
        if not ring:
            return {"status": "refused", "why": "nowhere free to stand", "stand": None}
        x, y = min(ring, key=lambda p: math.dist(p, pose[:2]))
        self.pose = (x, y, math.atan2(obj.y - y, obj.x - x))
        self.stood.append(self.pose)
        self.state.latest["t_ns"] = self.n
        return {"status": "reached", "stand": self.pose, "why": None}

    def note(self, **e) -> None:
        self.notes.append(e)

    def grid(self):
        return None

    def nearer_than_placed(self, obj) -> float:
        return 0.0

    def second_look(self, *a) -> bool:
        return False


def search(robot) -> tuple:
    s = Seeker(robot, robot, "ball", "ball", 30.0)
    s.costs = lambda: None

    def face(heading):
        robot.pose, robot.state.latest["t_ns"] = (*robot.pose[:2], heading), robot.n
        return True

    s.face = face
    return s.run()


def outcomes(robot, event="from_further") -> list:
    return [e["outcome"] for e in robot.notes if e.get("event") == event]


def off(pose) -> float:
    return math.dist(pose[:2], THING)


r = Robot(lambda pose: [("ball", *THING)])
got = search(r)
check("a ball named from 0.4 m, where it has no place, is looked at from further off, decided and reached", got[0] == "reached" and outcomes(r) == ["seen"] and outcomes(r, "decided") == ["it"], (got, r.notes[-3:]))
check("... from where the camera has a depth of it", r.stood and off(r.stood[0]) > BLIND_M, [round(off(p), 2) for p in r.stood])

r = Robot(lambda pose: [("ball", *THING)] if off(pose) < BLIND_M else [])
got = search(r)
check("one that is a ball from near alone is not: never `reached`, and the look decides nothing else", got[0] == "not_found" and not outcomes(r, "decided"), (got, outcomes(r)))
check("... and the robot does not go back and forth for it", outcomes(r) == ["not_it"] and len(r.stood) == 1, (outcomes(r), len(r.stood)))

r = Robot(lambda pose: [("ball", pose[0] + 0.3 * math.cos(pose[2]), pose[1] + 0.3 * math.sin(pose[2]))])
got = search(r)
check("a model that has a ball under its nose wherever the robot looks costs a few drives and no more", got[0] != "reached" and len(outcomes(r)) == NEAR_LOOKS and len(r.stood) == NEAR_LOOKS, (got, outcomes(r)))

r = Robot(lambda pose: [("ball", *THING)], free=lambda x, y: off((x, y)) < 0.6)
got = search(r)
check("with no place to look at it from it could not be checked: said so, not `not_found`", got[0] == "failed" and "could not be checked" in (got[1] or "") and outcomes(r) == ["unchecked"], (got, outcomes(r)))

r = Robot(lambda pose: [("ball", *THING)], named=False)
got = search(r)
check("what the profile lists keeps its path", not outcomes(r) and not r.stood, (got, outcomes(r)))

r = Robot(lambda pose: [("ball", *THING)])
r.decide = None
got = search(r)
check("a profile with no distance to decide from steps off for nothing", not outcomes(r) and not r.stood, (got, outcomes(r)))

# ---- on a search, between two places: the robot stops beside it on the way round (as it did beside the ball) ----
N = 160                 # an open room of 8 m a side, cells of 0.05 m
RAW = {"res_m": 0.05, "origin": (-4.0, -4.0), "width": N, "height": N, "cells": "".join("#" if x in (0, N - 1) or y in (0, N - 1) else "." for y in range(N) for x in range(N))}


def floor_search(says) -> tuple:
    r = Robot(says, start=(-2.5, -2.5, 0.3))
    grid = CostGrid(0.05, (-4.0, -4.0), N, N, [math.inf if c == "#" else 0.0 for c in RAW["cells"]])
    r._map_raw, r.pivot_obstacle_m, r.perception_info = RAW, 0.2, {**r.perception_info, "range_m": 4.0}
    drives = []

    def go_to(stand, seconds):
        drives.append(tuple(stand))
        if len(drives) > 1:
            return {"status": "stalled", "why": "one place is enough"}
        r.pose, r.state.latest["t_ns"] = (2.6, 0.0, 2.0), r.n         # beside it, facing away: a turn brings it into the picture
        return {"status": "reached"}

    r.go_to = go_to
    s = Seeker(r, r, "ball", "ball", 30.0, search=True)
    s.costs, s.face = lambda: grid, lambda heading: r.state.latest.update(t_ns=r.n) or setattr(r, "pose", (*r.pose[:2], heading)) or True
    return r, s.run(), drives


r, got, drives = floor_search(lambda pose: [("ball", *THING)] if off(pose) < 1.8 else [])
check("a search that stops beside the ball looks again from further off, and reaches it", got[0] == "reached" and outcomes(r) == ["seen"] and outcomes(r, "decided") == ["it"] and len(drives) == 1, (got, outcomes(r), drives))
r, got, drives = floor_search(lambda pose: [("ball", *THING)] if off(pose) < BLIND_M else [])
check("... and one that is a ball from there alone is left, and the search goes on to the next place", got[0] == "not_found" and outcomes(r) == ["not_it"] and len(drives) > 1, (got, outcomes(r), len(drives)))

finish("TOO NEAR")
