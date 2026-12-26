"""The host service starts the simulated depth camera's image face (RFC-0039's revision of 2026-12-25, R5; RFC-0053 4.3): `outpost-runner image-face`, a program of the service's beside
the camera face (`outpost_host.face`), for a simulated entry whose profile declares a depth camera with `source` "image", on a host that has an `image` socket and a truth, and by nothing
of the service's for every other robot. It has its own pid file and log (`image-face.pid`, `image-face.log`), so `Face.stop` and `Face.adopt` never touch it; its row key is `image`, never
`face` (a referee hands the `face` socket to its navigator as `--camera`); it is started with the truth token, which the camera face is not given; readiness is `hello` on the image socket,
`methods: ["camera.image"]`. Real processes and real HTTP on free loopback ports, a stand-in driver and a stand-in `outpost-runner`: no simulator, no MuJoCo run.
Run: cd libs/simhost && uv run python tests/test_image_face.py"""

import atexit
import json
import os
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import outpost_host
from outpost_host import lock, service
from outpost_host.face import Face
from outpost_host.imageface import ImageFace
from outpost_host.service import Job, Running
from outpost_host.simulator import command_of, terminate
from runfile import installation
from runfile.navcontract import CAMERA_CONTRACT
from runfile.scratch import scratch_root

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="imf-", dir=scratch_root()))
os.environ[lock.ENV] = str(tmp / "sim.lock")
os.environ.pop(lock.HELD, None)
spawned = []


def cleanup():
    for p in spawned:
        try:
            p.kill()
        except OSError:
            pass
    for pid_file in (tmp / "state").glob("host/*/*.pid"):
        try:
            os.kill(int(pid_file.read_text()), signal.SIGKILL)
        except (OSError, ValueError):
            pass
    shutil.rmtree(tmp, True)


atexit.register(cleanup)

REPO = Path(__file__).resolve().parents[3]
robots = tmp / "robots"
REG = {"registration": 1, "profile": "profile.json", "status": "active", "environments": {"mujoco": {"status": "draft"}}}
BASE = json.loads((REPO / "robots" / "nxt-shooterbot" / "profile.json").read_text())
page = tmp / "catalog" / "sensors" / "fakecam"
page.mkdir(parents=True)
(page / "sensor.json").write_text(json.dumps({"sensor_version": 1, "id": "fakecam", "driver": "fake"}))
KIT = {"kind": "depth_image", "sensor": "fakecam", "source": "image", "width_px": 64, "height_px": 48, "hfov_deg": 69.0}


def register(name: str, kit: bool) -> str:
    """The NXT's profile, with a depth camera whose frames come from the host's image socket (and whose page has a driver, so the camera face's own condition is true too) or without one."""
    folder = robots / name
    folder.mkdir(parents=True, exist_ok=True)
    profile = json.loads(json.dumps(BASE))
    if kit:
        profile["sensors"]["depth_camera"] = dict(KIT)
    (folder / "profile.json").write_text(json.dumps(profile))
    (folder / "registration.json").write_text(json.dumps({**REG, "name": name}))
    return str(folder / "registration.json")


# k1: a kit; k2: no kit; k3: a kit, its entry's referee reads no truth; k4: a kit whose host has no image socket; k5: a kit whose program fails; k6: a kit whose program never answers; k7: a kit whose face answers hello and cannot give a frame
NAMES = ("k1", "k2", "k3", "k4", "k5", "k6", "k7")
d = {"installation": 1, "state": str(tmp / "state"), "catalog": str(tmp / "catalog"), "robots": {n: {"registration": register(n, n != "k2")} for n in NAMES},
     "environments": [{"robot": r, "environment": "mujoco", "host": "http://127.0.0.1:8050", **({"referee": {"truth": False}} if r == "k3" else {})} for r in NAMES]}
inst = installation.parse(d, tmp / "installation.json")


def folder(robot: str) -> Path:
    return tmp / "state" / "host" / f"{robot}-mujoco"


def host_json(robot: str) -> dict:
    d = {"host": 1, "kind": "mujoco", "robot": robot, "state": str(tmp / "sim" / robot), "gate_program": "ev3-gate", "gate": "127.0.0.1:18001", "truth_port": 18000,
         "project": str(REPO / "robots" / "nxt-shooterbot"), "scene": str(REPO / "scenes" / "apartment" / "scene.json"), "start": [0, 2, 1.57]}
    return {**d, "image": True} if robot not in ("k2", "k4") else d


def image_socket(robot: str) -> Path:
    return tmp / "sim" / robot / f"{robot}-image.sock"


class Driver:
    """No simulator: what a `mujoco` `up` gives the service, the host's own description and the truth token."""

    def __init__(self):
        self.calls = []

    def up(self, job):
        self.calls.append(("up", job.robot))
        return Running({"gate": "127.0.0.1:18001", "truth": "127.0.0.1:18000"}, host_json(job.robot), None, "handle", truth_token="tok-" + job.robot)

    def place(self, job, running, start, scene):
        self.calls.append(("place", job.robot))
        return running

    def down(self, job, running):
        self.calls.append(("down", job.robot))
        terminate(job.state / "gate.pid", "w3-gate", 2.0)

    def refuses_place(self, job, start):
        return None

    def restore(self, job):
        return Running({"gate": "127.0.0.1:18001", "truth": "127.0.0.1:18000"}, host_json(job.robot), None, "restored", truth_token="tok-" + job.robot)

    def programs(self, job, running):
        return [(job.state / "gate.pid", "w3-gate")]


class Referee:
    """What the real referee does first: reads its row from the service. It records what the row said of `face` and `image`, and whether the image socket answered then."""

    def __init__(self):
        self.seen = {}

    def start(self, job, running):
        row = next(e for e in call(self.url + "/environments")["environments"] if e["robot"] == job.robot)
        self.seen[job.robot] = (row.get("face"), row.get("image"), hello(image_socket(job.robot)))
        return "127.0.0.1:9"

    def stop(self, job):
        pass


def stand_in_gate(robot: str) -> None:
    folder(robot).mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen(["bash", "-c", "exec -a 'w3-gate' sleep 300"], start_new_session=True)
    spawned.append(p)
    (folder(robot) / "gate.pid").write_text(str(p.pid))


stubs = tmp / "stubs"
stubs.mkdir()


def stub(name: str, body: str) -> Path:
    p = stubs / name
    p.write_text(f"#!{sys.executable}\n{body}\n")
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return p


# a stand-in for `outpost-runner image-face --robot R --host-service URL`: reads its host from the service's row as the real one does, answers the image face's hello and a frame on the host's image socket
# (BLIND_FRAME in the environment makes it answer `unavailable` / `render_failed` to camera.image, as a face whose gate cannot render does)
OK = stub("outpost-runner", """
import json, os, socketserver, sys, urllib.request
from pathlib import Path
import outpost_host
from runfile.navcontract import CAMERA_CONTRACT
args = sys.argv[1:]
assert args[0] == "image-face", args
robot, url = args[args.index("--robot") + 1], args[args.index("--host-service") + 1]
row = next(e for e in json.load(urllib.request.urlopen(url + "/environments"))["environments"] if e["robot"] == robot)
host = outpost_host.parse(row["host_json"], Path(url))
path = outpost_host.socket(host, "image")
path.parent.mkdir(parents=True, exist_ok=True)
path.unlink(missing_ok=True)
Path(os.environ["IMF_SEEN"]).joinpath(robot + ".token").write_text(os.environ.get("OUTPOST_TRUTH_TOKEN", "") + "|" + os.environ.get("OUTPOST_INSTALLATION", ""))
blind = robot == "k7"
class H(socketserver.StreamRequestHandler):
    def handle(self):
        for line in self.rfile:
            req = json.loads(line)
            if req["method"] == "camera.image":
                result = {"status": "unavailable", "reason": "render_failed"} if blind else {"status": "answer", "frame": {}, "depth": {}, "intrinsics": {}}
            else:
                result = {"name": "sim-image-face", "version": 1, "contract": CAMERA_CONTRACT, "methods": ["camera.image"]}
            self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}) + "\\n").encode())
class S(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
S(str(path), H).serve_forever()
""")
FAIL = stub("outpost-runner-fail", "import sys\nprint('outpost-runner image-face: cannot serve the image: truth port refused', file=sys.stderr)\nraise SystemExit(1)")
HANG = stub("outpost-runner-hang", "import time\ntime.sleep(300)")
(tmp / "seen").mkdir()
os.environ["IMF_SEEN"] = str(tmp / "seen")


def start(face, image_face, driver=None, referee=None, say=None):
    svc = service.Service(inst, {"mujoco": driver or Driver()}, referee, "127.0.0.1:0", None, say=say or (lambda m: None), face=face, image_face=image_face)
    threading.Thread(target=svc.serve, daemon=True).start()
    while svc.server is None:
        time.sleep(0.01)
    url = f"http://127.0.0.1:{svc.port}"
    for f in (face, image_face):
        if f is not None:
            f.host_url = url
    if referee is not None:
        referee.url = url
    return svc, url


def call(url, body=None):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method="POST" if body is not None else "GET", headers={"Content-Type": "application/json"})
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
    """The image face's hello on a Unix socket: (contract, methods), or None."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(3)
            s.connect(str(path))
            s.sendall(b'{"jsonrpc": "2.0", "id": 1, "method": "hello", "params": {}}\n')
            r = json.loads(s.makefile().readline())["result"]
            return r["contract"], r["methods"]
    except (OSError, ValueError, KeyError):
        return None


def alive(pid: int) -> bool:
    cmd = command_of(pid)
    return bool(cmd) and "<defunct>" not in cmd


def pid_of(robot: str, name: str = "image-face") -> int:
    return int((folder(robot) / f"{name}.pid").read_text())


# ---- no kit, no truth, a real entry, a host with no image socket: nothing is started, and every answer is what a service with no image face gives ----------------------------------
plain, plain_url = start(Face(program=OK), None)
with_image, with_url = start(Face(program=OK), ImageFace(program=OK))
for robot in ("k2", "k3", "k4"):         # no kit in the profile; a kit but a referee that reads no truth; a kit but a host with no image socket
    a, b = up(plain_url, robot), up(with_url, robot)
    check(f"{robot}: its /status row is the one a service with no image face gives, byte for byte", json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), (a, b))
    check(f"{robot}: ... and so is its /environments row (no `image` key, no `face`)", json.dumps(row(plain_url, robot), sort_keys=True) == json.dumps(row(with_url, robot), sort_keys=True)
          and "image" not in row(with_url, robot) and "face" not in row(with_url, robot), row(with_url, robot))
    check(f"{robot}: ... no image-face file, pid file or process is left in its folder, and no image socket is made", not list(folder(robot).glob("image-face*"))
          and not image_socket(robot).exists(), sorted(p.name for p in folder(robot).iterdir()))
    check(f"{robot}: ... and its up record says nothing of an image face", "image" not in json.loads((folder(robot) / "up.json").read_text()), (folder(robot) / "up.json").read_text())
    down(plain_url, robot)
    down(with_url, robot)
plain.shutdown()
with_image.shutdown()
job = Job("k1", "real", inst.environments[0], inst, folder("k1"))
check("a `real` entry is never given an image face, whatever its registration says", ImageFace(program=OK).start(job, Running({"gate": "x"}, host_json("k1"))) is None
      and not list(folder("k1").glob("image-face*")))

# ---- a kit: up starts the image face before the referee; the camera face is not started in its place; down stops it ---------------------------------------------------------
drv, said, ref = Driver(), [], Referee()
svc, url = start(Face(program=OK), ImageFace(program=OK), drv, ref, said.append)
st = up(url, "k1")
check("a kit in the profile: up brings the robot up", st["state"] == "up", st)
r = row(url, "k1")
check("/environments gives the image socket under `image`, and no `face` (a referee hands `face` to its navigator as --camera)", r.get("image") == {"socket": str(image_socket("k1"))} and "face" not in r, r)
check("... the host's description carries `image` and no camera socket exists for it", r["host_json"].get("image") is True and not (tmp / "sim" / "k1" / "k1-camera.sock").exists())
check("... the referee, started after it, reads it in its row and finds the socket answering hello: the camera contract, methods camera.image", ref.seen.get("k1") == (None, {"socket": str(image_socket("k1"))}, (CAMERA_CONTRACT, ["camera.image"])), ref.seen)
pid = pid_of("k1")
cmd = (command_of(pid) or "").replace(str(stubs) + "/", "")
check("its pid file is image-face.pid and its log image-face.log in the entry's folder, the command `outpost-runner image-face --robot R --host-service URL`",
      f"outpost-runner image-face --robot k1 --host-service {url}" in cmd and (folder("k1") / "image-face.log").exists(), cmd)
check("the camera face did not start for it (the host has no camera socket): no face.pid", not (folder("k1") / "face.pid").exists(), sorted(p.name for p in folder("k1").iterdir()))
token = (tmp / "seen" / "k1.token").read_text()
check("the image face is given the truth token by environment (it renders through the truth read) and the installation's file", token.split("|")[0] == "tok-k1" and token.split("|")[1] == str(inst.source), token)
check("the record that lets a restarted service adopt names the image socket", json.loads((folder("k1") / "up.json").read_text()).get("image") == {"socket": str(image_socket("k1"))},
      (folder("k1") / "up.json").read_text())
Face(program=OK).stop(Job("k1", "mujoco", inst.environments[0], inst, folder("k1")))
check("the camera face's stop never touches the image face (they name their programs apart)", alive(pid) and hello(image_socket("k1")) is not None)

st = call(url + "/place", {"robot": "k1", "start": [0, 2.3, 1.57]})
wait(lambda: call(url + "/status")["robots"]["k1"]["state"] == "up")
check("a place with the image face running leaves it running: the same pid, the same socket, still answering", ("place", "k1") in drv.calls and alive(pid) and pid_of("k1") == pid
      and hello(image_socket("k1")) == (CAMERA_CONTRACT, ["camera.image"]) and row(url, "k1").get("image") == {"socket": str(image_socket("k1"))}, (st, drv.calls))
check("down answers and takes the robot down", down(url, "k1"))
check("... the image face's process is gone", wait(lambda: not alive(pid), 15), command_of(pid))
check("... its pid file is gone, and the row has no `image`", not (folder("k1") / "image-face.pid").exists() and "image" not in row(url, "k1"), sorted(p.name for p in folder("k1").iterdir()))

# ---- an image face that cannot start fails the up, with its line ---------------------------------------------------------------------------------------------------------------------
drv2 = Driver()
svc2, url2 = start(None, ImageFace(program=FAIL), drv2)
t0 = time.monotonic()
st = up(url2, "k5")
check("an image face that exits 1 fails the up at once, with the line it printed", st["state"] == "failed" and "cannot serve the image: truth port refused" in st.get("reason", "")
      and "exited 1" in st["reason"] and time.monotonic() - t0 < 20, st)
check("... the robot's driver was taken down, and nothing of the image face is left", ("down", "k5") in drv2.calls and not (folder("k5") / "image-face.pid").exists(), sorted(p.name for p in folder("k5").iterdir()))
svc2.shutdown()
svc2, url2 = start(None, ImageFace(program=HANG, ready_s=1.5))
st = up(url2, "k6")
check("an image face that never answers fails the up at the bound, and is stopped", st["state"] == "failed" and "within 1.5 s" in st.get("reason", "") and not (folder("k6") / "image-face.pid").exists(), st)
svc2.shutdown()

svc2, url2 = start(None, ImageFace(program=OK), Driver())
st = up(url2, "k7")
check("a face that answers hello but gives no frame (its gate cannot render) fails the up, with the reason, and the robot is taken down with it (a camera that was asked for and is blind is no working robot)",
      st["state"] == "failed" and "gives no frame" in st.get("reason", "") and "render_failed" in st["reason"] and not (folder("k7") / "image-face.pid").exists(), st)
svc2.shutdown()

# ---- adoption (a service with no referee: the stand-in referee has no process to adopt) ----------------------------------------------------------------------------------------------
svc.shutdown()
svc, url = start(Face(program=OK), ImageFace(program=OK))
stand_in_gate("k1")
st = up(url, "k1")
pid = pid_of("k1")
first = row(url, "k1")["image"]
svc.shutdown(bring_down=False)          # the end that takes nothing down: what a SIGKILL leaves
check("a service that left without taking its robot down leaves the image face running", alive(pid) and hello(image_socket("k1")) is not None)
svc3 = service.Service(inst, {"mujoco": Driver()}, None, "127.0.0.1:0", None, say=lambda m: None, face=Face(program=OK), image_face=ImageFace(program=OK))
svc3.adopt()
threading.Thread(target=svc3.serve, daemon=True).start()
while svc3.server is None:
    time.sleep(0.01)
url3 = f"http://127.0.0.1:{svc3.port}"
check("the next service adopts the entry: up, with the same image face (same pid, same socket)", call(url3 + "/status")["robots"]["k1"]["state"] == "up" and row(url3, "k1").get("image") == first
      and alive(pid) and pid_of("k1") == pid, (call(url3 + "/status")["robots"]["k1"], row(url3, "k1")))
check("an adopted entry is taken down like any other: the image face goes, with its pid file", down(url3, "k1") and wait(lambda: not alive(pid), 15) and not (folder("k1") / "image-face.pid").exists())
svc3.shutdown()
svc, url = start(Face(program=OK), ImageFace(program=OK))
stand_in_gate("k1")
up(url, "k1")
pid = pid_of("k1")
svc.shutdown(bring_down=False)
os.kill(pid, signal.SIGKILL)
wait(lambda: not alive(pid), 10)
stand_in_gate("k1")
svc4 = service.Service(inst, {"mujoco": Driver()}, None, "127.0.0.1:0", None, say=lambda m: None, face=Face(program=OK), image_face=ImageFace(program=OK))
svc4.adopt()
check("with the image face gone, the entry is not adopted: its /status is down", svc4.status()["robots"]["k1"] == {"state": "down"}, svc4.status()["robots"]["k1"])
check("... and no program of it is left", not (folder("k1") / "image-face.pid").exists() and not (folder("k1") / "gate.pid").exists(), sorted(p.name for p in folder("k1").iterdir()))

# ---- a placement restarts the gate program, never the image face: its socket stays (RFC-0053 c9, found by the zero-cost run of 2026-12-26) -----------------------------------------------
from outpost_host import host as H, mujoco as MJ
mj = H.parse(host_json("k9"), tmp / "host.json")
(tmp / "sim" / "k9").mkdir(parents=True, exist_ok=True)
face_socket = socket.socket(socket.AF_UNIX)
face_socket.bind(str(image_socket("k9")))
face_socket.listen(1)
MJ.stop(mj)         # what `reset` (a placement) does first
check("the gate program's stop, which every placement runs, leaves the image face's socket in place: the face outlives a placement, and the perception process reaches it after one", image_socket("k9").exists())
MJ.down(mj)
check("a `down` of the host removes it (the face is stopped by the service first, and its socket is stale)", not image_socket("k9").exists())
face_socket.close()

print()
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all passed")
