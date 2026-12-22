"""writer.lock's host identity (RFC-0042's amendment, A3): the lock holds `boot_id` and `pid_ns` beside `host`, and a PID is believed only when
host, boot_id and pid_ns all match the reader's. A lock without the two fields keeps the old rule (host only); a reader without /proc does not
believe a lock that has them.
Run: cd libs/runfile && uv run python tests/test_writer_lock.py"""

import json
import os
import shutil
import socket
import tempfile
from pathlib import Path
from unittest import mock

from helpers import Checks
from runfile import mcapio

check = Checks("WRITER LOCK")
tmp = Path(tempfile.mkdtemp(prefix="writer-lock-"))
HOST = socket.gethostname()
ME = mcapio.host_identity()


def lock(**kw) -> Path:
    d = Path(tempfile.mkdtemp(dir=tmp))
    (d / mcapio.LOCK).write_text(json.dumps({"pid": os.getpid(), "host": HOST, "started_at_ns": 1, **kw}))
    return d


check("this machine has an identity", ME is not None and set(ME) == {"boot_id", "pid_ns"}, ME)
check("the identity is stable", mcapio.host_identity() == ME)
check("an old lock (host only) is alive for a live PID", mcapio.writer_alive(lock()))
check("an old lock is not foreign", not mcapio.lock_is_foreign(lock()))
check("a lock with this identity is alive", mcapio.writer_alive(lock(**ME)))
check("a lock with this identity is not foreign", not mcapio.lock_is_foreign(lock(**ME)))
other_ns = lock(boot_id=ME["boot_id"], pid_ns=ME["pid_ns"] + 1)
check("another pid_ns with the test's own PID is not alive", not mcapio.writer_alive(other_ns))
check("another pid_ns is foreign", mcapio.lock_is_foreign(other_ns))
check("another boot_id is not alive", not mcapio.writer_alive(lock(boot_id="not-this-boot", pid_ns=ME["pid_ns"])))
check("another host is not alive", not mcapio.writer_alive(lock(host="elsewhere", **ME)))
with mock.patch.object(mcapio, "host_identity", return_value=None):
    check("without /proc a lock that has the fields is not believed", not mcapio.writer_alive(lock(**ME)))
    check("without /proc an old lock keeps the old rule", mcapio.writer_alive(lock()))

d = Path(tempfile.mkdtemp(dir=tmp))
d2 = d / "bot" / "scene" / "run1"
rec = mcapio.Recorder(d2, {"key": "bot/scene/run1", "started_at_ns": 1_800_000_000 * 10**9, "scene": "scene", "kind": "bench", "robot": {"name": "bot"}})
written = json.loads((d2 / mcapio.LOCK).read_text())
check("a new lock holds boot_id and pid_ns", written.get("boot_id") == ME["boot_id"] and written.get("pid_ns") == ME["pid_ns"], written)
check("a new lock's writer is alive", mcapio.writer_alive(d2))
rec.close()

shutil.rmtree(tmp, True)
check.done()
