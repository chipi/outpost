import time
import unittest

import numpy as np

from outpost_sensor.stats import StreamStats, fill_rate, nearest, region_stats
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


class TestNearest(unittest.TestCase):
    def test_the_smallest_valid_depth_and_where_it_is(self):
        depth = np.zeros((4, 5), np.uint16)
        depth[1, 3] = 530
        depth[2, 1] = 900
        self.assertEqual(nearest(depth), (530, 3, 1))  # (mm, x, y): a zero is no reading and never the nearest

    def test_a_tie_is_the_first_pixel_in_reading_order(self):
        depth = np.full((3, 3), 800, np.uint16)
        depth[2, 0] = depth[1, 2] = 500
        self.assertEqual(nearest(depth), (500, 2, 1))

    def test_no_valid_pixel_has_no_nearest(self):
        self.assertIsNone(nearest(np.zeros((3, 3), np.uint16)))

    def test_the_largest_possible_reading_is_still_a_reading(self):
        depth = np.zeros((2, 2), np.uint16)
        depth[1, 1] = 65535
        self.assertEqual(nearest(depth), (65535, 1, 1))

    def test_the_stream_snapshot_carries_it_only_for_a_depth_frame_with_a_valid_pixel(self):
        depth = np.zeros((4, 5), np.uint16)
        depth[3, 4] = 1200
        s = StreamStats()
        s.record(0, 0.0, depth)
        self.assertNotIn("min_mm", s.snapshot())  # the numbers that are not per frame are asked for with the frame
        snap = s.snapshot(depth)
        self.assertEqual((snap["min_mm"], snap["min_x"], snap["min_y"]), (1200, 4, 3))
        self.assertNotIn("min_mm", s.snapshot(np.zeros((4, 5), np.uint16)))
        c = StreamStats()
        c.record(0, 0.0)
        self.assertNotIn("min_mm", c.snapshot())

    def test_the_exposure_is_the_latest_frames_and_absent_where_the_driver_gave_none(self):
        s = StreamStats()
        s.record(0, 0.0)
        self.assertNotIn("exposure_us", s.snapshot())   # a driver that does not know it: not given, never a zero
        s.record(1, 1 / 30, exposure_us=8000)
        s.record(2, 2 / 30, exposure_us=9500)
        self.assertEqual(s.snapshot()["exposure_us"], 9500)
        s.record(3, 3 / 30)   # a frame with none does not keep the old one: the number is of the latest frame
        self.assertNotIn("exposure_us", s.snapshot())

    def test_the_fake_devices_frame_has_its_nearest_outside_the_hole(self):
        dev = FakeDevice(realtime=False)
        dev.open()
        depth = dev.depth(0)
        mm, x, y = nearest(depth)
        self.assertEqual(mm, int(depth[depth > 0].min()))
        self.assertEqual(int(depth[y, x]), mm)
        self.assertFalse(8 <= x < 24 and 8 <= y < 24)  # the hole reads zero


class Near(FakeDevice):
    """A wall at 1000 mm with one nearer pixel, at x 40, y 30 (outside the hole), and one at x 12, y 10 (inside it, so 0 there: no reading)."""

    def depth(self, sequence, mode=None):
        out = super().depth(sequence, mode)
        out[30, 40] = 530
        out[10, 12] = 0
        return out


class TestReadersMessage(unittest.TestCase):
    def reader(self):
        from helpers import free_reader

        reader, server = free_reader(noise_mm=0.0)
        reader.device.__class__ = Near
        self.addCleanup(lambda: (server.close(), reader.close()))
        reader.start_streams(["depth", "color"])
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and "fill" not in reader.stats_message()["streams"].get("depth", {}):
            time.sleep(0.02)
        return reader

    def test_the_depth_stream_states_its_nearest_and_the_colour_stream_does_not(self):
        streams = self.reader().stats_message()["streams"]
        self.assertEqual((streams["depth"]["min_mm"], streams["depth"]["min_x"], streams["depth"]["min_y"]), (530, 40, 30))
        self.assertNotIn("min_mm", streams["color"])

    def test_the_region_states_its_own_nearest(self):
        from outpost_sensor.reader import Region

        reader = self.reader()
        reader.set_region(7, Region("depth", 0, 0, 32, 24))  # holds neither the 530 nor a valid pixel nearer than the wall
        reader.set_region(8, Region("depth", 36, 28, 48, 40))
        reader.set_region(9, Region("depth", 8, 8, 24, 24))  # the hole alone: no valid pixel
        by_id = {r["id"]: r for r in reader.stats_message()["regions"]}
        self.assertEqual((by_id[7]["min_mm"], by_id[7]["min_x"], by_id[7]["min_y"]), (1000, 0, 0))
        self.assertEqual((by_id[8]["min_mm"], by_id[8]["min_x"], by_id[8]["min_y"]), (530, 40, 30))
        self.assertEqual((by_id[9]["min_mm"], by_id[9]["min_x"], by_id[9]["min_y"]), (None, None, None))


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

    def test_the_regions_nearest_is_in_the_images_pixels(self):
        d = self.depth.copy()
        d[2, 1] = 700
        r = region_stats(d, 1, 1, 4, 3)
        self.assertEqual((r["min_mm"], r["min_x"], r["min_y"]), (700, 1, 2))  # x and y are the image's, not the region's
        self.assertEqual(region_stats(d, 0, 0, 4, 3)["min_mm"], 700)
        self.assertEqual(region_stats(d, 2, 0, 4, 2)["min_mm"], 1000)  # the 700 is outside this one

    def test_a_region_with_no_valid_pixel_or_no_area_has_no_nearest(self):
        for r in (region_stats(self.depth, 4, 3, 8, 6), region_stats(self.depth, 100, 100, 200, 200)):
            self.assertEqual((r["min_mm"], r["min_x"], r["min_y"]), (None, None, None))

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
