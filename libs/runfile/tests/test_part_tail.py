"""The last window of a copy takes the part's records up to the copy's finish (RFC-0053 1.3a and 1.4 step 3c, Q29): a record a process writes at
the recording's stop falls after the payload's last record and was cut as `outside`. The three cases the RFC names: a record in the gap
between two windows is still `outside`; a record after the last window's end, up to the finish, is merged at the window's offset plus its
time; one after the finish is `outside`. With no `part_until_ns` the copy is what it was (test_part_merge.py holds the digests).
Run: cd libs/runfile && uv run python tests/test_part_tail.py"""

import atexit
import base64
import shutil
import tempfile
from pathlib import Path

from google.protobuf import json_format
from mcap.records import Channel, Message
from mcap.stream_reader import StreamReader
from mcap.writer import Writer as McapWriter

from helpers import Checks
from runfile import keys, mcapio, schemas, sensors
from runfile.truthcopy import TruthCopy

check = Checks("PART TAIL")
tmp = Path(tempfile.mkdtemp(prefix="part-tail-"))
atexit.register(shutil.rmtree, tmp, True)
T0 = 1_795_000_000 * 10**9
META = {"kind": "record", "sensor": "cam", "created_utc": "2026-12-17T12:11:44.388+00:00", "streams": '["depth"]', "decimate_hz": "5.0",
        "reader.contract": "1", "reader.version": "0.1.0", "host.os": "Linux-x86_64", "unit.maker": "Fake", "unit.model": "FakeCam",
        "unit.serial": "FAKE0001", "unit.firmware": "1.0.0", "link.usb_speed": "3.2", "link.port_path": "fake-1-2",
        "calibration.sha256": "a" * 64, "settings_dump.sha256": "b" * 64, "settings_dump.format": "fake-settings-json"}


def s(x: float, base: int = T0) -> int:
    return base + round(x * 1e9)


def frame(n: int) -> bytes:
    msg = schemas.message_class("RawImage")()
    json_format.ParseDict({"timestamp": "1970-01-01T00:16:40.000000123Z", "frame_id": "cam_depth", "width": 2, "height": 1, "encoding": "16UC1", "step": 4,
                           "data": base64.b64encode(bytes([n, 0, n, 0])).decode()}, msg)
    return msg.SerializeToString()


def recording(path: Path, records: list) -> Path:
    with open(path, "wb") as fh:
        w = McapWriter(fh, use_chunking=False)
        w.start(profile="", library="outpost-sensor test")
        w.add_metadata("outpost.recording", dict(META))
        ch = {}
        for topic, ns, data in records:
            if topic not in ch:
                enc, sdata = schemas.schema_for(sensors.channel(topic).schema)
                ch[topic] = w.register_channel(topic, "protobuf", w.register_schema(sensors.channel(topic).schema, enc, sdata))
            w.add_message(ch[topic], ns, data, ns)
        w.add_metadata("outpost.recording.end", {"reason": "stopped", "duration_s": "3.0"})
        w.finish()
    return path


def sensor_msgs(mcap: Path) -> list:
    """(topic, log_time, data) of the sensor channels of a finished official run, in file order."""
    out, topics = [], {}
    with open(mcap, "rb") as fh:
        fh.read(8)
        for rec in StreamReader(fh, skip_magic=True).records:
            if isinstance(rec, Channel):
                topics[rec.id] = rec.topic
            elif isinstance(rec, Message) and sensors.channel(topics[rec.channel_id]):
                out.append((topics[rec.channel_id], rec.log_time, rec.data))
    return out


def payload(data: Path, name: str, start: int, ticks: int = 6) -> Path:
    key = keys.make_key("duck", "room", name)
    rec = mcapio.Recorder(keys.run_dir(data, key), mcapio.new_run(key, {"name": "duck", "radius": 0.1, "height": 0.1}, "room", "goal-run", start, "writer"))
    for i in range(1, ticks + 1):
        rec.add(i / 10, "tick", {"belief": [0.01 * i, 0.0, 0.0], "t_src": i / 10, "raw": {"wall_ns": start + i * 100_000_000}})
    rec.close()
    return keys.run_dir(data, key)


def official(data: Path, name: str):
    key = keys.make_key("duck", "room", name)
    return key, keys.run_dir(data, key)


def never(wall_ns, gap):
    return None


# ---- one window: a goal's own copy ---------------------------------------------------------------------------------------------
p = payload(tmp / "one", "p", T0)
part = recording(tmp / "one.mcap", [("/cam/depth", s(0.32), frame(1)),      # inside the window (the last tick is at 0.6)
                                    ("/cam/depth", s(2.0), frame(2)),       # after the window's end, before the finish
                                    ("/cam/depth", s(9.0), frame(3))])      # after the finish


def run(until, name):
    key, odir = official(tmp / name, "o")
    c = TruthCopy(p, odir, key, never, part_lag_s=0.0)
    c.add_part(part)
    return c, sensor_msgs(c.finish(part_until_ns=until))


c, got = run(s(3.0), "until")
check("a record after the last window's end and not after the finish is merged, at the window's start plus its time",
      [d for _, _, d in got] == [frame(1), frame(2)] and [ns for _, ns, _ in got] == [s(0.32), s(2.0)], [ns - T0 for _, ns, _ in got])
check("... the one after the finish is outside, and the figures say so", c.stats()["parts"] == {"merged": 2, "outside": 1, "late": 0}, c.stats()["parts"])
c, got = run(None, "none")
check("with no finish time named the copy is as it was: both records after the window are cut",
      [d for _, _, d in got] == [frame(1)] and c.stats()["parts"] == {"merged": 1, "outside": 2, "late": 0}, c.stats()["parts"])

# ---- two windows: a course's seeds on one copy ----------------------------------------------------------------------------------
T1 = T0 + 100 * 10**9
p1, p2 = payload(tmp / "two", "p1", T0), payload(tmp / "two", "p2", T1)
part2 = recording(tmp / "two.mcap", [("/cam/depth", s(0.32), frame(1)),
                                     ("/cam/depth", s(50.0), frame(2)),             # in the gap between the two windows
                                     ("/cam/depth", s(0.32, T1), frame(3)),
                                     ("/cam/depth", s(2.0, T1), frame(4)),          # after the last window, before the finish
                                     ("/cam/depth", s(9.0, T1), frame(5))])         # after the finish
key, odir = official(tmp / "two-run", "o")
c = TruthCopy(p1, odir, key, never, part_lag_s=0.0)
c.add_part(part2)
c.pump()
c.next_source(p2)
offset = c.offset
got = sensor_msgs(c.finish("passed", part_until_ns=s(3.0, T1)))
check("two windows: the gap record is still outside; the one after the last window, up to the finish, is merged at the last window's offset",
      [d for _, _, d in got] == [frame(1), frame(3), frame(4)] and got[2][1] == s(offset + 2.0), [ns - T0 for _, ns, _ in got])
check("... and the one after the finish is outside, with the gap's", c.stats()["parts"] == {"merged": 3, "outside": 2, "late": 0}, c.stats()["parts"])

check.done()
