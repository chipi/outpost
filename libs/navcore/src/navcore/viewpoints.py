"""Where to stand to see the floor of a known map (RFC-0061 section 4): which floor has been looked at, and the place that shows the most of the rest for the way driven to it. Geometry on the wall
map alone: no model, no robot, no scene file. What stands lower than the map's walls is not in it, so floor behind a low box counts as seen."""

import math
from collections import deque

from navcore.grid import LETHAL_COST, clearance

FLOOR_M = 0.2           # the floor is counted in points this far apart
STANDS_M = 0.3          # places to stand are tried this far apart
LEAST_GAIN = 0.02       # a place that shows less than this share of the floor is not worth the drive
WAY_M = 1.0             # a look costs as much as driving this far
NEAR_M = 0.6            # a known place is looked at from no nearer than this
APART_M = 0.5           # two looks at one place are from places at least this far apart: two from one place would repeat one mistake
SIDE_M = 0.15           # ... and seen from this far to either side of where the robot stands as well: a line that grazes a door frame shows nothing once the belief is a little off
RAYS = 12               # a look's outline has this many steps across the camera's field


def outline(raw: dict, pose: tuple, half: float, range_m: float) -> list:
    """The floor one look from `pose` (x, y, yaw) covers, as [[x, y], ...]: the camera's field out to `range_m`, each ray ended at the first cell that is not known floor."""
    res, (ox, oy) = raw["res_m"], raw["origin"][:2]
    out = [[round(pose[0], 2), round(pose[1], 2)]]
    for k in range(RAYS + 1):
        a, d = pose[2] - half + 2 * half * k / RAYS, 0.0
        while d < range_m:
            n = min(d + res / 2, range_m)
            i, j = math.floor((pose[0] + n * math.cos(a) - ox) / res), math.floor((pose[1] + n * math.sin(a) - oy) / res)
            if not (0 <= i < raw["width"] and 0 <= j < raw["height"]) or raw["cells"][j * raw["width"] + i] != ".":
                break
            d = n
        out.append([round(pose[0] + d * math.cos(a), 2), round(pose[1] + d * math.sin(a), 2)])
    return out


class Viewpoints:
    def __init__(self, raw: dict, range_m: float, room_m: float, within=lambda p: True):
        """`raw`: the map's cells ("#" wall, "." floor); `range_m`: how far a look finds an object; `room_m`: the clearance the robot turns in; `within(point)`: the floor asked about."""
        self.res, self.origin, self.w, self.h, self.cells = raw["res_m"], raw["origin"], raw["width"], raw["height"], raw["cells"]
        self.range_m, self.room_m = range_m, room_m
        step = max(1, round(FLOOR_M / self.res))
        self.floor = {(x, y) for x in range(0, self.w, step) for y in range(0, self.h, step) if self.cells[y * self.w + x] == "." and within(self.centre((x, y)))}
        self.seen, self.useless, self._views = set(), set(), {}
        self.can = set()        # the floor some reachable place shows; what no place shows is not counted against the search. It only grows: a door found shut hides floor, it does not make it seen

    def centre(self, c: tuple) -> tuple:
        return self.origin[0] + (c[0] + 0.5) * self.res, self.origin[1] + (c[1] + 0.5) * self.res

    def clear(self, a: tuple, b: tuple) -> bool:
        """No wall, and nothing unknown, between two points of the map."""
        n = math.ceil(math.dist(a, b) / (self.res / 2)) + 1
        for k in range(1, n):
            x, y = (math.floor((p + (q - p) * k / n - o) / self.res) for p, q, o in zip(a, b, self.origin))
            if not (0 <= x < self.w and 0 <= y < self.h) or self.cells[y * self.w + x] != ".":
                return False
        return True

    def view(self, at: tuple) -> frozenset:
        """The floor a whole look round from `at` shows."""
        key = (round(at[0], 2), round(at[1], 2))
        if key not in self._views:
            self._views[key] = frozenset(c for c in self.floor if math.dist(self.centre(c), at) <= self.range_m and self.clear(at, self.centre(c)))
        return self._views[key]

    def sector(self, at: tuple, heading: float, half: float) -> set:
        """The floor not seen yet that one look from `at` along `heading` shows, `half` either side."""
        return {c for c in self.view(at) - self.seen if abs(math.remainder(math.atan2(self.centre(c)[1] - at[1], self.centre(c)[0] - at[0]) - heading, 2 * math.pi)) <= half}

    def ways(self, costs, at: tuple) -> dict:
        """How far (m, along the floor) every cell of the cost grid is that the robot can get to from `at`."""
        first = costs.cell(*at)
        far, queue = {first: 0.0}, deque([first])
        while queue:
            c = queue.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (c[0] + dx, c[1] + dy)
                if n not in far and costs.inside(*n) and costs.at(*n) < LETHAL_COST:
                    far[n] = far[c] + costs.res
                    queue.append(n)
        return far

    def next(self, costs, at: tuple) -> tuple | None:
        """((x, y), the share of the floor it adds) of the best place to look from next, or None when none is worth it."""
        step = max(1, round(STANDS_M / costs.res))
        ways = {c: d for c, d in self.ways(costs, at).items() if c[0] % step == 0 and c[1] % step == 0 and c not in self.useless}
        stands = {c: d for c, d in ways.items() if clearance(costs, costs.centre(*c), self.room_m) >= self.room_m}
        self.can = self.can.union(self.view(at), self.seen, *(self.view(costs.centre(*c)) for c in stands))
        gains = {c: len(self.view(costs.centre(*c)) - self.seen) for c in stands}
        worth = [c for c in stands if gains[c] >= max(1, LEAST_GAIN * len(self.can))]
        if not worth:
            return None
        best = max(worth, key=lambda c: (gains[c] / (WAY_M + stands[c]), c))
        return costs.centre(*best), gains[best] / len(self.can)

    def stand_for(self, costs, at: tuple, place: tuple, far_m: float, apart_from: tuple | None = None) -> tuple | None:
        """Where to stand to look at `place` from at most `far_m`: `at` itself when it will do, else the nearest by the way driven, the walls not in between; None when there is none.
        `apart_from`: a place looked from before, which the new one is not beside."""
        def shows(p: tuple) -> bool:
            d = math.dist(p, place)
            if not NEAR_M <= d <= far_m or apart_from is not None and math.dist(p, apart_from) < APART_M:
                return False
            sx, sy = SIDE_M * (place[1] - p[1]) / d, SIDE_M * (p[0] - place[0]) / d
            return all(self.clear((p[0] + k * sx, p[1] + k * sy), place) for k in (0, 1, -1))

        if shows(at):
            return at
        step = max(1, round(STANDS_M / costs.res))
        stands = sorted((d, c) for c, d in self.ways(costs, at).items() if c[0] % step == 0 and c[1] % step == 0)
        return next((costs.centre(*c) for _, c in stands if shows(costs.centre(*c)) and clearance(costs, costs.centre(*c), self.room_m) >= self.room_m), None)

    def drop(self, costs, at: tuple) -> None:
        """A place looked from, or one the robot could not get to: not tried again."""
        self.useless.add(costs.cell(*at))

    def share(self) -> float:
        """How much of the floor that can be looked at has been."""
        return len(self.seen & self.can) / len(self.can) if self.can else 0.0
