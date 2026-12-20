"""No navigator outlives its referee (OPEN-ITEMS, "a navigator outlived its run"). The referee starts the navigator in a session of its own, and the host service stops the referee
with SIGTERM, a wait, then SIGKILL (`outpost_host.simulator.terminate`, which `stop_daemon` is): a referee whose `close()` is slower than that grace dies with its navigator running, and
nothing else was left to stop it. Here the real `NavRunner._start_navigator` starts a stand-in navigator that ignores SIGTERM, from a stand-in referee whose SIGTERM handler is slower than the
host's grace; the host's own stop is applied to the referee, and the navigator must be gone soon after. No simulator.
Run: cd libs/runner && uv run python tests/test_referee_orphan.py"""

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from outpost_host import simulator

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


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


tmp = Path(tempfile.mkdtemp(prefix="orphan-"))
NAV, REF = tmp / "stand-in-navigator.py", tmp / "referee-standin.py"
NAV.write_text('''import os, signal, sys, time
from pathlib import Path
signal.signal(signal.SIGTERM, signal.SIG_IGN)       # a navigator that does not end when it is asked to
try:
    from runfile.parentwatch import start_from_env  # the hook a navigator calls (navcore.server.serve does)
    start_from_env()
except ImportError:
    pass
Path(sys.argv[1]).write_text(str(os.getpid()))
time.sleep(300)
''')
REF.write_text('''import signal, sys, time
from pathlib import Path
from outpost_runner import navapi


class Referee(navapi.NavRunner):
    """The real start and stop of the navigator, nothing of a run."""

    def __init__(self, d, argv):
        self.log, self.sock, self.rpc, self.proc, self._argv = open(d / "navigator.log", "a"), d / "api.sock", None, None, argv

    def _command(self):
        return self._argv

    def _connect(self):
        pass

    def api(self, method, params=None):
        return {}


navapi.check_hello = lambda hello: hello
d = Path(sys.argv[1])
r = Referee(d, [sys.executable, sys.argv[2], str(d / "navigator.pid")])
r._start_navigator()
signal.signal(signal.SIGTERM, lambda *_: time.sleep(60))     # a close() slower than the host's grace
(d / "referee.pid").write_text(str(__import__("os").getpid()))
time.sleep(300)
''')
nav_pid = ref = None
try:
    ref = subprocess.Popen([sys.executable, str(REF), str(tmp), str(NAV)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
    check("the stand-in referee started the stand-in navigator", wait_for(lambda: (tmp / "navigator.pid").exists() and (tmp / "referee.pid").exists(), 20),
          ref.poll() if ref.poll() is not None else "")
    nav_pid = int((tmp / "navigator.pid").read_text())
    check("the navigator runs, in a session of its own", alive(nav_pid) and os.getsid(nav_pid) != os.getsid(ref.pid), nav_pid)
    done = simulator.terminate(tmp / "referee.pid", "referee-standin", grace_s=1.0)      # what `down` does to the referee: SIGTERM, a wait, SIGKILL
    check("the host stopped the referee (its SIGTERM handler outlasted the grace: it was SIGKILLed)", done and not alive(ref.pid), done)
    check("must fail: the navigator is gone soon after its referee was SIGKILLed, though it ignores SIGTERM", wait_for(lambda: not alive(nav_pid), 15), f"navigator {nav_pid} still running")
finally:
    if nav_pid and alive(nav_pid):
        os.kill(nav_pid, signal.SIGKILL)
    if ref is not None and ref.poll() is None:
        os.killpg(ref.pid, signal.SIGKILL)
    if ref is not None:
        ref.wait()
    shutil.rmtree(tmp, True)

print("REFEREE ORPHAN", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
