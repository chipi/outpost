"""nxt-web's exclusive control lock (RFC-0017 step 4) over HTTP: /api/lock and the commands it gates, against the simulated brick (--fake;
nothing here touches a real robot). The rules themselves, with a fake clock, are libs/gateserver/tests/test_lease.py.
Run: make test-gate, or python robots/nxt-shooterbot/tests/test_lock.py from the repo."""

import json
import os
import subprocess
import shutil
import atexit
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

NXT_DIR = Path(__file__).resolve().parents[1]
GATE = os.environ.get("OUTPOST_GATE", str(NXT_DIR / ".venv" / "bin" / "outpost-gate"))

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:160]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, tmp, True)
names = tmp / "takeover.txt"
names.write_text("# the operator's own\noperator\n\n  phone  # mine\n")

# --- /api/lock against the simulated brick ----------------------------------------------------
ENV = dict(os.environ, OUTPOST_GATE_DATA=str(tmp), OBSERVATORY_DATA=str(tmp / "miniview"))


def call(base, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def upload(base, name, data, session=None):
    """POST /api/files/upload: the file is the body, so the session rides in the query."""
    url = f"{base}/api/files/upload?name={name}" + (f"&session={session}" if session else "")
    req = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": "application/octet-stream"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def on_brick(base):
    return {f["name"] for f in call(base, "/api/files")[1]["files"]}


port = 8764
p = subprocess.Popen([GATE, "--robot", "nxt-shooterbot", "--fake", "--page", f"127.0.0.1:{port}", "--bind", "127.0.0.1:0", "--config", str(tmp / "config.json"), "--takeover-names", str(names)],
                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=ENV)
print("server:", p.stdout.readline().strip())
base = f"http://127.0.0.1:{port}"
try:
    check("GET /api/lock: free", call(base, "/api/lock")[1]["holder"] is None)
    code, r = call(base, "/api/drive", {"left": 30, "right": 30})
    check("free: a drive with no session is refused: no lease, no motion", code == 409 and r["lock"] == "no_lease", (code, r))
    check("and nothing moved", call(base, "/api/status")[1]["left"] == 0 and call(base, "/api/status")[1]["right"] == 0)
    code, a = call(base, "/api/lock", {"action": "acquire", "client": "mission-control"})
    check("acquire over HTTP", code == 200 and a["ok"] and a["session"] and a["lease_id"] == 1, a)
    code, r = call(base, "/api/lock", {"action": "acquire", "client": "page"})
    check("a second acquire: 409 with who", code == 409 and r["lock"] == "held" and r["holder"] == "mission-control", r)
    code, r = call(base, "/api/drive", {"left": 30, "right": 30})
    check("an unlocked drive is refused while held", code == 409 and r["lock"] == "held", r)
    code, r = call(base, "/api/drive", {"left": 30, "right": 30, "session": "nope"})
    check("a wrong session is refused", code == 409 and r["lock"] == "no_lease", r)
    code, r = call(base, "/api/drive", {"left": 40, "right": 40, "session": a["session"]})
    check("the holder drives", code == 200, (code, r))
    status = call(base, "/api/status")[1]
    check("and the motors moved", (status["left"], status["right"]) == (40, 40), status)
    code, r = call(base, "/api/fire", {})
    check("fire is locked too", code == 409 and r["lock"] == "held", r)
    code, r = call(base, "/api/program/stop", {})
    check("program stop is locked too", code == 409 and r["lock"] == "held", r)
    # what is on the brick: upload and delete pass the lock; config, connect and the reads stay open
    code, r = upload(base, "locked.rxe", b"\x01\x02")
    check("an upload without the session is refused while held", code == 409 and r["lock"] == "held" and r["holder"] == "mission-control", r)
    check("and nothing reached the brick", "locked.rxe" not in on_brick(base))
    code, r = upload(base, "locked.rxe", b"\x01\x02", session="nope")
    check("an upload with a wrong session is refused", code == 409 and r["lock"] == "no_lease", r)
    code, r = upload(base, "locked.rxe", b"\x01\x02", session=a["session"])
    check("the holder's upload goes through", code == 200 and "locked.rxe" in on_brick(base), r)
    code, r = call(base, "/api/files/delete", {"name": "locked.rxe"})
    check("a delete without the session is refused while held", code == 409 and r["lock"] == "held" and "locked.rxe" in on_brick(base), r)
    code, r = call(base, "/api/files/delete", {"name": "locked.rxe", "session": "nope"})
    check("a delete with a wrong session is refused", code == 409 and r["lock"] == "no_lease" and "locked.rxe" in on_brick(base), r)
    code, r = call(base, "/api/files/delete", {"name": "locked.rxe", "session": a["session"]})
    check("the holder's delete goes through", code == 200 and "locked.rxe" not in on_brick(base), r)
    code, r = call(base, "/api/files")
    check("listing files is open while held", code == 200 and r["files"])
    with urllib.request.urlopen(base + "/api/files/download?name=demo.rxe", timeout=5) as dl:
        check("downloading is open while held", dl.status == 200)
    code, r = call(base, "/api/config", {"sample_hz": 10})
    check("config stays open while held", code == 200 and r.get("lock") is None, (code, r))
    code, r = call(base, "/api/connect", {"link": "auto"})
    check("connect stays open while held", r.get("lock") is None, (code, r))
    code, r = call(base, "/api/status")
    check("reads are open", code == 200 and r["connected"])
    code, r = call(base, "/api/lock", {"action": "takeover", "client": "page"})
    check("takeover is refused to a name not on the list", code == 409 and r["lock"] == "not_allowed", r)
    code, r = call(base, "/api/lock", {"action": "keepalive", "session": a["session"]})
    check("keepalive", code == 200 and r["lease_id"] == 1, r)
    code, r = call(base, "/api/stop", {"client": "page"})
    check("STOP from a peer is accepted", code == 200, r)
    status = call(base, "/api/status")[1]
    check("STOP stopped the motors", (status["left"], status["right"]) == (0, 0), status)
    code, r = call(base, "/api/drive", {"left": 40, "right": 40, "session": a["session"]})
    check("the holder's next drive is refused: STOP latched", code == 409 and r["lock"] == "lease_ended" and r["reason"] == "stopped_by page", r)
    check("the robot is free after STOP", call(base, "/api/lock")[1]["holder"] is None)
    code, r = upload(base, "late.rxe", b"\x01", session=a["session"])
    check("the latched session cannot upload either", code == 409 and r["lock"] == "lease_ended" and r["reason"] == "stopped_by page" and "late.rxe" not in on_brick(base), r)
    code, r = upload(base, "free.rxe", b"\x01")
    check("free: an upload with no session is refused too", code == 409 and r["lock"] == "no_lease" and "free.rxe" not in on_brick(base), r)
    code, r = call(base, "/api/files/delete", {"name": "demo.rxe"})
    check("and so is a delete, which left the file", code == 409 and r["lock"] == "no_lease" and "demo.rxe" in on_brick(base), r)
    code, a2 = call(base, "/api/lock", {"action": "acquire", "client": "mission-control"})
    check("acquire clears it", code == 200 and a2["lease_id"] == 2)
    code, t = call(base, "/api/lock", {"action": "takeover", "client": "operator"})
    check("an owner takes it back over HTTP", code == 200 and t["lease_id"] == 3 and call(base, "/api/lock")[1]["holder"] == "operator", t)
    code, r = call(base, "/api/drive", {"left": 40, "right": 40, "session": a2["session"]})
    check("the old holder is refused with the reason", code == 409 and r["reason"] == "taken_over_by operator", r)
    code, r = call(base, "/api/lock", {"action": "release", "session": a2["session"]})
    check("a stale session cannot release", code == 409 and r["lock"] == "not_holder", r)
    code, r = call(base, "/api/lock", {"action": "release", "session": t["session"]})
    check("release", code == 200 and call(base, "/api/lock")[1]["holder"] is None, r)
    code, r = call(base, "/api/lock", {"action": "acquire"})
    check("acquire needs a client name", code == 409 and "client" in r["error"], r)
    code, r = call(base, "/api/lock", {"action": "dance"})
    check("an unknown action is refused", code == 409, r)
    ev = call(base, "/api/events?since=0")[1]["events"]
    kinds = [e["kind"] for e in ev]
    check("the command log has the lock's events", {"lock acquired", "lock released", "lock taken over", "lock ended by stop"} <= set(kinds), kinds)
    check("no session id reaches the log", not any("session" in e for e in ev))
finally:
    p.terminate()
    p.communicate(timeout=10)

print()
print("FAIL: " + ", ".join(failures) if failures else "all passed")
raise SystemExit(1 if failures else 0)
