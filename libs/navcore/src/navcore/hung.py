"""Where the obstacle points a robot remembers lie when the map it draws itself is put right (`own_map@1`, RFC-0069 step 4): each hangs on the place the map is drawn from that was nearest it, and goes
where that place goes, as what it knows of the floor does (navcore.ground). Moving all of them by every correction of the robot's own place added the corrections up; left where they were put, they stood
beside the walls of a map that had moved: in seven recorded drives 5 to 31 in 100 ended over 6 cm from anything real, against 4 to 23 hung on the map (2027-01-01)."""

import math

from navcore.frames import compose, inverse
from navcore.ground import _apart


class Hung:
    def __init__(self):
        self._lie: dict = {}        # a stand's time -> where it lay when the points were last laid
        self._on: dict = {}         # point -> (its stand, where it is from there)
        self._last: list | None = None

    def begin_again(self) -> None:
        """The map was begun again: no place of the old one is on it."""
        self._lie, self._on, self._last = {}, {}, None

    def lie(self, points: list, stands: list) -> dict:
        """The points that lie elsewhere now that the map's places lie at `stands`, [[t_ns, x, y, yaw], ...]: {where it was: where it is}."""
        if stands == self._last:
            return {}
        self._last = stands
        now = {t: (x, y, a) for t, x, y, a in stands}
        both = [t for t in self._lie if t in now]
        moved = {t for t in both if _apart(now[t], self._lie[t])}
        goes, on = {}, {}
        for p in points if both else ():
            t, q = self._on.get(p, (None, None))
            if t not in now:                # new since, or its place was dropped from the map: the nearest that is on both
                t = min(both, key=lambda k: math.dist(self._lie[k][:2], p[:2]))
                q = compose(inverse(self._lie[t]), (*p[:2], 0.0))[:2]
            at = p
            if t in moved:
                at = (*compose(now[t], (*q, 0.0))[:2], *p[2:])
                goes[p] = at
            on[at] = (t, q)
        self._on = on
        self._lie = {t: p if t in moved or t not in self._lie else self._lie[t] for t, p in now.items()}
        return goes
