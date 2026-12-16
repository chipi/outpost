"""`outpost-sensor serve` run in this process: its shutdown, its name rule. The device is a spy over the fake; no hardware, no real signal."""

import argparse
import io
import re
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from outpost_sensor import cli
from outpost_sensor.drivers.fake import FakeDevice
from outpost_sensor.reader import Reader

from helpers import Rpc


class SlowRevert(FakeDevice):
    """Takes a moment to put a setting back, as a device behind a slow link does, and says when it has."""

    def __init__(self):
        super().__init__()
        self.applied = 0
        self.reverted = threading.Event()

    def apply(self, values):
        self.applied += 1
        if self.applied > 1:
            time.sleep(0.4)
        super().apply(values)
        if self.applied > 1:
            self.reverted.set()


def serve_args(**over):
    base = dict(device="fake", serial=None, name="cam", ws_port=0, control_port=0, start=None, recordings=None, state=None, min_free_gb=0.0)
    base.update(over)
    return argparse.Namespace(**base)


class TestServeShutdown(unittest.TestCase):
    def run_serve(self, device):
        handlers, out = {}, io.StringIO()
        result = {}
        with mock.patch.object(cli.registry, "find", return_value=device), mock.patch.object(cli.signal, "signal", lambda sig, fn: handlers.setdefault(sig, fn)), \
                redirect_stdout(out):
            thread = threading.Thread(target=lambda: result.update(code=cli.cmd_serve(serve_args())))
            thread.start()
            deadline = time.monotonic() + 10
            while not re.search(r"control seam: 127.0.0.1:(\d+)", out.getvalue()):
                self.assertLess(time.monotonic(), deadline, "serve did not print its control seam")
                time.sleep(0.01)
            port = int(re.search(r"control seam: 127.0.0.1:(\d+)", out.getvalue()).group(1))
            return thread, handlers, port, result

    def test_a_terminated_serve_has_put_the_controllers_settings_back_before_it_returns(self):
        device = SlowRevert()
        thread, handlers, port, result = self.run_serve(device)
        rpc = Rpc(port)
        self.addCleanup(rpc.close)
        rpc.call("controller.acquire")
        rpc.call("settings.apply", settings={"fake.noise_mm": 8.0})
        self.assertEqual(device.noise_mm, 8.0)
        handlers[cli.signal.SIGTERM](None, None)
        thread.join(10)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result["code"], 0)
        self.assertEqual(device.noise_mm, 2.0, "the revert must be done when serve returns, not on a handler thread that dies with the process")
        self.assertTrue(device.reverted.is_set())


class TestName(unittest.TestCase):
    """A sensor's name is a channel root (/<name>/depth) and the Workshop's reader name: one rule, the Workshop's, and the run format's roots are not for a sensor."""

    def serve(self, name, device=None):
        device = device or FakeDevice()
        with mock.patch.object(cli.registry, "find", return_value=device), redirect_stderr(io.StringIO()) as err:
            return cli.cmd_serve(serve_args(name=name)), err.getvalue(), device

    def test_a_name_the_workshop_cannot_hold_is_refused_before_the_device_is_opened(self):
        for bad in ("Cam", "my cam", "a/b", "-x", "", "cam_1", "cam.1"):
            code, err, device = self.serve(bad)
            self.assertEqual(code, 2, bad)
            self.assertIn("lower case", err, bad)
            self.assertFalse(device._opened, bad)

    def test_the_run_formats_roots_are_reserved(self):
        for root in ("belief", "truth", "depth", "map", "tf", "miniview"):
            code, err, _ = self.serve(root)
            self.assertEqual(code, 2, root)
            self.assertIn("reserved", err)
            self.assertIn(root, err)

    def test_a_good_name_is_accepted_by_the_reader(self):
        for name in ("cam", "oak-d-lite", "d435", "0"):
            reader = Reader(FakeDevice(), name, 0)
            reader.close()


if __name__ == "__main__":
    unittest.main()
