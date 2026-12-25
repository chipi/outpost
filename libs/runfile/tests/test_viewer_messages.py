"""The viewer messages in the run format (VIEWER-PLATFORM-PLAN step 1, ADR-0042 decisions 8 and 9, additive by ADR-0034 decision 3):
the five Foxglove schemas a sensor's channels carry, `outpost.SensorStats` as libs/sensor writes it, the per-sensor channel rule, the
`sensor` record kind written and read through (the bytes unchanged, the device's own clock kept), a part that carries sensor channels
copied by the runner's TruthCopy, an unknown channel outside the rule still refused, the old duck channels read through a table (and
`/depth` not taken for a sensor's points), and the run record's `parts`. A run with none of these is held identical by
test_old_runs_identical.py.
Run: cd libs/runfile && uv run python tests/test_viewer_messages.py"""

import atexit
import importlib.util
import json
import shutil
import tempfile
from pathlib import Path

from google.protobuf import descriptor_pb2, json_format
from mcap.reader import make_reader

from helpers import Checks
from runfile import keys, mcapio, schemas, sensors, sensorstats, validate, wire
from runfile.store import build
from runfile.truthcopy import TruthCopy

check = Checks("VIEWER MESSAGES")
tmp = Path(tempfile.mkdtemp(prefix="viewer-messages-"))
atexit.register(shutil.rmtree, tmp, True)
T0 = 1_700_000_000 * 10**9
SENSOR_SRC = Path(__file__).resolve().parents[2] / "sensor" / "src" / "outpost_sensor"
DEVICE = "1970-01-01T00:16:40.000000123Z"                  # the device's clock (1000 s, 123 ns): not the log time of any message here


def raises(exc, fn, *a, **kw):
    try:
        fn(*a, **kw)
    except exc:
        return True
    return False


def pb(short: str, **fields) -> bytes:
    msg = schemas.message_class(short)()
    json_format.ParseDict(fields, msg)
    return msg.SerializeToString()


def unpb(short: str, data: bytes) -> dict:
    msg = schemas.message_class(short)()
    msg.ParseFromString(data)
    return json_format.MessageToDict(msg, preserving_proto_field_name=True, always_print_fields_with_no_presence=True)


MESSAGES = {          # one message of each schema a sensor's channel carries, the device's clock in its own timestamp
    "RawImage": dict(timestamp=DEVICE, frame_id="cam_depth", width=4, height=2, encoding="16UC1", step=8,
                     data="AAECAwQFBgcICQoLDA0ODw=="),
    "CompressedImage": dict(timestamp=DEVICE, frame_id="cam_color", format="jpeg", data="/9j/4AAQSkZJRg=="),
    "CompressedVideo": dict(timestamp=DEVICE, frame_id="cam_color", format="h264", data="AAAAAWdCAB/a"),
    "CameraCalibration": dict(timestamp=DEVICE, frame_id="cam_depth", width=4, height=2, distortion_model="plumb_bob", D=[0.1, 0.0, 0.0, 0.0, 0.0],
                              K=[300.0, 0, 2, 0, 300.0, 1, 0, 0, 1], R=[1, 0, 0, 0, 1, 0, 0, 0, 1],
                              P=[300.0, 0, 2, 0, 0, 300.0, 1, 0, 0, 0, 1, 0]),
    "ImageAnnotations": dict(points=[dict(timestamp=DEVICE, type="LINE_LOOP", points=[dict(x=1, y=1), dict(x=3, y=1), dict(x=3, y=2)],
                                          outline_color=dict(r=0, g=1, b=0, a=1), thickness=2)],
                             texts=[dict(timestamp=DEVICE, position=dict(x=1, y=1), text="person 0.87 · 1.42 m", font_size=12,
                                         text_color=dict(r=1, g=1, b=1, a=1), background_color=dict(r=0, g=0, b=0, a=1))]),
    "LaserScan": dict(timestamp=DEVICE, frame_id="lidar", pose=dict(position=dict(x=0, y=0, z=0), orientation=dict(x=0, y=0, z=0, w=1)),
                      start_angle=-1.5, end_angle=1.5, ranges=[1.0, 2.0, 3.0], intensities=[10.0, 20.0, 30.0]),
    "PointCloud": dict(timestamp=DEVICE, frame_id="cam_depth", pose=dict(position=dict(x=0, y=0, z=0), orientation=dict(x=0, y=0, z=0, w=1)),
                       point_stride=12, fields=[dict(name="x", offset=0, type=7), dict(name="y", offset=4, type=7), dict(name="z", offset=8, type=7)],
                       data="AACAPwAAAEAAAEBA"),
}

# ---- the schemas ------------------------------------------------------------------------------------------------------
for short in ("CompressedImage", "CompressedVideo", "CameraCalibration", "ImageAnnotations", "LaserScan"):
    check(f"foxglove.{short} is a schema of the run format", short in schemas.FOXGLOVE)
    copy = schemas.foxglove(short)
    check(f"foxglove.{short}: the published JSON schema is copied, titled for it", copy["title"] == f"foxglove.{short}", copy.get("title"))
    fields = {f.json_name for f in schemas.message_class(short).DESCRIPTOR.fields} | {f.name for f in schemas.message_class(short).DESCRIPTOR.fields}
    check(f"foxglove.{short}: every property of the published schema is a field of the protobuf message", set(copy["properties"]) <= fields,
          sorted(set(copy["properties"]) - fields))
    enc, data = schemas.schema_for(f"foxglove.{short}")
    fds = descriptor_pb2.FileDescriptorSet.FromString(data)
    check(f"foxglove.{short}: stored as a protobuf descriptor set with its file and what it imports", enc == "protobuf"
          and f"foxglove/{short}.proto" in {f.name for f in fds.file}, [f.name for f in fds.file])
    one = MESSAGES[short]
    back = unpb(short, pb(short, **one))
    check(f"foxglove.{short}: a message round-trips through its protobuf class", json_format.MessageToDict(
        json_format.ParseDict(one, schemas.message_class(short)()), preserving_proto_field_name=True) == json_format.MessageToDict(
        json_format.ParseDict(back, schemas.message_class(short)()), preserving_proto_field_name=True))
    check(f"foxglove.{short}: a message carries every property its published schema requires", all(k in back for k in copy.get("required", [])),
          [k for k in copy.get("required", []) if k not in back])
check("RawImage (decision 8's /depth, 16UC1) needs nothing new: it is a schema the run format already had", "RawImage" in schemas.FOXGLOVE)

# ---- outpost.SensorStats: what libs/sensor writes, byte for byte ---------------------------------------------------------
spec = importlib.util.spec_from_file_location("sensor_statsproto", SENSOR_SRC / "statsproto.py")
theirs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(theirs)                           # by path: runfile imports nothing of another unit, and statsproto imports nothing
check("SensorStats: the schema runfile stores is the descriptor set libs/sensor advertises, byte for byte",
      sensorstats.descriptor_set() == theirs.descriptor_set())
check("SensorStats: its .proto text is the one libs/sensor keeps (SensorStats.proto)",
      sensorstats.proto_text() == theirs.proto_text() == (SENSOR_SRC / "SensorStats.proto").read_text())
check("SensorStats: the table is the same message table", sensorstats.MESSAGES == theirs.MESSAGES)
check("SensorStats: schema_for names it outpost.SensorStats, protobuf", schemas.schema_for("outpost.SensorStats") == ("protobuf", theirs.descriptor_set()))
STATS = {"sensor": "cam", "time_ns": 1_797_405_907_000_000_000,
         "streams": {"depth": {"frames": 36, "drops": 3, "rate_hz": 29.8, "fill": 0.916667}, "color": {"frames": 39, "drops": 0, "rate_hz": 29.9}},
         "fault": {"reason": "gone", "time_ns": 5},
         "regions": [{"id": 2, "stream": "depth", "x0": 8, "y0": 8, "x1": 24, "y1": 24, "pixels": 256, "valid": 0, "fill": 0.0, "mean_mm": None, "std_mm": None}]}
stats_bytes = theirs.encode(STATS)
got = sensorstats.decode(stats_bytes)
check("SensorStats: bytes the reader encodes decode by runfile's descriptor: streams, the optional fill, a region", got["sensor"] == "cam"
      and got["time_ns"] == STATS["time_ns"] and [s["name"] for s in got["streams"]] == ["depth", "color"] and got["streams"][0]["fill"] == 0.916667
      and "fill" not in got["streams"][1] and got["regions"][0]["x1"] == 24 and "mean_mm" not in got["regions"][0] and got["fault"]["reason"] == "gone", got)
NEAR = {"sensor": "cam", "time_ns": 1, "streams": {"depth": {"frames": 3, "drops": 0, "rate_hz": 30.0, "fill": 0.5, "min_mm": 530.0, "min_x": 12, "min_y": 7}},
        "regions": [{"id": 1, "stream": "depth", "x0": 0, "y0": 0, "x1": 4, "y1": 4, "pixels": 16, "valid": 3, "fill": 0.1875, "mean_mm": 600.0, "std_mm": 1.0,
                     "min_mm": 540.0, "min_x": 2, "min_y": 3}]}
near = sensorstats.decode(theirs.encode(NEAR))
check("SensorStats: the nearest pixel (min_mm, min_x, min_y: fields 6 to 8 of a stream, 12 to 14 of a region) decodes by runfile's descriptor",
      near["streams"][0]["min_mm"] == 530.0 and (near["streams"][0]["min_x"], near["streams"][0]["min_y"]) == (12, 7)
      and (near["regions"][0]["min_mm"], near["regions"][0]["min_x"], near["regions"][0]["min_y"]) == (540.0, 2, 3), near)
OLD_TABLE = {m: [f for f in fields if not f[0].startswith("min_")] for m, fields in theirs.MESSAGES.items()}   # the table before the nearest pixel
old = sensorstats.decode(theirs.encode_message(OLD_TABLE, "SensorStats", {**STATS, "streams": [{"name": n, **v} for n, v in STATS["streams"].items()]}))
check("SensorStats: bytes written before the nearest pixel existed still decode, with no min_mm", old["sensor"] == "cam" and old["streams"][0]["fill"] == 0.916667
      and "min_mm" not in old["streams"][0] and "min_mm" not in old["regions"][0] and old["fault"]["reason"] == "gone", old)

# ---- the per-sensor channel rule ---------------------------------------------------------------------------------------
check("the stream table is ADR-0042 decision 8's, with RFC-0052's `calls` and RFC-0053's `answers`", sensors.STREAMS == {
    "depth": "foxglove.RawImage", "color": "foxglove.CompressedImage", "video": "foxglove.CompressedVideo", "infra1": "foxglove.RawImage",
    "infra2": "foxglove.RawImage", "calibration": "foxglove.CameraCalibration", "points": "foxglove.PointCloud",
    "detections": "foxglove.ImageAnnotations", "scan": "foxglove.LaserScan", "stats": "outpost.SensorStats",
    "imu": "outpost.Imu", "pose": "foxglove.PoseInFrame", "depth_confidence": "foxglove.RawImage", "phone_status": "outpost.PhoneStatus",
    "calls": "outpost.ModelCall", "answers": "outpost.PerceptionAnswer"}, sensors.STREAMS)
check("every stream's schema is one the run format can store", all(schemas.schema_for(n)[0] == "protobuf" for n in sensors.STREAMS.values()))
check("the reserved roots are the run format's (libs/sensor refuses the same)", sensors.RESERVED == ("belief", "truth", "depth", "map", "tf", "miniview")
      and all(f'"{r}"' in (SENSOR_SRC / "reader.py").read_text() for r in sensors.RESERVED))
for stream, schema in sensors.STREAMS.items():
    c = sensors.channel(f"/d435-1/{stream}")
    check(f"/d435-1/{stream} is a sensor channel of {schema}", c is not None and (c.sensor, c.stream, c.schema) == ("d435-1", stream, schema), c)
for bad in ("/depth/raw", "/depth/status", "/depth/depth", "/miniview/stats", "/belief/pose", "/truth/depth", "/map/depth", "/tf/stats", "/cam/unknown",
            "/cam", "/cam/depth/extra", "cam/depth", "/Cam/depth", "/-cam/depth", "/cam_1/depth", "/ca m/depth", "//depth", "/cam/", "/rover/signals",
            "/cam/depth ", ""):
    check(f"{bad!r} is not a sensor channel", sensors.channel(bad) is None)
check("topic() builds a channel and refuses a reserved or malformed sensor", sensors.topic("tof", "depth") == "/tof/depth"
      and raises(ValueError, sensors.topic, "depth", "depth") and raises(ValueError, sensors.topic, "Cam", "depth")
      and raises(ValueError, sensors.topic, "cam", "nope"))
check("the old channels are not sensor channels, whatever a sensor is called: /depth/raw is never shadowed",
      all(sensors.channel(t) is None for t in ("/depth/raw", "/depth/status", "/miniview/depth_frame", "/depth")))
check("no topic the run format writes today is a sensor channel", all(sensors.channel(t) is None for t in wire.CHANNELS))

# ---- the old duck channels, read through a table ----------------------------------------------------------------------
old = {t: sensors.old_channel(t) for t in ("/depth/raw", "/depth/status", "/miniview/depth_frame", "/depth")}
check("/depth/raw is the duck's sensor `tof`, stream `depth`, in frame tof", old["/depth/raw"] is not None and old["/depth/raw"].role == "sensor"
      and (old["/depth/raw"].sensor, old["/depth/raw"].stream, old["/depth/raw"].frame) == ("tof", "depth", wire.SENSOR_FRAME), old["/depth/raw"])
check("/depth/status and /miniview/depth_frame are that frame's sidecars, not channels of their own",
      old["/depth/status"].role == old["/miniview/depth_frame"].role == "sidecar" and old["/depth/status"].sensor == "tof")
check("/depth is the navigator's derived points in frame map, NOT a sensor's points",
      old["/depth"].role == "navigator" and old["/depth"].sensor is None and old["/depth"].frame == "map" == wire.FRAMES["/depth"], old["/depth"])
check("the table names every old depth channel the writer has, and no other", set(sensors.OLD_CHANNELS) == {"/depth", "/depth/raw", "/depth/status", "/miniview/depth_frame"}
      and set(sensors.OLD_CHANNELS) <= set(wire.CHANNELS))
check("a topic outside the table has no old reading", sensors.old_channel("/belief/pose") is None and sensors.old_channel("/tof/depth") is None)

# ---- a run with sensor records: written, read back through, compacted ------------------------------------------------------
KEY = keys.make_key("rig", "bench", "viewer")
SENSOR_RECORDS = [
    (0.5, "sensor", {"topic": "/cam/depth", "schema": "foxglove.RawImage", "data": pb("RawImage", **MESSAGES["RawImage"])}),
    (0.5, "sensor", {"topic": "/cam/color", "schema": "foxglove.CompressedImage", "data": pb("CompressedImage", **MESSAGES["CompressedImage"])}),
    (0.6, "sensor", {"topic": "/cam/video", "schema": "foxglove.CompressedVideo", "data": pb("CompressedVideo", **MESSAGES["CompressedVideo"])}),
    (0.6, "sensor", {"topic": "/cam/calibration", "schema": "foxglove.CameraCalibration", "data": pb("CameraCalibration", **MESSAGES["CameraCalibration"])}),
    (0.7, "sensor", {"topic": "/cam/detections", "schema": "foxglove.ImageAnnotations", "data": pb("ImageAnnotations", **MESSAGES["ImageAnnotations"]),
                     "metadata": {"model.sha256": "ab" * 32}}),
    (0.7, "sensor", {"topic": "/lidar/scan", "schema": "foxglove.LaserScan", "data": pb("LaserScan", **MESSAGES["LaserScan"])}),
    (0.8, "sensor", {"topic": "/cam/points", "schema": "foxglove.PointCloud", "data": pb("PointCloud", **MESSAGES["PointCloud"])}),
    (0.8, "sensor", {"topic": "/cam/infra1", "schema": "foxglove.RawImage", "data": pb("RawImage", **MESSAGES["RawImage"])}),
    (0.9, "sensor", {"topic": "/cam/stats", "schema": "outpost.SensorStats", "data": stats_bytes}),
]
run = mcapio.new_run(KEY, {"name": "rig", "radius": 0.1, "height": 0.1}, "bench", "goal-run", T0, "given", None, "00000000-0000-4000-8000-0000000000aa")
rec = mcapio.Recorder(keys.run_dir(tmp / "data", KEY), run)
rec.add(0.1, "tick", {"belief": [0.0, 0.0, 0.0], "truth": None, "cmd": None, "tilt": None, "depth": None, "t_src": 0.1, "raw": {}})
for r in SENSOR_RECORDS:
    rec.add(*r)
rec.add(1.0, "tick", {"belief": [0.1, 0.0, 0.0], "truth": None, "cmd": None, "tilt": None, "depth": None, "t_src": 1.0, "raw": {}})
live = rec.dir / mcapio.LIVE
live_back = mcapio.Follower(rec.dir, keep_raw=True).poll()
check("the live file reads while it is written: the nine sensor records and the ticks around them",
      [k for _, k, _ in live_back].count("sensor") == 9 and [k for _, k, _ in live_back].count("tick") == 2, [k for _, k, _ in live_back])
final = rec.close()
with open(final, "rb") as fh:
    summ = make_reader(fh).get_summary()
    chans = {c.topic: (c, summ.schemas[c.schema_id]) for c in summ.channels.values()}
    msgs = [(chans[summ.channels[m.channel_id].topic][0].topic, m) for _, _, m in make_reader(open(final, "rb")).iter_messages()]
for topic, schema, *_ in ((r[2]["topic"], r[2]["schema"]) for r in SENSOR_RECORDS):
    c, s = chans[topic]
    check(f"{topic}: a protobuf channel whose schema is {schema} with its descriptor set", c.message_encoding == "protobuf" and s.name == schema
          and s.encoding == "protobuf" and s.data == schemas.schema_for(schema)[1], (c.message_encoding, s.name))
check("the detections channel keeps its metadata (the model's sha256) through the live file and compaction",
      chans["/cam/detections"][0].metadata == {"model.sha256": "ab" * 32} and chans["/cam/depth"][0].metadata == {})
for t, kind, p in SENSOR_RECORDS:
    topic = p["topic"]
    wrote = [m for tp, m in msgs if tp == topic]
    check(f"{topic}: the bytes written are the bytes given, unchanged (the device's own timestamp is not the log time)",
          len(wrote) == 1 and wrote[0].data == p["data"], len(wrote))
    check(f"{topic}: the log time is the run's start plus t, not the device's clock", wrote[0].log_time == T0 + round(t * 1e9))
img = unpb("RawImage", next(m for tp, m in msgs if tp == "/cam/depth").data)
check("the device's clock is still the message's own timestamp field", img["timestamp"] == DEVICE, img["timestamp"])

plain = mcapio.read(rec.dir)
sens = [(t, p) for t, k, p in plain if k == "sensor"]
check("read without keep_raw, a sensor record is small: topic, the log time and the byte count, no payload",
      [p["topic"] for _, p in sens] == [r[2]["topic"] for r in SENSOR_RECORDS] and all(set(p) == {"topic", "ns", "bytes"} for _, p in sens)
      and all(p["bytes"] == len(r[2]["data"]) for (_, p), r in zip(sens, SENSOR_RECORDS)) and all(p["ns"] == T0 + round(r[0] * 1e9) for (_, p), r in zip(sens, SENSOR_RECORDS)),
      sens[:2])
full = [(t, p) for t, k, p in mcapio.read(rec.dir, keep_raw=True) if k == "sensor"]
check("read with keep_raw (a copy's view) it carries the schema as stored, the channel's metadata and the message bytes",
      all(p["data"] == r[2]["data"] and p["schema"]["name"] == r[2]["schema"] and p["schema"]["encoding"] == "protobuf"
          and p["schema"]["data"] == schemas.schema_for(r[2]["schema"])[1] for (_, p), r in zip(full, SENSOR_RECORDS))
      and full[4][1]["metadata"] == {"model.sha256": "ab" * 32} and all("ns" in p and "topic" in p for _, p in full))
check("the sensor records come back in time order with the ticks around them", [round(t, 6) for t, _ in full] == sorted(round(t, 6) for t, _ in full))
check("the run's format is still 2 and the writer's version is the one it was", plain[0][2]["format"] == 2 == mcapio.FORMAT and mcapio.VERSION == "0.2")

d = build(plain)
check("the run is built with no reject, and Store holds no payload of a sensor frame", d.run["rejects"] == 0
      and all(set(p) <= {"topic", "ns", "bytes"} for _, _, k, p in d.log if k == "sensor") and sum(1 for _, _, k, _ in d.log if k == "sensor") == 9
      and d.run["ticks"] == 2, (d.run["rejects"], d.run["first_error"]))
d2 = build(mcapio.read(rec.dir, keep_raw=True))
check("even fed a keep_raw record, Store keeps no frame bytes and nothing it holds is bytes",
      all(set(p) <= {"topic", "ns", "bytes"} for _, _, k, p in d2.log if k == "sensor"))
check("a sensor record is not the robot's pose: the run's span is the ticks'", d.run["t0"] == 0.1 and d.run["t1"] == 1.0, (d.run["t0"], d.run["t1"]))

# ---- refused: what is outside the rule, and what the rule does not allow ---------------------------------------------------
w2 = mcapio.Recorder(keys.run_dir(tmp / "bad", KEY), dict(run))
for name, p in (("a topic outside the rule", {"topic": "/cam/bogus", "schema": "foxglove.RawImage", "data": b"x"}),
                ("a reserved sensor name (/depth/raw)", {"topic": "/depth/raw", "schema": "foxglove.RawImage", "data": b"x"}),
                ("a schema that is not the stream's", {"topic": "/cam/depth", "schema": "foxglove.CompressedImage", "data": b"x"}),
                ("no bytes", {"topic": "/cam/depth", "schema": "foxglove.RawImage"}),
                ("bytes that are text", {"topic": "/cam/depth", "schema": "foxglove.RawImage", "data": "AAEC"}),
                ("an unknown schema name", {"topic": "/cam/depth", "schema": "foxglove.Nope", "data": b"x"})):
    check(f"the writer refuses {name}", raises((ValueError, KeyError), w2.add, 1.0, "sensor", p))
w2.add(1.0, "sensor", {"topic": "/cam/depth", "schema": "foxglove.RawImage", "data": b"x"})
check("a topic's schema is fixed by its first message: a later one of another schema is refused",
      raises(ValueError, w2.add, 1.1, "sensor", {"topic": "/cam/depth", "schema": {"name": "foxglove.RawImage", "encoding": "protobuf", "data": b"other"}, "data": b"y"}))
check("wire.CHANNELS is untouched: the writer's table still knows no sensor topic, and _channel still raises for one",
      "/cam/depth" not in wire.CHANNELS and raises(KeyError, mcapio._channel, w2._w, {}, {}, "/cam/depth"))
w2.close()

asm = wire.Assembler()
asm.feed("/miniview/run", T0, json.dumps(run).encode())
check("a message on a topic that is neither the run format's nor a sensor channel is still an error (unknown topic)",
      raises(ValueError, asm.feed, "/cam/bogus", T0 + 1, b"x") and raises(ValueError, asm.feed, "/other/thing", T0 + 1, b"x"))
check("a sensor message before the run record is refused as any message is", raises(ValueError, wire.Assembler().feed, "/cam/depth", T0, b"x"))
asm = wire.Assembler()
asm.feed("/miniview/run", T0, json.dumps(run).encode())
asm.feed("/belief/pose", T0 + 10**8, wire._pb("/belief/pose", wire._pose(T0, "map", [0.0, 0.0, 0.0]), T0 + 10**8))
out = asm.feed("/cam/depth", T0 + 2 * 10**8, SENSOR_RECORDS[0][2]["data"])
check("a sensor message is not a part of a tick: it interrupts one still open (the tick is dropped and said), and is itself a record",
      [k for _, k, _ in out] == ["sensor"] and asm.partials == 1 and "interrupted by /cam/depth" in asm.drain()[0], (out, asm.partials))

# ---- the validator ---------------------------------------------------------------------------------------------------------
good = {"topic": "/cam/depth", "ns": T0, "bytes": 10}
check("validate accepts the small record a reader gives the pages", validate.check(1.0, "sensor", good, 0.0) is None)
check("validate accepts the copy's record (schema as stored, bytes)", validate.check(1.0, "sensor", full[0][1], 0.0) is None)
for name, p in (("a topic outside the rule", dict(good, topic="/cam/bogus")), ("a reserved name", dict(good, topic="/depth/raw")),
                ("no ns", {"topic": "/cam/depth", "bytes": 1}), ("a negative size", dict(good, bytes=-1)), ("a size that is not a number", dict(good, bytes="x")),
                ("a schema that is not the stream's", dict(good, schema={"name": "foxglove.LaserScan"})),
                ("data that is not its size", dict(good, data=b"abc", bytes=4))):
    check(f"validate refuses {name}", validate.check(1.0, "sensor", p, 0.0) is not None)
check("validate still refuses a kind it does not know", validate.check(1.0, "sensors", good, 0.0) == "unknown kind 'sensors'")

# ---- a part that carries sensor channels copies (the runner's TruthCopy, which builds its Follower with keep_raw) ---------------
src_key = keys.make_key("rig", "bench", "payload")
src = mcapio.Recorder(keys.run_dir(tmp / "part", src_key), mcapio.new_run(src_key, {"name": "rig", "radius": 0.1, "height": 0.1}, "bench", "goal-run", T0, "writer"))
src.add(0.1, "tick", {"belief": [0.0, 0.0, 0.0], "t_src": 0.1, "raw": {"wall_ns": T0 + 10**8}})
for r in SENSOR_RECORDS:
    src.add(*r)
src.add(1.0, "tick", {"belief": [0.1, 0.0, 0.0], "t_src": 1.0, "raw": {"wall_ns": T0 + 10**9}})
src.close()
off_key = keys.make_key("rig", "bench", "official")
copy = TruthCopy(src.dir, keys.run_dir(tmp / "official", off_key), off_key, lambda ns, gap: None)
done = copy.finish()
copied = [(round(t, 6), p) for t, k, p in mcapio.read(done.parent, keep_raw=True) if k == "sensor"]
check("TruthCopy copies the part with its sensor channels: the same nine records, the bytes unchanged, no failed copy",
      len(copied) == 9 and [p["data"] for _, p in copied] == [r[2]["data"] for r in SENSOR_RECORDS]
      and [p["topic"] for _, p in copied] == [r[2]["topic"] for r in SENSOR_RECORDS], len(copied))
check("... and the copy's ticks are the part's: the sensor records carry no truth and are not ticks",
      [k for _, k, _ in mcapio.read(done.parent)].count("tick") == 2 and not any(p.get("truth") for _, k, p in mcapio.read(done.parent) if k == "tick"))

# ---- the run record's `parts` (the recorded source, ADR-0042 decision 9), additive --------------------------------------------
PART = {"program": "outpost-sensor", "version": "0.1", "host": "bench-1", "device": {"kind": "d435f", "serial": "123"}, "link": "usb3",
        "calibration_sha256": "a" * 64, "settings_sha256": "b" * 64, "rate_hz": 5.0}
with_parts = mcapio.new_run(KEY, {"name": "rig"}, "bench", "goal-run", T0, "given", parts=[PART])
check("new_run takes parts and leaves a run without them as it was", with_parts["parts"] == [PART] and "parts" not in mcapio.new_run(
    KEY, {"name": "rig"}, "bench", "goal-run", T0, "given"))
check("miniview.run is as it was: parts is not in its schema (so a run without parts is written byte for byte as before)", "parts" not in schemas.MINIVIEW["run"]["properties"])
check("validate accepts a run record with parts, and one without", validate.check(0.0, "run", with_parts, 0.0) is None
      and validate.check(0.0, "run", mcapio.new_run(KEY, {"name": "rig"}, "bench", "goal-run", T0, "given"), 0.0) is None)
for name, parts in (("parts that are not a list", {"program": "x"}), ("a part that is not an object", ["x"]), ("a part with no program", [{"version": "1"}]),
                    ("a part with no version", [{"program": "x"}]), ("a rate that is not a number", [dict(PART, rate_hz="fast")])):
    check(f"validate refuses {name}", validate.check(0.0, "run", dict(with_parts, parts=parts), 0.0) is not None)
back_run = mcapio.read(mcapio.write(keys.run_dir(tmp / "parts", KEY), with_parts, []).parent)[0][2]
check("parts survive the file", back_run["parts"] == [PART])
check("Store keeps the parts on the run for the Observatory", build(mcapio.read(keys.run_dir(tmp / "parts", KEY))).run.get("parts") == [PART])

check.done()
