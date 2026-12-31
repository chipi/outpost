"""runfile.depthslice: a depth picture's planar view in the robot's frame, from pictures worked out by hand (a wall, a floor, a low box)."""

import math
import unittest

from runfile import depthcamera, depthslice

BLOCK = {"width_px": 160, "height_px": 120, "hfov_deg": 69.0}
K = depthcamera.intrinsics(BLOCK)
MOUNT = {"x_m": 0.08, "y_m": 0.0, "z_m": 0.145, "roll_deg": 0.0, "pitch_deg": 15.0, "yaw_deg": 0.0}


def picture(mount, wall_x=2.0, wall_top=1.0, box=None):
    """What the camera at `mount` sees of a floor and a wall across x = wall_x (and a box: x, y0, y1, top), each pixel's ray met with each plane."""
    rot, out = depthslice._rotation(mount), []
    for v in range(K["height"]):
        for u in range(K["width"]):
            d = (1.0, -(u + 0.5 - K["cx"]) / K["fx"], -(v + 0.5 - K["cy"]) / K["fy"])
            dx, dy, dz = (sum(r[i] * d[i] for i in range(3)) for r in rot)
            hits = [-mount["z_m"] / dz] if dz < -1e-9 else []
            for x, y0, y1, top in [(wall_x, -9, 9, wall_top)] + ([box] if box else []):
                if dx > 1e-9:
                    t = (x - mount["x_m"]) / dx
                    if y0 <= mount["y_m"] + t * dy <= y1 and 0 <= mount["z_m"] + t * dz <= top:
                        hits.append(t)
            out.append(int(min(hits) * 1000 + 0.5) if hits and min(hits) < 60 else 0)
    return out


class DepthSlice(unittest.TestCase):
    def points(self, mount=MOUNT, **k):
        return depthslice.points(picture(mount, **k), K["width"], K["height"], K, mount)

    def test_a_wall_is_a_straight_line_at_its_distance(self):
        for pitch in (0.0, 15.0):
            with self.subTest(pitch=pitch):
                got = self.points({**MOUNT, "pitch_deg": pitch})
                self.assertEqual(len(got), depthslice.COLUMNS)
                for x, _ in got:
                    self.assertAlmostEqual(x, 2.0, delta=0.01)
                self.assertGreater(got[0][1], 1.0)          # the picture's left is the robot's left
                self.assertLess(got[-1][1], -1.0)

    def test_the_floor_is_no_surface(self):
        self.assertEqual(self.points(wall_x=50.0, wall_top=0.0), [])

    def test_a_box_in_front_is_the_nearer_one_and_a_flat_thing_is_not_there(self):
        got = self.points(box=(1.2, -0.2, 0.2, 0.25))
        self.assertTrue(all(abs(x - 1.2) < 0.01 for x, y in got if abs(y) < 0.18))
        self.assertTrue(any(abs(x - 2.0) < 0.01 for x, y in got))
        flat = self.points(box=(1.2, -0.2, 0.2, 0.05))
        self.assertTrue(all(abs(x - 2.0) < 0.01 for x, _ in flat))

    def test_a_turned_mount(self):
        got = self.points({**MOUNT, "yaw_deg": 10.0})
        self.assertTrue(all(abs(x - 2.0) < 0.015 for x, _ in got))
        self.assertGreater(sum(y for _, y in got) / len(got), 0.2)

    def test_no_return_is_no_point(self):
        self.assertEqual(depthslice.points([0] * (K["width"] * K["height"]), K["width"], K["height"], K, MOUNT), [])

    def low(self, mount=MOUNT, **k):
        return depthslice.low(picture(mount, **k), K["width"], K["height"], K, mount, 1.8)

    def test_a_low_thing_is_found_and_the_floor_beside_it_is_clear(self):
        things, clear = self.low(box=(1.2, -0.2, 0.2, 0.07))
        self.assertTrue(things and all(abs(x - 1.2) < 0.01 and abs(y) <= 0.21 for x, y in things), things)
        self.assertEqual(len(things) + len(clear), depthslice.COLUMNS)
        self.assertTrue(all(math.hypot(x, y) > 1.5 for x, y in clear), clear)

    def test_a_bare_floor_a_little_tilted_has_nothing_low_on_it(self):
        for off in (-0.5, 0.5):
            with self.subTest(off=off):
                values = picture({**MOUNT, "pitch_deg": MOUNT["pitch_deg"] + off})
                self.assertEqual(depthslice.low(values, K["width"], K["height"], K, MOUNT, 1.8)[0], [])

    def test_a_wall_farther_than_the_reach_is_not_a_low_thing(self):
        self.assertEqual(self.low()[0], [])

    def free(self, far=4.0, **k):
        values = [0 if v > far * 1000 else v for v in picture(MOUNT, **k)]      # what the sensor gives: no return beyond its far limit
        return depthslice.free(values, K["width"], K["height"], K, MOUNT, far)

    def test_open_space_is_free_to_the_far_limit_in_every_column(self):
        got = self.free(wall_x=50.0, wall_top=0.0)
        self.assertEqual(len(got), depthslice.COLUMNS)
        self.assertTrue(all(abs(math.hypot(x - MOUNT["x_m"], y - MOUNT["y_m"]) - 4.0) < 0.1 for x, y in got), got)
        self.assertGreater(got[0][1], 1.0)

    def test_a_wall_in_reach_leaves_no_column_free_and_a_box_only_its_own(self):
        self.assertEqual(self.free(wall_x=2.0), [])
        got = self.free(wall_x=50.0, wall_top=0.0, box=(1.2, -0.2, 0.2, 0.25))
        self.assertTrue(0 < len(got) < depthslice.COLUMNS)
        self.assertTrue(all(abs(y) > 0.2 or x > 3.0 for x, y in got))


if __name__ == "__main__":
    unittest.main()
