"""The robot's posture in the world, the maths of RFC-0039's payload check (R7): where the tipping lines are. Pure Python, no MuJoCo.

    hull = convex_hull(points)                              # the floor contacts' (x, y) in the chassis's horizontal frame, x forward, y left; counter-clockwise
    margins = tipping_margins(points, (com_x, com_y), com_height)
    margins["front"]   # {"distance_m": how far the centre of mass is inside the front contact line, "tilt_deg": atan(distance / height)}

A body tips over a contact line when it is tilted by `atan(distance / height)`, the distance being the centre of mass's horizontal distance to the line and the height its height over the
floor. The front line is the hull's edge that faces forward most, the side lines the ones that face left and right most; a rear edge is reported when one faces back."""

import math

AXES = {"front": (1.0, 0.0), "rear": (-1.0, 0.0), "left": (0.0, 1.0), "right": (0.0, -1.0)}
FACING_MIN = {"front": 0.7, "rear": 0.9, "left": 0.5, "right": 0.5}      # an edge whose outward normal points less than this much (cosine) the way is not that line (a triangle's two slanted edges are sides, not a rear)


def convex_hull(points) -> list:
    """The convex hull of 2D points as a counter-clockwise list with no collinear point (Andrew's monotone chain); the points themselves when there are fewer than three."""
    pts = sorted({(float(x), float(y)) for x, y in points})
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def tipping_margins(points, com_xy, com_height: float):
    """{"front"|"rear"|"left"|"right": {"distance_m", "tilt_deg"}} for the contact lines of `points`, or None when the points do not enclose an area (fewer than three, or all in a line) or the
    centre of mass is not above the floor. A direction with no edge facing it is left out. `distance_m` is negative when the centre of mass is outside the line (already tipped)."""
    hull = convex_hull(points)
    if len(hull) < 3 or not com_height > 0:
        return None
    best = {}
    for i, a in enumerate(hull):
        b = hull[(i + 1) % len(hull)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy)
        if n < 1e-9:
            continue
        normal = (dy / n, -dx / n)                           # outward, for a counter-clockwise hull
        inside = -((com_xy[0] - a[0]) * normal[0] + (com_xy[1] - a[1]) * normal[1])
        for name, axis in AXES.items():
            facing = normal[0] * axis[0] + normal[1] * axis[1]
            if facing >= FACING_MIN[name] and (name not in best or facing > best[name][0]):
                best[name] = (facing, inside)
    return {name: {"distance_m": round(inside, 5), "tilt_deg": round(math.degrees(math.atan2(inside, com_height)), 3)} for name, (_, inside) in best.items()}
