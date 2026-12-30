"""Dead reckoning corrected against the map the robot knows (`map_fix@1`): the wheels and the gyro carry the belief from tick to tick, and each view of distances (navcore.scanmatch) puts it back on the
map's walls. The views come from whatever the robot has that measures distance over a field: a depth camera's slice, a small depth sensor's columns, a lidar's turn. With no map or no view it is
`dead_reckoning@1`.

    know(grid)              the prior map's grid dict, in the site's frame; None: no map, no fix
    sight(t_ns, points)     one view, in the robot's frame (x forward, y left), at its own instant; any thread
    fix(record)             the newest view matched and weighed against the belief; the navigator's thread
    sure_at(t_ns)           how sure a pose of that instant is, mapped with the belief of now

A view is left out, and said so in the run, when it has too few points, when the robot turned fast while it was taken (its instant and the odometry's differ by more than the turn allows), when no
odometry is held for its instant, or when no placing near the belief puts it on the walls (`off_the_map`).

The numbers are the method's and no robot's. The belief's growth between views is set above what the simulated drives of 2026-12-29 showed, so a view outweighs it.
"""

import math
import threading

from navcore import scanmatch
from navcore.frames import compose, inverse

from .dead_reckoning import FIX, DeadReckoning

MIN_POINTS = 5              # a small depth sensor has eight columns
MAX_POINTS = 60
MAX_TURN_RAD_S = 0.35
OFF_THE_MAP_M2 = 0.006      # the best placing's mean squared distance above this: the view is of things the map does not have
START_COV = (0.02 ** 2, 0.02 ** 2, 0.02 ** 2)
PER_M, PER_RAD, YAW_PER_RAD, YAW_PER_S = 7.5e-4, 1.44e-4, 1e-4, 1e-6        # variance gained per metre driven, per radian turned, and the heading's
# what the reckoning above leaves out, for a reader of `sure_at` only: the corrected position lay a steady 0.035 m behind the truth and the rest spread 1.4 times wider than reckoned (1296 views of
# 28 simulated searches, 2026-12-30)
UNRECKONED_SD, SPREAD = 0.04, 1.4
MAX_COV = (0.2 ** 2, 0.2 ** 2, 0.1 ** 2)


class MapFix(DeadReckoning):
    name = "map_fix"
    version = 1
    ident = "map_fix@1"

    def __init__(self, profile=None, fix=FIX):
        super().__init__(profile, fix)
        self.walls = None
        self.cov = _diag(START_COV)
        self._view = None
        self._lock = threading.Lock()
        self._from = None            # (t_ns, odometry) of the last view weighed, where the belief's growth is counted from
        self.counts = {"taken": 0}

    def know(self, grid: dict | None) -> None:
        cells = None if grid is None else grid["cells"]
        self.walls = None if grid is None else scanmatch.Walls(grid["width"], grid["height"], grid["res_m"], grid["origin"],
                                                              lambda x, y, w=grid["width"]: cells[y * w + x] == "#")

    def sight(self, t_ns: int, points: list) -> None:
        with self._lock:
            self._view = (t_ns, points)

    def place(self, pose: tuple) -> tuple:
        with self._lock:
            self._view = None
        self.cov, self._from = _diag(START_COV), None
        return super().place(pose)

    def fix(self, record, frames_on: bool = True, fault=None, t0: float = 0.0) -> bool:
        if self.belief.map_from_odom is None:
            return super().fix(record, frames_on, fault, t0)
        with self._lock:
            view, self._view = self._view, None
        if self.walls is None or view is None:
            return False
        t_ns, points = view
        odom, turning = self._odom_at(t_ns)
        why = ("no_odometry" if odom is None else "turning" if turning > MAX_TURN_RAD_S else "few_points" if len(points) < MIN_POINTS else None)
        if why is None:
            before = self.belief.to_map(odom)
            cov = self._grown(t_ns, odom)
            fit = scanmatch.match(self.walls, points[::max(1, math.ceil(len(points) / MAX_POINTS))], before)
            if fit.cost > OFF_THE_MAP_M2:
                why = "off_the_map"
        if why is not None:
            self.counts[why] = self.counts.get(why, 0) + 1
            return False
        after, sure = scanmatch.fuse(before, cov, fit)
        with self._lock:            # how sure and the place change together: another thread's `sure_at` waits for both
            self.cov, self._from = sure, (t_ns, odom)
            self.frame = compose(after, inverse(odom))
            self.belief.on_fix(t_ns, after)
        self.counts["taken"] += 1
        record(event="map_fix", t_view_ns=t_ns, points=len(points), before=[round(v, 4) for v in before], after=[round(v, 4) for v in after],
               cost_m2=round(fit.cost, 5), sure_m=[round(math.sqrt(self.cov[0][0]), 4), round(math.sqrt(self.cov[1][1]), 4)], counts=dict(self.counts))
        return True

    def sure_at(self, t_ns: int) -> dict | None:
        """How sure the pose of that instant is when the odometry of then is mapped with the belief of now (how an answer about a picture is placed): `m` along the less sure axis, one
        standard deviation with what the reckoning leaves out added, `rad` by the reckoning alone (not checked against a truth), and `view_s`, the seconds between that instant and the last view taken. It grows with the driving between the two, whichever came
        first. None: no view taken since the robot was placed, or no odometry held for that instant."""
        with self._lock:
            odom = self._odom_at(t_ns)[0]
            if self._from is None or odom is None:
                return None
            cov, view_ns = self._grown(t_ns, odom), self._from[0]
        return {"m": round(math.hypot(UNRECKONED_SD, SPREAD * math.sqrt(max(cov[0][0], cov[1][1]))), 4), "rad": round(math.sqrt(cov[2][2]), 4), "view_s": round((t_ns - view_ns) / 1e9, 3)}

    def _odom_at(self, t_ns: int) -> tuple:
        """(the odometry at the view's instant, read between its two samples; how fast the robot was turning), (None, 0) when none is held."""
        held = list(self.belief._odom)
        for (t0, a), (t1, b) in zip(reversed(held[:-1]), reversed(held[1:])):
            if t0 <= t_ns <= t1 and t1 > t0:
                k, turn = (t_ns - t0) / (t1 - t0), math.remainder(b[2] - a[2], math.tau)
                return (a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1]), a[2] + k * turn), abs(turn) / ((t1 - t0) / 1e9)
        return None, 0.0

    def _grown(self, t_ns: int, odom: tuple) -> list:
        """The belief's covariance at an instant: what the last view left, and what the path between the two has added."""
        if self._from is None:
            return self.cov
        t0, a = self._from
        path = [p for t, p in self.belief._odom if min(t0, t_ns) < t < max(t0, t_ns)]
        path = path + [odom] if t_ns >= t0 else path[::-1] + [odom]
        m = turned = 0.0
        for p in path:
            m, turned, a = m + math.dist(a[:2], p[:2]), turned + abs(math.remainder(p[2] - a[2], math.tau)), p
        add = (PER_M * m + PER_RAD * turned,) * 2 + (YAW_PER_RAD * turned + YAW_PER_S * abs(t_ns - t0) / 1e9,)
        return [[self.cov[i][j] if i != j else min(MAX_COV[i], self.cov[i][i] + add[i]) for j in range(3)] for i in range(3)]


def _diag(v: tuple) -> list:
    return [[v[i] if i == j else 0.0 for j in range(3)] for i in range(3)]
