"""A take-down that waits for the machine's simulator lock is not a stall (F1, the 2026-12-26 contact lab: two duck take-downs logged `place_timeout: the host service
reported no progress on duck for 120 s`, the service was waiting for the lock another job held, and the lab had to TERM the duck's processes itself). The service's
cleanup waits `LOCK_WAIT_S` for the lock and then stops its own processes, and `/status` says nothing new meanwhile (`op: down`, no `progress`), so the session's bound for
a take-down must be longer than that wait. The real `HostService.follow` runs on a fake clock against a stand-in service that is silent for that long; no simulator.
Run: make test-libs, or cd libs/runner && uv run python tests/test_hostsession_down.py"""

from outpost_host import service
from outpost_runner import hostsession
from outpost_runner.placement import HostService

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


now = [0.0]


class Service(HostService):
    """The service's `down` for one robot: `op: down` with no progress until `busy_s` of fake time have passed since the `down` call."""

    def __init__(self, busy_s):
        self.busy_s, self.asked = busy_s, None

    def _call(self, path, body=None):
        if path == "/down":
            self.asked = now[0]
            return {"state": "up", "op": "down"}
        done = self.asked is not None and now[0] - self.asked >= self.busy_s
        return {"robots": {"r1": {"state": "down"} if done else {"state": "up", "op": "down"}}}


def sleep(s):
    now[0] += s


real_wait = HostService.wait
HostService.wait = lambda self, robot, timeout, **kw: real_wait(self, robot, timeout, sleep=sleep, clock=lambda: now[0])

out = []
hostsession.print = lambda *a, **k: out.append(" ".join(map(str, a)))


def take_down(busy_s):
    now[0] = 0.0
    out.clear()
    s = hostsession.Session.__new__(hostsession.Session)
    s.robot, s.svc, s.truth_token, s._asked = "r1", Service(busy_s), "t", True
    s.down()
    return s


s = take_down(service.LOCK_WAIT_S + 5)
check("a take-down that waits out the service's lock wait is waited for, not given up as place_timeout", not out and s.truth_token is None, out)

s = take_down(10 * 3600)
check("a service that never finishes is still given up, as place_timeout", len(out) == 1 and "place_timeout" in out[0], out)

print(("FAIL: " + ", ".join(failures)) if failures else "ALL PASS")
raise SystemExit(1 if failures else 0)
