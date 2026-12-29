"""A second look (2026-12-28, the office's open door in the twenty sentences' runs): a wide cone's echo of a wall's end was remembered in the open door beside it, and the robot believed itself
shut in. Echoes that alone close the only way are forgotten once and read again. No robot, no simulator.
Run: `uv run python tests/test_second_look.py` in libs/navcore."""

import math
from types import SimpleNamespace

from navcore import plugins
from navcore.navigator import Navigator

from support import check, finish, profile

prof = profile("ev3")
ROOMS = ["#" * 60] + ["#" + "".join("#" if x == 30 and not 12 <= y < 21 else "." for x in range(1, 59)) + "#" for y in range(1, 33)] + ["#" * 60]
nav = Navigator.__new__(Navigator)
nav.range, nav.fp, nav.goal_clearance_m, nav.drops, nav.edges = plugins.load(prof)["range_sensing"], prof.footprint, None, [], []
nav._map_raw = {"res_m": 0.05, "origin": [0.0, 0.0], "width": 60, "height": 34, "cells": "".join(ROOMS)}
nav.drop_lethal_m = nav.drop_inflate_m = nav.edge_lethal_m = nav.edge_inflate_m = 0.1
said = []
nav.record = lambda **e: said.append(e)
AT, THERE, ECHO, ASIDE = (0.6, 0.8, 0.0), (2.4, 0.8), (1.52, 0.82), (0.5, 1.4)
nav.blocked, nav._seen, nav._low, nav._moves = [ECHO, ASIDE], set(), {}, []
check("an echo that alone closes the only door is forgotten, and only that one", nav.second_look(AT, THERE) and nav.blocked == [ASIDE] and [e["event"] for e in said] == ["second_look"], (nav.blocked, said))
nav.blocked = [ASIDE, (1.50, 0.84)]
check("read again at the same place it is believed: it stays", not nav.second_look(AT, THERE) and len(nav.blocked) == 2, nav.blocked)
nav._moves, kept = [(3.0, 0.0, 0.0), (-3.0, 0.0, 0.0)], nav._doubted
check("... and after the belief's frame moved away and back", not nav.second_look(AT, THERE) and len(nav.blocked) == 2, nav.blocked)
nav._moves = [(0.0, 0.0, 0.5)]
check("... while a place the memory's move took elsewhere is another place: this one is read again", nav.second_look(AT, THERE), nav.blocked)
nav._moves, nav._doubted, nav.blocked = [], kept, [ASIDE, (1.50, 0.84)]
check("with no way on the map itself nothing is forgotten", not nav.second_look(AT, (2.4, 9.0)) and len(nav.blocked) == 2, nav.blocked)
nav._doubted, nav.range = [], object()
check("a sensor that places what it sees (no wide cone) is believed at once", not nav.second_look(AT, THERE) and len(nav.blocked) == 2, nav.blocked)

# Forgotten is not enough (2026-12-29, the NXT's challenges 6 and 10): the next frame, from the same spot, put the echo back 0.04 to 0.24 s later and the goal was refused.
def frame(range_m: float, seq: int):
    raw = {"kind": "range1d", "seq": seq, "t_ns": seq, "range_m": range_m}
    return SimpleNamespace(ok=True, frame=raw, state=None, pose=None, placed=None)


def reads(pose: tuple, seq: int) -> list:
    """What the memory takes from an echo of the doubted place, read from `pose`."""
    ahead = math.dist(pose[:2], ECHO) - MOUNT_X
    return nav._remember_frame(frame(ahead, seq), pose)


def doubt() -> None:
    nav._doubted, nav._reread, nav._moves, nav._seen, nav.blocked = [], [], [], set(), [ECHO, ASIDE]
    check("(the echo is doubted)", nav.second_look(NEAR, THERE) and nav.blocked == [ASIDE], nav.blocked)


nav.range, nav.layer_m, nav._low_counts = plugins.load(prof)["range_sensing"], 1.0, False
nav.range.map_explains = lambda *a: False      # the wall rule has nothing to say here: the belief is a few degrees off
MOUNT_X, NEAR = nav.range.mount_x_m, (0.9, 0.82, 0.0)
doubt()
check("the same echo from the same spot says nothing new: it is not remembered", reads(NEAR, 1) == [] and nav.blocked == [ASIDE], nav.blocked)
check("... nor from a few centimetres on", reads((0.96, 0.82, 0.0), 2) == [] and nav.blocked == [ASIDE], nav.blocked)
check("read from a new place it is believed", len(reads((1.08, 0.82, 0.0), 3)) == 1 and len(nav.blocked) == 2, nav.blocked)
check("... and a second look does not forget it again", not nav.second_look((1.08, 0.82, 0.0), THERE), nav.blocked)
doubt()
turn = nav.range.half_cone_rad * 1.1
at = (ECHO[0] - 0.62 * math.cos(turn), ECHO[1] - 0.62 * math.sin(turn), turn)
nav._reread = [(ECHO, (at[0], at[1], 0.0), 0)]
check("read from the same place turned by more than half the cone it is believed", len(reads(at, 4)) == 1, nav.blocked)
doubt()
check("an echo from another place than the doubted one is remembered at once", len(nav._remember_frame(frame(0.2, 5), NEAR)) == 1, nav.blocked)
doubt()
nav._moves = [(0.5, 0.0, 0.0)]
moved = (NEAR[0] + 0.5, NEAR[1], 0.0)
check("the spot and the place follow the memory's moves", nav._remember_frame(frame(math.dist(NEAR[:2], ECHO) - MOUNT_X, 6), moved) == [], nav.blocked)

finish("SECOND LOOK")
