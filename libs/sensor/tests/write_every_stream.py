"""Writes an MCAP with one channel for each stream the run format names (runfile.sensors.STREAMS, passed as JSON by the page test, which reads it as text:
outpost_sensor may not import runfile), each with a few messages of the schema the stream carries, made with the Foxglove SDK the reader's recorder writes with and
the reader's own stats channel. The viewer's page test then reads it through the seek API and checks that each stream is drawn or listed as not drawn. Run with
the sensor's venv: `write_every_stream.py OUT.mcap '{"depth": "foxglove.RawImage", ...}'`. A stream whose schema has no maker here fails loudly: a stream added to
STREAMS is a stream this fixture must carry."""

import io
import json
import struct
import sys

import foxglove
from foxglove import channels as fc
from foxglove import messages as fm
from foxglove.mcap import MCAPWriteOptions
from PIL import Image

from outpost_sensor.device import ImuSample, PoseSample, StreamMode
from outpost_sensor.stream import ImuChannel, PhoneStatusChannel, PoseChannel, StatsChannel

SENSOR = "cam"
T0 = 1_700_000_000 * 10**9
N = 6                       # messages of each stream
STEP_NS = 100_000_000       # 10 a second: the run is half a second long
W, H = 8, 6
WHITE = fm.Color(r=1.0, g=1.0, b=1.0, a=1.0)
GREEN = fm.Color(r=0.16, g=0.85, b=0.45, a=1.0)
BLACK = fm.Color(r=0.0, g=0.0, b=0.0, a=0.6)


def stamp(ns):
    return fm.Timestamp(sec=ns // 10**9, nsec=ns % 10**9)


def jpeg():
    out = io.BytesIO()
    Image.new("RGB", (W, H), (200, 80, 40)).save(out, format="JPEG")
    return out.getvalue()


def calibration(frame_id):
    return fm.CameraCalibration(timestamp=stamp(T0), frame_id=frame_id, width=W, height=H, distortion_model="plumb_bob", D=[0.0] * 5,
                                K=[6.0, 0.0, 4.0, 0.0, 6.0, 3.0, 0.0, 0.0, 1.0], R=[1.0, 0, 0, 0, 1.0, 0, 0, 0, 1.0], P=[6.0, 0, 4.0, 0, 0, 6.0, 3.0, 0, 0, 0, 1.0, 0])


def raw(frame_id, encoding, ns, i):
    if encoding == "16UC1":
        data, step = struct.pack(f"<{W * H}H", *([1000 + 10 * i] * (W * H))), W * 2
    else:
        data, step = bytes([60 + i]) * (W * H), W
    return fm.RawImage(timestamp=stamp(ns), frame_id=frame_id, width=W, height=H, encoding=encoding, step=step, data=data)


def annotations(ns):
    box = [fm.Point2(x=1, y=1), fm.Point2(x=5, y=1), fm.Point2(x=5, y=4), fm.Point2(x=1, y=4)]
    return fm.ImageAnnotations(
        points=[fm.PointsAnnotation(timestamp=stamp(ns), type=fm.PointsAnnotationType.LineLoop, outline_color=GREEN, thickness=2.0, points=box)],
        texts=[fm.TextAnnotation(timestamp=stamp(ns), position=fm.Point2(x=1, y=1), text="block 0.90 · 1.00 m", font_size=10.0, text_color=WHITE, background_color=BLACK)])


def main(out, streams):
    ctx = foxglove.Context()
    writer = foxglove.open_mcap(out, context=ctx, writer_options=MCAPWriteOptions(compression=None))
    cal = fc.CameraCalibrationChannel(f"/{SENSOR}/calibration", context=ctx)
    makers = {   # schema -> (channel factory, message from (stream, ns, i))
        "foxglove.RawImage": (lambda t: fc.RawImageChannel(t, context=ctx), lambda s, ns, i: raw(f"{SENSOR}_{s}", "16UC1" if s == "depth" else "mono8", ns, i)),
        "foxglove.CompressedImage": (lambda t: fc.CompressedImageChannel(t, context=ctx), lambda s, ns, i: fm.CompressedImage(timestamp=stamp(ns), frame_id=f"{SENSOR}_{s}", format="jpeg", data=jpeg())),
        "foxglove.CompressedVideo": (lambda t: fc.CompressedVideoChannel(t, context=ctx), lambda s, ns, i: fm.CompressedVideo(timestamp=stamp(ns), frame_id=f"{SENSOR}_{s}", format="h264", data=b"\x00\x00\x00\x01gB\x00\x1f")),
        "foxglove.PointCloud": (lambda t: fc.PointCloudChannel(t, context=ctx), lambda s, ns, i: fm.PointCloud(
            timestamp=stamp(ns), frame_id=f"{SENSOR}_depth", point_stride=12,
            fields=[fm.PackedElementField(name=n, offset=o, type=fm.PackedElementFieldNumericType.Float32) for n, o in (("x", 0), ("y", 4), ("z", 8))],
            data=struct.pack("<3f", 1.0, 2.0, 3.0))),
        "foxglove.ImageAnnotations": (lambda t: fc.ImageAnnotationsChannel(t, context=ctx, metadata={"model.name": "fixture-detector", "model.sha256": "ab" * 32}), lambda s, ns, i: annotations(ns)),
        "foxglove.LaserScan": (lambda t: fc.LaserScanChannel(t, context=ctx), lambda s, ns, i: fm.LaserScan(
            timestamp=stamp(ns), frame_id=f"{SENSOR}_scan", start_angle=-1.0, end_angle=1.0, ranges=[1.0, 2.0, 3.0], intensities=[1.0, 2.0, 3.0])),
        # the phone's three: written by the reader's own channel classes, so the schemas and topics are the ones it records
        "outpost.Imu": (lambda t: ImuChannel(SENSOR, StreamMode(t.rsplit("/", 1)[1], "imu", 0, 0, 100, "outpost.Imu"), ctx),
                        lambda s, ns, i: ImuSample(s, i, ns, (0.0, 0.0, 9.8 + i), (0.0, 0.0, 0.01 * i), None, None)),
        "foxglove.PoseInFrame": (lambda t: PoseChannel(SENSOR, StreamMode(t.rsplit("/", 1)[1], "odometry", 0, 0, 30, "foxglove.PoseInFrame"), ctx),
                                 lambda s, ns, i: PoseSample(s, i, ns, (1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0.1 * i, 0, 0, 1.0), "normal")),
        "outpost.PhoneStatus": (lambda t: PhoneStatusChannel(SENSOR, ctx),
                                lambda s, ns, i: {"t_ns": ns, "thermal": "nominal", "battery": 0.8, "charging": False, "cpu_pct": 20.0,
                                                  "streams": {"depth": {"rate_hz": 30.0, "drops": 0}}, "tracking": "normal"}),
    }
    # a call to a model (runfile.modelcallmsg, RFC-0052): the viewer lists it as not drawn and never fetches or decodes it, and the reader may not import
    # runfile, so the channel carries the schema's name, an empty descriptor and an empty payload: this fixture proves the stream is accounted for, not the message
    makers["outpost.ModelCall"] = (lambda t: foxglove.Channel(t, schema=foxglove.Schema(name="outpost.ModelCall", encoding="protobuf", data=b""),
                                                              message_encoding="protobuf", context=ctx), lambda s, ns, i: b"")
    # the perception process's answers (runfile.perceptionmsg, RFC-0053 3.8.6): the same, an empty payload
    makers["outpost.PerceptionAnswer"] = (lambda t: foxglove.Channel(t, schema=foxglove.Schema(name="outpost.PerceptionAnswer", encoding="protobuf", data=b""),
                                                                     message_encoding="protobuf", context=ctx), lambda s, ns, i: b"")
    opened = {}
    for stream, schema in streams.items():
        if stream == "calibration":
            opened[stream] = None
        elif schema == "outpost.SensorStats":
            opened[stream] = StatsChannel(SENSOR, ctx)
        elif schema in makers:
            opened[stream] = makers[schema][0](f"/{SENSOR}/{stream}")
        else:
            raise SystemExit(f"STREAMS names a stream, {stream}, of the schema {schema}, that this fixture has no maker for: add one")
    for i in range(N):
        base = T0 + i * STEP_NS
        for k, (stream, schema) in enumerate(streams.items()):
            ns = base + (k + 1) * 1_000_000      # each stream its own log time, in STREAMS' order: no two messages of a topic share one
            if stream == "calibration":
                for j, image in enumerate(("depth", "color")):   # one for each image stream, as the reader writes it, each with its own log time
                    cal.log(calibration(f"{SENSOR}_{image}"), log_time=base + j * 500_000)
            elif schema == "outpost.SensorStats":
                opened[stream].log({"sensor": SENSOR, "time_ns": ns, "streams": {"depth": {"rate_hz": 10.0, "frames": i + 1, "drops": 0, "fill": 1.0}}, "regions": []}, log_time=ns)
            else:
                opened[stream].log(makers[schema][1](stream, ns, i), log_time=ns)
    writer.close()


if __name__ == "__main__":
    main(sys.argv[1], json.loads(sys.argv[2]))
