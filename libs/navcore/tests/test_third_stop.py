"""A route that has stopped the robot three times in one place is not kept (2026-12-29: a camera robot against a cube its cone had never had in it: 54 to 85 stops, the old
route kept every time although a new one led round the cube, because keep_current reads the waypoints and not the way from the robot to the first of them).
No robot, no simulator. Run: `uv run python tests/test_third_stop.py` in libs/navcore."""

import math

from navcore.grid import CostGrid, keep_current, plan
from navcore.stuck import StopsInPlace

from support import check, finish

ROOM = ["#" * 60] + ["#" + "." * 58 + "#" for _ in range(58)] + ["#" * 60]
GRID = {"res_m": 0.05, "origin": [0.0, 0.0], "width": 60, "height": 60, "cells": "".join(ROOM)}
HERE, GOAL, CUBE = (1.5, 1.5, 0.0), (2.6, 1.5), [(1.60, 1.52), (1.60, 1.48)]
grid = CostGrid.from_map_grid(GRID, lethal_m=0.15, inflate_m=0.31).with_blocked(CUBE, 0.15, 0.31)
route = [(1.80 + 0.1 * k, 1.5) for k in range(9)]           # what is left of the old route: its first waypoint lies behind the cube
fresh = plan(grid, HERE[:2], GOAL)
check("(the old route is kept although the cube stands on the way to its first waypoint, and a new one leads round)",
      keep_current(grid, route, HERE, fresh) and max(abs(p[1] - 1.5) for p in fresh) > 0.15, fresh[:4])

stops = StopsInPlace()
check("one stop and a second say nothing", not stops.add(0.0, HERE) and not stops.repeated and not stops.add(0.3, HERE) and not stops.repeated)
check("the third in the same place does", stops.add(0.6, (1.52, 1.51, 0.3)) and stops.repeated)
check("... and stays so until a stop comes elsewhere", stops.add(0.9, HERE) and not stops.add(1.2, (1.6, 1.5, 0.0)) and not stops.repeated)
stops = StopsInPlace()
check("the sixth in one place: the robot is held there", [stops.add(0.5 * k, HERE) and stops.held for k in range(6)] == [False] * 5 + [True])
stops = StopsInPlace()
check("stops far apart in time are not one place's", not any(stops.add(t, HERE) for t in (0.0, 7.0, 14.0, 21.0)))
stops = StopsInPlace()
check("a robot that gets on between its stops is not stuck", not any(stops.add(0.5 * k, (1.0 + 0.05 * k, 1.5, 0.0)) for k in range(10)))

finish("THIRD STOP")
