"""Backing out with no room to turn (docs/wip/NAVIGATION-PLAN.md step 5): over the ground just driven, a short way, slowly, and only for a robot whose profile allows it. A kinematic robot, no simulator.
Run: `uv run python tests/test_back_out.py` in libs/navcore."""

import math
import threading
from types import SimpleNamespace

from navcore import explorer, navigator
from navcore.follow import Twist
from navcore.frames import compose
from navcore.grid import CostGrid
from navcore.navigator import Navigator
from navcore.recovery import pose_refusal
from navcore.trail import Trail, back

from support import check, finish, profile

prof = profile("ev3")
RES, W, H = 0.05, 80, 40
# a passage 0.3 m wide from x 1.5 on, closed at x 3; open floor before it
ROWS = [["#" if x in (0, W - 1) or y in (0, H - 1) or (x >= 30 and not 17 <= y < 23) or x >= 60 else "." for x in range(W)] for y in range(H)]
GRID = {"res_m": RES, "origin": [0.0, 0.0], "width": W, "height": H, "cells": "".join("".join(r) for r in ROWS)}
clock = SimpleNamespace(t=0.0)
navigator.time = SimpleNamespace(monotonic=lambda: clock.t, sleep=lambda s: tick(s), time_ns=lambda: int(clock.t * 1e9))
rob = SimpleNamespace(pose=[0.5, 1.0, 0.0], cmd=(0.0, 0.0), stuck=False, sent=[])


def tick(s: float) -> None:
    clock.t += s
    if not rob.stuck:
        v, w = rob.cmd
        rob.pose[2] += w * s
        rob.pose[0] += v * math.cos(rob.pose[2]) * s
        rob.pose[1] += v * math.sin(rob.pose[2]) * s


def command(vx, vyaw, vy=0.0):
    rob.cmd = (vx, vyaw)
    rob.sent.append((vx, vyaw))


def robot(may=(0.6, 0.08), at=(0.5, 1.0, 0.0)):
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.fp, nav.loco, nav._map_raw, nav.goal_clearance_m = prof.footprint, prof.locomotion, GRID, None
    nav._allow_back(SimpleNamespace(retrace_m=may[0], retrace_mps=may[1]) if may else None)
    nav.blocked, nav.drops, nav.edges, nav.abort, nav.speed_cap, nav._log, nav.runlog, nav._depth = [], [], [], None, None, None, None, None
    nav.pivot_obstacle_m, nav.object_costs, nav.semantic, nav.keepout = 0.16, False, None, []
    nav.drop_lethal_m = nav.drop_inflate_m = nav.edge_lethal_m = nav.edge_inflate_m = 0.1
    nav.controller = SimpleNamespace(lateral=False)
    nav.localisation = SimpleNamespace(pose=lambda: compose(nav.loc.map_from_odom, tuple(rob.pose)), commanded=lambda *a: None)
    nav.loc = SimpleNamespace(map_from_odom=(0.0, 0.0, 0.0))
    nav.locomotion = SimpleNamespace(command=command)
    nav.grid = lambda: CostGrid.from_map_grid(GRID, lethal_m=0.15, inflate_m=0.31)
    nav.sync_memory, nav._tilt, nav.come_to_rest, nav.said = lambda: None, lambda: 0.0, lambda: None, []
    nav.record = lambda **e: nav.said.append(e)
    rob.pose, rob.stuck, rob.sent, clock.t = list(at), False, [], 0.0
    return nav


def drive(nav, vx, vyaw, seconds):
    for _ in range(round(seconds / 0.1)):
        nav.move(Twist(vx, vyaw))
        tick(0.1)
    nav.move(Twist())


def told(nav) -> dict:
    return [e for e in nav.said if e.get("event") == "backed_out"][-1]


nav = robot()
drive(nav, 0.25, 0.0, 6.0)          # 1.5 m on: 0.5 m into the passage
into = tuple(rob.pose)
rob.sent = []
check("wedged in a passage it backs out until it has room to turn", nav.back_out("no room to turn") and told(nav)["ended"] == "room to turn" and rob.pose[0] < 1.5, (into, rob.pose, told(nav)))
check("... slowly, and it stands at the end", all(-0.08 - 1e-9 <= v <= 0.0 for v, _ in rob.sent) and rob.sent[-1] == (0.0, 0.0), rob.sent[-3:])
check("... over the ground it drove", abs(rob.pose[1] - 1.0) < 0.03, rob.pose)

nav = robot()
drive(nav, 0.25, 0.0, 6.0)
nav.loc.map_from_odom = (-0.1, 0.0, 0.0)         # the place put right as it stands wedged (the depth camera's correction): the ground it drove is still behind it
check("a correction of its place does not lose the ground it drove", nav.back_out("no room to turn") and told(nav)["ended"] == "room to turn", told(nav))

nav = robot(may=(0.2, 0.08))
drive(nav, 0.25, 0.0, 6.0)
x = rob.pose[0]
check("it never backs farther than it may", not nav.back_out("no room to turn") and told(nav)["ended"] == "as far as it may" and x - rob.pose[0] < 0.23, (x, rob.pose, told(nav)))

nav = robot(at=(1.9, 1.0, 0.0))
drive(nav, 0.1, 0.0, 1.0)           # placed in the passage, and only 10 cm driven
x = rob.pose[0]
check("where it has not driven it does not back: the ground behind is not known", not nav.back_out("no room to turn") and told(nav)["ended"] == "no driven ground straight behind" and rob.pose[0] > 1.86, (x, rob.pose, told(nav)))

nav = robot()
drive(nav, 0.25, 0.0, 6.0)
rob.pose[2] = math.pi / 2           # turned on the spot since
check("turned since, it does not back sideways", not nav.back_out("no room to turn") and told(nav)["ended"] == "no driven ground straight behind" and told(nav)["moved_m"] == 0.0, told(nav))

nav = robot()
drive(nav, 0.25, 0.0, 6.0)
rob.stuck, t = True, clock.t
check("told to back and not moving, it stops", not nav.back_out("no room to turn") and told(nav)["ended"] == "it does not move" and clock.t - t < prof.locomotion.stuck.window_s + 1.0 and rob.sent[-1] == (0.0, 0.0), (clock.t - t, told(nav)))

nav = robot()
drive(nav, 0.25, 0.0, 6.0)
nav.abort = "stopped by the operator"
check("a stop is a stop", not nav.back_out("no room to turn") and told(nav)["moved_m"] == 0.0 and all(v == 0.0 for v, _ in rob.sent[-2:]), told(nav))

# the whole robot's own parts: the state stream still reaches the odometry when backing out is on (its record of the driven ground had the odometry trail's name: the belief stood still while the robot drove)
nav = robot()
drive(nav, 0.25, 0.0, 1.0)
odom, late = [], []
nav.localisation.on_odom = lambda t_ns, pose: odom.append(t_ns)
nav._state_seen, nav._state_gap, nav._states, nav._pending, nav._beat = None, 0.0, [], [], None
state = {"t_ns": 5, "odom": {"position": [0.0, 0.0, 0.0], "yaw": 0.0}}
try:
    nav._on_state(state)
    why = None
except Exception as exc:  # noqa: BLE001 - what the state stream's thread would die of
    why = f"{type(exc).__name__}: {exc}"
check("with backing out on, a robot's state is still taken in", odom == [5] and why is None, why)

# arrived at an object with no room to turn: it backs until it can, then faces the object from where it stands (3 of 24 searches of 2026-12-30 stood beside the right box and looked past it)
explorer.plan = lambda costs, start, goal: [start, goal]       # the way there is not this test's


def arrive(may):
    """(the headings it was told to face, where it stood then) of a robot that drove 0.5 m into the passage to an object beside its way."""
    nav = robot(may=may)
    drive(nav, 0.25, 0.0, 6.0)
    nav.semantic, nav._sem_lock = SimpleNamespace(approaches=lambda *a: [(2.0, 1.0, 0.0)], limits=SimpleNamespace(stand_m=0.3)), threading.Lock()
    nav.go_to = lambda goal, timeout_s: {"status": "reached"}
    nav.loc.pose, nav.semantic_points = nav.localisation.pose, lambda: []
    ex, faced = explorer.Explorer.__new__(explorer.Explorer), []
    ex.nav, ex.note = nav, lambda **e: nav.said.append(e)
    ex.go_to_object(SimpleNamespace(kind="red_cube", oid="red_cube_1", x=2.0, y=1.3, summary=lambda: {}), nav.loc.pose(), nav.grid(), face=lambda h: faced.append((h, tuple(rob.pose), ex.room_to_turn())))
    return faced


(h, at, room), = arrive((0.6, 0.08))
check("arrived with no room to turn, it backs until it has it", room and at[0] < 1.9, (h, at, room))
check("... and faces the object from where it then stands", abs(h - math.atan2(1.3 - at[1], 2.0 - at[0])) < 1e-6, (h, at))
(h, at, room), = arrive(None)
check("a robot that may not back stands where it arrived", not room and abs(at[0] - 2.0) < 0.01, (h, at, room))

# the leg: refused, backed out, tried again; at most twice; never for a robot that may not
NO = {"status": "refused", "why": "no room to turn (0.11 m to an obstacle, inf m to a drop)"}


def leg(answers, may=(0.6, 0.08), frees=True):
    nav = robot(may=may)
    left, backs = iter(answers), []
    nav.kit = SimpleNamespace(recovery=SimpleNamespace(MAX_ATTEMPTS=0, pose_refusal=pose_refusal))
    nav._go_to = lambda goal, timeout_s: next(left)
    nav.back_out = lambda why: backs.append(why) or frees
    return nav.go_to((3.0, 1.0))["status"], len(backs)


check("a leg with no room to turn backs out and goes on", leg([NO, {"status": "reached"}]) == ("reached", 1), leg([NO, {"status": "reached"}]))
check("... twice at most, then the place is given up", leg([NO, NO, NO, NO]) == ("refused", 2), leg([NO, NO, NO, NO]))
check("... once when backing did not free it", leg([NO, NO], frees=False) == ("refused", 1))
check("a refusal that is not about the pose does not back", leg([{"status": "refused", "why": "no path on the map"}]) == ("refused", 0))
check("a robot whose profile has no locomotion.back never does", leg([NO], may=None) == ("refused", 0))
check("... and no profile has it yet", all(profile(r).get("locomotion.back") is None for r in ("ev3", "nxt")))

# held before floor its camera has not seen (2027-01-01: six legs in a row refused from one spot, each with the same plan, and the tour was over after 2.7 minutes): there is room to turn, and that is not enough
HELD = {"status": "refused", "why": "its camera has not seen the floor ahead", "floor": True}


def held(answers, may=(0.4, 0.1)):
    """How the leg ended, how far it stood from where it was held at each try, and what it was told."""
    nav = robot(may=may, at=(0.5, 2.0, 0.0))        # in the open
    drive(nav, 0.25, 0.0, 4.0)
    nav._own = SimpleNamespace(no_floor=lambda: [], not_seen=lambda: [], forward=lambda vx, vyaw: vx, _hold=lambda s: nav.said.append({"event": "stood", "for_s": s}))
    left, x, tries = iter(answers), rob.pose[0], []
    nav.kit = SimpleNamespace(recovery=SimpleNamespace(MAX_ATTEMPTS=0, pose_refusal=pose_refusal))
    nav._go_to = lambda goal, timeout_s: (tries.append(round(x - rob.pose[0], 2)), next(left))[1]
    return nav.go_to((3.0, 2.0))["status"], tries, [e.get("event") for e in nav.said]


state, tries, events = held([HELD, {"status": "reached"}])
check("held before unseen floor it backs over its own track, in the open too, and tries again from there", state == "reached" and len(tries) == 2 and tries[1] >= 0.3, (state, tries))
check("... and looks before it does", "stood" in events and events.index("stood") > events.index("backed_out"), events)
state, tries, _ = held([HELD] * 5)
check("... with no more track it does not ask the same place for ever", state == "refused" and len(tries) <= 3, (state, tries))
check("a robot that may not back is refused as before", held([HELD], may=None)[:2] == ("refused", [0.0]), held([HELD], may=None)[:2])

# the trail
t = Trail(0.6)
for k in range(200):
    t.add((0.01 * k, 0.0))
check("the trail keeps the last stretch only", 0.55 < t.points[-1][0] - t.points[0][0] < 0.7, (t.points[0], t.points[-1]))
t.add((5.0, 5.0))
check("a jump begins it anew", t.points == [(5.0, 5.0)], t.points)
check("backing steers its tail towards the point behind", back((0.0, 0.0, 0.0), (-1.0, 0.1), 0.08, 1.5, 1.0)[1] < 0 and back((0.0, 0.0, 0.0), (-1.0, -0.1), 0.08, 1.5, 1.0)[1] > 0)

finish("BACK OUT")
