"""The host service reaps the programs it starts: a program brought up and taken down through `start_daemon`/`stop_daemon` (what the drivers use), or one
that exited by itself, leaves no zombie child of this process. No simulator. Run: cd libs/simhost && uv run python tests/test_reap.py"""

import atexit
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from outpost_host import lock
from outpost_host.drivers import start_daemon, stop_daemon

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


def zombies() -> list:
    out, me = [], os.getpid()
    for p in Path("/proc").glob("[0-9]*/stat"):
        try:
            rest = p.read_text().rpartition(")")[2].split()
        except OSError:
            continue
        if rest[0] == "Z" and int(rest[1]) == me:
            out.append(int(p.parent.name))
    return out


tmp = Path(tempfile.mkdtemp(prefix="reap-"))
atexit.register(shutil.rmtree, tmp, True)
os.environ[lock.ENV] = str(tmp / "sim.lock")
os.environ.pop(lock.HELD, None)

start_daemon(["sleep", "60"], tmp / "a", "sleep")
start_daemon(["sleep", "60"], tmp / "b", "sleep")
stop_daemon(tmp / "a", "sleep", wait_s=5)
stop_daemon(tmp / "b", "sleep", wait_s=5)
check("two programs taken down leave no zombie child", zombies() == [], zombies())

quick = start_daemon(["sleep", "0.1"], tmp / "c", "sleep")
time.sleep(0.5)
check("a program that exited by itself is a zombie until the service next starts or stops one", quick.pid in zombies())
start_daemon(["sleep", "60"], tmp / "d", "sleep")
stop_daemon(tmp / "d", "sleep", wait_s=5)
check("the next start and stop reaped it", zombies() == [], zombies())

print("FAIL" if failures else "PASS", "test_reap")
sys.exit(1 if failures else 0)
