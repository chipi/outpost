"""A deterministic fake camera, no hardware: the driver every test uses and CI runs.

Depth is a wall at a set distance with a hole (zeros) and seeded noise; colour is a gradient. A frame
depends only on its sequence number and the seed, so dropping a frame changes no other.

With `inference` (the default) it also runs a made-up detector: three boxes on the colour image, each with a distance from the depth image. The
"model" is `fake_model.bin`, a small committed file that is not a network; its sha256 is the model's identity, as a real model's archive's is.
"""

import hashlib
import time
from pathlib import Path

import numpy as np

from outpost_sensor.device import (
    DETECTION_ENCODING,
    Box,
    DetectionSet,
    Device,
    DeviceError,
    Driver,
    Frame,
    Identity,
    Intrinsics,
    Link,
    Setting,
    StreamMode,
    canonical_hash,
)

SERIAL = "FAKE0001"
MODEL_FILE = Path(__file__).with_name("fake_model.bin")
MODEL_SHA256 = hashlib.sha256(MODEL_FILE.read_bytes()).hexdigest()
MODEL_NAME = "fake-detector"
MODEL_CLASSES = ["block", "disc"]
# class, confidence at sequence 0, left edge, top, width, height (fractions). The disc lies in the depth hole, so it has no distance; the others do.
FAKE_BOXES = (("block", 0.90, 0.45, 0.10, 0.30, 0.30), ("disc", 0.55, 0.15, 0.20, 0.20, 0.25), ("block", 0.30, 0.05, 0.60, 0.25, 0.30))


class FakeDevice(Device):
    def __init__(
        self,
        serial: str = SERIAL,
        width: int = 64,
        height: int = 48,
        fps: int = 30,
        wall_mm: int = 1000,
        hole: tuple[int, int, int, int] = (8, 8, 24, 24),  # x0, y0, x1, y1: depth 0 inside
        noise_mm: float = 2.0,
        seed: int = 7,
        drop: dict[str, set[int]] | None = None,  # stream -> sequence numbers never delivered
        realtime: bool = True,
        inference: bool = True,  # False: a camera that runs no model, and offers no detections stream
        threshold: float = 0.25,
        model_sha256: str | None = MODEL_SHA256,  # None makes a broken fake: a detections stream that does not name its model
        restart_jump: int = 0,  # a device whose counter goes on across a restart, this many numbers further: the reader must not call that a gap
    ):
        self.inference, self.threshold, self.model_sha256, self.restart_jump = inference, threshold, model_sha256, restart_jump
        self.serial = serial
        self.width, self.height, self.fps = width, height, fps
        self.wall_mm, self.hole, self.noise_mm, self.seed = wall_mm, hole, noise_mm, seed
        self.drop = {k: set(v) for k, v in (drop or {}).items()}
        self.realtime = realtime
        self._opened = False
        self._preset = "default"
        self._names: list[str] = []
        self._seq = 0
        self._next = 0  # how many sets this start has delivered; the sequence number is `_base` and this
        self._base = 0
        self._started = False
        self._pending: list[str] = []
        self._t0 = 0.0

    def open(self) -> None:
        self._opened = True

    def close(self) -> None:
        self.stop()
        self._opened = False

    def identity(self) -> Identity:
        return Identity("Fake", "FakeCam", self.serial, "1.0.0", "A", "fake-1")

    def link(self) -> Link:
        return Link("3.2", "fake-1-2", False)

    def calibration(self) -> tuple[dict, str]:
        cal = {
            "baseline_mm": 50.0,
            "depth": self.intrinsics("depth").to_dict(),
            "color": self.intrinsics("color").to_dict(),
        }
        return cal, canonical_hash(cal)

    def intrinsics(self, stream: str) -> Intrinsics:
        self.mode(stream)
        # the fake's own lens, made up and not zero, so a test sees them pass through: colour's a little different from depth's, and its R a small turn about y
        if stream == "color":
            return Intrinsics(self.width, self.height, 58.0, 58.0, self.width / 2 + 0.5, self.height / 2 - 0.5, "plumb_bob", (0.08, -0.15, 0.001, -0.002, 0.03),
                              (0.9999, 0.0, 0.0141, 0.0, 1.0, 0.0, -0.0141, 0.0, 0.9999))
        return Intrinsics(self.width, self.height, 60.0, 60.0, self.width / 2, self.height / 2, "plumb_bob", (0.12, -0.25, 0.0005, 0.0003, 0.07),
                          (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0))

    def streams(self) -> list[StreamMode]:
        modes = [
            StreamMode("depth", "depth_image", self.width, self.height, self.fps, "16UC1"),
            StreamMode("color", "image", self.width, self.height, self.fps, "rgb8"),
        ]
        if self.inference:
            modes.append(StreamMode("detections", "detections", self.width, self.height, self.fps, DETECTION_ENCODING, image="color"))
        return modes

    def capabilities(self) -> dict:
        # A passive stereo pair with no emitter, a colour camera with a fixed lens: the shape of the OAK-D Lite, on made-up numbers.
        caps = {
            "identity.maker": "Fake",
            "identity.model": "FakeCam",
            "identity.serial": self.serial,
            "identity.hardware_revision": "A",
            "link.kind": "usb3",
            "link.speed": "3.2",
            "link.port_path": "fake-1-2",
            "power.external": False,
            "firmware.version": "1.0.0",
            "firmware.updatable": False,
            "rate.modes_hz": [self.fps],
            "rate.set": False,
            "calibration.read": True,
            "calibration.write": False,
            "calibration.self": False,
            "depth.method": "passive_stereo",
            "depth.baseline_m": 0.05,
            "depth.where": "device",
            "emitter.present": False,
            "depth.preset": self._preset,
            "streams.color": True,
            "streams.infrared": False,
            "color.focus": "fixed",
            "color.shutter": "global",
            "exposure.auto": True,
            "imu.present": False,
            "compute.inference": self.inference,
        }
        if self.inference:
            caps.update({
                "model.name": MODEL_NAME,
                "model.classes": list(MODEL_CLASSES),
                "model.input_px": [self.width, self.height],
                "threshold": self.threshold,
                "compute.where": "host",
                "depth.per_box": True,
            })
            if self.model_sha256 is not None:
                caps["model.sha256"] = self.model_sha256
        return caps

    def settings(self) -> list[Setting]:
        out = [
            Setting(
                "fake.preset", "enum", self._preset, "How the fake trades depth noise against holes; changes nothing here.",
                "https://chipi.github.io/robotics-lab/", values=("default", "high_accuracy", "high_density"), term="depth.preset",
            ),
            Setting(
                "fake.noise_mm", "range", self.noise_mm, "The standard deviation of the depth noise the fake adds.",
                "https://chipi.github.io/robotics-lab/", unit="mm", minimum=0.0, maximum=10.0, step=0.5,
            ),
        ]
        if self.inference:
            out.append(Setting(
                "detections.threshold", "range", self.threshold, "The confidence below which the fake model drops a box.",
                "https://chipi.github.io/robotics-lab/", unit="fraction", minimum=0.0, maximum=1.0, step=0.05, term="threshold",
            ))
        return out

    def apply(self, values: dict) -> None:
        for name, value in values.items():
            if name == "fake.preset":
                self._preset = value
            elif name == "fake.noise_mm":
                self.noise_mm = float(value)
            elif name == "detections.threshold" and self.inference:
                self.threshold = float(value)
            else:
                raise DeviceError(f"no setting {name!r}")

    def start(self, names: list[str]) -> None:
        if not self._opened:
            raise DeviceError("device not open")
        for name in names:
            self.mode(name)
        self._names = list(names)
        self._base = self._seq + 1 + self.restart_jump if self._started and self.restart_jump else 0
        self._started = True
        self._next = 0
        self._pending = []
        self._t0 = time.monotonic()

    def stop(self) -> None:
        self._names = []
        self._pending = []

    def depth(self, sequence: int) -> np.ndarray:
        rng = np.random.default_rng([self.seed, sequence])
        noise = rng.normal(0.0, self.noise_mm, (self.height, self.width))
        out = np.rint(self.wall_mm + noise).astype("<u2")
        x0, y0, x1, y1 = self.hole
        out[y0:y1, x0:x1] = 0
        return out

    def color(self, sequence: int) -> np.ndarray:
        x = np.linspace(0, 255, self.width, dtype=np.uint8)
        out = np.empty((self.height, self.width, 3), np.uint8)
        out[..., 0] = x
        out[..., 1] = (sequence * 5) % 256
        out[..., 2] = np.linspace(0, 255, self.height, dtype=np.uint8)[:, None]
        return out

    def detections(self, sequence: int) -> tuple[Box, ...]:
        """The boxes of the made-up detector at or above the threshold; a box's distance is the median of the depth readings in it, or None when it holds none."""
        depth = self.depth(sequence)
        out = []
        for label, confidence, x, y, w, h in FAKE_BOXES:
            if x > 0.4:  # the first block drifts and its confidence wobbles, so a replay shows boxes that move
                x += 0.01 * (sequence % 10)
                confidence += 0.01 * (sequence % 5)
            confidence = round(confidence, 2)
            if confidence < self.threshold:
                continue
            x0, y0 = int(x * self.width), int(y * self.height)
            region = depth[y0:max(y0 + 1, int(np.ceil((y + h) * self.height))), x0:max(x0 + 1, int(np.ceil((x + w) * self.width)))]
            valid = region[region > 0]
            out.append(Box(label, confidence, x, y, w, h, round(float(np.median(valid)) / 1000, 3) if valid.size else None))
        return tuple(out)

    def read(self, timeout: float) -> Frame | DetectionSet | None:
        if not self._names:
            time.sleep(timeout)
            return None
        if not self._pending:
            if self.realtime:
                due = self._t0 + self._next / self.fps
                wait = due - time.monotonic()
                if wait > timeout:
                    time.sleep(timeout)
                    return None
                if wait > 0:
                    time.sleep(wait)
            seq, self._next = self._base + self._next, self._next + 1
            self._pending = [n for n in self._names if seq not in self.drop.get(n, ())]
            self._seq = seq
        if not self._pending:
            return self.read(timeout)
        name = self._pending.pop(0)
        if self.mode(name).kind == "detections":
            return DetectionSet(name, self._seq, int(self._seq * 1e9 / self.fps), self._seq, self.detections(self._seq), self.model_sha256, MODEL_NAME, self.threshold)
        data =self.depth(self._seq) if name == "depth" else self.color(self._seq)
        return Frame(name, self._seq, int(self._seq * 1e9 / self.fps), data, self.mode(name).encoding)


class FakeDriver(Driver):
    kinds = ("depth_image", "image", "detections")
    hardware = False

    def detect(self) -> list[FakeDevice]:
        return [FakeDevice()]
