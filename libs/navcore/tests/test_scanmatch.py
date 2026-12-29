"""navcore.scanmatch: a view placed on the known map, with how sure it is in each direction."""

import math
import time
import unittest

from navcore import scanmatch as sm

RES, W, H = 0.05, 80, 60            # a room 4 by 3 m, its walls one cell thick


def room(ix, iy):
    return ix in (0, W - 1) or iy in (0, H - 1)


def view(pose, fov_deg, n, far=9.0, extra=None):
    x0, y0, x1, y1 = RES, RES, (W - 1) * RES, (H - 1) * RES
    out = []
    for i in range(n):
        b = math.radians(-fov_deg / 2 + fov_deg * i / n)
        c, s = math.cos(pose[2] + b), math.sin(pose[2] + b)
        r = min(((x1 if c > 0 else x0) - pose[0]) / c if abs(c) > 1e-9 else 99, ((y1 if s > 0 else y0) - pose[1]) / s if abs(s) > 1e-9 else 99)
        if extra and i in extra:
            r = extra[i]
        if r < far:
            out.append((r * math.cos(b), r * math.sin(b)))
    return out


class ScanMatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.walls = sm.Walls(W, H, RES, (0.0, 0.0), room)

    def off(self, a, b):
        return math.dist(a[:2], b[:2])

    def test_a_corner_view_finds_the_robot(self):
        true = (2.6, 1.9, 0.6)
        fit = sm.match(self.walls, view(true, 69, 40), (2.52, 1.96, 0.57))
        self.assertLess(self.off(fit.pose, true), 0.02)
        self.assertLess(abs(fit.pose[2] - true[2]), 0.02)

    def test_a_flat_wall_says_nothing_of_the_place_along_it(self):
        true, guess = (2.6, 1.5, 0.0), (2.5, 1.6, 0.0)
        points = [p for p in view(true, 40, 40)]
        fit = sm.match(self.walls, points, guess)
        self.assertGreater(math.sqrt(fit.cov[1][1]), 3 * math.sqrt(fit.cov[0][0]))
        pose, _ = sm.fuse(guess, [[0.05 ** 2, 0, 0], [0, 0.05 ** 2, 0], [0, 0, 0.02 ** 2]], fit)
        self.assertLess(abs(pose[0] - true[0]), 0.03)
        self.assertLess(abs(pose[1] - guess[1]), 0.03)

    def test_a_turn_all_round_and_eight_columns_are_the_same_to_it(self):
        true, guess = (1.2, 1.1, 3.9), (1.28, 1.05, 3.93)
        for fov, n in ((360, 60), (45, 8)):
            with self.subTest(fov=fov):
                fit = sm.match(self.walls, view(true, fov, n), guess)
                self.assertLess(self.off(fit.pose, true), 0.05)

    def test_a_box_the_map_does_not_have_hardly_pulls(self):
        true = (2.6, 1.9, 0.6)
        fit = sm.match(self.walls, view(true, 69, 40, extra={i: 0.9 for i in range(12, 20)}), (2.55, 1.94, 0.58))
        self.assertLess(self.off(fit.pose, true), 0.04)

    def test_the_belief_grows_surer(self):
        cov = [[0.05 ** 2, 0, 0], [0, 0.05 ** 2, 0], [0, 0, 0.02 ** 2]]
        fit = sm.match(self.walls, view((2.6, 1.9, 0.6), 69, 40), (2.55, 1.94, 0.58))
        _, after = sm.fuse((2.55, 1.94, 0.58), cov, fit)
        self.assertTrue(all(after[a][a] < cov[a][a] for a in range(3)))

    def test_a_heading_across_the_half_turn(self):
        fit = sm.Fit((1.0, 1.0, -math.pi + 0.01), [[1e-4, 0, 0], [0, 1e-4, 0], [0, 0, 1e-4]], 0.0)
        pose, _ = sm.fuse((1.0, 1.0, math.pi - 0.01), [[1e-4, 0, 0], [0, 1e-4, 0], [0, 0, 1e-4]], fit)
        self.assertLess(abs(abs(pose[2]) - math.pi), 0.005)


if __name__ == "__main__":
    unittest.main()
