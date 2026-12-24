"""The host service starts one sensor reader for a robot whose profile names LEGO sensor pages (`driver` lego), real or simulated, with the robot's gate as its device
(ADR-0042's amendment of 2026-12-23: defaults chosen by the agent, open for the operator to change). Real processes on free loopback ports; the robot's gate is a stand-in
that answers hello, gate.who and robot.state; the reader is libs/sensor's own program (`cd libs/sensor && uv sync --frozen`). No simulator, no brick.
Run: cd libs/simhost && uv run python tests/test_reader_gate.py"""

import atexit
import json
import os
import shutil
import signal
import socket
import socketserver
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from outpost_host import lock, reader, service, simulator
from outpost_host.reader import Reader
from outpost_host.service import Running
from outpost_host.simulator import terminate
from runfile import installation
from runfile.scratch import scratch_root

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
if not (REPO / "libs" / "sensor" / ".venv" / "bin" / "outpost-sensor").exists():
    raise SystemExit("FAIL libs/sensor is not built: cd libs/sensor && uv sync --frozen")
tmp = Path(tempfile.mkdtemp(prefix="rg-", dir=scratch_root()))
os.environ[lock.ENV] = str(tmp / "sim.lock")
os.environ.pop(lock.HELD, None)


def cleanup():
    for pid_file in (tmp / "state").glob("host/*/outpost-sensor-*.pid"):
        try:
            os.kill(int(pid_file.read_text()), signal.SIGKILL)
        except (OSError, ValueError):
            pass
    shutil.rmtree(tmp, True)


atexit.register(cleanup)

# ---- the robot's gate: hello, gate.who and robot.state, and a note of every method asked ---------------------------------------------------------------------------------------------
asked = []
SENSORS = {"4": {"kind": "ultrasonic", "unit": "cm", "value": 80.0}, "3": {"kind": "color", "mode": "COL-REFLECT", "value": 40.0}}


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        for line in self.rfile:
            call = json.loads(line)
            asked.append(call["method"])
            result = {"hello": {"name": "stand-in-gate", "version": "0", "protocol": 1}, "gate.who": {"holder": None, "lease_id": 0, "protocol": 1},
                      "robot.state": {"connected": True, "sensors": SENSORS}}.get(call["method"])
            self.wfile.write(json.dumps({"jsonrpc": "2.0", "id": call["id"], **({"result": result} if result is not None else {"error": {"code": -32601, "message": "no"}})}).encode() + b"\n")


gate = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
gate.daemon_threads = True
threading.Thread(target=gate.serve_forever, daemon=True).start()
GATE = f"127.0.0.1:{gate.server_address[1]}"

# ---- the world: LEGO pages (one with a driver `lego`, one with none), a camera page, robots whose profile names them --------------------------------------------------------------------
cat = tmp / "catalog" / "sensors"
for sid, extra in (("lego-us", {"driver": "lego"}), ("lego-col", {"driver": "lego"}), ("lego-gyro", {}), ("fakecam", {"driver": "fake"})):
    (cat / sid).mkdir(parents=True)
    (cat / sid / "sensor.json").write_text(json.dumps({"sensor_version": 1, "id": sid, "name": sid, **extra}))
unit = {"sensor": "lego-us", "serial": None, "hardware_revision": None, "firmware": None, "where": {"robot": "g1", "port": "4"}, "since": "2026-12-01", "acquired": None,
        "status": "ok", "history": [], "calibration": {}, "notes": ""}
(tmp / "units.json").write_text(json.dumps({"US-1": unit}))
BASE = json.loads((REPO / "robots" / "nxt-shooterbot" / "profile.json").read_text())
robots = tmp / "robots"


def register(name: str, sensors: dict) -> str:
    (robots / name).mkdir(parents=True)
    profile = json.loads(json.dumps(BASE))
    profile["sensors"] = sensors
    (robots / name / "profile.json").write_text(json.dumps(profile))
    (robots / name / "registration.json").write_text(json.dumps({"registration": 1, "name": name, "profile": "profile.json", "status": "active",
                                                                 "environments": {"real": {"status": "draft"}, "mujoco": {"status": "draft"}}}))
    return str(robots / name / "registration.json")


US = {"kind": "range", "sensor": "lego-us", "port": "4"}
COL = {"kind": "colour", "sensor": "lego-col", "port": "3"}
d = {"installation": 1, "state": str(tmp / "state"), "units": str(tmp / "units.json"), "catalog": str(tmp / "catalog"),
     "robots": {"g1": {"registration": register("g1", {"range": US})}, "g2": {"registration": register("g2", {"range": US, "colour": COL})},
                "g3": {"registration": register("g3", {"range": US, "cam": {"kind": "depth_image", "sensor": "fakecam", "port": "usb1"}})},
                "g4": {"registration": register("g4", {"gyro": {"kind": "gyro", "sensor": "lego-gyro", "port": "2"}})},
                "g5": {"registration": register("g5", {"range": US})},
                "g6": {"registration": register("g6", {"range": {"kind": "range", "sensor": "lego-us"}})}},
     "environments": [{"robot": r, "environment": e, "host": "http://127.0.0.1:8050"} for r in ("g1", "g2", "g3", "g4", "g5", "g6") for e in ("real", "mujoco")]}
inst = installation.parse(d, tmp / "installation.json")


class Driver:
    starts_simulator = False

    def up(self, job):
        return Running({"gate": GATE}, None, None, "handle")

    def place(self, job, running, start, scene):
        return running

    def down(self, job, running):
        pass

    def refuses_place(self, job, start):
        return None

    def restore(self, job):
        return Running({"gate": GATE}, None, None, "restored")

    def programs(self, job, running):
        return []


class Simulated(Driver):
    starts_simulator = True


def start(rd):
    svc = service.Service(inst, {"real": Driver(), "mujoco": Simulated()}, None, "127.0.0.1:0", None, say=lambda m: None, reader=rd)
    threading.Thread(target=svc.serve, daemon=True).start()
    while svc.server is None:
        time.sleep(0.01)
    return svc, f"http://127.0.0.1:{svc.port}"


def call(url, body=None):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method="POST" if body is not None else "GET", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def wait(cond, seconds=40):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def up(url, robot, env):
    call(url + "/up", {"robot": robot, "environment": env, **({"scene": {"id": "w"}} if env != "real" else {})})
    wait(lambda: call(url + "/status")["robots"][robot]["state"] in ("up", "failed"))
    return call(url + "/status")["robots"][robot]


def down(url, robot):
    call(url + "/down", {"robot": robot})
    wait(lambda: call(url + "/status")["robots"][robot]["state"] == "down" and not call(url + "/status")["robots"][robot].get("op"))


def rpc(address, method, **params):
    host, _, port = address.rpartition(":")
    with socket.create_connection((host, int(port)), timeout=5) as s:
        s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}) + "\n").encode())
        return json.loads(s.makefile().readline())


def folder(robot, env):
    return tmp / "state" / "host" / f"{robot}-{env}"


svc, url = start(Reader())

# ---- a robot with one LEGO sensor page, real, and its unit has no serial: the reader starts, with the gate as its device ---------------------------------------------------------------------
st = up(url, "g1", "real")
sensors = (st.get("sensors") or {}).get("g1", {}).get("g1", {})
check("a real robot whose profile names a LEGO page (driver lego), whose unit has no serial, is up and has a reader (d6's no-serial rule is for a unit's serial; here the device is the gate)",
      st["state"] == "up" and sensors.get("name") == "g1" and "reason" not in sensors, st)
check("the reader's device is the gate: its serial is the gate's address and its maker LEGO", (sensors.get("device") or {}).get("serial") == GATE and sensors["device"]["maker"] == "LEGO", sensors.get("device"))
streams = rpc(sensors["control"], "streams.list")["result"]
check("the reader offers a stream for each sensor the gate lists: range4 and colour3", sorted(streams["available"]) == ["colour3", "range4"], streams.get("available", {}).keys())
cmd = (folder("g1", "real") / "outpost-sensor-g1.pid").exists() and simulator.command_of(int((folder("g1", "real") / "outpost-sensor-g1.pid").read_text())) or ""
check("its command line names the driver lego, the gate's address as both serial and gate, and no unit's serial", "--device lego" in cmd and f"--serial {GATE}" in cmd and f"--gate {GATE}" in cmd, cmd)
check("it asked the gate for hello and robot.state (and gate.who for its lease check), and for nothing that moves or writes", set(asked) <= {"hello", "robot.state", "gate.who"} and "robot.state" in asked, sorted(set(asked)))
down(url, "g1")
check("down stops the reader and removes its pid and address files", not list(folder("g1", "real").glob("outpost-sensor*.pid")) and not list(folder("g1", "real").glob("*.address.json")),
      sorted(p.name for p in folder("g1", "real").iterdir()))

# ---- the simulated entry of the same robot gets one too: the simulator's gate gives the robot's own readings, as a brick's does ------------------------------------------------------------
st = up(url, "g1", "mujoco")
sensors = (st.get("sensors") or {}).get("g1", {}).get("g1", {})
check("a simulated entry whose profile names a LEGO page has a reader too, its device the simulator's gate", st["state"] == "up" and (sensors.get("device") or {}).get("serial") == GATE, st)
down(url, "g1")

# ---- two LEGO sensors are one reader, not two ------------------------------------------------------------------------------------------------------------------------------------------
st = up(url, "g2", "real")
sensors = (st.get("sensors") or {}).get("g2", {})
check("two sensors of a robot that name LEGO pages share one reader (the gate is one device)", list(sensors) == ["g2"] and "reason" not in sensors["g2"] and sensors["g2"].get("device"), st)
down(url, "g2")

# ---- a LEGO sensor beside a camera: not guessed, the robot is up and the row says why ----------------------------------------------------------------------------------------------
st = up(url, "g3", "real")
row = ((st.get("sensors") or {}).get("g3") or {}).get("g3", {})
check("a LEGO page beside a camera's: the one-reader-per-robot rule refuses, the robot is up", st["state"] == "up" and row.get("state") == "failed" and "2 sensors" in row.get("reason", ""), st)
down(url, "g3")

# ---- a LEGO page with no driver gives no reader, as before ------------------------------------------------------------------------------------------------------------------------------
st = up(url, "g4", "real")
check("a LEGO page with no driver (the gyro's) gives no reader", st["state"] == "up" and "sensors" not in st, st)
down(url, "g4")

# ---- a simulated entry whose profile cannot be read is up with no reader row, as it was: the simulator's and the referee's to say ------------------------------------------------------------------
(robots / "g5" / "profile.json").write_text('{"not": "a profile"}')
st = up(url, "g5", "mujoco")
check("a simulated robot whose profile is not a profile is up, with no reader and no failed row", st["state"] == "up" and "sensors" not in st, st)
down(url, "g5")

# ---- a simulated robot whose LEGO sensor names no port: the simulated brick puts a sensor in `sensors` by its profile's port, so a reader would find none; the row says why ---------------
st = up(url, "g6", "mujoco")
row = ((st.get("sensors") or {}).get("g6") or {}).get("g6", {})
check("a simulated robot whose profile's LEGO sensor names no port is up, and its reader row is failed with the reason `the profile names no port`",
      st["state"] == "up" and row.get("state") == "failed" and "the profile names no port" in row.get("reason", "") and "sensors.range" in row.get("reason", ""), st)
down(url, "g6")

# ---- the simulated camera's face is not started for a LEGO page (names_a_driver) --------------------------------------------------------------------------------------------------------------------
class Job:
    environment, robot, installation, state, profile_version = "mujoco", "g1", inst, tmp, None
    def report(self, m): pass

check("names_a_driver reads the profile (it answers True for a camera page below, so a False here is not an error swallowed) and is false for a robot whose only pages with a driver are LEGO's: the simulated camera's face is for cameras", reader.names_a_driver(Job()) is False)
Job.robot = "g3"
check("... and true for one with a camera page", reader.names_a_driver(Job()) is True)

svc.shutdown()
if failures:
    raise SystemExit(f"FAIL {len(failures)}: {failures}")
print("PASS test_reader_gate")
