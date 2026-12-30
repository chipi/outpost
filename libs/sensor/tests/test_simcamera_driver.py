"""The `simcamera` driver: a simulated robot's camera from the image face's socket, as a reader's `color` stream. Against a stand-in for the face; no simulator."""

import base64
import io
import json
import socketserver
import tempfile
import threading
import time
import unittest
from pathlib import Path

import numpy as np
from outpost_sensor import registry
from outpost_sensor.conformance import DriverConformance
from outpost_sensor.device import DeviceError
from outpost_sensor.drivers.simcamera import SimCameraDevice, SimCameraDriver
from outpost_sensor.reader import Reader
from PIL import Image
from runfile.navcontract import CAMERA_CONTRACT

from helpers import FoxgloveClient

W, H = 64, 48


class Face:
    """A stand-in for `outpost-runner image-face`: a red picture, counted; `reason` makes it unavailable."""

    def __init__(self, contract=CAMERA_CONTRACT):
        self.renders, self.reason, self.contract, self._dir = 0, None, contract, tempfile.TemporaryDirectory()
        self.path = str(Path(self._dir.name) / "r-image.sock")
        face = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                for line in self.rfile:
                    q = json.loads(line)
                    self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": q["id"], "result": face.answer(q["method"])}) + "\n").encode())

        self.server = socketserver.ThreadingUnixStreamServer(self.path, Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, method):
        if method == "hello":
            return {"name": "stand-in", "version": 1, "contract": self.contract, "methods": ["camera.image"]}
        self.renders += 1
        if self.reason:
            return {"status": "unavailable", "reason": self.reason}
        out = io.BytesIO()
        Image.new("RGB", (W, H), (200, 10, 20)).save(out, format="PNG")
        return {"status": "answer", "depth": None, "intrinsics": {"fx": 50.0, "fy": 50.0, "cx": 32.0, "cy": 24.0, "width": W, "height": H},
                "frame": {"id": f"cam-{self.renders:06d}", "width": W, "height": H, "encoding": "png", "data": base64.b64encode(out.getvalue()).decode(), "captured_at_ns": time.time_ns(), "origin": "sim"}}

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self._dir.cleanup()


class FaceCase(unittest.TestCase):
    def face(self, **kw) -> Face:
        f = Face(**kw)
        self.addCleanup(f.close)
        return f


class TestDriver(FaceCase):
    def test_it_is_registered_and_takes_a_sockets_path(self):
        self.assertIn("simcamera", registry.discover())
        d = SimCameraDriver()
        self.assertEqual((d.detect(), d.hardware, d.device_at("/x/r-image.sock").serial), ([], False, "/x/r-image.sock"))
        with self.assertRaises(ValueError):
            d.device_at("127.0.0.1:5000")

    def test_a_frame_is_the_faces_picture_with_its_size_time_and_intrinsics(self):
        d = SimCameraDevice(self.face().path)
        d.open()
        self.addCleanup(d.close)
        d.start(["color"])
        before = time.time_ns()
        f = d.read(1.0)
        self.assertEqual((f.stream, f.sequence, f.encoding, f.data.shape), ("color", 1, "rgb8", (H, W, 3)))
        self.assertTrue(np.all(f.data == (200, 10, 20)))
        self.assertGreaterEqual(f.device_ns, before)
        self.assertEqual((d.intrinsics("color").fx, d.intrinsics("color").width), (50.0, W))

    def test_a_face_that_cannot_render_now_gives_no_frame_and_the_next_turn_asks_again(self):
        face = self.face()
        d = SimCameraDevice(face.path, rate_hz=100)
        d.open()
        d.start(["color"])
        face.reason = "render_failed"
        self.assertIsNone(d.read(0.1))
        face.reason = None
        self.assertEqual(d.read(0.1).sequence, 1)

    def test_no_face_another_contract_or_no_picture_is_refused_at_open_with_the_reason(self):
        with self.assertRaisesRegex(DeviceError, "did not answer hello"):
            SimCameraDevice("/nowhere/r-image.sock").open()
        with self.assertRaisesRegex(DeviceError, "reads contract"):
            SimCameraDevice(self.face(contract=99).path).open()
        face = self.face()
        face.reason = "no_camera"
        with self.assertRaisesRegex(DeviceError, "gives no picture"):
            SimCameraDevice(face.path).open()


class TestThroughTheReader(FaceCase):
    def test_nothing_is_rendered_while_nobody_watches_and_a_watcher_gets_the_picture(self):
        face = self.face()
        r = Reader(SimCameraDevice(face.path, rate_hz=20), "cam", 0)
        self.addCleanup(r.close)
        self.assertEqual((r.active(), face.renders), (["color"], 1))        # the one at open, for the size
        time.sleep(0.5)
        self.assertEqual(face.renders, 1)
        client = FoxgloveClient(r.ws_port)
        client.subscribe("/cam/color")
        item = client.next(5.0)
        while item[0] != "data":
            item = client.next(5.0)
        self.assertEqual(item[1], "/cam/color")
        self.assertIn(b"\xff\xd8\xff", item[3])        # the reader's JPEG
        end = time.monotonic() + 5
        while face.renders < 4 and time.monotonic() < end:
            time.sleep(0.02)
        self.assertGreaterEqual(face.renders, 4)
        client.close()
        time.sleep(0.5)
        seen = face.renders
        time.sleep(0.5)
        self.assertEqual(face.renders, seen)
        self.assertIsNone(r.fault)


class TestConformance(FaceCase, DriverConformance):
    def make_device(self):
        return SimCameraDevice(self.face().path, rate_hz=30)


if __name__ == "__main__":
    unittest.main()
