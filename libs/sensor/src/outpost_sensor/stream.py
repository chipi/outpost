"""The browser's face: the Foxglove WebSocket protocol (ADR-0042 decision 4). Per sensor `<name>`:
`/<name>/<stream>` as a RawImage, `/<name>/calibration` as a CameraCalibration, `/<name>/stats` as JSON. A detections stream is
`/<name>/<stream>` as JSON in our schema (DETECTIONS_SCHEMA) and `/<name>/annotations` as foxglove.ImageAnnotations, the same boxes for a Foxglove viewer.

The server has its own foxglove Context, so two readers in one process (the tests) do not share
channels. Message time is the device's clock (a field); the log time is the host's."""

import time

import foxglove
from foxglove import channels as fc
from foxglove import messages as fm

from outpost_sensor.device import ENCODINGS, KINDS, DetectionSet, Frame, Intrinsics, StreamMode, check_detection_set
from outpost_sensor.net import LOOPBACK, require_loopback, require_port

DETECTIONS_SCHEMA = {
    "title": "outpost.Detections",
    "type": "object",
    "description": "what a model found in one image; boxes are fractions of the image's width and height, the corner at the top left",
    "properties": {
        "sensor": {"type": "string"},
        "timestamp_ns": {"type": "integer", "description": "the image's time on the device's clock, as the image's own message carries it"},
        "image": {
            "type": "object",
            "description": "the image the boxes are in",
            "properties": {
                "stream": {"type": "string"},
                "sequence": {"type": "integer", "description": "that stream's frame number on the device"},
                "frame_id": {"type": "string"},
                "width": {"type": "integer"},
                "height": {"type": "integer"},
            },
            "required": ["stream", "sequence", "frame_id", "width", "height"],
        },
        "boxes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "class": {"type": "string"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                    "x": {"type": "number"}, "y": {"type": "number"}, "w": {"type": "number"}, "h": {"type": "number"},
                    "distance_m": {"type": ["number", "null"], "description": "depth along the camera's axis where depth is aligned and has a reading, else null"},
                },
                "required": ["class", "confidence", "x", "y", "w", "h", "distance_m"],
            },
        },
        "model": {
            "type": "object",
            "description": "the model that ran, named by its checksum (AGENTS.md rule 7)",
            "properties": {"sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"}, "name": {"type": "string"}},
            "required": ["sha256", "name"],
        },
        "threshold": {"type": "number", "minimum": 0, "maximum": 1, "description": "the device dropped boxes below this confidence"},
    },
    "required": ["sensor", "timestamp_ns", "image", "boxes", "model", "threshold"],
}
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


def detections_message(name: str, mode: StreamMode, image: StreamMode, d: DetectionSet) -> dict:
    """The JSON message of a set. A set without its model's checksum is refused here (ValueError): nothing unnamed is published or recorded."""
    check_detection_set(d)
    return {
        "sensor": name,
        "timestamp_ns": d.device_ns,
        "image": {"stream": image.name, "sequence": d.image_sequence, "frame_id": f"{name}_{image.name}", "width": image.width, "height": image.height},
        "boxes": [{"class": b.label, "confidence": b.confidence, "x": b.x, "y": b.y, "w": b.w, "h": b.h, "distance_m": b.distance_m} for b in d.boxes],
        "model": {"sha256": d.model_sha256, "name": d.model_name},
        "threshold": d.threshold,
    }


def image_annotations(image: StreamMode, d: DetectionSet) -> fm.ImageAnnotations:
    """The same boxes as foxglove.ImageAnnotations, in the image's pixels, for a Foxglove viewer: an outline and a label for each."""
    stamp, w, h = _stamp(d.device_ns), image.width, image.height
    points, texts = [], []
    for b in d.boxes:
        x0, y0, x1, y1 = b.x * w, b.y * h, (b.x + b.w) * w, (b.y + b.h) * h
        points.append(fm.PointsAnnotation(
            timestamp=stamp, type=fm.PointsAnnotationType.LineLoop, outline_color=OUTLINE, thickness=2.0,
            points=[fm.Point2(x=x0, y=y0), fm.Point2(x=x1, y=y0), fm.Point2(x=x1, y=y1), fm.Point2(x=x0, y=y1)],
        ))
        label = f"{b.label} {round(b.confidence * 100)}%" + (f" {b.distance_m:.2f} m" if b.distance_m is not None else "")
        texts.append(fm.TextAnnotation(timestamp=stamp, position=fm.Point2(x=x0, y=y0), text=label, font_size=max(10.0, h / 24), text_color=LABEL_FG, background_color=LABEL_BG))
    return fm.ImageAnnotations(points=points, texts=texts)


class DetectionChannels:
    """The two channels of a detections stream, in a Context of the caller's: the JSON one and the ImageAnnotations one."""

    def __init__(self, name: str, mode: StreamMode, image: StreamMode, context):
        self.name, self.mode, self.image = name, mode, image
        self._json = foxglove.Channel(f"/{name}/{mode.name}", schema=DETECTIONS_SCHEMA, message_encoding="json", context=context)
        self._annotations = fc.ImageAnnotationsChannel(f"/{name}/annotations", context=context)

    def log(self, d: DetectionSet, log_time: int | None = None) -> None:
        message = detections_message(self.name, self.mode, self.image, d)
        extra = {} if log_time is None else {"log_time": log_time}
        self._json.log(message, **extra)
        self._annotations.log(image_annotations(self.image, d), **extra)


class ImageChannel:
    def __init__(self, name: str, mode: StreamMode, context):
        self.name, self.mode = name, mode
        self._channel = fc.RawImageChannel(f"/{name}/{mode.name}", context=context)

    def log(self, frame: Frame, log_time: int | None = None) -> None:
        self._channel.log(raw_image(self.name, self.mode, frame), **({} if log_time is None else {"log_time": log_time}))


def open_channels(name: str, modes: list[StreamMode], context, offered: list[StreamMode] | None = None) -> dict:
    """A channel object for each of `modes`, by stream name: `.log(frame_or_set, log_time=None)`. The image a detections stream is in must be
    among `offered` (default `modes`): a recording may keep the boxes and not the image. Only one detections stream a sensor: its annotations
    channel is `/<name>/annotations`."""
    by_name = {m.name: m for m in (offered or modes)}
    out = {}
    for m in modes:
        if m.kind == "detections":
            if m.image not in by_name or by_name[m.image].kind != "image":
                raise ValueError(f"detections stream {m.name!r} names the image stream {m.image!r}; the device offers the images {[n for n, x in by_name.items() if x.kind == 'image']}")
            if any(isinstance(c, DetectionChannels) for c in out.values()):
                raise ValueError("a sensor has at most one detections stream")
            out[m.name] = DetectionChannels(name, m, by_name[m.image], context)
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
    def __init__(self, name: str, modes: list[StreamMode], port: int, host: str = LOOPBACK):
        require_loopback(host)
        require_port(port)
        for mode in modes:
            if mode.kind not in KINDS:
                raise ValueError(f"stream {mode.name!r} has kind {mode.kind!r}; the face knows {KINDS}")
        self.name = name
        self._modes = {m.name: m for m in modes}
        self._context = foxglove.Context()
        self._images = open_channels(name, modes, self._context)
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
