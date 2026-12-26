"""The poses of the rehearsal: shared by the score test and the render pin."""

import math

H = math.pi / 2

# name, pose (x, y, yaw): the robot's own start, turned either way, off-centre, in the corridor, past the cubes, near and far ones, in the living room facing the yellow cube
POSES = [
    ("start, facing -y", (0.0, 2.3, -H)),
    ("start, turned 29 deg left", (0.0, 2.3, -H + 0.5)),
    ("start, turned 29 deg right", (0.0, 2.3, -H - 0.5)),
    ("off-centre, x -0.5", (-0.5, 1.9, -H)),
    ("yawed 1.2, x 0.3", (0.3, 1.2, -1.2)),
    ("past the red cube", (0.2, 0.9, -H)),
    ("green cube 0.53 m", (0.1, 0.6, -H)),
    ("green cube 0.25 m, turned", (0.0, 0.3, -H + 0.3)),
    ("green behind, blue ahead", (0.0, -0.3, -H)),
    ("blue cube 0.91 m", (0.0, -1.0, -H)),
    ("turned the other way, near green", (0.3, 0.5, -1.87)),
    ("facing +y from the south", (0.1, -1.6, H)),
    ("red far, turned", (0.0, -0.5, 1.97)),
    ("living room, yellow 1.2 m", (-3.2, -0.5, 0.0)),
    ("living room, yellow 1.29 m, turned", (-3.2, 0.0, -0.3)),
    ("living room, yellow 0.53 m", (-2.5, -0.5, 0.0)),
]
