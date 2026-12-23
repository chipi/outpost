"""The host service starts the sensor reader for a `real` robot whose profile names a sensor page with a driver (VIEWER-PLATFORM-PLAN step 7, integration step d5 and d6; ADR-0042's
amendment of 2026-12-22 (second): defaults chosen by the agent, open for the operator to change). Real processes and real HTTP on free loopback ports; a stand-in driver, no simulator, no
brick: the reader is libs/sensor's own program (`outpost-sensor serve --device fake`, its venv: `cd libs/sensor && uv sync --frozen`), started by `outpost_host.reader.Reader` as a
program (nothing of `outpost_sensor` is imported), and stubs for what the fake cannot do (not open, never answer). The page, its driver and the unit's serial come from a catalog and a
units file in a temporary folder.
Run: cd libs/simhost && uv run python tests/test_reader.py"""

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
import urllib.error
import urllib.request
from pathlib import Path

from outpost_host import lock, service, simulator
from outpost_host.reader import Reader
from outpost_host.service import Running
from outpost_host.simulator import command_of, terminate
from runfile import installation
from runfile.scratch import scratch_root

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
PROGRAM = REPO / "libs" / "sensor" / ".venv" / "bin" / "outpost-sensor"
if not PROGRAM.exists():
    raise SystemExit(f"FAIL {PROGRAM} is not built: cd libs/sensor && uv sync --frozen")

tmp = Path(tempfile.mkdtemp(prefix="rd-", dir=scratch_root()))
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

# ---- the world: a private catalog with a page whose driver is `fake`, a units file, and robots whose profile (the NXT's, with sensors added) names the page ------------------------------
FAKE_SERIAL = "FAKE0001"       # libs/sensor's fake device's own serial
page = tmp / "catalog" / "sensors" / "fakecam"
page.mkdir(parents=True)
(page / "sensor.json").write_text(json.dumps({"sensor_version": 1, "id": "fakecam", "driver": "fake", "name": "Fake Cam"}))


def unit(robot: str, port: str, serial: str | None) -> dict:
    return {"sensor": "fakecam", "serial": serial, "hardware_revision": None, "firmware": None, "where": {"robot": robot, "port": port}, "since": "2026-12-01", "acquired": None,
            "status": "ok", "history": [], "calibration": {}, "notes": ""}


(tmp / "units.json").write_text(json.dumps({"U-r2": unit("r2", "usb1", FAKE_SERIAL), "U-r4": unit("r4", "usb1", "SN-R4"), "U-depth": unit("depth", "usb1", "SN-D"), "U-r10": unit("r10", "usb1", None), "U-r8": unit("r8", "usb1", "SN-8"), "U-r9": unit("r9", "usb1", "SN-9"),
                                            "U-r6a": unit("r6", "usb1", None), "U-r6b": unit("r6", "usb2", None)}))
BASE = json.loads((REPO / "robots" / "nxt-shooterbot" / "profile.json").read_text())
CAM = {"kind": "depth_image", "sensor": "fakecam", "port": "usb1"}
robots = tmp / "robots"
REG = {"registration": 1, "profile": "profile.json", "status": "active", "environments": {"real": {"status": "draft"}, "mujoco": {"status": "draft"}}}


def register(name: str, sensors: dict, profile_text: str | None = None, reg_extra: dict | None = None) -> str:
    folder_ = robots / name
    folder_.mkdir(parents=True, exist_ok=True)
    profile = json.loads(json.dumps(BASE))
    profile["sensors"].update(sensors)
    (folder_ / "profile.json").write_text(profile_text if profile_text is not None else json.dumps(profile))
    (folder_ / "registration.json").write_text(json.dumps({**REG, "name": name, **(reg_extra or {})}))
    return str(folder_ / "registration.json")


# r1 is registered by nothing; r3's profile names a page with no driver (the EV3 gyro's: the gate's; the ultrasonic's is read by the `lego` driver since 2026-12-23); r2 a camera with its unit; r4 a camera, its unit with no serial; `depth` a camera
# of a name the reader refuses; r5 a camera on a port no unit is on; r6 two cameras; r2 also has a simulated entry, which never gets a reader
NAMES = ("r1", "r2", "r3", "r4", "r5", "r6", "depth", "r8", "r9", "r10")
d = {"installation": 1, "state": str(tmp / "state"), "units": str(tmp / "units.json"), "catalog": str(tmp / "catalog"),
     "robots": {"r1": {}, "r2": {"registration": register("r2", {"cam": CAM})}, "r3": {"registration": register("r3", {"ultrasonic": {**BASE["sensors"]["ultrasonic"], "sensor": "ev3-gyro"}})},
                "r4": {"registration": register("r4", {"cam": CAM})}, "r5": {"registration": register("r5", {"cam": {**CAM, "port": "usb9"}})},
                "r6": {"registration": register("r6", {"cam": CAM, "cam2": {**CAM, "port": "usb2"}})}, "depth": {"registration": register("depth", {"cam": CAM})},
                # r8 a profile that is not one, r9 a registration that is malformed, r10 a camera whose unit reports no serial: none of them stops the robot coming up
                "r8": {"registration": register("r8", {}, profile_text='{"not": "a profile"}')}, "r9": {"registration": register("r9", {"cam": CAM}, reg_extra={"bogus": 1})},
                "r10": {"registration": register("r10", {"cam": CAM})}},
     "environments": [{"robot": r, "environment": "real", "host": "http://127.0.0.1:8050"} for r in NAMES] + [{"robot": "r2", "environment": "mujoco", "host": "http://127.0.0.1:8050"}]}
inst = installation.parse(d, tmp / "installation.json")


def folder(robot: str, env: str = "real") -> Path:
    return tmp / "state" / "host" / f"{robot}-{env}"


class Driver:
    """No robot: brings up what a `real` `up` gives the service (a gate address) and starts nothing of its own, as `drivers.Real`. `programs` is what adoption asks of it: a stand-in gate
    program's pid file, or nothing (`programs=False`, as the real driver's, so only the reader is the entry's program)."""

    starts_simulator = False

    def __init__(self, programs: bool = True):
        self.calls, self.held, self.with_programs = [], [], programs

    def up(self, job):
        self.calls.append(("up", job.robot))
        self.held.append(lock.status().get("held"))
        return Running({"gate": "127.0.0.1:1111"}, None, None, "handle")

    def place(self, job, running, start, scene):
        return running

    def down(self, job, running):
        self.calls.append(("down", job.robot))
        terminate(job.state / "gate.pid", "w3-gate", 2.0)

    def refuses_place(self, job, start):
        return None

    def restore(self, job):
        return Running({"gate": "127.0.0.1:1111"}, None, None, "restored")

    def programs(self, job, running):
        return [(job.state / "gate.pid", "w3-gate")] if self.with_programs else []


class Simulated(Driver):
    """A simulated environment's stand-in: it takes the machine lock like a simulator's driver."""
    starts_simulator = True


def stand_in_gate(robot: str) -> None:
    """A process whose command line names the driver's program, as the real gate's does to `programs`."""
    folder(robot).mkdir(parents=True, exist_ok=True)
    p = subprocess_popen(["bash", "-c", "exec -a 'w3-gate' sleep 300"])
    (folder(robot) / "gate.pid").write_text(str(p.pid))


def subprocess_popen(argv):
    p = subprocess.Popen(argv, start_new_session=True)
    spawned.append(p)
    return p


def start(reader, driver=None, say=None):
    svc = service.Service(inst, {"real": driver or Driver(), "mujoco": Simulated()}, None, "127.0.0.1:0", None, say=say or (lambda m: None), reader=reader)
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


def up(url, robot, env="real"):
    call(url + "/up", {"robot": robot, "environment": env, **({"scene": {"id": "w"}} if env != "real" else {})})
    wait(lambda: call(url + "/status")["robots"][robot]["state"] in ("up", "failed"))
    return call(url + "/status")["robots"][robot]


def down(url, robot):
    call(url + "/down", {"robot": robot})
    return wait(lambda: call(url + "/status")["robots"][robot]["state"] == "down" and not call(url + "/status")["robots"][robot].get("op"))


def row(url, robot, env="real"):
    return next(e for e in call(url + "/environments")["environments"] if e["robot"] == robot and e["environment"] == env)


def rpc(address: str, method: str, **params):
    host, _, port = address.rpartition(":")
    with socket.create_connection((host, int(port)), timeout=5) as s:
        s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}) + "\n").encode())
        return json.loads(s.makefile().readline())


def alive(pid: int) -> bool:
    cmd = command_of(pid)
    return bool(cmd) and "<defunct>" not in cmd


def token(robot: str) -> str:
    return str(folder(robot) / "outpost-sensor.address.json")


def pid_of(robot: str) -> int:
    return int((folder(robot) / f"outpost-sensor-{robot}.pid").read_text())


def untouched(robot: str, env: str = "real") -> bool:
    return not list(folder(robot, env).glob("outpost-sensor*")) and not list(folder(robot, env).glob("reader*"))


def unit_of(label: str, serial) -> dict:
    return {"label": label, "serial": serial, "model": "Fake Cam", "page": "fakecam"}


def failed_row(entry, robot):
    return ((entry.get("sensors") or {}).get(robot) or {}).get(robot, {})


# ---- no page with a driver: nothing is started, and the service's answers are what they were with no reader at all -------------------------------------------------------
plain, plain_url = start(None)
with_reader, with_url = start(Reader())
for robot in ("r1", "r3"):
    a, b = up(plain_url, robot), up(with_url, robot)
    check(f"{robot}, no sensor page with a driver: its /status row is the one a service with no reader gives, byte for byte", json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), (a, b))
    check(f"{robot}: ... and so is its /environments row", json.dumps(row(plain_url, robot), sort_keys=True) == json.dumps(row(with_url, robot), sort_keys=True), row(with_url, robot))
    check(f"{robot}: ... no reader file, pid file or process is left in its folder", untouched(robot), sorted(p.name for p in folder(robot).iterdir()))
    check(f"{robot}: ... and its up record says nothing of a reader", "reader" not in json.loads((folder(robot) / "up.json").read_text()), (folder(robot) / "up.json").read_text())
    down(plain_url, robot)
    down(with_url, robot)
st = up(with_url, "r2", "mujoco")
check("a simulated environment never gets a real reader, even for a robot whose profile names a page with a driver: the same row as with no reader, nothing in its folder",
      st["state"] == "up" and "sensors" not in st and "sensors" not in row(with_url, "r2", "mujoco") and untouched("r2", "mujoco"), (st, row(with_url, "r2", "mujoco")))
down(with_url, "r2")
plain.shutdown()
with_reader.shutdown()

# ---- a page with a driver: up starts the reader, status names its addresses, down stops it -----------------------------------------------------------------------------
drv, said = Driver(), []
svc, url = start(Reader(), drv, said.append)
st = up(url, "r2")
check("a real robot whose profile names a page with a driver: up brings the robot up", st["state"] == "up", st)
r = row(url, "r2")
s = failed_row(r, "r2")
check("/environments gives the reader by name under its robot: name, ws, control, recordings, the folder its recordings go to (what the run's merge reads), device and contract",
      r["up"] and set(r.get("sensors", {})) == {"r2"} and set(r["sensors"]["r2"]) == {"r2"}
      and set(s) == {"name", "ws", "control", "recordings", "recordings_dir", "device", "contract", "unit"} and s["name"] == "r2" and s["contract"] == 1
      and s["ws"].startswith("ws://127.0.0.1:") and s["control"].startswith("127.0.0.1:") and s["recordings"].startswith("http://127.0.0.1:")
      and s["recordings_dir"] == str(folder("r2") / "reader" / "recordings")
      and set(s["device"] or {}) == {"maker", "model", "serial"}, r)
check("... its device is the address file's own, and its serial is the one the unit on the port has", s.get("device") == json.loads(Path(token("r2")).read_text())["device"]
      and s["device"]["serial"] == FAKE_SERIAL, s)
check("... and the unit behind it (the units file's, by robot and port): its label, serial, and model (the page's name), and the page", s.get("unit") == unit_of("U-r2", FAKE_SERIAL), s)
check("... /status gives them too", call(url + "/status")["robots"]["r2"].get("sensors") == {"r2": {"r2": s}}, call(url + "/status")["robots"]["r2"])
check("... and the gate's address is still the driver's", r["gate"] == "127.0.0.1:1111", r)
pid = pid_of("r2")
check("a real robot's reader takes no simulator lock and is given no claim to it", not drv.held[0] and lock.HELD.encode() + b"=" not in Path(f"/proc/{pid}/environ").read_bytes(), drv.held)
cmd = command_of(pid) or ""
check("its pid file is outpost-sensor-<robot>.pid in the entry's folder, and the command line names the program, the page's driver, the unit's serial, the robot's gate and free ports",
      "outpost-sensor" in cmd and token("r2") in cmd and "--device fake" in cmd and f"--serial {FAKE_SERIAL}" in cmd and "--gate 127.0.0.1:1111" in cmd and "--ws-port 0" in cmd
      and "--control-port 0" in cmd and "--recordings-port 0" in cmd and "--name r2" in cmd and "--start" not in cmd, cmd)
doc = json.loads(Path(token("r2")).read_text())
check("the address file names the reader's pid and the addresses the row gives", doc["pid"] == pid and doc["contract"] == 1 and (doc["ws"], doc["control"], doc["recordings"]) == (s["ws"], s["control"], s["recordings"]), doc)
hello = rpc(s["control"], "hello")["result"]
check("the control seam answers hello (contract 1) and streams.list; no stream was started and no setting passed (the maker's defaults)",
      hello["contract"] == 1 and hello["protocol"] == "outpost-sensor" and rpc(s["control"], "streams.list")["result"]["active"] == [], hello)
refused = rpc(s["control"], "settings.apply", settings={})
check("the reader was given --gate: a setting is refused `gate_unreachable` (nothing listens at the driver's gate address), and reads still answer",
      refused["error"]["code"] == -32000 and refused["error"]["data"]["code"] == "gate_unreachable" and "result" in rpc(s["control"], "device.identity"), refused)
check("the reader's log is in the entry's folder", (folder("r2") / "outpost-sensor-r2.log").exists())
check("the record that lets a restarted service adopt names the reader, and holds no address", json.loads((folder("r2") / "up.json").read_text()).get("reader") == {"name": "r2", "address_file": token("r2")},
      (folder("r2") / "up.json").read_text())

check("down answers and takes the robot down", down(url, "r2"))
check("... the reader's process is gone", wait(lambda: not alive(pid), 15), command_of(pid))
check("... its address file and pid file are gone", not Path(token("r2")).exists() and not (folder("r2") / "outpost-sensor-r2.pid").exists(), sorted(p.name for p in folder("r2").iterdir()))
check("... and the row has no sensors", "sensors" not in row(url, "r2") and "sensors" not in call(url + "/status")["robots"]["r2"], row(url, "r2"))
check("... and the driver went down too", ("down", "r2") in drv.calls)

# ---- a reader that cannot start does not fail the robot: it is up, and the row says failed with the reason -------------------------------------------------------------
stubs = tmp / "stubs"
stubs.mkdir()


def stub(name: str, body: str) -> Path:
    p = stubs / name
    p.write_text(f"#!{sys.executable}\n{body}\n")
    p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return p


drv2, said2 = Driver(), []
stub_open = stub("outpost-sensor", "import sys\nprint('outpost-sensor: cannot start the reader: DeviceError: no device', file=sys.stderr)\nraise SystemExit(1)")
svc2, url2 = start(Reader(program=stub_open), drv2, said2.append)
t0 = time.monotonic()
st = up(url2, "r4")
f = failed_row(row(url2, "r4"), "r4")
check("a reader that exits 1: the robot is UP, with the line the reader printed as the reason in its row, found at once", st["state"] == "up" and row(url2, "r4")["up"] is True
      and f.get("state") == "failed" and "cannot start the reader: DeviceError: no device" in f.get("reason", "") and "exited 1" in f["reason"] and time.monotonic() - t0 < 20, (st, f))
check("... the row has no address, and /status carries the failed row too", set(f) == {"name", "state", "reason", "unit"} and f["unit"] == unit_of("U-r4", "SN-R4") and call(url2 + "/status")["robots"]["r4"].get("sensors") == row(url2, "r4")["sensors"], f)
check("... the robot's driver was NOT taken down, and nothing of the reader is left", ("down", "r4") not in drv2.calls and not list(folder("r4").glob("outpost-sensor-r4.pid")) and not Path(token("r4")).exists(),
      (drv2.calls, sorted(p.name for p in folder("r4").iterdir())))
check("... the service says it", any("r4" in m and "sensor reader failed" in m and "up without it" in m for m in said2), said2)
check("... the record keeps the failure and no address file to look for", json.loads((folder("r4") / "up.json").read_text()).get("reader", {}).get("failed", "").startswith("outpost-sensor exited 1"),
      (folder("r4") / "up.json").read_text())
check("... and down takes the robot down with nothing to stop", down(url2, "r4") and ("down", "r4") in drv2.calls and "sensors" not in row(url2, "r4"))
svc2.shutdown()

svc2, url2 = start(Reader())
st = up(url2, "depth")
f = failed_row(row(url2, "depth"), "depth")
check("the real reader refuses a name it cannot hold (exit 2, before it binds): the robot is up, the row says failed with its line", st["state"] == "up" and f.get("state") == "failed"
      and "outpost-sensor:" in f.get("reason", "") and "exited 2" in f["reason"], (st, f))
svc2.shutdown()

hang = stub("outpost-sensor", "import time\ntime.sleep(300)")
svc2, url2 = start(Reader(program=hang, ready_s=1.5))
st = up(url2, "r4")
f = failed_row(row(url2, "r4"), "r4")
check("a reader that never writes its address file: the robot is up, the row says it at the bound, and the reader is stopped", st["state"] == "up" and f.get("state") == "failed"
      and "within 1.5 s" in f.get("reason", "") and not list(folder("r4").glob("outpost-sensor-r4.pid")), (st, f))
check("... a failure after the unit was found keeps the unit, so the page can still name the camera that did not start", f.get("unit") == unit_of("U-r4", "SN-R4"), f)
svc2.shutdown()

svc2, url2 = start(Reader())
st = up(url2, "r5")
f = failed_row(row(url2, "r5"), "r5")
check("a sensor on a port no unit is on: the robot is up, the row says which port and robot, and no reader was started", st["state"] == "up" and f.get("state") == "failed" and "usb9" in f.get("reason", "")
      and "r5" in f["reason"] and untouched("r5"), (st, f))
check("... and no unit: none was found", "unit" not in f, f)
st = up(url2, "r6")
f = failed_row(row(url2, "r6"), "r6")
check("a profile that names two sensors with a driver: the robot is up, the row says one reader per robot is built, and none is picked", st["state"] == "up" and f.get("state") == "failed"
      and "cam" in f.get("reason", "") and "cam2" in f["reason"] and "one reader per robot" in f["reason"] and untouched("r6") and "unit" not in f, (st, f))
svc2.shutdown()

svc2, url2 = start(Reader())
st = up(url2, "r10")
f = failed_row(row(url2, "r10"), "r10")
check("a unit with no serial on a robot: no reader is started on the first device it finds; the robot is up and the row says the unit has no serial", st["state"] == "up" and f.get("state") == "failed"
      and "has no serial" in f.get("reason", "") and "guess" in f["reason"] and "usb1" in f["reason"] and untouched("r10"), (st, f))
check("... that failure came after the unit was found, so its row names the unit (serial None)", f.get("unit") == unit_of("U-r10", None), f)
st = up(url2, "r8")
f = failed_row(row(url2, "r8"), "r8")
check("a profile that cannot be read does not fail the up: the robot is up and the reader's row says why", st["state"] == "up" and row(url2, "r8")["up"] is True and f.get("state") == "failed" and f.get("reason") and "unit" not in f, (st, f))
st = up(url2, "r9")
f = failed_row(row(url2, "r9"), "r9")
check("a malformed registration does not fail the up either: the robot is up and the reader's row names the registration", st["state"] == "up" and f.get("state") == "failed" and "bogus" in f.get("reason", ""), (st, f))
svc2.shutdown()

# ---- adoption: a service killed while the reader runs; the next one adopts it, or stops everything -------------------------------------------------------------------
stand_in_gate("r2")
st = up(url, "r2")
pid = pid_of("r2")
check("up again after a down starts a fresh reader", st["state"] == "up" and alive(pid), st)
first = row(url, "r2")["sensors"]
svc.shutdown(bring_down=False)          # the service's end that takes nothing down: what a SIGKILL leaves
check("a service that left without taking its robot down leaves the reader running", alive(pid) and Path(token("r2")).exists())
said3 = []
svc3 = service.Service(inst, {"real": Driver(), "mujoco": Simulated()}, None, "127.0.0.1:0", None, say=said3.append, reader=Reader())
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
svc3.shutdown()

# a real robot's driver lists no program (drivers.Real): the reader alone is what the service adopts, and stops
svc5, url5 = start(Reader(), Driver(programs=False))
up(url5, "r2")
pid = pid_of("r2")
first = row(url5, "r2")["sensors"]
svc5.shutdown(bring_down=False)
said6 = []
svc6 = service.Service(inst, {"real": Driver(programs=False), "mujoco": Simulated()}, None, "127.0.0.1:0", None, say=said6.append, reader=Reader())
svc6.adopt()
check("an entry whose driver lists no program is adopted for its reader alone, with the same pid and row (a restart neither orphans the reader nor leaves the device held)",
      svc6.status()["robots"]["r2"].get("state") == "up" and svc6.slots["r2"].sensors == first and alive(pid), (svc6.status()["robots"]["r2"], said6))
threading.Thread(target=svc6.serve, daemon=True).start()
while svc6.server is None:
    time.sleep(0.01)
url6 = f"http://127.0.0.1:{svc6.port}"
check("... and down stops it: the process, the address file and the pid file are gone", down(url6, "r2") and wait(lambda: not alive(pid), 15) and not Path(token("r2")).exists()
      and not (folder("r2") / "outpost-sensor-r2.pid").exists())
svc6.shutdown()

# a failed reader row survives a restart of the service: the robot is adopted and the row is the same
svc7, url7 = start(Reader(program=stub_open), Driver(programs=False))
up(url7, "r4")
before = row(url7, "r4")["sensors"]
svc7.shutdown(bring_down=False)
said8 = []
svc8 = service.Service(inst, {"real": Driver(programs=False), "mujoco": Simulated()}, None, "127.0.0.1:0", None, say=said8.append, reader=Reader(program=stub_open))
svc8.adopt()
check("a robot whose reader failed is adopted with the same failed row (the failure is in the record, there is nothing to look for)",
      svc8.status()["robots"].get("r4", {}).get("state") == "up" and svc8.slots["r4"].sensors == before, (svc8.status()["robots"].get("r4"), said8))
svc8.shutdown()

# a reader that died while no service ran: the entry is not adopted, and what it left is stopped
svc9, url9 = start(Reader(), Driver())
stand_in_gate("r2")
up(url9, "r2")
pid = pid_of("r2")
svc9.shutdown(bring_down=False)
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
svc4 = service.Service(inst, {"real": Driver(), "mujoco": Simulated()}, None, "127.0.0.1:0", None, say=said4.append, reader=Reader())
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
    job = service.Job("r4", "real", None, inst, folder("r4"))
    rd = Reader()
    check(f"{who}: it is not adopted", rd.adopt(job, {"name": "r4", "address_file": token("r4")}) is None)
    rd.stop(job)
    check(f"{who}: stopping the reader signals nothing; its pid file and address file go", proc.poll() is None and not (folder("r4") / "outpost-sensor-r4.pid").exists()
          and not Path(token("r4")).exists(), proc.poll())

svc4.shutdown()
print()
print("READER", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
