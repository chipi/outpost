"""A deterministic fake camera, no hardware: the driver every test uses and CI runs.

Depth is a wall at a set distance with a hole (zeros) and seeded noise; colour is a gradient. A frame
depends only on its sequence number and the seed, so dropping a frame changes no other.
"""

import time

import numpy as np

from outpost_sensor.device import (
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
    ):
        self.serial = serial
        self.width, self.height, self.fps = width, height, fps
        self.wall_mm, self.hole, self.noise_mm, self.seed = wall_mm, hole, noise_mm, seed
        self.drop = {k: set(v) for k, v in (drop or {}).items()}
        self.realtime = realtime
        self._opened = False
        self._preset = "default"
        self._names: list[str] = []
        self._seq = 0
        self._next = 0  # the next sequence number of every started stream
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
            "depth": self.intrinsics("depth").__dict__,
            "color": self.intrinsics("color").__dict__,
        }
        return cal, canonical_hash(cal)

    def intrinsics(self, stream: str) -> Intrinsics:
        self.mode(stream)
        return Intrinsics(self.width, self.height, 60.0, 60.0, self.width / 2, self.height / 2)

    def streams(self) -> list[StreamMode]:
        return [
            StreamMode("depth", "depth_image", self.width, self.height, self.fps, "16UC1"),
            StreamMode("color", "image", self.width, self.height, self.fps, "rgb8"),
        ]

    def capabilities(self) -> dict:
        # A passive stereo pair with no emitter, a colour camera with a fixed lens: the shape of the OAK-D Lite, on made-up numbers.
        return {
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
            "compute.inference": False,
        }

    def settings(self) -> list[Setting]:
        return [
            Setting(
                "fake.preset", "enum", self._preset, "How the fake trades depth noise against holes; changes nothing here.",
                "https://chipi.github.io/robotics-lab/", values=("default", "high_accuracy", "high_density"), term="depth.preset",
            ),
            Setting(
                "fake.noise_mm", "range", self.noise_mm, "The standard deviation of the depth noise the fake adds.",
                "https://chipi.github.io/robotics-lab/", unit="mm", minimum=0.0, maximum=10.0, step=0.5,
            ),
        ]

    def apply(self, values: dict) -> None:
        for name, value in values.items():
            if name == "fake.preset":
                self._preset = value
            elif name == "fake.noise_mm":
                self.noise_mm = float(value)
            else:
                raise DeviceError(f"no setting {name!r}")

    def start(self, names: list[str]) -> None:
        if not self._opened:
            raise DeviceError("device not open")
        for name in names:
            self.mode(name)
        self._names = list(names)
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

    def read(self, timeout: float) -> Frame | None:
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
            seq, self._next = self._next, self._next + 1
            self._pending = [n for n in self._names if seq not in self.drop.get(n, ())]
            self._seq = seq
        if not self._pending:
            return self.read(timeout)
        name = self._pending.pop(0)
        data = self.depth(self._seq) if name == "depth" else self.color(self._seq)
        return Frame(name, self._seq, int(self._seq * 1e9 / self.fps), data, self.mode(name).encoding)


class FakeDriver(Driver):
    kinds = ("depth_image", "image")
    hardware = False

    def detect(self) -> list[FakeDevice]:
        return [FakeDevice()]
