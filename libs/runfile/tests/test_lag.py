"""runfile.lag: a starved process says so, with its time and name (the load stalls, W7). A thread that holds the interpreter for a while (a busy loop that
never releases it, here a long C call: time.sleep in the holder releases it, so the holder spins) makes the watcher's sleep overrun; a quiet process says nothing.
Run: cd libs/runfile && uv run python tests/test_lag.py"""

import re
import sys
import threading
import time

from runfile import lag

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:200]}]" if detail else ""))
    if not cond:
        failures.append(name)


lines = []
lag.watch("probe", lag_s=0.1, say=lines.append)
time.sleep(0.5)
check("a quiet process says nothing", lines == [], lines)

stop = threading.Event()


def hold():
    while not stop.is_set():
        sum(range(10 ** 7))        # pure Python work: the interpreter lock is switched every 5 ms, but a many-threaded busy process starves a sleeper's wake-up


old = sys.getswitchinterval()
sys.setswitchinterval(0.5)        # a starved interpreter, forced: a thread that wants the lock waits up to this long for it
holders = [threading.Thread(target=hold, daemon=True) for _ in range(3)]
for t in holders:
    t.start()
time.sleep(2.0)
stop.set()
sys.setswitchinterval(old)
check("a process whose interpreter was held says it was not scheduled, with the time and its name",
      lines and re.match(r"\d\d:\d\d:\d\d\.\d{3} probe: not scheduled for \d+ ms \(a 50 ms sleep took \d+ ms\)", lines[0]), lines[:2])
print("lag", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
