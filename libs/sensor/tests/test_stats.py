import unittest

import numpy as np

from outpost_sensor.stats import StreamStats, fill_rate, region_stats
from outpost_sensor.drivers.fake import FakeDevice


class TestStreamStats(unittest.TestCase):
    def test_rate_over_the_window(self):
        s = StreamStats(window_s=10)
        for i in range(31):
            s.record(i, i / 30)  # 31 frames over one second: 30 intervals
        self.assertAlmostEqual(s.rate_hz(), 30.0)
        self.assertEqual(s.frames, 31)

    def test_rate_forgets_what_left_the_window(self):
        s = StreamStats(window_s=1.0)
        for i in range(10):
            s.record(i, i * 1.0)  # one a second
        self.assertEqual(len(s._arrivals), 2)
        self.assertAlmostEqual(s.rate_hz(), 1.0)

    def test_rate_needs_two_frames(self):
        s = StreamStats()
        self.assertEqual(s.rate_hz(), 0.0)
        s.record(0, 0.0)
        self.assertEqual(s.rate_hz(), 0.0)

    def test_drops_are_gaps_in_the_sequence(self):
        s = StreamStats()
        for seq in (0, 1, 4, 5, 9):  # missing 2, 3 and 6, 7, 8
            s.record(seq, seq / 30)
        self.assertEqual(s.drops, 5)
        self.assertEqual(s.frames, 5)

    def test_drops_counted_from_the_fake_devices_dropped_numbers(self):
        dev = FakeDevice(drop={"depth": {2, 3, 7}}, realtime=False)
        dev.open()
        dev.start(["depth", "color"])
        stats = {"depth": StreamStats(), "color": StreamStats()}
        for _ in range(24):
            f = dev.read(0.1)
            stats[f.stream].record(f.sequence, f.sequence / 30)
        self.assertEqual(stats["depth"].drops, 3)
        self.assertEqual(stats["color"].drops, 0)

    def test_fill_rate_is_the_share_of_nonzero_pixels(self):
        depth = np.zeros((4, 5), np.uint16)
        depth[:2, :] = 1000  # 10 of 20
        self.assertEqual(fill_rate(depth), 0.5)
        s = StreamStats()
        s.record(0, 0.0, depth)
        self.assertEqual(s.snapshot()["fill"], 0.5)

    def test_colour_has_no_fill(self):
        s = StreamStats()
        s.record(0, 0.0)
        self.assertNotIn("fill", s.snapshot())


class TestRegion(unittest.TestCase):
    def setUp(self):
        self.depth = np.zeros((6, 8), np.uint16)
        self.depth[0:3, 0:4] = [[1000, 1000, 1000, 1000], [2000, 2000, 2000, 2000], [3000, 3000, 3000, 0]]

    def test_mean_and_std_of_valid_pixels(self):
        r = region_stats(self.depth, 0, 0, 4, 3)
        self.assertEqual(r["pixels"], 12)
        self.assertEqual(r["valid"], 11)
        self.assertAlmostEqual(r["fill"], 11 / 12)
        values = np.array([1000] * 4 + [2000] * 4 + [3000] * 3, dtype=float)
        self.assertAlmostEqual(r["mean_mm"], values.mean())
        self.assertAlmostEqual(r["mean_mm"], 21000 / 11)
        self.assertAlmostEqual(r["std_mm"], values.std())

    def test_a_region_of_one_row(self):
        r = region_stats(self.depth, 0, 1, 4, 2)
        self.assertEqual((r["mean_mm"], r["std_mm"], r["fill"]), (2000.0, 0.0, 1.0))

    def test_all_holes_has_no_mean(self):
        r = region_stats(self.depth, 4, 3, 8, 6)
        self.assertEqual((r["pixels"], r["valid"], r["fill"], r["mean_mm"], r["std_mm"]), (12, 0, 0.0, None, None))

    def test_clipped_to_the_image_and_empty_when_outside(self):
        self.assertEqual(region_stats(self.depth, -5, -5, 4, 3)["pixels"], 12)
        self.assertEqual(region_stats(self.depth, 100, 100, 200, 200)["pixels"], 0)
        self.assertEqual(region_stats(self.depth, 3, 3, 3, 5)["pixels"], 0)


if __name__ == "__main__":
    unittest.main()
