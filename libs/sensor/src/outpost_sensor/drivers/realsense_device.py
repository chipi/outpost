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
    Identity,
    Intrinsics,
    Link,
    Setting,
    StreamMode,
    canonical_hash,
    usb_link_kind,
)

MODES = {
    "depth": StreamMode("depth", "depth_image", 848, 480, 30, "16UC1"),
    "color": StreamMode("color", "image", 640, 480, 30, "rgb8"),
}
OPTIONS_SOURCE = "https://github.com/IntelRealSense/librealsense/blob/master/include/librealsense2/h/rs_option.h"  # CHECK: the maker's own text for each option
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
        return Link(self._info(rs.camera_info.usb_type_descriptor) or None, port, hub)

    def _intrinsics_of(self, stream: str) -> Intrinsics:
        mode = self.mode(stream)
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
        return self._intrinsics_of(stream)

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
        return [self._cur[n] for n in MODES]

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

    def capabilities(self) -> dict:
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

    def settings(self) -> list[Setting]:
        """The projector's two options, each read from the device with its own bounds (RFC-0046 section 3.4a: a setting describes itself).
        CHECK: `supports`, `get_option` and `get_option_range` on the depth sensor, that `emitter_enabled` is 0.0 or 1.0, and that
        `laser_power` is in milliwatts on a D435f."""
        sensor = self._depth_sensor()
        out = []
        if sensor.supports(rs.option.emitter_enabled):
            out.append(Setting(
                "realsense.emitter_enabled", "bool", bool(sensor.get_option(rs.option.emitter_enabled)),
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
                "realsense.laser_power", "range", now,
                "How strongly the dot projector shines; more power lights farther, flatter surfaces.",
                OPTIONS_SOURCE, unit="mW", minimum=minimum, maximum=maximum, step=step))
        return out

    def apply(self, values: dict) -> None:
        """The declared settings to `set_option` calls. CHECK: that a value set while a pipeline runs takes effect on the next frames,
        and what the SDK does with `laser_power` while the emitter is off (it may raise, and the message is passed on)."""
        sensor = self._depth_sensor()
        options = {"realsense.emitter_enabled": rs.option.emitter_enabled, "realsense.laser_power": rs.option.laser_power}
        for name, value in values.items():
            if name not in options:
                raise DeviceError(f"no setting {name!r}")
            try:
                sensor.set_option(options[name], float(value))
            except RuntimeError as e:
                raise DeviceError(f"the device refused {name} = {value!r}: {e}") from None

    def start(self, names: list[str], modes: dict[str, StreamMode] | None = None) -> None:
        if not self._opened:
            raise DeviceError("device not open")
        for name in names:
            self.mode(name)
        self.stop()
        self._cur = {**MODES, **(modes or {})}  # a stream not asked for a mode is in the default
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
                data = np.asanyarray(frame.get_data()).copy()
                self._pending.append(Frame(name, seq, int(frame.get_timestamp() * 1e6), data, self._cur[name].encoding))
        return self._pending.pop(0) if self._pending else None


def detect() -> list[RealSenseDevice]:
    return [RealSenseDevice(d) for d in rs.context().query_devices()]
