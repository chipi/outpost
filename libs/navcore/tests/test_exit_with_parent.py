"""A navigator told its parent's pid (OPEN-ITEMS, "a navigator outlived its run") ends when that parent dies, however it dies: the two servers every robot's navigator is built on,
`navcore.server.serve` (the referee's navigator API) and `navcore.payload.serve` (the runner's payload), start the watch, and a navigator that ignores SIGTERM is still ended (the
watch asks with SIGTERM, then exits itself). One that was not told (a navigator run by hand) is not watched. No simulator.
Run: cd libs/navcore && uv run python tests/test_exit_with_parent.py"""

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from support import check, finish

ENV = "OUTPOST_EXIT_WITH_PARENT"


def alive(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return False


def wait_for(fn, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(0.2)
    return fn()


tmp = Path(tempfile.mkdtemp(prefix="exit-parent-"))
CHILD, PARENT = tmp / "child.py", tmp / "parent.py"
CHILD.write_text('''import os, signal, sys, threading
from pathlib import Path
signal.signal(signal.SIGTERM, signal.SIG_IGN)      # a navigator that does not end when it is asked to
kind, d = sys.argv[1], Path(sys.argv[2])
(d / f"{kind}.pid").write_text(str(os.getpid()))
if kind == "server":
    from navcore import server

    class Nav:
        links, data = {"robot": "x"}, d
    server.serve(Nav(), str(d / "api.sock"))
else:
    from navcore import payload

    class P:
        stopped = threading.Event()
        def call(self, method, p):
            return {}
        def close(self):
            pass
    payload.serve(P(), d / "payload.sock")
''')
PARENT.write_text('''import os, subprocess, sys, time
from pathlib import Path
d, told = Path(sys.argv[1]), sys.argv[2] == "told"
for kind in ("server", "payload"):
    env = {**os.environ, **({"OUTPOST_EXIT_WITH_PARENT": str(os.getpid())} if told else {})}
    subprocess.Popen([sys.executable, str(d / "child.py"), kind, str(d)], env=env, start_new_session=True)
(d / "parent.pid").write_text(str(os.getpid()))
time.sleep(300)
''')


def run(told: bool) -> dict:
    d = tmp / ("told" if told else "alone")
    d.mkdir()
    shutil.copy(CHILD, d / "child.py")
    parent = subprocess.Popen([sys.executable, str(PARENT), str(d), "told" if told else "alone"], start_new_session=True)
    ok = wait_for(lambda: all((d / n).exists() for n in ("parent.pid", "server.pid", "payload.pid")), 20)
    pids = {n: int((d / f"{n}.pid").read_text()) for n in ("server", "payload") if (d / f"{n}.pid").exists()}
    time.sleep(1.5)       # past the watch's first looks
    up = ok and all(alive(p) for p in pids.values())
    parent.kill()
    parent.wait()
    gone = wait_for(lambda: not any(alive(p) for p in pids.values()), 15 if told else 4)
    left = [p for p in pids.values() if alive(p)]
    for p in left:
        os.kill(p, signal.SIGKILL)
    return {"up": up, "gone": gone, "pids": pids}


told, alone = run(True), run(False)
check("both servers are up while their parent lives", told["up"] and alone["up"], (told, alone))
check("must fail: told its parent's pid, the referee's server and the runner's payload both end when the parent is SIGKILLed, though they ignore SIGTERM", told["gone"], told)
check("a navigator not told is not watched: it outlives its parent (run by hand)", not alone["gone"], alone)
shutil.rmtree(tmp, True)
from support import failures  # noqa: E402

finish("EXIT WITH PARENT")
sys.exit(1 if failures else 0)
