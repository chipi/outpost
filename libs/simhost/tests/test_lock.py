"""The machine's simulator lock in the library (ADR-0040 decision 11): two holders serialise (in two processes and in two threads), a job already under
`scripts/sim-lock` (ROBOTICS_LAB_SIM_LOCK_HELD) does not wait for itself, a hold is reentrant, a wait that runs out raises an error naming the holder,
and `scripts/sim-lock` and the library take the same file. No simulator. Run: cd libs/simhost && uv run python tests/test_lock.py"""

import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from outpost_host import lock

REPO = Path(__file__).resolve().parents[3]
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="lock-"))
atexit.register(shutil.rmtree, tmp, True)
LOCK = str(tmp / "sim.lock")
os.environ[lock.ENV] = LOCK
os.environ.pop(lock.HELD, None)

# a second process that takes the lock, says so, holds it for HOLD seconds
HOLD = 1.5
child = tmp / "holder.py"
child.write_text(f"""import sys, time
from outpost_host import lock
with lock.held(command="the other process"):
    print("holding", flush=True)
    time.sleep({HOLD})
""")


def spawn(env=None):
    return subprocess.Popen([sys.executable, str(child)], stdout=subprocess.PIPE, text=True, env=env or os.environ.copy())


check("the lock is the file scripts/sim-lock names", subprocess.run([str(REPO / "scripts" / "sim-lock"), "--path"], capture_output=True, text=True,
                                                                    env=os.environ).stdout.strip() == LOCK == lock.path())
check("a free lock reports not held", lock.status() == {"held": False, "holder": ""}, lock.status())

p = spawn()
p.stdout.readline()
st = lock.status()
check("another process's hold is seen: held, with its pid and command", st["held"] and f"pid {p.pid} the other process" in st["holder"], st)
t0 = time.monotonic()
with lock.held(timeout=10, say=lambda m: None):
    waited = time.monotonic() - t0
    mine = lock.status()
check("two holders serialise: this process waited for the other's hold to end", waited >= HOLD * 0.6, f"{waited:.2f} s")
check("and then wrote its own pid into the file", mine["held"] and f"pid {os.getpid()}" in mine["holder"], mine)
p.wait()
check("released: the lock is free and the holder text is cleared", lock.status() == {"held": False, "holder": ""} and lock.holder() == "", lock.status())

p = spawn()
p.stdout.readline()
t0 = time.monotonic()
told = []
try:
    with lock.held(timeout=0.4, say=told.append):
        err = ""
except lock.LockTimeout as e:
    err = str(e)
check("a wait that runs out raises LockTimeout naming the file and the holder", LOCK in err and f"pid {p.pid}" in err and "0.4" in err, err)
check("and said at the start that it waits, with the holder", told and "waiting" in told[0] and f"pid {p.pid}" in told[0], told)
p.wait()

with lock.held(command="outer"):
    with lock.held(command="inner"):
        inner = lock.status()
    outer = lock.status()
check("a hold is reentrant in one process (reset under the service's up does not wait for itself)", inner["held"] and outer["held"], (inner, outer))
check("leaving the inner hold keeps the outer's, leaving the outer frees it", lock.status()["held"] is False)

order = []


def worker(name, hold_s):
    with lock.held(timeout=10):
        order.append(f"{name} in")
        time.sleep(hold_s)
        order.append(f"{name} out")


a = threading.Thread(target=worker, args=("a", 0.5))
b = threading.Thread(target=worker, args=("b", 0.0))
a.start()
time.sleep(0.15)
b.start()
a.join()
b.join()
check("two threads of one process serialise", order == ["a in", "a out", "b in", "b out"], order)

env = os.environ.copy()
env[lock.HELD] = LOCK
with lock.held(command="outer sim-lock job"):
    q = spawn(env)
    t0 = time.monotonic()
    out = q.stdout.readline().strip()
    passed = time.monotonic() - t0
check("a job whose environment says the lock is already held (under scripts/sim-lock) does not wait for itself", out == "holding" and passed < HOLD, f"{passed:.2f} s")
q.wait()

with lock.held(command="library"):
    proc = subprocess.run([str(REPO / "scripts" / "sim-lock"), "--timeout", "0.5", "--", sys.executable, "-c", "pass"], capture_output=True, text=True,
                          env={k: v for k, v in os.environ.items() if k != lock.HELD})
check("scripts/sim-lock and the library are one lock: sim-lock waits while this process holds, then exits 75 on its timeout, naming the library's hold", proc.returncode == 75 and f"pid {os.getpid()}" in proc.stderr, (proc.returncode, proc.stderr[-200:]))

sim = subprocess.Popen([str(REPO / "scripts" / "sim-lock"), "--", sys.executable, "-c", "import time; time.sleep(1.5)"], env={k: v for k, v in os.environ.items() if k != lock.HELD})
time.sleep(0.4)
check("a `scripts/sim-lock` job's hold is seen by the library", lock.status()["held"])
try:
    with lock.held(timeout=0.3, say=lambda m: None):
        err = ""
except lock.LockTimeout as e:
    err = str(e)
check("and the library waits for it (times out with its pid)", f"pid {sim.pid}" in err, err)
sim.wait()

print()
print("FAIL: " + ", ".join(failures) if failures else "all passed")
raise SystemExit(1 if failures else 0)
