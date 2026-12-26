"""A deterministic fake camera, no hardware: the driver every test uses and CI runs.

Depth is a wall at a set distance with a hole (zeros) and seeded noise; colour is a gradient. A frame
depends only on its sequence number and the seed, so dropping a frame changes no other.

With `inference` (the default) it also runs a made-up detector: three boxes on the colour image, each with a distance from the depth image. The
"model" is `fake_model.bin`, a small committed file that is not a network; its sha256 is the model's identity, as a real model's archive's is.
"""

import hashlib
import json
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
    Dump,
    Frame,
    Identity,
    Intrinsics,
    Link,
    MakerFact,
    Setting,
    StreamMode,
    canonical_hash,
    with_maker_facts,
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
        model_px: tuple[int, int] | None = None,  # the made-up model's input picture size; three quarters of the colour image's by default (a real model's is not the camera's)
        exposure_us: float | None = 8000.0,  # the exposure time the fake gives each colour frame (the made-up scene's); None is a camera whose driver does not read one
        model_sha256: str | None = MODEL_SHA256,  # None makes a broken fake: a detections stream that does not name its model
        maker_facts: tuple[MakerFact, ...] = (),  # test data: a value from a maker's document, to see a capability's origin pass through; the fake itself declares none
        restart_jump: int = 0,  # a device whose counter goes on across a restart, this many numbers further: the reader must not call that a gap
        spatial: bool = False,  # True: each box that has a distance also has the position of its centre in the camera's frame (x_m, y_m, z_m), as the OAK's detector gives it; off by default
    ):
        self.inference, self.threshold, self.model_sha256, self.restart_jump = inference, threshold, model_sha256, restart_jump
        self.spatial = spatial
        self.exposure_us = exposure_us
        self.model_px = tuple(model_px) if model_px else (max(1, width * 3 // 4), max(1, height * 3 // 4))
        self.maker_facts = tuple(maker_facts)
        self.serial = serial
        self.width, self.height, self.fps = width, height, fps
        self.wall_mm, self.hole, self.noise_mm, self.seed = wall_mm, hole, noise_mm, seed
        self.drop = {k: set(v) for k, v in (drop or {}).items()}
        self.realtime = realtime
        self._opened = False
        self._preset = "default"
        # two modes for each of depth and colour (R8, R16): the constructor's size and rate, and half of both (the rate kept where it is odd). Detections
        # follow the colour image's.
        alt = (max(1, width // 2), max(1, height // 2), fps // 2 if fps % 2 == 0 and fps >= 2 else fps)
        self._available = {n: [StreamMode(n, k, width, height, fps, e), StreamMode(n, k, *alt, e)] for n, k, e in (("depth", "depth_image", "16UC1"), ("color", "image", "rgb8"))}
        if inference:   # the made-up model's input picture: one mode, off until a client switches it on
            self._available["model_input"] = [StreamMode("model_input", "image", *self.model_px, fps, "rgb8")]
        self._cur = {n: ms[0] for n, ms in self._available.items()}
        self._names: list[str] = []
        self._seq = 0
        self._next = 0  # how many sets this start has delivered; the sequence number is `_base` and this
        self._base = 0
        self._started = False
        self._pending: list[tuple[str, int]] = []
        self._clock = fps
        self._t0 = 0.0

    def open(self) -> None:
        self._opened = True

    def close(self) -> None:
        self.stop()
        self._opened = False

    def identity(self) -> Identity:
        return Identity("Fake", "FakeCam", self.serial, "1.0.0", "A", "fake-1")

    def link(self) -> Link:
        return Link("3.2", "fake-1-2", False, "usb")

    def calibration(self) -> tuple[dict, str]:
        cal = {
            "baseline_mm": 50.0,
            "depth": self.intrinsics("depth").to_dict(),
            "color": self.intrinsics("color").to_dict(),
        }
        return cal, canonical_hash(cal)

    def intrinsics(self, stream: str) -> Intrinsics:
        m = self.mode(stream)
        k = m.width / self.width  # the lens is the same at either size: its pixels scale
        # the fake's own lens, made up and not zero, so a test sees them pass through: colour's a little different from depth's, and its R a small turn about y
        if stream in ("color", "model_input"):   # the model picture is the colour camera's, taken to a smaller size
            return Intrinsics(m.width, m.height, 58.0 * k, 58.0 * k, m.width / 2 + 0.5 * k, m.height / 2 - 0.5 * k, "plumb_bob", (0.08, -0.15, 0.001, -0.002, 0.03),
                              (0.9999, 0.0, 0.0141, 0.0, 1.0, 0.0, -0.0141, 0.0, 0.9999))
        return Intrinsics(m.width, m.height, 60.0 * k, 60.0 * k, m.width / 2, m.height / 2, "plumb_bob", (0.12, -0.25, 0.0005, 0.0003, 0.07),
                          (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0))

    def streams(self) -> list[StreamMode]:
        depth, color = self._cur["depth"], self._cur["color"]
        modes = [depth, color]
        if self.inference:
            modes.append(StreamMode("detections", "detections", color.width, color.height, color.fps, DETECTION_ENCODING, image="color"))
            modes.append(self._cur["model_input"])   # the picture the made-up model reads: opt-in, off until switched on
        return modes

    def available_modes(self) -> dict[str, list[StreamMode]]:
        out = {n: list(ms) for n, ms in self._available.items()}
        if self.inference:
            out["detections"] = [self.streams()[2]]
        return out

    def capabilities(self) -> dict:
        return with_maker_facts(self._read_capabilities(), self.maker_facts)[0]

    def _read_capabilities(self) -> dict:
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
            "align.depth_to_color": "device",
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
                "model.input_px": list(self.model_px),
                "threshold": self.threshold,
                "compute.where": "host",
                "depth.per_box": True,
            })
            if self.model_sha256 is not None:
                caps["model.sha256"] = self.model_sha256
        return caps

    def capability_origins(self) -> dict:
        return with_maker_facts(self._read_capabilities(), self.maker_facts)[1]

    def settings_dump(self) -> Dump | None:
        """The fake's own "maker's dump": a small JSON of the made-up settings in force, in sorted compact form, so the same settings are the same bytes."""
        body = {"fake_dump_version": 1, "serial": self.serial, "preset": self._preset, "noise_mm": self.noise_mm, "threshold": self.threshold,
                "modes": {n: m.to_dict() for n, m in self._cur.items()}}
        return Dump(json.dumps(body, sort_keys=True, separators=(",", ":")).encode(), "fake-settings-json", f"{self.serial.lower()}-settings.json")

    def settings(self) -> list[Setting]:
        out = [
            Setting(
                "fake.preset", "enum", self._preset, "How the fake trades depth noise against holes; changes nothing here.",
                "https://chipi.github.io/outpost/", values=("default", "high_accuracy", "high_density"), term="depth.preset",
            ),
            Setting(
                "fake.noise_mm", "range", self.noise_mm, "The standard deviation of the depth noise the fake adds.",
                "https://chipi.github.io/outpost/", unit="mm", minimum=0.0, maximum=10.0, step=0.5,
            ),
        ]
        if self.inference:
            out.append(Setting(
                "detections.threshold", "range", self.threshold, "The confidence below which the fake model drops a box.",
                "https://chipi.github.io/outpost/", unit="fraction", minimum=0.0, maximum=1.0, step=0.05, term="threshold",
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

    def start(self, names: list[str], modes: dict[str, StreamMode] | None = None) -> None:
        if not self._opened:
            raise DeviceError("device not open")
        for name in names:
            self.mode(name)
        self._cur = {n: ms[0] for n, ms in self._available.items()}  # a stream not asked for a mode is in its default
        for n, m in (modes or {}).items():
            if n not in self._available or m not in self._available[n]:
                raise DeviceError(f"stream {n!r} has no mode {m}")
            self._cur[n] = m
        self._names = list(names)
        self._clock = max(self._fps_of(n) for n in names)  # the fastest running stream sets the pace; a slower one is every so many ticks
        self._base = self._seq + 1 + self.restart_jump if self._started and self.restart_jump else 0
        self._started = True
        self._next = 0
        self._pending = []
        self._t0 = time.monotonic()

    def _fps_of(self, name: str) -> int:
        return self._cur["color" if name == "detections" else name].fps

    def stop(self) -> None:
        self._names = []
        self._pending = []

    def depth(self, sequence: int, mode: StreamMode | None = None) -> np.ndarray:
        m = mode or self._cur["depth"]
        rng = np.random.default_rng([self.seed, sequence])
        noise = rng.normal(0.0, self.noise_mm, (m.height, m.width))
        out = np.rint(self.wall_mm + noise).astype("<u2")
        k = m.width / self.width
        x0, y0, x1, y1 = (int(round(v * k)) for v in self.hole)  # the hole is the same piece of the wall at either size
        out[y0:y1, x0:x1] = 0
        return out

    def color(self, sequence: int, mode: StreamMode | None = None) -> np.ndarray:
        m = mode or self._cur["color"]
        x = np.linspace(0, 255, m.width, dtype=np.uint8)
        out = np.empty((m.height, m.width, 3), np.uint8)
        out[..., 0] = x
        out[..., 1] = (sequence * 5) % 256
        out[..., 2] = np.linspace(0, 255, m.height, dtype=np.uint8)[:, None]
        return out

    def model_input(self, sequence: int) -> np.ndarray:
        """The picture the made-up model reads: the colour image of the sequence number taken to the model's input size by nearest neighbour (the corners are the image's corners)."""
        src = self.color(sequence)
        w, h = self.model_px
        return src[(np.arange(h) * src.shape[0]) // h][:, (np.arange(w) * src.shape[1]) // w]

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
            dh, dw = depth.shape
            x0, y0 = int(x * dw), int(y * dh)
            region = depth[y0:max(y0 + 1, int(np.ceil((y + h) * dh))), x0:max(x0 + 1, int(np.ceil((x + w) * dw)))]
            valid = region[region > 0]
            z = round(float(np.median(valid)) / 1000, 3) if valid.size else None
            pos = (None, None, None)
            if self.spatial and z is not None:   # the made-up depth is aligned to the colour camera, so its pixel (u, v) is the colour camera's: the pinhole of the colour intrinsics
                k = self.intrinsics("color")
                pos = tuple(round(v, 3) for v in (((x + w / 2) * k.width - k.cx) * z / k.fx, ((y + h / 2) * k.height - k.cy) * z / k.fy, z))
            out.append(Box(label, confidence, x, y, w, h, z, *pos))
        return tuple(sorted(out, key=lambda b: -b.confidence))  # the first is the best box (CONTRACT.md "Detections")

    def read(self, timeout: float) -> Frame | DetectionSet | None:
        if not self._names:
            time.sleep(timeout)
            return None
        if not self._pending:
            if self.realtime:
                due = self._t0 + self._next / self._clock
                wait = due - time.monotonic()
                if wait > timeout:
                    time.sleep(timeout)
                    return None
                if wait > 0:
                    time.sleep(wait)
            tick, self._next = self._next, self._next + 1
            self._seq = self._base + tick
            self._pending = []
            for n in self._names:
                every = max(1, round(self._clock / self._fps_of(n)))  # a stream at half the rate answers every second tick, with its own sequence numbers
                seq = self._base + tick // every
                if tick % every == 0 and seq not in self.drop.get(n, ()):
                    self._pending.append((n, seq))
        if not self._pending:
            return self.read(timeout)
        name, seq = self._pending.pop(0)
        mode = self.mode(name)
        if mode.kind == "detections":
            return DetectionSet(name, seq, int(seq * 1e9 / mode.fps), seq, self.detections(seq), self.model_sha256, MODEL_NAME, self.threshold)
        data = self.depth(seq) if name == "depth" else self.model_input(seq) if name == "model_input" else self.color(seq)
        return Frame(name, seq, int(seq * 1e9 / mode.fps), data, mode.encoding, self.exposure_us if name == "color" else None)


TOF_SERIAL = "FAKETOF1"


class FakeTofDevice(FakeDevice):
    """A fake time-of-flight sensor of the VL53L8CX's shape: one depth stream (a grid of zone distances in mm, 8 x 8 at 15 Hz or 4 x 4), no colour and no model. The scene is a wall at `wall_mm`
    with an object `near_mm` away over columns 3 and 4 of rows 2 to 4, and one zone that has no distance (0: the top left corner), the same in every frame but for the seeded noise. It
    gives each zone a distance and nothing else: no per-zone status, as a driver that read only the distances would (the Workshop's range-now bar says so). Test data; no hardware."""

    def __init__(self, serial: str = TOF_SERIAL, wall_mm: int = 1200, near_mm: int = 800, noise_mm: float = 2.0, **kw):
        super().__init__(serial=serial, width=8, height=8, fps=15, wall_mm=wall_mm, hole=(0, 0, 0, 0), noise_mm=noise_mm, inference=False, **kw)
        self.near_mm = near_mm

    def identity(self) -> Identity:
        return Identity("STMicroelectronics", "VL53L8CX", self.serial, "1.0.0", "A", "fake-tof-1")

    def calibration(self) -> tuple[dict, str]:
        return {}, canonical_hash({})   # a time-of-flight sensor has no factory calibration to read

    def intrinsics(self, stream: str):
        return None

    def streams(self) -> list[StreamMode]:
        return [self._cur["depth"]]

    def available_modes(self) -> dict[str, list[StreamMode]]:
        return {"depth": list(self._available["depth"])}

    def _read_capabilities(self) -> dict:
        caps = super()._read_capabilities()
        caps.pop("align.depth_to_color")   # a time-of-flight sensor has no colour camera to align to
        return {**caps, "identity.maker": "STMicroelectronics", "identity.model": "VL53L8CX", "streams.color": False, "link.kind": "usb2", "link.speed": "fake",
                "firmware.version": "1.0.0", "depth.where": "device", "depth.method": "dtof", "emitter.present": True}

    def depth(self, sequence: int, mode: StreamMode | None = None) -> np.ndarray:
        m = mode or self._cur["depth"]
        rng = np.random.default_rng([self.seed, sequence])
        k = m.width / self.width
        out = np.full((m.height, m.width), float(self.wall_mm))
        out[int(2 * k):int(5 * k), int(3 * k):int(5 * k)] = self.near_mm
        out += rng.normal(0.0, self.noise_mm, out.shape)
        out = np.rint(out).astype("<u2")
        out[0, 0] = 0
        return out


class FakeDriver(Driver):
    kinds = ("depth_image", "image", "detections")
    hardware = False

    def detect(self) -> list[FakeDevice]:
        return [FakeDevice()]
