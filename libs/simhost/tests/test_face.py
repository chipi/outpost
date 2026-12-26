"""The host service starts the simulated camera's face (VIEWER-PLATFORM-PLAN step 4): seam 7 served by `outpost-runner face`, a program of the service's, for a robot whose
profile (in the simulator's variant) names a sensor page that has a driver (ADR-0042's amendment of 2026-12-22 (second): the registration's temporary `reader` switch is gone), and by nothing of the service's for every other robot (the referee serves it from a thread, as it always has). Real
processes and real HTTP on free loopback ports, a stand-in driver and a stand-in `outpost-runner` that answers seam 7's hello on the host's camera socket: no simulator,
no duck. What the real program serves is robots/duck/tests/test_face_program.py's.
Run: cd libs/simhost && uv run python tests/test_face.py"""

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
from outpost_host.face import Face
from outpost_host.service import Job, Running
from outpost_host.simulator import command_of, terminate
from runfile import installation
from runfile.scratch import scratch_root

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="fc-", dir=scratch_root()))
os.environ[lock.ENV] = str(tmp / "sim.lock")
os.environ.pop(lock.HELD, None)
spawned = []


def cleanup():
    for p in spawned:
        try:
            p.kill()
        except OSError:
            pass
    for pid_file in (tmp / "state").glob("host/*/face.pid"):      # a face a failed check left running
        try:
            os.kill(int(pid_file.read_text()), signal.SIGKILL)
        except (OSError, ValueError):
            pass
    shutil.rmtree(tmp, True)


atexit.register(cleanup)

robots = tmp / "robots"
REG = {"registration": 1, "profile": "profile.json", "status": "active", "environments": {"mujoco": {"status": "draft"}}}
REPO = Path(__file__).resolve().parents[3]
BASE = json.loads((REPO / "robots" / "nxt-shooterbot" / "profile.json").read_text())
page = tmp / "catalog" / "sensors" / "fakecam"
page.mkdir(parents=True)
(page / "sensor.json").write_text(json.dumps({"sensor_version": 1, "id": "fakecam", "driver": "fake"}))


def register(name: str, camera: bool) -> str:
    """The NXT's profile, with a camera that names the page `fakecam` (its driver is `fake`) or without one."""
    folder = robots / name
    folder.mkdir(parents=True, exist_ok=True)
    profile = json.loads(json.dumps(BASE))
    if camera:
        profile["sensors"]["cam"] = {"kind": "depth_image", "sensor": camera if isinstance(camera, str) else "fakecam", "port": "usb1"}
    (folder / "profile.json").write_text('{"not": "a profile"}' if name == "f7" else json.dumps(profile))
    (folder / "registration.json").write_text(json.dumps({**REG, "name": name}))
    return str(folder / "registration.json")


# f1 has a camera (a profile sensor naming a page with a driver); f2 has none; f3 has one but its entry's referee reads no truth; f4 on, a host with no truth port; f5 on, its face fails to start; f6 on, its face never answers
NAMES = ("f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8")      # f7: a profile that cannot be read; f8: a camera whose page id is a typo (a row with a reason, no driver known)
d = {"installation": 1, "state": str(tmp / "state"), "catalog": str(tmp / "catalog"),
     "robots": {n: {"registration": register(n, "nosuchpage" if n == "f8" else n not in ("f2", "f7"))} for n in NAMES},
     "environments": [{"robot": r, "environment": "mujoco", "host": "http://127.0.0.1:8050",
                       **({"referee": {"truth": False}} if r == "f3" else {})} for r in NAMES]}
inst = installation.parse(d, tmp / "installation.json")


def folder(robot: str) -> Path:
    return tmp / "state" / "host" / f"{robot}-mujoco"


def host_json(robot: str) -> dict:
    return {"host": 1, "kind": "pollen-duck-sim", "robot": "duck-a", "pollen": {"microduck": "/m", "microduck_rl": "/r"}, "state": str(tmp / "sim" / robot),
            "truth_port": None if robot == "f4" else 7000, "cargo_bin": "/c"}


def camera_socket(robot: str) -> Path:
    return tmp / "sim" / robot / "duck-a-camera.sock"


class Driver:
    """No simulator: what a Pollen `up` gives the service, a gate address, the truth's and the host's own description. `restore` and `programs` are adoption's."""

    def __init__(self):
        self.calls, self.held = [], []

    def up(self, job):
        self.calls.append(("up", job.robot))
        self.held.append(lock.status().get("held"))
        return Running({"gate": "127.0.0.1:1111", "truth": "127.0.0.1:7000"}, host_json(job.robot), None, "handle")

    def place(self, job, running, start, scene):
        self.calls.append(("place", job.robot))
        return running

    def down(self, job, running):
        self.calls.append(("down", job.robot))
        terminate(job.state / "gate.pid", "w3-gate", 2.0)

    def refuses_place(self, job, start):
        return None

    def restore(self, job):
        return Running({"gate": "127.0.0.1:1111", "truth": "127.0.0.1:7000"}, host_json(job.robot), None, "restored")

    def programs(self, job, running):
        return [(job.state / "gate.pid", "w3-gate")]


class Referee:
    """What the real referee does first: reads its row from the service. It records what the row said about the face and whether the face answered at that moment."""

    def __init__(self):
        self.seen = {}

    def start(self, job, running):
        row = next(e for e in call(self.url + "/environments")["environments"] if e["robot"] == job.robot)
        self.seen[job.robot] = (row.get("face"), hello(camera_socket(job.robot)))
        return "127.0.0.1:9"

    def stop(self, job):
        pass


def stand_in_gate(robot: str) -> None:
    folder(robot).mkdir(parents=True, exist_ok=True)
    p = subprocess_popen(["bash", "-c", "exec -a 'w3-gate' sleep 300"])
    (folder(robot) / "gate.pid").write_text(str(p.pid))


def subprocess_popen(argv):
    import subprocess
    p = subprocess.Popen(argv, start_new_session=True)
    spawned.append(p)
    return p


stubs = tmp / "stubs"
stubs.mkdir()


def stub(name: str, body: str) -> Path:
    p = stubs / name
    p.write_text(f"#!{sys.executable}\n{body}\n")
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return p


# a stand-in for `outpost-runner face --robot R --host-service URL`: reads its host from the service's row as the real one does, answers seam 7's hello on the host's camera socket
OK = stub("outpost-runner", """
import json, socketserver, sys, threading, urllib.request
from pathlib import Path
import outpost_host
args = sys.argv[1:]
assert args[0] == "face", args
robot, url = args[args.index("--robot") + 1], args[args.index("--host-service") + 1]
row = next(e for e in json.load(urllib.request.urlopen(url + "/environments"))["environments"] if e["robot"] == robot)
host = outpost_host.parse(row["host_json"], Path(url))
path = outpost_host.socket(host, "camera")
path.parent.mkdir(parents=True, exist_ok=True)
path.unlink(missing_ok=True)
class H(socketserver.StreamRequestHandler):
    def handle(self):
        for line in self.rfile:
            req = json.loads(line)
            self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"name": "sim-camera", "version": 1, "contract": 2}}) + "\\n").encode())
class S(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
S(str(path), H).serve_forever()
""")
FAIL = stub("outpost-runner-fail", "import sys\nprint('outpost-runner: cannot serve the camera: truth port refused', file=sys.stderr)\nraise SystemExit(1)")
HANG = stub("outpost-runner-hang", "import time\ntime.sleep(300)")


def start(face, driver=None, referee=None, say=None):
    svc = service.Service(inst, {"mujoco": driver or Driver()}, referee, "127.0.0.1:0", None, say=say or (lambda m: None), face=face)
    threading.Thread(target=svc.serve, daemon=True).start()
    while svc.server is None:
        time.sleep(0.01)
    url = f"http://127.0.0.1:{svc.port}"
    if face is not None:
        face.host_url = url         # as `outpost-host serve` sets it once bound
    if referee is not None:
        referee.url = url
    return svc, url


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
    call(url + "/up", {"robot": robot, "environment": "mujoco", "scene": {"id": "w"}})
    wait(lambda: call(url + "/status")["robots"][robot]["state"] in ("up", "failed"))
    return call(url + "/status")["robots"][robot]


def down(url, robot):
    call(url + "/down", {"robot": robot})
    return wait(lambda: call(url + "/status")["robots"][robot]["state"] == "down" and not call(url + "/status")["robots"][robot].get("op"))


def row(url, robot):
    return next(e for e in call(url + "/environments")["environments"] if e["robot"] == robot)


def hello(path: Path):
    """Seam 7's hello on a Unix socket: the contract it answers, or None."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(3)
            s.connect(str(path))
            s.sendall(b'{"jsonrpc": "2.0", "id": 1, "method": "hello", "params": {}}\n')
            return json.loads(s.makefile().readline())["result"]["contract"]
    except (OSError, ValueError, KeyError):
        return None


def alive(pid: int) -> bool:
    cmd = command_of(pid)
    return bool(cmd) and "<defunct>" not in cmd


def pid_of(robot: str) -> int:
    return int((folder(robot) / "face.pid").read_text())


# ---- no camera in the profile: nothing is started, and every answer is what a service with no face gives, byte for byte -----------------------------------------------------
plain, plain_url = start(None)
with_face, with_url = start(Face(program=OK))
for robot in ("f2", "f3", "f4", "f7", "f8"):         # off; on with a referee that reads no truth; on with no truth port; a profile that cannot be read (the up goes on); a page-id typo (a row with a reason is no camera): no face is the navigator's path for each
    a, b = up(plain_url, robot), up(with_url, robot)
    check(f"{robot}: its /status row is the one a service with no face gives, byte for byte", json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), (a, b))
    check(f"{robot}: ... and so is its /environments row (no `face` key)", json.dumps(row(plain_url, robot), sort_keys=True) == json.dumps(row(with_url, robot), sort_keys=True)
          and "face" not in row(with_url, robot), row(with_url, robot))
    check(f"{robot}: ... no face file, pid file or process is left in its folder, and no camera socket is made", not list(folder(robot).glob("face*"))
          and not camera_socket(robot).exists(), sorted(p.name for p in folder(robot).iterdir()))
    check(f"{robot}: ... and its up record says nothing of a face", "face" not in json.loads((folder(robot) / "up.json").read_text()), (folder(robot) / "up.json").read_text())
    down(plain_url, robot)
    down(with_url, robot)
plain.shutdown()
with_face.shutdown()

job = Job("f1", "real", inst.environments[0], inst, folder("f1"))
check("a `real` entry is never given a face, whatever its registration says", Face(program=OK).start(job, Running({"gate": "x"}, host_json("f1"))) is None
      and not list(folder("f1").glob("face*")))

# ---- a camera in the profile: up starts the face before the referee, down stops it ----------------------------------------------------------------------------------------------
drv, said, ref = Driver(), [], Referee()
svc, url = start(Face(program=OK), drv, ref, said.append)
st = up(url, "f1")
check("a camera in the profile: up brings the robot up", st["state"] == "up", st)
r = row(url, "f1")
check("/environments gives the face: the camera socket the host names", r.get("face") == {"socket": str(camera_socket("f1"))}, r)
check("... and the referee, started after it, reads it in its row and finds the socket answering seam 7's hello (contract 1)", ref.seen.get("f1") == ({"socket": str(camera_socket("f1"))}, 1), ref.seen)
check("... /status does not give it (the row is the address book)", "face" not in call(url + "/status")["robots"]["f1"], call(url + "/status")["robots"]["f1"])
pid = pid_of("f1")
cmd = command_of(pid) or ""
check("its pid file is face.pid in the entry's folder, and the command line is `outpost-runner face --robot R --host-service URL`",
      f"outpost-runner face --robot f1 --host-service {url}" in cmd.replace(str(stubs) + "/", ""), cmd)
check("the face started inside the up that holds the machine lock, and was not given the claim to it", drv.held == [True]
      and lock.HELD.encode() + b"=" not in Path(f"/proc/{pid}/environ").read_bytes(), drv.held)
check("it is given no truth token (the referee's alone, ADR-0040 amendment 5): its environment has no OUTPOST_TRUTH_TOKEN",
      b"OUTPOST_TRUTH_TOKEN" not in Path(f"/proc/{pid}/environ").read_bytes())
check("the record that lets a restarted service adopt names the face's socket", json.loads((folder("f1") / "up.json").read_text()).get("face") == {"socket": str(camera_socket("f1"))},
      (folder("f1") / "up.json").read_text())

st = call(url + "/place", {"robot": "f1", "start": [0, 2.3, 1.57]})
wait(lambda: call(url + "/status")["robots"]["f1"]["state"] == "up")
check("a place with the face running leaves it running: the same pid, the same socket, still answering", ("place", "f1") in drv.calls and alive(pid) and pid_of("f1") == pid
      and hello(camera_socket("f1")) == 1 and row(url, "f1").get("face") == {"socket": str(camera_socket("f1"))}, (st, drv.calls))

check("down answers and takes the robot down", down(url, "f1"))
check("... the face's process is gone", wait(lambda: not alive(pid), 15), command_of(pid))
check("... its pid file is gone, and the row has no face", not (folder("f1") / "face.pid").exists() and "face" not in row(url, "f1"), sorted(p.name for p in folder("f1").iterdir()))

# ---- a face that cannot start fails the up, with its line -------------------------------------------------------------------------------------------------------
drv2 = Driver()
svc2, url2 = start(Face(program=FAIL), drv2)
t0 = time.monotonic()
st = up(url2, "f5")
check("a face that exits 1 fails the up at once, with the line it printed", st["state"] == "failed" and "cannot serve the camera: truth port refused" in st.get("reason", "")
      and "exited 1" in st["reason"] and time.monotonic() - t0 < 20, st)
check("... the robot's driver was taken down, and nothing of the face is left", ("down", "f5") in drv2.calls and not (folder("f5") / "face.pid").exists(), sorted(p.name for p in folder("f5").iterdir()))
svc2.shutdown()
svc2, url2 = start(Face(program=HANG, ready_s=1.5))
st = up(url2, "f6")
check("a face that never answers fails the up at the bound, and is stopped", st["state"] == "failed" and "within 1.5 s" in st.get("reason", "") and not (folder("f6") / "face.pid").exists(), st)
svc2.shutdown()

# ---- adoption (a service with no referee: the stand-in referee has no process to adopt) ---------------------------------------------------------------------------
svc.shutdown()
svc, url = start(Face(program=OK))
stand_in_gate("f1")
st = up(url, "f1")
pid = pid_of("f1")
first = row(url, "f1")["face"]
svc.shutdown(bring_down=False)          # the end that takes nothing down: what a SIGKILL leaves
check("a service that left without taking its robot down leaves the face running", alive(pid) and hello(camera_socket("f1")) == 1)
drv3, said3 = Driver(), []
svc3 = service.Service(inst, {"mujoco": drv3}, None, "127.0.0.1:0", None, say=said3.append, face=Face(program=OK))
svc3.adopt()
threading.Thread(target=svc3.serve, daemon=True).start()
while svc3.server is None:
    time.sleep(0.01)
url3 = f"http://127.0.0.1:{svc3.port}"
svc3.face.host_url = url3
check("the next service adopts the entry: up, with the same face (same pid, same socket)", call(url3 + "/status")["robots"]["f1"]["state"] == "up" and row(url3, "f1").get("face") == first
      and alive(pid) and pid_of("f1") == pid, (call(url3 + "/status")["robots"]["f1"], said3))
check("an adopted entry is taken down like any other: the face goes, with its pid file", down(url3, "f1") and wait(lambda: not alive(pid), 15) and not (folder("f1") / "face.pid").exists())

call(url3 + "/up", {"robot": "f1", "environment": "mujoco", "scene": {"id": "w"}})
wait(lambda: call(url3 + "/status")["robots"]["f1"]["state"] == "up")
pid = pid_of("f1")
svc3.shutdown(bring_down=False)
os.kill(pid, signal.SIGKILL)
wait(lambda: not alive(pid), 10)
stand_in_gate("f1")
svc4 = service.Service(inst, {"mujoco": Driver()}, None, "127.0.0.1:0", None, say=lambda m: None, face=Face(program=OK))
svc4.adopt()
check("with the face gone, the entry is not adopted: its /status is down", svc4.status()["robots"]["f1"] == {"state": "down"}, svc4.status()["robots"]["f1"])
check("... and no program of it is left", not (folder("f1") / "face.pid").exists() and not (folder("f1") / "gate.pid").exists(), sorted(p.name for p in folder("f1").iterdir()))

print()
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all passed")
