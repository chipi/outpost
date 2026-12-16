"""The fixed vocabularies of device capabilities (RFC-0046 section 3.4a): a common block for every
sensor and one block per kind. A driver declares terms from here and never invents one; adding a term
is a change to the kind, reviewed like code. Everything downstream (the control seam, the Workshop, a
bench that needs a capability) reads the declaration and has no branch for a maker or a model.

A term has a name, a value type and a one-sentence meaning. The types: `bool`; `enum` (one of its
allowed values); `number` (its unit is in the term: a name ending `_m` is metres, `_hz` hertz, and
`unit` says it); `text` (a non-empty string); `list` (a JSON list; the term says what it holds).
A term a device does not know is left out, never given a guessed value. A term with "per mode" in its
meaning is a list with one entry for each mode.

`touch` and `detections` become profile kinds at integration, when `runfile` holds the kinds (RFC-0046
section 3.2). `detections` is also in `device.KINDS` (V7: the reader publishes and records it); `touch`
is in this vocabulary only. `tof8x8` is the range grid's kind today."""

import math
from dataclasses import dataclass

TYPES = ("bool", "enum", "number", "text", "list")


@dataclass(frozen=True)
class Term:
    name: str
    type: str
    meaning: str  # one sentence
    values: tuple[str, ...] = ()  # an enum's allowed values
    unit: str | None = None  # a number's unit


def _b(name: str, meaning: str) -> Term:
    return Term(name, "bool", meaning)


def _e(name: str, values: str, meaning: str) -> Term:
    return Term(name, "enum", meaning, values=tuple(values.split()))


def _n(name: str, unit: str, meaning: str) -> Term:
    return Term(name, "number", meaning, unit=unit)


def _t(name: str, meaning: str) -> Term:
    return Term(name, "text", meaning)


def _l(name: str, meaning: str) -> Term:
    return Term(name, "list", meaning)


def _table(*terms: Term) -> dict[str, Term]:
    out = {t.name: t for t in terms}
    assert len(out) == len(terms), "a term is defined twice in one block"
    return out


COMMON = _table(
    _t("identity.maker", "The maker's name."),
    _t("identity.model", "The model name as the device reports it."),
    _t("identity.serial", "The unit's serial number."),
    _t("identity.hardware_revision", "The hardware revision or variant id the device reports."),
    _t("identity.usb_vid", "The USB vendor id, four hexadecimal digits."),
    _t("identity.usb_pid", "The USB product id, four hexadecimal digits."),
    _e("link.kind", "usb2 usb3 uart i2c spi ethernet bluetooth gate", "How the device is connected (gate: through a robot's gate)."),
    _t("link.speed", "The link's speed in the maker's own word."),
    _t("link.port_path", "Where the device is plugged in, as the system names the port."),
    _b("power.external", "Whether the device takes power from a source other than its data link."),
    _t("firmware.version", "The firmware version the device runs."),
    _b("firmware.updatable", "Whether the firmware can be updated on its own, apart from the SDK."),
    _e("time.domain", "device host global", "Whose clock stamps the data."),
    _n("time.latency_ms", "ms", "The measured latency from capture to the host; measured, never declared from a datasheet."),
    _b("sync.hardware", "Whether the device takes or gives a hardware sync signal."),
    _l("rate.modes_hz", "The rates the device offers, in hertz."),
    _b("rate.set", "Whether the rate can be set."),
    _b("calibration.read", "Whether the device's calibration can be read."),
    _b("calibration.write", "Whether a calibration can be written to the device."),
    _n("calibration.slots", "slots", "How many calibrations the device stores."),
    _b("calibration.self", "Whether the device can calibrate itself."),
    _b("calibration.restore_factory", "Whether the factory calibration can be restored."),
    _t("mount.frame", "The device's axes stated against REP-103 (x forward, y left, z up)."),
    _t("mount.optical_frame", "The optical frame's axes, where the device has one."),
    _t("record.native", "The maker's own recording format."),
)

_DEVICE_HOST = "device host"

DEPTH_IMAGE = _table(
    _e("depth.method", "passive_stereo active_stereo structured_light itof dtof", "How depth is made."),
    _n("depth.baseline_m", "m", "The distance between the two stereo cameras."),
    _e("depth.where", _DEVICE_HOST, "Where depth is computed."),
    _b("emitter.present", "Whether the device adds its own light."),
    _e("emitter.kind", "dot_projector flood", "What kind of light the emitter gives."),
    _n("emitter.wavelength_m", "m", "The emitter's wavelength."),
    _b("emitter.on", "Whether the emitter is on."),
    _n("emitter.power", "fraction", "The emitter's power as a fraction of its maximum, 0 to 1."),
    _l("depth.min_z_m", "The nearest depth the device reports, in metres, per mode."),
    _b("depth.extended_range", "Whether an extended range mode exists (extended disparity, disparity shift)."),
    _b("depth.subpixel", "Whether subpixel disparity exists."),
    _b("depth.confidence", "Whether the device gives a per-pixel confidence."),
    _t("depth.preset", "The depth preset in use, by the maker's name."),
    _e("filters.spatial", _DEVICE_HOST, "Where the spatial filter runs, when the device has one."),
    _e("filters.temporal", _DEVICE_HOST, "Where the temporal filter runs, when the device has one."),
    _e("filters.hole_filling", _DEVICE_HOST, "Where the hole-filling filter runs, when the device has one."),
    _e("filters.decimation", _DEVICE_HOST, "Where the decimation filter runs, when the device has one."),
    _b("streams.color", "Whether the device has a colour stream."),
    _b("streams.infrared", "Whether the device has infrared streams."),
    _b("streams.mono", "Whether the device has monochrome streams."),
    _e("color.focus", "fixed auto", "Whether the colour camera's focus is fixed or automatic."),
    _e("color.shutter", "global rolling", "The colour camera's shutter."),
    _e("align.depth_to_color", _DEVICE_HOST, "Where depth is aligned to the colour image."),
    _b("exposure.auto", "Whether automatic exposure exists."),
    _b("exposure.roi", "Whether the exposure region of interest can be set."),
    _b("exposure.manual_us", "Whether the exposure time can be set in microseconds."),
    _b("gain", "Whether the gain can be set."),
    _b("hdr", "Whether high dynamic range exists."),
    _b("imu.present", "Whether the device has an IMU."),
    _t("imu.part", "The IMU's part name."),
    _n("imu.rate_hz", "Hz", "The IMU's rate."),
    _b("compute.inference", "Whether the device runs neural networks."),
    _l("compute.encode", "The encodings the device does itself (H.264, MJPEG)."),
)

IMAGE = _table(
    _l("image.modes", "The modes offered: resolution, rate, format."),
    _e("color.focus", "fixed auto", "Whether the focus is fixed or automatic."),
    _e("color.shutter", "global rolling", "The shutter."),
    _b("exposure.auto", "Whether automatic exposure exists."),
    _b("exposure.roi", "Whether the exposure region of interest can be set."),
    _b("exposure.manual_us", "Whether the exposure time can be set in microseconds."),
    _b("gain", "Whether the gain can be set."),
    _b("white_balance", "Whether the white balance can be set."),
    _b("hdr", "Whether high dynamic range exists."),
    _n("lens.hfov_deg", "deg", "The lens's horizontal field of view."),
    _t("lens.distortion_model", "The distortion model the calibration uses."),
    _l("compute.encode", "The encodings the device does itself."),
)

SCAN2D = _table(
    _e("scan.method", "triangulation time_of_flight", "How range is measured."),
    _n("scan.rotation_hz", "Hz", "The rotation rate; a setting names it when it can be set, and it is fixed otherwise."),
    _n("scan.angular_step_deg", "deg", "The angle between two readings."),
    _l("scan.range_min_m", "The nearest range, in metres, per mode."),
    _l("scan.range_max_m", "The farthest range, in metres, per mode."),
    _l("scan.modes", "The maker's named scan modes."),
    _b("motor.on", "Whether the motor is on."),
    _n("motor.speed", "rpm", "The motor's speed."),
    _b("scan.intensity", "Whether each reading carries an intensity."),
    _e("scan.direction", "clockwise counterclockwise", "The direction the angles increase."),
    _n("scan.zero_angle", "deg", "Where angle zero points, against the mount frame."),
)

TOF8X8 = _table(
    _n("grid.rows", "rows", "The grid's rows."),
    _n("grid.cols", "cols", "The grid's columns."),
    _n("grid.fov_deg", "deg", "The grid's field of view."),
    _l("range.max_m", "The farthest range, in metres, per mode."),
    _l("range.modes", "The range modes offered (short, long)."),
    _n("integration_time_ms", "ms", "The integration time."),
    _b("sharpener", "Whether a sharpener exists."),
    _n("targets_per_zone", "targets", "How many targets a zone reports."),
    _l("status_codes", "The status codes and which of them mean valid."),
    _n("emitter.wavelength_m", "m", "The emitter's wavelength."),
)

RANGE = _table(
    _e("range.method", "ultrasonic infrared time_of_flight laser", "How range is measured."),
    _n("range.min_m", "m", "The nearest range."),
    _n("range.max_m", "m", "The farthest range."),
    _n("beam.cone_deg", "deg", "The beam's cone."),
    _n("range.resolution_m", "m", "The smallest step in the reading."),
    _l("range.modes", "The modes offered (continuous, single shot, listen only)."),
    _n("range.no_target_value", "m", "The value reported when nothing is in range."),
)

IMU = _table(
    _l("imu.axes", "The sensors it has: accelerometer, gyro, magnetometer."),
    _l("imu.ranges", "The ranges, per axis set."),
    _n("imu.rate_hz", "Hz", "The rate."),
    _b("fusion.on_device", "Whether the chip computes the orientation."),
    _l("fusion.modes", "The fusion modes offered."),
    _l("calibration.status", "Each sensor's calibration status as the chip reports it."),
    _t("imu.frame", "The frame the readings are in."),
)

GYRO = _table(
    _l("gyro.axes", "The axes it measures."),
    _n("gyro.range_dps", "deg/s", "The range."),
    _l("gyro.modes", "The modes offered (rate, angle)."),
    _b("gyro.reset", "Whether it can be zeroed on demand."),
    _b("gyro.drift_compensation", "Whether the device compensates drift."),
)

COLOUR = _table(
    _l("colour.modes", "The modes offered (colour, reflected light, ambient)."),
    _l("colour.classes", "The colour names it reports."),
    _b("colour.raw_rgb", "Whether it gives raw red, green and blue."),
    _b("light.on", "Whether its light can be switched."),
)

TOUCH = _table(
    _l("touch.modes", "The modes offered (pressed, bumped count)."),
    _n("touch.debounce_ms", "ms", "The debounce time."),
)

DETECTIONS = _table(
    _t("model.sha256", "The checksum of the model that runs (AGENTS.md rule 7)."),
    _t("model.name", "The model's name."),
    _l("model.classes", "The classes the model reports."),
    _l("model.input_px", "The model's input size, width and height in pixels."),
    _n("threshold", "fraction", "The confidence below which a detection is dropped."),
    _e("compute.where", _DEVICE_HOST, "Where the model runs."),
    _b("depth.per_box", "Whether each box carries a depth."),
)

ODOMETRY = _table(
    _e("odometry.source", "wheels tracks visual", "What the odometry is computed from."),
    _t("odometry.frame", "The frame it is in."),
    _n("odometry.rate_hz", "Hz", "The rate."),
    _b("odometry.covariance", "Whether it gives a covariance."),
)

KIND_TERMS = {
    "depth_image": DEPTH_IMAGE,
    "image": IMAGE,
    "scan2d": SCAN2D,
    "tof8x8": TOF8X8,
    "range": RANGE,
    "imu": IMU,
    "gyro": GYRO,
    "colour": COLOUR,
    "touch": TOUCH,
    "detections": DETECTIONS,
    "odometry": ODOMETRY,
}


class VocabularyError(ValueError):
    """A declaration the vocabulary refuses: an unknown term, a wrong type, a kind not declared."""


def terms_for(kinds) -> dict[str, list[Term]]:
    """The terms a driver of these kinds may declare: the common block and its kinds', by name. A name two kinds both define
    (`exposure.auto`, `range.max_m`) lists each definition."""
    unknown = [k for k in kinds if k not in KIND_TERMS]
    if unknown:
        raise VocabularyError(f"no vocabulary for kind {unknown[0]!r} (the kinds are {sorted(KIND_TERMS)})")
    out: dict[str, list[Term]] = {name: [t] for name, t in COMMON.items()}
    for kind in kinds:
        for name, t in KIND_TERMS[kind].items():
            out.setdefault(name, []).append(t)
    return out


def check_value(term: Term, value, where: str | None = None) -> None:
    """Raise VocabularyError unless `value` is a value of the term's type."""
    where = where or term.name
    if term.type == "bool":
        ok = isinstance(value, bool)
    elif term.type == "number":
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    elif term.type == "enum":
        ok = value in term.values if isinstance(value, str) else False
    elif term.type == "text":
        ok = isinstance(value, str) and bool(value.strip())
    elif term.type == "list":
        ok = isinstance(value, (list, tuple))
    else:
        raise AssertionError(f"term {term.name} has the unknown type {term.type!r}")
    if not ok:
        want = f"one of {list(term.values)}" if term.type == "enum" else f"a {term.type}"
        raise VocabularyError(f"{where}: {value!r} is not {want}")


def validate_capabilities(capabilities, kinds) -> None:
    """Raise VocabularyError naming the first term that is unknown, of a kind the driver does not declare, or of the wrong type."""
    if not isinstance(capabilities, dict):
        raise VocabularyError(f"capabilities must be a dict of term to value, not {type(capabilities).__name__}")
    allowed = terms_for(kinds)
    for name, value in capabilities.items():
        if name not in allowed:
            owners = sorted(k for k, block in KIND_TERMS.items() if name in block)
            if owners:
                raise VocabularyError(
                    f"capability {name!r} belongs to the kind(s) {owners}, which the driver does not declare (it declares {sorted(kinds)})"
                )
            raise VocabularyError(f"capability {name!r} is not in the vocabulary: a driver never invents a term")
        errors = []
        for term in allowed[name]:
            try:
                check_value(term, value, name)
                break
            except VocabularyError as exc:
                errors.append(str(exc))
        else:
            raise VocabularyError(errors[0])
