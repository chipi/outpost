"""What became of each echo, in the run's record (runfile's `echo`): one row a frame for the obstacle memory and one for the safety stop, saying stored, known already, a known
wall's, too far or no pose. An observer: the memory is the same with it and without it. No robot, no simulator.
Run: `uv run python tests/test_echo_log.py` in libs/navcore."""

import math
import random
from types import SimpleNamespace

from navcore import plugins
from navcore.navigator import Navigator
from runfile import validate

from support import check, finish, profile

prof = profile("ev3")
ROOM = ["#" * 60] + ["#" + "." * 58 + "#" for _ in range(32)] + ["#" * 60]
GRID = {"res_m": 0.05, "origin": [0.0, 0.0], "width": 60, "height": 34, "cells": "".join(ROOM)}


class Log:
    frame_kind = "range_frame"

    def __init__(self):
        self.rows = []

    def echo(self, sid, ts, payload):
        self.rows.append(payload)


def navigator(log):
    nav = Navigator.__new__(Navigator)
    nav.range, nav.fp, nav.goal_clearance_m, nav.layer_m, nav._low_counts = plugins.load(prof)["range_sensing"], prof.footprint, None, 0.8, False
    nav._map_raw, nav.blocked, nav._seen, nav._low, nav._moves, nav.runlog, nav._sid, nav._t0, nav._echoed = GRID, [], set(), {}, [], log, 1, 0.0, {}
    return nav


def frame(range_m, seq, placed=True):
    return SimpleNamespace(ok=True, frame={"kind": "range1d", "seq": seq, "t_ns": seq, "range_m": range_m}, state=None, pose=None, placed=placed)


log, MID = Log(), (1.0, 0.8, 0.0)
nav, bare = navigator(log), navigator(None)
READ = [(frame(0.4, 1), MID), (frame(0.4, 2), MID), (frame(1.2, 3), MID), (frame(0.4, 4), (2.45, 0.8, 0.0)), (frame(0.4, 4), (2.45, 0.8, 0.0)), (frame(None, 5), MID)]
for f, at in READ:
    nav._remember_frame(f, at)
    bare._remember_frame(f, at)
rows = {r["seq"]: r for r in log.rows}
mount = nav.range.mount_x_m
check("a new echo is stored, where it was put", rows[1]["outcome"] == "stored" and math.dist(rows[1]["stored"], (1.4 + mount, 0.8)) < 0.002, rows[1])
check("the same echo again is known already, with the point it met", rows[2]["outcome"] == "already_known" and rows[2]["stored"] == rows[1]["stored"], rows[2])
check("one beyond the memory's reach is too far", rows[3]["outcome"] == "too_far" and rows[3]["stored"] is None, rows[3])
check("the room's own wall is a known wall, with its cell and nothing stored", rows[4]["outcome"] == "known_wall" and rows[4]["wall"] in ([2.975, 0.825], [2.975, 0.775]) and rows[4]["stored"] is None, rows[4])
check("no echo, no row; a frame read twice has one", 5 not in rows and [r["seq"] for r in log.rows] == [1, 2, 3, 4], [r["seq"] for r in log.rows])
nav._log_echo(frame(0.4, 1), "reflex", "already_known", MID, (0.4 + mount, 0.0))
nav._log_echo(frame(0.4, 6, placed=False), "memory", "no_pose", None)
check("the safety stop's row stands beside the memory's for one frame, and a frame with no pose says so", [(r["seq"], r["by"], r["outcome"]) for r in log.rows[-2:]]
      == [(1, "reflex", "already_known"), (6, "memory", "no_pose")], log.rows[-2:])
bad = [(r, e) for r in log.rows if (e := validate.check(1.0, "echo", r, 0.0))]
check("every row is one the run format takes", not bad, bad)
check("the memory is the same with the record and without it", nav.blocked == bare.blocked and nav._seen == bare._seen, (nav.blocked, bare.blocked))
log.echo = lambda *a: 1 / 0
nav._remember_frame(frame(0.3, 7), MID)
check("a record that fails does not stop the robot: the echo is remembered", len(nav.blocked) == 2, nav.blocked)

rng, missing, said = random.Random(7), [], 0
for k in range(3000):
    at, f = (rng.uniform(0.2, 2.8), rng.uniform(0.2, 1.5), rng.uniform(-math.pi, math.pi)), {"range_m": rng.uniform(0.05, 0.8)}
    if nav.range.map_explains(f, at, GRID, nav.ring_m):
        said += 1
        if nav.range.wall_cell(f, at, GRID, nav.ring_m) is None:
            missing.append((at, f))
check("whenever the wall rule says yes, the record finds the wall", said > 300 and not missing, (said, missing[:2]))

finish("ECHO LOG")
