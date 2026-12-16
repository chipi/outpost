"""The browser's face: the Foxglove WebSocket protocol (ADR-0042 decision 4). Per sensor `<name>`:
`/<name>/depth` as a RawImage (16UC1, mm), `/<name>/color` as a CompressedImage (JPEG, encoded here from the driver's rgb8 frame), `/<name>/calibration` as a
CameraCalibration, `/<name>/stats` as JSON. A detections stream is
`/<name>/detections` as foxglove.ImageAnnotations (decision 8): a box is a LineLoop in the image's pixels and its label a text, "person 0.87 · 1.42 m".
The model is named by its sha256 in the channel's metadata (`model.sha256`, `model.name`), in the advertisement and in a recording.

The server has its own foxglove Context, so two readers in one process (the tests) do not share
channels. Message time is the device's clock (a field); the log time is the host's."""

import io
import time

import foxglove
from foxglove import channels as fc
from foxglove import messages as fm
from PIL import Image

from outpost_sensor.device import ENCODINGS, KINDS, DetectionSet, Frame, Intrinsics, StreamMode, check_detection_set
from outpost_sensor.net import LOOPBACK, require_loopback, require_port

OUTLINE = fm.Color(r=0.16, g=0.85, b=0.45, a=1.0)
LABEL_BG = fm.Color(r=0.0, g=0.0, b=0.0, a=0.6)
LABEL_FG = fm.Color(r=1.0, g=1.0, b=1.0, a=1.0)

STATS_SCHEMA = {
    "title": "outpost.SensorStats",
    "type": "object",
    "properties": {
        "sensor": {"type": "string"},
        "time_ns": {"type": "integer", "description": "the host's wall clock when the message was made"},
        "streams": {
            "type": "object",
            "description": "by stream name; `fill` is for depth streams only",
            "additionalProperties": {
                "type": "object",
                "properties": {
                    "frames": {"type": "integer"},
                    "drops": {"type": "integer", "description": "gaps in the device's frame numbers since the stream started; always 0 for a detections stream, whose numbers skip at the model's pace"},
                    "rate_hz": {"type": "number"},
                    "fill": {"type": "number", "description": "share of nonzero depth pixels in the last frame"},
                },
                "required": ["frames", "drops", "rate_hz"],
            },
        },
        "fault": {
            "type": "object",
            "description": "present when the reader stopped the streams because the device or a face raised: `reason`, and `time_ns` on the host's wall clock",
            "properties": {"reason": {"type": "string"}, "time_ns": {"type": "integer"}},
        },
        "regions": {
            "type": "array",
            "description": "one per control connection that asked for one; `id` is what its stats.region answered",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "stream": {"type": "string"},
                    "x0": {"type": "integer"}, "y0": {"type": "integer"},
                    "x1": {"type": "integer"}, "y1": {"type": "integer"},
                    "pixels": {"type": "integer"},
                    "valid": {"type": "integer"},
                    "fill": {"type": ["number", "null"]},
                    "mean_mm": {"type": ["number", "null"]},
                    "std_mm": {"type": ["number", "null"], "description": "population standard deviation"},
                },
                "required": ["id", "stream", "x0", "y0", "x1", "y1", "pixels", "valid", "fill", "mean_mm", "std_mm"],
            },
        },
    },
    "required": ["sensor", "time_ns", "streams", "regions"],
}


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
    if frame.encoding != "rgb8":
        raise ValueError(f"stream {mode.name!r}: a colour frame is rgb8 from a driver, got {frame.encoding!r}")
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
    """What names the model in a detections channel's metadata: the device's declared `model.sha256` and `model.name` (AGENTS.md rule 7)."""
    return {k: capabilities[k] for k in ("model.sha256", "model.name") if isinstance(capabilities.get(k), str)}


class DetectionChannels:
    """The `/<name>/<stream>` channel of a detections stream, foxglove.ImageAnnotations, in a Context of the caller's; its metadata names the model."""

    def __init__(self, name: str, mode: StreamMode, image: StreamMode, context, model: dict[str, str] | None = None):
        self.name, self.mode, self.image = name, mode, image
        self._channel = fc.ImageAnnotationsChannel(f"/{name}/{mode.name}", context=context, metadata=dict(model or {}))

    def log(self, d: DetectionSet, log_time: int | None = None) -> None:
        self._channel.log(image_annotations(self.image, d), **({} if log_time is None else {"log_time": log_time}))


class ImageChannel:
    """A depth stream is a RawImage (decision 8: raw first); a colour image is a CompressedImage."""

    def __init__(self, name: str, mode: StreamMode, context):
        self.name, self.mode = name, mode
        if mode.kind == "depth_image":
            self._channel, self._message = fc.RawImageChannel(f"/{name}/{mode.name}", context=context), raw_image
        else:
            self._channel, self._message = fc.CompressedImageChannel(f"/{name}/{mode.name}", context=context), compressed_image

    def log(self, frame: Frame, log_time: int | None = None) -> None:
        self._channel.log(self._message(self.name, self.mode, frame), **({} if log_time is None else {"log_time": log_time}))


def open_channels(name: str, modes: list[StreamMode], context, offered: list[StreamMode] | None = None, model: dict[str, str] | None = None) -> dict:
    """A channel object for each of `modes`, by stream name: `.log(frame_or_set, log_time=None)`. The image a detections stream is in must be
    among `offered` (default `modes`): a recording may keep the boxes and not the image. `model` is `model_metadata` of the device, the metadata of the
    detections channel. Only one detections stream a sensor."""
    by_name = {m.name: m for m in (offered or modes)}
    out = {}
    for m in modes:
        if m.kind == "detections":
            if m.image not in by_name or by_name[m.image].kind != "image":
                raise ValueError(f"detections stream {m.name!r} names the image stream {m.image!r}; the device offers the images {[n for n, x in by_name.items() if x.kind == 'image']}")
            if any(isinstance(c, DetectionChannels) for c in out.values()):
                raise ValueError("a sensor has at most one detections stream")
            out[m.name] = DetectionChannels(name, m, by_name[m.image], context, model)
        else:
            out[m.name] = ImageChannel(name, m, context)
    return out


def camera_calibration(name: str, stream: str, k: Intrinsics) -> fm.CameraCalibration:
    return fm.CameraCalibration(
        timestamp=_stamp(time.time_ns()),
        frame_id=f"{name}_{stream}",
        width=k.width,
        height=k.height,
        distortion_model="plumb_bob",
        D=[0.0] * 5,
        K=[k.fx, 0.0, k.cx, 0.0, k.fy, k.cy, 0.0, 0.0, 1.0],
        R=[1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0],
        P=[k.fx, 0.0, k.cx, 0.0, 0.0, k.fy, k.cy, 0.0, 0.0, 0.0, 1.0, 0.0],
    )


class BrowserFace:
    def __init__(self, name: str, modes: list[StreamMode], port: int, host: str = LOOPBACK, model: dict[str, str] | None = None):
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
        self._stats = foxglove.Channel(
            f"/{name}/stats", schema=STATS_SCHEMA, message_encoding="json", context=self._context
        )
        self._server = foxglove.start_server(name=name, host=host, port=port, context=self._context)

    @property
    def port(self) -> int:
        return self._server.port

    def publish_frame(self, frame: Frame | DetectionSet) -> None:
        self._images[frame.stream].log(frame)

    def publish_calibration(self, stream: str, k: Intrinsics) -> None:
        """Foxglove's panel pairs one calibration topic with the images; it carries `stream`'s intrinsics."""
        self._calibration.log(camera_calibration(self.name, stream, k))

    def publish_stats(self, message: dict) -> None:
        self._stats.log(message)

    def close(self) -> None:
        self._server.stop()
