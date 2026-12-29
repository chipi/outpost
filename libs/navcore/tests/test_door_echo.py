"""The echo of a door frame's corner at the very edge of the cone is the map's own (2026-12-29, two of four searches for the green cube in the
office: the robot shut itself out). The recorded place, turn and range of both; the wall's end as the map has it, every cell it touches filled.
The corner was 15.1 and 14.7 degrees off the axis of a 15 degree half cone, and no ray met it: the echo went on the axis, in the open door. The
belief is a few centimetres off and the map a cell coarse, so a surface up to one cell past the cone's edge explains an echo. No robot, no
simulator.

    uv run python tests/test_door_echo.py"""

import math

from navcore import plugins

from support import check, finish, profile

R = plugins.load(profile("ev3"))["range_sensing"]
R.mount_x_m, R.mount_y_m, R.half_cone_rad = 0.08609, 0.0004, math.radians(15.0)
RES, W, H, OX, OY = 0.05, 80, 60, -1.0, -1.0


def world(*boxes):
    """The map of boxes (x0, x1, y0, y1): every cell a box touches, as the scene's map has them."""
    cells = ["#" if any(x0 < OX + (i % W + 1) * RES - 1e-9 and OX + (i % W) * RES + 1e-9 < x1 and y0 < OY + (i // W + 1) * RES - 1e-9 and OY + (i // W) * RES + 1e-9 < y1 for x0, x1, y0, y1 in boxes) else "." for i in range(W * H)]
    return {"res_m": RES, "origin": [OX, OY], "width": W, "height": H, "cells": "".join(cells)}


FRAME_END = world((0.44, 0.56, 0.6, 1.4))
BELIEF, OTHER = (0.168, 0.031, 0.68), (0.16, 0.02, 0.70)
check("the door frame's corner at the cone's edge explains the echo", R.map_explains({"range_m": 0.604}, BELIEF, FRAME_END, 0.15))
check("... in the other run too", R.map_explains({"range_m": 0.608}, OTHER, FRAME_END, 0.15))
check("an echo nearer than the frame is something else: it is remembered", not R.map_explains({"range_m": 0.30}, BELIEF, FRAME_END, 0.15))
check("a wall well beside the cone (0.2 m past its edge) explains nothing", not R.map_explains({"range_m": 0.61}, (0.168, 0.031, 0.68 - math.radians(20)), FRAME_END, 0.15))
check("no map surface near: a new obstacle", not R.map_explains({"range_m": 0.61}, BELIEF, world(), 0.15))
finish("DOOR ECHO")
