"""What a view of distances says about the obstacles remembered near the robot, for a robot that draws its own map (`own_map@1`, RFC-0069 step 4). A new wall takes a second or two to be on that map and
a thing lower than the map's band never is, so the navigator's own memory (`Navigator.blocked`) holds what the camera saw until it is looked at again.

A remembered point has no age. It goes only when it is looked at again and is not there: `LOOKS` views in a row whose rays pass through its place and end well beyond it. A thing behind the robot, too
near to be seen or beside the picture stays, however long ago it was seen; and a thing still in sight is never forgotten for being old. A chair that was taken away goes this way too.

A thing seen by the band above and one too low for it are asked of different rays: a ray at a table's height that passes over a toy says nothing about the toy."""

import math

LOOKS = 3
BEYOND_M = 0.15             # a ray that ends this much behind a place passed through it: more than a view's noise and the belief's error within a few seconds
SIDE_M = 0.05               # the rays on both sides of a place must pass too: one ray beside a thin leg is no answer about the leg
GAP_M = 0.035               # rays farther apart than this at a place leave a hole a leg fits in: a thing too near for the camera gives no return, and that is not a look at it
KEEP_M = 0.03               # two sightings nearer than this are one point (the navigator's spacing)


class Near:
    def __init__(self, reach_m: float):
        self.reach_m = reach_m
        self._kept: list = []       # [point on the map, low, looks in a row that did not find it]

    def move(self, mv) -> None:
        """The belief's frame moved: what is remembered moves with it."""
        self._kept = [[mv(p), low, n] for p, low, n in self._kept]

    def points(self) -> list:
        return [p for p, _, _ in self._kept]

    def keep(self, points: list) -> None:
        """Only these are remembered from here on: what the navigator clears must be new again when it is next seen."""
        held = set(points)
        self._kept = [e for e in self._kept if e[0] in held]

    def take(self, pose: tuple, points: list, free: list, low: list, low_clear: list, origin: tuple = (0.0, 0.0)) -> tuple:
        """One view, all in the robot's frame, taken at `pose`: (new points, forgotten points), on the map. `points` and `free` are the band's returns and the ends of its rays that met nothing;
        `origin` is where the rays start: from the robot's middle a ray to a far wall would seem to pass beside what it really passed through."""
        c, s = math.cos(pose[2]), math.sin(pose[2])
        band = _Rays(points, free, origin)
        floor = _Rays(low, low_clear, origin)
        gone, kept = [], []
        for p, is_low, n in self._kept:
            dx, dy = p[0] - pose[0], p[1] - pose[1]
            rays = floor if is_low else band
            seen = rays.passes((c * dx + s * dy, c * dy - s * dx))
            n = n if seen is None else n + 1 if seen else 0
            if n >= LOOKS:
                gone.append(p)
            else:
                kept.append([p, is_low, n])
        new = []
        held = {(is_low, round(p[0] / KEEP_M), round(p[1] / KEEP_M)): i for i, (p, is_low, _) in enumerate(kept)}
        for is_low, side in ((False, points), (True, low)):
            for x, y in side:
                if math.hypot(x, y) > self.reach_m:
                    continue
                q = (pose[0] + c * x - s * y, pose[1] + s * x + c * y)
                key = (is_low, round(q[0] / KEEP_M), round(q[1] / KEEP_M))
                if key in held:
                    kept[held[key]][2] = 0
                    continue
                held[key] = len(kept)
                kept.append([q, is_low, 0])
                new.append(q)
        self._kept = kept
        return new, gone


class _Rays:
    """A view as rays from the sensor, by bearing: where each ended."""

    def __init__(self, hits: list, ends: list, origin: tuple):
        self.origin = origin
        self.rays = [(math.atan2(y - origin[1], x - origin[0]), math.hypot(x - origin[0], y - origin[1])) for x, y in [*hits, *ends]]

    def passes(self, at: tuple) -> bool | None:
        """Whether the rays round a place end beyond it. None: there is a hole between the rays, or one ended before it, so nothing is known of it; False: a ray ended at it."""
        at = (at[0] - self.origin[0], at[1] - self.origin[1])
        d, b = math.hypot(*at), math.atan2(at[1], at[0])
        if d < SIDE_M or not self.rays:
            return None
        side = math.atan2(SIDE_M, d)
        near = sorted((a - b, r) for a, r in self.rays if abs(a - b) <= side)
        edges = [-side, *(a for a, _ in near), side]
        if any((q - p) * d > GAP_M for p, q in zip(edges, edges[1:])):
            return None
        if any(abs(r - d) < BEYOND_M for _, r in near):
            return False
        return True if all(r >= d + BEYOND_M for _, r in near) else None
