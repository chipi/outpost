"""The lease rules (outpost_gate.core.Lease, RFC-0017 step 4) with a fake clock: one driver at a time, expiry, STOP latching, a takeover list, a
connection's end, and the takeover-names file. The same rules serve nxt-web's page over HTTP (robots/nxt-shooterbot/tests/test_lock.py) and both gate
programs' sockets. Standard library only.
Run: make test-libs, or cd libs/gateserver && uv run python tests/test_lease.py"""

import atexit
import shutil
import tempfile
from pathlib import Path

from outpost_gate import GateError, Lease
from outpost_gate.names import load_names

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:160]}]" if detail else ""))
    if not cond:
        failures.append(name)


def refused(fn, *args):
    try:
        fn(*args)
    except GateError as exc:
        return exc
    return None


# --- the rules, fake clock ------------------------------------------------------------------
now = [100.0]
stops, log = [], []
lock = Lease(lambda: stops.append(now[0]), clock=lambda: now[0], wall=lambda: 1_000_000.0, lease_s=20.0,
            takeover_names={"operator"}, event=lambda kind, **d: log.append((kind, d)))

check("free: a command with no session is refused with no_lease (no lease, no motion)", (refused(lock.check, None) or GateError("", "")).code == "no_lease")
a = lock.acquire("mission-control")
check("acquire gives a session and a lease id", a["lease_id"] == 1 and len(a["session"]) == 16, a)
err = refused(lock.acquire, "script")
check("a second acquire is refused with who and since", err and err.code == "held" and "mission-control since" in str(err) and err.data["holder"] == "mission-control", err and str(err))
check("a drive without a session is refused while held", refused(lock.check, None).code == "held")
check("a drive with a made-up session is refused", refused(lock.check, "deadbeef").code == "no_lease")
check("the holder's drive passes", lock.check(a["session"]) is None)
check("a peer cannot release it", refused(lock.release, "deadbeef").code == "not_holder")
check("who is open", lock.who()["holder"] == "mission-control" and lock.who()["since"] == 1_000_000.0, lock.who())
check("takeover is refused to a name not on the list", refused(lock.takeover, "script").code == "not_allowed")
check("a peer did not eject the holder", lock.who()["holder"] == "mission-control")

# expiry, renewal
now[0] += 15
lock.check(a["session"])
now[0] += 15
check("a drive renews the lease", lock.who()["holder"] == "mission-control")
lock.keepalive(a["session"])
now[0] += 19
check("a keepalive renews the lease", lock.who()["holder"] == "mission-control")
n = len(stops)
now[0] += 2
check("silence past the lease frees the robot on the lock's own clock", lock.who()["holder"] is None)
check("expiry stops the motors", len(stops) == n + 1, stops)
err = refused(lock.check, a["session"])
check("the frozen holder is refused with the reason", err and err.code == "lease_ended" and err.data["reason"] == "expired", err and str(err))
b = lock.acquire("script")
check("a peer acquires after expiry", b["lease_id"] == 2)
check("the frozen holder is still refused, now that the robot is held", refused(lock.check, a["session"]).code == "lease_ended")
lock.release(b["session"])
check("release stops the motors and frees the robot", lock.who()["holder"] is None and len(stops) == n + 2)
check("the released session is refused afterwards", refused(lock.check, b["session"]).data["reason"] == "released")
check("a stale session is refused even when the robot is free", refused(lock.check, a["session"]) is not None)

# STOP latches
c = lock.acquire("navigator")
n = len(stops)
lock.stop_from("bystander")
check("STOP from anyone ends the lease and stops the motors", lock.who()["holder"] is None and len(stops) == n + 1)
err = refused(lock.check, c["session"])
check("the holder's next drive is refused with the reason", err and err.data["reason"] == "stopped_by bystander", err and str(err))
check("and again (the page resends every 200 ms)", refused(lock.check, c["session"]) is not None)
check("a keepalive does not clear the latch", refused(lock.keepalive, c["session"]).code == "lease_ended")
c2 = lock.acquire("navigator")
check("acquiring again clears it, with a new session", c2["session"] != c["session"] and lock.check(c2["session"]) is None)
lock.release(c2["session"])
# the gate socket's connection closing (RFC-0017 3.4)
dc = lock.acquire("socket")
n = len(stops)
lock.disconnect("deadbeef")
lock.disconnect(None)
check("a disconnect of a session that does not hold the lock changes nothing", lock.who()["holder"] == "socket" and len(stops) == n)
lock.disconnect(dc["session"])
check("the holder's disconnect stops the motors and frees the robot", lock.who()["holder"] is None and len(stops) == n + 1)
check("and the session is refused afterwards, with the reason", refused(lock.check, dc["session"]).data["reason"] == "disconnected")
lock.disconnect(dc["session"])
check("a second disconnect of it is nothing", len(stops) == n + 1)
n = len(stops)
lock.stop_from("anyone")
check("STOP with nobody holding does nothing here (the caller stops the motors)", len(stops) == n)

# takeover
d = lock.acquire("friend")
n = len(stops)
t = lock.takeover("operator")
check("an owner takes a lent robot back", t["lease_id"] == d["lease_id"] + 1 and lock.who()["holder"] == "operator", t)
check("the robot is stopped when it is taken", len(stops) == n + 1)
check("the old holder is refused with the reason", refused(lock.check, d["session"]).data["reason"] == "taken_over_by operator")
check("the old holder cannot take it back", refused(lock.takeover, "friend").code == "not_allowed")
lock.release(t["session"])
check("takeover of a free robot is an acquire", lock.takeover("operator")["lease_id"] > t["lease_id"])

kinds = [k for k, _ in log]
check("the log has acquired, expired, released, stopped, taken over",
      {"lock acquired", "lock released", "lock taken over", "lock ended by stop"} <= set(kinds) and any(x.get("reason") == "expired" for _, x in log), kinds)
check("a STOP is logged with the name", any(x.get("by") == "bystander" for _, x in log))
check("a takeover is logged: who and from whom", any(k == "lock taken over" and x["by"] == "operator" and x["client"] == "friend" for k, x in log))


def failing_stop():
    raise RuntimeError("link gone")


broken = Lease(failing_stop, clock=lambda: now[0])
broken.acquire("x")
broken.stop_from("y")
check("a motor stop that fails still ends the lease", broken.who()["holder"] is None)

tmp = Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, tmp, True)
names = tmp / "takeover.txt"
names.write_text("# the operator's own\noperator\n\n  phone  # mine\n")
check("takeover list: one name per line, comments skipped", load_names(names) == {"operator", "phone"}, load_names(names))
check("no list, or a missing file: nobody", load_names(None) == frozenset() and load_names(tmp / "none") == frozenset())


print()
print("FAIL: " + ", ".join(failures) if failures else "all passed")
raise SystemExit(1 if failures else 0)
