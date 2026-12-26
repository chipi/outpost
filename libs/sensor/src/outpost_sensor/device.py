"""The driver interface. A driver is one camera family's maker SDK behind these methods; the reader
never touches an SDK. Frames come out by `read`, so a driver's own threads and queues stay inside it.

`DRIVER_API` is the interface's version: a driver declares the one it implements and the registry
refuses any other. The kinds and encodings below are what the browser face knows how to publish."""

import hashlib
import importlib
import json
import math
import re
from dataclasses import dataclass, asdict

import numpy as np

from outpost_sensor.vocabulary import terms_for

DRIVER_API = 1

# a stream's kind: a 16-bit depth image in mm, a colour image, the boxes a model found in one, a depth image's per-pixel confidence, an inertial unit's
# samples, a visual-inertial pose's samples, a 2D lidar's revolution (ADR-0042 decision 8 and its amendment of 2026-12-20), and a LEGO sensor's reading as the robot's gate gives it
# (range, colour and touch: the amendment of 2026-12-23)
READING_KINDS = ("range", "colour", "touch")
KINDS = ("depth_image", "image", "detections", "depth_confidence", "imu", "odometry", "scan2d", *READING_KINDS)
# a kind that is a companion of another's row in the kind table and vocabulary: a confidence image has its depth's terms and its depth's row
KIND_OF = {"depth_confidence": "depth_image"}
# encoding -> (numpy dtype, channels); the frame's array is height x width (1 channel) or x channels
ENCODINGS = {"16UC1": ("<u2", 1), "rgb8": ("u1", 3), "mono8": ("u1", 1)}
JPEG_ENCODING = "jpeg"  # a colour frame's array is the JPEG's bytes (1-D uint8), passed through as the device made it: the reader does not re-encode it
DETECTION_ENCODING = "foxglove.ImageAnnotations"  # a detections stream's messages are the boxes and their labels, not an image array
READING_ENCODING = "outpost.Reading"  # a range, colour or touch stream's messages: a reading, a list of named values (readingproto.py)
SAMPLE_ENCODINGS = {"imu": "outpost.Imu", "odometry": "foxglove.PoseInFrame", **{k: READING_ENCODING for k in READING_KINDS}}  # an imu or odometry stream's messages are samples (below), not an image array
SCAN_ENCODING = "foxglove.LaserScan"  # a scan2d stream's frame is a float32 array of SCAN_ROWS rows by `width` beams: the ranges in metres (REP-117 special values), the intensities
SCAN_ROWS = 2
TRACKING = ("normal", "limited", "not_available")  # a pose sample's tracking state, as the phone wire has it


def base_kind(kind: str) -> str:
    """The kind of the table and the vocabulary that `kind` is read as."""
    return KIND_OF.get(kind, kind)


def mode_encoding_ok(m: "StreamMode") -> bool:
    """Whether a mode's encoding is one the reader publishes for its kind. A detections stream's is checked on its own (DETECTION_ENCODING)."""
    if m.kind in SAMPLE_ENCODINGS:
        return m.encoding == SAMPLE_ENCODINGS[m.kind]
    if m.kind == "scan2d":
        return m.encoding == SCAN_ENCODING
    return m.encoding in ENCODINGS or (m.kind == "image" and m.encoding == JPEG_ENCODING)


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
    usb_vid: str | None = None  # four hex digits, when the device reports them (RFC-0046 section 3.4)
    usb_pid: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Link:
    usb_speed: str | None  # the maker's own word: "3.2", "SUPER", "HIGH"
    port_path: str | None
    through_hub: bool | None  # None when the port path cannot say
    kind: str | None = None  # what the link is, said by the driver: "usb", "usb-serial" or "network"; None says nothing and a page must not guess USB
    address: str | None = None  # a network link's HOST:PORT

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class StreamMode:
    name: str  # the channel's last segment, e.g. "depth" or "color"
    kind: str  # one of KINDS
    width: int
    height: int
    fps: int
    encoding: str  # "16UC1" (millimetres), "rgb8", "mono8", "jpeg" (a colour image the device already compressed), "foxglove.LaserScan" for a scan2d stream (width beams, height 2 rows, fps revolutions a second), or the message's name for another stream that is not an image
    image: str | None = None  # a detections stream: the image stream its boxes are in (width and height are that image's)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Frame:
    stream: str
    sequence: int  # the device's own frame number: a gap is a drop
    device_ns: int  # the device's clock, not the host's
    data: np.ndarray
    encoding: str
    exposure_us: float | None = None  # the exposure time of this frame in microseconds, where the driver reads it from the device; None where it does not (stats say "not given")


@dataclass(frozen=True)
class ImuSample:
    """One inertial reading, as `read` returns it beside `Frame`: the in-process shape the drivers hand the reader, which publishes it as `outpost.Imu`
    (imuproto.py). Metres per second squared and radians per second in the device's frame, microtesla; `magnetic_ut` and `orientation` are None where the
    device gives none. Its stream's mode has width and height 0 and its fps is the rate."""

    stream: str
    sequence: int
    device_ns: int
    acceleration: tuple[float, float, float]
    angular_velocity: tuple[float, float, float]
    magnetic_ut: tuple[float, float, float] | None
    orientation: tuple[float, float, float, float] | None  # x, y, z, w


@dataclass(frozen=True)
class ReadingSample:
    """One reading of a sensor that gives a few named numbers (a LEGO sensor, through its robot's gate): the in-process shape the `lego` driver hands the reader, which publishes
    it as `outpost.Reading` (readingproto.py). `mode` is the sensor's own word for what it measures now ("US-DIST-CM"), `valid` False where the sensor gave nothing (an
    ultrasonic with nothing in range), `values` a tuple of `(name, number, unit or None, text or None)`. `device_ns` is the driver's receipt of the gate's answer: the gate
    stamps nothing. The stream's mode has width and height 0 and its fps is the rate the driver polls at."""

    stream: str
    sequence: int
    device_ns: int
    mode: str
    valid: bool
    values: tuple[tuple[str, float, str | None, str | None], ...]
    kind: str = ""


@dataclass(frozen=True)
class PoseSample:
    """One visual-inertial pose: the device's camera in its own world frame, `transform` a 4 x 4 matrix as 16 numbers in column-major order (the phone wire's),
    and the device's tracking state. The reader publishes it as foxglove.PoseInFrame (stream.py) only while the state is `normal`."""

    stream: str
    sequence: int
    device_ns: int
    transform: tuple[float, ...]
    tracking: str  # one of TRACKING
    reason: str | None = None


@dataclass(frozen=True)
class Box:
    label: str
    confidence: float  # 0 to 1
    x: float  # the top left corner, and the size, as fractions of the image's width and height
    y: float
    w: float
    h: float
    distance_m: float | None  # the box's depth along the camera's axis; None where depth is not aligned or has no reading there
    # the box's own position in the camera's frame, in metres, as the device gives it (the OAK's spatialCoordinates): x right, y down, z forward, the three together or none.
    # None where the device gives no position; `z_m` is `distance_m` where both are there
    x_m: float | None = None
    y_m: float | None = None
    z_m: float | None = None


@dataclass(frozen=True)
class DetectionSet:
    """What a model found in one image, as `read` returns it beside `Frame`: the in-process shape the drivers hand the reader, which publishes it as
    foxglove.ImageAnnotations (stream.py). A set that does not name its model by checksum is refused (`check_detection_set`): AGENTS.md rule 7."""

    stream: str
    sequence: int  # the device's own number for this message: a gap is a drop
    device_ns: int  # the image's time on the device's clock
    image_sequence: int  # the sequence number of the frame of the image stream that the boxes are in
    boxes: tuple[Box, ...]
    model_sha256: str | None
    model_name: str
    threshold: float  # the confidence below which the device dropped a box


def validate_available_modes(offered: list[StreamMode], available) -> None:
    """Raise ValueError saying why `available` is not a driver's declaration of the modes of the streams `offered` now: a stream missing or not named,
    the first mode not the one offered, a mode of another kind, a format the reader cannot publish, a size or rate that is not above 0, or a mode twice.
    An imu or odometry stream has no size (0 x 0): only its rate must be above 0."""
    if not isinstance(available, dict) or set(available) != {m.name for m in offered}:
        raise ValueError(f"available_modes must hold a list of modes for each stream {[m.name for m in offered]}, not {available!r}")
    for m in offered:
        modes = available[m.name]
        if not (isinstance(modes, (list, tuple)) and modes and all(isinstance(x, StreamMode) for x in modes)):
            raise ValueError(f"stream {m.name!r}: its modes must be a non-empty list of StreamMode")
        if modes[0] != m:
            raise ValueError(f"stream {m.name!r}: the first mode must be the one the stream has now ({m.to_dict()}), not {modes[0].to_dict()}")
        if m.kind == "detections" and len(modes) != 1:
            raise ValueError(f"stream {m.name!r}: a detections stream has one mode, its image's size")
        keys = set()
        for x in modes:
            if (x.name, x.kind, x.image) != (m.name, m.kind, m.image):
                raise ValueError(f"stream {m.name!r}: a mode must keep the stream's name, kind and image, not {x.to_dict()}")
            if m.kind != "detections" and not mode_encoding_ok(x):
                raise ValueError(f"stream {m.name!r}: encoding {x.encoding!r} is not one the reader publishes for the kind {x.kind!r} ({[*ENCODINGS, JPEG_ENCODING, *SAMPLE_ENCODINGS.values()]})")
            if m.kind == "scan2d" and x.height != SCAN_ROWS:
                raise ValueError(f"stream {m.name!r}: a scan2d stream has {SCAN_ROWS} rows (ranges, intensities), not {x.to_dict()}")
            if m.kind in SAMPLE_ENCODINGS:
                if not (x.width == 0 and x.height == 0 and x.fps > 0):
                    raise ValueError(f"stream {m.name!r}: an {m.kind} stream has no size (width and height 0) and a rate above 0, not {x.to_dict()}")
            elif not (x.width > 0 and x.height > 0 and x.fps > 0):
                raise ValueError(f"stream {m.name!r}: width, height and fps must be above 0, not {x.to_dict()}")
            key = (x.width, x.height, x.fps, x.encoding)
            if key in keys:
                raise ValueError(f"stream {m.name!r}: the mode {x.width} x {x.height} at {x.fps} fps, {x.encoding}, is listed twice")
            keys.add(key)


def check_detection_set(d: DetectionSet) -> None:
    """Raise ValueError saying why a set may not be published or recorded: no model checksum, a threshold or a box out of bounds."""
    if not (isinstance(d.model_sha256, str) and re.fullmatch(r"[0-9a-f]{64}", d.model_sha256)):
        raise ValueError(f"detections #{d.sequence} do not name their model by a sha256 (model.sha256 is {d.model_sha256!r}): AGENTS.md rule 7")
    if not (isinstance(d.model_name, str) and d.model_name.strip()):
        raise ValueError(f"detections #{d.sequence}: the model has no name")
    if not (_is_number(d.threshold) and 0 <= d.threshold <= 1):
        raise ValueError(f"detections #{d.sequence}: threshold {d.threshold!r} is not a number from 0 to 1")
    for b in d.boxes:
        if not (isinstance(b.label, str) and b.label and _is_number(b.confidence) and 0 <= b.confidence <= 1):
            raise ValueError(f"detections #{d.sequence}: a box has the class {b.label!r} and the confidence {b.confidence!r}")
        if not all(_is_number(v) for v in (b.x, b.y, b.w, b.h)) or b.w <= 0 or b.h <= 0 or b.x < 0 or b.y < 0 or b.x + b.w > 1.000001 or b.y + b.h > 1.000001:
            raise ValueError(f"detections #{d.sequence}: the box {b.label!r} ({b.x}, {b.y}, {b.w}, {b.h}) is not inside the image, as fractions")
        if b.distance_m is not None and not (_is_number(b.distance_m) and b.distance_m > 0):
            raise ValueError(f"detections #{d.sequence}: the box {b.label!r} has the distance {b.distance_m!r}, which is neither a number above 0 nor None")
        position = (b.x_m, b.y_m, b.z_m)
        if any(v is not None for v in position) and not (all(_is_number(v) for v in position) and b.z_m > 0):
            raise ValueError(f"detections #{d.sequence}: the box {b.label!r} has the position {position!r}, which is neither three numbers with z above 0 nor all None")


DISTORTION_MODELS = ("plumb_bob", "rational_polynomial", "equidistant")  # ROS's names (sensor_msgs/CameraInfo), which foxglove.CameraCalibration follows


@dataclass(frozen=True)
class Intrinsics:
    """A stream's pinhole intrinsics and what the device says of its lens: the distortion model, in ROS's name, with its coefficients as the maker
    orders them, and the 3x3 rectification rotation (row-major) where the device has one. A driver leaves what its device does not say at the defaults:
    the browser face then publishes no distortion model and no coefficients, and the identity rotation (ROS's value for a camera with none)."""

    width: int
    height: int
    fx: float
    fy: float
    cx: float
    cy: float
    distortion_model: str | None = None  # one of DISTORTION_MODELS; None: the device did not say
    distortion: tuple[float, ...] = ()
    rotation: tuple[float, ...] | None = None

    def __post_init__(self):
        if self.distortion_model is not None and self.distortion_model not in DISTORTION_MODELS:
            raise ValueError(f"distortion_model {self.distortion_model!r} is not one of {list(DISTORTION_MODELS)}")
        if self.distortion and self.distortion_model is None:
            raise ValueError("distortion coefficients without a distortion model")
        if not all(_is_number(v) for v in self.distortion):
            raise ValueError(f"distortion {self.distortion!r} must be numbers")
        if self.rotation is not None and not (len(self.rotation) == 9 and all(_is_number(v) for v in self.rotation)):
            raise ValueError(f"rotation must be 9 numbers (3x3, row-major), not {self.rotation!r}")

    def to_dict(self) -> dict:
        return asdict(self)


def canonical_bytes(calibration: dict) -> bytes:
    """The calibration as sorted-key, compact JSON: the file the reader gives (`calibration.file`) and the bytes its hash is of."""
    return json.dumps(calibration, sort_keys=True, separators=(",", ":")).encode()


def canonical_hash(calibration: dict) -> str:
    """sha256 of the calibration as sorted-key, compact JSON: the same device gives the same hash."""
    return hashlib.sha256(canonical_bytes(calibration)).hexdigest()


@dataclass(frozen=True)
class Dump:
    """The maker's own record of the settings a device runs with (WORKSHOP-FROM-THE-VIEWERS R10): the bytes of the maker's file, what kind it is, and a name for
    a file of it. Our name and value settings are the reader's `settings()`; this is the rest, in the maker's format, kept beside them with its sha256."""

    data: bytes
    format: str  # the maker's own word for it: "realsense-advanced-mode-json", "depthai-pipeline-json"
    name: str  # a file name: "d435f-advanced-mode.json"
    media_type: str = "application/json"

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


DEVICE = "device"  # a capability's origin when the device itself says so


@dataclass(frozen=True)
class MakerFact:
    """A capability value that comes from the maker's document, not from the device (RFC-0046 sections 3.4a and 3.6): the term, its value, the document's URL
    and a verbatim quote of it, and where in it (a table, a section) when the quote alone does not say. A driver declares one only with a quote copied from a
    document it fetched and checked, never written from memory; a value it cannot quote is left out."""

    term: str
    value: object
    url: str
    quote: str
    locator: str | None = None

    def origin(self) -> dict:
        return {"url": self.url, "quote": self.quote, **({"locator": self.locator} if self.locator else {})}


def validate_origins(capabilities: dict, origins) -> None:
    """Raise ValueError saying why `origins` is not the origin of each of `capabilities`: a term with none or one for a term not declared, one that is neither
    `device` nor a maker's document with an https URL and a non-empty quote."""
    if not isinstance(origins, dict) or set(origins) != set(capabilities):
        missing = sorted(set(capabilities) - set(origins)) if isinstance(origins, dict) else "all"
        extra = sorted(set(origins) - set(capabilities)) if isinstance(origins, dict) else []
        raise ValueError(f"capability_origins must give an origin for each capability and no other: missing {missing}, not declared {extra}")
    for term, o in origins.items():
        if o == DEVICE:
            continue
        if not (isinstance(o, dict) and set(o) <= {"url", "quote", "locator"} and {"url", "quote"} <= set(o)):
            raise ValueError(f"capability {term!r}: its origin is {o!r}; it must be 'device' or {{url, quote, locator?}}")
        if not (isinstance(o["url"], str) and o["url"].startswith("https://")):
            raise ValueError(f"capability {term!r}: the origin's url must be https://, not {o['url']!r}")
        if not (isinstance(o["quote"], str) and o["quote"].strip()):
            raise ValueError(f"capability {term!r}: a value from a maker's document carries a verbatim quote of it")
        if "locator" in o and not (isinstance(o["locator"], str) and o["locator"].strip()):
            raise ValueError(f"capability {term!r}: the locator must be a non-empty string")


def with_maker_facts(capabilities: dict, facts) -> tuple[dict, dict]:
    """(capabilities, origins): `capabilities` with each fact's value added where the device did not say the term itself (the device wins), and the origin of
    every term, `device` for those the device said and the document for those added."""
    caps, origins = dict(capabilities), {t: DEVICE for t in capabilities}
    for f in facts:
        if f.term not in caps:
            caps[f.term] = f.value
            origins[f.term] = f.origin()
    return caps, origins


SETTING_TYPES = ("bool", "enum", "range")


@dataclass(frozen=True)
class Setting:
    """A device setting that describes itself (RFC-0046 section 3.4a): the Workshop draws a control from this and has no code for a
    maker. `term` names the vocabulary term it controls (`emitter.power`); a maker's own setting leaves it None (`depthai.stereo_preset`)."""

    name: str
    type: str  # one of SETTING_TYPES
    value: object  # the current value
    what: str  # one sentence: what it does
    source: str  # a URL: where the maker says so
    values: tuple[str, ...] | None = None  # an enum's allowed values
    unit: str | None = None  # a range's unit, and its bounds and step
    minimum: float | None = None
    maximum: float | None = None
    step: float | None = None  # None: any value between the bounds
    term: str | None = None

    def __post_init__(self):
        for field in ("name", "what", "source"):
            if not (isinstance(getattr(self, field), str) and getattr(self, field).strip()):
                raise ValueError(f"setting {self.name!r}: {field} must be a non-empty string")
        if not self.source.startswith(("http://", "https://")):
            raise ValueError(f"setting {self.name!r}: source must be a URL, not {self.source!r}")
        if self.type not in SETTING_TYPES:
            raise ValueError(f"setting {self.name!r}: type {self.type!r} is not one of {list(SETTING_TYPES)}")
        own = {"enum": ("values",), "range": ("unit", "minimum", "maximum", "step")}.get(self.type, ())
        for field in ("values", "unit", "minimum", "maximum", "step"):
            if field not in own and getattr(self, field) is not None:
                raise ValueError(f"setting {self.name!r}: a {self.type} setting has no {field}")
        if self.type == "enum":
            if not (isinstance(self.values, tuple) and self.values and all(isinstance(v, str) and v for v in self.values)):
                raise ValueError(f"setting {self.name!r}: an enum needs its values, a non-empty tuple of strings")
        if self.type == "range":
            if not (isinstance(self.unit, str) and self.unit.strip()):
                raise ValueError(f"setting {self.name!r}: a range needs its unit")
            for field in ("minimum", "maximum"):
                if not _is_number(getattr(self, field)):
                    raise ValueError(f"setting {self.name!r}: a range needs a numeric {field}")
            if self.minimum > self.maximum:
                raise ValueError(f"setting {self.name!r}: minimum {self.minimum} is above maximum {self.maximum}")
            if self.step is not None and not (_is_number(self.step) and self.step > 0):
                raise ValueError(f"setting {self.name!r}: step must be a positive number, not {self.step!r}")
        self.check(self.value)

    def check(self, value) -> None:
        """Raise ValueError saying why `value` is not a value of this setting."""
        if self.type == "bool":
            if not isinstance(value, bool):
                raise ValueError(f"setting {self.name!r}: {value!r} is not true or false")
        elif self.type == "enum":
            if value not in self.values:
                raise ValueError(f"setting {self.name!r}: {value!r} is not one of {list(self.values)}")
        else:
            if not _is_number(value):
                raise ValueError(f"setting {self.name!r}: {value!r} is not a number")
            if not self.minimum <= value <= self.maximum:
                raise ValueError(f"setting {self.name!r}: {value!r} {self.unit} is outside {self.minimum} to {self.maximum} {self.unit}")
            if self.step is not None:
                steps = (value - self.minimum) / self.step
                if abs(steps - round(steps)) > 1e-9:
                    raise ValueError(f"setting {self.name!r}: {value!r} {self.unit} is not on the step {self.step} from {self.minimum}")

    def to_dict(self) -> dict:
        out = asdict(self)
        if self.values is not None:
            out["values"] = list(self.values)
        return out


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# the vocabulary type a setting of each type may control
_TERM_TYPES = {"bool": ("bool",), "enum": ("enum", "text"), "range": ("number",)}


def validate_settings(settings, kinds) -> None:
    """Raise ValueError naming the first setting that is not a `Setting`, is named twice, or controls a term that is unknown, of a kind
    the driver does not declare, or of a type its own does not fit."""
    if not isinstance(settings, (list, tuple)):
        raise ValueError(f"settings must be a list of Setting, not {type(settings).__name__}")
    allowed = terms_for(kinds)
    seen = set()
    for s in settings:
        if not isinstance(s, Setting):
            raise ValueError(f"settings must hold Setting objects, not {type(s).__name__}")
        if s.name in seen:
            raise ValueError(f"setting {s.name!r} is declared twice")
        seen.add(s.name)
        if s.term is not None:
            if s.term not in allowed:
                raise ValueError(f"setting {s.name!r}: term {s.term!r} is not in the vocabulary of {sorted(kinds)} and the common block")
            if not any(t.type in _TERM_TYPES[s.type] for t in allowed[s.term]):
                raise ValueError(f"setting {s.name!r}: a {s.type} setting cannot control the term {s.term!r}")


class Driver:
    """What a driver package registers under the entry-point group `outpost_sensor.drivers`: this
    class, or a subclass, named by the entry point. It carries no SDK import at module level."""

    api = DRIVER_API
    kinds: tuple[str, ...] = ()
    sdk: str | None = None  # the module the driver needs, imported to know it is installed
    hardware = True  # False for a driver that is not a real camera (the fake): `list` skips it unless asked
    address_help: str | None = None  # a driver whose device is reached at an address and cannot be found by looking: what `list` says when it lists none

    def device_at(self, serial: str) -> "Device | None":
        """The device a `--serial` names that `detect` cannot find, not yet opened (an address a driver connects to), or None. Raises ValueError saying why
        a serial is not one."""
        return None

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

    intrinsics_on_start = False  # True for a device that learns its intrinsics from its frames: the reader asks again after each start, once `start` has seen them
    found_by: str | None = None  # how the driver found it, when that is not the device's own word (a USB id filter): `devices.list` passes it on so a page can say it

    autostart = False  # True for a device whose streams are reads of something that is not the device's to control (a robot's gate): the reader runs all of them at once, since no controller has anything to switch

    offers_status = False  # True for a device that sends its own state beside its streams (the phone's `status`): the reader opens `/<name>/phone_status` for it

    def telemetry(self) -> dict | None:
        """What the device says about itself that is not a stream (the phone's heat and battery), as `streams.list` shows it; None for a device with none."""
        return None

    def status_messages(self) -> list[dict]:
        """The status messages that arrived since the last call, oldest first, each the phone wire's header (apps/phone/WIRE.md); the reader publishes and records them
        on `/<name>/phone_status` (stream.PhoneStatusChannel). Called with the device lock held, after each read; a device with none gives []."""
        return []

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

    def capabilities(self) -> dict:
        """What the device is and can do, term to value, in the fixed vocabulary (`vocabulary.py`) for the common block and the kinds of its
        streams. A term not known from the device is left out, never guessed."""
        raise NotImplementedError

    def settings_dump(self) -> Dump | None:
        """The maker's own dump of the settings the device runs with, or None when the device has none to give (additive, `DRIVER_API` 1): RealSense's
        advanced-mode JSON, the OAK's serialised pipeline. A recording keeps it as an attachment with its sha256 in the header, a preset beside the preset."""
        return None

    def capability_origins(self) -> dict:
        """Where each declared capability's value comes from (RFC-0046 section 3.6): term to `DEVICE` ("device": read from the device) or `{url, quote, locator?}`
        (the maker's document, quoted verbatim); one for every term `capabilities()` gives. The default says `device` for all: a driver that declares a
        value from a document overrides this (`with_maker_facts` does both)."""
        return {t: DEVICE for t in self.capabilities()}

    def settings(self) -> list[Setting]:
        """The settings the device offers, each describing itself, with the current value."""
        raise NotImplementedError

    def apply(self, values: dict) -> bool | None:
        """Apply these settings, `{name: value}`, already checked against `settings()` by the reader. A device that declares none applies none.
        Returns True when applying restarted the running streams (the reader then takes the next frame's sequence number as a new baseline, not a gap)."""
        raise DeviceError("this device declares no settings to apply")

    def available_modes(self) -> dict[str, list[StreamMode]]:
        """Every mode of each stream the device offers (WORKSHOP-FROM-THE-VIEWERS R8, R16: resolution, rate and format), by stream name, the device's own
        default first. `streams()` is the mode each stream has now: that default until `start` is given another. A device that lists no other modes
        offers its one. A detections stream has one: its size is its image's, whichever mode that image is run in."""
        return {m.name: [m] for m in self.streams()}

    def start(self, names: list[str], modes: dict[str, StreamMode] | None = None) -> None:
        """Run only these streams (WORKSHOP-FROM-THE-VIEWERS R8); a second call replaces the set. `modes` (given only to a device that offers more than one
        mode of some stream) names the mode of each non-detections stream in `names`, one of `available_modes()`; `streams()` then reports it."""
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError

    def read(self, timeout: float) -> Frame | DetectionSet | ImuSample | PoseSample | None:
        """The next frame of any started stream (a `DetectionSet` for a detections stream, an `ImuSample` or a `PoseSample` for an imu or odometry one), or None
        after `timeout` seconds."""
        raise NotImplementedError

    def mode(self, name: str) -> StreamMode:
        for mode in self.streams():
            if mode.name == name:
                return mode
        raise DeviceError(f"no stream {name!r}; the device offers {[m.name for m in self.streams()]}")


def usb_link_kind(word: str | None) -> str | None:
    """The vocabulary's `link.kind` for a maker's USB speed word ("3.2", "2.1", "SUPER", "HIGH"), or None when the word says no generation."""
    w = (word or "").strip().upper()
    if w[:1] == "3" or w.startswith("SUPER"):
        return "usb3"
    if w[:1] == "2" or w in ("HIGH", "FULL", "LOW"):
        return "usb2"
    return None
