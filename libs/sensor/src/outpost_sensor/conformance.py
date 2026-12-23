"""The driver conformance kit: what a driver must do to be accepted (CONTRACT.md). A driver author
subclasses `DriverConformance` in a test, gives it `make_device` (their device, or a fake of it) and
`driver` (the registered Driver), and runs it with unittest:

    class TestMine(DriverConformance):
        driver = MyDriver()
        def make_device(self):
            return MyDevice(...)

`check_device` is the same checks as a plain function that raises AssertionError at the first one that fails. `run_device_checks` is
the same checks all made, each recorded as PASS or FAIL with the value it saw and every value read printed beside them: it is what
`outpost-sensor check` runs against a real camera, so that one paste says what the driver's CHECK lines needed to know."""

import re
import time
import unittest
from dataclasses import dataclass

import numpy as np

from outpost_sensor.device import (
    DETECTION_ENCODING, DRIVER_API, ENCODINGS, JPEG_ENCODING, KINDS, READING_KINDS, SAMPLE_ENCODINGS, SCAN_ENCODING, SCAN_ROWS, TRACKING, DetectionSet, Device, Driver, Dump, Frame, Identity, ImuSample, Link,
    PoseSample, ReadingSample, base_kind, canonical_hash, check_detection_set, mode_encoding_ok, validate_available_modes, validate_origins, validate_settings,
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


@dataclass(frozen=True)
class Result:
    name: str
    ok: bool
    seen: str  # the raw value the check looked at
    why: str = ""  # the rule's words, when it failed


def _raw(value, limit: int = 400) -> str:
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + f"... ({len(text)} characters)"


class Run:
    """The checks of one device as they are made. Strict, the first failure raises AssertionError with the rule's words (`check_device`);
    otherwise every check is made and recorded, and `on_fact` and `on_result` hear each as it happens (a camera that hangs midway still
    leaves what came before)."""

    def __init__(self, strict: bool = False, on_fact=None, on_result=None):
        self.strict, self.on_fact, self.on_result = strict, on_fact, on_result
        self.results: list[Result] = []

    def fact(self, label: str, value) -> None:
        if self.on_fact:
            self.on_fact(label, value)

    def check(self, name: str, ok, seen, why: str | None = None) -> bool:
        result = Result(name, bool(ok), _raw(seen), "" if ok else (why or name))
        self.results.append(result)
        if self.on_result:
            self.on_result(result)
        if self.strict and not ok:
            raise AssertionError(why or name)
        return bool(ok)

    def section(self, name: str, fn) -> None:
        """Run a group of checks; an exception in one (the SDK raising, a device that answers nothing) is a FAIL of the group, and the next group runs."""
        if self.strict:
            return fn()
        try:
            fn()
        except Exception as exc:
            self.check(f"{name}: completes", False, f"{type(exc).__name__}: {exc}", f"{name}: {type(exc).__name__}: {exc}")

    @property
    def failed(self) -> list[Result]:
        return [r for r in self.results if not r.ok]


def run_device_checks(device: Device, driver: Driver | None = None, frames: int = 5, timeout: float = 10.0, streams: list[str] | None = None,
                      run: Run | None = None) -> Run:
    """Open the device, make every check, close it. `streams` limits the frames checks to these streams (all when None)."""
    run = run or Run()
    run.check("serial before open", isinstance(device.serial, str) and device.serial, device.serial, "the device has a serial before it is opened")
    try:
        device.open()
    except Exception as exc:
        if run.strict:
            raise
        run.check("open", False, f"{type(exc).__name__}: {exc}", f"the device did not open: {exc}")
        return run
    try:
        ident = device.identity()
        run.section("identity", lambda: _identity(run, device, ident))
        run.section("link", lambda: _link(run, device))
        calibration = {}
        run.section("calibration", lambda: calibration.update(sha=_calibration(run, device)))
        modes = []
        run.section("streams", lambda: modes.extend(_modes(run, device, driver)))
        caps = {}
        run.section("capabilities and settings", lambda: caps.update(_declaration(run, device, driver, modes)))
        if modes:
            run.section("frames", lambda: _stream_checks(run, device, modes, caps, frames, timeout, streams))
    finally:
        device.close()
    return run


def _identity(run: Run, device: Device, ident: Identity) -> None:
    run.fact("identity", ident.to_dict())
    run.check("identity is an Identity", isinstance(ident, Identity), ident)
    for field in ("maker", "model", "serial", "firmware"):
        run.check(f"identity.{field} is not empty", getattr(ident, field), getattr(ident, field), f"identity.{field} is empty")
    run.check("identity.hardware_revision and sdk are strings", isinstance(ident.hardware_revision, str) and isinstance(ident.sdk, str), (ident.hardware_revision, ident.sdk),
              "identity.hardware_revision and identity.sdk are strings")
    run.check("identity.serial is the device's serial", ident.serial == device.serial, (ident.serial, device.serial), "identity.serial is the device's serial")
    for field in ("usb_vid", "usb_pid"):
        value = getattr(ident, field)
        run.check(f"identity.{field} is four hex digits or None", value is None or (isinstance(value, str) and re.fullmatch(r"[0-9A-Fa-f]{4}", value)), value,
                  f"identity.{field} is four hex digits or None, not {value!r}")


def _link(run: Run, device: Device) -> None:
    link = device.link()
    run.fact("link", link.to_dict() if isinstance(link, Link) else link)
    run.check("link is a Link", isinstance(link, Link), link)
    run.check("link.usb_speed is a string or None", link.usb_speed is None or isinstance(link.usb_speed, str), link.usb_speed)
    run.check("link.port_path is a string or None", link.port_path is None or isinstance(link.port_path, str), link.port_path)
    run.check("link.through_hub is a bool or None", link.through_hub is None or isinstance(link.through_hub, bool), link.through_hub)


def _calibration(run: Run, device: Device) -> str:
    cal, sha = device.calibration()
    run.fact("calibration sha256", sha)
    run.fact("calibration", cal)
    run.check("calibration() is (dict, sha256 hex)", isinstance(cal, dict) and re.fullmatch(r"[0-9a-f]{64}", sha) is not None, (type(cal).__name__, sha),
              "calibration() is (dict, sha256 hex)")
    run.check("the hash is the sha256 of the calibration's canonical JSON", sha == canonical_hash(cal), sha, "the hash is the sha256 of the calibration's canonical JSON")
    again = device.calibration()[1]
    run.check("the hash is stable between reads", again == sha, (sha, again), "the hash is stable between reads")
    return sha


def _modes(run: Run, device: Device, driver: Driver | None) -> list:
    modes = device.streams()
    for m in modes:
        run.fact("stream", m.to_dict())
    run.check("streams() offers at least one mode", modes, [m.name for m in modes], "streams() offers at least one mode")
    run.check("stream names are unique", len({m.name for m in modes}) == len(modes), [m.name for m in modes], "stream names are unique")
    for m in modes:
        run.check(f"stream {m.name}: kind", m.kind in KINDS and (driver is None or m.kind in driver.kinds), m.kind, f"stream {m.name}: kind {m.kind!r}")
        if m.kind == "detections":
            run.check(f"stream {m.name}: encoding", m.encoding == DETECTION_ENCODING, m.encoding,
                      f"stream {m.name}: a detections stream's encoding is {DETECTION_ENCODING!r}, not {m.encoding!r}")
            image = next((o for o in modes if o.name == m.image), None)
            run.check(f"stream {m.name}: its image is a colour image stream", image is not None and image.kind == "image", m.image,
                      f"stream {m.name}: image {m.image!r} is not a colour image stream of the device")
            if image is not None:
                run.check(f"stream {m.name}: its size is its image's", (m.width, m.height) == (image.width, image.height), (m.width, m.height),
                          f"stream {m.name}: its size is its image's ({image.width} x {image.height})")
        elif m.kind == "scan2d":
            run.check(f"stream {m.name}: encoding", m.encoding == SCAN_ENCODING and m.height == SCAN_ROWS, (m.encoding, m.height),
                      f"stream {m.name}: a scan2d stream's encoding is {SCAN_ENCODING!r} and its height {SCAN_ROWS} (ranges, intensities), not {m.encoding!r} and {m.height}")
        else:
            run.check(f"stream {m.name}: encoding", mode_encoding_ok(m), m.encoding,
                      f"stream {m.name}: encoding {m.encoding!r} is not one the reader publishes for the kind {m.kind!r} ({[*ENCODINGS, JPEG_ENCODING, *SAMPLE_ENCODINGS.values()]})")
        if m.kind in SAMPLE_ENCODINGS:
            run.check(f"stream {m.name}: no size, and fps above 0", m.width == 0 and m.height == 0 and m.fps > 0, (m.width, m.height, m.fps),
                      f"stream {m.name}: an {m.kind} stream has width and height 0 and fps above 0")
        else:
            run.check(f"stream {m.name}: width, height and fps are above 0", m.width > 0 and m.height > 0 and m.fps > 0, (m.width, m.height, m.fps),
                      f"stream {m.name}: width, height and fps must be above 0")
    available = device.available_modes()
    for name, options in (available.items() if isinstance(available, dict) else ()):
        for x in options:
            run.fact("mode", x.to_dict())
    try:
        validate_available_modes(modes, available)
        failure = None
    except ValueError as exc:
        failure = str(exc)
    run.check("available_modes() lists each stream's modes, the one it has first", failure is None, failure or {n: len(v) for n, v in available.items()}, failure)
    return modes


def _declaration(run: Run, device: Device, driver: Driver | None, modes: list) -> dict:
    kinds = sorted({base_kind(k) for k in (driver.kinds if driver is not None else {m.kind for m in modes})})
    caps = device.capabilities()
    settings = device.settings()
    for term, value in caps.items():
        run.fact("capability", (term, value))
    for s in settings:
        run.fact("setting", s.to_dict())
    try:
        validate_capabilities(caps, kinds)
        validate_settings(settings, kinds)
        failure = None
    except ValueError as exc:
        failure = f"the declaration breaks the vocabulary: {exc}"
    run.check("the declaration is in the vocabulary", failure is None, failure or f"{len(caps)} capabilities, {len(settings)} settings", failure)
    origins = device.capability_origins()
    for term, o in origins.items() if isinstance(origins, dict) else ():
        run.fact("origin", (term, o))
    try:
        validate_origins(caps, origins)
        failure = None
    except ValueError as exc:
        failure = str(exc)
    run.check("every capability has an origin: the device, or a maker's document with a quote", failure is None, failure or {t: ("device" if o == "device" else o["url"]) for t, o in origins.items()}, failure)
    if "identity.serial" in caps:
        run.check("capability identity.serial is the device's serial", caps["identity.serial"] == device.serial, caps["identity.serial"],
                  "capability identity.serial is the device's serial")
    if any(m.kind == "detections" for m in modes):
        run.check("compute.inference is declared with a detections stream", caps.get("compute.inference") is True, caps.get("compute.inference"),
                  "a detections stream needs the capability compute.inference")
        sha = caps.get("model.sha256")
        run.check("model.sha256 is declared with a detections stream", isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha) is not None, sha,
                  "a detections stream's device declares model.sha256 (AGENTS.md rule 7)")
    return caps


def _stream_checks(run: Run, device: Device, modes: list, caps: dict, frames: int, timeout: float, only: list[str] | None) -> None:
    chosen = [m for m in modes if only is None or m.name in only]
    unknown = sorted(set(only or ()) - {m.name for m in modes})
    run.check("the streams asked for exist", not unknown, unknown, f"no stream {unknown}; the device offers {[m.name for m in modes]}")
    names = [m.name for m in chosen]
    if not names:
        return
    device.start(names)
    got = _frames(device, names, frames, timeout)
    for m in chosen:
        first = got[m.name][0]
        if isinstance(first, Frame):
            run.fact("first frame", (m.name, {"shape": getattr(first.data, "shape", None), "dtype": str(getattr(first.data, "dtype", None)), "encoding": first.encoding,
                                              "bytes": getattr(first.data, "nbytes", None), "sequence": first.sequence, "device_ns": first.device_ns}))
        elif isinstance(first, DetectionSet):
            run.fact("first message", (m.name, {"boxes": len(first.boxes), "sequence": first.sequence, "device_ns": first.device_ns}))
        else:
            run.fact("first sample", (m.name, first))
        if m.kind != "detections":
            run.fact("intrinsics", (m.name, device.intrinsics(m.name)))
    for m in chosen:
        seqs = [f.sequence for f in got[m.name]]
        run.check(f"stream {m.name}: sequence numbers increase", all(b > a for a, b in zip(seqs, seqs[1:])), seqs, f"stream {m.name}: sequence numbers must increase, got {seqs}")
        times = [f.device_ns for f in got[m.name]]
        run.check(f"stream {m.name}: device timestamps do not go back", all(b >= a for a, b in zip(times, times[1:])), times, f"stream {m.name}: device timestamps must not go back")
        messages = got[m.name]
        if m.kind == "detections":
            wrong = [type(f).__name__ for f in messages if not isinstance(f, DetectionSet)]
            run.check(f"stream {m.name}: a message is a DetectionSet", not wrong, wrong[0] if wrong else "DetectionSet",
                      f"stream {m.name}: a message is a DetectionSet, not {wrong[0] if wrong else None}")
            bad = None
            for f in messages:
                try:
                    check_detection_set(f)
                except ValueError as exc:
                    bad = f"stream {m.name}: {exc}"
                    break
            run.check(f"stream {m.name}: a message names its model and its boxes are inside the image", bad is None, bad or f"{[len(f.boxes) for f in messages]} boxes", bad)
            unsorted = [f.sequence for f in messages if any(a.confidence < b.confidence for a, b in zip(f.boxes, f.boxes[1:]))]
            if unsorted:  # a finding, not a failure: the reader sorts what it publishes, but a driver should send the best box first
                run.fact(f"stream {m.name}: boxes not best first", {"sequences": unsorted[:5], "messages": len(unsorted)})
            shas = sorted({f.model_sha256 for f in messages})
            run.check(f"stream {m.name}: the messages name the capability's model", shas == [caps.get("model.sha256")], shas,
                      f"stream {m.name}: the messages name the model {shas[0] if shas else None}, the capability model.sha256 is {caps.get('model.sha256')}")
            continue
        if m.kind == "imu":
            wrong = [type(f).__name__ for f in messages if not isinstance(f, ImuSample)]
            run.check(f"stream {m.name}: a message is an ImuSample", not wrong, wrong[0] if wrong else "ImuSample", f"stream {m.name}: a message is an ImuSample, not {wrong[0] if wrong else None}")
            bad = [f.sequence for f in messages if isinstance(f, ImuSample) and not _finite(f.acceleration, f.angular_velocity, f.magnetic_ut or (), f.orientation or ())]
            run.check(f"stream {m.name}: an IMU sample's numbers are finite", not bad, bad or f"{len(messages)} samples", f"stream {m.name}: samples {bad} hold a number that is not finite")
            odd = [f.sequence for f in messages if isinstance(f, ImuSample) and not (len(f.acceleration) == 3 and len(f.angular_velocity) == 3 and (f.magnetic_ut is None or len(f.magnetic_ut) == 3)
                                                                                   and (f.orientation is None or len(f.orientation) == 4))]
            run.check(f"stream {m.name}: an IMU sample has 3 numbers a vector and 4 the orientation", not odd, odd or f"{len(messages)} samples",
                      f"stream {m.name}: samples {odd} have a vector or an orientation of the wrong length")
            continue
        if m.kind in READING_KINDS:
            wrong = [type(f).__name__ for f in messages if not isinstance(f, ReadingSample)]
            run.check(f"stream {m.name}: a message is a ReadingSample", not wrong, wrong[0] if wrong else "ReadingSample",
                      f"stream {m.name}: a message is a ReadingSample, not {wrong[0] if wrong else None}")
            bad = [f.sequence for f in messages if isinstance(f, ReadingSample) and not (
                f.kind == m.kind and isinstance(f.mode, str) and isinstance(f.valid, bool)
                and all(isinstance(v, tuple) and len(v) == 4 and isinstance(v[0], str) and v[0] and _finite((v[1],)) for v in f.values)
                and len({v[0] for v in f.values}) == len(f.values) and (f.valid or not f.values))]
            run.check(f"stream {m.name}: a reading names its kind, gives each value a name and a finite number, and an invalid one gives none", not bad, bad or f"{len(messages)} readings",
                      f"stream {m.name}: readings {bad} do not name the stream's kind, hold a value without a name or a finite number, or are invalid and still hold values")
            continue
        if m.kind == "odometry":
            wrong = [type(f).__name__ for f in messages if not isinstance(f, PoseSample)]
            run.check(f"stream {m.name}: a message is a PoseSample", not wrong, wrong[0] if wrong else "PoseSample", f"stream {m.name}: a message is a PoseSample, not {wrong[0] if wrong else None}")
            bad = [f.sequence for f in messages if isinstance(f, PoseSample) and not (len(f.transform) == 16 and _finite(f.transform) and f.tracking in TRACKING)]
            run.check(f"stream {m.name}: a pose sample is 16 finite numbers and a tracking state", not bad, bad or f"{len(messages)} samples",
                      f"stream {m.name}: samples {bad} are not 16 finite numbers with a tracking state of {list(TRACKING)}")
            continue
        if m.kind == "scan2d":
            _scan_checks(run, m, messages, caps)
            continue
        if m.encoding == JPEG_ENCODING:
            bad = [f.sequence for f in messages if not (isinstance(f.data, np.ndarray) and f.data.dtype == np.uint8 and f.data.ndim == 1 and bytes(f.data[:2]) == b"\xff\xd8")]
            run.check(f"stream {m.name}: a jpeg frame is bytes that begin as a JPEG", not bad, bad or f"{len(messages)} frames",
                      f"stream {m.name}: frames {bad} are not a 1-D array of uint8 beginning with the JPEG marker")
            continue
        dtype, channels = ENCODINGS[m.encoding]
        shape = (m.height, m.width) if channels == 1 else (m.height, m.width, channels)
        shapes = [getattr(f.data, "shape", None) for f in messages if not (isinstance(f.data, np.ndarray) and f.data.shape == shape)]
        run.check(f"stream {m.name}: frame shape", not shapes, shapes[0] if shapes else shape, f"stream {m.name}: shape {shapes[0] if shapes else None}, declared {shape}")
        dtypes = [str(f.data.dtype) for f in messages if isinstance(f.data, np.ndarray) and f.data.dtype != np.dtype(dtype)]
        run.check(f"stream {m.name}: frame dtype", not dtypes, dtypes[0] if dtypes else str(np.dtype(dtype)), f"stream {m.name}: dtype {dtypes[0] if dtypes else None}, declared {np.dtype(dtype)}")
        encodings = [f.encoding for f in messages if f.encoding != m.encoding]
        run.check(f"stream {m.name}: frame encoding", not encodings, encodings[0] if encodings else m.encoding, f"stream {m.name}: encoding {encodings[0] if encodings else None!r}, declared {m.encoding!r}")

    _dump(run, device)
    device.stop()
    after = device.read(0.2)
    run.check("after stop() no frame arrives", after is None, after if after is None else type(after).__name__, "after stop() no frame arrives")
    device.start(names[:1])  # stop() released the streams: the device starts again
    _frames(device, names[:1], 1, timeout)
    device.stop()
    run.check("the device starts again after stop()", True, names[:1])
    _other_modes(run, device, chosen, timeout)


def _finite(*groups) -> bool:
    return all(isinstance(v, (int, float)) and np.isfinite(v) for g in groups for v in g)


def _scan_checks(run: Run, m, messages: list, caps: dict) -> None:
    """A scan2d stream's frames: float32, 2 x width; a range is a finite number inside the capabilities' range limits or one of REP-117's three special values
    (+inf beyond the maximum, -inf nearer than the minimum, NaN invalid) and never negative; an intensity is finite."""
    shape = (SCAN_ROWS, m.width)
    bad = [getattr(f.data, "shape", None) for f in messages if not (isinstance(f.data, np.ndarray) and f.data.shape == shape)]
    run.check(f"stream {m.name}: frame shape", not bad, bad[0] if bad else shape, f"stream {m.name}: shape {bad[0] if bad else None}, declared {shape}")
    dtypes = [str(f.data.dtype) for f in messages if isinstance(f.data, np.ndarray) and f.data.dtype != np.dtype("<f4")]
    run.check(f"stream {m.name}: frame dtype", not dtypes, dtypes[0] if dtypes else "float32", f"stream {m.name}: dtype {dtypes[0] if dtypes else None}, declared float32")
    encodings = [f.encoding for f in messages if f.encoding != m.encoding]
    run.check(f"stream {m.name}: frame encoding", not encodings, encodings[0] if encodings else m.encoding, f"stream {m.name}: encoding {encodings[0] if encodings else None!r}, declared {m.encoding!r}")
    if bad or dtypes:
        return
    lo = caps["scan.range_min_m"][0] if isinstance(caps.get("scan.range_min_m"), (list, tuple)) and caps["scan.range_min_m"] else None
    hi = caps["scan.range_max_m"][0] if isinstance(caps.get("scan.range_max_m"), (list, tuple)) and caps["scan.range_max_m"] else None
    run.check(f"stream {m.name}: the capabilities give the range limits the special values stand on", lo is not None and hi is not None, (lo, hi),
              "a scan2d stream's device declares scan.range_min_m and scan.range_max_m (REP-117: -inf is nearer than the minimum, +inf beyond the maximum)")
    wrong = None
    for f in messages:
        r, i = f.data[0], f.data[1]
        finite = r[np.isfinite(r)]
        if (finite < 0).any() or (lo is not None and (finite < lo).any()) or (hi is not None and (finite > hi).any()):
            wrong = f"revolution {f.sequence} has a finite range outside {lo} to {hi} m or below 0"
        elif (r == np.inf).any() and hi is None:
            wrong = f"revolution {f.sequence}: +inf with no declared maximum"
        elif not np.isfinite(i).all():
            wrong = f"revolution {f.sequence}: an intensity that is not finite"
        if wrong:
            break
    run.check(f"stream {m.name}: ranges are inside the limits or REP-117's +inf, -inf, NaN; intensities are finite", wrong is None, wrong or f"{len(messages)} revolutions", wrong)


def _dump(run: Run, device: Device) -> None:
    """The maker's own dump of the settings in force, with the streams running: none, or bytes in a named format, and the same bytes twice (a hash of it is a name)."""
    dump = device.settings_dump()
    if dump is None:
        run.fact("settings dump", None)
        return
    run.fact("settings dump", {"format": getattr(dump, "format", None), "name": getattr(dump, "name", None), "bytes": len(getattr(dump, "data", b"")),
                               "sha256": getattr(dump, "sha256", None)})
    ok = isinstance(dump, Dump) and isinstance(dump.data, bytes) and bool(dump.data) and bool(dump.format) and bool(dump.name)
    run.check("settings_dump() is None or a Dump of bytes with a format and a name", ok, type(dump).__name__, "settings_dump() is None or a Dump of bytes with a format and a name")
    again = device.settings_dump()
    run.check("the dump is the same bytes while the settings are", ok and again is not None and again.data == dump.data, (dump.sha256 if ok else None, again and again.sha256),
              "the dump is the same bytes twice while nothing changed")


def _other_modes(run: Run, device: Device, chosen: list, timeout: float) -> None:
    """Each stream is run in each of its other modes, alone: `streams()` reports the mode, and the frames have its shape and encoding."""
    available = device.available_modes()
    for m in chosen:
        if m.kind == "detections":
            continue
        for alt in available.get(m.name, [])[1:]:
            label = f"stream {m.name} in {alt.width} x {alt.height} at {alt.fps} fps, {alt.encoding}"
            device.start([m.name], modes={m.name: alt})
            run.check(f"{label}: streams() reports it", device.mode(m.name) == alt, device.mode(m.name).to_dict(), f"{label}: streams() reports {device.mode(m.name).to_dict()}")
            got = _frames(device, [m.name], 2, timeout)[m.name]
            dtype, channels = ENCODINGS[alt.encoding]
            shape = (alt.height, alt.width) if channels == 1 else (alt.height, alt.width, channels)
            wrong = [getattr(f.data, "shape", None) for f in got if getattr(f.data, "shape", None) != shape or f.encoding != alt.encoding]
            run.check(f"{label}: frames have its shape and encoding", not wrong, wrong[0] if wrong else shape, f"{label}: a frame is {wrong[0] if wrong else None}, declared {shape}")
            device.stop()


def check_device(device: Device, driver: Driver | None = None, frames: int = 5, timeout: float = 10.0) -> None:
    run_device_checks(device, driver, frames, timeout, run=Run(strict=True))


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
