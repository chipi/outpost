"""The viewer messages are additive (ADR-0034 decision 3, ADR-0042 decision 8; VIEWER-PLATFORM-PLAN step 1): a run written
before them reads, and is written, exactly as it was. The golden file holds digests taken on the code before the change
(`--write` makes it, and was run only there): for the runs already in the repository, the file's schemas, channels and
messages as MCAP holds them and the records the reader decodes (with and without keep_raw); for runs this test writes
(every record kind a run had before the viewer messages), the same, so the writer's bytes are held as well.
Run: cd libs/runfile && uv run python tests/test_old_runs_identical.py"""

import atexit
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

from mcap.records import Channel, Message, Schema
from mcap.stream_reader import StreamReader

from helpers import Checks
from runfile import keys, mcapio
from runfile.adapters.duck import DuckLog
from runfile.store import build

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "fixtures" / "old-runs.golden.json"
FIXTURES = HERE.parents[2] / "apps" / "observatory" / "tests" / "fixtures"
T0 = 1_700_000_000 * 10**9

check = Checks("OLD RUNS IDENTICAL")
tmp = Path(tempfile.mkdtemp(prefix="old-runs-"))
atexit.register(shutil.rmtree, tmp, True)


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def file_digest(mcap: Path) -> dict:
    """Every schema, channel and message of the file in file order, ids included, as one digest."""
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


def records_digest(run_dir: Path, keep_raw: bool) -> dict:
    recs = mcapio.read(run_dir, keep_raw=keep_raw)
    return {"sha256": sha(json.dumps(recs, sort_keys=True).encode()), "records": len(recs)}


def run_digest(mcap: Path) -> dict:
    d = mcap.parent
    out = {"file": file_digest(mcap), "records": records_digest(d, False), "records_keep_raw": records_digest(d, True)}
    built = build(mcapio.read(d))
    out["built"] = sha(json.dumps({k: v for k, v in built.run.items()}, sort_keys=True, default=repr).encode())
    return out


def explore9() -> Path:
    log_dir = FIXTURES / "explore9"
    log = DuckLog(log_dir, "apartment")
    key = keys.make_key("duck", "apartment", "explore9")
    run = mcapio.new_run(key, dict(log.robot, name="duck"), "apartment", log.kind, T0, "given",
                         {"name": "ticks.jsonl", "sha256": sha((log_dir / "ticks.jsonl").read_bytes())},
                         "00000000-0000-4000-8000-000000000009")
    rec = mcapio.Recorder(keys.run_dir(tmp / "explore9", key), run)
    for r in log.header:
        rec.add(*r)
    for r in log.feed((log_dir / "ticks.jsonl").read_text()):
        rec.add(*r)
    for t, kind, p in log.finish():
        rec.add(t, kind, p)
    return rec.close()


def synthetic() -> Path:
    """One run of every record kind a run had before the viewer messages, with a signal set, a raw depth frame and a range frame."""
    key = keys.make_key("rover", "lab", "all-kinds")
    run = mcapio.new_run(key, {"name": "rover", "radius": 0.1, "height": 0.2}, "lab", "goal-run", T0, "given", None,
                         "00000000-0000-4000-8000-000000000001",
                         signals=[{"name": "power", "kind": "number", "unit": "W"}, {"name": "program", "kind": "text"}],
                         goal_run={"id": 7, "name": "go to the door"})
    derived = {"points": [[0.5, 0.0, 0.0, "o"], [0.6, 0.1, 0.0, "f"]], "drop_points": [[0.4, 0.0, 0.05]], "block_m": 0.5}
    records = [
        (0.0, "epoch", {"map_to_world": [0.1, 0.2, 0.3]}),
        (0.0, "world", {"grid": {"res": 0.05, "origin": [-1.0, -1.0], "w": 3, "h": 2, "cells": "..#.#."},
                        "obstacles": [[0.5, 0.5]], "drops": [], "raw": {"a": 1}}),
        (0.1, "tick", {"belief": [0.0, 0.0, 0.0], "truth": [1.0, 0.0, 0.1], "truth_3d": {"z": 0.1, "quat": [1.0, 0.0, 0.0, 0.0]},
                       "cmd": [0.3, 0.0], "tilt": [1.0, -1.0], "depth": [[0.4, 0.0, 0.0, "o"], [0.5, 0.1, 0.0, "f"]], "t_src": 0.1,
                       "raw": {"wall_ns": 5, "n": float("inf")}}),
        (0.15, "signals", {"values": {"power": 3.5, "program": "go"}, "t_src": 0.15, "raw": {}}),
        (0.2, "depth_frame", {"rows": 2, "cols": 2, "distance_mm": [100, 200, -5, 400], "status": [5, 5, 9, 0], "frame_t_ns": 7,
                              "seq": 1, "state_t_ns": 8, "pair_dt_ms": 1.0, "t_src": 0.2, "pose": [0.0, 0.0, 0.0],
                              "state": {"quat": [1.0, 0.0, 0.0, 0.0], "odom_z": 0.1, "tof": {"pos": [0.1, 0.0, 0.1], "quat": [1.0, 0.0, 0.0, 0.0]}},
                              "derived": derived, "capture": {"ns": 6, "placed": True, "states": [{"t_ns": 6, "odom": [0.0, 0.0, 0.0]}]}}),
        (0.25, "range_frame", {"range_m": 0.42, "frame_t_ns": 9, "seq": 2, "t_src": 0.25, "pose": [0.0, 0.0, 0.0], "derived": derived}),
        (0.3, "plan", {"path": [[0.0, 0.0], [1.0, 1.0]], "t_src": 0.3, "raw": {}}),
        (0.35, "event", {"kind": "plan", "text": "planned", "notable": True, "t_src": 0.35, "raw": {"x": 1}}),
        (0.36, "event", {"kind": "room", "text": "in a room", "notable": True, "t_src": 0.36, "raw": {}, "room": "hall", "votes": {"hall": 3}}),
        (0.37, "event", {"kind": "anomaly", "text": "an anomaly", "notable": True, "t_src": 0.37, "raw": {"anomaly": "stuck"}}),
        (0.4, "objects", {"objects": [{"id": "o1", "kind": "box", "x": 1.0, "y": 2.0, "confirmed": True,
                                       "parts": [[1.0, 2.0, 0.1, 0.1, 0.0, 0.0, 0.2]]}], "changes": [["added", "o1"]], "t_src": 0.4, "raw": {}}),
        (0.45, "sighting", {"pose": [0.0, 0.0, 0.0], "hfov_deg": 60.0, "range_m": 3.0,
                            "seen": [{"kind": "box", "x": 1.0, "y": 0.1, "confidence": 0.9}], "t_src": 0.45, "raw": {}}),
        (0.5, "segment", {"index": 0, "goal": [1.0, 1.0], "outcome": "reached", "origin_src": 0.0, "t_start": 0.0, "t_end": 0.5}),
        (0.5, "end", {"verdict": "reached"}),
    ]
    return mcapio.write(keys.run_dir(tmp / "synthetic", key), run, records)


def cases() -> dict:
    out = {}
    for rel in sorted((FIXTURES / "realruns" / "data" / "runs").rglob("run.mcap")):
        out["realruns/" + "/".join(rel.relative_to(FIXTURES / "realruns" / "data" / "runs").parts[:-1])] = rel
    out["nxt/run-20261114-145402"] = FIXTURES / "nxt" / "runs" / "run-20261114-145402.mcap"
    out["explore9 (imported here)"] = explore9()
    out["synthetic, every old kind (written here)"] = synthetic()
    return out


def digest_of(name: str, path: Path) -> dict:
    if name.startswith("nxt/"):
        d = tmp / "nxt"
        d.mkdir(exist_ok=True)
        shutil.copyfile(path, d / "run.mcap")      # the reader takes a run folder
        path = d / "run.mcap"
    return run_digest(path)


if __name__ == "__main__":
    found = {name: digest_of(name, path) for name, path in cases().items()}
    if "--write" in sys.argv:
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(json.dumps(found, indent=1, sort_keys=True) + "\n")
        print("wrote", GOLDEN, "with", len(found), "runs")
        sys.exit(0)
    golden = json.loads(GOLDEN.read_text())
    check("the golden file and this test name the same runs", sorted(golden) == sorted(found), (sorted(golden), sorted(found)))
    for name, d in found.items():
        g = golden.get(name, {})
        check(f"{name}: the file's schemas, channels and messages are those of the code before the viewer messages", d["file"] == g.get("file"),
              "" if d["file"] == g.get("file") else (d["file"], g.get("file")))
        check(f"{name}: the records read back (the pages' view) are identical", d["records"] == g.get("records"), "" if d["records"] == g.get("records") else (d["records"], g.get("records")))
        check(f"{name}: the records read back with keep_raw are identical", d["records_keep_raw"] == g.get("records_keep_raw"))
        check(f"{name}: the built run's summary is identical", d["built"] == g.get("built"))
    check("the runs are the five kinds of source: the trimmed duck runs, the NXT run, explore9 and the synthetic run",
          all(any(n in name for name in golden) for n in ("realruns", "nxt", "explore9", "synthetic")))
    with open(tmp / "synthetic" / "runs" / "rover" / "lab" / "all-kinds" / "run.mcap", "rb") as fh:
        has = {r.topic for r in StreamReader(fh, skip_magic=False).records if isinstance(r, Channel)}
    check("the synthetic run has the three depth channels, the signals channel and the others the old kinds write",
          {"/depth", "/depth/raw", "/depth/status", "/rover/signals", "/miniview/depth_frame", "/miniview/range_frame", "/map", "/tf"} <= has, sorted(has))
    check.done()
