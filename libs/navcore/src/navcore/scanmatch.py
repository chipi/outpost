"""Where a robot stands on a map it knows, from one planar view of distances: the match of the view's points against the map's walls. It takes points, not a sensor, so a depth camera's row, a small
depth sensor's columns and a lidar's turn are the same to it.

    walls = Walls(width, height, res_m, origin, occupied)     occupied(ix, iy) -> bool
    fit = match(walls, points, guess)                         points in the robot's frame (x forward, y left), guess (x, y, yaw) on the map
    fit.pose, fit.cov, fit.cost                               the mean over the window searched, its covariance (3 x 3), the best placing's mean squared distance

The covariance is the answer's certainty: a view of one flat wall fixes the distance to it and the heading, and says nothing of the place along it, so that direction's spread is as wide as the
window and `fuse` leaves the belief alone there.
"""

import math
from collections import namedtuple

Fit = namedtuple("Fit", "pose cov cost")

FAR_M = 0.12            # a point farther than this from any wall counts as this far: something the map does not have pulls no harder
WINDOW_M, WINDOW_RAD = 0.20, 0.07        # searched each side of the guess
COARSE_M, COARSE_RAD = 0.04, 0.0233
SIGMA_M = 0.03          # a point's spread about its wall: the map's cell and the sensor's noise
INDEPENDENT = 12        # how many of a view's points count as separate measurements: neighbours see the same wall
FLOOR = (0.005 ** 2, 0.005 ** 2, 0.003 ** 2)


class Walls:
    """The signed distance to the nearest wall face at every cell's centre (negative inside), read between cells."""

    def __init__(self, width: int, height: int, res_m: float, origin: tuple, occupied):
        self.w, self.h, self.res, self.origin = width, height, res_m, (float(origin[0]), float(origin[1]))
        occ = [[bool(occupied(x, y)) for x in range(width)] for y in range(height)]
        reach = int(math.ceil(FAR_M / res_m)) + 1
        near = sorted((math.hypot(i, j), i, j) for i in range(-reach, reach + 1) for j in range(-reach, reach + 1) if i or j)
        self.d = [[self._signed(occ, x, y, near) for x in range(width)] for y in range(height)]

    def _signed(self, occ, x, y, near) -> float:
        here = occ[y][x]
        for n, i, j in near:
            u, v = x + i, y + j
            if 0 <= u < self.w and 0 <= v < self.h and occ[v][u] != here:
                d = min(FAR_M, (n - 0.5) * self.res)
                return -d if here else d
        return -FAR_M if here else FAR_M

    def at(self, x: float, y: float) -> float:
        u, v = (x - self.origin[0]) / self.res - 0.5, (y - self.origin[1]) / self.res - 0.5
        if not (0 <= u < self.w - 1 and 0 <= v < self.h - 1):
            return FAR_M
        i, j = int(u), int(v)
        a, b, low, high = u - i, v - j, self.d[j], self.d[j + 1]
        return (low[i] * (1 - a) + low[i + 1] * a) * (1 - b) + (high[i] * (1 - a) + high[i + 1] * a) * b


def match(walls: Walls, points: list, guess: tuple) -> Fit:
    n, k = round(WINDOW_M / COARSE_M), round(WINDOW_RAD / COARSE_RAD)
    placed, count = [], len(points)
    for q in range(-k, k + 1):
        da = q * COARSE_RAD
        c, s = math.cos(guess[2] + da), math.sin(guess[2] + da)
        turned = [(guess[0] + c * u - s * v, guess[1] + s * u + c * v) for u, v in points]
        for i in range(-n, n + 1):
            dx = i * COARSE_M
            for j in range(-n, n + 1):
                dy = j * COARSE_M
                placed.append((sum(walls.at(x + dx, y + dy) ** 2 for x, y in turned) / count, (dx, dy, da)))
    best = min(p[0] for p in placed)
    weights = [math.exp(-(cost - best) * INDEPENDENT / (2 * SIGMA_M ** 2)) for cost, _ in placed]
    total = sum(weights)
    mean = [sum(w * d[a] for w, (_, d) in zip(weights, placed)) / total for a in range(3)]
    cov = [[sum(w * (d[a] - mean[a]) * (d[b] - mean[b]) for w, (_, d) in zip(weights, placed)) / total + (FLOOR[a] if a == b else 0.0)
            for b in range(3)] for a in range(3)]
    return Fit((guess[0] + mean[0], guess[1] + mean[1], guess[2] + mean[2]), cov, best)


def fuse(pose: tuple, cov: list, fit: Fit) -> tuple:
    """(pose, cov) of the belief once the fit is weighed against it: each direction moves as far as the fit is surer of it than the belief is."""
    gain = _mul(cov, _inverse([[cov[a][b] + fit.cov[a][b] for b in range(3)] for a in range(3)]))
    off = (fit.pose[0] - pose[0], fit.pose[1] - pose[1], math.remainder(fit.pose[2] - pose[2], math.tau))
    moved = tuple(pose[a] + sum(gain[a][b] * off[b] for b in range(3)) for a in range(3))
    kept = [[(1.0 if a == b else 0.0) - gain[a][b] for b in range(3)] for a in range(3)]
    return (moved[0], moved[1], math.remainder(moved[2], math.tau)), _mul(kept, cov)


def _mul(p: list, q: list) -> list:
    return [[sum(p[a][k] * q[k][b] for k in range(3)) for b in range(3)] for a in range(3)]


def _inverse(m: list) -> list:
    (a, b, c), (d, e, f), (g, h, i) = m
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    return [[(e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det],
            [(f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det],
            [(d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det]]
