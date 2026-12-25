"""The records of the navigation fixes (milestone A, records only): the `calibration` event names the fixes that ran and the numbers they
read (`nav_fixes`, `resolved`), and low-reach, arc-room and stand-memory each leave an event per firing, as sweep-guard does
(tests/test_sweep_guard.py). Rate limit: one event per kind per FIX_EVENT_GAP_S, the ones between counted in `suppressed` on the next.
With no flag the decisions (the plans' paths, the commands sent) of a fixed go_to are the ones recorded before the events were added
(tests/fixtures/fix_events_decisions.json, written by `python tests/test_fix_events.py --dump` on the code before). No simulator.
Run: cd robots/duck && uv run python tests/test_fix_events.py"""

import collections
import io
import json
import math
import sys
import threading
import time
import types
from pathlib import Path

from navcore import pivot
from navcore.follow import Twist
from navcore.grid import CostGrid, clearance
from navcore.navigator import SWEEP_HORIZON_S
from navcore.side_drops import SuspectMemory
from duck.nav.run import Navigator
from duck.plugins.tof8x8 import rotate
from duck.profile import load
from duck.replay import state_of

REAL = load(None)
P = load("sim")
FX = json.load(open(Path(__file__).parent / "fixtures" / "stand_ch3_s2.json"))
BASELINE = Path(__file__).parent / "fixtures" / "fix_events_decisions.json"

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


NS = 1_000_000_000


def make_grid(width, height, res=0.05):
    return {"res_m": res, "origin": [0.0, 0.0], "width": width, "height": height, "cells": "." * (width * height)}


class Rpc:
    def __init__(self, grid=None, on_move=None):
        self.calls, self.grid, self.status, self.on_move = [], grid, {"state": {}}, on_move

    def call(self, method, params=None):
        self.calls.append((method, params))
        if method == "robot.move" and self.on_move:
            self.on_move(params)
        if method == "map.grid":
            return dict(self.grid)
        if method == "map.status":
            return self.status
        return {}


NS = 1_000_000_000


def make_grid(width, height, res=0.05):
    return {"res_m": res, "origin": [0.0, 0.0], "width": width, "height": height, "cells": "." * (width * height)}


def navigator(fixes=(), pose=(1.0, 2.5, 0.0), cap=None, on_move=None, profile=REAL):
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.robot, nav.mapd = Rpc(on_move=on_move), Rpc(make_grid(100, 100))
    nav.configure(profile)
    nav.localisation.bind(nav.mapd)
    nav._t0, nav._log, nav.body, nav.state = time.monotonic(), io.StringIO(), None, types.SimpleNamespace(latest=None, _thread=None)
    nav._states, nav._fv, nav.sense, nav._logging_failed = collections.deque(maxlen=40), None, {}, False
    nav.blocked, nav._seen, nav._low, nav._drop_streak, nav._drop_frame, nav._depth, nav._block = [], set(), {}, 0, None, None, None
    nav.floor_seen, nav.glanced, nav.step_looked, nav.drops, nav.edges, nav._moves = set(), [], [], [], [], []
    sd = nav.profile.sensors.tof8x8.side_drops
    nav.suspects = SuspectMemory(sd.suspect_frames, sd.suspect_ratio, sd.clear_m)
    nav._map_raw, nav.fix_fault, nav.fault_grid, nav.frames_on, nav._world_key = None, None, False, True, None
    nav.abort, nav.semantic, nav.room, nav.area, nav.area_agrees = None, None, None, None, None
    nav._sem_lock, nav._closing, nav._closure_window = threading.Lock(), threading.Event(), []
    nav.range._nearest_mm = 600
    nav.range.unseen_ahead = lambda *a, **k: None
    nav.localisation.on_odom(NS, pose)
    nav.loc.on_fix(NS, pose)
    nav.speed_cap = cap
    nav.nav_fixes = frozenset(fixes)
    return nav



def navigator(fixes=(), pose=(1.0, 2.5, 0.0), cap=None, on_move=None, profile=REAL):
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.robot, nav.mapd = Rpc(on_move=on_move), Rpc(make_grid(100, 100))
    nav.configure(profile)
    nav.localisation.bind(nav.mapd)
    nav._t0, nav._log, nav.body, nav.state = time.monotonic(), io.StringIO(), None, types.SimpleNamespace(latest=None, _thread=None)
    nav._states, nav._fv, nav.sense, nav._logging_failed = collections.deque(maxlen=40), None, {}, False
    nav.blocked, nav._seen, nav._low, nav._drop_streak, nav._drop_frame, nav._depth, nav._block = [], set(), {}, 0, None, None, None
    nav.floor_seen, nav.glanced, nav.step_looked, nav.drops, nav.edges, nav._moves = set(), [], [], [], [], []
    sd = nav.profile.sensors.tof8x8.side_drops
    nav.suspects = SuspectMemory(sd.suspect_frames, sd.suspect_ratio, sd.clear_m)
    nav._map_raw, nav.fix_fault, nav.fault_grid, nav.frames_on, nav._world_key = None, None, False, True, None
    nav.abort, nav.semantic, nav.room, nav.area, nav.area_agrees = None, None, None, None, None
    nav._sem_lock, nav._closing, nav._closure_window = threading.Lock(), threading.Event(), []
    nav.range._nearest_mm = 600
    nav.range.unseen_ahead = lambda *a, **k: None
    nav.localisation.on_odom(NS, pose)
    nav.loc.on_fix(NS, pose)
    nav.speed_cap = cap
    nav.nav_fixes = frozenset(fixes)
    return nav


def rows(nav):
    return [json.loads(line) for line in nav._log.getvalue().splitlines()]


def sent(nav):
    return [p for m, p in nav.robot.calls if m == "robot.move"]


def events(nav, kind):
    return [r for r in rows(nav) if r.get("event") == kind]


def decisions(nav):
    """What the navigator decided in a run, with no timing in it: the plans' paths and the commands sent."""
    return {"plans": [r["path"] for r in rows(nav) if r.get("event") == "plan"],
            "commands": [[round(c["vx"], 6), round(c["vyaw"], 6)] for c in sent(nav)]}


def fixed_run():
    """A go_to over open floor with a point planted ahead after the first walking command (the replan the point forces), no fix on."""
    planted, box = [], []

    def on_move(params):
        if params and params.get("vx", 0) > 0.05 and not planted:
            planted.append(True)
            box[0].blocked.append((1.17, 2.5))

    nav = navigator((), on_move=on_move)
    box.append(nav)
    nav.survey = lambda: True
    nav.go_to((4.0, 2.5), 1.2)
    return nav


# ---- the low band, the arcs and the stand, as the fixes read them ---------------------------------------------------------------------
base = navigator()
state = state_of(FX["frames"][0])
height, q = base.range.sensor_pose(state)
tof = P.sensors.tof8x8
Z_TOP = 0.09        # a box top 9 cm above the floor: in the low band from 0.6 to 1.0 m (as tests/test_low_reach_arc_room.py)
LOW_FRAME = {"seq": 1, "t_ns": 1, "rows": 8, "cols": 8, "status": [255] * 64, "distance_mm": [0] * 64}
for i, beam in enumerate(base.range.beams):
    d = rotate(q, beam)
    if d[2] < 0:
        r = (Z_TOP - height) / d[2]
        if 0.7 <= math.hypot(r * d[0], r * d[1]) <= 0.9:
            LOW_FRAME["status"][i], LOW_FRAME["distance_mm"][i] = tof.valid_status[0], round(r * beam[0] * 1000)


def remember_low(fixes, frames=3):
    n = navigator(fixes)
    for k in range(frames):          # LOW_FRAMES different frames: a low box is there in every frame
        fv = types.SimpleNamespace(ok=True, placed=None, pose=(0.0, 0.0, 0.0), state=state, frame={**LOW_FRAME, "seq": k + 1, "t_ns": k + 1})
        n._remember_frame(fv, (0.0, 0.0, 0.0))
    return n


res, org, size = 0.05, -1.0, 40
cells = ["."] * (size * size)
for cy in range(round((-0.45 - org) / res), round((-0.10 - org) / res) + 1):
    for cx in range(round((-0.5 - org) / res), round((0.5 - org) / res) + 1):
        cells[cy * size + cx] = "#"
WALLED = CostGrid.from_map_grid({"res_m": res, "origin": [org, org], "width": size, "height": size, "cells": "".join(cells)}, lethal_m=0.12, inflate_m=0.05)
POSE0 = (0.0, 0.0, 0.0)
ROOM = clearance(WALLED, POSE0[:2], 0.5)


def stand_nav(fixes):
    """A navigator standing with the recorded stand's frames waiting to be taken by _hold (each placed with its own pose)."""
    nav = navigator(fixes, pose=tuple(FX["frames"][0]["pose"]))
    nav.range._nearest_mm = 406
    nav.frames_on = False
    for fr in FX["frames"][:30]:
        nav._placed.append(types.SimpleNamespace(ok=True, placed=None, pose=tuple(fr["pose"]), state=state_of(fr), points=None,
                                                 frame={"seq": fr["seq"], "t_ns": fr["frame_t_ns"], "rows": fr["rows"], "cols": fr["cols"],
                                                        "distance_mm": fr["distance_mm"], "status": fr["status"]}))
    return nav


def extras():
    low, arc, stand = remember_low(()), navigator(()), stand_nav(())
    stand._hold()
    return {"low_blocked": [list(q) for q in low.blocked], "arc_clear": bool(arc._arc_clear(WALLED, POSE0, -1.0, ROOM)),
            "stand_blocked": [list(q) for q in stand.blocked]}


if "--dump" in sys.argv:
    json.dump({**decisions(fixed_run()), **extras()}, open(BASELINE, "w"), indent=1)
    print("wrote", BASELINE)
    sys.exit(0)


# ---- the calibration event ---------------------------------------------------------------------------------------------------------
def calibration(fixes):
    nav = navigator(fixes)
    nav._record_calibration()
    return events(nav, "calibration")[0]


cal = calibration(("sweep-guard", "low-reach"))
check("calibration: nav_fixes is the list as parsed (sorted names)", cal["nav_fixes"] == ["low-reach", "sweep-guard"], cal["nav_fixes"])
check("calibration: no flag, an empty list", calibration(())["nav_fixes"] == [])
check("calibration: the numbers the fixes read, as the profile resolves them (layer_m 0.6, low_reach 1.0, lethal 0.12, radius 0.083)",
      cal["resolved"] == {"layer_m": 0.6, "low_reach_layer_m": 1.0, "lethal_m": 0.12, "radius_m": 0.083}, cal["resolved"])
check("calibration: those are the profile's own", cal["resolved"]["layer_m"] == REAL.sensors.tof8x8.layer_m
      and cal["resolved"]["low_reach_layer_m"] == REAL.sensors.tof8x8.low_reach.layer_m and cal["resolved"]["lethal_m"] == REAL.footprint.lethal_m
      and cal["resolved"]["radius_m"] == REAL.footprint.radius_m)
check("calibration: the keys it had are still there", {"tof", "odom_scale", "profile", "ticks_version", "depth_impairment"} <= set(cal), sorted(cal))

# ---- low_reach ---------------------------------------------------------------------------------------------------------------------
on = remember_low(("low-reach",))
ev = events(on, "low_reach")
check("low-reach on, the low box at 0.8 m kept (LOW_FRAMES frames): one low_reach event", len(ev) == 1 and on.blocked, collections.Counter(r.get("event") for r in rows(on)))
if ev:
    e = ev[0]
    check("low_reach: names the pose, the points kept, their ranges, layer_m and the reach, and the rule",
          e["pose"] == [0.0, 0.0, 0.0] and e["new"] == len(on.blocked) == len(e["points"]) and all(0.6 < r <= 1.0 for r in e["ranges_m"])
          and e["layer_m"] == 0.6 and e["low_reach_m"] == 1.0 and e["decision"]["rule"] == "low_reach" and e["suppressed"] == 0, e)
check("low-reach on, two frames only (the persistence rule keeps nothing): no event", events(remember_low(("low-reach",), frames=2), "low_reach") == [])
check("low-reach off: no event, and the point is dropped as today", events(remember_low(()), "low_reach") == [] and remember_low(()).blocked == [])
other = remember_low(("sweep-guard", "arc-room", "stand-memory"))
check("the other fixes on, low-reach off: no low_reach event", events(other, "low_reach") == [] and other.blocked == [])
rl = remember_low(("low-reach",))
for k in range(4, 9):                       # more frames of the same box: the points are in the memory already, nothing is new, nothing is said
    fv = types.SimpleNamespace(ok=True, placed=None, pose=(0.0, 0.0, 0.0), state=state, frame={**LOW_FRAME, "seq": k, "t_ns": k})
    rl._remember_frame(fv, (0.0, 0.0, 0.0))
check("low_reach: a box that is in the memory already says nothing more", len(events(rl, "low_reach")) == 1, len(events(rl, "low_reach")))

# ---- arc_room ----------------------------------------------------------------------------------------------------------------------
check("the walled repro's room is about 0.07 m", abs(ROOM - 0.07) < 0.03, ROOM)
arc = navigator(("arc-room",))
check("arc-room on, the arc refused: False", arc._arc_clear(WALLED, POSE0, -1.0, ROOM) is False)
ev = events(arc, "arc_room")
check("... one arc_room event, with the pose, the turn, the room, the footprint radius it was held to and the nearest return",
      len(ev) == 1 and ev[0]["pose"] == list(POSE0) and ev[0]["turn"] == -1.0 and ev[0]["room_m"] == round(ROOM, 3)
      and ev[0]["min_room_m"] == REAL.footprint.radius_m and ev[0]["nearest_mm"] == 600 and ev[0]["decision"]["rule"] == "arc_room", ev)
for _ in range(50):                          # the tick asks again and again: the limit
    arc._arc_clear(WALLED, POSE0, -1.0, ROOM)
check("arc_room: 51 refusals in one burst leave one event (at most one a second)", len(events(arc, "arc_room")) == 1, len(events(arc, "arc_room")))
arc._fix_last["arc_room"][0] -= 2.0
arc._arc_clear(WALLED, POSE0, -1.0, ROOM)
ev = events(arc, "arc_room")
check("... and a second later the next says how many it held back (50)", len(ev) == 2 and ev[1]["suppressed"] == 50, [e["suppressed"] for e in ev])
off = navigator(())
check("arc-room off: the arc is allowed (today), no event", off._arc_clear(WALLED, POSE0, -1.0, ROOM) is True and events(off, "arc_room") == [])
open_nav = navigator(("arc-room",))
open_floor = CostGrid.from_map_grid({"res_m": 0.05, "origin": [-1.0, -1.0], "width": 40, "height": 40, "cells": "." * 1600}, lethal_m=0.12, inflate_m=0.05)
check("arc-room on, open floor: allowed, no event", open_nav._arc_clear(open_floor, POSE0, -1.0, clearance(open_floor, POSE0[:2], 0.5)) is True and events(open_nav, "arc_room") == [])
only_other = navigator(("low-reach", "sweep-guard", "stand-memory"))
check("the other fixes on, arc-room off: no arc_room event", only_other._arc_clear(WALLED, POSE0, -1.0, ROOM) is True and events(only_other, "arc_room") == [])

# ---- stand_memory ------------------------------------------------------------------------------------------------------------------
st = stand_nav(("stand-memory",))
st._hold()
ev = events(st, "stand_memory")
check("stand-memory on, a stand's frames taken by _hold: the memory gained points and one stand_memory event says so",
      len(st.blocked) >= 1 and len(ev) == 1 and ev[0]["new"] == len(st.blocked) and ev[0]["blocked"] == len(st.blocked)
      and ev[0]["points"] == [[round(v, 3) for v in q] for q in st.blocked[:8]] and ev[0]["decision"]["rule"] == "stand_memory" and ev[0]["suppressed"] == 0,
      (len(st.blocked), ev[:1]))
st2 = stand_nav(("stand-memory",))
st2._hold()
st2._placed.extend(stand_nav(("stand-memory",))._placed)       # the same frames again the next tick: nothing new, nothing said
st2._hold()
check("stand_memory: a hold tick that brings nothing new is not an event", len(events(st2, "stand_memory")) == 1, len(events(st2, "stand_memory")))
st3 = navigator(("stand-memory",), pose=tuple(FX["frames"][0]["pose"]))
st3.frames_on = False
for fr in FX["frames"][:30]:                 # a stand: a frame or so each tick, the point set growing
    st3._placed.append(types.SimpleNamespace(ok=True, placed=None, pose=tuple(fr["pose"]), state=state_of(fr), points=None,
                                             frame={"seq": fr["seq"], "t_ns": fr["frame_t_ns"], "rows": fr["rows"], "cols": fr["cols"],
                                                    "distance_mm": fr["distance_mm"], "status": fr["status"]}))
    st3._hold()
check("stand_memory: 30 hold ticks inside a second leave one event", len(events(st3, "stand_memory")) == 1, len(events(st3, "stand_memory")))
off = stand_nav(())
off._hold()
check("stand-memory off: the stand is not remembered, no event", off.blocked == [] and events(off, "stand_memory") == [])
mixed = stand_nav(("low-reach", "arc-room", "sweep-guard"))
mixed._hold()
check("the other fixes on, stand-memory off: no stand_memory event", events(mixed, "stand_memory") == [] and mixed.blocked == [])

# ---- no flag: the decisions are the ones recorded before the events existed ---------------------------------------------------------
base_dec = json.load(open(BASELINE))
now_dec = {**decisions(fixed_run()), **extras()}
check("no flag: the plans of the fixed go_to are the baseline's, point for point", now_dec["plans"] == base_dec["plans"] and len(base_dec["plans"]) >= 1, (len(now_dec["plans"]), len(base_dec["plans"])))
N = 10      # the run ends on its timeout: how many ticks fit is the machine's, the first ten commands are the walk's
check("no flag: the first ten commands (vx, vyaw) are the baseline's", now_dec["commands"][:N] == base_dec["commands"][:N] and len(now_dec["commands"]) >= N, (now_dec["commands"][:3], base_dec["commands"][:3]))
check("no flag: the low band keeps what it kept, an arc is cleared as it was, a stand remembers what it did",
      now_dec["low_blocked"] == base_dec["low_blocked"] and now_dec["arc_clear"] == base_dec["arc_clear"] and now_dec["stand_blocked"] == base_dec["stand_blocked"])
run = fixed_run()
fix_events = {"low_reach", "arc_room", "stand_memory", "sweep_guard"}
check("no flag: the run records none of the fix events", not fix_events & {r.get("event") for r in rows(run)}, collections.Counter(r.get("event") for r in rows(run)))

print("FIX-EVENTS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
