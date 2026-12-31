"""What stands on the floor, from the distance picture alone (`stands.py`): drawn rooms, each a floor, a wall and boxes, seen by the lab's camera. No model, no socket.
    cd apps/perception && uv run python tests/test_stands.py"""

import math

from outpost_perception import convert, stands
from rig import Checks

check = Checks("PERCEPTION STANDS")
W, H = 320, 240
F = 160 / math.tan(math.radians(34.5))
K = {"fx": F, "fy": F, "cx": 160.0, "cy": 120.0}
MOUNT = {"x_m": 0.08, "y_m": 0.0, "z_m": 0.146, "roll_deg": 0.0, "pitch_deg": 13.76, "yaw_deg": 0.0}
WALL = (3.0, 3.1, -4.0, 4.0, 0.0, 2.5)
ROT = convert._rotation(0.0, MOUNT["pitch_deg"], 0.0)


def seen(*solids, near=0.8, far=4.0):
    """The distance picture of a floor and `solids` (x0, x1, y0, y1, z0, z1 in the robot's frame), 0 nearer than `near` and beyond `far`."""
    out = []
    for v in range(H):
        for u in range(W):
            a, b = -(u + 0.5 - K["cx"]) / F, -(v + 0.5 - K["cy"]) / F
            d = [r[0] + r[1] * a + r[2] * b for r in ROT]
            o, best = (MOUNT["x_m"], 0.0, MOUNT["z_m"]), -MOUNT["z_m"] / d[2] if d[2] < -1e-9 else 99.0
            for s in solids:
                lo, hi = 0.0, 99.0
                for n in range(3):
                    if abs(d[n]) < 1e-9:
                        hi = hi if s[2 * n] <= o[n] <= s[2 * n + 1] else -1.0
                        continue
                    t = sorted(((s[2 * n] - o[n]) / d[n], (s[2 * n + 1] - o[n]) / d[n]))
                    lo, hi = max(lo, t[0]), min(hi, t[1])
                if lo <= hi and 0 < lo < best:
                    best = lo
            out.append(round(1000 * best) if near <= best <= far else 0)
    return out


def found(*solids, **kw):
    return stands.boxes(seen(*solids, **kw), W, H, K, MOUNT)


MUG = (1.5, 1.6, -0.05, 0.05, 0.0, 0.12)
check("an empty room: nothing", found(WALL) == [], found(WALL))
got = found(WALL, MUG)
check("a small thing on the floor is one box, about its size", len(got) == 1 and 0.08 <= got[0]["wide_m"] <= 0.14 and 0.09 <= got[0]["high_m"] <= 0.13, got)
check("... round the middle of the picture, where it stands", abs((got[0]["x0"] + got[0]["x1"]) / 2 - 160) <= 4 and math.dist(got[0]["at"], (1.5, 0.0)) < 0.06 and abs(got[0]["distance_m"] - 1.42) < 0.06, got)
two = found(WALL, MUG, (2.2, 2.35, 0.6, 0.75, 0.0, 0.15))
check("two things: two boxes, the nearer first", [round(t["at"][1], 1) for t in two] == [0.0, 0.7], two)
check("a cupboard is too high, a sofa too wide", found(WALL, (1.8, 2.2, -0.2, 0.2, 0.0, 1.8)) == [] and found(WALL, (1.8, 2.2, -0.5, 0.5, 0.0, 0.4)) == [])
TABLE = [(1.5, 1.55, y, y + 0.05, 0.0, 0.7) for y in (-0.3, 0.05)] + [(1.5, 2.1, -0.3, 0.1, 0.42, 0.7)]
check("the wall between two table legs under a table top is no thing", found(WALL, *TABLE) == [], found(WALL, *TABLE))
corner = found(WALL, (1.0, 1.1, 0.0, 1.0, 0.0, 2.0), (1.5, 1.6, -0.12, 0.06, 0.0, 0.2))
check("a thing half behind a corner is found", len(corner) == 1 and corner[0]["at"][1] < 0.0, corner)
check("a thing cut by the picture's edge is not: its size is not known", found(WALL, (1.5, 1.6, 0.9, 1.15, 0.0, 0.12)) == [], found(WALL, (1.5, 1.6, 0.9, 1.15, 0.0, 0.12)))
check("a thing that hangs or stands on a shelf is not on the floor", found(WALL, (1.5, 1.6, -0.05, 0.05, 0.15, 0.27)) == [], found(WALL, (1.5, 1.6, -0.05, 0.05, 0.15, 0.27)))
check("no distance at all: nothing", stands.boxes([0] * (W * H), W, H, K, MOUNT) == [])
check.done()
