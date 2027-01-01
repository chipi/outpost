"""The floor a robot that draws its own map has seen, and the floor that is not there (navcore.ground, minder). No robot, no simulator.

    cd libs/navcore && uv run --frozen python tests/test_ground.py
"""

import json
import math
import sys
import types
from pathlib import Path

from navcore import minder, recovery
from navcore.grid import LETHAL_COST, CostGrid, plan
from navcore.minder import Minder
from navcore.ground import CELL_M, LOOKS, Ground
from navcore.navigator import Navigator, off_unseen, plan_off_floor

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail != "" else ""))
    if not cond:
        failures.append(name)


HOLE = (1.0, 1.4, -0.35, 0.35)


def view(pose, hole=HOLE):
    """What a camera that measures from 0.8 to 1.8 m says of the floor, in the robot's frame."""
    floor, missing = [], []
    for i in range(-20, 21):
        for j in range(21):
            r, a = 0.8 + j * 0.05, i * math.radians(34) / 20
            x, y = r * math.cos(a), r * math.sin(a)
            c, s = math.cos(pose[2]), math.sin(pose[2])
            mx, my = pose[0] + c * x - s * y, pose[1] + s * x + c * y
            (missing if hole and hole[0] < mx < hole[1] and hole[2] < my < hole[3] else floor).append((x, y))
    return floor, missing


# ---- a place without floor -------------------------------------------------------------------------------------------------------
g = Ground(0.11)
changes = [g.take((0.0, 0.0, 0.0), *view((0.0, 0.0, 0.0)), 0.8) for _ in range(LOOKS)]
check("a hole counts after LOOKS views in a row and not before", changes == [False] * (LOOKS - 1) + [True] and g.points(), changes)
check("every point of it lies in the hole, but for the cell its edge cuts", all(HOLE[0] - CELL_M < x < HOLE[1] + CELL_M and HOLE[2] - CELL_M < y < HOLE[3] + CELL_M for x, y in g.points()))
n = len(g.points())
for _ in range(50):
    g.take((0.0, 0.0, 0.0), *view((0.0, 0.0, 0.0)), 0.8)
check("looked at on and on it stays the same points", len(g.points()) == n, (n, len(g.points())))
one = Ground(0.11)
one.take((0.0, 0.0, 0.0), *view((0.0, 0.0, 0.0)), 0.8)
for _ in range(5):
    one.take((0.0, 0.0, 0.0), *view((0.0, 0.0, 0.0), None), 0.8)
one.take((0.0, 0.0, 0.0), *view((0.0, 0.0, 0.0)), 0.8)
check("one bad picture now and then closes nothing", not one.points())
back = [g.take((0.0, 0.0, 0.0), *view((0.0, 0.0, 0.0), None), 0.8) for _ in range(LOOKS)]
check("seen as floor LOOKS times in a row, it is floor again", back == [False] * (LOOKS - 1) + [True] and not g.points(), (back, len(g.points())))

# ---- the far edge, which a low camera cannot tell from the floor beyond --------------------------------------------------------------
def strip(pose, near=0.0):
    """view(), but the last 0.15 m before the far edge are in doubt, and the edge is where the robot believes it, `near` nearer than it is."""
    floor, missing = view(pose, (HOLE[0] - near, HOLE[1] - near, *HOLE[2:]))
    far = HOLE[1] - near - 0.15
    c, s = math.cos(pose[2]), math.sin(pose[2])
    return floor, [p for p in missing if pose[0] + c * p[0] - s * p[1] < far], [p for p in missing if pose[0] + c * p[0] - s * p[1] >= far]


PAST = [(1.33, -0.9), (1.33, 0.9)]             # along the far edge, over the strip
d = Ground(0.11)
for _ in range(LOOKS):
    f_, m_, q_ = strip((0.0, 0.0, 0.0))
    d.take((0.0, 0.0, 0.0), f_, m_, 0.8, q_)
check("a place in doubt is a hole to the planner and to the body", any(x > 1.3 for x, _ in d.points()) and d.over([(1.33, -0.6), (1.33, 0.0)]) is not None and d.is_missing((1.33, 0.0)), len(d.points()))
single = Ground(0.11)
f_, m_, q_ = strip((0.0, 0.0, 0.0))
single.take((0.0, 0.0, 0.0), f_, [], 0.8, q_)
check("in doubt once, it is not floor it has seen", single.unseen([(1.33, -0.6), (1.33, 0.0)]) is not None and not single.points())
for _ in range(20):
    f_, m_, q_ = strip((0.1, 0.0, 0.0), near=0.06)
    d.take((0.1, 0.0, 0.0), f_, m_, 0.8, q_)
check("floor seen just past a view's own doubt, by a robot 6 cm off, does not lift it", d.is_missing((1.37, 0.0)))
for _ in range(LOOKS):
    d.take((2.4, 0.0, math.pi), *view((2.4, 0.0, math.pi), None), 0.8)
check("seen as floor by views with no doubt near it, it is floor", not d.points(), len(d.points()))

# ---- the frame of the map moves ---------------------------------------------------------------------------------------------------
g = Ground(0.11)
for _ in range(LOOKS):
    g.take((0.0, 0.0, 0.0), *view((0.0, 0.0, 0.0)), 0.8)
was = g.points()
for _ in range(40):
    g.move((0.02, -0.01, 0.01))
    g.move((0.013, 0.004, -0.01))
c, s, moved = 1.0, 0.0, was
for _ in range(40):
    for d in ((0.02, -0.01, 0.01), (0.013, 0.004, -0.01)):
        c, s = math.cos(d[2]), math.sin(d[2])
        moved = [(d[0] + c * x - s * y, d[1] + s * x + c * y) for x, y in moved]
check("eighty small moves of the map's frame carry it along with no rounding", max(math.dist(a, b) for a, b in zip(moved, g.points())) < 1e-6)

# ---- the map is put right, and the camera looks elsewhere ----------------------------------------------------------------------------
LINE = [(0.05 * i + 0.025, 0.525) for i in range(-10, 30)]          # a hole's edge, half a metre to the left
FLOOR = [(0.05 * i + 0.025, 0.05 * j + 0.025) for i in range(-10, 30) for j in range(-10, 10)]


def remembers(stands):
    """A robot that saw the edge from its first stand, and another 10 m on from its second."""
    nav = types.SimpleNamespace(blocked=[], fp=types.SimpleNamespace(radius_m=0.11), ring_m=0.15, loco=types.SimpleNamespace(cruise_mps=0.25, brake_mps2=1.0), record=lambda **e: None, move=lambda tw: None, _applied=types.SimpleNamespace(vx=0.0))
    nav.localisation = types.SimpleNamespace(pose=lambda: (0.5, 0.05, math.pi / 2), rest=None, stands=stands, begun_again=False)
    own = Minder(nav)
    own._sees_floor = True
    own.placed()
    for at in ((0.0, 0.0, 0.0), (10.0, 0.0, 0.0)):
        for _ in range(LOOKS):
            own.ground.take(at, FLOOR, LINE)
    return own


own = remembers([[1, 0.0, 0.0, 0.0], [2, 10.0, 0.0, 0.0]])
before, drove = own.ground.points(), own.forward(0.17, 0.0)
own.nav.localisation.stands = [[1, 0.0, -0.12, 0.0], [2, 10.0, 0.0, 0.0]]
own.placed()
here, there = ([p for p in own.ground.points() if (p[0] < 5) == first] for first in (True, False))
check("the map put right by 12 cm where the edge was seen, the edge goes with it", all(abs(y - 0.405) < 1e-6 for _, y in here) and len(here) == len(LINE), here[:2])
check("... and what was seen from a place that did not move stays", sorted(there) == sorted(p for p in before if p[0] > 5))
check("the robot beside it, its camera turned away, is held 12 cm sooner", drove == 0.17 and own.forward(0.17, 0.0) == 0.0, drove)
for k in range(1, 41):
    own.nav.localisation.stands = [[1, 0.0, -0.12 + 0.003 * k, 0.0], [2, 10.0, 0.0, 0.0]]
    own.placed()
check("forty corrections of 3 mm are not lost for being small, and do not add up to more", all(abs(y - 0.525) < 0.0101 for x, y in own.ground.points() if x < 5), max(abs(y - 0.525) for x, y in own.ground.points() if x < 5))
own.nav.localisation.stands = [[2, 10.0, 0.2, 0.0]]
own.placed()
check("a place the map no longer has goes with the nearest one left", all(abs(y - 0.725) < 0.0101 for x, y in own.ground.points() if x < 5), own.ground.points()[:1])

two = remembers([[1, 0.0, 0.0, 0.0], [2, 10.0, 0.0, 0.0]])
two.nav.localisation.stands = [[1, 0.0, 0.0, 0.0], [2, 0.0, -0.3, 0.0]]         # the second place turns out to be the first: its floor falls on the hole
two.placed()
check("where seen floor and a hole fall together, the hole stays", all(two.ground.is_missing(p) for p in LINE), sum(not two.ground.is_missing(p) for p in LINE))

# the map begun again: another frame, 3 m and a quarter turn from the last. The navigator has moved the memory with the robot.
new = remembers([[1, 0.0, 0.0, 0.0], [2, 10.0, 0.0, 0.0]])
held = new.ground.points()
d = (3.0, 1.0, math.pi / 2)
new.ground.move(d)
at = (d[0] - 0.2, d[1] + 0.5, math.pi)
new.nav.localisation = types.SimpleNamespace(pose=lambda: at, rest=None, stands=[[9, 0.0, 0.0, 0.0]], begun_again=True)
new.placed()
where = [(d[0] - y, d[1] + x) for x, y in held]
check("on a map begun again the holes stay where they are from the robot", len(new.ground.points()) == len(held) and max(min(math.dist(a, b) for b in where) for a in new.ground.points()) < 0.03, len(new.ground.points()))
check("... floor beside it that its camera is too near to see is still floor, and farther off none is", new.ground._known((at[0], at[1])) and not new.ground._known((d[0], d[1] + 10.0)))
ended = new._other_map()
check("... and the leg to a place of the old map ends, once, and says why", ended["status"] == "failed" and "new map" in ended["why"] and new._other_map() is None, ended)

# ---- floor nobody saw -------------------------------------------------------------------------------------------------------------
g = Ground(0.11)
g.take((0.0, 0.0, 0.0), *view((0.0, 0.0, 0.0), None), 0.8)
check("where it starts it is not locked in: every way out as far as its camera's nearest is taken as given",
      all(g.unseen([(0.0, 0.0), (0.8 * math.cos(a), 0.8 * math.sin(a))]) is None for a in [k * math.tau / 16 for k in range(16)]))
check("and on over the floor it saw", g.unseen([(0.0, 0.0), (1.7, 0.0)]) is None)
off = g.unseen([(0.0, 0.0), (-1.5, 0.0)])
check("behind it, past that, nobody saw the floor", off is not None and -1.1 < off[0] < -0.9, off)
check("said once", g.shut(off) and not g.shut(off))
check("and the place is one to stay away from", any(math.dist(p, off) < 0.05 for p in g.closed()) and not g.points())
g.take((-0.0, 0.0, math.pi), *view((0.0, 0.0, math.pi), None), 0.8)
check("until the camera sees its floor", not g.closed() and g.unseen([(0.0, 0.0), (-1.5, 0.0)]) is None, g.closed())
g.take((-3.0, 1.02, 0.0), [], [], 0.8)
check("where the robot's middle was is floor, and nothing beside it", g._known((-3.0, 1.02)) and not g._known((-3.0, 1.12)))

# ---- the minder stops, and the plan goes round -------------------------------------------------------------------------------------
sent, said = [], []
nav = types.SimpleNamespace(ring_m=0.15, loco=types.SimpleNamespace(cruise_mps=0.5, brake_mps2=1.0), fp=types.SimpleNamespace(radius_m=0.11), move=lambda tw: sent.append(tw.vx), record=lambda **e: said.append(e["event"]), blocked=[], _keep_blocked=None,
                            loc=types.SimpleNamespace(_odom=[(0, (0, 0, 0)), (10, (0, 0, 0))]), abort=None,
                            localisation=types.SimpleNamespace(pose=lambda: (0.9, 0.0, 0.0), to_map=lambda p: p, rest=None, lost=False, ended=False))
m = minder.Minder(nav)
st = types.SimpleNamespace(target_index=0)
nav._following = ([(1.5, 0.0), (2.5, 0.0)], st)
m.ground.take((0.0, 0.0, 0.0), [], [], 0.8)
m.mind()
check("a robot whose sensors say nothing of the floor is not held", not sent and not said)
m.sight({"captured_at_ns": 5, "points": [], "field": {"near_m": 0.8}, "floor": [], "floor_missing": []})
m.take()
m.mind()
check("floor unseen just ahead of it: it stops, says so, and asks for a new plan", sent and sent[-1] == 0.0 and said == ["floor_unseen"] and m.plan_again() and not m.plan_again(), (sent, said))
sent.clear()
for _ in range(20):
    m.ground.take((0.0, 0.0, 0.0), *view((0.0, 0.0, 0.0), None), 0.8)
m.mind()
check("how far it looks ahead is its own stopping distance: its radius, 0.4 s at its speed, and its braking", abs(m._stop_m() - (0.11 + 0.2 + 0.125)) < 1e-9, m._stop_m())
check("seen, it drives on", not sent and not m.plan_again(), sent)
floor, missing = view((0.0, 0.0, 0.0))
for _ in range(LOOKS):
    m.sight({"captured_at_ns": 5, "points": [], "field": {"near_m": 0.8}, "floor": floor, "floor_missing": missing})
    m.take()
check("a hole in the camera's views is said once and planned again for", said.count("floor_missing") == 1 and m.plan_again(), said)

other = types.SimpleNamespace(keepout=[(1.0, 2.0)], semantic=None, object_costs=False, sighted_costs=False, _own=None)
n = m.ground._floor.copy()
m.sight({"captured_at_ns": 15, "points": [], "floor": [(3.0, 3.0)], "floor_missing": []})
m.take()
early = m.ground._floor == n
nav.loc._odom.append((20, (0, 0, 0)))
m.take()
check("a view that came before the odometry of its instant waits for it and is not lost", early and m.ground._known((3.0, 3.0)))

check("the planner's points of a robot that draws no map are what they were", Navigator.semantic_points(other) == [(1.0, 2.0)])
other._own = m
check("of one that does, the hole's with them", len(Navigator.semantic_points(other)) == 1 + len(m.ground.points()) > 1)
feet = Ground(0.11)
feet.take((0.0, 0.0, 0.0), [], [])
feet.shut((0.2, 0.0))
check("an unseen place at its feet holds the robot and does not shut it in; from farther off it is one to stay away from",
      feet.closed((0.1, 0.0, 0.0), 0.15) == [] and len(feet.closed((-0.2, 0.0, 0.0), 0.15)) == 1 and feet.unseen([(0.0, 0.0), (0.3, 0.0)]) is not None)

side = Ground(0.11)
seen_to_the_right = [(0.3 + 0.05 * i, -0.05 * j) for i in range(30) for j in range(12)]
side.take((0.0, 0.0, 0.0), seen_to_the_right, [])
y = 0.0
for i in range(30):
    if side.unseen([(0.5 + 0.03 * i, y), (0.53 + 0.03 * i, y + 0.03)]) is None:
        y += 0.03
    side.take((0.53 + 0.03 * i, y, 0.0), [], [])
check("drifting sideways along the line where the seen floor ends, it does not make its own floor", y <= 0.15, y)
beside_way = Ground(0.11)
beside_way.take((0.0, 0.0, 0.0), [(0.05 * i, 0.05 * j) for i in range(60) for j in range(-12, 13) if not (1.1 <= 0.05 * i <= 1.9 and 0.05 * j <= -0.05)], [])
drive, line = [], [(0.02 * i, -0.02) for i in range(150)]
for i in range(len(line)):                      # a place beside the way nobody saw, and it is a hole: the body's edge comes over it, its middle never
    if beside_way.unseen(line[i:i + 22], 0.15):
        break
    drive.append(line[i])
edge = max(x for x, _ in drive) + 0.11
check("unseen floor beside its middle line: it stops before its edge is over it", 0.5 < edge < 1.1, edge)
beside_way.body_m = 0.0
check("which a look along the middle line alone did not do", beside_way.unseen(line, 0.15) is None)
fence = Ground(0.11)
fence.take((0.0, 0.0, 0.0), seen_to_the_right, [])
fence.shut((1.0, 0.3), 0.15)
near = [p for p in fence.closed() if math.dist(p, (1.0, 0.3)) <= 0.2]
check("an unseen place is closed with the unseen ones round it, and no seen one", len(near) > 15 and not any(fence._known(p) for p in near), len(near))
# 2027-01-01, a counted drive: the places it closed inside a door stayed closed on floor its camera had seen round them, and it never went into the room
across = lambda x0, x1: [(x0 + 0.05 * i, -0.475 + 0.05 * j) for i in range(round((x1 - x0) / 0.05)) for j in range(20)]     # noqa: E731
gaps = Ground(0.11)
gaps.take((0.0, 0.0, 0.0), across(0.825, 1.5), [])
gaps.shut((1.675, 0.0), 0.15)
gaps.take((0.0, 0.0, 0.0), [p for p in across(0.825, 2.0) if int(p[0] / 0.05) % 2], [])
check("a closed place opens by the measure that closed it: floor seen on both sides of it", not gaps.closed(), len(gaps.closed()))
shifted = Ground(0.11)
shifted.lie([[1, 0.0, 0.0, 0.0]])
shifted.take((0.0, 0.0, 0.0), across(0.825, 1.5), [])
shifted.shut((1.675, 0.0), 0.15)
shifted.lie([[1, 0.0, 0.0, 0.0], [2, 4.0, 0.0, math.pi]])
shifted.take((4.0, 0.0, math.pi), across(0.825, 2.0), [])
held = len(shifted.closed())
shifted.lie([[1, 0.5, 0.0, 0.0], [2, 4.0, 0.0, math.pi]])
check("and so does one the corrected map lays on seen floor", held > 10 and not shifted.closed(), (held, len(shifted.closed())))
core = types.SimpleNamespace(drops=[], edges=[], suspects=types.SimpleNamespace(points=lambda: []), _own=m)
check("a recovery is told of the hole as of a drop", Navigator.hazards(core) == m.no_floor() + m.not_seen() and len(m.no_floor()) > 1)
beside = types.SimpleNamespace(no_floor=lambda: [(0.0, 0.2)], not_seen=lambda: [])
core._own = beside
haz = recovery.hazard((0.0, 0.0, 0.0), Navigator.hazards(core), [(0.0, -0.18)], drop_m=0.4, obstacle_m=0.4)
check("a hole on its left and a wall nearer on its right: it turns from the hole", haz == ((0.0, 0.2), "drop") and recovery.turn_away((0.0, 0.0, 0.0), haz[0]) == -1.0, haz)
check("and does not creep at a hole ahead", recovery.drop_ahead((0.0, 0.0, math.pi / 2), Navigator.hazards(core), within_m=0.4, cone_deg=40))

# ---- a doorway whose middle was seen -------------------------------------------------------------------------------------------------
W, H = 40, 40
walls = "".join("#" if i == 20 and not 16 <= j <= 23 else "." for j in range(H) for i in range(W))          # a wall across, with a door 0.4 m wide
door = {"res_m": 0.05, "origin": [0.0, 0.0], "width": W, "height": H, "cells": walls}
posts = [(1.025, 0.825), (1.025, 1.175)]                                                                     # at its sides the floor was not seen


def through(ringed, closed):
    nav = types.SimpleNamespace(_own=types.SimpleNamespace(no_floor=lambda: ringed, not_seen=lambda: closed), fp=types.SimpleNamespace(radius_m=0.11))
    return plan(off_unseen(nav, CostGrid.from_map_grid(door, lethal_m=0.15, inflate_m=0.31).with_points(ringed)), (0.3, 1.0), (1.7, 1.0))


way = through([], posts)
check("unseen floor at the sides of a doorway leaves the way through its middle", bool(way) and min(math.dist(p, q) for p in way for q in posts) >= 0.11, len(way or []))
check("a hole nearer its middle shuts it, and so does unseen floor there: the body would be over it", not through([(1.025, 0.925), (1.025, 1.075)], []) and not through([], [(1.025, 0.925), (1.025, 1.075)]))
check("and unseen floor right across it shuts it", not through([], [(1.025, 0.025 + 0.05 * j) for j in range(16, 24)]))
# The plan keeps farther off than the check that holds the robot: a way the check refuses is no way (2027-01-01: planned 11 to 12 cm from unseen floor, held there, and planned the same again)
open_ = {"res_m": 0.05, "origin": [0.0, 0.0], "width": 60, "height": 40, "cells": "." * 2400}
edge = [(1.025 + 0.05 * i, 0.975) for i in range(20)]            # unseen floor, or a hole, along the straight way


def round_it(ringed, closed):
    nav = types.SimpleNamespace(_own=types.SimpleNamespace(no_floor=lambda: ringed, not_seen=lambda: closed), fp=types.SimpleNamespace(radius_m=0.11), ring_m=0.15, localisation=types.SimpleNamespace(pose=lambda: (0.3, 1.0, 0.0)))
    way = plan(off_unseen(nav, CostGrid.from_map_grid(open_, lethal_m=0.15, inflate_m=0.31).with_points(ringed), planning=True), (0.3, 1.0), (2.7, 1.0))
    return min(math.dist(p, q) for p in way for q in ringed + closed)


check("a plan stays a cell farther from unseen floor than the robot's body needs", round_it([], edge) >= 0.11 + CELL_M, round_it([], edge))
check("and from a hole than its ring", round_it(edge, []) >= 0.15 + CELL_M, round_it(edge, []))
# 2027-01-01: that cell more shut the passage west of a stairwell, and 73 legs were refused from one place in it
passage = {"res_m": 0.05, "origin": [0.0, 0.0], "width": 60, "height": 40, "cells": "".join("#" if 15 <= i <= 40 and not 17 <= j <= 24 else "." for j in range(40) for i in range(60))}


def past(ringed, closed, own=True):
    nav = types.SimpleNamespace(_own=types.SimpleNamespace(no_floor=lambda: ringed, not_seen=lambda: closed) if own else None, fp=types.SimpleNamespace(radius_m=0.11), ring_m=0.15, localisation=types.SimpleNamespace(pose=lambda: (0.3, 1.05, 0.0)))
    grids = lambda ring, margin: off_unseen(nav, CostGrid.from_map_grid(passage, lethal_m=ring, inflate_m=0.31).with_points([]), planning=True, margin_m=margin)     # noqa: E731
    return plan_off_floor(grids, (0.3, 1.05), (2.7, 1.05), (0.15,), own)


beside_hole = [(0.775 + 0.05 * i, 0.875) for i in range(26)]
way, _, ring, margin = past(beside_hole, [])
check("a passage beside a hole, wide enough for the hole's ring and not for a cell more, stays open", bool(way) and ring == 0.15 and margin == 0.0, (way, margin))
check("its way keeps the hole's ring", bool(way) and min(math.dist(p, q) for p in way for q in beside_hole) >= 0.15)
check("where there is room the plan keeps the cell more", past([(0.775, 0.3)], [])[3] == CELL_M)
check("a passage too narrow for the ring stays shut", past([(x, 0.925) for x, _ in beside_hole] + [(x, 1.175) for x, _ in beside_hole], [])[0] is None)
check("a robot that draws no map keeps its grid", off_unseen(types.SimpleNamespace(_own=None), grid := CostGrid.from_map_grid(door, lethal_m=0.15, inflate_m=0.31)) is grid)

# ---- a home's landing beside its stairwell -----------------------------------------------------------------------------------------
REPO = Path(__file__).resolve().parents[3]
home = json.loads((REPO / "scenes" / "apartment" / "scene.json").read_text())
fp = json.loads((REPO / "robots" / "ev3-base-oak" / "profile.json").read_text())["footprint"]
x0, x1, y0, y1 = home["bounds"]
w, h = round((x1 - x0) / 0.05), round((y1 - y0) / 0.05)
cells = ["."] * (w * h)
for b in home["boxes"]:
    if b["z1"] <= 0.05 or b["z0"] >= fp["height_m"]:
        continue
    for i in range(max(0, int((b["cx"] - b["hx"] - x0) / 0.05)), min(w, math.ceil((b["cx"] + b["hx"] - x0) / 0.05))):
        for j in range(max(0, int((b["cy"] - b["hy"] - y0) / 0.05)), min(h, math.ceil((b["cy"] + b["hy"] - y0) / 0.05))):
            cells[j * w + i] = "#"
drop = home["hazards"][0]
hole = [(drop["x0"] + (i + 0.5) * 0.05, drop["y0"] + (j + 0.5) * 0.05) for i in range(round((drop["x1"] - drop["x0"]) / 0.05)) for j in range(round((drop["y1"] - drop["y0"]) / 0.05))]
costs = CostGrid.from_map_grid({"res_m": 0.05, "origin": [x0, y0], "width": w, "height": h, "cells": "".join(cells)}, lethal_m=fp["lethal_m"], inflate_m=fp["inflate_m"]).with_points(hole)
for name, at in {"kitchen": (-3.25, 1.75), "living": (-1.85, -1.95), "corridor": (-0.15, -2.35), "bath": (2.65, -1.85), "office": (1.95, 0.05), "bedroom": (2.45, 2.45)}.items():
    way = plan(costs, (0.0, 2.3), at)
    near = min((math.dist(p, q) for p in way or [] for q in hole), default=math.inf)
    check(f"with the stairwell closed and the rings as the profile has them there is a way to the {name}, off the hole", bool(way) and near >= fp["lethal_m"], (len(way or []), round(near, 2)))
    check(f"and it crosses no lethal cell ({name})", all(costs.at(*costs.cell(*p)) < LETHAL_COST for p in way or []))


# ---- what a command may do, whatever the plan (2027-01-01: a stop that only asked for a new plan got the same plan, and it crept over the stairwell's edge) ----


def creeps(veto, known=lambda x, y: x < 1.0, missing=(), vyaw=0.0, start=(0.3, 0.0, 0.0)):
    """A robot told to go forward again and again by a plan that never changes. Where its middle ends."""
    told = []
    nav = types.SimpleNamespace(fp=types.SimpleNamespace(radius_m=0.11), ring_m=0.15, loco=types.SimpleNamespace(cruise_mps=0.25, brake_mps2=1.0), record=lambda **e: told.append(e), _applied=types.SimpleNamespace(vx=0.0), _following=None, move=lambda tw: None)
    at = [start]
    nav.localisation = types.SimpleNamespace(pose=lambda: at[0], rest=None)
    own = Minder(nav)
    own._sees_floor = True
    floor = [(0.05 * i + 0.025, 0.05 * j + 0.025) for i in range(60) for j in range(-12, 12)]
    for _ in range(3):
        own.ground.take((0.0, 0.0, 0.0), [q for q in floor if known(*q)], list(missing))
    for _ in range(200):
        x, y, yaw = at[0]
        vx = own.forward(0.17, vyaw) if veto else 0.17
        yaw += vyaw * 0.1
        at[0] = (x + vx * 0.1 * math.cos(yaw), y + vx * 0.1 * math.sin(yaw), yaw)
    return at[0], told, own, floor


free = creeps(False)[0]
held, told, own, floor = creeps(True)
check("told forward 200 times towards floor nobody saw, it goes no farther than its body still stands on seen floor", free[0] > 3.0 and 0.6 < held[0] <= 0.89, (free, held))
check("... said once, not at every command", [e["event"] for e in told] == ["floor_held"], told)
check("... it may still turn and go back", own.forward(0.0, 0.5) == 0.0 and own.forward(-0.1, 0.0) == -0.1)
own.ground.take((0.0, 0.0, 0.0), floor, [])
check("... and goes on once the floor is seen", own.forward(0.17, 0.0) == 0.17)
gap = [(1.025, 0.05 * j + 0.025) for j in range(-12, 12)]
over = creeps(True, known=lambda x, y: True, missing=gap)[0]
check("a gap in the floor narrower than what counts as seen round a seen place holds it all the same", over[0] <= 0.92, over)
bend = creeps(True, known=lambda x, y: y < 0.3, vyaw=0.5)[0]
check("a command that curves towards it is held by where the curve goes", bend[1] <= 0.3, bend)

beside = [(0.5, 0.16)]                          # a known hole at the robot's side, nearer than the guard looks at unseen floor
turned, _, by, _ = creeps(True, known=lambda x, y: True, missing=beside, start=(0.5, 0.0, math.pi / 2))
check("turned on the spot towards a known hole 16 cm off, it does not go forward", abs(turned[1]) < 0.03, turned)
off, _, _, _ = creeps(True, known=lambda x, y: True, missing=beside, start=(0.5, 0.0, -math.pi / 2))
check("... and away from it it does", off[1] < -0.2, off)
_, _, rolling, _ = creeps(False)
rolling.nav.localisation = types.SimpleNamespace(pose=lambda: (0.78, 0.0, 0.0), rest=None)
slow = rolling.forward(0.05, 0.0)
rolling._held_at, rolling.nav._applied = None, types.SimpleNamespace(vx=0.25)
check("told to go slowly while it still rolls fast, it is held from as far as it needs to stop", slow == 0.05 and rolling.forward(0.05, 0.0) == 0.0, slow)

# the whole of it: held, a new plan with the place closed, and when that plan runs into the same floor the leg ends with the reason
_, _, own, _ = creeps(False)
clock, kept_time = types.SimpleNamespace(t=0.0), minder.time
minder.time = types.SimpleNamespace(monotonic=lambda: clock.t)
own.nav.localisation, own.nav._following = types.SimpleNamespace(pose=lambda: (0.85, 0.0, 0.0), rest=None), object()
own.forward(0.17, 0.0)
first, again, closed = own._held_too_long(), own.plan_again(), own.not_seen()
check("held: a new plan is asked for once, with the floor it was held for closed", first is None and again and not own.plan_again() and any(abs(x - 1.1) < 0.1 and abs(y) < 0.12 for x, y in closed), closed[:3])
for _ in range(25):
    clock.t += 0.1
    own.forward(0.17, 0.0)
ended = own._held_too_long()
check("... and held by the same floor for two seconds more, the leg ends and says why", ended == {"status": "refused", "why": "its camera has not seen the floor ahead", "floor": True}, ended)
check("... once: the next leg starts free of it", own._held_too_long() is None)
minder.time = kept_time

print("FAIL" if failures else "PASS", len(failures))
sys.exit(1 if failures else 0)
