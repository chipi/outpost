"""The heartbeat (RFC-0042's amendment of 2026-12-22, A2): a new run-record kind `alive` (a small JSON message on `/miniview/alive`) that a writer idle
for HEARTBEAT_S writes, so a run whose PID the reader of the file cannot believe (another container) is not read as stopped when its streams go quiet.
The kind is additive (ADR-0034 decision 3): wire.KINDS, validate.CHECKS and Store.apply learn it.
Run: cd libs/runfile && uv run python tests/test_heartbeat.py"""

import atexit
import json
import os
import shutil
import tempfile
import time
from pathlib import Path
from unittest import mock

from helpers import Checks
from runfile import catalog, keys, mcapio, validate, wire
from runfile.catalog import Catalog, Loaded
from runfile.store import RunData

check = Checks("HEARTBEAT")
tmp = Path(tempfile.mkdtemp(prefix="heartbeat-"))
atexit.register(shutil.rmtree, tmp, True)
T0 = 1_800_000_000 * 10**9

check("the heartbeat is at most half the stopped window", mcapio.HEARTBEAT_S <= catalog.STOPPED_AFTER_S / 2, (mcapio.HEARTBEAT_S, catalog.STOPPED_AFTER_S))
check("alive is a kind", "alive" in wire.KINDS)
check("alive validates", validate.check(1.0, "alive", {}, 0.0) is None, validate.check(1.0, "alive", {}, 0.0))
check("alive needs an object", validate.check(1.0, "alive", [], 0.0) is not None)
check("alive does not change the run", (lambda d: (d.apply(1.0, "alive", {}), d.run)[1])(RunData()) == RunData().run)


def recorder(name: str) -> mcapio.Recorder:
    key = keys.make_key("stand", "bench", name)
    return mcapio.Recorder(keys.run_dir(tmp, key), mcapio.new_run(key, {"name": "stand"}, "bench", "explore", T0, "given", None, None))


def records(path: Path) -> list:
    return [(k, t) for t, k, _ in mcapio.Follower(path).poll()]


rec = recorder("a")
size0 = (rec.dir / mcapio.LIVE).stat().st_size
check("alive writes nothing when something was written lately", rec.alive(1.0) is False and (rec.dir / mcapio.LIVE).stat().st_size == size0)
check("alive writes one when nothing was for HEARTBEAT_S", rec.alive(2.0, now=time.monotonic() + mcapio.HEARTBEAT_S) is True)
check("the file grew", (rec.dir / mcapio.LIVE).stat().st_size > size0)
check("it is an alive record", ("alive", 2.0) in records(rec.dir), records(rec.dir))
check("and the heartbeat resets the idle time", rec.alive(3.0) is False)
rec.begin_tick(4.0, [0, 0, 0])
check("no heartbeat inside a tick", rec.alive(4.0, now=time.monotonic() + 10 * mcapio.HEARTBEAT_S) is False)
rec.end_tick()
a_dir = rec.dir
rec.close()

# Liveness by growth: a lock the reader cannot believe (another PID namespace), a file idle past the window.
cat = Catalog(tmp, tmp / "index.sqlite")      # its own index: CI has no installation file to find one in


def foreign_run(name: str) -> mcapio.Recorder:
    r = recorder(name)
    info = json.loads((r.dir / mcapio.LOCK).read_text())
    (r.dir / mcapio.LOCK).write_text(json.dumps({**info, "pid_ns": info["pid_ns"] + 1}))
    check(f"{name}: its writer is not believed here", not mcapio.writer_alive(r.dir) and mcapio.lock_is_foreign(r.dir))
    return r


def status_at_idle(r: mcapio.Recorder, idle: float) -> str:
    live = r.dir / mcapio.LIVE
    ld = Loaded(f"stand/bench/{r.dir.name}", r.dir)
    ld.poll()
    with mock.patch.object(catalog.time, "time", return_value=live.stat().st_mtime + idle):
        return cat.status(ld)


quiet = foreign_run("quiet")
check("idle past the window with no heartbeat: stopped", status_at_idle(quiet, catalog.STOPPED_AFTER_S + 1) == "stopped")
check("idle inside the window: live", status_at_idle(foreign_run("short"), catalog.STOPPED_AFTER_S - 1) == "live")

beating = foreign_run("beating")
old = time.time() - 2 * catalog.STOPPED_AFTER_S
os.utime(beating.dir / mcapio.LIVE, (old, old))
beating.alive(1.0, now=time.monotonic() + mcapio.HEARTBEAT_S)           # the heartbeat is the growth
live = beating.dir / mcapio.LIVE
ld = Loaded("stand/bench/beating", beating.dir)
ld.poll()
check("a heartbeat moved the file's mtime", live.stat().st_mtime > old + catalog.STOPPED_AFTER_S)
check("with the heartbeat the run stays live", cat.status(ld) == "live")
check("and the page counts no reject", ld.data.run["rejects"] == 0, ld.data.run["rejects"])
beating.close()
quiet.close()

# A file that holds alive records compacts to a run that reads the same.
kinds = {k for _, k, _ in mcapio.read(a_dir)}
check("a run with a heartbeat compacts and reads back", (a_dir / mcapio.FINAL).exists() and "alive" in kinds, sorted(kinds))
check.done()
