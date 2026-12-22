"""The host service's `real` driver on the core path (ADR-0040 decision 11, amendment 3; docs/wip/DUCK-BRINGUP.md N1 and N2): a real robot's gate and the sockets its
navigator is given are the ones the installation's `connections` name; the driver starts nothing and talks to nothing, the service starts the referee beside it (a host of
the kind `real`, with no truth and no simulator row), and takes it down. Stand-ins only: Unix sockets this test listens on and never answers, a fake referee. The duck's
registration is the repository's (its robot.json backend is `robotd`), the NXT's too.
Run: cd libs/simhost && uv run python tests/test_real.py"""

import atexit
import json
import shutil
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import outpost_host
from outpost_host import drivers, service
from runfile import installation
from runfile.scratch import scratch_root

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="real-", dir=scratch_root()))        # a Unix socket's path is at most 107 bytes: a short root
atexit.register(shutil.rmtree, tmp, True)


class Listening:
    """A Unix socket nobody answers: it counts the connections made to it, so the test can say that the driver never touched the robot."""

    def __init__(self, path: Path):
        self.path, self.accepted = path, 0
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.bind(str(path))
        self.sock.listen(4)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            self.accepted += 1
            conn.close()


socks = tmp / "s"
socks.mkdir()
stand_ins = {n: Listening(socks / f"{n}.sock") for n in ("duck", "duck-tof", "duck-map", "duck-gate", "nxt", "nxt-tof")}


class Referee:
    """The service's referee, stood in for: what it was started with, and what it stopped."""

    def __init__(self):
        self.calls, self.running = [], []

    def start(self, job, running):
        self.calls.append(("start", job.robot, job.environment, running))
        self.running.append(job.robot)
        return "127.0.0.1:3333"

    def stop(self, job):
        self.calls.append(("stop", job.robot))


def duck_connections(**over):
    named = {"duck-gate": str(socks / "duck-gate.sock"), "duck-robot": str(socks / "duck.sock"), "duck-depth": str(socks / "duck-tof.sock"),
             "duck-map": str(socks / "duck-map.sock")}
    return {k: v for k, v in {**named, **over}.items() if v is not None}


def inst(connections_of: dict, name: str):
    robots = {r: {"registration": str(REPO / "robots" / r / "registration.json"), "connections": c} for r, c in connections_of.items()}
    return installation.parse({"installation": 1, "state": str(tmp / f"state-{name}"), "robots": robots,
                               "environments": [{"robot": r, "environment": "real", "host": "http://127.0.0.1:8050"} for r in robots]}, tmp / f"{name}.json")


def start(i, referee):
    svc = service.Service(i, drivers.default_drivers(), referee, "127.0.0.1:0", None, lambda a: False, say=lambda m: None)
    threading.Thread(target=svc.serve, daemon=True).start()
    while svc.server is None:
        time.sleep(0.01)
    return svc, f"http://127.0.0.1:{svc.port}"


def call(url, body=None):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def wait(cond, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def status(url, robot):
    return call(url + "/status")[1]["robots"].get(robot, {})


def row(url, robot):
    return next(e for e in call(url + "/environments")[1]["environments"] if e["robot"] == robot)


# --- N1: the duck's `real` environment ------------------------------------------------------------------------------------------------------------------
ref = Referee()
svc, url = start(inst({"duck": duck_connections()}, "duck"), ref)
st, body = call(url + "/up", {"robot": "duck", "environment": "real"})
check("N1: the duck's `real` entry is accepted (its robot.json backend is robotd)", st == 202, (st, body))
check("N1: it comes up, with no refusal `no_gate_program`", wait(lambda: status(url, "duck").get("state") in ("up", "failed")) and status(url, "duck").get("state") == "up", status(url, "duck"))
r = row(url, "duck")
check("N1: /environments gives the duck's gate: the Unix socket the installation's `duck-gate` names", r.get("gate") == str(socks / "duck-gate.sock") and r["up"] is True, r)
check("N1: nothing is started and nothing is asked of the robot: no connection was made to any of its sockets", sum(s.accepted for s in stand_ins.values()) == 0,
      {n: s.accepted for n, s in stand_ins.items()})
check("N1: no truth address is given for a real robot", "truth" not in r, r)

# --- N2: the referee for a `real` entry -----------------------------------------------------------------------------------------------------------------
check("N2: the service starts the referee for the real entry, and /environments gives its address", r.get("referee") == "127.0.0.1:3333" and [c[0] for c in ref.calls] == ["start"], (r, ref.calls))
running = next((c[3] for c in ref.calls if c[0] == "start"), None)
check("N2: the referee is told the gate as the socket it takes the lease at, and holds no truth token", running is not None and str(running.lease_socket) == str(socks / "duck-gate.sock")
      and running.truth_token is None, running)
if not r.get("host_json"):
    print("FAIL N2: the row has no host_json: the referee has no host to read")
    raise SystemExit(1)
host = outpost_host.parse(r["host_json"], Path(url))
check("N2: the row's host is of the kind `real`: no truth, no simulator checkout, no truth address", host.kind == "real" and not outpost_host.has_truth(host)
      and outpost_host.truth_address(host) is None and outpost_host.checkout(host) is None, r.get("host_json"))
check("N2: ... its robot, depth and map sockets are the connections' and its gate is the duck's gate, with no camera",
      outpost_host.socket(host, "robot") == socks / "duck.sock" and outpost_host.socket(host, "depth") == socks / "duck-tof.sock"
      and outpost_host.socket(host, "map") == socks / "duck-map.sock" and outpost_host.gate(host) == socks / "duck-gate.sock" and outpost_host.socket(host, "camera") is None,
      r.get("host_json"))
check("N2: ... and it is read back as the service gave it (no simulator keys: no pollen checkout, no state to restart)", host.as_json() == r["host_json"], (host.as_json(), r["host_json"]))
st, body = call(url + "/place", {"robot": "duck", "start": [0, 0, 0]})
check("N2: a real robot is not placed by the service: 422 cannot_place, the operator's hand", st == 422 and body["error"]["code"] == "cannot_place", (st, body))
call(url + "/down", {"robot": "duck"})
check("N2: down stops the referee and ends down", wait(lambda: status(url, "duck").get("state") == "down") and ("stop", "duck") in ref.calls, (status(url, "duck"), ref.calls))
check("N2: ... and still nothing was asked of the robot", sum(s.accepted for s in stand_ins.values()) == 0, {n: s.accepted for n, s in stand_ins.items()})
svc.shutdown()

# the entry says what it names, nothing more: a gate and no navigator sockets is a robot that is up without a navigator, as it was
ref2 = Referee()
svc, url = start(inst({"duck": {"duck-gate": str(socks / "duck-gate.sock")}}, "gate-only"), ref2)
call(url + "/up", {"robot": "duck", "environment": "real"})
check("a real entry that names only its gate is up with that gate, and no referee (it has no sockets to give a navigator)",
      wait(lambda: status(url, "duck").get("state") == "up") and row(url, "duck").get("gate") == str(socks / "duck-gate.sock")
      and "referee" not in row(url, "duck") and "host_json" not in row(url, "duck") and ref2.calls == [], (row(url, "duck"), ref2.calls))
svc.shutdown()
svc, url = start(inst({"duck": duck_connections(**{"duck-gate": None})}, "no-gate"), Referee())
call(url + "/up", {"robot": "duck", "environment": "real"})
check("a real duck whose installation names no duck-gate fails, naming it", wait(lambda: status(url, "duck").get("state") == "failed")
      and "connections.duck-gate" in status(url, "duck").get("reason", ""), status(url, "duck"))
svc.shutdown()
svc, url = start(inst({"duck": duck_connections(**{"duck-depth": None})}, "no-depth"), Referee())
call(url + "/up", {"robot": "duck", "environment": "real"})
check("a real duck with a gate, a robot socket and a map but no depth socket is up with no navigator (the host would be missing a socket the navigator needs)",
      wait(lambda: status(url, "duck").get("state") == "up") and "referee" not in row(url, "duck"), row(url, "duck"))
svc.shutdown()

# --- the same fix serves the LEGO robots: their gate is the brick's host:port, their navigator's sockets an operator-run connector's -----------------------
ref3 = Referee()
svc, url = start(inst({"nxt-shooterbot": {"nxt-gate": "192.0.2.5:8001", "nxt-robot": str(socks / "nxt.sock"), "nxt-depth": str(socks / "nxt-tof.sock")}}, "nxt"), ref3)
call(url + "/up", {"robot": "nxt-shooterbot", "environment": "real"})
check("the real NXT with its connector's sockets named: up with the brick's gate, and a referee", wait(lambda: status(url, "nxt-shooterbot").get("state") == "up")
      and row(url, "nxt-shooterbot").get("gate") == "192.0.2.5:8001" and row(url, "nxt-shooterbot").get("referee") == "127.0.0.1:3333", row(url, "nxt-shooterbot"))
nxt_host = outpost_host.parse(row(url, "nxt-shooterbot")["host_json"], Path(url))
check("... its host has no truth, and its lease is taken on the connector's robot socket (the relay of `gate.*`, as in a simulator)",
      not outpost_host.has_truth(nxt_host) and outpost_host.gate(nxt_host) == socks / "nxt.sock" and str(ref3.calls[0][3].lease_socket) == str(socks / "nxt.sock")
      and outpost_host.socket(nxt_host, "depth") == socks / "nxt-tof.sock" and outpost_host.socket(nxt_host, "map") is None, row(url, "nxt-shooterbot")["host_json"])
svc.shutdown()

# --- integration step d6: the `real` driver and the sensor reader (ADR-0042's amendment of 2026-12-22 (second), ADR-0040 amendment 8) ---------------------------------------------------
# A stand-in `outpost-sensor` (standard library, no device) as the reader program; the driver is the real `drivers.Real`; the NXT's profile (a copy, with a camera that names a page with a driver)
# and a catalog and units file in the scratch folder. libs/simhost/tests/test_reader.py runs libs/sensor's own program against a stand-in driver.
import os
import signal
import stat
import sys

from outpost_host.reader import Reader
from outpost_host.simulator import command_of

STUB = r"""import json, os, signal, socket, sys, threading
a = sys.argv
arg = lambda k: a[a.index(k) + 1] if k in a else None
if "--fail" in os.environ.get("STUB_MODE", ""):
    print("outpost-sensor: cannot start the reader: DeviceError: no device", file=sys.stderr)
    raise SystemExit(1)
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(4)
def serve():
    while True:
        try:
            c, _ = srv.accept()
        except OSError:
            return
        f = c.makefile("rw")
        for line in f:
            m = json.loads(line)
            res = {"protocol": "outpost-sensor", "contract": 1, "version": "stub"} if m["method"] == "hello" else {"active": [], "offered": []}
            f.write(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": res}) + "\n"); f.flush()
threading.Thread(target=serve, daemon=True).start()
doc = {"contract": 1, "name": arg("--name"), "pid": os.getpid(), "ws": "ws://127.0.0.1:1", "control": "127.0.0.1:%d" % srv.getsockname()[1], "recordings": "http://127.0.0.1:1/",
       "device": {"maker": "Stub", "model": arg("--device"), "serial": arg("--serial")}}
path = arg("--address-file")
open(path + ".tmp", "w").write(json.dumps(doc)); os.replace(path + ".tmp", path)
done = threading.Event()
signal.signal(signal.SIGTERM, lambda *_: done.set())
done.wait()
os.unlink(path)
"""
stubs = tmp / "stubs"
stubs.mkdir()
stub_reader = stubs / "outpost-sensor"
stub_reader.write_text(f"#!{sys.executable}\n{STUB}")
stub_reader.chmod(stub_reader.stat().st_mode | stat.S_IXUSR)

page = tmp / "catalog" / "sensors" / "fakecam"
page.mkdir(parents=True)
(page / "sensor.json").write_text(json.dumps({"sensor_version": 1, "id": "fakecam", "driver": "stubcam", "name": "Stub Cam"}))
UNIT = {"sensor": "fakecam", "serial": "SN-77", "hardware_revision": None, "firmware": None, "where": {"robot": "nxt-shooterbot", "port": "usb1"}, "since": "2026-12-01", "acquired": None,
        "status": "ok", "history": [], "calibration": {}, "notes": ""}
(tmp / "units.json").write_text(json.dumps({"U-1": UNIT}))
(tmp / "units-none.json").write_text("{}")
profile = json.loads((REPO / "robots" / "nxt-shooterbot" / "profile.json").read_text())
profile["sensors"]["cam"] = {"kind": "depth_image", "sensor": "fakecam", "port": "usb1"}
(tmp / "nxt-profile.json").write_text(json.dumps(profile))


def inst_reader(units: str, name: str):
    robots = {"nxt-shooterbot": {"registration": str(REPO / "robots" / "nxt-shooterbot" / "registration.json"), "profile": str(tmp / "nxt-profile.json"),
                                 "connections": {"nxt-gate": "192.0.2.5:8001"}}}
    return installation.parse({"installation": 1, "state": str(tmp / f"state-{name}"), "robots": robots, "units": str(tmp / units), "catalog": str(tmp / "catalog"),
                               "environments": [{"robot": "nxt-shooterbot", "environment": "real", "host": "http://127.0.0.1:8050"}]}, tmp / f"{name}.json")


def start_with_reader(i, mode: str = ""):
    os.environ["STUB_MODE"] = mode
    svc = service.Service(i, drivers.default_drivers(), None, "127.0.0.1:0", None, lambda a: False, say=lambda m: None, reader=Reader(program=stub_reader, ready_s=20))
    threading.Thread(target=svc.serve, daemon=True).start()
    while svc.server is None:
        time.sleep(0.01)
    return svc, f"http://127.0.0.1:{svc.port}"


def alive(pid):
    cmd = command_of(pid)
    return bool(cmd) and "<defunct>" not in cmd


NXT = "nxt-shooterbot"
i_reader = inst_reader("units.json", "reader")
folder = tmp / "state-reader" / "host" / f"{NXT}-real"
svc, url = start_with_reader(i_reader)
call(url + "/up", {"robot": NXT, "environment": "real"})
check("d6: a real NXT whose profile names a page with a driver comes up with `drivers.Real` and a reader", wait(lambda: status(url, NXT).get("state") in ("up", "failed")) and status(url, NXT).get("state") == "up", status(url, NXT))
r = row(url, NXT)
mine = (r.get("sensors") or {}).get(NXT, {}).get(NXT, {})
check("d6: the row says the robot's gate (the brick's) and publishes the reader's addresses", r.get("gate") == "192.0.2.5:8001" and mine.get("ws") == "ws://127.0.0.1:1" and mine.get("control", "").startswith("127.0.0.1:")
      and mine.get("device") == {"maker": "Stub", "model": "stubcam", "serial": "SN-77"}, r)
check("f: a real robot's reader row carries the unit behind it: the units file's label, its serial, the page's name as its model, the page", mine.get("unit") == {"label": "U-1", "serial": "SN-77", "model": "Stub Cam", "page": "fakecam"}, mine)
pid = int((folder / f"outpost-sensor-{NXT}.pid").read_text())
cmd = command_of(pid) or ""
check("d6: the reader got the page's driver as --device, the unit's serial as --serial, the robot's gate as --gate and free ports (0); no setting",
      "--device stubcam" in cmd and "--serial SN-77" in cmd and "--gate 192.0.2.5:8001" in cmd and "--ws-port 0" in cmd and "--control-port 0" in cmd and "--recordings-port 0" in cmd and "--start" not in cmd, cmd)
check("d6: it holds no simulator lock claim", b"OUTPOST_SIM_LOCK_HELD" not in Path(f"/proc/{pid}/environ").read_bytes(), cmd)
svc.shutdown(bring_down=False)          # the service leaves what a SIGKILL leaves
check("d6: a service that left without a down leaves the reader running", alive(pid))
said = []
svc2 = service.Service(i_reader, drivers.default_drivers(), None, "127.0.0.1:0", None, lambda a: False, say=said.append, reader=Reader(program=stub_reader, ready_s=20))
svc2.adopt()
threading.Thread(target=svc2.serve, daemon=True).start()
while svc2.server is None:
    time.sleep(0.01)
url2 = f"http://127.0.0.1:{svc2.port}"
check("d6: a restarted service adopts the real entry for its reader (`Real` lists no program of its own): up, the same row, the same process", status(url2, NXT).get("state") == "up"
      and (row(url2, NXT).get("sensors") or {}).get(NXT, {}).get(NXT) == mine and alive(pid), (status(url2, NXT), said))
call(url2 + "/down", {"robot": NXT})
check("d6: down stops the adopted reader: the process, its pid file and its address file are gone, and the row has no sensors", wait(lambda: status(url2, NXT).get("state") == "down")
      and wait(lambda: not alive(pid), 15) and not (folder / f"outpost-sensor-{NXT}.pid").exists() and not (folder / "outpost-sensor.address.json").exists() and "sensors" not in row(url2, NXT),
      sorted(p.name for p in folder.iterdir()))
svc2.shutdown()

# a reader that fails to start, and a unit that is not there: the robot is up and the row says why
svc3, url3 = start_with_reader(inst_reader("units.json", "failing"), "--fail")
call(url3 + "/up", {"robot": NXT, "environment": "real"})
wait(lambda: status(url3, NXT).get("state") in ("up", "failed"))
f = (row(url3, NXT).get("sensors") or {}).get(NXT, {}).get(NXT, {})
check("d6: a reader that exits 1 does not stop the robot coming up: it is up with its gate, and its row says failed, with the reader's own line", status(url3, NXT).get("state") == "up"
      and row(url3, NXT).get("gate") == "192.0.2.5:8001" and f.get("state") == "failed" and "cannot start the reader: DeviceError: no device" in f.get("reason", ""), (status(url3, NXT), f))
check("f: ... the failed row keeps the unit, which was found before the reader failed", f.get("unit") == {"label": "U-1", "serial": "SN-77", "model": "Stub Cam", "page": "fakecam"}, f)
call(url3 + "/down", {"robot": NXT})
check("d6: ... and down takes it down, nothing of the reader left", wait(lambda: status(url3, NXT).get("state") == "down") and not list((tmp / "state-failing" / "host" / f"{NXT}-real").glob("outpost-sensor*.pid")))
svc3.shutdown()
svc4, url4 = start_with_reader(inst_reader("units-none.json", "nounit"))
call(url4 + "/up", {"robot": NXT, "environment": "real"})
wait(lambda: status(url4, NXT).get("state") in ("up", "failed"))
f = (row(url4, NXT).get("sensors") or {}).get(NXT, {}).get(NXT, {})
check("d6: a camera with no unit on its port: the robot is up, the row says which port, and no reader process was started", status(url4, NXT).get("state") == "up" and f.get("state") == "failed"
      and "usb1" in f.get("reason", "") and "unit" not in f and not list((tmp / "state-nounit" / "host" / f"{NXT}-real").glob("outpost-sensor*")), (status(url4, NXT), f))
call(url4 + "/down", {"robot": NXT})
wait(lambda: status(url4, NXT).get("state") == "down")
svc4.shutdown()

# a service that starts later finds the real entry's referee and takes it over (the driver is stateless: the installation says where the robot is)
check("the real driver has what the service adopts an entry by", hasattr(drivers.Real(), "restore") and hasattr(drivers.Real(), "programs"))

print()
print("FAIL: " + ", ".join(failures) if failures else "all passed")
raise SystemExit(1 if failures else 0)
