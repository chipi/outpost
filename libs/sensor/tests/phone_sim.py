"""A phone simulator: a WebSocket server that speaks apps/phone/WIRE.md exactly, with synthetic data
(a moving pattern as JPEG, a depth ramp, an IMU at 100 Hz, a pose circling). The phone's clock is
its own monotonic origin, not the reader's, as on a real phone."""

import io
import json
import math
import struct
import threading
import time

from PIL import Image
from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

from outpost_sensor import phonewire

COLOR = (64, 48)
DEPTH = (32, 24)
TICK = 0.01  # the IMU's 100 Hz; the others run on multiples of it
EVERY = {"color": 3, "depth": 3, "imu": 1, "pose": 2}  # depth_confidence rides with depth
STREAMS = {
    "color": {"width": COLOR[0], "height": COLOR[1], "hz": 33},
    "depth": {"width": DEPTH[0], "height": DEPTH[1], "hz": 33},
    "depth_confidence": {"width": DEPTH[0], "height": DEPTH[1], "hz": 33},
    "imu": {"hz": 100},
    "pose": {"hz": 50},
}


def intrinsics(size):
    return {"fx": 1.2 * size[0], "fy": 1.2 * size[0], "cx": size[0] / 2, "cy": size[1] / 2}


def jpeg(step: int) -> bytes:
    img = Image.new("RGB", COLOR)
    px = img.load()
    for x in range(COLOR[0]):
        for y in range(COLOR[1]):
            px[x, y] = ((x + step * 2) % 64 * 4, y * 5 % 256, (x + y + step) % 64 * 4)
    out = io.BytesIO()
    img.save(out, "JPEG")
    return out.getvalue()


class PhoneSim:
    """`with PhoneSim() as sim:` then connect to `sim.port` on 127.0.0.1."""

    def __init__(self, tracking: str = "normal", reason: str | None = None):
        self.tracking, self.reason = tracking, reason  # the pose's tracking state, for a test of a phone that has lost it
        self._open: list = []
        self._t0 = time.monotonic_ns() - 5_000_000_000  # an uptime that is not zero
        self._server = serve(self._handle, "127.0.0.1", 0)
        self.port = self._server.socket.getsockname()[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._server.shutdown()
        self._thread.join(5)

    def drop(self) -> None:
        """Close every open connection, as a phone that went out of range or whose app was killed does."""
        for ws in list(self._open):
            ws.close()

    def _now(self) -> int:
        return time.monotonic_ns() - self._t0

    def _handle(self, ws) -> None:
        self._open.append(ws)
        seq: dict[str, int] = {}
        started: set[str] = set()

        def send(header: dict, payload: bytes = b"") -> None:
            t = header["type"]
            header = {**header, "seq": seq.get(t, 0)}
            seq[t] = header["seq"] + 1
            ws.send(phonewire.pack(header, payload))

        send({"type": "hello", "t_ns": self._now(), "wire": phonewire.WIRE, "platform": "ios", "model": "iPhone16,1 (sim)",
              "os": "18.2", "app": "phone_sim", "streams": STREAMS})
        tick = 0
        try:
            while True:
                try:
                    self._control(ws, ws.recv(timeout=0), started, seq)
                except TimeoutError:
                    pass
                self._emit(send, started, tick)
                time.sleep(TICK)
                tick += 1
        except ConnectionClosed:
            return
        finally:
            self._open.remove(ws)

    @staticmethod
    def _control(ws, message, started: set, seq: dict) -> None:
        try:
            if not isinstance(message, str):
                raise ValueError("control: expected a text message")
            verb, types = phonewire.control(message)
        except ValueError as e:
            ws.send(json.dumps({"error": str(e)}))
            return
        for t in types:
            if verb == "start":
                if t not in started:
                    seq[t] = 0
                started.add(t)
            else:
                started.discard(t)

    def _emit(self, send, started: set, tick: int) -> None:
        t_ns = self._now()
        if "imu" in started:
            a = tick * TICK * 2 * math.pi / 4
            send({"type": "imu", "t_ns": t_ns, "accel_mps2": [0.1 * math.sin(a), 0.1 * math.cos(a), -9.81],
                  "gyro_rps": [0.0, 0.0, 0.5], "mag_ut": [20.0, 5.0, -40.0], "attitude_q": [0.0, 0.0, math.sin(a / 2), math.cos(a / 2)]})
        if tick % EVERY["color"] == 0 and "color" in started:
            send({"type": "color", "t_ns": t_ns, "width": COLOR[0], "height": COLOR[1], **intrinsics(COLOR)}, jpeg(tick))
        if tick % EVERY["depth"] == 0:
            if "depth" in started:
                ramp = b"".join(struct.pack("<H", 500 + 20 * x + 5 * (tick % 20)) for _ in range(DEPTH[1]) for x in range(DEPTH[0]))
                send({"type": "depth", "t_ns": t_ns, "width": DEPTH[0], "height": DEPTH[1], **intrinsics(DEPTH)}, ramp)
            if "depth_confidence" in started:
                conf = bytes(2 if x > 4 else 0 for _ in range(DEPTH[1]) for x in range(DEPTH[0]))
                send({"type": "depth_confidence", "t_ns": t_ns, "width": DEPTH[0], "height": DEPTH[1]}, conf)
        if tick % EVERY["pose"] == 0 and "pose" in started:
            a = tick * TICK * 2 * math.pi / 8  # a circle of 0.5 m, 8 s a lap
            x, z = 0.5 * math.cos(a), 0.5 * math.sin(a)
            send({"type": "pose", "t_ns": t_ns, "transform": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, 0.0, z, 1],
                  "tracking": self.tracking, "reason": self.reason})
