"""A finished drive seen from above, for a training project's page: its room from the drive's own scene.xml and where the robot really went from its truth.jsonl, both in the
simulator's frame of that drive (RFC-0059). For people to look at: nothing here reaches a navigator (ADR-0022)."""

from __future__ import annotations

import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path

POINTS_MAX = 40
KEEP_M = 0.02          # a thinned path stays this near the one driven, or as near as POINTS_MAX points allow
SAME_M, SAME_RAD = 0.005, 0.01


def boxes(scene: Path) -> list:
    """[[name, x, y, half_x, half_y, yaw]] of everything that stands in the room, its walls too; the floor is not listed."""
    out = []
    for i, g in enumerate(ET.parse(scene).getroot().find("worldbody").iter("geom")):
        name, size = g.get("name") or f"thing{i}", [float(v) for v in (g.get("size") or "").split()]
        if name.startswith("floor") or g.get("type") not in ("box", "cylinder"):
            continue
        x, y = (float(v) for v in (g.get("pos") or "0 0 0").split()[:2])
        w, _, _, z = (float(v) for v in (g.get("quat") or "1 0 0 0").split())
        out.append([name, round(x, 4), round(y, 4), round(size[0], 4), round(size[1] if g.get("type") == "box" else size[0], 4), round(math.remainder(2 * math.atan2(z, w), 2 * math.pi), 4)])
    return out


def same_place(a: list, b: list) -> bool:
    """The same things in the same places: two drives of one room in one frame."""
    if [q[0] for q in a] != [q[0] for q in b]:
        return False
    return all(math.dist(p[1:3], q[1:3]) <= SAME_M and math.dist(p[3:5], q[3:5]) <= SAME_M and abs(math.remainder(p[5] - q[5], math.pi)) <= SAME_RAD for p, q in zip(a, b))


def _far(p, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def thin(points: list, keep_m: float) -> list:
    """The points a line through needs to stay within `keep_m` of all of them (Douglas and Peucker's)."""
    keep, todo = {0, len(points) - 1}, [(0, len(points) - 1)]
    while todo:
        i, j = todo.pop()
        far = max(range(i + 1, j), key=lambda k: _far(points[k], points[i], points[j]), default=None)
        if far is not None and _far(points[far], points[i], points[j]) > keep_m:
            keep.add(far)
            todo += [(i, far), (far, j)]
    return [points[k] for k in sorted(keep)]


def driven(truth: Path) -> list | None:
    """[[x, y], ...], 2 to POINTS_MAX points in metres, or None when the drive kept no true positions."""
    if not truth.is_file():
        return None
    points = [json.loads(line)["pose"][:2] for line in truth.read_text().splitlines() if line.strip()]
    if len(points) < 2:
        return None
    keep = KEEP_M
    while len(got := thin(points, keep)) > POINTS_MAX:
        keep *= 1.25
    return [[round(x, 3), round(y, 3)] for x, y in got]
