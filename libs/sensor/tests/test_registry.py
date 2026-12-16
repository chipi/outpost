"""Drivers are found through entry points: a driver in a package installed beside the reader shows up
in `drivers`, `list` and `serve` with no change to outpost_sensor. The package is a distribution
written into a temp folder (a dist-info with an entry_points.txt), put on the path."""

import os
import re
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from outpost_sensor import registry

from helpers import Rpc

THIRD_PARTY = '''
from outpost_sensor.device import Driver
from outpost_sensor.drivers.fake import FakeDevice


class Third(Driver):
    kinds = ("depth_image", "image")

    def detect(self):
        return [FakeDevice(serial="THIRD-42")]


class FutureApi(Driver):
    api = 2
    kinds = ("image",)


class NeedsSdk(Driver):
    kinds = ("image",)
    sdk = "no_such_sdk_for_the_test"
'''

ENTRY_POINTS = """[outpost_sensor.drivers]
third = third_party_driver:Third
future = third_party_driver:FutureApi
needs_sdk = third_party_driver:NeedsSdk
"""


class TestThirdPartyDriver(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        root = Path(cls.tmp.name)
        (root / "third_party_driver.py").write_text(THIRD_PARTY)
        dist = root / "third_party_driver-0.1.dist-info"
        dist.mkdir()
        (dist / "METADATA").write_text("Metadata-Version: 2.1\nName: third-party-driver\nVersion: 0.1\n")
        (dist / "entry_points.txt").write_text(ENTRY_POINTS)
        cls.root = str(root)
        cls.env = {**os.environ, "PYTHONPATH": cls.root + os.pathsep + os.environ.get("PYTHONPATH", "")}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cli(self, *args):
        return subprocess.run([sys.executable, "-m", "outpost_sensor.cli", *args], env=self.env, capture_output=True, text=True, timeout=30)

    def test_the_registry_has_the_built_ins_without_the_third_party(self):
        self.assertTrue({"fake", "oak", "realsense"} <= set(registry.discover()))
        self.assertNotIn("third", registry.discover())

    def test_drivers_lists_each_with_api_kinds_and_sdk_state(self):
        out = self.cli("drivers").stdout
        self.assertIn("fake: api 1, kinds depth_image,image\n", out)
        self.assertRegex(out, r"realsense: api 1, kinds depth_image,image, sdk missing: .*pyrealsense2")
        self.assertIn("third: api 1, kinds depth_image,image\n", out)
        self.assertRegex(out, r"future: api 2, kinds image, refused: implements driver api 2, this reader speaks 1")
        self.assertRegex(out, r"needs_sdk: api 1, kinds image, sdk missing: .*no_such_sdk_for_the_test")

    def test_list_finds_the_third_party_device(self):
        done = self.cli("list")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("third: THIRD-42", done.stdout)
        self.assertNotIn("FAKE0001", done.stdout)  # the fake is not hardware

    def test_a_driver_of_another_api_or_without_its_sdk_is_refused_with_the_reason(self):
        done = self.cli("serve", "--device", "future", "--name", "x", "--ws-port", "0", "--control-port", "0")
        self.assertEqual(done.returncode, 2)
        self.assertIn("implements driver api 2, this reader speaks 1", done.stderr)
        done = self.cli("serve", "--device", "needs_sdk", "--name", "x", "--ws-port", "0", "--control-port", "0")
        self.assertIn("sdk missing", done.stderr)
        done = self.cli("serve", "--device", "nope", "--name", "x", "--ws-port", "0", "--control-port", "0")
        self.assertIn("no driver 'nope'", done.stderr)

    def test_serve_runs_the_third_party_device_and_stops_cleanly_on_sigint(self):
        proc = subprocess.Popen(
            [sys.executable, "-m", "outpost_sensor.cli", "serve", "--device", "third", "--serial", "THIRD-42",
             "--name", "t", "--ws-port", "0", "--control-port", "0", "--start", "depth"],
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            lines = [proc.stdout.readline() for _ in range(3)]
            ws = int(re.search(r"ws://127\.0\.0\.1:(\d+)", lines[1]).group(1))
            control = int(re.search(r"127\.0\.0\.1:(\d+)", lines[2]).group(1))
            self.assertGreater(ws, 0)
            rpc = Rpc(control)
            self.assertEqual(rpc.call("device.identity")["result"]["serial"], "THIRD-42")
            self.assertEqual(rpc.call("streams.list")["result"]["active"], ["depth"])
            rpc.close()
            proc.send_signal(signal.SIGINT)
            self.assertEqual(proc.wait(timeout=10), 0, proc.stderr.read())
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.stdout.close()
            proc.stderr.close()

    def test_load_by_name_in_process(self):
        sys.path.insert(0, self.root)
        self.addCleanup(sys.path.remove, self.root)
        device = registry.find("third")
        self.assertEqual(device.serial, "THIRD-42")
        with self.assertRaises(registry.DriverUnavailable):
            registry.find("third", serial="other")


if __name__ == "__main__":
    unittest.main()
