"""The host service starts the sensor reader (VIEWER-PLATFORM-PLAN step 3, the operator's decision of 2026-12-18, option b: only libs/sensor's FAKE reader, behind the
registration's TEMPORARY `reader` switch, off for every robot of the repository). Real processes and real HTTP on free loopback ports; a stand-in driver, no simulator:
the reader is libs/sensor's own program (`outpost-sensor serve --device fake`, its venv: `cd libs/sensor && uv sync --frozen`), started by `outpost_host.reader.Reader`
as a program (nothing of `outpost_sensor` is imported), and two stubs for what the fake cannot do (not open, never answer).
Run: cd libs/simhost && uv run python tests/test_reader.py"""

import atexit
import json
import os
import shutil
import signal
import socket
import stat
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from outpost_host import lock, service, simulator
from outpost_host.reader import Reader
from outpost_host.service import Running
from outpost_host.simulator import command_of, terminate
from runfile import installation

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
PROGRAM = REPO / "libs" / "sensor" / ".venv" / "bin" / "outpost-sensor"
if not PROGRAM.exists():
    raise SystemExit(f"FAIL {PROGRAM} is not built: cd libs/sensor && uv sync --frozen")

tmp = Path(tempfile.mkdtemp(prefix="rd-"))
os.environ[lock.ENV] = str(tmp / "sim.lock")
os.environ.pop(lock.HELD, None)
spawned = []


def cleanup():
    for p in spawned:
        try:
            p.kill()
        except OSError:
            pass
    for pid_file in (tmp / "state").glob("host/*/outpost-sensor-*.pid"):      # a reader a failed check left running
        try:
            os.kill(int(pid_file.read_text()), signal.SIGKILL)
        except (OSError, ValueError):
            pass
    shutil.rmtree(tmp, True)


atexit.register(cleanup)

# ---- the installation: r1 has no registration, r3 one with no `reader`, r2 the switch on (with streams to start), r5 the switch on for a robot named `depth` (a name the reader refuses)
robots = tmp / "robots"
REG = {"registration": 1, "profile": "profile.json", "status": "active", "environments": {"mujoco": {"status": "draft"}}}


def register(name: str, **extra) -> str:
    folder = robots / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "profile.json").write_text("{}")
    (folder / "registration.json").write_text(json.dumps({**REG, "name": name, **extra}))
    return str(folder / "registration.json")


ON = {"device": "fake", "temporary": True, "start": ["depth", "color"]}
NAMES = ("r1", "r2", "r3", "r4", "depth")
d = {"installation": 1, "state": str(tmp / "state"),
     "robots": {"r2": {"registration": register("r2", reader=ON)}, "r3": {"registration": register("r3")}, "r4": {"registration": register("r4", reader=ON)},
                "depth": {"registration": register("depth", reader=ON)}, "r1": {}},
     "environments": [{"robot": r, "environment": "mujoco", "host": "http://127.0.0.1:8050", "scene": "scenes/a/scene.json", "spawn": [0, 2.3, 1.57]} for r in NAMES]}
inst = installation.parse(d, tmp / "installation.json")


def folder(robot: str) -> Path:
    return tmp / "state" / "host" / f"{robot}-mujoco"


class Driver:
    """No simulator: brings up what a MuJoCo `up` gives the service (a gate and a truth address) and nothing else. `restore` and `programs` are what adoption asks of it."""

    def __init__(self):
        self.calls, self.held = [], []

    def up(self, job):
        self.calls.append(("up", job.robot))
        self.held.append(lock.status().get("held"))
        return Running({"gate": "127.0.0.1:1111", "truth": "127.0.0.1:2222"}, {"kind": "fake"}, None, "handle")

    def place(self, job, running, start, scene):
        return running

    def down(self, job, running):
        self.calls.append(("down", job.robot))
        terminate(job.state / "gate.pid", "w3-gate", 2.0)

    def refuses_place(self, job, start):
        return None

    def restore(self, job):
        return Running({"gate": "127.0.0.1:1111", "truth": "127.0.0.1:2222"}, {"kind": "fake"}, None, "restored")

    def programs(self, job, running):
        return [(job.state / "gate.pid", "w3-gate")]


def stand_in_gate(robot: str) -> None:
    """A process whose command line names the driver's program, as the real gate's does to `programs`."""
    folder(robot).mkdir(parents=True, exist_ok=True)
    p = subprocess_popen(["bash", "-c", "exec -a 'w3-gate' sleep 300"])
    (folder(robot) / "gate.pid").write_text(str(p.pid))


def subprocess_popen(argv):
    import subprocess
    p = subprocess.Popen(argv, start_new_session=True)
    spawned.append(p)
    return p


def start(reader, driver=None, say=None):
    svc = service.Service(inst, {"mujoco": driver or Driver()}, None, "127.0.0.1:0", None, say=say or (lambda m: None), reader=reader)
    threading.Thread(target=svc.serve, daemon=True).start()
    while svc.server is None:
        time.sleep(0.01)
    return svc, f"http://127.0.0.1:{svc.port}"


def call(url, body=None):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())


def wait(cond, seconds=40):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False



def up(url, robot):
    call(url + "/up", {"robot": robot, "environment": "mujoco"})
    wait(lambda: call(url + "/status")["robots"][robot]["state"] in ("up", "failed"))
    return call(url + "/status")["robots"][robot]


def down(url, robot):
    call(url + "/down", {"robot": robot})
    return wait(lambda: call(url + "/status")["robots"][robot]["state"] == "down" and not call(url + "/status")["robots"][robot].get("op"))


def row(url, robot):
    return next(e for e in call(url + "/environments")["environments"] if e["robot"] == robot)


def rpc(address: str, method: str):
    host, _, port = address.rpartition(":")
    with socket.create_connection((host, int(port)), timeout=5) as s:
        s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": {}}) + "\n").encode())
        return json.loads(s.makefile().readline())["result"]


def alive(pid: int) -> bool:
    cmd = command_of(pid)
    return bool(cmd) and "<defunct>" not in cmd


def token(robot: str) -> str:
    return str(folder(robot) / "outpost-sensor.address.json")


def pid_of(robot: str) -> int:
    return int((folder(robot) / f"outpost-sensor-{robot}.pid").read_text())


# ---- flag off: nothing is started, and the service's answers are what they were with no reader at all -------------------------------------------------------
plain, plain_url = start(None)
with_reader, with_url = start(Reader())
for robot in ("r1", "r3"):
    a, b = up(plain_url, robot), up(with_url, robot)
    check(f"{robot}, switch off: its /status row is the one a service with no reader gives, byte for byte", json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), (a, b))
    check(f"... and so is its /environments row", json.dumps(row(plain_url, robot), sort_keys=True) == json.dumps(row(with_url, robot), sort_keys=True), row(with_url, robot))
    check(f"... no reader file, pid file or process is left in its folder", not list(folder(robot).glob("outpost-sensor*")) and not list(folder(robot).glob("reader*")),
          sorted(p.name for p in folder(robot).iterdir()))
    check(f"... and its up record says nothing of a reader", "reader" not in json.loads((folder(robot) / "up.json").read_text()), (folder(robot) / "up.json").read_text())
    down(plain_url, robot)
    down(with_url, robot)
plain.shutdown()
with_reader.shutdown()

# ---- flag on: up starts the reader, status names its addresses, down stops it ---------------------------------------------------------------------------------
drv, said = Driver(), []
svc, url = start(Reader(), drv, said.append)
st = up(url, "r2")
check("switch on: up brings the robot up", st["state"] == "up", st)
r = row(url, "r2")
s = ((r.get("sensors") or {}).get("r2") or {}).get("r2", {})
check("/environments gives the reader by name under its robot: name, ws, control, recordings, the folder its recordings go to (what the run's merge reads), device and contract",
      r["up"] and set(r.get("sensors", {})) == {"r2"} and set(r["sensors"]["r2"]) == {"r2"}
      and set(s) == {"name", "ws", "control", "recordings", "recordings_dir", "device", "contract"} and s["name"] == "r2" and s["contract"] == 1
      and s["ws"].startswith("ws://127.0.0.1:") and s["control"].startswith("127.0.0.1:") and s["recordings"].startswith("http://127.0.0.1:")
      and s["recordings_dir"] == str(folder("r2") / "reader" / "recordings")
      and set(s["device"] or {}) == {"maker", "model", "serial"}, r)
check("... its device is the address file's own", s.get("device") == json.loads(Path(token("r2")).read_text())["device"], s)
check("... /status gives them too", call(url + "/status")["robots"]["r2"].get("sensors") == {"r2": {"r2": s}}, call(url + "/status")["robots"]["r2"])
check("... and the gate's addresses are still the driver's", r["gate"] == "127.0.0.1:1111" and r["truth"] == "127.0.0.1:2222", r)
check("the reader started inside the up that holds the machine lock, and was not given the claim to it", drv.held == [True]
      and lock.HELD.encode() + b"=" not in Path(f"/proc/{pid_of('r2')}/environ").read_bytes(), drv.held)
pid = pid_of("r2")
cmd = command_of(pid) or ""
check("its pid file is outpost-sensor-<robot>.pid in the entry's folder, and the command line names the program and the address file", "outpost-sensor" in cmd
      and token("r2") in cmd and "--device fake" in cmd and "--ws-port 0" in cmd and "--start depth,color" in cmd and "--name r2" in cmd, cmd)
doc = json.loads(Path(token("r2")).read_text())
check("the address file names the reader's pid and the addresses the row gives", doc["pid"] == pid and doc["contract"] == 1 and (doc["ws"], doc["control"], doc["recordings"]) == (s["ws"], s["control"], s["recordings"]), doc)
hello = rpc(s["control"], "hello")
check("the control seam answers hello (contract 1), and streams.list has the streams the registration asked to start",
      hello["contract"] == 1 and hello["protocol"] == "outpost-sensor" and set(rpc(s["control"], "streams.list")["active"]) >= {"depth", "color"}, hello)
check("the reader's log is in the entry's folder", (folder("r2") / "outpost-sensor-r2.log").exists())
check("the record that lets a restarted service adopt names the reader, and holds no address", json.loads((folder("r2") / "up.json").read_text()).get("reader") == {"name": "r2", "address_file": token("r2")},
      (folder("r2") / "up.json").read_text())

check("down answers and takes the robot down", down(url, "r2"))
check("... the reader's process is gone", wait(lambda: not alive(pid), 15), command_of(pid))
check("... its address file and pid file are gone", not Path(token("r2")).exists() and not (folder("r2") / "outpost-sensor-r2.pid").exists(),
      sorted(p.name for p in folder("r2").iterdir()))
check("... and the row has no sensors", "sensors" not in row(url, "r2") and "sensors" not in call(url + "/status")["robots"]["r2"], row(url, "r2"))
check("... and the driver went down too", ("down", "r2") in drv.calls)

# ---- a reader that cannot start fails the up fast, with its line --------------------------------------------------------------------------------------------
stubs = tmp / "stubs"
stubs.mkdir()


def stub(name: str, body: str) -> Path:
    p = stubs / name
    p.write_text(f"#!{sys.executable}\n{body}\n")
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return p


drv2 = Driver()
stub_open = stub("outpost-sensor", "import sys\nprint('outpost-sensor: cannot start the reader: DeviceError: no device', file=sys.stderr)\nraise SystemExit(1)")
svc2, url2 = start(Reader(program=stub_open), drv2)
t0 = time.monotonic()
st = up(url2, "r4")
check("a reader that exits 1 fails the up at once, with the line it printed", st["state"] == "failed" and "cannot start the reader: DeviceError: no device" in st.get("reason", "")
      and "exited 1" in st["reason"] and time.monotonic() - t0 < 20, st)
check("... the robot's driver was taken down, and nothing of the reader is left", ("down", "r4") in drv2.calls and not list(folder("r4").glob("outpost-sensor-r4.pid")) and not Path(token("r4")).exists(),
      sorted(p.name for p in folder("r4").iterdir()))
check("... /status carries the reason and no sensors", "sensors" not in call(url2 + "/status")["robots"]["r4"])
svc2.shutdown()

svc2, url2 = start(Reader())
st = up(url2, "depth")
check("the real reader refuses a name it cannot hold (exit 2, before it binds): the up fails with its line", st["state"] == "failed" and "outpost-sensor:" in st.get("reason", "") and "exited 2" in st["reason"], st)
svc2.shutdown()

hang = stub("outpost-sensor", "import time\ntime.sleep(300)")
slow = Reader(program=hang, ready_s=1.5)
svc2, url2 = start(slow)
st = up(url2, "r4")
check("a reader that never writes its address file fails the up at the bound, and is stopped", st["state"] == "failed" and "within 1.5 s" in st.get("reason", "")
      and not list(folder("r4").glob("outpost-sensor-r4.pid")), st)
svc2.shutdown()

# ---- adoption: a service killed while the reader runs; the next one adopts it, or stops everything ------------------------------------------------------------
stand_in_gate("r2")
st = up(url, "r2")
pid = pid_of("r2")
check("up again after a down starts a fresh reader", st["state"] == "up" and alive(pid), st)
first = row(url, "r2")["sensors"]
svc.shutdown(bring_down=False)          # the service's end that takes nothing down: what a SIGKILL leaves
check("a service that left without taking its robot down leaves the reader running", alive(pid) and Path(token("r2")).exists())
drv3, said3 = Driver(), []
svc3 = service.Service(inst, {"mujoco": drv3}, None, "127.0.0.1:0", None, say=said3.append, reader=Reader())
svc3.adopt()
threading.Thread(target=svc3.serve, daemon=True).start()
while svc3.server is None:
    time.sleep(0.01)
url3 = f"http://127.0.0.1:{svc3.port}"
check("the next service adopts the entry: up, with the same reader (same pid) and the addresses from the address file", call(url3 + "/status")["robots"]["r2"]["state"] == "up"
      and row(url3, "r2").get("sensors") == first and alive(pid) and pid_of("r2") == pid, (call(url3 + "/status")["robots"]["r2"], said3))
check("... and says it adopted it", any("adopted r2" in m for m in said3), said3)
check("an adopted entry is taken down like any other: the reader goes, with its files", down(url3, "r2") and wait(lambda: not alive(pid), 15) and not Path(token("r2")).exists()
      and not (folder("r2") / "outpost-sensor-r2.pid").exists())

st = call(url3 + "/up", {"robot": "r2", "environment": "mujoco"})
wait(lambda: call(url3 + "/status")["robots"]["r2"]["state"] == "up")
pid = pid_of("r2")
svc3.shutdown(bring_down=False)
os.kill(pid, signal.SIGKILL)            # the reader dies hard: its address file stays, as the contract says
wait(lambda: not alive(pid), 10)
check("a reader killed hard leaves its address file (the file alone is not readiness)", Path(token("r2")).exists())
stand_in_gate("r2")
gate_pid = int((folder("r2") / "gate.pid").read_text())
real_command_of, reads = simulator.command_of, {"empty": 3}


def exec_window(pid: int):
    """The stand-in's command line as a process in the middle of its exec has it: empty for a few reads (command_of's own answer for a live process whose memory is being replaced)."""
    if pid == gate_pid and reads["empty"] > 0:
        reads["empty"] -= 1
        return ""
    return real_command_of(pid)


simulator.command_of = exec_window        # terminate() reads it by this name; the service's own `_alive` and the reader keep theirs
said4 = []
svc4 = service.Service(inst, {"mujoco": Driver()}, None, "127.0.0.1:0", None, say=said4.append, reader=Reader())
svc4.adopt()
simulator.command_of = real_command_of
check("with the reader gone, the entry is not adopted: its /status is down", svc4.status()["robots"]["r2"] == {"state": "down"}, svc4.status()["robots"]["r2"])
check("... the service says the reader was gone", any("gone already" in m and "outpost-sensor" in m for m in said4), said4)
check("... the gate stand-in was stopped even though its command line read empty for a moment (an exec in progress is not 'not ours')", wait(lambda: not alive(gate_pid), 10) and reads["empty"] == 0,
      (command_of(gate_pid), reads))
check("... the dead reader's address file is gone", not Path(token("r2")).exists(), sorted(p.name for p in folder("r2").iterdir()))
check("... and its pid file and the gate's pid file are gone", not (folder("r2") / "outpost-sensor-r2.pid").exists() and not (folder("r2") / "gate.pid").exists(),
      sorted(p.name for p in folder("r2").iterdir()))

# ---- a reused pid is not killed ---------------------------------------------------------------------------------------------------------------------------
other = subprocess_popen(["bash", "-c", "exec -a somebody-elses-program sleep 300"])
elses_reader = subprocess_popen(["bash", "-c", "exec -a 'outpost-sensor serve --address-file /somewhere/else.json' sleep 300"])
watcher = subprocess_popen(["bash", "-c", f"exec -a \"tail -f {token('r4')}\" sleep 300"])      # names this entry's address file and is not the reader
for who, proc in (("a process that is not outpost-sensor", other), ("a process that names this entry's address file but is not outpost-sensor", watcher), ("an outpost-sensor of another entry (its address file is not this entry's)", elses_reader)):
    folder("r4").mkdir(parents=True, exist_ok=True)
    (folder("r4") / "outpost-sensor-r4.pid").write_text(str(proc.pid))
    Path(token("r4")).write_text(json.dumps({"contract": 1, "name": "r4", "pid": proc.pid, "ws": "ws://127.0.0.1:1", "control": "127.0.0.1:1", "recordings": "http://127.0.0.1:1/"}))
    job = service.Job("r4", "mujoco", None, inst, folder("r4"))
    rd = Reader()
    check(f"{who}: it is not adopted", rd.adopt(job, {"name": "r4", "address_file": token("r4")}) is None)
    rd.stop(job)
    check(f"{who}: stopping the reader signals nothing; its pid file and address file go", proc.poll() is None and not (folder("r4") / "outpost-sensor-r4.pid").exists()
          and not Path(token("r4")).exists(), proc.poll())

svc3.shutdown()
svc4.shutdown()
print()
print("READER", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
