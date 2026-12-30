"""The browser's face: the Foxglove WebSocket protocol (ADR-0042 decision 4). Per sensor `<name>`:
`/<name>/depth` as a RawImage (16UC1, mm), `/<name>/color` as a CompressedImage (JPEG, encoded here from the driver's rgb8 frame, or the driver's own JPEG passed
through), `/<name>/depth_confidence` as a RawImage (mono8), `/<name>/imu` as protobuf (outpost.Imu, imuproto.py), `/<name>/pose` as a PoseInFrame (decision 8,
amended 2026-12-20), `/<name>/calibration` as a
CameraCalibration (one message for each image stream, its frame_id the image's), `/<name>/stats` as protobuf (outpost.SensorStats, statsproto.py), and for a device that sends its own state (the phone) `/<name>/phone_status` as protobuf
(outpost.PhoneStatus, phonestatusproto.py; ADR-0042's amendment of 2026-12-20). A detections stream is
`/<name>/detections` as foxglove.ImageAnnotations (decision 8): a box is a LineLoop in the image's pixels and its label a text, "person 0.87 · 1.42 m".
The model is named by its sha256 in the channel's metadata (`model.sha256`, `model.name`), in the advertisement and in a recording.
A scan2d stream is `/<name>/scan` as foxglove.LaserScan (decision 8): one message a revolution, REP-103 angles and REP-117 special values in its ranges; the range
limits, which the message has no field for, are in the channel's metadata (`scan.range_min_m`, `scan.range_max_m`).

The server has its own foxglove Context, so two readers in one process (the tests) do not share
channels. Message time is the device's clock (a field); the log time is the host's."""

import io
import math
import time

import foxglove
from foxglove import channels as fc
from foxglove import messages as fm
import numpy as np
from PIL import Image

from outpost_sensor import imuproto, phonestatusproto, readingproto, statsproto
from outpost_sensor.device import (
    ENCODINGS, JPEG_ENCODING, KINDS, READING_KINDS, SCAN_ENCODING, SCAN_ROWS, TRACKING, DetectionSet, Frame, ImuSample, Intrinsics, PoseSample, ReadingSample, StreamMode, check_detection_set,
)
from outpost_sensor.entrance import Entrance
from outpost_sensor.net import LOOPBACK, require_loopback, require_port
from outpost_sensor.wsgate import WsGate

OUTLINE = fm.Color(r=0.16, g=0.85, b=0.45, a=1.0)
LABEL_BG = fm.Color(r=0.0, g=0.0, b=0.0, a=0.6)
LABEL_FG = fm.Color(r=1.0, g=1.0, b=1.0, a=1.0)

class StatsChannel:
    """`/<name>/stats`: `outpost.SensorStats` as protobuf (statsproto.py), its schema advertised like the Foxglove ones. `log` takes the dict `Reader.stats_message()` makes."""

    def __init__(self, name: str, context):
        schema = foxglove.Schema(name=f"{statsproto.PACKAGE}.{statsproto.NAME}", encoding="protobuf", data=statsproto.descriptor_set())
        self.topic, self.schema, self.metadata = f"/{name}/stats", schema.name, {}  # what a run's writer needs of a channel: its topic, schema name and metadata
        self._channel = foxglove.Channel(f"/{name}/stats", schema=schema, message_encoding="protobuf", context=context)

    def log(self, message: dict, log_time: int | None = None) -> None:
        self._channel.log(statsproto.encode(message), **({} if log_time is None else {"log_time": log_time}))

    def encode(self, message: dict) -> bytes:
        return statsproto.encode(message)


class ImuChannel:
    """`/<name>/imu`: `outpost.Imu` as protobuf (imuproto.py), its schema advertised as the stats' is. Its frame_id is `<name>_imu`."""

    def __init__(self, name: str, mode: StreamMode, context):
        self.name, self.mode = name, mode
        schema = foxglove.Schema(name=f"{imuproto.PACKAGE}.{imuproto.NAME}", encoding="protobuf", data=imuproto.descriptor_set())
        self.topic, self.schema, self.metadata = f"/{name}/{mode.name}", schema.name, {}
        self._channel = foxglove.Channel(f"/{name}/{mode.name}", schema=schema, message_encoding="protobuf", context=context)

    def encode(self, sample: ImuSample) -> bytes:
        return imuproto.encode(sample, f"{self.name}_{self.mode.name}")

    def log(self, sample: ImuSample, log_time: int | None = None) -> None:
        self._channel.log(self.encode(sample), **({} if log_time is None else {"log_time": log_time}))


class ReadingChannel:
    """`/<name>/<stream>` of a range, colour or touch stream: `outpost.Reading` as protobuf (readingproto.py), advertised as the imu's is. Its frame_id is `<name>_<stream>`."""

    def __init__(self, name: str, mode: StreamMode, context):
        self.name, self.mode = name, mode
        schema = foxglove.Schema(name=f"{readingproto.PACKAGE}.{readingproto.NAME}", encoding="protobuf", data=readingproto.descriptor_set())
        self.topic, self.schema, self.metadata = f"/{name}/{mode.name}", schema.name, {"kind": mode.kind}
        self._channel = foxglove.Channel(f"/{name}/{mode.name}", schema=schema, message_encoding="protobuf", context=context, metadata=self.metadata)

    def encode(self, sample: ReadingSample) -> bytes:
        return readingproto.encode(sample, f"{self.name}_{self.mode.name}", self.mode.kind)

    def log(self, sample: ReadingSample, log_time: int | None = None) -> None:
        self._channel.log(self.encode(sample), **({} if log_time is None else {"log_time": log_time}))


class PhoneStatusChannel:
    """`/<name>/phone_status`: `outpost.PhoneStatus` as protobuf (phonestatusproto.py), advertised like the stats'. Not a stream the operator switches: a message goes out when the
    phone sends its `status`, which it does while any stream runs. Its frame_id is `<name>_phone`."""

    def __init__(self, name: str, context):
        self.name = name
        schema = foxglove.Schema(name=f"{phonestatusproto.PACKAGE}.{phonestatusproto.NAME}", encoding="protobuf", data=phonestatusproto.descriptor_set())
        self.topic, self.schema, self.metadata = f"/{name}/phone_status", schema.name, {}
        self._channel = foxglove.Channel(f"/{name}/phone_status", schema=schema, message_encoding="protobuf", context=context)

    def encode(self, status: dict) -> bytes:
        return phonestatusproto.encode(status, f"{self.name}_phone")

    def log(self, status: dict, log_time: int | None = None) -> None:
        self._channel.log(self.encode(status), **({} if log_time is None else {"log_time": log_time}))


def rotation_quaternion(m: tuple[float, ...]) -> tuple[float, float, float, float]:
    """x, y, z, w of the rotation in a 4 x 4 transform given as 16 numbers in column-major order (its upper left 3 x 3 is the rotation), by the largest
    diagonal term's branch (Shepperd's), which keeps the square root's argument away from 0."""
    r00, r10, r20, r01, r11, r21, r02, r12, r22 = m[0], m[1], m[2], m[4], m[5], m[6], m[8], m[9], m[10]
    trace = r00 + r11 + r22
    if trace > 0:
        s = math.sqrt(trace + 1.0) * 2
        return (r21 - r12) / s, (r02 - r20) / s, (r10 - r01) / s, 0.25 * s
    if r00 >= r11 and r00 >= r22:
        s = math.sqrt(1.0 + r00 - r11 - r22) * 2
        return 0.25 * s, (r01 + r10) / s, (r02 + r20) / s, (r21 - r12) / s
    if r11 >= r22:
        s = math.sqrt(1.0 + r11 - r00 - r22) * 2
        return (r01 + r10) / s, 0.25 * s, (r12 + r21) / s, (r02 - r20) / s
    s = math.sqrt(1.0 + r22 - r00 - r11) * 2
    return (r02 + r20) / s, (r12 + r21) / s, 0.25 * s, (r10 - r01) / s


def pose_in_frame(name: str, sample: PoseSample) -> fm.PoseInFrame:
    """The sample as a PoseInFrame: the device's camera in the frame `<name>_world`, the device's own world frame (a message has no field for the tracking state, so
    the reader publishes only a pose whose state is `normal`, and the channel's metadata says so: PoseChannel)."""
    t = sample.transform
    x, y, z, w = rotation_quaternion(t)
    return fm.PoseInFrame(timestamp=_stamp(sample.device_ns), frame_id=f"{name}_world",
                          pose=fm.Pose(position=fm.Vector3(x=t[12], y=t[13], z=t[14]), orientation=fm.Quaternion(x=x, y=y, z=z, w=w)))


class PoseChannel:
    """`/<name>/pose`: foxglove.PoseInFrame in `<name>_world`. The tracking state is in the channel's metadata (`tracking.published`: the only state a message is
    published in), and a pose in another state is not published (CONTRACT.md): PoseInFrame has no field for it, and metadata is fixed when the channel opens."""

    def __init__(self, name: str, mode: StreamMode, context):
        self.name, self.mode = name, mode
        self.topic, self.schema = f"/{name}/{mode.name}", "foxglove.PoseInFrame"
        self.metadata = {"frame_id": f"{name}_world", "tracking.published": "normal", "tracking.states": ",".join(TRACKING),
                         "pose": "the camera's pose in the device's own world frame, its origin where the device's session began"}
        self._channel = fc.PoseInFrameChannel(self.topic, context=context, metadata=self.metadata)

    def encode(self, sample: PoseSample) -> bytes:
        return pose_in_frame(self.name, sample).encode()

    def log(self, sample: PoseSample, log_time: int | None = None) -> None:
        self._channel.log(pose_in_frame(self.name, sample), **({} if log_time is None else {"log_time": log_time}))


def _stamp(ns: int) -> fm.Timestamp:
    return fm.Timestamp(sec=ns // 1_000_000_000, nsec=ns % 1_000_000_000)


def raw_image(name: str, mode: StreamMode, frame: Frame) -> fm.RawImage:
    """The message of a frame: the browser face's, and a recording's."""
    dtype, _ = ENCODINGS[frame.encoding]
    data = frame.data.astype(dtype, copy=False)
    height, width = data.shape[:2]
    return fm.RawImage(
        timestamp=_stamp(frame.device_ns),
        frame_id=f"{name}_{mode.name}",
        width=width,
        height=height,
        encoding=frame.encoding,
        step=data.strides[0],
        data=data.tobytes(),
    )


JPEG_FORMAT = "jpeg"


def compressed_image(name: str, mode: StreamMode, frame: Frame) -> fm.CompressedImage:
    """The message of a colour frame: the driver's rgb8 array as a JPEG at Pillow's default quality (the reader's current choice, libs/sensor/CONTRACT.md; it is
    not a decision of the ADR). The reader encodes on the host: a driver hands over rgb8 and never an encoder's output."""
    if frame.encoding == JPEG_ENCODING:  # a device that compresses (the phone) hands over its JPEG, and it is published as it came
        return fm.CompressedImage(timestamp=_stamp(frame.device_ns), frame_id=f"{name}_{mode.name}", data=frame.data.tobytes(), format=JPEG_FORMAT)
    if frame.encoding != "rgb8":
        raise ValueError(f"stream {mode.name!r}: a colour frame is rgb8 or jpeg from a driver, got {frame.encoding!r}")
    out = io.BytesIO()
    Image.fromarray(frame.data).save(out, format="JPEG")
    return fm.CompressedImage(timestamp=_stamp(frame.device_ns), frame_id=f"{name}_{mode.name}", data=out.getvalue(), format=JPEG_FORMAT)


def label_text(label: str, confidence: float, distance_m: float | None) -> str:
    """A box's label: the class, the confidence to two places, and the distance where there is one. ImageAnnotations has no field for either number, so the
    text carries them and the viewer's floor reads the confidence back from it (libs/web/viewer/CONTRACT.md)."""
    return f"{label} {confidence:.2f}" + (f" · {distance_m:.2f} m" if distance_m is not None else "")


def image_annotations(image: StreamMode, d: DetectionSet) -> fm.ImageAnnotations:
    """The boxes of a set as foxglove.ImageAnnotations, in the image's pixels: an outline and a label for each. A set without its model's checksum is
    refused here (ValueError): nothing unnamed is published or recorded."""
    check_detection_set(d)
    stamp, w, h = _stamp(d.device_ns), image.width, image.height
    points, texts = [], []
    for b in d.boxes:
        x0, y0, x1, y1 = b.x * w, b.y * h, (b.x + b.w) * w, (b.y + b.h) * h
        points.append(fm.PointsAnnotation(
            timestamp=stamp, type=fm.PointsAnnotationType.LineLoop, outline_color=OUTLINE, thickness=2.0,
            points=[fm.Point2(x=x0, y=y0), fm.Point2(x=x1, y=y0), fm.Point2(x=x1, y=y1), fm.Point2(x=x0, y=y1)],
        ))
        texts.append(fm.TextAnnotation(timestamp=stamp, position=fm.Point2(x=x0, y=y0), text=label_text(b.label, b.confidence, b.distance_m),
                                       font_size=max(10.0, h / 24), text_color=LABEL_FG, background_color=LABEL_BG))
    return fm.ImageAnnotations(points=points, texts=texts)


def model_metadata(capabilities: dict) -> dict[str, str]:
    """A channel's metadata from the device's declaration: what names the model of a detections channel (`model.sha256` and `model.name`, AGENTS.md rule 7),
    and the range limits of a scan channel (`scan.range_min_m` and `scan.range_max_m`, the first mode's, as text). Each channel keeps the keys it owns."""
    out = {k: capabilities[k] for k in ("model.sha256", "model.name") if isinstance(capabilities.get(k), str)}
    for k in ("scan.range_min_m", "scan.range_max_m"):
        v = capabilities.get(k)
        if isinstance(v, (list, tuple)) and v:
            out[k] = repr(float(v[0]))
    return out


class DetectionChannels:
    """The `/<name>/<stream>` channel of a detections stream, foxglove.ImageAnnotations, in a Context of the caller's; its metadata names the model."""

    def __init__(self, name: str, mode: StreamMode, image: StreamMode, context, model: dict[str, str] | None = None):
        self.name, self.mode, self.image = name, mode, image
        self.topic, self.schema = f"/{name}/{mode.name}", "foxglove.ImageAnnotations"
        self.metadata = {k: v for k, v in (model or {}).items() if k.startswith("model.")}
        self._channel = fc.ImageAnnotationsChannel(self.topic, context=context, metadata=self.metadata)

    def encode(self, d: DetectionSet) -> bytes:
        return image_annotations(self.image, d).encode()

    def log(self, d: DetectionSet, log_time: int | None = None) -> None:
        self._channel.log(image_annotations(self.image, d), **({} if log_time is None else {"log_time": log_time}))


class ImageChannel:
    """A depth stream, and a depth confidence stream (mono8), is a RawImage (decision 8: raw first); a colour image is a CompressedImage."""

    def __init__(self, name: str, mode: StreamMode, context):
        self.name, self.mode = name, mode
        self.topic, self.metadata = f"/{name}/{mode.name}", {}
        if mode.kind in ("depth_image", "depth_confidence"):
            self._channel, self._message, self.schema = fc.RawImageChannel(self.topic, context=context), raw_image, "foxglove.RawImage"
        else:
            self._channel, self._message, self.schema = fc.CompressedImageChannel(self.topic, context=context), compressed_image, "foxglove.CompressedImage"

    def encode(self, frame: Frame) -> bytes:
        return self._message(self.name, self.mode, frame).encode()

    def log(self, frame: Frame, log_time: int | None = None) -> None:
        self._channel.log(self._message(self.name, self.mode, frame), **({} if log_time is None else {"log_time": log_time}))


IDENTITY_POSE = fm.Pose(position=fm.Vector3(x=0.0, y=0.0, z=0.0), orientation=fm.Quaternion(x=0.0, y=0.0, z=0.0, w=1.0))


def laser_scan(name: str, mode: StreamMode, frame: Frame) -> fm.LaserScan:
    """The message of a revolution: the driver's 2 x N float32 array (ranges in metres with REP-117's +inf, -inf and NaN, intensities) as one LaserScan whose beams
    are N equally spaced bearings from -pi, counterclockwise about z (CONTRACT.md: the scan's frame and grid). The driver has already put each reading in its beam,
    in REP-103; the message adds only the grid."""
    if frame.encoding != SCAN_ENCODING or not (isinstance(frame.data, np.ndarray) and frame.data.shape == (SCAN_ROWS, mode.width)):
        raise ValueError(f"stream {mode.name!r}: a scan frame is {SCAN_ROWS} x {mode.width} {SCAN_ENCODING!r}, got {getattr(frame.data, 'shape', None)} {frame.encoding!r}")
    n = mode.width
    return fm.LaserScan(
        timestamp=_stamp(frame.device_ns),
        frame_id=f"{name}_{mode.name}",
        pose=IDENTITY_POSE,
        start_angle=-math.pi,
        end_angle=-math.pi + (n - 1) * 2 * math.pi / n,
        ranges=frame.data[0].astype("<f8").tolist(),
        intensities=frame.data[1].astype("<f8").tolist(),
    )


class ScanChannel:
    """The `/<name>/<stream>` channel of a scan2d stream, foxglove.LaserScan, in a Context of the caller's; its metadata holds the range limits."""

    def __init__(self, name: str, mode: StreamMode, context, metadata: dict[str, str] | None = None):
        self.name, self.mode = name, mode
        self.topic, self.schema = f"/{name}/{mode.name}", "foxglove.LaserScan"
        self.metadata = {k: v for k, v in (metadata or {}).items() if k.startswith("scan.")}
        self._channel = fc.LaserScanChannel(self.topic, context=context, metadata=self.metadata)

    def encode(self, frame: Frame) -> bytes:
        return laser_scan(self.name, self.mode, frame).encode()

    def log(self, frame: Frame, log_time: int | None = None) -> None:
        self._channel.log(laser_scan(self.name, self.mode, frame), **({} if log_time is None else {"log_time": log_time}))


def open_channels(name: str, modes: list[StreamMode], context, offered: list[StreamMode] | None = None, model: dict[str, str] | None = None) -> dict:
    """A channel object for each of `modes`, by stream name: `.log(frame_or_set, log_time=None)`. The image a detections stream is in must be
    among `offered` (default `modes`): a recording may keep the boxes and not the image. `model` is `model_metadata` of the device, the metadata of the
    detections channel and the scan channel. Only one detections stream a sensor."""
    by_name = {m.name: m for m in (offered or modes)}
    out = {}
    for m in modes:
        if m.kind == "detections":
            if m.image not in by_name or by_name[m.image].kind != "image":
                raise ValueError(f"detections stream {m.name!r} names the image stream {m.image!r}; the device offers the images {[n for n, x in by_name.items() if x.kind == 'image']}")
            if any(isinstance(c, DetectionChannels) for c in out.values()):
                raise ValueError("a sensor has at most one detections stream")
            out[m.name] = DetectionChannels(name, m, by_name[m.image], context, model)
        elif m.kind == "imu":
            out[m.name] = ImuChannel(name, m, context)
        elif m.kind == "odometry":
            out[m.name] = PoseChannel(name, m, context)
        elif m.kind in READING_KINDS:
            out[m.name] = ReadingChannel(name, m, context)
        elif m.kind == "scan2d":
            out[m.name] = ScanChannel(name, m, context, model)
        else:
            out[m.name] = ImageChannel(name, m, context)
    return out


IDENTITY = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]


def camera_calibration(name: str, stream: str, k: Intrinsics) -> fm.CameraCalibration:
    """What the device says of the stream's lens: its distortion model and coefficients and its rectification rotation. A device that does not say
    leaves them empty (no model, no coefficients) and R the identity, never a model it did not report."""
    return fm.CameraCalibration(
        timestamp=_stamp(time.time_ns()),
        frame_id=f"{name}_{stream}",
        width=k.width,
        height=k.height,
        distortion_model=k.distortion_model or "",
        D=list(k.distortion),
        K=[k.fx, 0.0, k.cx, 0.0, k.fy, k.cy, 0.0, 0.0, 1.0],
        R=list(k.rotation) if k.rotation is not None else list(IDENTITY),
        P=[k.fx, 0.0, k.cx, 0.0, 0.0, k.fy, k.cy, 0.0, 0.0, 0.0, 1.0, 0.0],
    )


class BrowserFace:
    def __init__(self, name: str, modes: list[StreamMode], port: int, host: str = LOOPBACK, model: dict[str, str] | None = None, phone_status: bool = False,
                 entrance: Entrance | None = None):
        require_loopback(host)
        require_port(port)
        for mode in modes:
            if mode.kind not in KINDS:
                raise ValueError(f"stream {mode.name!r} has kind {mode.kind!r}; the face knows {KINDS}")
        self.name = name
        self._modes = {m.name: m for m in modes}
        self._context = foxglove.Context()
        self._images = open_channels(name, modes, self._context, model=model)
        self._calibration = fc.CameraCalibrationChannel(f"/{name}/calibration", context=self._context)
        self._stats = StatsChannel(name, self._context)
        self._phone_status = PhoneStatusChannel(name, self._context) if phone_status else None
        self._gate = None
        if entrance is None:
            self._server = foxglove.start_server(name=name, host=host, port=port, context=self._context)
        else:  # the remote entrance (entrance.py): the SDK's server, which has no token or Origin check, takes a loopback port of its own and the gate has `port`
            self._server = foxglove.start_server(name=name, host=host, port=0, context=self._context)
            try:
                self._gate = WsGate(entrance, self._server.port, port, host)
            except BaseException:
                self._server.stop()
                raise

    @property
    def port(self) -> int:
        return self._server.port if self._gate is None else self._gate.port

    def set_modes(self, modes: list[StreamMode]) -> None:
        """The streams' modes changed (a start chose another size): a detections channel draws its boxes in its image's pixels, so it takes the new size."""
        self._modes = {m.name: m for m in modes}
        for channel in self._images.values():
            if isinstance(channel, DetectionChannels):
                channel.mode = self._modes[channel.mode.name]
                channel.image = self._modes[channel.mode.image]

    def watched(self, stream: str) -> bool:
        """Whether anybody is subscribed to the stream's channel; True for a channel that is not one Foxglove channel and so cannot say."""
        channel = getattr(self._images[stream], "_channel", None)
        return channel.has_sinks() if hasattr(channel, "has_sinks") else True

    def publish_frame(self, frame: Frame | DetectionSet | ImuSample | PoseSample | ReadingSample) -> None:
        self._images[frame.stream].log(frame)

    def publish_calibration(self, stream: str, k: Intrinsics) -> None:
        """One message on `/<name>/calibration` for `stream`, its `frame_id` the image's: a sensor with several image streams publishes one each."""
        self._calibration.log(camera_calibration(self.name, stream, k))

    def publish_stats(self, message: dict) -> None:
        self._stats.log(message)

    def publish_phone_status(self, status: dict) -> None:
        if self._phone_status is not None:
            self._phone_status.log(status)

    def close(self) -> None:
        if self._gate is not None:
            self._gate.close()
        self._server.stop()
