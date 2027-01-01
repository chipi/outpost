"""A robot's map and its path beside the true home (RFC-0069 section 6): for tests and the Observatory, never for a mapper.

The map is laid on the home at the drive's start only, and never fitted: a fit would hide its error. How far drawn walls are off
always stands beside how many true walls are there, since one good wall alone would look perfect."""

from __future__ import annotations

import math

from slam.line import FREE, WALL, Map


def placed(start, p):
    """A pose or a point of the mapper's frame, in the home's, for a drive that began at `start` (x, y, yaw)."""
    c, s = math.cos(start[2]), math.sin(start[2])
    q = (start[0] + c * p[0] - s * p[1], start[1] + s * p[0] + c * p[1])
    return q if len(p) == 2 else (*q, math.remainder(start[2] + p[2], math.tau))


def _off(p, wall):
    (x, y), (ax, ay, bx, by) = p, wall
    dx, dy = bx - ax, by - ay
    n = dx * dx + dy * dy
    u = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / n)) if n else 0.0
    return math.hypot(x - ax - u * dx, y - ay - u * dy)


def _along(wall, step):
    ax, ay, bx, by = wall
    n = max(1, round(math.hypot(bx - ax, by - ay) / step))
    return [(ax + (bx - ax) * (i + 0.5) / n, ay + (by - ay) * (i + 0.5) / n) for i in range(n)]


def _at(values, share):
    v = sorted(values)
    return v[min(len(v) - 1, int(share * len(v)))] if v else None


def path(start, believed, true) -> dict:
    """`believed` in the mapper's frame and `true` in the home's, pose by pose."""
    if len(believed) != len(true) or not true:
        raise ValueError("a believed pose for each true one, and at least one")
    e = [math.hypot(b[0] - t[0], b[1] - t[1]) for b, t in zip((placed(start, b) for b in believed), true)]
    return {"largest_m": max(e), "median_m": _at(e, 0.5), "end_m": e[-1], "off_m": e}


def walls(start, m: Map, true_walls, doors=(), near_m: float = 0.15) -> dict:
    """`shown`: the share of true wall with a drawn one within `near_m`. `off_p95_m`: how far drawn walls are from true ones.
    `opened`: the share of true wall the map calls free, with no wall drawn near. `shut`: the doors with no free way through."""
    res, drawn = m.res_m, []
    for i, c in enumerate(m.cells):
        if c == WALL:
            drawn.append(placed(start, (m.origin[0] + (i % m.width + 0.5) * res, m.origin[1] + (i // m.width + 0.5) * res)))
    bins: dict = {}
    for p in drawn:
        bins.setdefault((math.floor(p[0] / near_m), math.floor(p[1] / near_m)), []).append(p)

    def near(p, r=near_m):
        a, b = math.floor(p[0] / near_m), math.floor(p[1] / near_m)
        return any(math.hypot(p[0] - q[0], p[1] - q[1]) <= r for i in (-1, 0, 1) for j in (-1, 0, 1) for q in bins.get((a + i, b + j), ()))

    c, s = math.cos(start[2]), math.sin(start[2])

    def cell(p):
        dx, dy = p[0] - start[0], p[1] - start[1]
        i, j = math.floor((c * dx + s * dy - m.origin[0]) / res), math.floor((c * dy - s * dx - m.origin[1]) / res)
        return m.cells[j * m.width + i] if 0 <= i < m.width and 0 <= j < m.height else None

    spots = [p for w in true_walls for p in _along(w, res)]
    seen = [near(p) for p in spots]
    off = [min(_off(p, w) for w in true_walls) for p in drawn]
    return {"shown": sum(seen) / len(spots), "off_p95_m": _at(off, 0.95),
            "opened": sum(not n and cell(p) == FREE for p, n in zip(spots, seen)) / len(spots),
            "shut": [i for i, d in enumerate(doors) if not any(cell(p) == FREE for p in _along(d, res))]}
