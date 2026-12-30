"""The host service starts the perception process (RFC-0053 3.3, 3.5 step c5): `outpost-perception serve`, a program of the service's, after the face and before the referee, for a simulated robot whose
profile (in the simulator's variant) has a `perception` sensor, and by nothing of the service's for every other robot (the vanilla ones: their rows and files are what a service with no perception gives,
byte for byte). Its environment is a replacement, not a merge: it holds no installation path, no token, no other segment's key file, and the vision key file's path. A process that cannot start does not
fail the robot: the row says `failed` and the reason. It is stopped first at `down`, adopted by the next service, and left to nobody else.
Real processes and real HTTP on free loopback ports, a stand-in driver and a stand-in `outpost-perception` that binds a control seam and answers hello: no simulator, no model. What the real program does
is apps/perception/tests/test_serve.py's.
Run: cd libs/simhost && uv run python tests/test_perception.py"""

import atexit
import json
import os
import shutil
import signal
import stat
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from outpost_host import lock, service
from outpost_host.perception import Perception
from outpost_host.service import Job, Running
from outpost_host.simulator import command_of, terminate
from runfile import installation
from runfile.scratch import scratch_root

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="pc-", dir=scratch_root()))
os.environ[lock.ENV] = str(tmp / "sim.lock")
os.environ.pop(lock.HELD, None)
CANARIES = {"OUTPOST_INSTALLATION": str(tmp / "installation.json"), "OUTPOST_TRUTH_TOKEN": "t-canary", "OUTPOST_HOST_TOKEN": "h-canary", "OUTPOST_SENSOR_TOKEN": "s-canary",
            "OUTPOST_MODELGATE_KEY_FILE_LANGUAGE": "/x/language", "OUTPOST_MODELGATE_KEY_FILE_PLANNING": "/x/planning", "OPENAI_API_KEY": "sk-canary"}
VISION = "/x/vision-key"                    # the installation's gateway.key_file
os.environ.update(CANARIES)
os.environ["OUTPOST_MODELGATE_KEY_FILE_VISION"] = "/x/service-env-key"      # the service's own: not read
spawned = []


def cleanup():
    for p in spawned:
        try:
            p.kill()
        except OSError:
            pass
    for pid_file in (tmp / "state").glob("host/*/outpost-perception-*.pid"):      # a process a failed check left running
        try:
            os.kill(int(pid_file.read_text()), signal.SIGKILL)
        except (OSError, ValueError):
            pass
    shutil.rmtree(tmp, True)


atexit.register(cleanup)

REPO = Path(__file__).resolve().parents[3]
FIXTURE = REPO / "apps" / "perception" / "tests" / "fixtures" / "ev3-base-oak.profile.json"
robots = tmp / "robots"
REG = {"registration": 1, "profile": "profile.json", "status": "active", "environments": {"mujoco": {"status": "draft"}}}
NAMES = ("p1", "p2", "p3", "p4", "p5", "p6", "p7", "p8", "p9")      # p1 perceives; p2 is vanilla (the EV3 base); p3's process fails to start; p4's never answers; p5 is adopted; p6 perceives on a duck host (no image socket); p7 on a host with no truth; p8's profile names no `model`, p9's names one the gateway block lacks


def register(name: str) -> str:
    folder = robots / name
    folder.mkdir(parents=True, exist_ok=True)
    text = (REPO / "robots" / "ev3-base" / "profile.json").read_text() if name == "p2" else FIXTURE.read_text()
    if name in ("p8", "p9"):
        doc = json.loads(text)
        if name == "p8":
            del doc["variants"]["sim"]["sensors"]["perception"]["model"]
            del doc["variants"]["sim"]["sensors"]["perception"]["provenance"]["model"]
        else:
            doc["variants"]["sim"]["sensors"]["perception"]["model"] = "robot-nope"
        text = json.dumps(doc)
    if name == "p1":        # a model for the live picture, beside the goal's
        doc = json.loads(text)
        doc["variants"]["sim"]["sensors"]["perception"].update(look_model="robot-vlm", look_coords="yx1000")
        doc["variants"]["sim"]["sensors"]["perception"]["provenance"]["look_model"] = "chosen"
        text = json.dumps(doc)
    (folder / "profile.json").write_text(text)
    (folder / "registration.json").write_text(json.dumps({**REG, "name": name}))
    return str(folder / "registration.json")


d = {"installation": 1, "state": str(tmp / "state"), "robots": {n: {"registration": register(n)} for n in NAMES},
     "environments": [{"robot": r, "environment": "mujoco", "host": "http://127.0.0.1:8050"} for r in NAMES]}
GATEWAY = {"base_url": "http://127.0.0.1:4000/v1", "key_file": VISION, "aliases": {"robot-vlm": "xy1000", "robot-er2": "yx1000"}}
inst = installation.parse({**d, "gateway": GATEWAY}, tmp / "installation.json")
faked = installation.parse({**d, "gateway": {**GATEWAY, "stand_in": True}}, tmp / "installation.json")      # its gateway is a test's fake, and says so
bare = installation.parse(d, tmp / "installation.json")         # the same lab with no `gateway` block


def folder(robot: str) -> Path:
    return tmp / "state" / "host" / f"{robot}-mujoco"


def image_socket(robot: str) -> Path:
    return tmp / "sim" / robot / f"{robot}-image.sock"


def host_json(robot: str) -> dict:
    if robot == "p6":
        return {"host": 1, "kind": "pollen-duck-sim", "robot": "duck-a", "pollen": {"microduck": "/m", "microduck_rl": "/r"}, "state": str(tmp / "sim" / robot), "truth_port": 7000, "cargo_bin": "/c"}
    return {"host": 1, "kind": "mujoco", "robot": robot, "state": str(tmp / "sim" / robot), "gate_program": "ev3-gate", "gate": "127.0.0.1:8001", "truth_port": 8000,
            "project": str(REPO / "robots" / "nxt-shooterbot"), "scene": str(tmp / "scene.json"), "start": [0, 0, 0], "model": str(tmp / "robot.xml"),
            **({} if robot == "p2" else {"image": True})}       # a host whose robot declares a depth camera the gate renders has the image socket (RFC-0039 R5); p2, the vanilla EV3, has none


class Driver:
    """No simulator: what a MuJoCo `up` gives the service, a gate address and the host's own description. `restore` and `programs` are adoption's."""

    def __init__(self):
        self.calls, self.held = [], []

    def up(self, job):
        self.calls.append(("up", job.robot))
        self.held.append(lock.status().get("held"))
        return Running({"gate": "127.0.0.1:8001", "truth": "127.0.0.1:8000"}, host_json(job.robot), None, "handle")

    def place(self, job, running, start, scene):
        self.calls.append(("place", job.robot))
        return running

    def down(self, job, running):
        self.calls.append(("down", job.robot))
        terminate(job.state / "gate.pid", "w3-gate", 2.0)

    def refuses_place(self, job, start):
        return None

    def restore(self, job):
        return Running({"gate": "127.0.0.1:8001", "truth": "127.0.0.1:8000"}, host_json(job.robot), None, "restored")

    def programs(self, job, running):
        return [(job.state / "gate.pid", "w3-gate")]


class Referee:
    """What the real referee does first: reads its row from the service, and records what the row said about the perception process and whether its control seam answered at that moment."""

    def __init__(self):
        self.seen = {}

    def start(self, job, running):
        row = next(e for e in call(self.url + "/environments")["environments"] if e["robot"] == job.robot)
        per = row.get("perception")
        self.seen[job.robot] = (per, bool(per and per.get("control") and hello(per["control"])))
        return "127.0.0.1:9"

    def stop(self, job):
        pass


def stand_in_gate(robot: str) -> None:
    folder(robot).mkdir(parents=True, exist_ok=True)
    import subprocess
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


# a stand-in for `outpost-perception serve ...`: binds a control seam on loopback, answers hello as the program does, writes its address file whole; keeps its argv and its environment where the test can read them
OK = stub("outpost-perception", """
import json, os, socketserver, sys, threading
from pathlib import Path
args = sys.argv[1:]
assert args[0] == "serve", args
pairs = [a for a in args[1:] if a not in ("--stand-in", "--free")]
opt = {pairs[i]: pairs[i + 1] for i in range(0, len(pairs), 2)}
Path(opt["--state"]).mkdir(parents=True, exist_ok=True)
Path(opt["--state"], "argv.json").write_text(json.dumps(args))
class H(socketserver.StreamRequestHandler):
    def handle(self):
        for line in self.rfile:
            req = json.loads(line)
            self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": {"protocol": "outpost-perception", "contract": 1, "version": "0"}}) + "\\n").encode())
class S(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
srv = S(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = Path(opt["--address-file"] + ".tmp")
tmp.write_text(json.dumps({"name": opt["--name"], "pid": os.getpid(), "control": f"127.0.0.1:{srv.server_address[1]}", "contract": 1, "image": opt["--image-socket"], "navigator_socket": opt["--navigator-socket"],
                           "recordings_dir": str(Path(opt["--state"]) / "recordings")}))
tmp.replace(opt["--address-file"])
threading.Event().wait()
""")
FAIL = stub("outpost-perception-fail", "import sys\nprint('outpost-perception: the image socket did not answer', file=sys.stderr)\nraise SystemExit(2)")
HANG = stub("outpost-perception-hang", "import time\ntime.sleep(300)")


def start(perception, driver=None, referee=None, say=None, lab=None):
    svc = service.Service(lab or inst, {"mujoco": driver or Driver()}, referee, "127.0.0.1:0", None, say=say or (lambda m: None), perception=perception)
    threading.Thread(target=svc.serve, daemon=True).start()
    while svc.server is None:
        time.sleep(0.01)
    url = f"http://127.0.0.1:{svc.port}"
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


def hello(address: str):
    import socket
    host, _, port = address.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), timeout=3) as s:
            s.sendall(b'{"jsonrpc": "2.0", "id": 1, "method": "hello", "params": {}}\n')
            return json.loads(s.makefile().readline())["result"]["protocol"] == "outpost-perception"
    except (OSError, ValueError, KeyError):
        return False


def alive(pid: int) -> bool:
    cmd = command_of(pid)
    return bool(cmd) and "<defunct>" not in cmd


def pid_of(robot: str) -> int:
    return int((folder(robot) / f"outpost-perception-{robot}.pid").read_text())


# ---- a vanilla robot: nothing is started, and every answer is what a service with no perception gives, byte for byte --------------------------------------------------------------
plain, plain_url = start(None)
with_per, with_url = start(Perception(program=OK))
a, b = up(plain_url, "p2"), up(with_url, "p2")
check("p2 (the EV3 base, no perception sensor): its /status row is the one a service with no perception gives, byte for byte", json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), (a, b))
check("... and so is its /environments row (no `perception` key)", json.dumps(row(plain_url, "p2"), sort_keys=True) == json.dumps(row(with_url, "p2"), sort_keys=True) and "perception" not in row(with_url, "p2"))
check("... no file of it is left in its folder, and its up record says nothing of it", not list(folder("p2").glob("outpost-perception*")) and not (folder("p2") / "perception").exists()
      and "perception" not in json.loads((folder("p2") / "up.json").read_text()), sorted(p.name for p in folder("p2").iterdir()))
down(plain_url, "p2")
down(with_url, "p2")
plain.shutdown()
with_per.shutdown()

job = Job("p1", "real", inst.environments[0], inst, folder("p1"))
check("a `real` entry is never given a perception process (ADR-0028 decision 6)", Perception(program=OK).start(job, Running({"gate": "x"}, host_json("p1"))) is None and not list(folder("p1").glob("outpost-perception*")))

# ---- a perceiving robot: up starts it after the face and before the referee, with its own environment; down stops it ---------------------------------------------------------
drv, said, ref = Driver(), [], Referee()
svc, url = start(Perception(program=OK), drv, ref, said.append)
st = up(url, "p1")
check("a perception sensor in the sim profile: up brings the robot up", st["state"] == "up", (st, said))
r = row(url, "p1")
per = r.get("perception")
check("/environments gives it under its own key: the image socket the host names, its control seam, its recordings folder, its pid", per is not None and per["socket"] == str(image_socket("p1"))
      and per["control"].startswith("127.0.0.1:") and per["recordings_dir"] == str(folder("p1") / "perception" / "recordings") and per["pid"] == pid_of("p1"), r)
check("... and the socket it serves the navigator, beside the image socket and never the same one (RFC-0058 a2)", per is not None and per.get("navigator_socket") == str(image_socket("p1").with_name("p1-perception.sock"))
      and per["navigator_socket"] != per["socket"], per)
check("... the referee, started after it, reads that row and finds its control seam answering", ref.seen.get("p1") == (per, True), ref.seen)
check("... the row has no `sensors` for it: the one reader's key is the reader's", "sensors" not in r and "perception" not in call(url + "/status")["robots"]["p1"], r)
pid = pid_of("p1")
args = json.loads((folder("p1") / "perception" / "argv.json").read_text())
check("it is given its profile, the image socket and the gateway block's three values as arguments, no installation: `serve --profile P --image-socket S --state D --address-file F --name N --gateway-base U --model A --coords C`",
      args[0] == "serve" and set(args[1::2]) == {"--profile", "--image-socket", "--navigator-socket", "--state", "--address-file", "--name", "--gateway-base", "--model", "--coords"} and args[args.index("--image-socket") + 1] == str(image_socket("p1"))
      and args[args.index("--profile") + 1].endswith("p1/profile.json") and not any("installation" in x for x in args), args)
check("... the base is the block's, the model the alias the profile names (`robot-er2`, the block's second) with that alias's convention, never the first alias", args[args.index("--gateway-base") + 1] == GATEWAY["base_url"]
      and args[args.index("--model") + 1] == "robot-er2" and args[args.index("--coords") + 1] == "yx1000", args)
env = dict(line.split("=", 1) for line in Path(f"/proc/{pid}/environ").read_text().split("\0") if "=" in line)
check("its environment is a replacement: none of the navigator's denylist (the installation, the truth's, the host service's, the sensor reader's token), no other segment's key file, no API key",
      not (set(env) & set(CANARIES)), sorted(set(env) & set(CANARIES)))
check("... the vision key file's path is the installation's gateway.key_file, not the service's own variable, and it is a path; the interpreter's names are too", env.get("OUTPOST_MODELGATE_KEY_FILE_VISION") == VISION and "PATH" in env and "HOME" in env)
check("... and the machine lock's claim is not passed on (replace, not merge)", lock.HELD not in env and drv.held == [True])
check("the record that lets a restarted service adopt names the address file, and no secret", json.loads((folder("p1") / "up.json").read_text()).get("perception") == {"name": "p1", "address_file": str(folder("p1") / "outpost-perception.address.json")},
      (folder("p1") / "up.json").read_text())
call(url + "/place", {"robot": "p1", "start": [0, 2.3, 1.57]})
wait(lambda: call(url + "/status")["robots"]["p1"]["state"] == "up")
check("a place leaves it running: the same pid, the same row", ("place", "p1") in drv.calls and alive(pid) and pid_of("p1") == pid and row(url, "p1").get("perception") == per)
check("down answers and takes the robot down", down(url, "p1"))
check("... the process is gone, with its pid file and its address file, and the row has none", wait(lambda: not alive(pid), 15) and not (folder("p1") / f"outpost-perception-p1.pid").exists()
      and not (folder("p1") / "outpost-perception.address.json").exists() and "perception" not in row(url, "p1"), sorted(p.name for p in folder("p1").iterdir()))

# ---- a process that cannot start does not fail the robot: the row says so --------------------------------------------------------------------------------------------------
svc2, url2 = start(Perception(program=FAIL), Driver(), Referee(), said.append)
st = up(url2, "p3")
r = row(url2, "p3")
check("a process that exits 2 leaves the robot UP, and its row says failed, with the line it printed", st["state"] == "up" and r["perception"]["state"] == "failed"
      and "the image socket did not answer" in r["perception"]["reason"] and "exited 2" in r["perception"]["reason"], (st, r.get("perception")))
check("... the failure is kept in the record, so it survives a restart of the service", json.loads((folder("p3") / "up.json").read_text())["perception"]["failed"], (folder("p3") / "up.json").read_text())
check("... and no process, pid file or address file is left", not (folder("p3") / "outpost-perception-p3.pid").exists() or not alive(int((folder("p3") / "outpost-perception-p3.pid").read_text())))
svc2.shutdown()
svc2, url2 = start(Perception(program=HANG, ready_s=1.5), Driver(), None, said.append)
st = up(url2, "p4")
check("a process that never answers is a failed row at the bound, and is stopped; the robot is up", st["state"] == "up" and "within 1.5 s" in row(url2, "p4")["perception"]["reason"], row(url2, "p4"))
svc2.shutdown()
svc2, url2 = start(Perception(program=OK), Driver(), None, said.append)
st = up(url2, "p6")
check("a profile that names perception on a host with no image socket (the duck's) is a failed row that says why, never a goal with no model", st["state"] == "up"
      and row(url2, "p6")["perception"]["state"] == "failed" and "image socket" in row(url2, "p6")["perception"]["reason"], row(url2, "p6"))
svc2.shutdown()

svc2 = service.Service(bare, {"mujoco": Driver()}, None, "127.0.0.1:0", None, say=lambda m: None, perception=Perception(program=OK))
threading.Thread(target=svc2.serve, daemon=True).start()
while svc2.server is None:
    time.sleep(0.01)
url2 = f"http://127.0.0.1:{svc2.port}"
st = up(url2, "p1")
r = row(url2, "p1")["perception"]
check("an installation with no `gateway` block: the robot is up and the row says off, with the reason naming the block; no process is started", st["state"] == "up" and r["state"] == "off" and "gateway" in r["reason"]
      and "control" not in r and not list(folder("p1").glob("outpost-perception*.pid")), (st, r))
check("... the off row is kept in the record, so it survives a restart of the service", json.loads((folder("p1") / "up.json").read_text())["perception"] == {"name": "p1", "off": r["reason"]},
      (folder("p1") / "up.json").read_text())
check("... and it is not a failure: `failure` is None, `off` is the reason", Perception().failure(r) is None and Perception().off(r) == r["reason"])
down(url2, "p1")
svc2.shutdown()

svc2, url2 = start(Perception(program=OK), Driver(), None, said.append)
st, st9 = up(url2, "p8"), up(url2, "p9")
r8, r9 = row(url2, "p8")["perception"], row(url2, "p9")["perception"]
check("a profile that names no `model`: the row is off, naming the missing key and the block's aliases; no process is started, and no other model is asked", st["state"] == "up" and r8["state"] == "off"
      and "model" in r8["reason"] and "robot-vlm" in r8["reason"] and "robot-er2" in r8["reason"] and not list(folder("p8").glob("outpost-perception*.pid")), (st, r8))
check("a profile whose `model` is not one of the block's aliases: the row is off, naming that alias and the known ones; no process is started", st9["state"] == "up" and r9["state"] == "off"
      and "robot-nope" in r9["reason"] and "robot-vlm" in r9["reason"] and "robot-er2" in r9["reason"] and not list(folder("p9").glob("outpost-perception*.pid")), (st9, r9))
down(url2, "p8")
down(url2, "p9")
svc2.shutdown()

svc2, url2 = start(Perception(program=OK, keep_frames=True))
st = up(url2, "p1")
kept = json.loads((folder("p1") / "perception" / "argv.json").read_text())
check("a service started with keep_frames gives the process `--keep-frames <entry>/perception/frames` (a diagnostic, not a robot value); the default gave none", st["state"] == "up"
      and kept[kept.index("--keep-frames") + 1] == str(folder("p1") / "perception" / "frames"), kept)
down(url2, "p1")
svc2.shutdown()

free = installation.parse({**d, "gateway": {**GATEWAY, "free": ["robot-er2"]}}, tmp / "installation.json")
other = installation.parse({**d, "gateway": {**GATEWAY, "free": ["robot-vlm"]}}, tmp / "installation.json")
for lab, given in ((free, True), (other, False)):
    svc2, url2 = start(Perception(program=OK), lab=lab)
    st = up(url2, "p1")
    said = json.loads((folder("p1") / "perception" / "argv.json").read_text())
    check(f"the model for the live picture is given only when the installation says it is free: {'not here' if given else 'here'}",
          ("--look-model" in said) == (not given) and (given or said[said.index("--look-model") + 1:said.index("--look-model") + 4] == ["robot-vlm", "--look-coords", "yx1000"]), said)
    check(f"`gateway.free` {'names this model: the process is given `--free`' if given else 'names another model: it is not'}", st["state"] == "up" and ("--free" in said) == given, said)
    down(url2, "p1")
    svc2.shutdown()

svc2, url2 = start(Perception(program=OK), lab=faked)
st = up(url2, "p1")
said_so = json.loads((folder("p1") / "perception" / "argv.json").read_text())
check("a gateway block that says `stand_in` gives the process `--stand-in`, so its recordings are never labelled live; the default gave none", st["state"] == "up" and "--stand-in" in said_so
      and "--stand-in" not in args and "--stand-in" not in kept, said_so)
down(url2, "p1")
svc2.shutdown()

# ---- adoption --------------------------------------------------------------------------------------------------------------------------------------------------------------
svc.shutdown()
svc, url = start(Perception(program=OK))
stand_in_gate("p5")
st = up(url, "p5")
pid = pid_of("p5")
first = row(url, "p5")["perception"]
svc.shutdown(bring_down=False)          # the end that takes nothing down: what a SIGKILL leaves
check("a service that left without taking its robot down leaves the process running", alive(pid) and hello(first["control"]))
drv3, said3 = Driver(), []
svc3 = service.Service(inst, {"mujoco": drv3}, None, "127.0.0.1:0", None, say=said3.append, perception=Perception(program=OK))
svc3.adopt()
threading.Thread(target=svc3.serve, daemon=True).start()
while svc3.server is None:
    time.sleep(0.01)
url3 = f"http://127.0.0.1:{svc3.port}"
check("the next service adopts the entry: up, with the same process (same pid, same row)", call(url3 + "/status")["robots"]["p5"]["state"] == "up" and row(url3, "p5").get("perception") == first
      and alive(pid) and pid_of("p5") == pid, (call(url3 + "/status")["robots"]["p5"], said3))
check("an adopted entry is taken down like any other: the process goes, with its pid file", down(url3, "p5") and wait(lambda: not alive(pid), 15) and not (folder("p5") / "outpost-perception-p5.pid").exists())
call(url3 + "/up", {"robot": "p5", "environment": "mujoco", "scene": {"id": "w"}})
wait(lambda: call(url3 + "/status")["robots"]["p5"]["state"] == "up")
pid = pid_of("p5")
svc3.shutdown(bring_down=False)
os.kill(pid, signal.SIGKILL)
wait(lambda: not alive(pid), 10)
stand_in_gate("p5")
svc4 = service.Service(inst, {"mujoco": Driver()}, None, "127.0.0.1:0", None, say=lambda m: None, perception=Perception(program=OK))
svc4.adopt()
check("with the process gone, the entry is not adopted: its /status is down", svc4.status()["robots"]["p5"] == {"state": "down"}, svc4.status()["robots"]["p5"])
check("... and no program of it is left", not (folder("p5") / "outpost-perception-p5.pid").exists() and not (folder("p5") / "gate.pid").exists(), sorted(p.name for p in folder("p5").iterdir()))

print()
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all passed")
