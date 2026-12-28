"""The stepped clock (RFC-0062 step 2): several threads, one clock, one trace, whatever the machine does to any of them.
Run: cd libs/runfile && uv run --frozen python tests/test_stepped_clock.py"""

import queue
import random
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from runfile import steppedclock
from runfile.steppedclock import Remote, Stalled, SteppedClock

if len(sys.argv) > 1:                     # one of the programs of `across`, below: PROGRAM SOCKET LOG PERIOD STALL
    who, sock, log, period, stall = sys.argv[1:]
    clock = Remote(sock)

    def program():
        for k in range(40):
            if k == 9 and stall == who:
                time.sleep(1.0)
            with open(log, "a") as f:
                f.write(f"{who} {k} {clock.monotonic():.6f}\n")
            clock.sleep(float(period))

    clock.join(who)
    program()
    clock.leave()
    sys.exit(0)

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
    try:
        clock.join("waits")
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



# ---- idle between runs, and a turn lent to the program that is asked ---------------------------------------------------------------------------------------
def goals(pause: float):
    """A sampler that never stops, and a driver that comes twice, `pause` of real time after the other; it asks a server for something that waits 0.3 s of the clock."""
    clock, stop, log = SteppedClock(limit_s=1.0, idle_after_s=0.5), threading.Event(), []

    def sampler():
        while not clock.wait(stop, 0.07):
            log.append(round(clock.monotonic(), 6))

    def asked(out):
        with steppedclock.counted(clock, "server"):
            clock.sleep(0.3)
            out.append(round(clock.monotonic(), 6))

    def drive(n):
        clock.join(f"driver-{n}", drives=True)
        out, began = [], round(clock.monotonic(), 6)
        with steppedclock.lent(clock, "server"):
            t = threading.Thread(target=asked, args=(out,))
            t.start()
            t.join()
            time.sleep(0.05)
        log.append(("driver", n, began, out[0], round(clock.monotonic(), 6)))
        clock.sleep(0.2)
        clock.leave()

    s = steppedclock.thread(clock, "sampler", sampler)
    s.start()
    for n in (1, 2):
        time.sleep(pause)
        clock.expect(f"driver-{n}")
        d = threading.Thread(target=drive, args=(n,))
        d.start()
        d.join(20)
    time.sleep(0.1)
    return log


quick, slow = goals(0.1), goals(1.6)
asks = [x for x in quick if isinstance(x, tuple)]
check("a turn is lent: the asked program waits on the clock while the asker stands, and the asker goes on at the moment it left", [round(x[3] - x[2], 6) for x in asks] == [0.3, 0.3]
      and all(x[4] == x[3] for x in asks), asks)
check("between runs the clock stands: a run that comes later in real time, past the clock's own limit too, starts at the same moment", quick == slow and max(x for x in quick if isinstance(x, float)) < 1001.6, (quick[-6:], slow[-6:]))

early = goals(0.0)
check("a run that comes before the clock's own first seconds are over starts when they are, as a late one does", early == slow, (early[:12], slow[:12]))

# ---- the programs of one run in processes of their own ----------------------------------------------------------------------------------------------------
def across(stall="nobody"):
    with tempfile.TemporaryDirectory(prefix="clk-") as d:
        clock, log = SteppedClock(limit_s=20), Path(d) / "log"
        server = steppedclock.serve(Path(d) / "c.sock", clock)
        for who in ("one", "two", "three"):
            clock.expect(who)
        ps = [subprocess.Popen([sys.executable, __file__, who, str(Path(d) / "c.sock"), str(log), period, stall]) for who, period in (("one", "0.05"), ("two", "0.07"), ("three", "0.05"))]
        codes = [p.wait(60) for p in ps]
        server.shutdown()
        server.server_close()
        return codes, log.read_text().splitlines()


codes, lines = across()
at = [float(x.split()[2]) for x in lines]
check("three programs in processes of their own, one clock: every line in the order of its time", codes == [0, 0, 0] and len(lines) == 120 and at == sorted(at), (codes, len(lines)))
check("... the same again, and with each of them stopped for a second by the machine", all(across(who) == (codes, lines) for who in ("nobody", "one", "two", "three")))

clock = SteppedClock(limit_s=5)
clock.expect("waits")
clock.join("waits")
began = clock.monotonic()
clock.sleep(1e-14)
check("a wait too short to change the clock's number still moves it: a loop that waits for what is left of a period would ask for it for ever", clock.monotonic() > began, clock.monotonic() - began)
clock.leave()

with tempfile.TemporaryDirectory(prefix="clk-") as d:
    clock = SteppedClock(limit_s=5)
    server = steppedclock.serve(Path(d) / "c.sock", clock)
    clock.expect("stays")
    clock.join("stays")
    clock.expect("goes")
    p = subprocess.Popen([sys.executable, "-c", f"import sys\nfrom runfile.steppedclock import Remote\nc = Remote({str(Path(d) / 'c.sock')!r})\nc.join('goes')\nimport os\nos._exit(3)"])
    clock.sleep(1.0)
    p.wait(30)
    check("a program that dies leaves the clock with its connection, and the rest go on", clock.monotonic() == 1001.0, clock.monotonic())
    clock.leave()
    server.shutdown()
    server.server_close()

print("test_stepped_clock " + ("FAIL " + ", ".join(failures) if failures else "PASS"))
sys.exit(1 if failures else 0)
