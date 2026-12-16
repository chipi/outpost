"""A reader whose device fails: the failure is reported where a client looks, and the streams stop, instead of the pump thread dying
silently with `streams.list` still saying active."""

import time
import unittest
from unittest import mock

from outpost_sensor import reader as reader_module
from outpost_sensor.control import ControlServer
from outpost_sensor.drivers.fake import FakeDevice
from outpost_sensor.reader import Reader

from helpers import Rpc


def wait_for(predicate, what: str, timeout: float = 5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError(f"not within {timeout} s: {what}")


class ReadFails(FakeDevice):
    def __init__(self, after: int = 3, **kw):
        super().__init__(**kw)
        self.after, self.reads = after, 0

    def read(self, timeout):
        frame = super().read(timeout)
        if frame is not None:
            self.reads += 1
            if self.reads > self.after:
                raise RuntimeError("usb transfer timed out")
        return frame


class TestReaderFault(unittest.TestCase):
    def test_a_read_that_raises_stops_the_streams_and_is_reported(self):
        reader = Reader(ReadFails(), "cam", 0)
        server = ControlServer(reader, 0)
        rpc = Rpc(server.port)
        self.addCleanup(lambda: (rpc.close(), server.close(), reader.close()))
        self.assertIsNone(rpc.call("streams.list")["result"]["fault"])
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["depth"])
        listed = wait_for(lambda: rpc.call("streams.list")["result"].get("fault") and rpc.call("streams.list")["result"], "a fault in streams.list")
        self.assertEqual(listed["active"], [])
        self.assertIn("usb transfer timed out", listed["fault"]["reason"])
        self.assertIsInstance(listed["fault"]["time_ns"], int)
        self.assertEqual(rpc.call("record.status")["result"]["fault"], listed["fault"])
        self.assertEqual(reader.stats_message()["fault"], listed["fault"])
        self.assertTrue(reader._thread.is_alive(), "the pump still serves a restart")

    def test_starting_the_streams_again_clears_the_fault(self):
        reader = Reader(ReadFails(after=2), "cam", 0)
        server = ControlServer(reader, 0)
        rpc = Rpc(server.port)
        self.addCleanup(lambda: (rpc.close(), server.close(), reader.close()))
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["depth"])
        wait_for(lambda: rpc.call("streams.list")["result"]["fault"], "a fault")
        reader.device.after = 10**9
        rpc.call("streams.start", names=["depth"])
        self.assertIsNone(rpc.call("streams.list")["result"]["fault"])
        wait_for(lambda: reader.stats_message()["streams"]["depth"]["frames"] > 5, "frames after the restart")


class NoIntrinsics(FakeDevice):
    closed = False

    calls = 0

    def intrinsics(self, stream):
        self.calls += 1
        if self.calls > 2:  # calibration() asks for both streams; the reader's own ask comes after the face is made
            raise RuntimeError("calibration read failed")
        return super().intrinsics(stream)

    def close(self):
        self.closed = True
        super().close()


class TestReaderInitFailure(unittest.TestCase):
    def test_a_failed_init_closes_the_device_and_the_face_it_made(self):
        faces = []
        real = reader_module.BrowserFace

        class Spy(real):
            closed = False

            def __init__(self, *a, **kw):
                super().__init__(*a, **kw)
                faces.append(self)

            def close(self):
                self.closed = True
                super().close()

        device = NoIntrinsics()
        with mock.patch.object(reader_module, "BrowserFace", Spy):
            with self.assertRaisesRegex(RuntimeError, "calibration read failed"):
                Reader(device, "cam", 0)
        self.assertTrue(device.closed, "the device is released")
        self.assertEqual(len(faces), 1)
        self.assertTrue(faces[0].closed, "the Foxglove server is stopped, its port freed")

    def test_a_recorder_that_cannot_be_made_closes_both_too(self):
        device = FakeDevice()
        with mock.patch.object(reader_module, "Recorder", side_effect=OSError("no state folder")):
            with self.assertRaises(OSError):
                Reader(device, "cam", 0)
        self.assertFalse(device._opened)


class TestDetectionsAreNotCountedByGaps(unittest.TestCase):
    """A model answers slower than the camera shoots, so its numbers skip; a gap there is the model's pace, not a lost frame."""

    def test_a_detections_stream_with_skipped_numbers_has_no_drops_and_the_images_still_do(self):
        reader = Reader(FakeDevice(drop={"detections": {1, 2, 3, 6, 7}, "color": {4}}), "cam", 0)
        server = ControlServer(reader, 0)
        rpc = Rpc(server.port)
        self.addCleanup(lambda: (rpc.close(), server.close(), reader.close()))
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["color", "detections"])
        stats = wait_for(lambda: (m := reader.stats_message()["streams"]).get("detections", {}).get("frames", 0) >= 6 and m, "six detection messages")
        self.assertEqual(stats["detections"]["drops"], 0)
        self.assertEqual(stats["color"]["drops"], 1)


if __name__ == "__main__":
    unittest.main()
