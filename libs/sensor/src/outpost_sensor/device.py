"""The driver interface. A driver is one camera family's maker SDK behind these methods; the reader
never touches an SDK. Frames come out by `read`, so a driver's own threads and queues stay inside it.

`DRIVER_API` is the interface's version: a driver declares the one it implements and the registry
refuses any other. The kinds and encodings below are what the browser face knows how to publish."""

import hashlib
import importlib
import json
from dataclasses import dataclass, asdict

import numpy as np

DRIVER_API = 1

KINDS = ("depth_image", "image")  # a stream's kind: a 16-bit depth image in mm, a colour image
# encoding -> (numpy dtype, channels); the frame's array is height x width (1 channel) or x channels
ENCODINGS = {"16UC1": ("<u2", 1), "rgb8": ("u1", 3)}


class DeviceError(Exception):
    """The device refused or failed: no such stream, not open, the SDK raised."""


@dataclass(frozen=True)
class Identity:
    maker: str
    model: str
    serial: str
    firmware: str
    hardware_revision: str
    sdk: str  # the maker SDK's version: a session records it (WORKSHOP-FROM-THE-VIEWERS R3)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Link:
    usb_speed: str | None  # the maker's own word: "3.2", "SUPER", "HIGH"
    port_path: str | None
    through_hub: bool | None  # None when the port path cannot say

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class StreamMode:
    name: str  # the channel's last segment, e.g. "depth" or "color"
    kind: str  # one of KINDS
    width: int
    height: int
    fps: int
    encoding: str  # "16UC1" (millimetres) or "rgb8"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Frame:
    stream: str
    sequence: int  # the device's own frame number: a gap is a drop
    device_ns: int  # the device's clock, not the host's
    data: np.ndarray
    encoding: str


@dataclass(frozen=True)
class Intrinsics:
    width: int
    height: int
    fx: float
    fy: float
    cx: float
    cy: float


def canonical_hash(calibration: dict) -> str:
    """sha256 of the calibration as sorted-key, compact JSON: the same device gives the same hash."""
    text = json.dumps(calibration, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


class Driver:
    """What a driver package registers under the entry-point group `outpost_sensor.drivers`: this
    class, or a subclass, named by the entry point. It carries no SDK import at module level."""

    api = DRIVER_API
    kinds: tuple[str, ...] = ()
    sdk: str | None = None  # the module the driver needs, imported to know it is installed
    hardware = True  # False for a driver that is not a real camera (the fake): `list` skips it unless asked

    def check(self) -> None:
        """Raise ImportError when the SDK is not installed."""
        if self.sdk:
            importlib.import_module(self.sdk)

    def detect(self) -> list["Device"]:
        """The devices plugged in, not yet opened; each has a `serial`."""
        raise NotImplementedError


class Device:
    """One camera, with a `serial` known before it is opened. `open` and `close` hold the USB device;
    `start` and `stop` run named streams."""

    def open(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError

    def identity(self) -> Identity:
        raise NotImplementedError

    def link(self) -> Link:
        raise NotImplementedError

    def calibration(self) -> tuple[dict, str]:
        """The device's calibration and the sha256 of its canonical JSON."""
        raise NotImplementedError

    def intrinsics(self, stream: str) -> Intrinsics | None:
        """The stream's pinhole intrinsics, or None when the device does not report them."""
        return None

    def streams(self) -> list[StreamMode]:
        raise NotImplementedError

    def start(self, names: list[str]) -> None:
        """Run only these streams (WORKSHOP-FROM-THE-VIEWERS R8); a second call replaces the set."""
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError

    def read(self, timeout: float) -> Frame | None:
        """The next frame of any started stream, or None after `timeout` seconds."""
        raise NotImplementedError

    def mode(self, name: str) -> StreamMode:
        for mode in self.streams():
            if mode.name == name:
                return mode
        raise DeviceError(f"no stream {name!r}; the device offers {[m.name for m in self.streams()]}")
