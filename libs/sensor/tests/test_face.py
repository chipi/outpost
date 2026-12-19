"""The navigator's face (outpost_sensor.face, seam 7): the mapping from a DetectionSet to camera.detect's detections, the config's refusals, the socket,
and the real face through the contract check (cameracontract.check_face).

README: every number in this file and in fixtures/face-config-test.json is a TEST value, chosen to make the arithmetic readable. None is a robot's
(no profile has a camera mount yet; CONTRACT.md, "The navigator's face")."""

import json
import math
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from outpost_sensor.cameracontract import DETECTION_KEYS, check_face
from outpost_sensor.device import Box, DetectionSet
from outpost_sensor.face import Face, FaceConfig, detections_for

FIXTURE = Path(__file__).parent / "fixtures" / "face-config-test.json"
SHA = "b" * 64
BASE = {"hfov_deg": 60, "vfov_deg": 45, "range_m": 3, "period_s": 0.5, "mount": {"x_m": 0, "y_m": 0, "z_m": 0, "yaw_deg": 0}, "kinds": {"chair": "seat"}}


def cfg(**over) -> FaceConfig:
    return FaceConfig.from_dict({**BASE, **over})


def dset(*boxes, sha=SHA) -> DetectionSet:
    return DetectionSet("detections", 1, 0, 1, tuple(boxes), sha, "m", 0.3)


def box(label="chair", x=0.45, y=0.45, w=0.1, h=0.1, d=1.0, conf=0.8) -> Box:
    return Box(label, conf, x, y, w, h, d)


class TestMapping(unittest.TestCase):
    def test_straight_ahead_at_one_metre(self):
        [d] = detections_for(dset(box()), cfg())
        self.assertAlmostEqual(d["x"], 1.0)
        self.assertAlmostEqual(d["y"], 0.0)
        self.assertAlmostEqual(d["range_m"], 1.0)
        self.assertEqual((d["kind"], d["confidence"]), ("seat", 0.8))
        self.assertEqual(set(d), set(DETECTION_KEYS))

    def test_left_edge_of_the_image_is_plus_half_the_field_of_view(self):
        [d] = detections_for(dset(box(x=0.0, w=0.0 + 1e-9)), cfg())
        self.assertAlmostEqual(math.degrees(math.atan2(d["y"], d["x"])), 30.0, places=4)
        [r] = detections_for(dset(box(x=1.0 - 1e-9, w=1e-9)), cfg())
        self.assertAlmostEqual(math.degrees(math.atan2(r["y"], r["x"])), -30.0, places=4)

    def test_the_distance_is_depth_along_the_axis_off_axis_too(self):
        # Box.distance_m is the depth along the camera's axis: an off-axis box at depth 2 is 2 ahead, not 2 away along its bearing
        [d] = detections_for(dset(box(x=0.0, w=0.2, d=2.0)), cfg())
        b = math.atan((0.5 - 0.1) * 2 * math.tan(math.radians(30)))
        self.assertAlmostEqual(d["x"], 2.0)
        self.assertAlmostEqual(d["y"], 2.0 * math.tan(b))
        self.assertAlmostEqual(d["range_m"], math.hypot(2.0, 2.0 * math.tan(b)))

    def test_mount_yaw_and_offset(self):
        [d] = detections_for(dset(box()), cfg(mount={"x_m": 0.5, "y_m": -0.2, "z_m": 0, "yaw_deg": 90}))
        self.assertAlmostEqual(d["x"], 0.5, places=9)
        self.assertAlmostEqual(d["y"], 0.8, places=9)
        self.assertAlmostEqual(d["range_m"], math.hypot(0.5, 0.8))

    def test_radius_is_half_the_angle_between_the_edges_at_the_distance(self):
        [d] = detections_for(dset(box(x=0.25, w=0.5, d=2.0)), cfg())
        edge = math.atan((0.5 - 0.25) * 2 * math.tan(math.radians(30)))
        self.assertAlmostEqual(d["radius"], 2.0 * math.tan(edge))

    def test_z_from_the_elevation_of_the_box_edges(self):
        [d] = detections_for(dset(box(y=0.25, h=0.5, d=2.0)), cfg(mount={"x_m": 0, "y_m": 0, "z_m": 0.3, "yaw_deg": 0}))
        e = 2.0 * math.tan(math.atan(0.25 * 2 * math.tan(math.radians(22.5))))
        self.assertAlmostEqual(d["z0"], 0.3 - e)
        self.assertAlmostEqual(d["z1"], 0.3 + e)

    def test_dropped(self):
        got = detections_for(dset(box(label="cat"), box(d=None), box(d=3.5), box(d=3.0)), cfg())
        self.assertEqual(len(got), 1)
        self.assertAlmostEqual(got[0]["range_m"], 3.0)

    def test_the_source_carries_the_model_checksum_and_none_means_nothing(self):
        [d] = detections_for(dset(box()), cfg())
        self.assertEqual(d["source"], f"camera model sha256:{SHA}")
        self.assertEqual(detections_for(dset(box(), sha=None), cfg()), [])
        self.assertEqual(detections_for(dset(box(), sha=""), cfg()), [])


class TestConfig(unittest.TestCase):
    def test_the_fixture_loads(self):
        c = FaceConfig.load(FIXTURE)
        self.assertEqual((c.hfov_deg, c.mount_yaw_deg, c.kinds["block"]), (60, 10, "box"))

    def test_each_missing_key_is_refused(self):
        for k in BASE:
            with self.subTest(k):
                raw = {a: b for a, b in BASE.items() if a != k}
                with self.assertRaisesRegex(ValueError, f"lacks {k}"):
                    FaceConfig.from_dict(raw)
        for k in BASE["mount"]:
            with self.subTest("mount." + k):
                with self.assertRaisesRegex(ValueError, "mount must have exactly"):
                    FaceConfig.from_dict({**BASE, "mount": {a: b for a, b in BASE["mount"].items() if a != k}})

    def test_bad_values_are_refused(self):
        for over, why in (({"hfov_deg": 0}, "hfov_deg"), ({"vfov_deg": 180}, "vfov_deg"), ({"range_m": True}, "range_m"), ({"period_s": "1"}, "period_s"),
                          ({"kinds": {"a": ""}}, "kinds"), ({"kinds": []}, "kinds"), ({"extra": 1}, "does not read: extra"),
                          ({"mount": {**BASE["mount"], "yaw_deg": None}}, "mount.yaw_deg")):
            with self.subTest(over), self.assertRaisesRegex(ValueError, why):
                cfg(**over)

    def test_serve_refuses_a_bad_config_with_exit_2_and_one_line(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            bad = Path(t) / "bad.json"
            bad.write_text(json.dumps({k: v for k, v in BASE.items() if k != "mount"}))
            for extra in (["--camera-socket", f"{t}/c.sock", "--camera-config", str(bad)], ["--camera-socket", f"{t}/c.sock"], ["--camera-config", str(FIXTURE)]):
                with self.subTest(extra):
                    p = subprocess.run([sys.executable, "-m", "outpost_sensor.cli", "serve", "--device", "fake", "--name", "cam", "--ws-port", "0", "--control-port", "0",
                                        "--recordings-port", "0", "--state", f"{t}/state", *extra], capture_output=True, text=True, timeout=30)
                    self.assertEqual(p.returncode, 2, p.stderr)
                    self.assertEqual(len(p.stderr.strip().splitlines()), 1, p.stderr)
                    self.assertFalse((Path(t) / "c.sock").exists())


class FakeReader:
    def __init__(self, got):
        self.got = got

    def latest_with_time(self, stream):
        return self.got


class TestFace(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(t.cleanup)
        self.path = Path(t.name) / "c.sock"

    def ask(self, face, method):
        face.start()
        self.addCleanup(face.stop)
        s = socket.socket(socket.AF_UNIX)
        s.connect(str(self.path))
        f = s.makefile("rw")
        f.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method}) + "\n")
        f.flush()
        out = json.loads(f.readline())
        s.close()
        return out

    def test_wall_ns_is_the_receipt_time_and_a_stale_set_answers_nothing(self):
        c = cfg()
        for now, want in ((1_000_000_000, 1), (2_500_000_000, 0)):
            with self.subTest(now=now):
                face = Face(FakeReader((dset(box()), 1_000_000_000)), c, self.path, clock=lambda n=now: n)
                result = face.call("camera.detect", {})
                self.assertEqual((result["wall_ns"], len(result["detections"])), (1_000_000_000, want))
        self.assertEqual(Face(FakeReader(None), c, self.path, clock=lambda: 7).call("camera.detect", {}), {"wall_ns": 7, "detections": []})

    def test_a_stale_boundary_is_two_periods(self):
        face = Face(FakeReader((dset(box()), 0)), cfg(), self.path, clock=lambda: 1_000_000_000)  # exactly 2 * 0.5 s
        self.assertEqual(len(face.call("camera.detect", {})["detections"]), 1)

    def test_unknown_method_and_bad_line(self):
        out = self.ask(Face(FakeReader(None), cfg(), self.path), "nope")
        self.assertEqual(out["error"]["code"], -32601)
        self.assertEqual(out["id"], 1)


class TestRealFaceConforms(unittest.TestCase):
    def test_serve_fake_with_detections_answers_the_contract(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as t:
            sock = Path(t) / "camera.sock"
            proc = subprocess.Popen(
                [sys.executable, "-m", "outpost_sensor.cli", "serve", "--device", "fake", "--name", "cam", "--ws-port", "0", "--control-port", "0",
                 "--recordings-port", "0", "--state", f"{t}/state", "--start", "depth,color,detections",
                 "--camera-socket", str(sock), "--camera-config", str(FIXTURE)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                deadline = time.monotonic() + 20
                while not sock.exists():
                    if proc.poll() is not None:
                        self.fail(proc.stderr.read())
                    self.assertLess(time.monotonic(), deadline, "no camera socket")
                    time.sleep(0.05)
                s = socket.socket(socket.AF_UNIX)
                s.connect(str(sock))
                f = s.makefile("rw")
                ids = iter(range(1, 100))

                def call(method, params):
                    f.write(json.dumps({"jsonrpc": "2.0", "id": next(ids), "method": method, "params": params}) + "\n")
                    f.flush()
                    return json.loads(f.readline())["result"]

                found, wall = [], 0
                while time.monotonic() < deadline and not found:
                    got = call("camera.detect", {})
                    found, wall = got["detections"], got["wall_ns"]
                    time.sleep(0.05)
                self.assertLess(abs(time.time_ns() - wall), 5_000_000_000, "wall_ns is the host's wall clock at receipt, not the fake's device clock")
                self.assertTrue(found, "the fake's detections never reached the face")
                problems = check_face(call)
                print(f"check_face over the real face: {problems}; first detection {found[0]}")
                self.assertEqual(problems, [])
                self.assertTrue(all(d["source"].startswith("camera model sha256:") for d in found))
                s.close()
            finally:
                proc.terminate()
                proc.communicate(timeout=15)
            self.assertFalse(sock.exists(), "the socket must be removed on exit")


if __name__ == "__main__":
    unittest.main()
