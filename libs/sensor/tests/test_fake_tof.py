"""The fake time-of-flight sensor (the Workshop's ToF unit page runs over it): it passes the conformance kit, and its scene is the one the Workshop's tests count on."""

import unittest

import numpy as np

from outpost_sensor import conformance
from outpost_sensor.drivers.fake import FakeDriver, FakeTofDevice, TOF_SERIAL


class TofDriver(FakeDriver):
    kinds = ("depth_image",)


class TestFakeTofConforms(conformance.DriverConformance):
    driver = TofDriver()

    def make_device(self):
        return FakeTofDevice()


class TestScene(unittest.TestCase):
    def setUp(self):
        self.d = FakeTofDevice(noise_mm=0.0)
        self.d.open()

    def test_it_offers_one_depth_stream_of_an_8_by_8_grid_at_15_hz_and_no_colour(self):
        s = self.d.streams()
        self.assertEqual([(m.name, m.kind, m.width, m.height, m.fps, m.encoding) for m in s], [("depth", "depth_image", 8, 8, 15, "16UC1")])
        self.assertEqual(list(self.d.available_modes()), ["depth"])
        self.assertEqual((self.d.identity().maker, self.d.identity().model, self.d.identity().serial), ("STMicroelectronics", "VL53L8CX", TOF_SERIAL))

    def test_the_scene_is_a_wall_an_object_in_columns_3_and_4_and_one_zone_with_no_distance(self):
        z = self.d.depth(0)
        self.assertEqual(z.shape, (8, 8))
        self.assertEqual(z[0, 0], 0)
        self.assertEqual(set(np.unique(z[2:5, 3:5])), {800})
        self.assertEqual(int(z[7, 7]), 1200)
        self.assertEqual(int((z == 0).sum()), 1)

    def test_a_frame_depends_only_on_its_sequence(self):
        a, b = FakeTofDevice(), FakeTofDevice()
        np.testing.assert_array_equal(a.depth(5), b.depth(5))
        self.assertFalse(np.array_equal(a.depth(5), a.depth(6)))


if __name__ == "__main__":
    unittest.main()
