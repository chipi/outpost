"""Where a goal of kind `go_to_area` sends the robot (RFC-0014 section 6: a free point inside the outline). The middle of a room is often furniture: the kitchen's is 5 cm from its
island, and a goal there was refused, "no path on the map", with the robot never moved (the twenty sentences' third pass, 2026-12-28).
Run: cd libs/navcore && uv run --frozen python tests/test_area_goal.py"""

import math
import types

from navcore import server
from navcore.grid import LETHAL_COST, CostGrid, EmptyMap, clearance, plan
from support import check, finish
from worldmodel.site import inside

RES, ROOM_M = 0.05, 0.2
KITCHEN = [(-4.0, 0.5), (-1.0, 0.5), (-1.0, 3.0), (-4.0, 3.0)]
START = (0.0, 2.0, 0.0)


def grid(*walls) -> CostGrid:
    """A floor from (-4.5, 0) to (1, 3.5); `walls` are (x0, y0, x1, y1) boxes."""
    w, h = 110, 70
    cells = "".join("#" if any(a <= -4.5 + (i + 0.5) * RES <= c and b <= (j + 0.5) * RES <= d for a, b, c, d in walls) else "." for j in range(h) for i in range(w))
    return CostGrid.from_map_grid({"res_m": RES, "origin": (-4.5, 0.0), "width": w, "height": h, "cells": cells}, lethal_m=0.15, inflate_m=0.25)


def target(costs, start=START, polygon=KITCHEN):
    return server.place_in(polygon, costs, start, ROOM_M)


middle = server.interior_point(KITCHEN)
empty = grid()
check("an empty room: its middle, as before", target(empty) == middle, target(empty))
island = grid((-3.0, 1.6, -2.4, 2.1))
c = island.cell(*middle)
got = target(island)
check("the middle under an island (the case refused before): the middle is blocked, and the target is not it", island.at(*c) >= LETHAL_COST and got != middle, (island.at(*c), got))
check("... it is in the room, free, with room to turn, and the plan reaches it", inside(got, KITCHEN) and island.at(*island.cell(*got)) < LETHAL_COST
      and clearance(island, got, ROOM_M) >= ROOM_M and plan(island, START[:2], got) is not None, got)
check("... and it is near the middle: under 0.7 m", math.dist(got, middle) < 0.7, math.dist(got, middle))
pocket = grid((-3.0, 1.2, -2.9, 2.3), (-2.1, 1.2, -2.0, 2.3), (-3.0, 1.2, -2.0, 1.3), (-3.0, 2.2, -2.0, 2.3))
got = target(pocket)
check("a middle that is free but walled in: a place the robot can reach", plan(pocket, START[:2], middle) is None and plan(pocket, START[:2], got) is not None and inside(got, KITCHEN), got)
shut = grid((-1.0, 0.0, -0.9, 3.5))
check("a room with no way in: its middle, so the refusal is said of the room as before", target(shut) == middle, target(shut))

# the goal itself: what the navigator is sent to
sent = []


def goal_run(costs):
    run = object.__new__(server.GoalRun)
    run.areas = [types.SimpleNamespace(aid="kitchen", polygon=KITCHEN)]
    run.params, run.spec = {"area": "kitchen"}, {"kind": "go_to_area", "params": {"area": "kitchen"}}

    def costs_here(pose):
        if costs is None:
            raise EmptyMap("no map yet")
        return costs
    run.nav = types.SimpleNamespace(loc=types.SimpleNamespace(pose=lambda: START if not sent else (*sent[-1], 0.0)), costs_here=costs_here, pivot_obstacle_m=ROOM_M,
                                    go_to=lambda goal, *a: sent.append(goal) or {"status": "reached"})
    return run


state, reason, _ = goal_run(island)._do_go_to_area()
check("`go_to_area` drives to that place and is reached inside the room", state == "reached" and sent[-1] == target(island), (state, reason, sent))
sent.clear()
state, reason, _ = goal_run(None)._do_go_to_area()
check("with no map yet it goes for the middle, as before", state == "reached" and sent[-1] == middle, (state, reason, sent))
finish("test_area_goal")
