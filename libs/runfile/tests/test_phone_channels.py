"""The iPhone's four channels in the run format (RFC-0042's amendment of 2026-12-22, A8; ADR-0042's amendment, decision 1): `imu`, `pose`, `depth_confidence` and
`phone_status` are in `sensors.STREAMS`, `outpost.Imu` and `outpost.PhoneStatus` are copied here (runfile.imumsg, runfile.phonestatus) and held equal to libs/sensor's
tables byte for byte, `schema_for` returns them, a run holds them through the live file and compaction, a reader's plain file carrying them is read by `PartFollower`,
and the format version stays 2 (ADR-0034 decision 3).
Run: cd libs/runfile && uv run python tests/test_phone_channels.py"""

import atexit
import importlib.util
import shutil
import sys
import tempfile
import types
from pathlib import Path

from google.protobuf import descriptor_pb2
from mcap.reader import make_reader
from mcap.writer import Writer

from helpers import Checks
from runfile import imumsg, keys, mcapio, phonestatus, schemas, sensors, sensorstats, wire
from foxglove_schemas_protobuf.PoseInFrame_pb2 import PoseInFrame
from foxglove_schemas_protobuf.RawImage_pb2 import RawImage

check = Checks("PHONE CHANNELS")
tmp = Path(tempfile.mkdtemp(prefix="phone-channels-"))
atexit.register(shutil.rmtree, tmp, True)
SENSOR_SRC = Path(__file__).resolve().parents[2] / "sensor" / "src" / "outpost_sensor"
T0 = 1_700_000_000 * 10**9


def load_theirs(module: str):
    """libs/sensor's own file, by path: runfile imports nothing of another unit, and the reader's package needs numpy, so the two things its proto modules
    import (statsproto, and device's ImuSample, which only the encoders use) are put in place first."""
    pkg = sys.modules.setdefault("outpost_sensor", types.ModuleType("outpost_sensor"))
    pkg.__path__ = []
    for name, stub in (("statsproto", None), ("device", types.SimpleNamespace(ImuSample=object))):
        full = f"outpost_sensor.{name}"
        if full in sys.modules:
            continue
        if stub is None:
            spec = importlib.util.spec_from_file_location(full, SENSOR_SRC / f"{name}.py")
            mod = importlib.util.module_from_spec(spec)
            sys.modules[full] = mod
            spec.loader.exec_module(mod)
        else:
            sys.modules[full] = types.ModuleType(full)
            sys.modules[full].ImuSample = object
        setattr(pkg, name, sys.modules[full])
    spec = importlib.util.spec_from_file_location(f"outpost_sensor.{module}", SENSOR_SRC / f"{module}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


check("the four streams are in the table, with the schemas ADR-0042's amendment names", all(
    sensors.STREAMS[k] == v for k, v in {"imu": "outpost.Imu", "pose": "foxglove.PoseInFrame", "depth_confidence": "foxglove.RawImage",
                                         "phone_status": "outpost.PhoneStatus"}.items()))
check("the format version stays 2 (an optional addition needs no new version, ADR-0034 decision 3)", mcapio.FORMAT == 2)

# ---- the two descriptor copies, byte for byte -----------------------------------------------------------------------------
for ours, file_name, module, proto in ((imumsg, "Imu", "imuproto", "Imu.proto"), (phonestatus, "PhoneStatus", "phonestatusproto", "PhoneStatus.proto")):
    theirs = load_theirs(module)
    check(f"{file_name}: the descriptor set runfile stores is the one libs/sensor advertises, byte for byte", ours.descriptor_set() == theirs.descriptor_set())
    check(f"{file_name}: its .proto text is the one libs/sensor keeps ({proto})", ours.proto_text() == theirs.proto_text() == (SENSOR_SRC / proto).read_text())
    check(f"{file_name}: the table is the same message table", ours.MESSAGES == theirs.MESSAGES)
    check(f"{file_name}: schema_for names it outpost.{file_name}, protobuf", schemas.schema_for(f"outpost.{file_name}") == ("protobuf", theirs.descriptor_set()))
    fds = descriptor_pb2.FileDescriptorSet.FromString(ours.descriptor_set())
    check(f"{file_name}: the set is one file named for it", [f.name for f in fds.file] == [ours.FILE])

imuproto, phoneproto = load_theirs("imuproto"), load_theirs("phonestatusproto")
imu_bytes = imuproto.statsproto.encode_message(imuproto.MESSAGES, "Imu", {
    "header": {"stamp": {"sec": 5, "nsec": 7}, "frame_id": "phone_imu"}, "orientation": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
    "orientation_covariance": [-1.0] + [0.0] * 8, "angular_velocity": {"x": 0.1, "y": 0.2, "z": 0.3}, "angular_velocity_covariance": [0.0] * 9,
    "linear_acceleration": {"x": 0.0, "y": 0.0, "z": 9.8}, "linear_acceleration_covariance": [0.0] * 9})
got = imumsg.decode(imu_bytes)
check("Imu: bytes the reader encodes decode by runfile's descriptor; a field left off (the magnetic field) is not in the dict", got["header"]["frame_id"] == "phone_imu"
      and got["linear_acceleration"]["z"] == 9.8 and got["orientation_covariance"][0] == -1.0 and "magnetic_field_ut" not in got, got)
phone_bytes = phoneproto.statsproto.encode_message(phoneproto.MESSAGES, "PhoneStatus", {
    "header": {"stamp": {"sec": 1, "nsec": 2}, "frame_id": "phone_phone"}, "thermal": "nominal", "battery": 0.5, "charging": False, "cpu_pct": 12.5,
    "streams": [{"name": "depth", "rate_hz": 30.0, "drops": 1}], "tracking": "normal", "reason": None})
got = phonestatus.decode(phone_bytes)
check("PhoneStatus: bytes the reader encodes decode: the optional bool kept when false, the optional reason left off", got["thermal"] == "nominal" and got["charging"] is False
      and got["battery"] == 0.5 and got["streams"][0]["drops"] == 1 and "reason" not in got, got)

# ---- a run holds the four channels through the live file and compaction ------------------------------------------------
pose = PoseInFrame(frame_id="oak_world").SerializeToString()
conf = RawImage(frame_id="oak_depth", width=2, height=1, encoding="mono8", step=2, data=b"\x01\x02").SerializeToString()
RECORDS = [
    (0.1, "sensor", {"topic": "/phone/imu", "schema": "outpost.Imu", "data": imu_bytes}),
    (0.2, "sensor", {"topic": "/phone/pose", "schema": "foxglove.PoseInFrame", "data": pose, "metadata": {"tracking.published": "normal"}}),
    (0.3, "sensor", {"topic": "/phone/depth_confidence", "schema": "foxglove.RawImage", "data": conf}),
    (0.4, "sensor", {"topic": "/phone/phone_status", "schema": "outpost.PhoneStatus", "data": phone_bytes}),
]
key = keys.make_key("stand", "bench", "phone")
run = mcapio.new_run(key, {"name": "stand"}, "bench", "explore", T0, "given", None, "00000000-0000-4000-8000-0000000000bb")
rec = mcapio.Recorder(keys.run_dir(tmp / "data", key), run)
for r in RECORDS:
    rec.add(*r)
live = mcapio.Follower(rec.dir, keep_raw=True).poll()
check("the live file reads the four channels", [p["topic"] for _, k, p in live if k == "sensor"] == [r[2]["topic"] for r in RECORDS])
final = rec.close()
with open(final, "rb") as fh:
    summ = make_reader(fh).get_summary()
    chans = {c.topic: (c, summ.schemas[c.schema_id]) for c in summ.channels.values()}
for _, _, p in RECORDS:
    c, s = chans[p["topic"]]
    check(f"{p['topic']}: a protobuf channel of {p['schema']} with its descriptor set", c.message_encoding == "protobuf" and s.name == p["schema"]
          and s.data == schemas.schema_for(p["schema"])[1])
check("the pose channel keeps its metadata", chans["/phone/pose"][0].metadata == {"tracking.published": "normal"})
check("the run record's format is still 2", mcapio.read(rec.dir)[0][1] == "run" and mcapio.read(rec.dir)[0][2]["format"] == 2)

# ---- a reader's plain file carrying them is read by PartFollower -------------------------------------------------------
plain = tmp / "reader.mcap"
with open(plain, "wb") as fh:
    w = Writer(fh)
    w.start()
    for _, _, p in RECORDS:
        name, enc, data, meta = wire.sensor_schema(p)
        sid = w.register_schema(name, enc, data)
        w.add_message(w.register_channel(p["topic"], "protobuf", sid, meta), 10, p["data"], 10)
    w.finish()
pf = mcapio.PartFollower(plain)
got = pf.poll()
check("PartFollower takes the four channels, with their schema and bytes", [g[0] for g in got] == [r[2]["topic"] for r in RECORDS]
      and all(g[4] == r[2]["data"] and g[2]["name"] == r[2]["schema"] for g, r in zip(got, RECORDS)), [g[0] for g in got])
check("PartFollower reports no error for them", pf.take_errors() == [])

# ---- a decoder builds its message class once (a 100 Hz imu must not rebuild a descriptor pool per message) -----------------------------------
IMU = (imumsg.MESSAGES, imumsg.FILE, imumsg.NAME)
check("sensorstats.message_class returns the same class twice", sensorstats.message_class() is sensorstats.message_class())
check("the Imu class is the same twice", sensorstats.message_class(*IMU) is sensorstats.message_class(*IMU))
check("the Imu and the PhoneStatus classes are two", sensorstats.message_class(*IMU) is not sensorstats.message_class(phonestatus.MESSAGES, phonestatus.FILE, phonestatus.NAME))

check.done()
