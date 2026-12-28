"""A second look (2026-12-28, the office's open door in the twenty sentences' runs): a wide cone's echo of a wall's end was remembered in the open door beside it, and the robot believed itself
shut in. Echoes that alone close the only way are forgotten once and read again. No robot, no simulator.
Run: `uv run python tests/test_second_look.py` in libs/navcore."""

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

finish("SECOND LOOK")
