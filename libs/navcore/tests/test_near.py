"""navcore.near: what the camera saw near the robot stays until it is looked at again and is not there. Views worked out by hand from legs, walls and toys on a made-up floor; no robot, no socket.
Run: cd libs/navcore && uv run --frozen python tests/test_near.py"""

import math

from navcore.near import LOOKS, Near
from support import check, finish

ORIGIN, HALF, COLS, BLIND, FAR = (0.08, 0.0), math.radians(34.5), 60, 0.8, 4.0


def view(pose, legs=(), toys=(), wall=3.0):
    """What a camera on a robot at `pose` sees of round things (x, y, radius) and of a wall across x = `wall`, as the view socket gives it."""
    c, s = math.cos(pose[2]), math.sin(pose[2])
    o = (pose[0] + c * ORIGIN[0], pose[1] + s * ORIGIN[0])

    def meet(a, things, end):
        r = end
        for x, y, rad in things:
            along, side = (x - o[0]) * math.cos(a) + (y - o[1]) * math.sin(a), -(x - o[0]) * math.sin(a) + (y - o[1]) * math.cos(a)
            if along > 0 and abs(side) < rad:
                r = min(r, along - math.sqrt(rad ** 2 - side ** 2))
        return r

    out = {"points": [], "free": [], "low": [], "low_clear": []}
    for i in range(COLS):
        b = HALF - (i + 0.5) * 2 * HALF / COLS
        a = pose[2] + b
        end = (wall - o[0]) / math.cos(a) if math.cos(a) > 1e-6 else 99.0
        r = meet(a, legs, end)
        at = lambda d: (ORIGIN[0] + d * math.cos(b), d * math.sin(b))
        if r >= BLIND:
            out["points" if r <= FAR else "free"].append(at(min(r, FAR)))
        low = meet(a, toys, min(r, 1.8))
        if low >= BLIND:
            out["low" if low < min(r, 1.8) else "low_clear"].append(at(low))
    return out


def take(n, pose, **k):
    v = view(pose, **k)
    return n.take(pose, v["points"], v["free"], v["low"], v["low_clear"], ORIGIN)


def by(n, x, y):
    return any(math.dist(p, (x, y)) < 0.08 for p in n.points())


LEG, TOY = (1.2, 0.1, 0.018), (1.1, -0.2, 0.05)
n = Near(1.5)
new, gone = take(n, (0, 0, 0), legs=[LEG], toys=[TOY])
check("a thin leg and a low toy are remembered from the first view, the wall behind them is too far to be", by(n, 1.2, 0.1) and by(n, 1.1, -0.2) and all(p[0] < 1.6 for p in n.points()) and len(new) == len(n.points()), n.points())
held = len(n.points())
new, gone = take(n, (0, 0, 0), legs=[LEG], toys=[TOY])
check("seen again it is nothing new", new == [] and gone == [] and len(n.points()) == held)
for k in range(1, 9):
    take(n, (0.1 * k, 0, 0), legs=[LEG], toys=[TOY])
check("driven up to, they stay though the camera is blind so near", by(n, 1.2, 0.1) and by(n, 1.1, -0.2), n.points())
for _ in range(20):
    take(n, (0.8, 0, math.pi), wall=-9)
check("turned away from, they stay, however often the robot looks elsewhere", by(n, 1.2, 0.1) and by(n, 1.1, -0.2))
for _ in range(200):
    take(n, (0.0, 0, 0), legs=[LEG], toys=[TOY])
check("looked at for long, they are not forgotten for being old", by(n, 1.2, 0.1) and by(n, 1.1, -0.2))

take(n, (0, 0, 0), toys=[TOY])
take(n, (0, 0, 0), toys=[TOY])
check("two views that miss a leg do not take it away", by(n, 1.2, 0.1))
take(n, (0, 0, 0), legs=[LEG], toys=[TOY])
for _ in range(LOOKS - 1):
    take(n, (0, 0, 0), toys=[TOY])
check("... and the count begins again once it was seen", by(n, 1.2, 0.1))
_, gone = take(n, (0, 0, 0), toys=[TOY])
check("a leg that was taken away is forgotten after three looks, and the toy beside it is not: the rays that pass over a toy say nothing of it", gone and not by(n, 1.2, 0.1) and by(n, 1.1, -0.2), n.points())
for _ in range(LOOKS):
    take(n, (0, 0, 0))
check("a toy that was taken away is forgotten when the floor is seen where it lay", n.points() == [], n.points())

n = Near(1.5)
take(n, (0, 0, 0), legs=[LEG])
for _ in range(9):
    take(n, (0, 0, 0), legs=[(1.0, 0.08, 0.15)])
check("something that came to stand in front of a leg hides it and does not take it away", by(n, 1.2, 0.1), n.points())
for _ in range(9):
    n.take((0, 0, 0), [], [], [], [], ORIGIN)
check("a picture with no returns at all takes nothing away", by(n, 1.2, 0.1))

n = Near(1.5)
take(n, (0, 0, 0), legs=[LEG])
n.move(lambda p: (p[0] + 0.3, p[1] - 0.1))
check("it moves with the belief's frame", by(n, 1.5, 0.0) and not by(n, 1.2, 0.1), n.points())
n.keep([])
check("what the navigator clears is new when it is seen again", n.points() == [] and take(n, (0, 0, 0), legs=[LEG])[0] != [])

finish("what is near")
