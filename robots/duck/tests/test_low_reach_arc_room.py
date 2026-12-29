"""--nav-fix low-reach and --nav-fix arc-room (both off by default; the night traces of odo14 rep3 and ch25-s2).
low-reach: the low band joins the obstacle memory out to sensors.tof8x8.low_reach.layer_m (1.0 m), the obstacle class keeping layer_m (0.6 m on the real duck; the simulated one has 1.0 m since
2026-12-29, where the fix adds nothing, so these cases set 0.6):
ch25-s2's 8.2 cm box is classed low within 0.45 m but seen mostly at 0.6 to 1.7 m, where today's layer_m drops it.
arc-room: an arc (a turn while walking) is refused, "no room to turn", when the grid's room beside the duck is under footprint.radius_m (0.083 m): odo14 rep3
commanded one (0.2 m/s, -1.0 rad/s) at a room of 0.07 m, because arc_clear reads only the nearest return ahead, one cell ahead and the hazards.
No simulator. Run: cd robots/duck && uv run python tests/test_low_reach_arc_room.py"""

import collections
import io
import json
import math
import sys
import time
import types
from pathlib import Path

from navcore import memory, pivot
from navcore.goals import NAV_FIXES, nav_fixes
from navcore.grid import CostGrid, clearance
from navcore.side_drops import SuspectMemory
from duck.nav.run import Navigator
from duck.plugins.tof8x8 import rotate
from duck.profile import load
from duck.replay import state_of

P = load("sim")
LAYER_M = load(None).sensors.tof8x8.layer_m        # the real duck's reach, the one low-reach was made for
FX = json.load(open(Path(__file__).parent / "fixtures" / "stand_ch3_s2.json"))

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


class Rpc:
    def __init__(self):
        self.calls = []

    def call(self, method, params=None):
        self.calls.append((method, params))
        return {}


def navigator(fixes=()):
    nav = Navigator.__new__(Navigator)
    nav._init_capture()
    nav.robot, nav.mapd = Rpc(), Rpc()
    nav.configure(P)
    nav.layer_m = LAYER_M
    nav._t0, nav._log, nav.body, nav.state = time.monotonic(), io.StringIO(), None, types.SimpleNamespace(latest=None, _thread=None)
    nav._states, nav._fv, nav.sense, nav._logging_failed = collections.deque(maxlen=40), None, {}, False
    nav.blocked, nav._seen, nav._low, nav.drops, nav.edges = [], set(), {}, [], []
    sd = nav.profile.sensors.tof8x8.side_drops
    nav.suspects = SuspectMemory(sd.suspect_frames, sd.suspect_ratio, sd.clear_m)
    nav.range._nearest_mm = 406
    nav.nav_fixes = frozenset(fixes)
    return nav


# ---- the names and the defaults ---------------------------------------------------------------------------------------------------
check("low-reach and arc-room are named navigator fixes, parsed with another",
      {"low-reach", "arc-room"} <= set(NAV_FIXES) and nav_fixes("low-reach,arc-room,detour") == frozenset({"low-reach", "arc-room", "detour"}), NAV_FIXES)
check("neither is on by default", Navigator.nav_fixes == frozenset())

# ---- low-reach: a frame whose low band is out at 0.8 m --------------------------------------------------------------------------------
tof = P.sensors.tof8x8
check("the profile: layer_m 0.6 on the real duck and 1.0 simulated for the obstacle class, low_reach.layer_m 1.0 for the low band",
      LAYER_M == 0.6 and tof.layer_m == 1.0 and tof.get("low_reach") is not None and tof.low_reach.layer_m == 1.0, (tof.layer_m, tof.get("low_reach")))
base = navigator()
state = state_of(FX["frames"][0])
height, q = base.range.sensor_pose(state)
Z_TOP = 0.09        # a box top 9 cm above the floor: in the low band from 0.6 to 1.0 m (0.035 + 0.02 h <= z < 0.08 + 0.03 h)
frame = {"seq": 1, "t_ns": 1, "rows": 8, "cols": 8, "status": [255] * 64, "distance_mm": [0] * 64}
for i, beam in enumerate(base.range.beams):
    d = rotate(q, beam)
    if d[2] < 0:
        r = (Z_TOP - height) / d[2]          # the beam's length to a surface at Z_TOP
        if 0.7 <= math.hypot(r * d[0], r * d[1]) <= 0.9:
            frame["status"][i], frame["distance_mm"][i] = tof.valid_status[0], round(r * beam[0] * 1000)
low = base.range.low_points(frame, state, within_m=1.0)
check("the fixture frame has low-band returns at about 0.8 m", len(low) >= 2 and all(0.65 <= math.hypot(*p) <= 1.0 for p in low), low)
check("and none within layer_m 0.6", base.range.low_points(frame, state, within_m=0.6) == [])


def remember(fixes, frames=3):
    n = navigator(fixes)
    out = []
    for k in range(frames):          # LOW_FRAMES different frames: a low box is there in every frame
        fv = types.SimpleNamespace(ok=True, placed=None, pose=(0.0, 0.0, 0.0), state=state, frame={**frame, "seq": k + 1, "t_ns": k + 1})
        out = n._remember_frame(fv, (0.0, 0.0, 0.0))
    return n, out


off_nav, off_out = remember(())
check("off: the low box at 0.8 m is dropped by a layer_m of 0.6", off_out == [] and off_nav.blocked == [], off_nav.blocked)
on_nav, on_out = remember(("low-reach",))
check("low-reach: the low box at 0.8 m is kept, once LOW_FRAMES frames saw it", len(on_out) >= 2 and len(on_nav.blocked) >= 2, on_nav.blocked)
few_nav, few_out = remember(("low-reach",), frames=2)
check("low-reach: the persistence rule is unchanged: two frames keep nothing", few_out == [] and few_nav.blocked == [])
check("low-reach leaves the obstacle class its layer_m", on_nav.layer_m == 0.6)
check("memory.low_reach_m: the fix on takes the low band's own reach, off or none takes layer_m",
      memory.low_reach_m(0.6, 1.0, True) == 1.0 and memory.low_reach_m(0.6, 1.0, False) == 0.6 and memory.low_reach_m(0.6, None, True) == 0.6)

# ---- arc-room: the repro of odo14 rep3 at 33.41 s --------------------------------------------------------------------------------------
res, org, size = 0.05, -1.0, 40


def floor(walls=()):
    cells = ["."] * (size * size)
    for x0, y0, x1, y1 in walls:
        for cy in range(round((y0 - org) / res), round((y1 - org) / res) + 1):
            for cx in range(round((x0 - org) / res), round((x1 - org) / res) + 1):
                cells[cy * size + cx] = "#"
    return CostGrid.from_map_grid({"res_m": res, "origin": [org, org], "width": size, "height": size, "cells": "".join(cells)},
                                  lethal_m=0.12, inflate_m=0.05)


# a wall on the right whose lethal edge is about 0.07 m from the trunk (the face about 0.11 m away), floor free ahead
POSE = (0.0, 0.0, 0.0)
walled = floor([(-0.5, -0.45, 0.5, -0.10)])
room = clearance(walled, POSE[:2], 0.5)
check("the repro's room is about 0.07 m, free ahead (no lethal cell 0.25 m ahead)", abs(room - 0.07) < 0.03, room)
off = navigator(())
check("off (today): arc_clear is True at that room, turn -1.0, nearest 406 mm", off._arc_clear(walled, POSE, -1.0, room) is True)
on = navigator(("arc-room",))
check("arc-room: the same arc is refused", on._arc_clear(walled, POSE, -1.0, room) is False)
check("... either way round", on._arc_clear(walled, POSE, 1.0, room) is False)
open_floor = floor()
check("arc-room: open floor (room 0.5) still clears an arc", on._arc_clear(open_floor, POSE, -1.0, clearance(open_floor, POSE[:2], 0.5)) is True)
reach = P.footprint.radius_m
check("the threshold is the profile's footprint.radius_m (0.083): a room a hair under it refuses, at it clears, and odo14 rep3's 0.068 to 0.071 m rooms refuse",
      not pivot.arc_room_ok(reach - 0.001, reach) and pivot.arc_room_ok(reach, reach) and reach == 0.083 and not pivot.arc_room_ok(0.071, reach) and not pivot.arc_room_ok(0.068, reach), reach)

sys.exit(1 if failures else 0)
