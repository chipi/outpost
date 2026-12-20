"""The phone driver: a phone running an app that speaks the phone wire (apps/phone/WIRE.md, `outpost_sensor.phonewire`) is read over a WebSocket like a camera
over USB. The iPhone's app is `apps/iphone/` when it is built; until then the simulator in tests/phone_sim.py is the phone.

The device is reached at an address the operator gives, `--serial HOST:PORT`: discovery on the network is not in RFC-0046's amendment (it would need a new
dependency), so `list` shows none, and a device's `serial` is its address. The phone's clock is `device_ns`, the header's `t_ns`, unchanged.
"""

import json
import re
import time
from collections import deque
from contextlib import ExitStack

import numpy as np
from websockets.exceptions import ConnectionClosed, WebSocketException
from websockets.sync.client import connect

from outpost_sensor import phonewire
from outpost_sensor.device import (
    JPEG_ENCODING, SAMPLE_ENCODINGS, Device, DeviceError, Driver, Frame, Identity, ImuSample, Intrinsics, Link, PoseSample, StreamMode, canonical_hash,
)

CONNECT_S = 5.0  # how long the connection and the phone's hello may take
FIRST_S = 5.0  # how long `start` waits for the first message of each image stream it started: its intrinsics are in it
MAX_MESSAGE = 16 * 1024 * 1024  # the library's default is 1 MiB, which a full-size JPEG may pass
ADDRESS = re.compile(r"(?P<host>[A-Za-z0-9][A-Za-z0-9.-]*|\[[0-9A-Fa-f:.]+\]):(?P<port>[0-9]{1,5})")
IMAGES = ("color", "depth", "depth_confidence")  # the wire's image types: the streams that carry a size
MAKERS = {"ios": "Apple"}
STATUS_QUEUE = 16  # about 1 Hz, taken after every read: a reader that stalls this long has bigger trouble than a missing status line


class IPhoneDriver(Driver):
    kinds = ("depth_image", "image", "depth_confidence", "imu", "odometry")
    address_help = "a phone is reached at the address you give: --serial HOST:PORT (the driver does not look for phones on the network)"

    def detect(self) -> list:
        return []

    def device_at(self, serial: str) -> "IPhoneDevice":
        m = ADDRESS.fullmatch(serial)
        if m is None or not 0 < int(m["port"]) < 65536:
            raise ValueError(f"{serial!r} is not an address HOST:PORT")
        return IPhoneDevice(serial)


class IPhoneDevice(Device):
    intrinsics_on_start = True
    found_by = "named by the address it was started with (--serial); the driver does not look for phones, so this is the operator's word, not a discovery"

    def __init__(self, address: str):
        self.serial = address
        self._ws = None
        self._stack = ExitStack()  # websockets 17's `connect` is a context manager; a connection that lives across calls is entered on this stack
        self._hello: dict | None = None
        self._modes: dict[str, StreamMode] = {}
        self._active: set[str] = set()
        self._fresh: set[str] = set()  # started and not yet seen at seq 0: what arrives before is of the run before
        self._pending: deque = deque()
        self._k: dict[str, Intrinsics] = {}
        self._has_status = False  # the hello lists `status`: a phone that does not is not asked for it
        self._status_on = False
        self._status: dict | None = None  # the latest status message's header, for `telemetry`
        self._status_queue: deque = deque(maxlen=STATUS_QUEUE)  # every status message's header not yet taken by `status_messages`

    # ---- the connection
    def open(self) -> None:
        try:
            self._ws = self._stack.enter_context(connect(f"ws://{self.serial}", open_timeout=CONNECT_S, max_size=MAX_MESSAGE, compression=None))
        except (OSError, TimeoutError, WebSocketException) as exc:
            raise DeviceError(f"cannot connect to the phone at {self.serial}: {type(exc).__name__}: {exc}") from None
        try:
            raw = self._ws.recv(timeout=CONNECT_S)
            if not isinstance(raw, bytes):
                raise DeviceError(f"the phone at {self.serial} did not begin with a hello (it sent a text message)")
            try:
                header, _ = phonewire.unpack(raw)
            except ValueError as exc:
                raise DeviceError(f"the phone's hello is refused ({exc}); this driver reads wire {phonewire.WIRE}") from None
            if header["type"] != "hello":
                raise DeviceError(f"the phone at {self.serial} began with {header['type']!r}, not a hello")
        except (TimeoutError, ConnectionClosed) as exc:
            self.close()
            raise DeviceError(f"the phone at {self.serial} sent no hello: {type(exc).__name__}: {exc}") from None
        except DeviceError:
            self.close()
            raise
        self._hello = header
        # `status` is the phone's state, not a stream: it has no mode and no stats, is asked for with the first stream, and the reader publishes it on its own channel (`status_messages`)
        self._modes = {n: self._mode(n, info) for n, info in header["streams"].items() if n in phonewire.SAMPLES}
        self._has_status = self.offers_status = "status" in header["streams"]

    @staticmethod
    def _mode(name: str, info: dict) -> StreamMode:
        fps = max(1, round(info["hz"]))
        if name in IMAGES:
            encoding = {"color": JPEG_ENCODING, "depth": "16UC1", "depth_confidence": "mono8"}[name]
            kind = {"color": "image", "depth": "depth_image", "depth_confidence": "depth_confidence"}[name]
            return StreamMode(name, kind, info["width"], info["height"], fps, encoding)
        kind = "imu" if name == "imu" else "odometry"
        return StreamMode(name, kind, 0, 0, fps, SAMPLE_ENCODINGS[kind])

    def close(self) -> None:
        self._ws = None
        self._active, self._pending = set(), deque()
        self._status_queue.clear()
        try:
            self._stack.close()
        except Exception:
            pass  # a connection that is already gone has nothing to close

    def _need(self) -> dict:
        if self._hello is None:
            raise DeviceError("device not open")
        return self._hello

    def _send(self, verb: str, types: list[str]) -> None:
        if self._ws is None:
            raise DeviceError("the connection to the phone is closed: start the reader again")
        try:
            self._ws.send(json.dumps({verb: types}))
        except ConnectionClosed as exc:
            raise DeviceError(f"the phone closed the connection: {exc}") from None

    # ---- what it is
    def identity(self) -> Identity:
        h = self._need()
        return Identity(MAKERS.get(h["platform"], h["platform"]), h["model"], self.serial, h["os"], "", f"{h['platform']} app {h['app']}, phone wire {phonewire.WIRE}")

    def link(self) -> Link:
        self._need()
        return Link(None, None, None, "network", self.serial)

    def calibration(self) -> tuple[dict, str]:
        # a phone has no factory calibration to read: the lens is in each image message and is published as it arrives (`intrinsics`). Empty, as the RPLIDAR's is, so the
        # Workshop records none and its stale check does not compare a hash of nothing
        self._need()
        return {}, canonical_hash({})

    def intrinsics(self, stream: str) -> Intrinsics | None:
        return self._k.get(stream)

    def streams(self) -> list[StreamMode]:
        self._need()
        return [self._modes[n] for n in phonewire.STARTABLE if n in self._modes]

    def capabilities(self) -> dict:
        h = self._need()
        caps = {"identity.maker": MAKERS.get(h["platform"], h["platform"]), "identity.model": h["model"], "identity.serial": self.serial, "firmware.version": h["os"]}
        if "depth_confidence" in self._modes:
            caps["depth.confidence"] = True
        if "imu" in self._modes:
            caps["imu.rate_hz"] = h["streams"]["imu"]["hz"]
        if "pose" in self._modes:
            caps.update({"odometry.source": "visual", "odometry.rate_hz": h["streams"]["pose"]["hz"]})
        return caps

    def settings(self) -> list:
        return []

    def telemetry(self) -> dict | None:
        """The phone's own state as its latest `status` message gave it (WIRE.md), or None before one arrives or while no stream runs. Not a stream: `streams.list` shows
        it, and `status_messages` hands every message to the reader for the `/<name>/phone_status` channel (ADR-0042's amendment of 2026-12-20)."""
        return None if self._status is None else {"phone_status": {k: v for k, v in self._status.items() if k not in ("type", "seq")}}

    def status_messages(self) -> list[dict]:
        out = list(self._status_queue)
        self._status_queue.clear()
        return out

    # ---- the streams
    def start(self, names: list[str], modes: dict[str, StreamMode] | None = None) -> None:
        self._need()
        for n in names:
            self.mode(n)
        want = set(names)
        drop, add = sorted(self._active - want), sorted(want - self._active)
        ask_status = self._has_status and bool(want)  # on while any stream is
        if self._status_on and not ask_status:
            drop, self._status = [*drop, "status"], None
            self._status_queue.clear()
        if drop:
            self._send("stop", drop)
        self._active = want
        self._pending = deque(m for m in self._pending if m.stream in want)
        if add or (ask_status and not self._status_on):
            self._fresh |= set(add)
            self._send("start", add + (["status"] if ask_status and not self._status_on else []))
        self._status_on = ask_status
        needed = {n for n in add if n in ("color", "depth")}  # the intrinsics are in an image's first message: they are known when start returns
        deadline = time.monotonic() + FIRST_S
        while not needed <= self._k.keys() | {n for n in needed if any(m.stream == n for m in self._pending)}:
            item = self._next(deadline - time.monotonic())
            if item is None:
                raise DeviceError(f"no {sorted(needed - self._k.keys())} from the phone within {FIRST_S:g} s of the start")
            self._pending.append(item)

    def stop(self) -> None:
        active, self._active, self._pending, self._fresh = sorted(self._active), set(), deque(), set()
        if self._status_on:
            active, self._status_on, self._status = [*active, "status"], False, None
            self._status_queue.clear()
        if active and self._ws is not None:
            try:
                self._ws.send(json.dumps({"stop": active}))
            except (ConnectionClosed, OSError):
                pass  # a connection that is gone has stopped what it was sending

    def read(self, timeout: float):
        if self._pending:
            return self._pending.popleft()
        if not self._active:
            time.sleep(timeout)
            return None
        return self._next(timeout)

    def _next(self, timeout: float):
        """The next message of a started stream within `timeout` seconds, or None; messages of other streams and of the run before are dropped."""
        if self._ws is None:
            raise DeviceError("the connection to the phone is closed: start the reader again")
        deadline = time.monotonic() + timeout
        while True:
            try:
                raw = self._ws.recv(timeout=max(0.0, deadline - time.monotonic()))
            except TimeoutError:
                return None
            except ConnectionClosed as exc:
                raise DeviceError(f"the phone closed the connection: {exc}") from None
            item = self._take(raw)
            if item is not None:
                return item
            if time.monotonic() >= deadline:
                return None

    def _take(self, raw):
        if isinstance(raw, str):
            try:
                error = json.loads(raw).get("error")
            except (json.JSONDecodeError, AttributeError):
                error = None
            raise DeviceError(f"the phone refused: {error}" if error else f"the phone sent a text message that is not an error: {raw[:100]!r}")
        try:
            header, payload = phonewire.unpack(raw)
        except ValueError as exc:
            raise DeviceError(f"the phone sent a message that breaks the wire: {exc}") from None
        name = header["type"]
        if name == "status":
            if self._status_on:
                self._status = header
                self._status_queue.append(header)
            return None
        if name not in self._active:
            return None
        if name in self._fresh:
            if header["seq"] != 0:
                return None
            self._fresh.discard(name)
        return self._convert(name, header, payload)

    def _convert(self, name: str, h: dict, payload: bytes):
        seq, t = h["seq"], h["t_ns"]
        if name == "imu":
            return ImuSample(name, seq, t, tuple(h["accel_mps2"]), tuple(h["gyro_rps"]), None if h["mag_ut"] is None else tuple(h["mag_ut"]),
                             None if h["attitude_q"] is None else tuple(h["attitude_q"]))
        if name == "pose":
            return PoseSample(name, seq, t, tuple(h["transform"]), h["tracking"], h.get("reason"))
        mode = self._modes[name]
        if (h["width"], h["height"]) != (mode.width, mode.height):
            raise DeviceError(f"the phone sent a {name} of {h['width']} x {h['height']}; its hello said {mode.width} x {mode.height}")
        if name != "depth_confidence":
            self._k[name] = Intrinsics(h["width"], h["height"], h["fx"], h["fy"], h["cx"], h["cy"])
        if name == "color":
            return Frame(name, seq, t, np.frombuffer(payload, np.uint8), JPEG_ENCODING)
        if name == "depth":
            return Frame(name, seq, t, np.frombuffer(payload, "<u2").reshape(h["height"], h["width"]), "16UC1")
        return Frame(name, seq, t, np.frombuffer(payload, np.uint8).reshape(h["height"], h["width"]), "mono8")
