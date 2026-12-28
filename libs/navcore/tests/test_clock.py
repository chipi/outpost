"""The navigator's one source of time (RFC-0062 step 1): the wall clock unless another is installed, followed by every module at once, and no module with a time of its own.
Run: cd libs/navcore && uv run --frozen python tests/test_clock.py"""

import ast
import threading
import time
from pathlib import Path

from navcore import clock, explorer, guardrails, navigator, perception, seen, server
from support import check, finish

SRC = Path(clock.__file__).parent
MODULES = (explorer, guardrails, navigator, perception, seen, server)

a, b, c = time.monotonic(), clock.time.monotonic(), time.monotonic()
check("by default it is the wall clock", a <= b <= c and abs(clock.time.time_ns() - time.time_ns()) < 1e9 and abs(clock.time.time() - time.time()) < 1)
began = time.monotonic()
clock.time.sleep(0.05)
check("... and it sleeps in real time", time.monotonic() - began >= 0.05)
set_ = threading.Event()
set_.set()
began = time.monotonic()
check("a wait on an event ends at its time, unset, or at once when it is set", clock.wait(threading.Event(), 0.05) is False and time.monotonic() - began >= 0.05 and clock.wait(set_, 5) is True
      and time.monotonic() - began < 2)


check("a date has its form on it too: a run folder is named by it", clock.time.strftime("%Y") == time.strftime("%Y"))


class Stepped:
    now = 100.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def wait(self, event, seconds):
        self.now += seconds
        return event.is_set()


other = Stepped()
before = clock.use(other)
try:
    check("another clock is every module's at once, with none made again", all(m.time.monotonic() == 100.0 for m in MODULES if hasattr(m, "time")))
    check("... and a date still has its form", clock.time.strftime("%Y") == time.strftime("%Y"))
    navigator.time.sleep(2.0)
    clock.wait(threading.Event(), 3.0)
    check("... a sleep and a wait in one are seen in all, and take no real time", seen.time.monotonic() == server.time.monotonic() == 105.0)
finally:
    clock.use(before)
check("the wall clock is given back", before is time and clock.current() is time and abs(navigator.time.monotonic() - time.monotonic()) < 1)

own, waits = [], []
for f in sorted(SRC.rglob("*.py")):
    if f.name == "clock.py":
        continue
    for n in ast.walk(ast.parse(f.read_text())):
        if isinstance(n, ast.Import) and any(i.name == "time" for i in n.names) or isinstance(n, ast.ImportFrom) and n.module == "time":
            own.append(f"{f.name}:{n.lineno}")
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "wait":
            waits.append(f"{f.name}:{n.lineno}")
check("no module of the navigator imports the standard `time`", own == [], own)
check("... or waits on an event past the clock", waits == [], waits)
finish("test_clock")
