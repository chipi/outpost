"""What the perception tests share: a stand-in for the face's image socket (RFC-0053 4.3, 4.6: "tests use a stub image face until then"), the gateway's fake provider on 127.0.0.1 (the only model
anything here calls), and the profile fixture (the EV3 base with a simulated depth camera and a perception block). Nothing here starts a simulator, a render or a real model."""

import base64
import json
import os
import socketserver
import struct
import sys
import tempfile
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "libs" / "modelgate" / "tests"))      # the gateway's own fakes: fakes.FakeProvider, fakes.chat, fakes.registry
sys.path.insert(0, str(REPO / "libs" / "runfile" / "tests"))        # helpers.Checks

import fakes  # noqa: E402,F401
from helpers import Checks  # noqa: E402,F401
from runfile.scratch import scratch_root  # noqa: E402

PROFILE = Path(__file__).resolve().parent / "fixtures" / "ev3-base-oak.profile.json"
T0 = 1_798_200_000 * 10**9
WIDTH, HEIGHT = 640, 480
INTRINSICS = {"fx": 465.6, "fy": 465.6, "cx": 320.0, "cy": 240.0, "width": WIDTH, "height": HEIGHT}     # RFC-0053 4.3: hfov 69 degrees at 640x480 (fx = fy = 240 / tan(27.27 deg) = 465.6)
PNG = b"\x89PNG\r\n\x1a\nfake-png-bytes"        # the gateway is given the face's own bytes and never decodes them


def scratch(prefix: str) -> Path:
    return Path(tempfile.mkdtemp(prefix=prefix, dir=scratch_root()))


class Face:
    """A face's image socket: `hello` and `camera.image` on a Unix socket, newline JSON-RPC. `depth_mm`: one value for every pixel (0 is no return), or None for a frame with no depth; `unavailable`:
    a reason the face answers instead of a frame; `origin`: the frame's; `data`: the picture's bytes; `calls`: the `camera.image` calls so far."""

    def __init__(self, path, depth_mm=500, unavailable=None, origin="sim", contract=2, clock=None, data=PNG):
        self.path, self.depth_mm, self.unavailable, self.origin, self.contract = Path(path), depth_mm, unavailable, origin, contract
        self.data = data
        self.calls, self.clock = 0, clock or (lambda n: T0 + n * 3_000_000_000)
        face = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                for line in self.rfile:
                    call = json.loads(line)
                    self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": call["id"], "result": face.answer(call["method"])}) + "\n").encode())
                    self.wfile.flush()

        class Server(socketserver.ThreadingUnixStreamServer):
            daemon_threads = True

        self.server = Server(str(self.path), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, method):
        if method == "hello":
            return {"name": "outpost-image-face", "version": "0.0.0", "contract": self.contract, "methods": ["camera.image"]}
        if method != "camera.image":
            raise SystemExit(f"the stub face has no {method}")
        self.calls += 1
        if self.unavailable:
            return {"status": "unavailable", "reason": self.unavailable}
        frame = {"id": f"oak-{self.calls:06d}", "width": WIDTH, "height": HEIGHT, "encoding": "png", "data": base64.b64encode(self.data).decode(), "captured_at_ns": self.clock(self.calls),
                 "origin": self.origin}
        out = {"status": "answer", "frame": frame, "intrinsics": dict(INTRINSICS)}
        if self.depth_mm is not None:
            raw = struct.pack(f"<{WIDTH * HEIGHT}H", *([self.depth_mm] * (WIDTH * HEIGHT)))
            out["depth"] = {"width": WIDTH, "height": HEIGHT, "encoding": "uint16-mm", "data": base64.b64encode(raw).decode(), "impairment": {"applied": False, "preset": None}}
        return out

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.path.unlink(missing_ok=True)


def points(*items) -> str:
    """The model's text for `vision.point` (pixels, `coords="pixels"`): each item `(label, x, y)` or `(label, x, y, confidence)`."""
    return json.dumps([{"label": i[0], "point": [i[1], i[2]], **({"confidence": i[3]} if len(i) > 3 else {})} for i in items])


def env_without_secrets() -> dict:
    return {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "TMPDIR", "LANG")}
