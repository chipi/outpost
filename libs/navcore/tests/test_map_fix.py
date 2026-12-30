"""map_fix@1: the belief is carried by the odometry and put back on the known map by views of distances."""

import math
import threading
import unittest

from navcore.interfaces import Localisation
from navcore.plugins import PLUGINS
from navcore.plugins.map_fix import MapFix
from test_scanmatch import H, RES, W, off, room, view

GRID = {"res_m": RES, "origin": (0.0, 0.0), "width": W, "height": H, "cells": "".join("#" if room(x, y) else "." for y in range(H) for x in range(W))}
TICK = 50_000_000


class Drive:
    """A robot that drives an arc in the room with wheels that read `slip` too long and a gyro that drifts."""

    def __init__(self, grid=GRID, fov=69, n=40, slip=1.05, drift=math.radians(4) / 60):
        self.p, self.events = MapFix(), []
        self.p.know(grid)
        self.fov, self.n, self.slip, self.drift = fov, n, slip, drift
        self.true, self.odom, self.t = (1.0, 0.9, 0.2), (0.0, 0.0, 0.0), 0
        self.p.on_odom(self.t, self.odom)
        self.p.place(self.true)

    def step(self, v, w, look=True):
        dt = TICK / 1e9
        x, y, a = self.true
        self.true = (x + v * dt * math.cos(a), y + v * dt * math.sin(a), a + w * dt)
        x, y, a = self.odom
        self.odom = (x + self.slip * v * dt * math.cos(a), y + self.slip * v * dt * math.sin(a), a + (w + self.drift) * dt)
        self.t += TICK
        self.p.on_odom(self.t, self.odom)
        if look and self.t % (10 * TICK) == 0:
            self.p.sight(self.t, view(self.true, self.fov, self.n))
            return self.p.fix(lambda **e: self.events.append(e))
        return None

    def lap(self, look=True):
        for _ in range(4):
            for _ in range(60):
                self.step(0.25, 0.25, look)
            for _ in range(20):
                self.step(0.0, 0.3, look)
        return off(self.p.pose(), self.true)


class MapFixTest(unittest.TestCase):
    def test_it_is_a_localisation_any_profile_may_name(self):
        self.assertIs(PLUGINS["map_fix@1"], MapFix)
        self.assertIsInstance(MapFix(), Localisation)

    def test_the_drift_is_taken_back_with_a_camera_a_small_sensor_and_a_lidar(self):
        alone = Drive().lap(look=False)
        for name, fov, n in (("camera", 69, 40), ("eight columns", 45, 8), ("lidar", 360, 60)):
            with self.subTest(sensor=name):
                self.assertLess(Drive(fov=fov, n=n).lap(), min(0.05, alone / 2))

    def test_without_a_map_it_is_dead_reckoning(self):
        d = Drive(grid=None)
        blind = Drive()
        self.assertAlmostEqual(d.lap(), blind.lap(look=False), places=9)
        self.assertEqual(d.events, [])

    def test_what_is_left_out_is_counted_and_moves_nothing(self):
        d = Drive()
        before = d.p.pose()
        for why, points, turn in (("few_points", [(1.0, 0.0)], 0.0), ("off_the_map", [(0.4, 0.02 * i) for i in range(-10, 10)], 0.0), ("turning", view(d.true, 69, 40), 1.0)):
            with self.subTest(why=why):
                x, y, a = d.odom
                d.odom, d.t = (x, y, a + turn * TICK / 1e9), d.t + TICK
                d.p.on_odom(d.t, d.odom)
                d.p.sight(d.t, points)
                self.assertFalse(d.p.fix(lambda **e: None))
                self.assertEqual(d.p.counts.get(why), 1, d.p.counts)
        self.assertLess(off(d.p.pose(), before), 1e-9)

    def test_a_late_view_is_placed_at_its_own_instant(self):
        d = Drive(slip=1.0, drift=0.0)
        seen = (d.t + TICK, None)
        d.step(0.4, 0.0, look=False)
        late = view(d.true, 69, 40)
        for _ in range(8):
            d.step(0.4, 0.0, look=False)
        d.p.sight(seen[0], late)
        self.assertTrue(d.p.fix(lambda **e: None))
        self.assertLess(off(d.p.pose(), d.true), 0.03)

    def test_how_sure_a_moment_is_grows_with_the_driving_from_the_last_view(self):
        d = Drive()
        self.assertIsNone(d.p.sure_at(d.t), "no view yet")
        while not d.step(0.25, 0.25):
            pass
        seen, at_view = d.t, d.p.sure_at(d.t)
        self.assertEqual(at_view["view_s"], 0.0)
        for _ in range(9):
            d.step(0.25, 0.25, look=False)
        after = d.p.sure_at(d.t)
        self.assertGreater(after["m"], at_view["m"])
        self.assertGreater(after["rad"], at_view["rad"])
        before = d.p.sure_at(seen - 8 * TICK)
        self.assertGreater(before["m"], at_view["m"])
        self.assertLess(before["view_s"], 0.0)
        self.assertIsNone(d.p.sure_at(d.t + TICK), "no odometry held for it")
        cov = [r[:] for r in d.p.cov]
        d.p.sure_at(d.t)
        self.assertEqual(d.p.cov, cov, "asking changes nothing")
        d.p.place(d.true)
        self.assertIsNone(d.p.sure_at(d.t))

    def test_how_sure_is_never_told_between_the_two_halves_of_a_correction(self):
        d = Drive()
        while not d.step(0.25, 0.25):
            pass
        for _ in range(9):
            d.step(0.25, 0.25, look=False)
        told, asked, moved = [], threading.Event(), d.p.belief.on_fix

        def ask():
            asked.set()
            told.append((d.p.sure_at(d.t), d.p.pose()))

        def on_fix(*a):
            other = threading.Thread(target=ask)
            other.start()
            asked.wait(2.0)
            other.join(0.2)
            self.assertEqual(told, [], "told before the place had moved")
            moved(*a)
            self.other = other

        d.p.belief.on_fix = on_fix
        d.p.sight(d.t, view(d.true, 69, 40))
        self.assertTrue(d.p.fix(lambda **e: None))
        self.other.join(2.0)
        self.assertEqual(told, [(d.p.sure_at(d.t), d.p.pose())])

    def test_a_placement_starts_afresh(self):
        d = Drive()
        d.lap()
        d.p.sight(d.t, view(d.true, 69, 40))
        d.p.place((2.0, 1.5, 0.0))
        self.assertFalse(d.p.fix(lambda **e: None))
        self.assertLess(off(d.p.pose(), (2.0, 1.5)), 1e-9)


if __name__ == "__main__":
    unittest.main()
