"""A stalled disk under the recorder's write must not stall the command path (load-flake investigation, OPEN-ITEMS "Load flakes": a disk
stall of up to 4.75 s, the gate's thread in D state, delayed the command log, `status` and so a STOP, because the recorder wrote its CSV and its
run while holding the lock they take). In process, against the simulated brick (FakeRobot): the CSV's write is made to block on an Event, and
while it is blocked a drive, the command log, the lease's takeover, STOP and `status` must answer within a second; released, the rows and the
events reach the run in the order they were made. Never opens a real brick.
Run: make test-gate (or python robots/nxt-shooterbot/tests/test_recorder_stall.py)."""

import json
import shutil
import sys
import tempfile
import threading
import os
from pathlib import Path

from runfile import keys, mcapio
from outpost_brick import recorder as recorder_mod
from outpost_brick.config import Config
from outpost_brick.robot import FakeRobot
from outpost_brick.web import Controller

failures = []
PROMPT_S = 1.0


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:240]}]" if detail else ""))
    if not cond:
        failures.append(name)


class StallingFile:
    """The recorder's CSV file, whose write and flush block on `release` once armed: a disk that has stopped answering."""

    def __init__(self, real, armed, entered, release):
        self._real, self._armed, self._entered, self._release = real, armed, entered, release

    def _stall(self):
        if self._armed.is_set():
            self._entered.set()
            self._release.wait(8)

    def write(self, data):
        self._stall()
        return self._real.write(data)

    def flush(self):
        self._stall()
        return self._real.flush()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        return self._real.close()


def within(seconds, fn):
    """(True, result) if fn() returned within `seconds` with the stall still on; (False, None) if it was still waiting."""
    box = []
    def run():
        try:
            box.append(fn())
        except Exception as exc:
            box.append(exc)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    return (not t.is_alive() and not isinstance(box[0], Exception), box[0] if box else None)


tmp = Path(tempfile.mkdtemp(prefix="nxt-rec-stall-", dir=os.environ.get("TMPDIR")))
armed, entered, release = threading.Event(), threading.Event(), threading.Event()
real_open = open


def stalling_open(path, *a, **kw):
    f = real_open(path, *a, **kw)
    return StallingFile(f, armed, entered, release) if str(path).endswith(".csv") else f


recorder_mod.open = stalling_open
try:
    cfg = Config(drive_mode="direct", sample_hz=10.0)
    ctl = Controller(cfg, fake=True, config_path=tmp / "config.json", miniview_data=tmp / "mv", takeover_names=("rival",))
    ctl.events_path = tmp / "events.jsonl"
    ctl.recorder.runs_dir = tmp / "runs"
    ctl.robot = FakeRobot(cfg)
    rec = ctl.recorder
    rec.start()
    key = rec.recording["run"]
    ctl.event("before the stall")
    armed.set()
    sampler = threading.Thread(target=rec.sample_once, daemon=True)
    sampler.start()
    check("the sampler's write reached the disk and is blocked there", entered.wait(5))

    ok, _ = within(PROMPT_S, lambda: ctl.event("note during the stall"))
    check("the command log answers while the recorder's write is blocked", ok)
    ok, _ = within(PROMPT_S, lambda: ctl.drive(30, 30))
    check("a drive answers while the recorder's write is blocked", ok)
    ok, st = within(PROMPT_S, ctl.status)
    check("status answers while the recorder's write is blocked", ok and st["connected"] is True, st)
    ok, _ = within(PROMPT_S, lambda: (ctl.lock.acquire("page"), ctl.lock.takeover("rival")))
    check("a takeover (its stop and its log lines) answers while the recorder's write is blocked", ok)
    ok, _ = within(PROMPT_S, lambda: (ctl.stop("page"), ctl.event("stop", ok=True, client="page")))
    check("STOP (the lease ended, the tracks stopped, the line logged) answers while the recorder's write is blocked", ok)
    ok, _ = within(PROMPT_S, lambda: rec.since(0))
    check("the sample feed answers while the recorder's write is blocked", ok)

    release.set()
    sampler.join(10)
    done = rec.stop()
    check("released, the recording finishes with its row", done is not None and done["rows"] == 1, done)
    lines = (tmp / "runs" / done["name"]).read_text().splitlines()
    check("the CSV holds the header and the one row", len(lines) == 2, lines)
    records = mcapio.read(keys.run_dir(tmp / "mv", key), keep_raw=True)
    texts = [p["kind"] for _, k, p in records if k == "event"]
    check("every command-log line made during the stall is in the run, in the order it was made",
          texts[:2] == ["before the stall", "note during the stall"] and "drive" in texts and "stop" in texts
          and texts.index("drive") < texts.index("stop"), texts)
    got = {k for _, k, _ in records}
    check("the run holds the sample (its signals) beside the events", "signals" in got or "tick" in got, got)
finally:
    release.set()
    del recorder_mod.open
    shutil.rmtree(tmp, ignore_errors=True)


# The command log's own file (runs/events.jsonl) blocked, the recorder's not: the same paths answer, and the file gets every line, in order.
class StallingPath:
    """The command log's path: appending to it opens a file whose write blocks once armed."""

    def __init__(self, path, armed, entered, release):
        self._path, self._armed, self._entered, self._release = path, armed, entered, release
        self.parent = path.parent

    def open(self, mode="r"):
        return StallingFile(real_open(self._path, mode), self._armed, self._entered, self._release)

    def exists(self):
        return self._path.exists()

    def read_bytes(self):
        return self._path.read_bytes()


tmp2 = Path(tempfile.mkdtemp(prefix="nxt-ev-stall-", dir=os.environ.get("TMPDIR")))
armed2, entered2, release2 = threading.Event(), threading.Event(), threading.Event()
try:
    cfg = Config(drive_mode="direct", sample_hz=10.0)
    ctl = Controller(cfg, fake=True, config_path=tmp2 / "config.json", miniview_data=tmp2 / "mv", takeover_names=("rival",))
    ctl.events_path = StallingPath(tmp2 / "events.jsonl", armed2, entered2, release2)
    ctl.robot = FakeRobot(cfg)
    armed2.set()
    first = threading.Thread(target=lambda: ctl.event("first, blocked on the disk"), daemon=True)
    first.start()
    check("the command log's write reached the disk and is blocked there", entered2.wait(5))
    ok, _ = within(PROMPT_S, lambda: ctl.event("note during the stall"))
    check("events.jsonl blocked: the command log answers", ok)
    ok, _ = within(PROMPT_S, lambda: ctl.drive(30, 30))
    check("events.jsonl blocked: a drive answers", ok)
    ok, st = within(PROMPT_S, ctl.status)
    check("events.jsonl blocked: status answers", ok and st["connected"] is True)
    ok, _ = within(PROMPT_S, lambda: (ctl.lock.acquire("page"), ctl.lock.takeover("rival")))
    check("events.jsonl blocked: a takeover answers", ok)
    ok, _ = within(PROMPT_S, lambda: (ctl.stop("page"), ctl.event("stop", ok=True, client="page")))
    check("events.jsonl blocked: STOP answers", ok)
    release2.set()
    first.join(10)
    getattr(ctl, "flush_events", lambda: None)()
    lines = [json.loads(line) for line in (tmp2 / "events.jsonl").read_text().splitlines()]
    kinds, seqs = [e["kind"] for e in lines], [e["seq"] for e in lines]
    check("released, events.jsonl holds every line made, in the order they were made",
          kinds[:2] == ["first, blocked on the disk", "note during the stall"] and "drive" in kinds and "stop" in kinds
          and seqs == sorted(seqs) and len(seqs) == len(set(seqs)), kinds)
finally:
    release2.set()
    shutil.rmtree(tmp2, ignore_errors=True)

print("test_recorder_stall", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
