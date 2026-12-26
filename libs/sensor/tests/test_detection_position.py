"""A detection box's own position in the camera's frame (x_m, y_m, z_m; RFC-0055 section 4, W1b): the Box, its check, the label text that carries it, the fake's
made-up position and the OAK driver's reading of depthai's spatialCoordinates (a stub: no camera was attached, so nothing here is a measurement)."""

import datetime
import unittest
from dataclasses import replace
from types import SimpleNamespace as NS

from outpost_sensor.device import Box, DetectionSet, check_detection_set
from outpost_sensor.drivers.fake import MODEL_NAME, MODEL_SHA256, FakeDevice
from outpost_sensor.stream import label_text

from test_oak_driver import make_dai, make_device


def one(box):
    return DetectionSet("detections", 1, 0, 1, (box,), MODEL_SHA256, MODEL_NAME, 0.25)


class TestTheBox(unittest.TestCase):
    def test_a_box_with_no_position_is_as_it_was(self):
        b = Box("block", 0.9, 0.1, 0.1, 0.2, 0.2, 1.0)
        self.assertEqual((b.x_m, b.y_m, b.z_m), (None, None, None))
        check_detection_set(one(b))

    def test_a_position_is_three_numbers_with_z_above_zero_or_nothing(self):
        check_detection_set(one(Box("block", 0.9, 0.1, 0.1, 0.2, 0.2, 1.0, 0.12, -0.03, 1.0)))
        for bad in ((0.1, None, 1.0), (0.1, -0.03, 0.0), (0.1, -0.03, -1.0), (0.1, -0.03, "1"), (None, None, 1.0)):
            with self.assertRaises(ValueError, msg=bad):
                check_detection_set(one(Box("block", 0.9, 0.1, 0.1, 0.2, 0.2, 1.0, *bad)))


class TestTheLabel(unittest.TestCase):
    def test_the_label_ends_with_the_position_to_three_places_and_is_as_it_was_without_one(self):
        self.assertEqual(label_text("person", 0.87, 1.42), "person 0.87 · 1.42 m")
        self.assertEqual(label_text("person", 0.87, 1.42, (0.3106, -0.1204, 1.42)), "person 0.87 · 1.42 m · x 0.311 y -0.120 z 1.420 m")
        self.assertEqual(label_text("person", 0.87, None, (0.1, 0.2, 1.0)), "person 0.87 · x 0.100 y 0.200 z 1.000 m")


class TestTheFake(unittest.TestCase):
    def test_by_default_the_fake_gives_no_position_and_it_says_its_depth_is_aligned(self):
        d = FakeDevice(realtime=False)
        self.assertTrue(all(b.x_m is None for b in d.detections(0)))
        self.assertEqual(d.capabilities()["align.depth_to_color"], "device")

    def test_a_spatial_fake_gives_the_pinhole_position_of_each_box_that_has_a_distance(self):
        d = FakeDevice(realtime=False, spatial=True)
        k = d.intrinsics("color")
        for b in d.detections(0):
            if b.distance_m is None:
                self.assertEqual((b.x_m, b.y_m, b.z_m), (None, None, None))
                continue
            self.assertEqual(b.z_m, b.distance_m)
            self.assertAlmostEqual(b.x_m, ((b.x + b.w / 2) * k.width - k.cx) * b.z_m / k.fx, places=3)
            self.assertAlmostEqual(b.y_m, ((b.y + b.h / 2) * k.height - k.cy) * b.z_m / k.fy, places=3)


class TestTheOak(unittest.TestCase):
    def sets(self, **sc):
        d = make_device(make_dai())
        d._model_info = (["person"], (512, 384))
        msg = NS(detections=[NS(xmin=0.1, ymin=0.1, xmax=0.4, ymax=0.5, label=0, labelName="person", confidence=0.9, spatialCoordinates=NS(**sc))],
                 getSequenceNum=lambda: 3, getTimestampDevice=lambda: datetime.timedelta(milliseconds=5))
        return d._detection_set(msg).boxes[0]

    def test_spatial_x_y_z_are_kept_in_metres_beside_the_distance(self):
        b = self.sets(x=-120.4, y=33.0, z=1500.0)
        self.assertEqual((b.x_m, b.y_m, b.z_m, b.distance_m), (-0.12, 0.033, 1.5, 1.5))

    def test_a_box_with_no_depth_reading_has_no_position_and_no_distance(self):
        b = self.sets(x=0.0, y=0.0, z=0.0)
        self.assertEqual((b.x_m, b.y_m, b.z_m, b.distance_m), (None, None, None, None))

    def test_a_message_with_only_z_keeps_the_distance_and_gives_no_position(self):
        b = self.sets(z=1000.0)
        self.assertEqual((b.x_m, b.y_m, b.z_m, b.distance_m), (None, None, None, 1.0))


if __name__ == "__main__":
    unittest.main()
