"""A reader whose device fails: the failure is reported where a client looks, and the streams stop, instead of the pump thread dying
silently with `streams.list` still saying active."""

import time
import unittest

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


if __name__ == "__main__":
    unittest.main()
