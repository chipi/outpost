"""`outpost-sensor serve` run in this process: its shutdown, its name rule. The device is a spy over the fake; no hardware, no real signal."""

import argparse
import io
import json
import re
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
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
    base = dict(device="fake", serial=None, name="cam", ws_port=0, control_port=0, recordings_port=0, start=None, recordings=None, state=None, min_free_gb=0.0, address_file=None)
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


class WrongDtype(FakeDevice):
    def depth(self, sequence):
        return super().depth(sequence).astype("int32")


class TestCheck(unittest.TestCase):
    """`outpost-sensor check`: the conformance kit against a device, with what it read printed."""

    def check(self, device, **over):
        args = argparse.Namespace(device="fake", serial=None, streams=None, frames=3, timeout=5.0)
        for k, v in over.items():
            setattr(args, k, v)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cli.registry, "find", return_value=device), redirect_stdout(out), redirect_stderr(err):
            code = cli.cmd_check(args)
        return code, out.getvalue(), err.getvalue()

    def test_a_conforming_device_prints_what_it_read_and_every_check_passes(self):
        code, out, _ = self.check(FakeDevice())
        self.assertEqual(code, 0, out)
        for line in ("READ identity: ", "READ link: ", "READ calibration sha256: ", "READ capability: ", "READ setting: ", "READ stream: ",
                     "READ first frame: depth: ", "READ first frame: color: ", "READ intrinsics: depth: ", "PASS identity.firmware is not empty  seen: '1.0.0'"):
            self.assertIn(line, out)
        self.assertIn('"shape": [48, 64]', out)
        self.assertIn('"dtype": "uint16"', out)
        self.assertNotIn("FAIL", out)
        self.assertRegex(out, r"CHECK fake: \d+ passed, 0 failed")

    def test_a_broken_device_fails_the_check_with_the_value_seen_and_every_other_check_still_runs(self):
        code, out, _ = self.check(WrongDtype())
        self.assertEqual(code, 1)
        self.assertRegex(out, r"FAIL stream depth: frame dtype  seen: 'int32'  because: stream depth: dtype int32, declared uint16")
        self.assertIn("PASS stream color: frame dtype", out)
        self.assertRegex(out, r"CHECK fake: \d+ passed, [1-9]\d* failed")

    def test_a_device_whose_sdk_raises_is_a_fail_of_that_group_not_a_traceback(self):
        class Boom(FakeDevice):
            def link(self):
                raise RuntimeError("libusb error -3")

        code, out, _ = self.check(Boom())
        self.assertEqual(code, 1)
        self.assertIn("FAIL link: completes  seen: 'RuntimeError: libusb error -3'", out)
        self.assertIn("PASS identity.firmware is not empty", out)

    def test_streams_limits_the_frames_checked(self):
        code, out, _ = self.check(FakeDevice(), streams="depth")
        self.assertEqual(code, 0, out)
        self.assertIn("READ first frame: depth: ", out)
        self.assertNotIn("READ first frame: color", out)

    def test_a_stream_the_device_does_not_offer_fails(self):
        code, out, _ = self.check(FakeDevice(), streams="depth,nope")
        self.assertEqual(code, 1)
        self.assertIn("FAIL the streams asked for exist  seen: ['nope']", out)

    def test_a_driver_that_is_not_there_is_exit_2(self):
        err = io.StringIO()
        with mock.patch.object(cli.registry, "find", side_effect=cli.registry.DriverUnavailable("no driver 'x'")), redirect_stderr(err):
            self.assertEqual(cli.cmd_check(argparse.Namespace(device="x", serial=None, streams=None, frames=3, timeout=1.0)), 2)
        self.assertIn("no driver 'x'", err.getvalue())

    def test_the_subcommand_is_registered(self):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(cli.registry, "find", return_value=FakeDevice()):
            self.assertEqual(cli.main(["check", "--device", "fake", "--frames", "2"]), 0)
        self.assertIn("CHECK fake:", out.getvalue())


class TestCheckReport(unittest.TestCase):
    """`outpost-sensor check --report`: the check as a file a shared sensor page can keep, with the unit's serial removed (RFC-0046 A4, A5 step 3)."""

    def run_check(self, device, name="check.json", **over):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))  # TMPDIR decides where
        args = argparse.Namespace(device="fake", serial=None, streams=None, frames=3, timeout=5.0, report=folder / name)
        for k, v in over.items():
            setattr(args, k, v)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cli.registry, "find", return_value=device), redirect_stdout(out), redirect_stderr(err):
            code = cli.cmd_check(args)
        return code, out.getvalue(), err.getvalue(), args.report

    def test_the_report_says_what_the_device_reported_and_the_serial_is_nowhere_in_it(self):
        code, out, _, path = self.run_check(FakeDevice())
        self.assertEqual(code, 0, out)
        self.assertIn(f"report: {path} (serial removed)", out)
        text = path.read_text()
        self.assertIn("FAKE0001", out)  # the printed check still names the unit: it is the person's own terminal
        self.assertNotIn("FAKE0001", text)
        self.assertNotIn("fake0001", text.lower())
        doc = json.loads(text)
        self.assertIs(doc["pass"], True)
        self.assertEqual(doc["serial"], "serial removed")
        self.assertRegex(doc["date"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual((doc["device"]["maker"], doc["device"]["model"], doc["device"]["firmware"]), ("Fake", "FakeCam", "1.0.0"))
        self.assertEqual(doc["driver"]["name"], "fake")
        self.assertNotIn("identity.serial", doc["capabilities"])
        self.assertEqual(doc["capabilities"]["depth.baseline_m"], {"value": 0.05, "origin": "device"})
        self.assertEqual(doc["link"]["usb_speed"], "3.2")
        self.assertEqual(set(doc["first_frames"]), {"depth", "color", "detections", "model_input"})
        self.assertTrue(doc["settings"] and doc["streams"])
        self.assertEqual(set(doc["calibration"]), {"sha256", "keys"})
        self.assertTrue(any(c["name"] == "serial before open" and c["ok"] for c in doc["checks"]))

    def test_a_check_that_fails_is_a_report_that_did_not_pass(self):
        code, out, _, path = self.run_check(WrongDtype())
        self.assertEqual(code, 1)
        doc = json.loads(path.read_text())
        self.assertIs(doc["pass"], False)
        self.assertTrue([c for c in doc["checks"] if not c["ok"]])
        self.assertNotIn("FAKE0001", path.read_text())

    def test_a_report_in_a_folder_that_is_not_there_is_refused_before_the_device_is_opened(self):
        err = io.StringIO()
        args = argparse.Namespace(device="fake", serial=None, streams=None, frames=3, timeout=5.0, report=Path("/nonexistent-folder-for-test/r.json"))
        with mock.patch.object(cli.registry, "find", return_value=FakeDevice()), redirect_stderr(err):
            self.assertEqual(cli.cmd_check(args), 2)
        self.assertIn("--report's folder", err.getvalue())

    def test_without_report_nothing_is_written(self):
        code, out, _ = TestCheck.check(self, FakeDevice())
        self.assertEqual(code, 0)
        self.assertNotIn("report:", out)


if __name__ == "__main__":
    unittest.main()
