"""Where to stand next to see more of an unknown home, on a map that still grows (RFC-0069 section 7, step 4 part 3).

Pure: next_view(map, pose, body, sensor, views taken, places that failed) -> the next stand, or `done` with the reason, and what is left.
Plain values in (cells, resolution, origin), no slam type, no socket, no clock, no truth, no randomness. The map is the line's: rows from
the lowest y, one character a cell: `#` wall, `.` free, `?` not seen. A cell outside the map is not seen either, so a map that grows
has frontiers at its edge.

A stand is a free cell the robot can drive to through cells it fits in (`body_m`), with the clear space to turn (`room_m`) round it. It shows
the sensor's field from a heading chosen for it: each ray goes out from the stand through free cells and, as the robot cannot know better,
through cells not seen, to the first wall, and the area of not-seen floor it passes between `near_m` and `far_m` is what the stand expects
to show. The best stand is the one that shows most for the way to it (viewpoints.WAY_M)."""

import heapq
import math
from dataclasses import dataclass

from navcore.explore import MIN_CLUSTER_M, frontiers
from navcore.viewpoints import STANDS_M, WAY_M

# A stand must expect this much floor not seen yet, a body's length either way: less is a hole the sensor left in a room seen, or the
# shadow of a box, and chasing those is how a tour never ends (the lab's explorer made a new frontier of every noise cell).
LEAST_NEW_M2 = 0.25
MIN_RUN_M = MIN_CLUSTER_M   # as the lab's frontier stretches: 0.20 m of floor not seen along a ray, or it is noise
RAY_GAP_M = 0.3            # rays are this far apart at the sensor's far reach: finer than a doorway the robot fits through at 4 m, and 12 m of lidar stays cheap
STRIKE_M = STANDS_M / 2    # a place that failed takes out the stands this close and no more: 0.4 m discs took out every frontier of a run (explore.AVOID_M)
LOOKED_M = STANDS_M / 2    # a view taken this close to a stand is a view from that stand
MIN_ARC = 24               # at least this many rays all round, whatever the reach


@dataclass(frozen=True)
class Left:
    at: tuple            # (x, y) in the map's metres: the middle of a stretch of floor seen beside floor not seen
    size_m: float
    why: str


@dataclass(frozen=True)
class Next:
    kind: str            # "go": stand at `pose` (x, y, yaw) and look; "look": look from where it is; "done"
    pose: tuple | None
    why: str             # one plain sentence
    expects_m2: float    # the floor not seen yet the stand is expected to show
    path_m: float        # the way to it over the map
    reason: str | None   # for "done": "nothing left to see" or "what is left cannot be reached" (or, when the robot never saw where it stands, that)
    left: tuple          # of Left: on "done", each stretch left and why; otherwise the stretches not yet looked at


NOTHING_LEFT = "nothing left to see"
CANNOT_REACH = "what is left cannot be reached"
NEVER_SEEN = "where it stands was never seen"


class _Map:
    def __init__(self, cells, width, height, res_m, origin):
        if res_m <= 0 or width <= 0 or height <= 0 or len(cells) != width * height:
            raise ValueError(f"the map is {len(cells)} cells for {width}x{height} at {res_m} m")
        self.cells, self.w, self.h, self.res, self.origin = cells, width, height, res_m, (float(origin[0]), float(origin[1]))

    def cell(self, x, y):
        return math.floor((x - self.origin[0]) / self.res + 1e-9), math.floor((y - self.origin[1]) / self.res + 1e-9)

    def centre(self, c):
        return self.origin[0] + (c[0] + 0.5) * self.res, self.origin[1] + (c[1] + 0.5) * self.res

    def at(self, i, j):
        return self.cells[j * self.w + i] if 0 <= i < self.w and 0 <= j < self.h else "?"

    def near_walls(self, r_m: float) -> set:
        """The cells whose centre is nearer than r_m to a wall cell's edge: where a disc of r_m would touch a wall."""
        return self._near(r_m, lambda k: self.cells[k] == "#", False)

    def near_dark(self, r_m: float) -> set:
        """The cells nearer than r_m to a cell that is not known free, or to the map's edge: a turn there might meet a wall not seen yet."""
        return self._near(r_m, lambda k: self.cells[k] != "." and self._by_free(k), True)

    def round_about(self, places) -> set:
        """The cells nearer than its ring to each (x, y, ring_m), and the one it lies in."""
        out = set()
        for x, y, ring in places:
            at, reach = self.cell(x, y), math.ceil(ring / self.res) + 1
            out.add(at)
            out.update(c for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1) if math.dist(self.centre(c := (at[0] + dx, at[1] + dy)), (x, y)) < ring)
        return out

    def _by_free(self, k) -> bool:
        x, y = k % self.w, k // self.w
        return any(self.at(x + dx, y + dy) == "." for dx in (-1, 0, 1) for dy in (-1, 0, 1))

    def _near(self, r_m, is_source, edge) -> set:
        reach = math.ceil(r_m / self.res) + 1
        rings = [(dx, dy) for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1) if math.hypot(dx, dy) * self.res - self.res / 2 < r_m]
        out = set()
        for k in range(len(self.cells)):
            if is_source(k):
                x, y = k % self.w, k // self.w
                out.update((x + dx, y + dy) for dx, dy in rings)
        if edge:
            near = math.ceil(r_m / self.res + 0.5)
            out.update((i, j) for j in range(self.h) for i in range(self.w) if min(i + 1, self.w - i, j + 1, self.h - j) <= near
                       and min(i + 1, self.w - i, j + 1, self.h - j) * self.res - self.res / 2 < r_m)
        return out

    def ways(self, start, passable) -> dict:
        """How far (m) along the cells passable(c) from `start`, 8 ways, never cutting a corner."""
        far, queue, step = {start: 0.0}, [(0.0, start)], self.res
        while queue:
            d, c = heapq.heappop(queue)
            if d > far[c]:
                continue
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    n = (c[0] + dx, c[1] + dy)
                    if (dx or dy) and passable(n) and (not (dx and dy) or (passable((c[0] + dx, c[1])) and passable((c[0], c[1] + dy)))):
                        nd = d + step * (math.sqrt(2) if dx and dy else 1)
                        if nd < far.get(n, math.inf):
                            far[n] = nd
                            heapq.heappush(queue, (nd, n))
        return far

    def sweep(self, at, bins, near_m, far_m, looked=frozenset(), shut=frozenset()) -> list:
        """The not-seen floor (m2) each of `bins` rays all round shows from `at`: out through free and not-seen cells to the first wall,
        the not-seen cells from near_m out counted by the area they stand for."""
        step, out, dth = self.res, [], math.tau / bins
        for k in range(bins):
            ux, uy = math.cos(k * dth), math.sin(k * dth)
            area = run = run_area = 0.0
            r = step
            while r <= far_m:
                c = self.at(math.floor((at[0] + r * ux - self.origin[0]) / self.res), math.floor((at[1] + r * uy - self.origin[1]) / self.res))
                if c == "?" and (math.floor((at[0] + r * ux - self.origin[0]) / self.res), math.floor((at[1] + r * uy - self.origin[1]) / self.res)) in shut:
                    # a gap in a wall narrower than the body is not a way on: the floor behind it is not floor to go and see (else one wall cell never
                    # seen lets the rays out into the whole void outside the home)
                    area += run_area if run >= MIN_RUN_M else 0.0
                    break
                if c == "?":
                    run += step
                    run_area += r * dth * step if r >= near_m and (math.floor((at[0] + r * ux - self.origin[0]) / self.res), math.floor((at[1] + r * uy - self.origin[1]) / self.res)) not in looked else 0.0
                else:
                    # a stretch of the ray shorter than MIN_RUN_M in the dark is a hole in the picture, not floor to go and see
                    area += run_area if run >= MIN_RUN_M else 0.0
                    run = run_area = 0.0
                    if c == "#":
                        break
                r += step
            else:
                area += run_area if run >= MIN_RUN_M else 0.0
            out.append(area)
        return out


def _looked(m: _Map, views, fov, near_m, far_m) -> set:
    """The cells not seen that a view already taken would have shown (in its field, in its reach, no wall between) and did not: the sensor cannot
    see them, and standing somewhere else to look at them again is the tour that never ends."""
    out, span = set(), min(fov, math.tau)
    n = math.ceil(span * far_m / m.res)
    for x, y, yaw in views:
        for k in range(n):
            a = yaw - span / 2 + span * (k + 0.5) / n
            ux, uy, r = math.cos(a), math.sin(a), m.res
            while r <= far_m:
                c = (math.floor((x + r * ux - m.origin[0]) / m.res), math.floor((y + r * uy - m.origin[1]) / m.res))
                ch = m.at(*c)
                if ch == "#":
                    break
                if ch == "?" and r >= near_m:
                    out.add(c)
                r += m.res
    return out


def _bins(far_m: float) -> int:
    return max(MIN_ARC, math.ceil(math.tau * far_m / RAY_GAP_M))


def _best_window(gains: list, width: int, may=lambda k: True) -> tuple:
    """(the sum, the middle ray) of the `width` rays in a row, all round, that show most; only middle rays that `may` be faced."""
    n = len(gains)
    if width >= n:
        return (sum(gains), 0) if may(0) else (0.0, 0)
    run = sum(gains[:width])
    best = (run, width // 2) if may(width // 2) else (0.0, 0)
    for k in range(1, n):
        run += gains[(k + width - 1) % n] - gains[k - 1]
        if run > best[0] + 1e-12 and may((k + width // 2) % n):
            best = (run, (k + width // 2) % n)
    return best


def _sees(m: _Map, a, b, near_m, far_m) -> bool:
    """b is in reach of a sensor at a and no wall lies between (floor not seen is taken as open, as the rays are)."""
    d = math.dist(a, b)
    if d < near_m or d > far_m:
        return False
    n = math.ceil(d / m.res)
    return all(m.at(*m.cell(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n)) != "#" for k in range(1, n))


def next_view(cells, width: int, height: int, res_m: float, origin: tuple, pose: tuple, *, body_m: float, room_m: float, fov: float,
              near_m: float, far_m: float, views: tuple = (), failed: tuple = (), closed: tuple = ()) -> Next:
    """The next stand on the map, or `done`.

    cells, width, height, res_m, origin: the map now (origin: the map metres of the low corner of cell (0, 0)). pose: (x, y, yaw) of the robot.
    body_m: its body's radius; room_m: the radius of clear space it needs to turn (the larger of the two is used for a stand). fov: the
    sensor's field of view (radians; tau for a lidar); near_m, far_m: how near and how far it sees. views: the (x, y, yaw) of each view
    already taken. failed: (x, y, reason) of each place tried and failed, (x, y, reason, yaw) of each look that could not be made there. closed: (x, y, ring_m) of each
    place the planner keeps the robot off though the map shows it clear (no floor there, or floor nobody saw), and how far off: a stand it could not drive to is not chosen. All of them come from the robot's profile or the caller; the
    method's own settings are the constants above."""
    m = _Map(cells, width, height, res_m, origin)
    taken, struck = [tuple(v) for v in views], [tuple(f) for f in failed]
    here = m.cell(*pose[:2])
    if m.at(*here) != ".":
        if any(math.dist(v[:2], pose[:2]) < LOOKED_M for v in taken):
            return Next("done", None, "it looked from where it stands and the map still does not show the ground there", 0.0, 0.0, NEVER_SEEN, ())
        return Next("look", tuple(pose), "the map does not show where it stands yet, so it looks before it goes anywhere", 0.0, 0.0, None, ())

    hit_body, hit_room, off = m.near_walls(body_m), m.near_dark(max(body_m, room_m)), m.round_about(closed)

    def free(c):
        return m.at(*c) == "."

    def passable(c):
        return free(c) and c not in hit_body and c not in off

    def standable(c):
        return free(c) and c not in hit_room and c not in off

    ways = m.ways(here, passable)
    every = _lattice(m, {c: 0.0 for c in (divmod(k, m.w)[::-1] for k, ch in enumerate(m.cells) if ch == ".") if standable(c)})
    stands = _lattice(m, {c: d for c, d in ways.items() if standable(c)})
    if standable(here):
        stands[here] = 0.0
    live = {c: d for c, d in stands.items() if not any(math.dist(m.centre(c), f[:2]) < STRIKE_M for f in struck if len(f) == 3)}

    bins = _bins(far_m)
    window = max(1, round(min(fov, math.tau) / math.tau * bins))
    memo, looked = {}, _looked(m, taken, fov, near_m, far_m)

    def gain_of(c):
        """(m2 not seen that a look from cell c is expected to show, the ray at the middle of its best field)."""
        if c not in memo:
            memo[c] = _best_window(m.sweep(m.centre(c), bins, near_m, far_m, looked, hit_body), window)
        return memo[c]

    def open_gain(c):
        """`gain_of`, less the looks that could not be made from there."""
        shut = [f[3] for f in struck if len(f) > 3 and math.dist(m.centre(c), f[:2]) < STRIKE_M]
        if not shut:
            return gain_of(c)
        barred.add(c)
        return _best_window(m.sweep(m.centre(c), bins, near_m, far_m, looked, hit_body), window,
                            lambda k: all(abs(math.remainder(k * math.tau / bins - y, math.tau)) > min(fov, math.tau) / 2 for y in shut))

    best, barred = None, set()
    for c, d in live.items():
        total, mid = open_gain(c)
        if total >= LEAST_NEW_M2:
            score = (total / (WAY_M + d), -d, c)
            if best is None or score > best[0]:
                best = (score, c, total, mid, d)
    if best:
        _, c, total, mid, d = best
        at, yaw = m.centre(c), math.remainder(mid * math.tau / bins, math.tau)
        where = "where it stands" if c == here else f"{d:.1f} m on"
        return Next("go", (at[0], at[1], yaw), f"it stands {where} to look at floor it has not seen: about {total:.1f} m2 of it", total, d, None,
                    _left(m, None))
    elsewhere = {
        "struck": [c for c in stands if c not in live or c in barred],
        "roomless": list(_lattice(m, {c: 0.0 for c in ways if passable(c) and not standable(c)})),
        "unreachable": [c for c in every if c not in ways],
    }
    return _done(m, elsewhere, gain_of, struck, near_m, far_m)


def _clusters(m: _Map) -> list:
    return frontiers({"res_m": m.res, "origin": m.origin, "width": m.w, "height": m.h, "cells": m.cells}, wall_m=0.0)


def _left(m: _Map, why) -> tuple:
    out = []
    for cl in _clusters(m):
        mid = _middle(cl)
        out.append(Left((round(mid[0], 3), round(mid[1], 3)), round(len(cl) * m.res, 3), why or "not looked at yet"))
    return tuple(out)


def _middle(cl):
    cx, cy = sum(p[0] for p in cl) / len(cl), sum(p[1] for p in cl) / len(cl)
    return min(cl, key=lambda p: math.dist(p, (cx, cy)))


def _beside(m: _Map, p) -> list:
    i, j = m.cell(*p)
    return [m.centre((i + dx, j + dy)) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)) if m.at(i + dx, j + dy) == "?"]


def _lattice(m: _Map, cells: dict) -> dict:
    """One stand to each STANDS_M of the world (not of the map's rows, which move as the map grows): the cell nearest its lattice point."""
    best = {}
    for c, d in cells.items():
        x, y = m.centre(c)
        key = (round(x / STANDS_M), round(y / STANDS_M))
        off = math.dist((x, y), (key[0] * STANDS_M, key[1] * STANDS_M))
        if key not in best or off < best[key][2]:
            best[key] = (c, d, off)
    return {c: d for c, d, _ in best.values()}


def _done(m, elsewhere, gain_of, struck, near_m, far_m) -> Next:
    """No stand it can use is worth a look. Say what is left and why. The end is `what is left cannot be reached` when a place that would be worth
    a look exists but the robot cannot use it (struck out, no room to turn there, or beyond what it can drive), `nothing left to see` when no
    place at all shows more than noise."""
    left, cannot = [], False
    for cl in _clusters(m):
        mid = _middle(cl)
        # what is left to see is the floor not seen beside the stretch, not the stretch (which stands in its own sight)
        unseen = sorted({n for p in cl for n in _beside(m, p)})
        unseen = unseen[::max(1, len(unseen) // 8)]
        why = "too little to see to be worth a look"
        for kind in ("struck", "roomless", "unreachable"):
            worth = [c for c in elsewhere[kind] if any(_sees(m, m.centre(c), u, near_m, far_m) for u in unseen) and gain_of(c)[0] >= LEAST_NEW_M2]
            if worth:
                cannot = True
                why = {"struck": "tried and failed: " + "; ".join(sorted({f[2] for f in struck if any(math.dist(m.centre(c), f[:2]) < STRIKE_M for c in worth)})),
                       "roomless": "no place with room to turn shows it",
                       "unreachable": "it can be seen only from places the robot cannot get to"}[kind]
                break
        left.append(Left((round(mid[0], 3), round(mid[1], 3)), round(len(cl) * m.res, 3), why))
    reason = CANNOT_REACH if cannot else NOTHING_LEFT
    return Next("done", None, "what is left is out of the robot's reach" if cannot else "nothing left is worth a look", 0.0, 0.0, reason, tuple(left))
