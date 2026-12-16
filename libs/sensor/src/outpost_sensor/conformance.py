"""The driver conformance kit: what a driver must do to be accepted (CONTRACT.md). A driver author
subclasses `DriverConformance` in a test, gives it `make_device` (their device, or a fake of it) and
`driver` (the registered Driver), and runs it with unittest:

    class TestMine(DriverConformance):
        driver = MyDriver()
        def make_device(self):
            return MyDevice(...)

`check_device` is the same checks as a plain function that raises AssertionError."""

import re
import time
import unittest

import numpy as np

from outpost_sensor.device import (
    DETECTION_ENCODING, DRIVER_API, ENCODINGS, KINDS, DetectionSet, Device, Driver, Frame, Identity, Link, canonical_hash, check_detection_set, validate_settings,
)
from outpost_sensor.vocabulary import validate_capabilities


def check_driver(driver: Driver) -> None:
    assert driver.api == DRIVER_API, f"driver api {driver.api}, the reader speaks {DRIVER_API}"
    assert driver.kinds and set(driver.kinds) <= set(KINDS), f"kinds {driver.kinds} must be a non-empty subset of {KINDS}"


def _frames(device: Device, names: list[str], count: int, timeout: float) -> dict[str, list[Frame]]:
    got: dict[str, list[Frame]] = {n: [] for n in names}
    deadline = time.monotonic() + timeout
    while any(len(v) < count for v in got.values()):
        assert time.monotonic() < deadline, f"after {timeout} s the frames per stream are {({n: len(v) for n, v in got.items()})}, wanted {count}"
        frame = device.read(0.1)
        if frame is not None:
            assert frame.stream in got, f"a frame of stream {frame.stream!r}, which was not started"
            got[frame.stream].append(frame)
    return got


def check_device(device: Device, driver: Driver | None = None, frames: int = 5, timeout: float = 10.0) -> None:
    assert isinstance(device.serial, str) and device.serial, "the device has a serial before it is opened"
    device.open()
    try:
        ident = device.identity()
        assert isinstance(ident, Identity)
        for field in ("maker", "model", "serial", "firmware"):
            assert getattr(ident, field), f"identity.{field} is empty"
        assert isinstance(ident.hardware_revision, str) and isinstance(ident.sdk, str)
        assert ident.serial == device.serial, "identity.serial is the device's serial"

        for field in ("usb_vid", "usb_pid"):
            value = getattr(ident, field)
            assert value is None or (isinstance(value, str) and re.fullmatch(r"[0-9A-Fa-f]{4}", value)), f"identity.{field} is four hex digits or None, not {value!r}"

        link = device.link()
        assert isinstance(link, Link)
        assert link.usb_speed is None or isinstance(link.usb_speed, str)
        assert link.port_path is None or isinstance(link.port_path, str)
        assert link.through_hub is None or isinstance(link.through_hub, bool)

        cal, sha = device.calibration()
        assert isinstance(cal, dict) and re.fullmatch(r"[0-9a-f]{64}", sha), "calibration() is (dict, sha256 hex)"
        assert sha == canonical_hash(cal), "the hash is the sha256 of the calibration's canonical JSON"
        assert device.calibration()[1] == sha, "the hash is stable between reads"

        modes = device.streams()
        assert modes, "streams() offers at least one mode"
        assert len({m.name for m in modes}) == len(modes), "stream names are unique"
        for m in modes:
            assert m.kind in KINDS and (driver is None or m.kind in driver.kinds), f"stream {m.name}: kind {m.kind!r}"
            if m.kind == "detections":
                assert m.encoding == DETECTION_ENCODING, f"stream {m.name}: a detections stream's encoding is {DETECTION_ENCODING!r}, not {m.encoding!r}"
                image = next((o for o in modes if o.name == m.image), None)
                assert image is not None and image.kind == "image", f"stream {m.name}: image {m.image!r} is not a colour image stream of the device"
                assert (m.width, m.height) == (image.width, image.height), f"stream {m.name}: its size is its image's ({image.width} x {image.height})"
            else:
                assert m.encoding in ENCODINGS, f"stream {m.name}: encoding {m.encoding!r} is not one of {list(ENCODINGS)}"
            assert m.width > 0 and m.height > 0 and m.fps > 0

        kinds = sorted(driver.kinds if driver is not None else {m.kind for m in modes})
        caps = device.capabilities()
        try:
            validate_capabilities(caps, kinds)
            validate_settings(device.settings(), kinds)
        except ValueError as exc:
            raise AssertionError(f"the declaration breaks the vocabulary: {exc}") from None
        if "identity.serial" in caps:
            assert caps["identity.serial"] == device.serial, "capability identity.serial is the device's serial"

        if any(m.kind == "detections" for m in modes):
            assert caps.get("compute.inference") is True, "a detections stream needs the capability compute.inference"
            assert isinstance(caps.get("model.sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", caps["model.sha256"]), "a detections stream's device declares model.sha256 (AGENTS.md rule 7)"

        names = [m.name for m in modes]
        device.start(names)
        got = _frames(device, names, frames, timeout)
        for m in modes:
            seqs = [f.sequence for f in got[m.name]]
            assert all(b > a for a, b in zip(seqs, seqs[1:])), f"stream {m.name}: sequence numbers must increase, got {seqs}"
            times = [f.device_ns for f in got[m.name]]
            assert all(b >= a for a, b in zip(times, times[1:])), f"stream {m.name}: device timestamps must not go back"
            if m.kind == "detections":
                for f in got[m.name]:
                    assert isinstance(f, DetectionSet), f"stream {m.name}: a message is a DetectionSet, not {type(f).__name__}"
                    try:
                        check_detection_set(f)
                    except ValueError as exc:
                        raise AssertionError(f"stream {m.name}: {exc}") from None
                    assert f.model_sha256 == caps["model.sha256"], f"stream {m.name}: the messages name the model {f.model_sha256}, the capability model.sha256 is {caps['model.sha256']}"
                continue
            dtype, channels = ENCODINGS[m.encoding]
            for f in got[m.name]:
                shape = (m.height, m.width) if channels == 1 else (m.height, m.width, channels)
                assert isinstance(f.data, np.ndarray) and f.data.shape == shape, f"stream {m.name}: shape {getattr(f.data, 'shape', None)}, declared {shape}"
                assert f.data.dtype == np.dtype(dtype), f"stream {m.name}: dtype {f.data.dtype}, declared {np.dtype(dtype)}"
                assert f.encoding == m.encoding, f"stream {m.name}: encoding {f.encoding!r}, declared {m.encoding!r}"

        device.stop()
        assert device.read(0.2) is None, "after stop() no frame arrives"
        device.start(names[:1])  # stop() released the streams: the device starts again
        _frames(device, names[:1], 1, timeout)
        device.stop()
    finally:
        device.close()


class DriverConformance(unittest.TestCase):
    driver: Driver | None = None

    def make_device(self) -> Device:
        raise unittest.SkipTest("DriverConformance is a base: give it make_device")

    def test_driver_declaration(self):
        if self.driver is None:
            self.skipTest("no driver given")
        check_driver(self.driver)

    def test_device(self):
        check_device(self.make_device(), self.driver)
