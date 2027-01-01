"""navcore.minder and navcore.home_explorer: a robot that draws its own map stands before it moves, never drives on when it is lost, and its tour of an unknown home ends by itself. A stand-in navigator
on a made-up home that shows floor as the robot looks; no socket, no simulator. Run: cd libs/navcore && uv run --frozen python tests/test_minder.py"""

import math
import tempfile
import types
from pathlib import Path

from navcore import minder, next_view, recovery
from navcore.frames import move_xy
from navcore.home_explorer import HomeExplorer
from support import check, finish

RES = 0.05


class Ticking:
    """Time that passes only when it is waited for."""
    t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += max(s, 1e-3)


now = Ticking()
import navcore.explorer as explorer      # noqa: E402
import navcore.home_explorer as home_explorer      # noqa: E402
for m in (minder, explorer, home_explorer):
    m.time = now

ROOM = ["##############################", "#............##..............#", "#............##..............#", "#............##..............#", "#............................#", "#............................#",
        "#............................#", "#............................#", "#............##..............#", "#............##..............#", "#............##..............#", "##############################"]
WALL = [[ROOM[j // 4][i // 4] == "#" for i in range(120)] for j in range(48)]       # 6.0 by 2.4 m, two rooms and a door of 0.8 m


class Loc:
    draws_own, rest, ended, lost, lost_why = True, (45.0, 3.0), False, False, None

    def __init__(self, nav):
        self.nav, self.at = nav, (1.0, 1.2, 0.0)

    def pose(self):
        return self.at

    def to_map(self, p):
        return p


class Nav:
    """What the minder and the tour use of a navigator."""
    abort = stop_end = anomalies = None
    ring_m, pivot_obstacle_m, pivot_drop_m, mapd = 0.15, 0.16, 0.0, None

    def __init__(self):
        self.fp, self._following = types.SimpleNamespace(radius_m=0.11), None
        self.localisation = self.loc = Loc(self)
        self.loc._odom, self.blocked, self.drops, self._moves, self.events, self.sent = [], [], [], [], [], []
        self.seen, self.t0, self._t0, self.on_lost = [["?"] * 120 for _ in WALL], 0.0, 0.0, None
        self.locomotion = types.SimpleNamespace(stand_turn_rate=lambda t: 1.0)
        self.kit = types.SimpleNamespace(recovery=types.SimpleNamespace(MAX_ATTEMPTS=0))
        self.state = types.SimpleNamespace(latest={"odom": {"yaw": 0.0}})
        self._own = minder.Minder(self)
        self._own.field = {"fov_rad": math.radians(69), "near_m": 0.8, "far_m": 4.0}
        self.look()

    def look(self):
        x, y, yaw = self.loc.at
        for k in range(-40, 41):
            a = yaw + k * math.radians(34.5) / 40
            for d in range(1, 80):
                i, j = int((x + d * RES * math.cos(a)) / RES), int((y + d * RES * math.sin(a)) / RES)
                if not (0 <= i < 120 and 0 <= j < 48):
                    break
                self.seen[j][i] = "#" if WALL[j][i] else "."
                if WALL[j][i]:
                    break
        for dj in range(-4, 5):
            for di in range(-4, 5):
                self.seen[int(y / RES) + dj][int(x / RES) + di] = "."

    def move(self, tw):
        self.sent.append((now.t, tw.vx, tw.vyaw))
        x, y, yaw = self.loc.at
        self.loc.at = (x, y, yaw + tw.vyaw * 0.1)
        self.state.latest = {"odom": {"yaw": self.loc.at[2]}}

    def _put_right(self):
        self.look()
        if self.on_lost:
            self.on_lost()

    def _keep_blocked(self, keep):
        self.blocked = keep

    def record(self, **e):
        self.events.append(e)

    def semantic_points(self):
        return []

    def mapd_grid(self):
        return {"res_m": RES, "origin": [0.0, 0.0], "width": 120, "height": 48, "cells": "".join("".join(r) for r in self.seen)}

    def grid(self):
        raise explorer.EmptyMap("the turn's room is not what is asked here")

    def go_to(self, at, timeout_s):
        ended = self._own.mind()
        if ended:
            return ended
        now.t += 5.0
        self.loc.at = (*at, self.loc.at[2])
        self.look()
        return {"status": "reached"}

    def names(self, *want):
        return [e for e in self.events if e.get("event") in want]


# ---- standing ----
nav = Nav()
t = now.t
check("before its first move it stands for as long as the profile says", nav._own.mind() is None and 3.0 <= now.t - t < 3.5 and all(v == (0.0, 0.0) for v in [s[1:] for s in nav.sent]), now.t - t)
t = now.t
nav._own.mind()
check("... and not again at once", now.t == t)
now.t += 45
nav._own.mind()
check("... but again when it is due", now.t - t >= 48 and len(nav.names("own_map_stand")) == 2)

# ---- lost ----
nav = Nav()
nav._own.mind()
nav.loc.lost, nav.loc.lost_why, nav.sent = True, "nothing fits", []
start = nav.loc.at[2]
out = nav._own.mind()
check("lost, it looks once round and ends, with the reason, and never drives", out["status"] == "failed" and "nothing fits" in out["why"] and all(s[1] == 0.0 for s in nav.sent)
      and math.tau * 0.9 < nav.loc.at[2] - start < math.tau * 1.4 and len(nav.names("lost_place")) == 1, (out, nav.loc.at[2] - start))
nav.sent = []
nav.on_lost = lambda: setattr(nav.loc, "lost", nav.loc.at[2] - start < math.tau + 2.0)
check("lost and found again in the turn, it goes on", nav._own.mind() is None and any(s[2] for s in nav.sent))
nav = Nav()
nav._own.mind()
nav.loc.lost, nav.loc.lost_why, nav.sent, nav.blocked = True, "nothing fits", [], [(1.1, 1.2)]
out = nav._own.mind()
check("lost with something beside it, it does not turn", out["status"] == "failed" and "no room" in out["why"] and not any(s[2] for s in nav.sent), out)
nav.loc.ended, nav.loc.lost_why, nav.blocked, nav.sent = True, "the mapper has ended", [], []
out = nav._own.mind()
check("a mapper that has ended ends the goal without a turn", out["status"] == "failed" and "has ended" in out["why"] and not any(s[2] for s in nav.sent), out)
nav = Nav()
nav.loc.at = None
nav.move, nav._put_right = (lambda tw: None), (lambda: None)
t = now.t
out = nav._own.mind()
check("no place on its own map: it waits a while and says so", out["status"] == "failed" and "no place" in out["why"] and 10 <= now.t - t < 15, (out, now.t - t))

# ---- the camera's view ----
nav = Nav()
nav.loc._odom = [(0, (1.0, 1.0, 0.0)), (100, (1.1, 1.0, 0.0))]
nav.blocked = [(5.0, 5.0)]
nav._own.sight({"captured_at_ns": 50, "points": [[1.0, 0.0]], "low": [[0.9, 0.3]]})
nav._own.take()
check("what the camera saw joins the obstacles where the robot was when the picture was taken", (5.0, 5.0) in nav.blocked and len(nav.blocked) == 3 and any(math.dist(b, (2.05, 1.0)) < 1e-6 for b in nav.blocked), nav.blocked)
nav._own.sight({"captured_at_ns": 999, "points": [[1.0, 0.5]]})
nav._own.take()
check("a picture of an instant without odometry adds nothing", len(nav.blocked) == 3)

nav = Nav()
nav._keep_blocked = lambda keep: (setattr(nav, "blocked", keep), nav._own.near.keep(keep))      # as the navigator's
nav.loc._odom = [(t, (0.0, 0.0, 0.0)) for t in range(0, 1000, 10)]
fan = lambda at: [[at(k / 50.0) * math.cos(k / 50.0), at(k / 50.0) * math.sin(k / 50.0)] for k in range(-20, 21)]
nav._own.sight({"captured_at_ns": 5, "points": [[1.0, 0.0]]})
nav._own.take()
for k in range(3):
    nav._own.sight({"captured_at_ns": 15 + 10 * k, "points": fan(lambda a: 1.2 if k == 2 and a > 0.2 else 3.0)})
    nav._own.take()
check("a thing gone and a new one in the same view: the new one is remembered as the camera's, to be forgotten in its turn", nav.blocked and (1.0, 0.0) not in nav.blocked and set(nav.blocked) == set(nav._own.near.points()),
      (nav.blocked, nav._own.near.points()))

# ---- the tour ----
nav = Nav()
ex = HomeExplorer(nav, Path(tempfile.mkdtemp(prefix="minder-")))
got = ex._run(20.0)
free = [(i, j) for j in range(48) for i in range(120) if not WALL[j][i]]
share = sum(nav.seen[j][i] == "." for i, j in free) / len(free)
over = [e for e in ex.events if e.get("event") == "no_frontier_left"]
check("the tour of two rooms ends by itself, with the reason, and both rooms are on the map", len(over) == 1 and over[0]["reason"] and share > 0.95 and got["legs"] < 15, (got, round(share, 3), over))
nav = Nav()
ex = HomeExplorer(nav, Path(tempfile.mkdtemp(prefix="minder-")))
nav.loc.lost, nav.loc.lost_why = True, "nothing fits"
ex._run(20.0)
check("a tour that is lost ends as that, not as one that saw everything", {e["event"] for e in ex.events} == {"lost_place"} and "nothing fits" in ex.events[0]["why"], ex.events)
nav = Nav()
ex = HomeExplorer(nav, Path(tempfile.mkdtemp(prefix="minder-")))
drive = nav.go_to


def loses(at, timeout_s):
    nav.loc.lost, nav.loc.lost_why = True, "nothing fits"
    return drive(at, timeout_s)


nav.go_to, nav.sent = loses, []
ex._run(20.0)
check("lost on the way to a stand: one look round, the tour ends, and the stand is not blamed", math.tau * 0.9 < sum(abs(v[2]) * 0.1 for v in nav.sent) < math.tau * 1.4 and sum(e["event"] == "lost_place" for e in ex.events) == 1
      and ex.struck == [], (sum(abs(v[2]) * 0.1 for v in nav.sent), ex.struck))
nav = Nav()
nav.loc.at, nav.abort, nav.stop_end = None, None, "cancelled"
nav.move = lambda tw: None
nav._put_right = lambda: setattr(nav, "abort", "stopped by a person")
ex = HomeExplorer(nav, Path(tempfile.mkdtemp(prefix="minder-")))
ex._run(20.0)
check("stopped before it had a first place, the tour ends as stopped", [e["event"] for e in ex.events] == ["cancelled"], ex.events)
ex.views, ex.struck = [(1.0, 0.0, 0.0)], [(2.0, 0.0, "x")]
ex.move_frame((0.5, 0.0, 0.1))
check("where it looked and what failed move with the map", ex.views[0][:2] == tuple(move_xy((0.5, 0.0, 0.1), (1.0, 0.0))[:2]) and abs(ex.views[0][2] - 0.1) < 1e-9 and ex.struck[0][2] == "x", (ex.views, ex.struck))


# ---- a stand it reached and could not turn on (2026-12-31: one place chosen 272 times, each time written down as looked from) ----
TRIES = 3


def tour(room, recover=lambda ex: None):
    nav = Nav()
    ex = HomeExplorer(nav, Path(tempfile.mkdtemp(prefix="minder-")))
    nav.kit, nav.tries = types.SimpleNamespace(recovery=types.SimpleNamespace(MAX_ATTEMPTS=TRIES, pose_refusal=recovery.pose_refusal)), []
    nav.recover = lambda n: (nav.tries.append(n), recover(ex))
    ex.room_to_turn = lambda: room(ex)
    ex._run(20.0)
    asked = [tuple(e["to"]) for e in ex.events if e.get("event") == "next_view" and e["kind"] == "go"]
    return ex, nav, asked, [e["event"] for e in ex.events if e["event"] in ("no_frontier_left", "trapped")]


ex, nav, asked, ended = tour(lambda ex: False)
again = sum(a == b for a, b in zip(asked, asked[1:]))
check("no turn is ever made: the tour ends with its reason, and a place is asked for again only after a way out was tried", len(ended) == 1 and again <= len(nav.tries), (ended, len(asked), again, len(nav.tries)))
check("... the way out comes first, as after a refused leg, and then the look is struck", nav.tries == list(range(TRIES)) and len(ex.struck) >= 1 and all(len(f) == 4 for f in ex.struck), (nav.tries, ex.struck))
check("... and no look is written down that was not made", all(any(v == ex.views[0] or abs(math.remainder(v[2] - a[2], math.tau)) <= math.radians(35) for a in asked) for v in ex.views), ex.views)
freed = []
ex, nav, asked, ended = tour(lambda ex: bool(freed), lambda ex: freed.append(1))
check("freed by the first way out, it looks and strikes nothing", nav.tries == [0] and ex.struck == [] and ended == ["no_frontier_left"], (nav.tries, ex.struck, ended))
ex.struck = [(2.0, 0.0, "x", 0.5)]
ex.move_frame((0.5, 0.0, 0.1))
check("a struck look turns with the map", abs(ex.struck[0][3] - 0.6) < 1e-9)

# ---- it ends a few centimetres from a stand, and from there what the stand promised does not show (2027-01-01: one place chosen 640 times, until the time ran out) ----
nav, asks = Nav(), []
nav.go_to = lambda at, timeout_s: {"status": "reached"}         # near enough already: it does not move
true_next = home_explorer.next_view


def promises(*a, views=(), **k):
    """A stand 7 cm from the robot that is worth a look until one was made from it."""
    asks.append(len(views))
    at = (nav.loc.at[0] + 0.07, nav.loc.at[1], 0.3)
    if any(math.dist(v[:2], at[:2]) < 0.01 and abs(math.remainder(v[2] - at[2], math.tau)) < math.radians(10) for v in views):
        return next_view.Next("done", None, "nothing", 0.0, 0.0, next_view.NOTHING_LEFT if hasattr(next_view, "NOTHING_LEFT") else "nothing left to see", ())
    return next_view.Next("go", at, "a gap to look through", 0.5, 0.07, None, ())


home_explorer.next_view = promises
ex = HomeExplorer(nav, Path(tempfile.mkdtemp(prefix="minder-")))
ex._run(3.0)
home_explorer.next_view = true_next
check("a look made on arriving at a stand counts for the stand: it is not chosen again", len(asks) <= 3 and [e["event"] for e in ex.events][-1] == "no_frontier_left", (len(asks), [e["event"] for e in ex.events][-3:]))

# ---- when a tour is over (the operator, 2027-01-01: it has to know when the mission is done) ----


def ends(chooses, minutes=10.0):
    """A tour whose chooser is given, and whose map never grows after the first look."""
    nav = Nav()
    nav.go_to = lambda at, timeout_s: {"status": "reached"}
    nav.look = lambda: None
    n = [0]

    def choose(*a, **k):
        n[0] += 1
        return chooses(n[0], nav, k)
    home_explorer.next_view = choose
    ex = HomeExplorer(nav, Path(tempfile.mkdtemp(prefix="minder-")))
    ex._run(minutes)
    home_explorer.next_view = true_next
    return n[0], [e for e in ex.events if e["event"] != "next_view"], ex


def go(x, y, yaw=0.3):
    return next_view.Next("go", (x, y, yaw), "a gap to look through", 0.5, 0.07, None, ())


n, told, ex = ends(lambda n, nav, k: go(1.0 + 0.3 * n, 1.2))
check("looks that add nothing end the tour after eight, with the reason", n == 9 and told[-1]["event"] == "no_frontier_left" and "added nothing" in told[-1]["reason"], (n, told[-1]))
n, told, ex = ends(lambda n, nav, k: go(1.3, 1.2) if n % 2 else go(1.9, 1.2))
given = [e for e in told if e["event"] == "stand_given_up"]
check("one stand, or two in turn, chosen again and again: each is given up at its third time, said, and the tour ends", given and given[0]["times"] == 3 and n < 16 and told[-1]["event"] == "no_frontier_left"
      and ex.struck[0][2] == home_explorer.GIVES_NOTHING, (n, [e["event"] for e in told]))

# ---- held before unseen floor, and backing did not open the way: it looks all round before it asks for another stand ----
nav = Nav()
turned, gone = [], [0]
nav.anomaly = lambda *a, **k: None


def refuses(at, timeout_s):
    gone[0] += 1
    return {"status": "refused", "why": "its camera has not seen the floor ahead", "floor": True} if not turned else {"status": "reached"}


nav.go_to = refuses
home_explorer.next_view = lambda *a, **k: go(1.0 + 0.3 * gone[0], 1.2) if gone[0] < 4 else next_view.Next("done", None, "nothing", 0.0, 0.0, "nothing left to see", ())
ex = HomeExplorer(nav, Path(tempfile.mkdtemp(prefix="minder-")))
ex.turn = lambda a: turned.append(a) or True
ex._run(5.0)
home_explorer.next_view = true_next
check("held, it looks round and the tour goes on to its end", sum(turned) >= math.tau - 0.01 and [e["event"] for e in ex.events][-1] == "no_frontier_left" and gone[0] == 4, (sum(turned), gone, [e["event"] for e in ex.events]))
finish("a robot on its own map")
