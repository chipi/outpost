"""The D435f through pyrealsense2 (librealsense 2.59.2, the Linux wheel).

UNTESTED ON HARDWARE: written from pyrealsense2's own docstrings (2.59.2.11152). The first run on the
desk's camera is the test; the lines to check first are marked CHECK.
"""

import re
import time
from dataclasses import replace

import numpy as np
import pyrealsense2 as rs  # imported only by the driver's detect()

from outpost_sensor.device import (
    Device,
    DeviceError,
    Frame,
    Dump,
    Identity,
    Intrinsics,
    Link,
    MakerFact,
    Setting,
    StreamMode,
    canonical_hash,
    usb_link_kind,
    with_maker_facts,
)

MODES = {
    "depth": StreamMode("depth", "depth_image", 848, 480, 30, "16UC1"),
    "color": StreamMode("color", "image", 640, 480, 30, "rgb8"),
}
OPTIONS_SOURCE = "https://github.com/IntelRealSense/librealsense/blob/master/include/librealsense2/h/rs_option.h"  # CHECK: the maker's own text for each option
FILTERS_SOURCE = "https://github.com/IntelRealSense/librealsense/blob/master/include/librealsense2/hpp/rs_processing.hpp"  # the filter classes and their options
D400_DATASHEET = "https://www.realsenseai.com/wp-content/uploads/2026/03/RealSense-D400-Series-Datasheet-Mar-2026.pdf"
# The values this driver declares from the maker's document and not from the device (RFC-0046 sections 3.4a and 3.6), for the model the document is about. The quote is
# copied from the datasheet as fetched on 2026-12-16 (pdftotext, whitespace collapsed) and found there verbatim, in Table 3-17 (the D43x projector).
D435F_PRODUCT_ID = "0B07"
D435F_FACTS = (MakerFact("emitter.wavelength_m", 8.5e-07, D400_DATASHEET, "Laser Wavelength 850nm ± 10 nm nominal @ 20°C", "Table 3-17, Wide (D43x, D45x) Infrared Projector Parameters"),)
EMITTER, LASER = "realsense.emitter_enabled", "realsense.laser_power"
DECIMATION, SPATIAL, TEMPORAL, HOLE_FILLING, THRESHOLD, THRESHOLD_MIN, THRESHOLD_MAX = (
    "realsense.decimation_magnitude", "realsense.spatial_filter", "realsense.temporal_filter", "realsense.hole_filling", "realsense.threshold_filter",
    "realsense.threshold_min_m", "realsense.threshold_max_m")
# the hole-filling filter's modes, by the numbers rs_processing.hpp gives them (0 from the left neighbour, 1 the neighbour furthest from the sensor, 2 the closest)
HOLE_MODES = {"off": None, "from_left": 0, "farthest_around": 1, "nearest_around": 2}
KINDS = {"depth":(rs.stream.depth, rs.format.z16), "color": (rs.stream.color, rs.format.rgb8)}


def _distortion(i) -> tuple[str | None, tuple[float, ...]]:
    """The intrinsics' distortion model (librealsense's `rs2_distortion`, rs_types.h) in ROS's name, with its coefficients: Brown-Conrady, whose order is
    [k1, k2, p1, p2, k3] like ROS's plumb_bob, and Kannala-Brandt's four. The unmodified and the modified Brown-Conrady are both named plumb_bob (our
    mapping: the header does not say how a consumer should treat the modification). The inverse Brown-Conrady, the F-Theta and "none" are not named
    and no coefficients go out: the header calls the first an inverse of the model ROS names, which is not the same function.
    CHECK on a device: `i.model` and `i.coeffs` (pyrealsense2's `rs.intrinsics`, named after the header's fields; the binding was not installed
    when this was written), and which model the D435f reports for depth and colour (`outpost-sensor check` prints the intrinsics)."""
    kind = str(getattr(getattr(i, "model", None), "name", "")).lower()  # by the member's name, not rs.distortion.X: the binding's spellings are unchecked
    coeffs = tuple(float(c) for c in getattr(i, "coeffs", ()))
    if kind in ("brown_conrady", "modified_brown_conrady"):
        return "plumb_bob", coeffs[:5]
    if kind == "kannala_brandt4":
        return "equidistant", coeffs[:4]
    return None, ()


class RealSenseDevice(Device):
    def __init__(self, dev: "rs.device"):
        self._dev = dev
        self.serial = dev.get_info(rs.camera_info.serial_number)
        self._pipeline = None
        self._profile = None
        self._opened = False
        self._pending: list[Frame] = []
        self._last_seq: dict[str, int] = {}
        self._cur = dict(MODES)  # the mode each stream has now: this driver's default until `start` is given another
        # The host post-processing filters (R11), all off in a baseline session: librealsense's own filters, run here on each depth frame in `read`. The threshold's
        # range is the filter's own default until it is set. CHECK: that these are the values `rs.threshold_filter()` starts with (the C++ constructor's 0.15 m and 4 m).
        self._post = {DECIMATION: 1, SPATIAL: False, TEMPORAL: False, HOLE_FILLING: "off", THRESHOLD: False, THRESHOLD_MIN: None, THRESHOLD_MAX: None}
        self._filters = None

    def open(self) -> None:
        self._opened = True  # the pipeline claims the USB device at start; librealsense has no earlier claim

    def close(self) -> None:
        self.stop()
        self._opened = False

    def _info(self, field) -> str:
        return self._dev.get_info(field) if self._dev.supports(field) else ""

    def identity(self) -> Identity:
        return Identity(
            "Intel RealSense",
            self._info(rs.camera_info.name),
            self.serial,
            self._info(rs.camera_info.firmware_version),
            self._info(rs.camera_info.product_id),  # librealsense has no hardware revision; the product id says the variant
            rs.__version__,
            None,  # the vendor id is not read here, and not guessed
            self._info(rs.camera_info.product_id) or None,  # the USB product id, as the hardware_revision above
        )

    def link(self) -> Link:
        port = self._info(rs.camera_info.physical_port) or None
        # CHECK: on Linux the port is a sysfs path ending "/2-1.4/2-1.4:1.0": a dotted bus-port "2-1.4" is behind a hub
        found = re.search(r"(\d+)-([\d.]+)(?::[\d.]+)?$", port or "")
        hub = None if found is None else "." in found.group(2)
        return Link(self._info(rs.camera_info.usb_type_descriptor) or None, port, hub, "usb")

    def _intrinsics_of(self, stream: str) -> Intrinsics:
        mode = self._cur[stream]  # the profile the device lists, before any host filter changes the image
        kind, fmt = KINDS[stream]
        for sensor in self._dev.query_sensors():
            for profile in sensor.get_stream_profiles():
                if (
                    profile.stream_type() == kind
                    and profile.format() == fmt
                    and profile.fps() == mode.fps
                    and profile.is_video_stream_profile()
                ):
                    video = profile.as_video_stream_profile()
                    if (video.width(), video.height()) == (mode.width, mode.height):
                        i = video.get_intrinsics()
                        model, coeffs = _distortion(i)
                        return Intrinsics(i.width, i.height, i.fx, i.fy, i.ppx, i.ppy, model, coeffs)
        raise DeviceError(f"the device has no {stream} mode {mode.width}x{mode.height} at {mode.fps}")

    def intrinsics(self, stream: str) -> Intrinsics:
        k = self._intrinsics_of(stream)
        m = self._post[DECIMATION]
        if stream == "depth" and m > 1:  # a decimated image is the same view in 1/m of the pixels; CHECK against a processed frame's own profile intrinsics
            k = replace(k, width=k.width // m, height=k.height // m, fx=k.fx / m, fy=k.fy / m, cx=k.cx / m, cy=k.cy / m)
        return k

    def calibration(self) -> tuple[dict, str]:
        # What librealsense reports for the two modes, not the device's raw calibration table: the hash
        # moves when the intrinsics or the depth-to-colour extrinsics move.
        depth, color = self._intrinsics_of("depth"), self._intrinsics_of("color")
        cal = {"depth": depth.to_dict(), "color": color.to_dict()}
        ext = self._extrinsics_depth_to_color()
        if ext is not None:
            cal["depth_to_color"] = ext
        return cal, canonical_hash(cal)

    def _extrinsics_depth_to_color(self) -> dict | None:
        profiles = {}
        for sensor in self._dev.query_sensors():
            for profile in sensor.get_stream_profiles():
                profiles.setdefault(profile.stream_type(), profile)
        if rs.stream.depth in profiles and rs.stream.color in profiles:
            e = profiles[rs.stream.depth].get_extrinsics_to(profiles[rs.stream.color])
            return {"rotation": list(e.rotation), "translation": list(e.translation)}
        return None

    def streams(self) -> list[StreamMode]:
        modes = {n: self._cur[n] for n in MODES}
        m = self._post[DECIMATION]
        if m > 1:  # the decimation filter divides the depth image's size (apply has checked that the mode divides by m); CHECK that librealsense rounds the same way: `read` says if not
            modes["depth"] = replace(modes["depth"], width=modes["depth"].width // m, height=modes["depth"].height // m)
        return list(modes.values())

    def available_modes(self) -> dict[str, list[StreamMode]]:
        """The video profiles the SDK lists for the stream's type and the format this driver publishes (z16 for depth, rgb8 for colour): width, height and
        rate, the default first. A stream the SDK lists nothing for keeps its default alone. CHECK on a device: that `get_stream_profiles`, `stream_type`,
        `format`, `fps`, `is_video_stream_profile`, `as_video_stream_profile`, `width` and `height` are the names (they are the ones `_intrinsics_of` already
        uses), that the D435f lists rgb8 for colour at all (its colour sensor may offer yuyv and not rgb8, which librealsense converts: then the SDK lists
        the converted profile or none), and that the default `MODES` is among the listed."""
        out = {}
        for name, default in MODES.items():
            kind, fmt = KINDS[name]
            found = set()
            try:
                for sensor in self._dev.query_sensors():
                    for profile in sensor.get_stream_profiles():
                        if profile.stream_type() == kind and profile.format() == fmt and profile.is_video_stream_profile():
                            video = profile.as_video_stream_profile()
                            found.add((video.width(), video.height(), profile.fps()))
            except RuntimeError:
                found = set()
            found.discard((default.width, default.height, default.fps))
            out[name] = [default] + [replace(default, width=w, height=h, fps=f) for w, h, f in sorted(found, reverse=True)]
        return out

    def _stream_types(self) -> set:
        return {p.stream_type() for sensor in self._dev.query_sensors() for p in sensor.get_stream_profiles()}

    def _maker_facts(self) -> tuple:
        return D435F_FACTS if self._info(rs.camera_info.product_id).upper() == D435F_PRODUCT_ID else ()

    def capabilities(self) -> dict:
        return with_maker_facts(self._read_capabilities(), self._maker_facts())[0]

    def capability_origins(self) -> dict:
        return with_maker_facts(self._read_capabilities(), self._maker_facts())[1]

    def _read_capabilities(self) -> dict:
        """What is read from the device (CONTRACT.md "Drivers": only what is read). A fixed fact of the D435f (active stereo, the 850 nm dot
        projector, depth computed on the camera) is on its sensor page, not declared here. Time and sync are not checked, and the on-chip
        self-calibration exists but was not tried, so they are left out."""
        ident = self.identity()
        link = self.link()
        caps = {
            "identity.maker": ident.maker,
            "identity.model": ident.model,
            "identity.serial": ident.serial,
            "identity.hardware_revision": ident.hardware_revision,
            "firmware.version": ident.firmware,
            "rate.modes_hz": sorted({m.fps for m in self.streams()}),
            "calibration.read": True,
        }
        try:
            caps["emitter.present"] = bool(self._depth_sensor().supports(rs.option.emitter_enabled))  # CHECK: the depth sensor supports emitter_enabled on a D435f
        except RuntimeError:
            pass
        try:
            types = self._stream_types()  # CHECK: the stream types of the profiles the SDK lists: colour, infrared, and the IMU's gyro and accelerometer
            caps["streams.color"] = rs.stream.color in types
            caps["streams.infrared"] = rs.stream.infrared in types
            caps["imu.present"] = bool({rs.stream.gyro, rs.stream.accel} & types)
        except RuntimeError:
            pass
        caps.update({"filters.spatial": "host", "filters.temporal": "host", "filters.hole_filling": "host", "filters.decimation": "host"})  # the settings below run them, here
        if ident.hardware_revision:
            caps["identity.usb_pid"] = ident.hardware_revision
        kind = usb_link_kind(link.usb_speed)
        if kind:
            caps["link.kind"] = kind
        if link.usb_speed:
            caps["link.speed"] = link.usb_speed
        if link.port_path:
            caps["link.port_path"] = link.port_path
        return caps

    def _depth_sensor(self):
        return self._dev.first_depth_sensor()

    def _post_filters(self) -> dict:
        """The librealsense filters of a session, made once and made again at each start (the temporal filter keeps frames). CHECK: that these class names and
        `process` are pyrealsense2's (the C++ ones are in rs_processing.hpp, and the binding was not installed here)."""
        if self._filters is None:
            self._filters = {"threshold": rs.threshold_filter(), "decimation": rs.decimation_filter(), "spatial": rs.spatial_filter(),
                             "temporal": rs.temporal_filter(), "hole_filling": rs.hole_filling_filter()}
        return self._filters

    def settings(self) -> list[Setting]:
        """The projector's two options and the host filters, each read from the device or the filter with its own bounds (RFC-0046 section 3.4a: a setting
        describes itself). CHECK: `supports`, `get_option` and `get_option_range` on the depth sensor, that `emitter_enabled` is 0.0 or 1.0, and that
        `laser_power` is in milliwatts on a D435f; and, on the filters, `get_option_range` of `min_distance`, `max_distance` and `filter_magnitude`."""
        sensor = self._depth_sensor()
        out = []
        if sensor.supports(rs.option.emitter_enabled):
            out.append(Setting(
                EMITTER, "bool", bool(sensor.get_option(rs.option.emitter_enabled)),
                "Whether the infrared dot projector is on; stereo depth on a plain surface needs it.",
                OPTIONS_SOURCE, term="emitter.on"))
        if sensor.supports(rs.option.laser_power):
            r = sensor.get_option_range(rs.option.laser_power)
            minimum, maximum, step = float(r.min), float(r.max), float(r.step) or None
            now = float(sensor.get_option(rs.option.laser_power))
            if step is not None:  # the device may report a value between its own steps, which a Setting refuses: declare the nearest step
                now = minimum + round((now - minimum) / step) * step
                if now > maximum:
                    now -= step
            out.append(Setting(
                LASER, "range", now,
                "How strongly the dot projector shines; more power lights farther, flatter surfaces.",
                OPTIONS_SOURCE, unit="mW", minimum=minimum, maximum=maximum, step=step))
        filters = self._post_filters()
        top = float(filters["decimation"].get_option_range(rs.option.filter_magnitude).max)
        out.append(Setting(
            DECIMATION, "range", self._post[DECIMATION],
            "The decimation filter's magnitude: 1 is off, 2 halves the depth image's width and height, and so on; it must divide both (a host filter, run on each depth frame here).",
            FILTERS_SOURCE, unit="x", minimum=1, maximum=top, step=1))
        out.append(Setting(SPATIAL, "bool", self._post[SPATIAL],
                           "The spatial filter, which smooths the depth between neighbouring pixels; off in a baseline session (a host filter).", FILTERS_SOURCE))
        out.append(Setting(TEMPORAL, "bool", self._post[TEMPORAL],
                           "The temporal filter, which smooths the depth over earlier frames; off in a baseline session (a host filter).", FILTERS_SOURCE))
        out.append(Setting(HOLE_FILLING, "enum", self._post[HOLE_FILLING],
                           "The hole-filling filter's mode: off, the value from the left neighbour, from the neighbour furthest from the sensor, or the closest (a host filter).",
                           FILTERS_SOURCE, values=tuple(HOLE_MODES)))
        out.append(Setting(THRESHOLD, "bool", self._post[THRESHOLD],
                           "The threshold filter, which drops depth nearer than the minimum or farther than the maximum below; off in a baseline session (a host filter).", FILTERS_SOURCE))
        for name, option, what in ((THRESHOLD_MIN, rs.option.min_distance, "The nearest depth the threshold filter keeps."),
                                   (THRESHOLD_MAX, rs.option.max_distance, "The farthest depth the threshold filter keeps.")):
            r = filters["threshold"].get_option_range(option)
            value = self._post[name] if self._post[name] is not None else float(r.default)
            out.append(Setting(name, "range", value, what, FILTERS_SOURCE, unit="m", minimum=float(r.min), maximum=float(r.max), step=float(r.step) or None))
        return out

    def _set_filter(self, name: str, value) -> None:
        f = self._post_filters()
        if name == DECIMATION:
            f["decimation"].set_option(rs.option.filter_magnitude, float(value))
        elif name == HOLE_FILLING and HOLE_MODES[value] is not None:
            f["hole_filling"].set_option(rs.option.holes_fill, float(HOLE_MODES[value]))
        elif name == THRESHOLD_MIN:
            f["threshold"].set_option(rs.option.min_distance, float(value))
        elif name == THRESHOLD_MAX:
            f["threshold"].set_option(rs.option.max_distance, float(value))

    def apply(self, values: dict) -> bool:
        """The declared settings to `set_option` calls, on the depth sensor for the projector and on the filter for a filter. CHECK: that a value set while a pipeline
        runs takes effect on the next frames, and what the SDK does with `laser_power` while the emitter is off (it may raise, and the message is passed on).
        True when a change moved the depth image's size (decimation), so the reader re-baselines the counters."""
        sensor = self._depth_sensor()
        options = {EMITTER: rs.option.emitter_enabled, LASER: rs.option.laser_power}
        for name in values:
            if name not in options and name not in self._post:
                raise DeviceError(f"no setting {name!r}")
        if DECIMATION in values:
            m, depth = int(values[DECIMATION]), self._cur["depth"]
            if depth.width % m or depth.height % m:
                raise DeviceError(f"{DECIMATION} = {m}: the depth mode {depth.width} x {depth.height} does not divide by it")
        before = self._post[DECIMATION]
        for name, value in values.items():
            if name in options:
                try:
                    sensor.set_option(options[name], float(value))
                except RuntimeError as e:
                    raise DeviceError(f"the device refused {name} = {value!r}: {e}") from None
            else:
                self._post[name] = int(value) if name == DECIMATION else value
                self._set_filter(name, self._post[name])
        self._pending = []  # frames processed before the change have the old size
        return self._post[DECIMATION] != before

    def start(self, names: list[str], modes: dict[str, StreamMode] | None = None) -> None:
        if not self._opened:
            raise DeviceError("device not open")
        for name in names:
            self.mode(name)
        self.stop()
        self._cur = {**MODES, **(modes or {})}  # a stream not asked for a mode is in the default
        self._filters = None  # made again: the temporal filter keeps frames of the last run
        for name, value in self._post.items():
            if name in (DECIMATION, HOLE_FILLING) or (name in (THRESHOLD_MIN, THRESHOLD_MAX) and value is not None):
                self._set_filter(name, value)
        config = rs.config()
        config.enable_device(self.serial)
        for name in names:
            mode = self._cur[name]
            kind, fmt = KINDS[name]
            config.enable_stream(kind, mode.width, mode.height, fmt, mode.fps)
        pipeline = rs.pipeline()
        pipeline.start(config)
        self._pipeline = pipeline
        self._names = list(names)
        self._last_seq = {}

    def stop(self) -> None:
        if self._pipeline is not None:
            self._pipeline.stop()
            self._pipeline = None
        self._pending = []

    def settings_dump(self) -> Dump | None:
        """librealsense's advanced-mode JSON of the settings the camera runs with (the file the RealSense Viewer saves as a preset): `serialize_json` of
        `rs400_advanced_mode`. None for a device that is not a D400 or whose advanced mode is off: this driver does not switch advanced mode on, which
        resets the camera. CHECK on a device: `rs.rs400_advanced_mode(dev)`, `is_enabled()` and `serialize_json()` (the C++ names, `rs_advanced_mode.hpp` and
        `rs_serializable_device.hpp`; the binding was not installed here), that the JSON is the same bytes for the same settings, and that it holds the post-processing
        filters' values (it holds the camera's own, not the host filters', which are in `realsense.*` settings)."""
        try:
            advanced = rs.rs400_advanced_mode(self._dev)
            if not advanced.is_enabled():
                return None
            text = advanced.serialize_json()
        except (RuntimeError, AttributeError):
            return None
        return Dump(text.encode(), "realsense-advanced-mode-json", f"{self.serial}-advanced-mode.json")

    def _filtered(self, frame):
        """The depth frame's data after the filters that are on, in the order threshold, decimation, spatial, temporal, hole filling. CHECK: that `process`
        takes the frameset's frame and returns one with `get_data`, and Intel's own advice on the order (its examples run spatial and temporal in the
        disparity domain, between a depth-to-disparity and a disparity-to-depth transform, which this does not do)."""
        f, p, out = self._post_filters(), self._post, frame
        if p[THRESHOLD]:
            out = f["threshold"].process(out)
        if p[DECIMATION] > 1:
            out = f["decimation"].process(out)
        if p[SPATIAL]:
            out = f["spatial"].process(out)
        if p[TEMPORAL]:
            out = f["temporal"].process(out)
        if p[HOLE_FILLING] != "off":
            out = f["hole_filling"].process(out)
        return out.get_data()

    @staticmethod
    def _exposure_us(frame) -> float | None:
        """The frame's exposure time in microseconds from its metadata (`RS2_FRAME_METADATA_ACTUAL_EXPOSURE`, which librealsense documents in microseconds). CHECK on a device:
        that the D435f's colour frames carry it under this driver's backend (metadata needs the kernel patch or the UVC metadata path); a frame without it gives None, which the
        stats show as "not given", never a zero."""
        try:
            key = rs.frame_metadata_value.actual_exposure
            return float(frame.get_frame_metadata(key)) if frame.supports_frame_metadata(key) else None
        except Exception:
            return None

    def read(self, timeout: float) -> Frame | None:
        if self._pipeline is None:
            time.sleep(timeout)
            return None
        if not self._pending:
            ok, frames = self._pipeline.try_wait_for_frames(int(timeout * 1000))
            if not ok:
                return None
            for frame in frames:
                name = "depth" if frame.get_profile().stream_type() == rs.stream.depth else "color"
                seq = frame.get_frame_number()
                if self._last_seq.get(name) == seq:
                    continue  # a composite repeats the slower stream's last frame; deliver each once
                self._last_seq[name] = seq
                data = np.asanyarray(self._filtered(frame) if name == "depth" else frame.get_data()).copy()
                mode = self.mode(name)
                if data.shape[:2] != (mode.height, mode.width):
                    raise DeviceError(f"the {name} frame is {data.shape[1]} x {data.shape[0]}, the stream declares {mode.width} x {mode.height}: the filters gave another size than the driver declared")
                self._pending.append(Frame(name, seq, int(frame.get_timestamp() * 1e6), data, self._cur[name].encoding, self._exposure_us(frame) if name == "color" else None))
        return self._pending.pop(0) if self._pending else None


def detect() -> list[RealSenseDevice]:
    return [RealSenseDevice(d) for d in rs.context().query_devices()]
