"""The browser's face: the Foxglove WebSocket protocol (ADR-0042 decision 4). Per sensor `<name>`:
`/<name>/<stream>` as a RawImage, `/<name>/calibration` as a CameraCalibration, `/<name>/stats` as JSON.

The server has its own foxglove Context, so two readers in one process (the tests) do not share
channels. Message time is the device's clock (a field); the log time is the host's."""

import time

import foxglove
from foxglove import channels as fc
from foxglove import messages as fm

from outpost_sensor.device import ENCODINGS, KINDS, Frame, Intrinsics, StreamMode
from outpost_sensor.net import LOOPBACK, require_loopback, require_port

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
                    "drops": {"type": "integer", "description": "gaps in the device's frame numbers since the stream started"},
                    "rate_hz": {"type": "number"},
                    "fill": {"type": "number", "description": "share of nonzero depth pixels in the last frame"},
                },
                "required": ["frames", "drops", "rate_hz"],
            },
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
        self._images = {m.name: fc.RawImageChannel(f"/{name}/{m.name}", context=self._context) for m in modes}
        self._calibration = fc.CameraCalibrationChannel(f"/{name}/calibration", context=self._context)
        self._stats = foxglove.Channel(
            f"/{name}/stats", schema=STATS_SCHEMA, message_encoding="json", context=self._context
        )
        self._server = foxglove.start_server(name=name, host=host, port=port, context=self._context)

    @property
    def port(self) -> int:
        return self._server.port

    def publish_frame(self, frame: Frame) -> None:
        self._images[frame.stream].log(raw_image(self.name, self._modes[frame.stream], frame))

    def publish_calibration(self, stream: str, k: Intrinsics) -> None:
        """Foxglove's panel pairs one calibration topic with the images; it carries `stream`'s intrinsics."""
        self._calibration.log(camera_calibration(self.name, stream, k))

    def publish_stats(self, message: dict) -> None:
        self._stats.log(message)

    def close(self) -> None:
        self._server.stop()
