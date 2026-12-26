"""Stopping safely (RFC-0057 step 5, the second review): a fetch never makes the user-wide kill while another job of that trainer runs (B2: it ended that job); the uid is read
again before the checkout and before each spawn (M-A); two services cannot hold one work folder (M-C); a kill that does not take is retried and then the job or the fetch FAILS and says
so, never a clean end (M-D); a request body that stalls is cut off by a socket timeout.
Run: cd libs/trainhost && uv run python tests/test_stop_safety.py"""

import socket
import time

from helpers import Checks, Lab, code
from outpost_train.launcher import DirectLauncher

check = Checks("STOP SAFETY")
calls = []


class Rec(DirectLauncher):
    """A launcher that records the user-wide kills and can be told to fail to stop anything, or to doubt the uid."""
    stuck = False
    doubt = None
    seen = 0

    def kill_all(self):
        calls.append(time.time())
        return not Rec.stuck

    def check_uid(self):
        Rec.seen += 1
        return Rec.doubt


lab = Lab("trainhost-safety-", launcher=Rec, request_timeout=1.0)
a, fa = lab.bundle()
lab.submit(a, fa)
lab.wait(a.id)
b, fb = lab.bundle(extra=["--mode", "setsid"], max_runtime="60s")
lab.submit(b, fb)
for _ in range(100):
    if lab.call("GET", f"/jobs/{b.id}")[1]["state"] == "running":
        break
    time.sleep(0.05)
calls.clear()
st, r = lab.call("POST", f"/jobs/{a.id}/fetch", {"approval": lab.approve(a, "fetch")})
check("B2: a fetch of job A while job B of the same trainer runs: 200, and the user-wide kill is NOT made (it would end B)", st == 200 and calls == [], (st, calls))
lab.call("POST", f"/jobs/{b.id}/cancel", {"approval": lab.approve(b, "cancel")})
lab.wait(b.id)
calls.clear()
st, r = lab.call("POST", f"/jobs/{a.id}/fetch", {"approval": lab.approve(a, "fetch")})
check("... with nothing else live there it is made, before anything is read", st == 200 and len(calls) == 1, (st, calls))

# M-D: a kill that does not take
Rec.stuck = True
st, r = lab.call("POST", f"/jobs/{a.id}/fetch", {"approval": lab.approve(a, "fetch")})
check("M-D: a fetch whose user-wide kill did not take fails: 409 stop_failed, saying so, and no result is made", st == 409 and code(r) == "stop_failed", (st, r))
c, fc = lab.bundle()
st, r = lab.submit(c, fc)
end = lab.wait(c.id)
check("M-D: a job whose processes could not be stopped is never recorded as done: it is failed, saying why (before the spawn it never starts)", st == 202 and end["state"] == "failed"
      and "could not be stopped" in end["reason"], end)
Rec.stuck = False

# M-A: the uid is asked again before the checkout and before each spawn
Rec.seen = 0
spec = lab.spec(gates=["smoke"], smoke_runtime="10s")
spec["recipe"]["smoke_entry"] = "smoke.py"
d, fd = lab.bundle(spec)
lab.submit(d, fd)
lab.wait(d.id)
check("M-A: the uid was read again for the checkout and for each of the two spawns (3 times at least)", Rec.seen >= 3, Rec.seen)
Rec.doubt = "outpost-train is the service's own user (uid 1000)"
e, fe = lab.bundle()
lab.submit(e, fe)
end = lab.wait(e.id)
check("M-A: a uid that turned into the service's own: the job fails before anything runs, saying why", end["state"] == "failed" and "own user" in end["reason"]
      and not (lab.work / e.id / "src" / "out" / "trained.marker").exists(), end)
Rec.doubt = None

# M-C: two services, one work folder
try:
    other = type(lab.svc)(lab.inst, launcher=Rec, say=lambda m: None)
    other.recover()
    got = "started"
    other.shutdown()
except ValueError as exc:
    got = str(exc)
check("M-C: a second service on the same work folder refuses to start, saying one user must not be shared", "work folder" in got and "another" in got, got)
lab.svc.shutdown()
again = type(lab.svc)(lab.inst, launcher=Rec, say=lambda m: None)
again.recover()
check("... and it can start once the first has let go", True)
again.shutdown()
lab.start()

# a body that stalls is cut off
s = socket.create_connection(("127.0.0.1", lab.svc.server.server_address[1]))
s.settimeout(5)
t0 = time.time()
s.sendall(f"POST /check HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: 50\r\n\r\n{{".encode())
try:
    got = s.recv(200)
except socket.timeout:
    got = b"STILL OPEN"
check("a request body that never finishes is cut off within the socket timeout (1 s here), not held for ever", got != b"STILL OPEN" and time.time() - t0 < 4, (got[:40], time.time() - t0))
s.close()
check("... and the service still answers", lab.call("GET", "/trainers")[0] == 200)
lab.stop()
check.done()
