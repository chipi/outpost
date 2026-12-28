"""The stepped clock (RFC-0062 step 2): several threads, one clock, one trace, whatever the machine does to any of them.
Run: cd libs/runfile && uv run --frozen python tests/test_stepped_clock.py"""

import queue
import random
import sys
import threading
import time

from runfile.steppedclock import Stalled, SteppedClock

failures = []


def check(name, ok, got=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  [{got}]"))
    if not ok:
        failures.append(name)


def play(stall=None, jitter=0, seconds=3.0):
    """A small copy of the lab's programs: a sampler whose messages a reader deals with, a controller that acts on the newest one, a watchdog. `stall`: the program held up for 0.4 s
    of real time once; `jitter`: a seed for a random real delay at every step."""
    clock, box, trace, stop = SteppedClock(limit_s=10), queue.Queue(), [], threading.Event()
    seen, chance = {"n": None, "at": None}, random.Random(jitter)

    def machine(who, k):
        if who == stall and k == 7:
            time.sleep(0.4)
        if jitter:
            time.sleep(chance.random() * 0.003)

    def sampler():
        k = 0
        while not clock.wait(stop, 0.05):
            machine("sampler", k)
            clock.hold()
            box.put(k)
            k += 1

    def reader():
        k = 0
        while (n := box.get()) is not None:
            machine("reader", k)
            seen.update(n=n, at=clock.monotonic())
            trace.append(("read", n, round(clock.monotonic(), 6)))
            clock.release()
            k += 1

    def controller():
        for k in range(int(seconds / 0.1)):
            machine("controller", k)
            trace.append(("act", seen["n"], round(clock.monotonic(), 6)))
            clock.sleep(0.1)
        stop.set()

    def watchdog():
        k = 0
        while not clock.wait(stop, 0.13):
            machine("watchdog", k)
            trace.append(("age", round(clock.monotonic() - (seen["at"] or 0), 6), round(clock.monotonic(), 6)))
            k += 1

    def member(name, run):
        clock.join(name)
        try:
            run()
        finally:
            clock.leave()

    r = threading.Thread(target=reader)
    r.start()
    members = {"sampler": sampler, "controller": controller, "watchdog": watchdog}
    for name in members:
        clock.expect(name)
    threads = [threading.Thread(target=member, args=m) for m in members.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    box.put(None)
    r.join(5)
    return trace


began = time.monotonic()
first = play()
took = time.monotonic() - began
check("three programs and a reader run three seconds of the clock", len([t for t in first if t[0] == "act"]) == 30 and len([t for t in first if t[0] == "read"]) >= 58, len(first))
check("... and take less than that in real time", took < 3.0, took)
check("the same run again gives the same trace", all(play() == first for _ in range(5)))
for who in ("sampler", "reader", "controller", "watchdog"):
    check(f"... also with the {who} held up by the machine", play(stall=who) == first)
check("... and with every step of each delayed at random", all(play(jitter=s, seconds=3.0) == first for s in (1, 2, 3)))

clock = SteppedClock(limit_s=0.3)
try:
    clock.sleep(1)
    check("a thread nobody counted is refused, not let through", False)
except RuntimeError as exc:
    check("a thread nobody counted is refused, not let through", "not counted" in str(exc), exc)

clock.expect("waits")
clock.expect("stuck")
over, said = threading.Event(), []


def stuck():
    clock.join("stuck")
    over.wait(10)
    clock.leave()


def waits():
    clock.join("waits")
    try:
        clock.sleep(1)
    except Stalled as exc:
        said.append(str(exc))


pair = [threading.Thread(target=f) for f in (stuck, waits)]
for t in pair:
    t.start()
pair[1].join(5)
over.set()
pair[0].join(5)
check("a program that never waits again ends the run, by name", len(said) == 1 and "running: stuck" in said[0], said)

print("test_stepped_clock " + ("FAIL " + ", ".join(failures) if failures else "PASS"))
sys.exit(1 if failures else 0)
