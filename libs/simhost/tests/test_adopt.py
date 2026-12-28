"""Orphan adoption (ADR-0040 decision 11, OPEN-ITEMS W5): a host service that starts finds what an earlier one left running, by the pid files of its entries, and
either adopts an `up` entry (state `up`, its addresses restored) or stops a half-started one. It never leaves a process, and it never signals a pid that is
not its program (a pid file outlives its process, and a pid is reused). Real processes (`sleep` run under a name) and real HTTP on a free
loopback port; a stand-in driver, no simulator.
Run: make test-libs, or cd libs/simhost && uv run python tests/test_adopt.py"""

import atexit
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from outpost_host import lock, service
from outpost_host.service import Running
from outpost_host.simulator import command_of, terminate
from runfile import installation

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="adopt-"))
os.environ[lock.ENV] = str(tmp / "sim.lock")
os.environ.pop(lock.HELD, None)
spawned = []


def cleanup():
    for p in spawned:
        try:
            p.kill()
        except OSError:
            pass
    shutil.rmtree(tmp, True)


atexit.register(cleanup)

GATE, CONN, REF = "w5-adopt-gate", "w5-adopt-connector", service.REFEREE_PROGRAM


def program(folder: Path, pid_file: str, name: str) -> subprocess.Popen:
    """A process whose command line carries `name`, its pid in `folder/pid_file`: what a driver's program is, to the service."""
    folder.mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen(["bash", "-c", f"exec -a '{name}' sleep 300"], start_new_session=True)
    spawned.append(p)
    end = time.monotonic() + 30             # while bash becomes the program its command line reads without the name (400 of 400 starts, 2026-12-28), which is "gone" to the service
    while p.poll() is None and not (command_of(p.pid) or "").startswith(name) and time.monotonic() < end:
        time.sleep(0.005)
    (folder / pid_file).write_text(str(p.pid))
    return p


def alive(p) -> bool:
    return p.poll() is None


class Driver:
    """Brings nothing up: it restores what the records say and names the programs the service looks for."""

    def __init__(self):
        self.calls = []

    def restore(self, job):
        rec = json.loads((job.state / "host.json").read_text())
        return Running(rec["addresses"], rec["host_json"], None, "restored", truth_token=rec.get("truth_token"))

    def programs(self, job, running):
        return [(job.state / "gate.pid", GATE), (job.state / "connector.pid", CONN)]

    def down(self, job, running):
        self.calls.append(("down", running.host if running else None))
        for pid_file, name in self.programs(job, running):
            terminate(pid_file, name, 2.0)
        (job.state / "host.json").unlink(missing_ok=True)

    def up(self, job):
        raise AssertionError("adoption does not bring up")

    def place(self, job, running, start, scene):
        raise AssertionError("adoption does not place")

    def refuses_place(self, job, start):
        return None


class Referee:
    def __init__(self):
        self.calls = []

    def start(self, job, running):
        raise AssertionError("adoption does not start a referee")

    def stop(self, job):
        self.calls.append(("stop", job.robot))
        terminate(job.state / "referee.pid", REF, 2.0)


def inst():
    d = {"installation": 1, "robots": {"r1": {}, "r2": {}, "r3": {}, "r4": {}}, "state": str(tmp / "state"),
         "environments": [{"robot": r, "environment": "mujoco", "host": "http://127.0.0.1:8050"}
                          for r in ("r1", "r2", "r3", "r4")]}
    return installation.parse(d, tmp / "installation.json")


def folder(robot: str) -> Path:
    return tmp / "state" / "host" / f"{robot}-mujoco"


def record(robot: str, up: bool = True, referee: str | None = "127.0.0.1:3333") -> None:
    f = folder(robot)
    f.mkdir(parents=True, exist_ok=True)
    (f / "host.json").write_text(json.dumps({"addresses": {"gate": "127.0.0.1:1111", "truth": "127.0.0.1:2222"}, "host_json": {"kind": "fake", "robot": robot},
                                             "truth_token": "kept"}))
    if up:
        (f / "up.json").write_text(json.dumps({"environment": "mujoco", "referee": referee, "scene": None, "profile_version": None}))


def call(url, body=None):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def wait(cond, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


# r1: a whole entry, up when its service died (gate, connector, referee all alive)
g1, c1, f1 = program(folder("r1"), "gate.pid", GATE), program(folder("r1"), "connector.pid", CONN), program(folder("r1"), "referee.pid", REF)
record("r1")
# r2: half-started: the simulator's records and its gate, no `up.json` (the service died before the referee answered)
g2 = program(folder("r2"), "gate.pid", GATE)
record("r2", up=False)
# r3: up, but its connector is gone (died, or the pid file is stale): the rest is stopped, not adopted
g3, f3 = program(folder("r3"), "gate.pid", GATE), program(folder("r3"), "referee.pid", REF)
(folder("r3") / "connector.pid").write_text("2999999")
record("r3")
# r4: pid files that name live processes that are not our programs (a pid reused): nothing is signalled
other = subprocess.Popen(["bash", "-c", "exec -a somebody-elses-program sleep 300"], start_new_session=True)
spawned.append(other)
folder("r4").mkdir(parents=True, exist_ok=True)
(folder("r4") / "gate.pid").write_text(str(other.pid))
(folder("r4") / "connector.pid").write_text(str(other.pid))
record("r4")

drv, ref, said = Driver(), Referee(), []
svc = service.Service(inst(), {"mujoco": drv}, ref, "127.0.0.1:0", None, say=said.append)
svc.adopt()
threading.Thread(target=svc.serve, daemon=True).start()
while svc.server is None:
    time.sleep(0.01)
url = f"http://127.0.0.1:{svc.port}"
st = call(url + "/status")["robots"]
rows = {e["robot"]: e for e in call(url + "/environments")["environments"]}

check("a whole entry is adopted: state up, in its environment", st["r1"] == {"state": "up", "environment": "mujoco"}, st["r1"])
check("... with its addresses and its referee restored", rows["r1"]["up"] and rows["r1"]["gate"] == "127.0.0.1:1111" and rows["r1"]["truth"] == "127.0.0.1:2222"
      and rows["r1"]["referee"] == "127.0.0.1:3333" and rows["r1"]["host_json"] == {"kind": "fake", "robot": "r1"}, rows["r1"])
check("... and its processes are left running", alive(g1) and alive(c1) and alive(f1))
check("a half-started entry is stopped, and is down", st["r2"] == {"state": "down"} and wait(lambda: not alive(g2)), (st["r2"], g2.poll()))
check("... and its records go (nothing to adopt next time)", not (folder("r2") / "host.json").exists() and not (folder("r2") / "gate.pid").exists())
check("an up entry with a program missing is stopped whole: the referee and the gate go, it is down", st["r3"] == {"state": "down"}
      and wait(lambda: not alive(g3) and not alive(f3)), (st["r3"], g3.poll(), f3.poll()))
check("a pid file that names another program is never signalled, and the entry is down", st["r4"] == {"state": "down"} and alive(other)
      and command_of(other.pid) and "somebody-elses-program" in command_of(other.pid), st["r4"])
check("... its stale records are removed", not (folder("r4") / "up.json").exists() and not (folder("r4") / "host.json").exists())
check("what the service did is said, per robot", any("adopted" in m and "r1" in m for m in said) and any("r2" in m and "stopped" in m for m in said), said)

svc.slots["r1"].referee = None          # an entry an earlier service brought up with no referee (a course's): its one token reader may be gone
try:
    call(url + "/truth-token", {"robot": "r1"})
    said_code = None
except urllib.error.HTTPError as exc:
    said_code = json.loads(exc.read())["error"]["code"]
check("an adopted entry's truth token is never given out again (ADR-0040 amendment 5): 409 claimed", said_code == "claimed", said_code)

reply = call(url + "/down", {"robot": "r1"})
check("an adopted entry is taken down like any other: its processes end", wait(lambda: call(url + "/status")["robots"]["r1"]["state"] == "down")
      and wait(lambda: not alive(g1) and not alive(c1) and not alive(f1)), (reply, g1.poll(), c1.poll(), f1.poll()))
check("... and its up record goes", not (folder("r1") / "up.json").exists())

svc.shutdown(bring_down=False)
print()
print("ADOPT", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
