"""The `simcamera` driver: a simulated robot's camera, read from the image face's Unix socket (`outpost-runner image-face`, `camera.image`, RFC-0053 4.3), so the page that shows a real
camera shows the simulated one the same way. The device is the socket, named by `--serial <path>`; its one stream is `color`.

The simulator renders at the call, inside the gate's lock, so a picture nobody looks at would cost the drive for nothing: `read` asks for one only while `watched("color")` says somebody
is subscribed (the reader sets it), and at most RATE_HZ times a second. It reads the picture alone. The face gives no pose and no truth (ADR-0022), and nothing goes back to it."""

import base64
import io
import json
import socket
import time

import numpy as np
from PIL import Image
from runfile.navcontract import CAMERA_CONTRACT

from outpost_sensor.device import Device, DeviceError, Driver, Frame, Identity, Intrinsics, Link, StreamMode, canonical_hash

METHOD = "camera.image"
RATE_HZ = 2          # chosen: the face gives at most 5 a second to all who ask, and the robot's own questions come first
MAX_AGE_MS = 500     # the render the robot's own view just made is taken when it is this young (one comes every 0.44 s while it drives), so watching takes none of its turns
TIMEOUT_S = 10.0     # as apps/perception's client of the same socket
STREAM = "color"


class SimCameraDriver(Driver):
    kinds = ("image",)
    sdk = None
    hardware = False
    address_help = "a simulated robot's camera is read from its image socket: --serial /path/to/<robot>-image.sock"

    def detect(self) -> list:
        return []

    def device_at(self, serial: str) -> "SimCameraDevice":
        if not serial.startswith("/"):
            raise ValueError(f"{serial!r} is not the absolute path of an image socket")
        return SimCameraDevice(serial)


class SimCameraDevice(Device):
    autostart = True       # watching changes nothing on the robot, and what nobody watches is not asked for
    found_by = "named by the image socket it was started with (--serial)"

    def __init__(self, path: str, rate_hz: float = RATE_HZ, timeout: float = TIMEOUT_S):
        self.serial, self.rate_hz, self.timeout = path, rate_hz, timeout
        self._mode = self._intrinsics = None
        self._active, self._sequence, self._next, self._version = False, 0, 0.0, ""

    def _call(self, method: str, **params) -> dict:
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(self.timeout)
                s.connect(self.serial)
                s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}) + "\n").encode())
                reply = json.loads(s.makefile("rb").readline())
            return reply["result"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise DeviceError(f"the image socket {self.serial} did not answer {method}: {type(exc).__name__}: {exc}") from None

    def _picture(self) -> tuple[dict, dict] | None:
        """(frame, intrinsics) of one render, or None when the face says it cannot give one now."""
        r = self._call(METHOD, max_age_ms=MAX_AGE_MS)
        return (r["frame"], r["intrinsics"]) if r.get("status") == "answer" else None

    def open(self) -> None:
        hello = self._call("hello")
        if hello.get("contract") != CAMERA_CONTRACT or METHOD not in (hello.get("methods") or ()):
            raise DeviceError(f"the image socket {self.serial} says {hello!r}: this driver reads contract {CAMERA_CONTRACT} with {METHOD}")
        got = self._picture()
        if got is None:
            raise DeviceError(f"the image socket {self.serial} gives no picture")
        frame, k = got
        self._version = str(hello.get("version") or "unknown")
        self._mode = StreamMode(STREAM, "image", frame["width"], frame["height"], RATE_HZ, "rgb8")
        self._intrinsics = Intrinsics(k["width"], k["height"], k["fx"], k["fy"], k["cx"], k["cy"])

    def close(self) -> None:
        self._mode, self._active = None, False

    def _need(self) -> StreamMode:
        if self._mode is None:
            raise DeviceError("device not open")
        return self._mode

    def identity(self) -> Identity:
        self._need()
        return Identity("Simulator", "camera", self.serial, self._version, "", "none")

    def link(self) -> Link:
        self._need()
        return Link(None, None, None)

    def calibration(self) -> tuple[dict, str]:
        self._need()
        return {}, canonical_hash({})

    def intrinsics(self, stream: str) -> Intrinsics | None:
        return self._intrinsics if stream == STREAM else None

    def streams(self) -> list[StreamMode]:
        return [self._need()]

    def capabilities(self) -> dict:
        self._need()
        return {"identity.maker": "Simulator", "identity.model": "camera"}

    def settings(self) -> list:
        return []

    def start(self, names: list[str], modes: dict | None = None) -> None:
        self._need()
        for n in names:
            self.mode(n)
        self._active, self._sequence, self._next = bool(names), 0, time.monotonic()

    def stop(self) -> None:
        self._active = False

    def read(self, timeout: float) -> Frame | None:
        self._need()
        wait = self._next - time.monotonic()
        if not self._active or not self.watched(STREAM) or wait > timeout:
            time.sleep(timeout)
            return None
        time.sleep(max(0.0, wait))
        self._next = time.monotonic() + 1.0 / self.rate_hz
        got = self._picture()
        if got is None:          # `render_failed`: a gate that is restarting for a placement; the next turn asks again
            return None
        frame = got[0]
        data = np.asarray(Image.open(io.BytesIO(base64.b64decode(frame["data"]))).convert("RGB"))
        self._sequence += 1
        return Frame(STREAM, self._sequence, int(frame["captured_at_ns"]), data, "rgb8")
