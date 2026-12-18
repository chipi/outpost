"""`outpost-sensor serve --address-file` (CONTRACT.md, "Started by a host service"): the file a host service reads, its removal, and the failures a service reads from the log. The reader runs as a subprocess over the fake device."""

import argparse
import io
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

from mcap.reader import make_reader

from outpost_sensor import cli
from outpost_sensor.drivers.fake import FakeDevice

from helpers import Rpc


class Serve:
    """A reader subprocess; `address` waits for the file and returns its JSON."""

    def __init__(self, folder: Path, *extra: str):
        self.path = folder / "reader.json"
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "outpost_sensor.cli", "serve", "--device", "fake", "--name", "cam", "--ws-port", "0",
             "--control-port", "0", "--recordings-port", "0", "--state", str(folder / "state"), "--address-file", str(self.path), *extra],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )

    def address(self) -> dict:
        deadline = time.monotonic() + 20
        while not self.path.exists():
            assert self.proc.poll() is None, self.proc.stderr.read()
            assert time.monotonic() < deadline, "no address file"
            time.sleep(0.02)
        return json.loads(self.path.read_text())

    def stop(self) -> int:
        self.proc.send_signal(signal.SIGTERM)
        return self.proc.wait(timeout=15)

    def cleanup(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()
        self.proc.stderr.close()


class TestAddressFile(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="address-", dir=os.environ.get("TMPDIR"))
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        (self.folder / "state").mkdir()

    def serve(self, *extra):
        s = Serve(self.folder, *extra)
        self.addCleanup(s.cleanup)
        return s

    def test_the_file_names_three_working_addresses_and_goes_on_sigterm(self):
        s = self.serve("--start", "depth")
        doc = s.address()
        self.assertEqual(set(doc), {"contract", "name", "pid", "ws", "control", "recordings", "device"})
        self.assertEqual((doc["contract"], doc["name"], doc["pid"]), (1, "cam", s.proc.pid))
        self.assertEqual(set(doc["device"]), {"maker", "model", "serial"})
        self.assertEqual(doc["device"]["serial"], "FAKE0001")
        host, port = doc["control"].split(":")
        self.assertEqual(host, "127.0.0.1")
        rpc = Rpc(int(port))
        self.assertEqual(rpc.call("hello")["result"]["contract"], 1)
        self.assertEqual(rpc.call("streams.list")["result"]["active"], ["depth"])  # --start was done before the file
        rpc.close()
        self.assertTrue(doc["ws"].startswith("ws://127.0.0.1:"))
        socket.create_connection(("127.0.0.1", int(doc["ws"].rsplit(":", 1)[1])), timeout=5).close()
        self.assertTrue(doc["recordings"].startswith("http://127.0.0.1:") and doc["recordings"].endswith("/"))
        with self.assertRaises(urllib.error.HTTPError) as http:  # the server serves files by name only: a 404 is its HTTP answer
            urllib.request.urlopen(doc["recordings"] + "none.mcap", timeout=5)
        self.assertEqual(http.exception.code, 404)
        # the default recordings folder exists once the address file is there: a host service reports it at once (step 3), not after a recording
        self.assertTrue((self.folder / "state" / "recordings").is_dir())
        self.assertEqual(s.stop(), 0)
        self.assertFalse(s.path.exists())
        self.assertEqual(list(self.folder.glob("*.tmp")) + list(self.folder.glob(".*.tmp")), [])

    def test_a_missing_folder_is_refused_with_exit_2(self):
        done = subprocess.run(
            [sys.executable, "-m", "outpost_sensor.cli", "serve", "--device", "fake", "--name", "cam", "--ws-port", "0", "--control-port", "0",
             "--recordings-port", "0", "--address-file", str(self.folder / "nope" / "a.json")],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(done.returncode, 2)
        self.assertIn("does not exist", done.stderr)

    def test_a_recording_in_progress_at_sigterm_ends_as_a_valid_mcap(self):
        rec = self.folder / "rec"
        rec.mkdir()
        s = self.serve("--recordings", str(rec))
        rpc = Rpc(int(s.address()["control"].split(":")[1]))
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["depth"])
        self.assertIn("result", rpc.call("record.start", streams=["depth"], decimate_hz=0))
        deadline = time.monotonic() + 10
        while rpc.call("record.status")["result"]["frames"].get("depth", 0) < 3:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.05)
        self.assertEqual(s.stop(), 0)
        rpc.close()
        (path,) = rec.glob("*.mcap")
        with open(path, "rb") as f:
            summary = make_reader(f).get_summary()
        self.assertIsNotNone(summary)
        self.assertGreaterEqual(summary.statistics.message_count, 3)


class OpensNever(FakeDevice):
    def open(self):
        raise RuntimeError("no device\nanswered the probe")


class TestOpenFailure(unittest.TestCase):
    def test_a_device_that_will_not_open_exits_1_with_one_line_and_no_address_file(self):
        with tempfile.TemporaryDirectory(prefix="address-", dir=os.environ.get("TMPDIR")) as tmp:
            path = Path(tmp) / "a.json"
            args = argparse.Namespace(device="fake", serial=None, name="cam", ws_port=0, control_port=0, recordings_port=0, start=None,
                                      recordings=None, state=Path(tmp), min_free_gb=0.0, address_file=path)
            err = io.StringIO()
            with mock.patch.object(cli.registry, "find", return_value=OpensNever()), redirect_stderr(err):
                code = cli.cmd_serve(args)
            self.assertEqual(code, 1)
            self.assertEqual(len(err.getvalue().splitlines()), 1, err.getvalue())
            self.assertIn("no device answered the probe", err.getvalue())
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
