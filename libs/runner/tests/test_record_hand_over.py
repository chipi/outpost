"""The runner's records from the truth sampler's thread (an alert, a touch, a broken rule) do not wait for the copy of the run: a copy that takes seconds left the truth without samples for as long,
and the run was void (ch25-s2 twice and ch30-s502 in the final round of 2026-12-29). Run: cd libs/runner && uv run python tests/test_record_hand_over.py"""

import sys
import threading
import time

from outpost_runner.remote import Remote

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


class Copy:
    """A run's copy whose pump takes as long as the test says."""

    def __init__(self):
        self.rec, self.last_t, self.written = object(), 5.0, []
        self.pumping, self.go_on = threading.Event(), threading.Event()

    def pump(self):
        self.pumping.set()
        self.go_on.wait(10)

    def run_time(self, sampler_t):
        return sampler_t + 100.0

    def add(self, t, kind, payload):
        self.written.append((t, payload["name"] if "name" in payload else payload))

    add_ahead = add


remote = Remote.__new__(Remote)
remote.copy = copy = Copy()
remote._lock, remote._early = threading.Lock(), []
alert = {"anomaly": "near_obstacle", "severity": "warning", "summary": "0.12 m from dense7", "values": {"truth_t": 1.0}}
touch = {"phase": "enter", "part": "foot", "obstacle": "dense7", "depth_m": 0.001}

remote.anomaly(1.0, alert)
check("a record is written at once while nothing is copied", len(copy.written) == 1 and copy.written[0][0] == 101.0, copy.written)

pump = threading.Thread(target=remote.pump, daemon=True)
pump.start()
copy.pumping.wait(5)
began = time.monotonic()
sampler = threading.Thread(target=lambda: (remote.anomaly(2.0, alert), remote.contact(3.0, touch), remote.record(at=4.0, event="invariant", rule="fell", why="fell")), daemon=True)
sampler.start()
sampler.join(2.0)
check("while a copy is under way an alert, a touch and a broken rule are handed over at once", not sampler.is_alive() and time.monotonic() - began < 0.5, round(time.monotonic() - began, 2))
check("... and are not written in the middle of it", len(copy.written) == 1, copy.written)
copy.go_on.set()
pump.join(5)
sampler.join(5)
check("... but by its end, in the order they came, at their own times", [t for t, _ in copy.written] == [101.0, 102.0, 103.0, 104.0], copy.written)

copy.rec = None
remote.anomaly(6.0, alert)
check("a record before the run is open is still held", len(copy.written) == 4)
copy.rec = object()
remote.pump()
check("... and written once it is", [t for t, _ in copy.written][-1] == 106.0, copy.written)

print("RECORD HAND-OVER", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
