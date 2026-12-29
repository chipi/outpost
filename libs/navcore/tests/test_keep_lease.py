"""A robot that stands and waits for a slow answer keeps its lease (2026-12-29: a goal ended "the lease ended: expired" while it waited): the lease is renewed every few seconds, not every tick,
and one that was lost is told and ends the wait. The motors' deadman is not this: nothing is commanded. No robot, no socket.
Run: make test-navcore, or `uv run python tests/test_keep_lease.py` in libs/navcore."""

from types import SimpleNamespace

import navcore.navigator as module
import navcore.seen as seen
from navcore.navigator import Navigator
from robotgate import LEASE_SECONDS, LeaseLost
from support import check, finish, profile

clock = SimpleNamespace(now=100.0)
clock.monotonic = lambda: clock.now
clock.sleep = lambda s: setattr(clock, "now", clock.now + s)
module.time = seen.time = clock
said, calls = [], []


def navigator(call):
    nav = Navigator.__new__(Navigator)
    nav.robot = SimpleNamespace(call=call)
    nav.profile = profile("ev3")
    nav.anomaly = lambda name, why, **k: said.append(name)
    return nav


def wait_60_s(nav):
    s = seen.Seeker.__new__(seen.Seeker)
    s.nav, s.wait_s = nav, 60.0
    nav.intake = SimpleNamespace(final=False, moving=False)
    s.now_ns, s.known, s.over, s.since = (lambda: 0), (lambda: False), (lambda: False), (lambda t: [])
    return s.answered_here()


nav = navigator(lambda method, params=None: calls.append((round(clock.now, 1), method)))
wait_60_s(nav)
at = [100.0] + [t for t, _ in calls] + [clock.now]
check("nothing but the lease is renewed while it waits", {m for _, m in calls} == {"gate.keepalive"}, calls)
check("well before it runs out", max(b - a for a, b in zip(at, at[1:])) <= LEASE_SECONDS / 2, at)
check("and not at every tick", len(calls) <= 15, len(calls))


def lost(method, params=None):
    raise LeaseLost("the lease ended", "lease_ended", "expired")


try:
    wait_60_s(navigator(lost))
    ended = False
except LeaseLost:
    ended = True
check("a lease that was lost is told and ends the wait", ended and said == ["lease_lost"], said)

finish("the lease while it waits")
