"""The referee's wait for the host service (outpost_runner.placement.HostService.wait): its bound is per step, not for the whole. A placement that reports
progress (the service's /status `progress.step`) is waited for as long as it moves, however long that takes in all; one that stops reporting for the bound
is `place_timeout`, said with the step it stood at; a service that reports nothing is waited for by the same bound from the start. A fake clock, a stand-in status.
Run: cd libs/runner && uv run python tests/test_placement_wait.py"""

from outpost_runner.placement import HostService, Refused

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


class Fake(HostService):
    """`script(now)` is the status the service gives at fake time `now`."""

    def __init__(self, script):
        super().__init__("http://stand-in")
        self.script, self.now = script, [0.0]

    def status(self, robot):
        return self.script(self.now[0])

    def wait_for(self, stall_s, poll=10.0):
        def sleep(s):
            self.now[0] += s
        return self.wait("r", stall_s, poll=poll, sleep=sleep, clock=lambda: self.now[0])


def placing(step, phase="restarting the simulator", n=1):
    return {"state": "placing", "op": "place", "progress": {"phase": phase, "try": n, "of": 6, "step": step}}


# six restarts of 100 s each: 600 s in all, each step 100 s: a bound of 150 s per step waits for all of them
svc = Fake(lambda t: {"state": "up"} if t >= 600 else placing(int(t // 100) + 1, n=int(t // 100) + 1))
st = svc.wait_for(150.0)
check("a placement that keeps reporting is waited for past the stall bound in all (600 s of steps of 100 s, bound 150 s)", st == {"state": "up"} and svc.now[0] >= 600, (st, svc.now))

# the same service, but it stops at step 3 for good
svc = Fake(lambda t: placing(min(int(t // 100) + 1, 3), n=min(int(t // 100) + 1, 3)))
try:
    svc.wait_for(150.0)
    got = None
except Refused as exc:
    got = exc
check("a placement that stops reporting for the bound is place_timeout, naming the step it stood at", got is not None and got.code == "place_timeout"
      and "restarting the simulator" in got.message and "try 3 of 6" in got.message, got and got.message)
check("... and it is given up 150 s after its last step, not before (step 3 began at 200 s: not before 350 s) and soon after", 350.0 <= svc.now[0] <= 370.0, svc.now)

# a service that says nothing of progress (an older one, a stand-in): the bound runs from the start, as one bound did
svc = Fake(lambda t: {"state": "placing", "op": "place"})
try:
    svc.wait_for(100.0)
    got = None
except Refused as exc:
    got = exc
check("a service that reports no progress is waited for the bound from the start", got is not None and got.code == "place_timeout" and 100.0 <= svc.now[0] <= 120.0, (got, svc.now))

svc = Fake(lambda t: {"state": "failed", "reason": "boom"})
check("a placement that failed is the answer, with its reason", svc.wait_for(100.0) == {"state": "failed", "reason": "boom"})

print()
print("PLACEMENT WAIT", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
