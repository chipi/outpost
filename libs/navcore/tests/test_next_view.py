"""Where to stand next to see more of an unknown home (RFC-0069 step 4 part 3): navcore.next_view.next_view, pure, on plain values.

First the lessons the lab learned the hard way, each on a small map: a place that cannot be reached is struck out narrowly; a stand needs room to
TURN; a doorway 0.645 m wide stays passable; it looks before it picks when it has not seen where it stands; a sensor blind nearer than 0.8 m
stands back; noise cells make no endless frontiers. Then whole tours: the depth camera (69 degrees, 0.8 to 4 m) and a lidar (360 degrees,
0.05 to 12 m) with a perfect place and a perfect map in made-up homes of four and six rooms (rays cast here, in the test: the truth is the
test's, the function sees only the map it has grown). Each tour ends by itself, sees every reachable room, and never stands in a wall or
without room to turn. No simulator, no slam.
Run: cd libs/navcore && uv run --frozen python tests/test_next_view.py [--units]   (--units skips the tours)"""

import ast
import math
import sys
import time
from pathlib import Path

from navcore import next_view as nv
from navcore.explore import frontiers
from navcore.next_view import CANNOT_REACH, NEVER_SEEN, NOTHING_LEFT, next_view
from support import check, finish

RES = 0.05
BODY, ROOM = 0.11, 0.20          # the camera robot's body radius, and the clear space it turns in (the test's own figures)
DEPTH = {"fov": math.radians(69), "near_m": 0.8, "far_m": 4.0}
LIDAR = {"fov": math.tau, "near_m": 0.05, "far_m": 12.0}


class Canvas:
    """A map to write on by hand: metres in, the line's cells out. Rows from the lowest y; `?` not seen."""

    def __init__(self, w_m, h_m):
        self.w, self.h = round(w_m / RES), round(h_m / RES)
        self.cells = ["?"] * (self.w * self.h)

    def fill(self, x0, y0, x1, y1, ch):
        for j in range(round(y0 / RES), round(y1 / RES)):
            for i in range(round(x0 / RES), round(x1 / RES)):
                self.cells[j * self.w + i] = ch
        return self

    def args(self):
        return ("".join(self.cells), self.w, self.h, RES, (0.0, 0.0))

    def ask(self, pose, sensor=DEPTH, body=BODY, room=ROOM, **kw):
        return next_view(*self.args(), pose, body_m=body, room_m=room, **sensor, **kw)

    def grid(self):
        return {"res_m": RES, "origin": (0.0, 0.0), "width": self.w, "height": self.h, "cells": "".join(self.cells)}


def room_with_doors(east=(1.0, 1.645), north=None, size=3.0, w=7.0, h=3.4):
    """A room (floor 0.1 to `size`, walls round it) whose east wall has a gap at y east[0]..east[1] into floor not seen, and perhaps a north one."""
    c = Canvas(w, h).fill(0, 0, size + 0.1, size + 0.1, "#").fill(0.1, 0.1, size, size, ".")
    if east:
        c.fill(size, east[0], size + 0.1, east[1], ".")
    if north:
        c.fill(north[0], size, north[1], size + 0.1, ".")
    return c


def far_from_walls(c: Canvas, xy, r) -> bool:
    """No wall cell's edge nearer than r (less a cell: the walls are drawn in whole cells)."""
    return all(math.hypot(max(abs(xy[0] - (i + 0.5) * RES) - RES / 2, 0), max(abs(xy[1] - (j + 0.5) * RES) - RES / 2, 0)) >= r - RES
               for k, ch in enumerate(c.cells) if ch == "#" for i, j in [(k % c.w, k // c.w)])


# ---- the lessons, each on a small map ---------------------------------------------------------------------------------------------------

door = room_with_doors()
check("a doorway 0.645 m wide: the lab's frontier filter (0.30 m off a wall) leaves nothing in it", frontiers(door.grid()) == [], len(frontiers(door.grid())))
a = door.ask((1.0, 1.3, 0.0))
check("... yet the robot sees it as a way on: it goes to a stand that looks through it", a.kind == "go" and a.expects_m2 >= nv.LEAST_NEW_M2 and a.pose[0] > 1.0, a)
# a second room beyond the doorway is seen as far as the doorway; only a stand inside it shows what lies east of it
beyond = room_with_doors().fill(3.1, 0.1, 6.0, 3.0, ".").fill(3.1, 0.0, 6.0, 0.1, "#").fill(3.1, 3.0, 6.0, 3.1, "#")
fits = beyond.ask((1.0, 1.3, 0.0))
shut = beyond.ask((1.0, 1.3, 0.0), body=0.35)
check("... and the body fits through it: it goes through the doorway to the stand in the room beyond", fits.kind == "go" and fits.pose[0] > 3.1, fits.pose)
check("... a body 0.70 m across does not fit: it never stands beyond the doorway", shut.kind != "go" or shut.pose[0] < 3.0, shut.pose)
check("it says why in one sentence and what it expects to see", a.why.count(". ") == 0 and not a.why.endswith(".") and "m2" in a.why and a.reason is None and a.left, a.why)

two = room_with_doors(east=(1.0, 1.645), north=(1.0, 1.645))
first = two.ask((1.5, 1.5, 0.0))
strikes, answers, ok = [], [], True
for _ in range(5):
    got = two.ask((1.5, 1.5, 0.0), failed=tuple(strikes))
    answers.append(got)
    ok = ok and got.kind == "go"
    strikes.append((got.pose[0], got.pose[1], "blocked"))
check("a place that failed is struck out narrowly: five failed places in a row and it still has a place to go", ok, [(g.kind, g.pose) for g in answers])
check("... the next answer is another place, not the same one", all(math.dist(answers[k].pose[:2], answers[k + 1].pose[:2]) >= nv.STRIKE_M for k in range(4)))
far = two.ask((1.5, 1.5, 0.0), failed=((first.pose[0] + 1.5, first.pose[1], "blocked"),))
check("... and a failure far from the best place changes nothing", far.pose == first.pose, (far.pose, first.pose))
every = tuple((x * 0.3, y * 0.3, "blocked") for x in range(0, 11) for y in range(0, 11))
gone = two.ask((1.5, 1.5, 0.0), failed=every)
check("when every stand failed it is done, and says what cannot be reached and why",
      gone.kind == "done" and gone.reason == CANNOT_REACH and any(l.why.startswith("tried and failed: blocked") for l in gone.left), (gone.reason, gone.left))

one_way = two.ask((1.5, 1.5, 0.0), failed=((*first.pose[:2], "no turn", first.pose[2]),))
turned = abs(math.remainder(one_way.pose[2] - first.pose[2], math.tau))
check("a look that could not be made is struck with its direction: not that one again, and another from there stays possible",
      one_way.kind == "go" and (math.dist(one_way.pose[:2], first.pose[:2]) >= nv.STRIKE_M or turned > DEPTH["fov"] / 2), (first.pose, one_way.pose))
every_way = tuple((x * 0.3, y * 0.3, "no turn", k * math.pi / 4) for x in range(0, 11) for y in range(0, 11) for k in range(8))
none = two.ask((1.5, 1.5, 0.0), failed=every_way)
check("... every look struck: it is done, and says what failed", none.kind == "done" and none.reason == CANNOT_REACH and any("no turn" in l.why for l in none.left), (none.kind, none.reason, none.left))

# a corridor 0.35 m wide leads from the room to floor not seen: the body (0.22 m across) passes, a turn (0.40 m across) does not
hall = Canvas(9.0, 3.4).fill(0, 0, 3.1, 3.1, "#").fill(0.1, 0.1, 3.0, 3.0, ".").fill(3.0, 1.2, 6.0, 1.7, "#").fill(3.0, 1.25, 6.0, 1.6, ".")
tight = hall.ask((1.0, 1.4, 0.0))
loose = hall.ask((1.0, 1.4, 0.0), room=BODY)
check("a stand needs room to turn, not only a free cell: with the body's own clearance it would stand in the corridor",
      loose.kind == "go" and loose.pose[0] > 3.1, loose.pose)
check("... with room to turn it does not go in: it ends 'what is left cannot be reached', the corridor's end listed as shown by no place with room to turn",
      tight.kind == "done" and tight.reason == CANNOT_REACH and [l.why for l in tight.left] == ["no place with room to turn shows it"], (tight.kind, tight.reason, tight.left))

blind = Canvas(1.6, 1.6)
unseen_pose = blind.ask((0.8, 0.8, 0.0))
check("it has not seen where it stands: it looks first, from where it is", unseen_pose.kind == "look" and unseen_pose.pose == (0.8, 0.8, 0.0), unseen_pose)
blind.fill(0.1, 0.1, 1.5, 1.5, "#")
again = blind.ask((0.8, 0.8, 0.0), views=((0.8, 0.8, 0.0),))
check("... and when the look did not show the ground it stands on, it stops and says so", again.kind == "done" and again.reason == NEVER_SEEN, again)

pocket = Canvas(6.0, 6.0).fill(0, 0, 6, 6, "#").fill(0.1, 0.1, 5.9, 5.9, ".").fill(2.6, 2.6, 3.4, 3.4, "?")
p = pocket.ask((0.5, 0.5, 0.0))
near_pocket = min(math.dist(p.pose[:2], (2.6 + (i + 0.5) * RES, 2.6 + (j + 0.5) * RES)) for i in range(16) for j in range(16))
check("a sensor blind nearer than 0.8 m stands back from what it wants to see (0.8 m by 0.8 m of floor not seen)",
      p.kind == "go" and near_pocket >= DEPTH["near_m"] - RES and p.expects_m2 >= nv.LEAST_NEW_M2, (p.pose, near_pocket))

dust = Canvas(5.0, 5.0).fill(0, 0, 5, 5, "#").fill(0.1, 0.1, 4.9, 4.9, ".")
for i in range(1, 7):
    for j in range(1, 7):
        dust.fill(0.1 + i * 0.6, 0.1 + j * 0.6, 0.1 + i * 0.6 + RES * (1 + (i + j) % 3), 0.1 + j * 0.6 + RES * (1 + (i * j) % 3), "?")
d = dust.ask((0.5, 0.5, 0.0))
check("noise cells make no endless frontiers: floor seen with a few cells not seen is done, 'nothing left to see'",
      d.kind == "done" and d.reason == NOTHING_LEFT and d.left and all("too" in l.why for l in d.left), (d.kind, d.reason, [l.why for l in d.left][:3]))
check("... and the noise is listed, not dropped", len(d.left) >= 10, len(d.left))

check("it is a pure function: the same map and pose give the same answer", door.ask((1.0, 1.3, 0.0)) == a)
src = ast.parse(Path(nv.__file__).read_text())
imports = sorted({n.module if isinstance(n, ast.ImportFrom) else a_.name for n in ast.walk(src) for a_ in (getattr(n, "names", None) or [None]) if isinstance(n, (ast.Import, ast.ImportFrom))})
check("it imports no clock, no random, no socket, no slam", all(m in ("math", "heapq", "dataclasses", "navcore.explore", "navcore.viewpoints") for m in imports), imports)

if "--units" in sys.argv:
    finish("test_next_view (units)")


# ---- whole tours --------------------------------------------------------------------------------------------------------------------------

def line(axis, fixed, a0, a1, gaps=()):
    """A wall along x (axis "h", at y = fixed) or along y (axis "v", at x = fixed) from a0 to a1, with doors at gaps [(g0, g1), ...]."""
    edges, out = [a0] + [e for g in sorted(gaps) for e in g] + [a1], []
    for k in range(0, len(edges), 2):
        if edges[k + 1] > edges[k]:
            out.append((edges[k], fixed, edges[k + 1], fixed) if axis == "h" else (fixed, edges[k], fixed, edges[k + 1]))
    return out


def box(x0, y0, x1, y1):
    return [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)]


def four(x4, y3):
    return (box(0, 0, 8, 6) + line("v", 4, 0, 6, x4) + line("h", 3, 0, 8, y3) + box(1.0, 0.4, 1.7, 1.0) + box(5.0, 4.4, 5.9, 5.2) + box(6.3, 0.3, 7.2, 0.9))


def six(x3, x6, y3, furniture=True):
    return (box(0, 0, 9, 6) + line("v", 3, 0, 6, x3) + line("v", 6, 0, 6, x6) + line("h", 3, 0, 9, y3)
            + (box(0.5, 0.4, 1.1, 1.0) + box(4.0, 4.4, 4.8, 5.1) + box(7.5, 0.4, 8.3, 1.0) if furniture else []))


FOUR_ROOMS = [("A", (0, 0, 4, 3)), ("B", (4, 0, 8, 3)), ("C", (0, 3, 4, 6)), ("D", (4, 3, 8, 6))]
SIX_ROOMS = [("R1", (0, 0, 3, 3)), ("R2", (3, 0, 6, 3)), ("R3", (6, 0, 9, 3)), ("T1", (0, 3, 3, 6)), ("T2", (3, 3, 6, 6)), ("T3", (6, 3, 9, 6))]
HOMES = {
    "four rooms": (four([(1.0, 1.9), (4.1, 5.0)], [(1.5, 2.4), (5.6, 6.5)]), FOUR_ROOMS, set(), None,
                   {"depth": [(0.8, 2.2, 0.0), (6.0, 1.8, math.pi), (2.0, 4.5, -1.57)], "lidar": [(0.8, 2.2, 0.0), (6.0, 5.0, 3.0)]}),
    "six rooms, one door 0.645 m": (six([(1.0, 1.9), (4.0, 4.9)], [(1.0, 1.645)], [(1.0, 1.9), (4.0, 4.9), (7.0, 7.9)]), SIX_ROOMS, set(), None,
                                    {"depth": [(1.5, 1.5, 0.0), (4.5, 4.0, -1.0)], "lidar": [(1.5, 1.5, 0.0)]}),
    "six rooms, one closed": (six([(1.0, 1.9), (4.0, 4.9)], [(1.0, 1.9)], [(1.0, 1.9), (4.0, 4.9)], furniture=False), SIX_ROOMS, {"T3"}, NOTHING_LEFT,
                              {"depth": [(1.5, 1.5, 0.0)], "lidar": [(4.5, 1.5, 0.0)]}),
    "four rooms, one door 0.2 m": (four([(1.0, 1.9), (4.4, 4.6)], [(1.5, 2.4)]), FOUR_ROOMS, {"D"}, CANNOT_REACH,
                                   {"depth": [(0.8, 2.2, 0.0)], "lidar": [(0.8, 2.2, 0.0)]}),
}
SENSORS = {"depth": DEPTH, "lidar": LIDAR}


def cast(walls, x, y, a):
    dx, dy, best = math.cos(a), math.sin(a), math.inf
    for ax, ay, bx, by in walls:
        ex, ey = bx - ax, by - ay
        den = dx * ey - dy * ex
        if abs(den) < 1e-12:
            continue
        t = ((ax - x) * ey - (ay - y) * ex) / den
        u = ((ax - x) * dy - (ay - y) * dx) / den
        if 0 < t < best and 0 <= u <= 1:
            best = t
    return best


def seg_dist(walls, x, y):
    out = math.inf
    for ax, ay, bx, by in walls:
        ex, ey = bx - ax, by - ay
        u = max(0.0, min(1.0, ((x - ax) * ex + (y - ay) * ey) / (ex * ex + ey * ey)))
        out = min(out, math.hypot(x - ax - u * ex, y - ay - u * ey))
    return out


class Tour:
    """A perfect place and a perfect map: the rays cast through the true walls, the cells written as the sensor would give them (free along the
    ray from the sensor to what it hit, the wall where it hit; nothing for a ray that is blind). The map keeps no size: it grows with the rays."""

    def __init__(self, walls, sensor, start):
        self.walls, self.sensor, self.pose, self.known = walls, sensor, start, {}
        self.views, self.metres, self.stands, self.why, self.reason, self.expects = [], 0.0, [], "", None, []
        self.look()

    def mark(self, x, y, ch):
        k = (math.floor(x / RES), math.floor(y / RES))
        if ch == "#" or self.known.get(k) != "#":
            self.known[k] = ch

    def look(self):
        x, y, yaw = self.pose
        s = self.sensor
        for dx in range(-5, 6):
            for dy in range(-5, 6):
                if math.hypot(dx, dy) * RES <= ROOM:
                    self.mark(x + dx * RES, y + dy * RES, ".")       # it stands there: the ground it turns on is seen
        n = math.ceil(min(s["fov"], math.tau) * s["far_m"] / RES)
        for k in range(n):
            a = yaw - s["fov"] / 2 + s["fov"] * (k + 0.5) / n
            d = cast(self.walls, x, y, a)
            if d < s["near_m"]:
                continue
            reach, t = min(d, s["far_m"]), RES / 2
            while t < reach:
                self.mark(x + t * math.cos(a), y + t * math.sin(a), ".")
                t += RES / 2
            if d <= s["far_m"]:
                self.mark(x + (d + 0.01) * math.cos(a), y + (d + 0.01) * math.sin(a), "#")
        self.views.append(tuple(self.pose))

    def snapshot(self):
        i0, i1 = min(k[0] for k in self.known), max(k[0] for k in self.known)
        j0, j1 = min(k[1] for k in self.known), max(k[1] for k in self.known)
        w, h = i1 - i0 + 1, j1 - j0 + 1
        return ("".join(self.known.get((i0 + i, j0 + j), "?") for j in range(h) for i in range(w)), w, h, RES, (i0 * RES, j0 * RES))

    def run(self, cap=60):
        while len(self.stands) < cap:
            r = next_view(*self.snapshot(), self.pose, body_m=BODY, room_m=ROOM, **self.sensor, views=tuple(self.views))
            if r.kind == "done":
                self.why, self.reason, self.left = r.why, r.reason, r.left
                return self
            self.metres += r.path_m
            self.pose = r.pose
            self.stands.append(r.pose)
            self.expects.append(r.expects_m2)
            self.look()
        self.why, self.reason, self.left = "the cap of stands was reached", None, ()
        return self


def share(tour, rect):
    """The share of a room's true floor (0.2 m off every wall) the map shows as free."""
    x0, y0, x1, y1 = rect
    total = seen = 0
    for i in range(int((x1 - x0) / RES)):
        for j in range(int((y1 - y0) / RES)):
            x, y = x0 + (i + 0.5) * RES, y0 + (j + 0.5) * RES
            if seg_dist(tour.walls, x, y) >= 0.2:
                total += 1
                seen += tour.known.get((math.floor(x / RES), math.floor(y / RES))) == "."
    return seen / total


def in_room(rect, p):
    return rect[0] <= p[0] <= rect[2] and rect[1] <= p[1] <= rect[3]


rows = []
for home, (walls, rooms, off, expected, starts) in HOMES.items():
    for sname, sensor in SENSORS.items():
        for start in starts[sname]:
            began = time.monotonic()
            t = Tour(walls, sensor, start).run()
            tag = f"{home}, {sname}, from {start[:2]}"
            shares = {name: share(t, rect) for name, rect in rooms}
            rect_of = dict(rooms)
            reach = [name for name, _ in rooms if name not in off]
            rows.append((home, sname, start[:2], len(t.stands), t.metres, f"{sum(shares[n] >= 0.85 for n in reach)}/{len(reach)}", t.reason or t.why,
                         time.monotonic() - began))
            check(f"{tag}: it ends by itself", t.reason is not None and len(t.stands) < 60, (t.why, len(t.stands)))
            check(f"{tag}: every reachable room is seen", all(shares[n] >= 0.85 for n in reach), {n: round(shares[n], 2) for n in reach})
            check(f"{tag}: no stand is in a wall or without room to turn",
                  all(seg_dist(walls, s[0], s[1]) >= ROOM - RES for s in t.stands), min((seg_dist(walls, s[0], s[1]) for s in t.stands), default=9))
            check(f"{tag}: no stand is in a room that cannot be entered", not any(in_room(rect_of[n], s) for n in off for s in t.stands))
            if expected:
                check(f"{tag}: it ends for the right reason: {expected}", t.reason == expected, t.reason)
            if off:
                check(f"{tag}: the room that cannot be entered is not mapped as floor beyond what the sensor saw into it",
                      all(shares[n] < 0.6 for n in off), {n: round(shares[n], 2) for n in off})

# ---- what the planner keeps it off, though the map shows it clear (navcore.ground) ------------------------------------------------
cells = ["#" if i in (0, 79) or j in (0, 79) or (i == 40 and not 66 <= j <= 73) else "?" if 45 <= i <= 62 and j < 40 else "." for j in range(80) for i in range(80)]    # what was not seen lies round the corner


def beyond(closed):
    """The stands it chooses, one after another, in a picture that never fills in: the first behind the wall, or the last before it gives up."""
    views, last = [(1.0, 1.0, k * math.tau / 8) for k in range(8)], None
    for _ in range(40):
        r = next_view("".join(cells), 80, 80, 0.05, (0.0, 0.0), (1.0, 1.0, 0.0), body_m=0.15, room_m=0.16, **DEPTH, closed=closed, views=tuple(views))
        if r.pose is None:
            return last
        last = r
        if r.pose[0] > 2.05:
            return r
        views += [(*r.pose[:2], k * math.tau / 8) for k in range(8)]
    return last


open_, across = beyond(()), beyond(tuple((2.025, 3.325 + 0.05 * k, 0.0) for k in range(8)))
check("with the doorway clear it goes on through it to see the rest", open_.pose[0] > 2.05, open_)
check("with unseen floor right across the doorway it chooses no stand behind it", across.pose[0] < 2.0, across)
check("unseen floor at the doorway's sides changes nothing", beyond(((2.025, 3.325, 0.0), (2.025, 3.675, 0.0))).pose == open_.pose)
hole = beyond(((open_.pose[0], open_.pose[1], 0.15),))
check("a stand on a hole's ring is not chosen", hole is None or math.dist(hole.pose[:2], open_.pose[:2]) >= 0.15, hole)

print()
print(f"{'home':30} {'sensor':6} {'start':14} {'stands':>6} {'metres':>7} {'rooms':>6}  {'ended':32} {'s':>5}")
for home, sname, start, stands, metres, seen, ended, secs in rows:
    print(f"{home:30} {sname:6} {str(start):14} {stands:6d} {metres:7.1f} {seen:>6}  {ended:32} {secs:5.1f}")
finish("test_next_view")
