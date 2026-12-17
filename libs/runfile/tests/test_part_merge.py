"""The runner merges a reader's recording into the official run (VIEWER-PLATFORM-PLAN step 2, ADR-0022's amendment in preparation,
ADR-0042 decision 9): `TruthCopy.add_part(recording)` follows the reader's MCAP file as a second source. Its sensor records are placed at
the source's started_at_ns + t (never the record's own ns), between ticks (never inside one), inside the window of the payload run they
belong to (a reader's records before a run, between two runs and after the last are cut), with no truth on them; the run record's `parts`
names the recording; a part with a topic outside the sensor rule is refused. With no part the copy is what it was: the golden file holds
the digests of that copy's output, taken on the code before the change (`--write` makes it, and was run only there).
Run: cd libs/runfile && uv run python tests/test_part_merge.py"""

import atexit
import base64
import hashlib
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path
from unittest import mock

from google.protobuf import json_format
from mcap.reader import make_reader
from mcap.records import Channel, Message, Schema
from mcap.stream_reader import StreamReader
from mcap.writer import Writer as McapWriter

from helpers import Checks
from runfile import keys, mcapio, schemas, sensors, truthcopy
from runfile.adapters.duck import ROBOT, DuckLog
from runfile.store import build
from runfile.truthcopy import TruthCopy, TruthLog

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "fixtures" / "truthcopy-noparts.golden.json"
check = Checks("PART MERGE")
tmp = Path(tempfile.mkdtemp(prefix="part-merge-"))
atexit.register(shutil.rmtree, tmp, True)
T0 = 1_795_000_000 * 10**9
NOWHERE = Path("/nonexistent/duck-run")
FIXED_UUID = "00000000-0000-4000-8000-0000000000aa"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def rows_of(goals: int, per_goal: int = 6) -> list:
    out, t, wall = [], 0.0, T0 + 5_000_000_000
    for g in range(1, goals + 1):
        off = (0.3 * g, -0.2 * g, 0.1 * g)
        for i in range(per_goal):
            t, wall = t + 0.1, wall + 100_000_000
            tx, ty, tyaw = 0.05 * i, 0.01 * i, 0.02 * i
            c, s = math.cos(off[2]), math.sin(off[2])
            pose = [round(off[0] + c * tx - s * ty, 4), round(off[1] + s * tx + c * ty, 4), round(off[2] + tyaw, 4)]
            out.append({"pose": pose, "vx": 0.2, "vyaw": 0.0, "tilt": [0.5, -0.2], "nearest_mm": 500 - i, "t": round(t, 3),
                        "wall_ns": wall, "truth": [round(tx, 4), round(ty, 4), round(tyaw, 4)], "truth_z": 0.1161,
                        "truth_quat": [0.999, 0.001, -0.002, round(0.01 * i, 6)]})
            if i == 1:
                t, wall = t + 0.05, wall + 50_000_000
                out.append({"event": "plan", "pose": pose, "goal": [1.0, 0.5], "path": [[0, 0], [1.0, 0.5]], "t": round(t, 3), "wall_ns": wall})
        t, wall = t + 0.05, wall + 50_000_000
        out.append({"event": "reached", "goal": [1.0 * g, 0.5], "pose": out[-1]["pose"], "t": round(t, 3), "wall_ns": wall})
    return out


def without_truth(rows: list) -> list:
    return [{k: v for k, v in r.items() if k not in ("truth", "truth_z", "truth_quat")} for r in rows]


def truth_log(rows: list) -> TruthLog:
    log = TruthLog()
    for r in rows:
        if "truth" in r:
            log.add(r["wall_ns"], r["truth"], r["truth_z"], r["truth_quat"])
    return log


class PayloadWriter:
    def __init__(self, data: Path, name: str, evaluation: bool, start: int = T0):
        key = keys.make_key("duck", "room", name)
        self.key, self.dir = key, keys.run_dir(data, key)
        self.rec = mcapio.Recorder(self.dir, mcapio.new_run(key, dict(ROBOT), "room", "challenge", start, "writer"))
        self.log = DuckLog(NOWHERE, "room")
        self.log.start, self.log.header, self.log.fresh = None, [], True
        self.log.reset_per_goal = evaluation

    def row(self, r: dict) -> None:
        for rec in self.log.feed_row(r):
            self.rec.add(*rec)

    def close(self) -> Path:
        for rec in self.log.finish():
            self.rec.add(*rec)
        return self.rec.close()


def write_payload(data: Path, name: str, rows: list, evaluation: bool, start: int = T0) -> Path:
    w = PayloadWriter(data, name, evaluation, start)
    for r in rows:
        w.row(r)
    w.close()
    return w.dir


# ---- the digests of today's copy (no part) ------------------------------------------------------------------------------------

def file_digest(mcap: Path) -> dict:
    h, n = hashlib.sha256(), {"schemas": 0, "channels": 0, "messages": 0}
    with open(mcap, "rb") as fh:
        fh.read(8)
        for rec in StreamReader(fh, skip_magic=True).records:
            if isinstance(rec, Schema):
                row, key = [rec.id, rec.name, rec.encoding, sha(rec.data)], "schemas"
            elif isinstance(rec, Channel):
                row, key = [rec.id, rec.topic, rec.message_encoding, rec.schema_id, sorted(rec.metadata.items())], "channels"
            elif isinstance(rec, Message):
                row, key = [rec.channel_id, rec.log_time, rec.publish_time, rec.sequence, sha(rec.data)], "messages"
            else:
                continue
            n[key] += 1
            h.update(json.dumps(row).encode())
    return {"sha256": h.hexdigest(), **n}


def digest_of(copy: TruthCopy, done: Path) -> dict:
    recs = lambda raw: sha(json.dumps(mcapio.read(done.parent, keep_raw=raw), sort_keys=True).encode())   # noqa: E731
    return {"file": file_digest(done), "records": recs(False), "records_keep_raw": recs(True), "stats": copy.stats(),
            "end": sha(json.dumps([p for _, k, p in mcapio.read(done.parent) if k == "end"], sort_keys=True).encode())}


def official(data: Path, name: str):
    key = keys.make_key("duck", "room", name)
    return key, keys.run_dir(data, key)


def noparts_cases() -> dict:
    """What the runner's copy writes with no part: one goal, an evaluation (a payload that carries two goals), two payloads on one
    official run (next_source: the Remote path), and a live copy (a pump a row at a time)."""
    out = {}
    with mock.patch.object(truthcopy.uuid, "uuid4", return_value=FIXED_UUID):
        for name, evaluation, goals in (("one goal", False, 1), ("evaluation", True, 2)):
            rows, data = rows_of(goals), tmp / "np-" / name
            payload = write_payload(data / "payload", "p", without_truth(rows), evaluation)
            key, odir = official(data / "official", "o")
            copy = TruthCopy(payload, odir, key, truth_log(rows).nearest, reset_per_goal=evaluation)
            out[name] = digest_of(copy, copy.finish())
        rows, data = rows_of(1), tmp / "np-" / "next"
        p1 = write_payload(data / "p1", "p1", without_truth(rows), False)
        p2 = write_payload(data / "p2", "p2", without_truth(rows), False, T0 + 100 * 10**9)
        key, odir = official(data / "official", "o")
        copy = TruthCopy(p1, odir, key, truth_log(rows).nearest)
        copy.pump()
        copy.next_source(p2)
        out["two payloads"] = digest_of(copy, copy.finish("passed"))
        rows, data = rows_of(1), tmp / "np-" / "live"
        w = PayloadWriter(data / "payload", "p", False)
        key, odir = official(data / "official", "o")
        copy = TruthCopy(w.dir, odir, key, truth_log(rows).nearest)
        for r in without_truth(rows):
            w.row(r)
            copy.pump()
        copy.add(copy.last_t, "event", {"kind": "evaluated", "text": "ok", "notable": True, "t_src": None, "raw": {}})
        w.close()
        out["live"] = digest_of(copy, copy.finish("passed"))
    return out


if "--write" in sys.argv:
    GOLDEN.write_text(json.dumps(noparts_cases(), indent=1, sort_keys=True) + "\n")
    print(f"wrote {GOLDEN}")
    sys.exit(0)

golden = json.loads(GOLDEN.read_text())
now = noparts_cases()
for name in golden:
    check(f"no part, {name}: the official run is today's, byte for byte (schemas, channels, messages, records, stats, the end)",
          now.get(name) == golden[name], "" if now.get(name) == golden[name] else f"{now.get(name)} != {golden[name]}")
check("no part: no `parts` on the run record and no `parts` in the copy's figures", all("parts" not in c["stats"] for c in now.values()))

# ---- a reader's recording, written as libs/sensor writes one (MCAP, metadata first, the sensor's own channels) ----------------------

DEVICE = "1970-01-01T00:16:40.000000123Z"
META = {"kind": "record", "sensor": "cam", "created_utc": "2026-12-17T12:11:44.388+00:00", "streams": '["depth"]', "decimate_hz": "5.0",
        "reader.contract": "1", "reader.version": "0.1.0", "host.os": "Linux-x86_64", "unit.maker": "Fake", "unit.model": "FakeCam",
        "unit.serial": "FAKE0001", "unit.firmware": "1.0.0", "link.usb_speed": "3.2", "link.port_path": "fake-1-2",
        "calibration.sha256": "a" * 64, "settings_dump.sha256": "b" * 64, "settings_dump.format": "fake-settings-json"}


def pb(short: str, **fields) -> bytes:
    msg = schemas.message_class(short)()
    json_format.ParseDict(fields, msg)
    return msg.SerializeToString()


def frame(n: int) -> bytes:
    return pb("RawImage", timestamp=DEVICE, frame_id="cam_depth", width=2, height=1, encoding="16UC1", step=4,
              data=base64.b64encode(bytes([n, 0, n, 0])).decode())


def cal() -> bytes:
    return pb("CameraCalibration", timestamp=DEVICE, frame_id="cam_depth", width=2, height=1, distortion_model="plumb_bob", D=[0.0] * 5,
              K=[300.0, 0, 1, 0, 300.0, 0, 0, 0, 1], R=[1, 0, 0, 0, 1, 0, 0, 0, 1], P=[300.0, 0, 1, 0, 0, 300.0, 0, 0, 0, 0, 1, 0])


class Recording:
    """A reader's recording written live: every record on disk as it is added, no footer until `finish` (a copy that follows it reads what is there)."""

    def __init__(self, path: Path, meta: dict | None = META, topics: dict | None = None):
        self.fh = open(path, "wb")
        self.w = McapWriter(self.fh, use_chunking=False)
        self.w.start(profile="", library="outpost-sensor test")
        if meta is not None:
            self.w.add_metadata("outpost.recording", dict(meta))
        self.ch = {}
        self.topics = topics
        self.fh.flush()

    def add(self, topic: str, ns: int, data: bytes) -> None:
        if topic not in self.ch:
            name = (sensors.channel(topic).schema if sensors.channel(topic) else "foxglove.RawImage")
            enc, sdata = schemas.schema_for(name)
            self.ch[topic] = self.w.register_channel(topic, "protobuf", self.w.register_schema(name, enc, sdata))
        self.w.add_message(self.ch[topic], ns, data, ns)
        self.fh.flush()

    def finish(self) -> None:
        self.w.add_metadata("outpost.recording.end", {"reason": "stopped", "duration_s": "3.0"})
        self.w.finish()
        self.fh.close()


def recording(path: Path, records: list, meta: dict | None = META) -> Path:
    r = Recording(path, meta)
    for topic, ns, data in records:
        r.add(topic, ns, data)
    r.finish()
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


def comparable(run_dir: Path, sensor: bool) -> list:
    out = []
    for t, kind, p in mcapio.read(run_dir, keep_raw=True):
        if kind == "sensor" and not sensor:
            continue
        if kind == "run":
            p = {k: v for k, v in p.items() if k not in ("key", "uuid", "official", "parts")}
        if kind == "end":
            p = {k: v for k, v in p.items() if k != "truth_copy"}
        out.append((round(t, 6), kind, p))
    return out


def raises(exc, fn, *a, **kw):
    try:
        fn(*a, **kw)
    except exc as e:
        return str(e) or True
    return False


def s(x: float, base: int = T0) -> int:
    return base + round(x * 1e9)


# ---- one payload and a part --------------------------------------------------------------------------------------------------
rows = rows_of(1)
data = tmp / "one"
payload = write_payload(data / "payload", "p", without_truth(rows), False)
ptimes = [t for t, k, _ in mcapio.read(payload) if k == "tick"]
check("the payload's ticks are where the test thinks they are", ptimes[:2] == [0.1, 0.2] and ptimes[-1] > 0.6, ptimes)
plain_key, plain_dir = official(data / "plain", "o")
plain = TruthCopy(payload, plain_dir, plain_key, truth_log(rows).nearest)
plain.finish()

RECORDS = [("/cam/calibration", s(-2.0), cal()),                   # before the run: the calibration, a state, is carried in
           ("/cam/depth", s(-0.5), frame(1)),                        # before the run: cut
           ("/cam/depth", s(0.05), frame(2)), ("/cam/depth", s(0.12), frame(3)),
           ("/cam/depth", s(0.33), frame(4)), ("/cam/calibration", s(0.4), cal()), ("/cam/depth", s(0.52), frame(5)),
           ("/cam/depth", s(5.0), frame(6))]                          # after the run: cut
part = recording(tmp / "cam-one.mcap", RECORDS)
key, odir = official(data / "merged", "o")
copy = TruthCopy(payload, odir, key, truth_log(rows).nearest, part_lag_s=0.0)
copy.add_part(part)
done = copy.finish()
got = sensor_msgs(done)
check("the merged run holds the part's records inside the run (and the calibration carried in) and none outside it",
      len(got) == 6 and all(d != frame(i) for _, _, d in got for i in (1, 6)), len(got))
check("placement is started_at_ns + t: the log time of each is the run's start plus its t, in time order",
      [ns for _, ns, _ in got] == sorted(ns for _, ns, _ in got) and [ns for _, ns, _ in got][1:] == [r[1] for r in RECORDS[2:7]], [ns - T0 for _, ns, _ in got])
check("the calibration before the run is carried to its start (t 0), once; the one inside it is kept at its own time",
      [ns - T0 for t, ns, _ in got if t == "/cam/calibration"] == [0, round(0.4 * 1e9)], [(t, ns - T0) for t, ns, _ in got])
check("the bytes are the reader's, unchanged", sorted(d for _, _, d in got) == sorted([cal(), cal()] + [frame(i) for i in (2, 3, 4, 5)]))
check("with the sensor records left out the run is the run with no part, record by record",
      comparable(done.parent, False) == comparable(plain_dir, False))
reread = mcapio.Follower(done.parent, keep_raw=True)
recs = reread.poll()
check("no tick was dropped: the reader's records sit between ticks, never inside one (no partial tick, the same ticks)",
      reread.asm.partials == 0 and [k for _, k, _ in recs].count("tick") == len(ptimes) and not reread.take_errors(), reread.asm.partials)
sens = [(t, p) for t, k, p in recs if k == "sensor"]
check("... and none of them carries truth, a pose or a tick part (a sensor record has a topic, its schema and bytes only)",
      all(set(p) == {"topic", "schema", "metadata", "ns", "bytes", "data"} for _, p in sens) and len(sens) == 6)
ticks = [p for _, k, p in recs if k == "tick"]
check("the ticks keep their truth as before", all(p.get("truth") for p in ticks) and copy.stats()["paired"] == len(ticks), copy.stats())
with open(done, "rb") as fh:
    summary = make_reader(fh).get_summary()
    names = [x.name for x in summary.schemas.values()]
    ch_ids = {c.topic: c.id for c in summary.channels.values()}
check("each schema is registered once, and each topic has one channel of the official writer's (ids are not the part's: the part's depth was 1)",
      names.count("foxglove.RawImage") == 1 and names.count("foxglove.CameraCalibration") == 1 and len(ch_ids) == len(summary.channels)
      and "/cam/depth" in ch_ids and "/cam/calibration" in ch_ids, (names, ch_ids))
run_rec = [p for _, k, p in recs if k == "run"][0]
check("the run record's `parts` names the reader's recording, its program, device, link, calibration, settings and rate",
      run_rec.get("parts") == [{"program": "outpost-sensor", "version": "0.1.0", "host": "Linux-x86_64", "sensor": "cam",
                                "recording": "cam-one.mcap", "device": {"maker": "Fake", "model": "FakeCam", "serial": "FAKE0001", "firmware": "1.0.0"},
                                "link": "3.2", "calibration_sha256": "a" * 64, "settings_sha256": "b" * 64, "rate_hz": 5.0,
                                "streams": ["depth"]}], run_rec.get("parts"))
d = build(mcapio.read(done.parent))
check("the Observatory's reader takes the run: nothing rejected, the parts on the run", d.run["rejects"] == 0 and d.run.get("parts") == run_rec["parts"],
      d.run["rejects"])
check("the copy's figures count the part (records merged, cut, late) and the end record carries them",
      copy.stats()["parts"] == {"merged": 6, "outside": 2, "late": 0} and [p for _, k, p in recs if k == "end"][-1]["truth_copy"]["parts"] == copy.stats()["parts"], copy.stats())
check("the ticks, paired and unpaired, are counted as with no part", {k: v for k, v in copy.stats().items() if k != "parts"} == plain.stats())

# ---- two payloads on one official run: each part record goes to the window it is in, at that window's offset --------------------
rows = rows_of(1)
data = tmp / "two"
p1 = write_payload(data / "p1", "p1", without_truth(rows), False)
p2 = write_payload(data / "p2", "p2", without_truth(rows), False, T0 + 100 * 10**9)
RECORDS2 = [("/cam/depth", s(0.12), frame(1)),                       # in the first window
            ("/cam/depth", s(50.0), frame(2)),                       # between the two runs: cut
            ("/cam/depth", s(0.12, T0 + 100 * 10**9), frame(3)),     # in the second window, the same t into it
            ("/cam/depth", s(0.5, T0 + 100 * 10**9), frame(4))]
part2 = recording(tmp / "cam-two.mcap", RECORDS2)
key, odir = official(data / "merged", "o")
copy = TruthCopy(p1, odir, key, truth_log(rows).nearest, part_lag_s=0.0)
copy.add_part(part2)
copy.pump()
copy.next_source(p2)
offset = copy.offset
done = copy.finish("passed")
got = sensor_msgs(done)
check("two payloads: the record in the first window is kept at its t, the one between the runs is cut",
      got[0][1] == s(0.12) and [d for _, _, d in got] == [frame(1), frame(3), frame(4)], [ns - T0 for _, ns, _ in got])
check("... and the second window's records are at that run's offset in the official run (not at the source's own ns)",
      [ns for _, ns, _ in got[1:]] == [s(offset + 0.12), s(offset + 0.5)] and got[1][1] != RECORDS2[2][1], [ns - T0 for _, ns, _ in got])
check("... and counted", copy.stats()["parts"] == {"merged": 3, "outside": 1, "late": 0}, copy.stats())
fol = mcapio.Follower(done.parent, keep_raw=True)
fol.poll()
check("two payloads: no tick dropped", fol.asm.partials == 0 and not fol.take_errors())

# ---- a part that is not a sensor's recording is refused ----------------------------------------------------------------------------
data = tmp / "refuse"
rows = rows_of(1)
payload = write_payload(data / "payload", "p", without_truth(rows), False)


def copy_with(part: Path, **kw) -> TruthCopy:
    k, o = official(data / part.stem, "o")
    c = TruthCopy(payload, o, k, truth_log(rows).nearest, part_lag_s=0.0, **kw)
    c.add_part(part)
    return c


bad = recording(tmp / "bad-topic.mcap", [("/cam/depth", s(0.12), frame(1)), ("/belief/pose", s(0.15), b"x")])
check("a part with a channel outside the sensor rule (a pose: a truth-looking channel) is refused, and nothing of it is in the run",
      raises(ValueError, copy_with(bad).finish), "")
snap = recording(tmp / "snapshot.mcap", [("/cam/depth", s(0.12), frame(1))], meta=dict(META, kind="snapshot"))
check("a snapshot is not a recording of a run: refused", raises(ValueError, copy_with(snap).finish))
bare = recording(tmp / "bare.mcap", [("/cam/depth", s(0.12), frame(1))], meta=None)
check("a file with no outpost.recording metadata is refused", raises(ValueError, copy_with(bare).finish))
check("a file that does not exist is refused", raises(ValueError, copy_with(tmp / "nowhere.mcap").finish))
reserved = recording(tmp / "reserved.mcap", [("/depth/raw", s(0.12), frame(1))])
check("a channel that is the run format's own (/depth/raw) is refused", raises(ValueError, copy_with(reserved).finish))
c = copy_with(part)
check("two parts of one sensor name are refused", raises(ValueError, c.add_part, part))
c.pump()
check("a part cannot be added once the run record is written", raises(ValueError, c.add_part, tmp / "cam-two.mcap"))

# ---- live: the reader's file is followed as it grows; the copy lags the clock so a late chunk is not late ----------------------------
rows = rows_of(1)
data = tmp / "live"
w = PayloadWriter(data / "payload", "p", False)
live = Recording(tmp / "cam-live.mcap")
now_ns = [T0]
key, odir = official(data / "merged", "o")
copy = TruthCopy(w.dir, odir, key, truth_log(rows).nearest, part_lag_s=1.0, clock=lambda: now_ns[0])
copy.add_part(tmp / "cam-live.mcap")
live.add("/cam/depth", s(0.12), frame(1))
for r in without_truth(rows)[:6]:
    w.row(r)
now_ns[0] = s(0.45)
copy.pump()
check("live: a copy with a part holds the payload's records for the lag (1 s): the run record is written, no tick is yet", copy.rec is not None
      and copy.stats()["ticks"] == 0, copy.stats())
live.add("/cam/depth", s(0.3), frame(2))                         # the reader's chunk arrives after the payload's rows: still inside the lag
now_ns[0] = s(1.45)
copy.pump()
check("live: later, the rows up to a second old are copied, with the reader's records that came meanwhile, in order",
      copy.stats()["ticks"] >= 4 and copy.stats()["parts"]["merged"] == 2 and copy.stats()["parts"]["late"] == 0, copy.stats())
live.add("/cam/depth", s(0.2), frame(3))                         # older than what was copied, and beyond the lag: late, said and not written
live.add("/cam/depth", s(0.6), frame(4))
for r in without_truth(rows)[6:]:
    w.row(r)
w.close()
live.finish()
now_ns[0] = s(9.0)
done = copy.finish("passed")
got = sensor_msgs(done)
check("live: a record that came too late is counted, not written, never put back in time; the others are in order",
      copy.stats()["parts"]["late"] == 1 and [d for _, _, d in got] == [frame(1), frame(2), frame(4)] and [ns for _, ns, _ in got] == sorted(ns for _, ns, _ in got),
      (copy.stats(), [ns - T0 for _, ns, _ in got]))
fol = mcapio.Follower(done.parent, keep_raw=True)
fol.poll()
check("live: no tick dropped", fol.asm.partials == 0 and not fol.take_errors())

check.done()
