"""Drivers are found through entry points, but in-process drivers are the repository's own: the
built-ins prove one is found with no code change. A foreign distribution (written into a temp
folder as a dist-info with an entry_points.txt, put on the path) is refused and its module is
never imported."""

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
import os
open(os.environ["IMPORT_MARKER"], "w").write("imported")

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


class TestForeignDriverIsRefused(unittest.TestCase):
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
        cls.marker = root / "imported.marker"
        cls.env = {
            **os.environ,
            "PYTHONPATH": cls.root + os.pathsep + os.environ.get("PYTHONPATH", ""),
            "IMPORT_MARKER": str(cls.marker),
        }

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.marker.unlink(missing_ok=True)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-m", "outpost_sensor.cli", *args], env=self.env, capture_output=True, text=True, timeout=30)

    def test_the_repositorys_own_drivers_are_found_by_entry_point(self):
        found = registry.discover()
        self.assertTrue({"fake", "oak", "realsense"} <= set(found))
        self.assertTrue(found["fake"].usable)

    def test_drivers_lists_a_foreign_one_refused_and_never_imports_it(self):
        done = self.cli("drivers")
        self.assertIn("fake: api 1, kinds depth_image,image,detections\n", done.stdout)
        self.assertRegex(done.stdout, r"realsense: api 1, kinds depth_image,image, sdk missing: .*pyrealsense2")
        for name in ("third", "future", "needs_sdk"):
            self.assertRegex(
                done.stdout,
                name + r": refused: in-process drivers are the repository's own; run it as a separate program "
                r"\(CONTRACT.md, out-of-process drivers\)",
            )
        self.assertFalse(self.marker.exists(), "the foreign module was imported")

    def test_list_and_serve_refuse_it_without_importing_it(self):
        done = self.cli("list")
        self.assertNotIn("THIRD-42", done.stdout)
        done = self.cli("list", "--device", "third")
        self.assertIn("separate program", done.stderr)
        done = self.cli("serve", "--device", "third", "--name", "x", "--ws-port", "0", "--control-port", "0", "--recordings-port", "0")
        self.assertEqual(done.returncode, 2)
        self.assertIn("in-process drivers are the repository's own", done.stderr)
        self.assertFalse(self.marker.exists(), "the foreign module was imported")

    def test_load_by_name_loads_only_that_driver(self):
        sys.path.insert(0, self.root)
        self.addCleanup(sys.path.remove, self.root)
        with self.assertRaises(registry.DriverUnavailable):
            registry.find("third")
        self.assertFalse(self.marker.exists())
        self.assertEqual(registry.find("fake").serial, "FAKE0001")
        self.assertFalse(self.marker.exists())
        with self.assertRaisesRegex(registry.DriverUnavailable, "no driver 'nope'.*third"):
            registry.load("nope")

    def test_serve_runs_a_repository_driver_and_stops_cleanly_on_sigint(self):
        proc = subprocess.Popen(
            [sys.executable, "-m", "outpost_sensor.cli", "serve", "--device", "fake", "--name", "t",
             "--ws-port", "0", "--control-port", "0", "--recordings-port", "0", "--start", "depth"],
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            lines = [proc.stdout.readline() for _ in range(3)]
            control = int(re.search(r"127\.0\.0\.1:(\d+)", lines[2]).group(1))
            rpc = Rpc(control)
            self.assertEqual(rpc.call("device.identity")["result"]["serial"], "FAKE0001")
            self.assertEqual(rpc.call("streams.list")["result"]["active"], ["depth"])
            rpc.close()
            proc.send_signal(signal.SIGINT)
            self.assertEqual(proc.wait(timeout=10), 0, proc.stderr.read())
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.stdout.close()
            proc.stderr.close()
        self.assertFalse(self.marker.exists())


if __name__ == "__main__":
    unittest.main()
