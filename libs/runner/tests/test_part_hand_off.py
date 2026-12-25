"""The referee hands a reader's recording to the official run (ARM-PLAN step H1; ADR-0022's amendment of 2026-12-17; libs/runner/CONTRACT.md, "The hand-off").
The reader is libs/sensor's fake device, started by the real host service (`outpost_host.service.Service` with `outpost_host.reader.Reader`, a stand-in robot
driver, free loopback ports, no simulator); the referee reads the reader's control address from the service's `/environments` row (`served_by_service`), takes the
controller and records for a goal, and the official run ends with the reader's topics in its MCAP, named in its `parts`. A recording with a topic outside the
sensor rule (a stub of the reader's control seam, since the real reader writes none) is refused, never skipped. The navigator, its process and its truth are
stand-ins, as in test_navapi_face.py. Run: cd libs/runner && uv run python tests/test_part_hand_off.py   (libs/sensor and libs/simhost synced)"""

import atexit
import json
import os
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.request
from pathlib import Path

from mcap.writer import Writer as McapWriter
from outpost_host import lock, service
from outpost_host.reader import Reader
from outpost_host.service import Running
from outpost_host.simulator import terminate
from outpost_runner import navapi, robots
from runfile import installation, keys, mcapio, registry, schemas, sensors
from runfile.navcontract import CONTRACT
from runfile.scratch import scratch_root

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
if not (REPO / "libs" / "sensor" / ".venv" / "bin" / "outpost-sensor").exists():
    raise SystemExit("FAIL libs/sensor is not built: cd libs/sensor && uv sync --frozen")

tmp = Path(tempfile.mkdtemp(prefix="hand-off-", dir=scratch_root()))
os.environ[lock.ENV] = str(tmp / "sim.lock")
os.environ.pop(lock.HELD, None)
spawned = []


def cleanup():
    for pid_file in (tmp / "state").glob("host/*/outpost-sensor-*.pid"):      # a reader a failed check left running
        try:
            os.kill(int(pid_file.read_text()), 9)
        except (OSError, ValueError):
            pass
    for p in spawned:
        try:
            p.kill()
        except OSError:
            pass
    shutil.rmtree(tmp, True)


atexit.register(cleanup)

# ---- the world: a catalog page whose driver is the reader's `fake`, one unit, one real robot registered with that camera ---------------------------------------------------
page = tmp / "catalog" / "sensors" / "fakecam"
page.mkdir(parents=True)
(page / "sensor.json").write_text(json.dumps({"sensor_version": 1, "id": "fakecam", "driver": "fake", "name": "Fake Cam"}))
(tmp / "units.json").write_text(json.dumps({"U-r2": {"sensor": "fakecam", "serial": "FAKE0001", "hardware_revision": None, "firmware": None, "where": {"robot": "r2", "port": "usb1"},
                                                    "since": "2026-12-01", "acquired": None, "status": "ok", "history": [], "calibration": {}, "notes": ""}}))
profile = json.loads((REPO / "robots" / "nxt-shooterbot" / "profile.json").read_text())
READER_SENSOR = {"kind": "depth_image", "sensor": "fakecam", "port": "usb1", "record_streams": ["depth", "color"], "record_hz": 2.0,
                "measured": "chosen for the test: a rate and the streams a goal records", "provenance": {"record_hz": "chosen"}}
profile["sensors"]["cam"] = dict(READER_SENSOR)
folder = tmp / "robots" / "r2"
folder.mkdir(parents=True)
(folder / "profile.json").write_text(json.dumps(profile))
(folder / "registration.json").write_text(json.dumps({"registration": 1, "profile": "profile.json", "status": "active", "name": "r2",
                                                      "environments": {"real": {"status": "draft"}}}))
inst = installation.parse({"installation": 1, "state": str(tmp / "state"), "units": str(tmp / "units.json"), "catalog": str(tmp / "catalog"),
                           "robots": {"r2": {"registration": str(folder / "registration.json")}},
                           "environments": [{"robot": "r2", "environment": "real", "host": "http://127.0.0.1:8050"}]}, tmp / "installation.json")


class Driver:
    """No robot: what a `real` up gives the service (a gate address); starts nothing of its own."""

    starts_simulator = False

    def up(self, job):
        return Running({"gate": "127.0.0.1:1111"}, None, None, "handle")

    def place(self, job, running, start, scene):
        return running

    def down(self, job, running):
        pass

    def refuses_place(self, job, start):
        return None

    def restore(self, job):
        return Running({"gate": "127.0.0.1:1111"}, None, None, "restored")

    def programs(self, job, running):
        return []


svc = service.Service(inst, {"real": Driver()}, None, "127.0.0.1:0", None, say=lambda m: None, reader=Reader())
threading.Thread(target=svc.serve, daemon=True).start()
while svc.server is None:
    time.sleep(0.01)
url = f"http://127.0.0.1:{svc.port}"


def call(path, body=None):
    req = urllib.request.Request(url + path, data=None if body is None else json.dumps(body).encode(), method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


class Seam:
    """A client of a reader's control seam (a line each way), as the Workshop is: its connection is the controller."""

    def __init__(self, address: str):
        host, _, port = address.rpartition(":")
        self.sock = socket.create_connection((host, int(port)), timeout=10)
        self.fh, self.n = self.sock.makefile("rwb"), 0

    def __call__(self, method, **params):
        self.n += 1
        self.fh.write((json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}) + "\n").encode())
        self.fh.flush()
        return json.loads(self.fh.readline())

    def close(self):
        self.fh.close()         # the file object first: a socket closed with its makefile open stays connected, and the reader keeps its controller
        self.sock.close()


call("/up", {"robot": "r2", "environment": "real"})
end = time.monotonic() + 40
while time.monotonic() < end and call("/status")["robots"]["r2"]["state"] not in ("up", "failed"):
    time.sleep(0.05)
row = next(e for e in call("/environments")["environments"] if e["robot"] == "r2")
reader = row["sensors"]["r2"]["r2"]
check("the host service brings the robot up with its fake reader, and the row names the reader's control address and its recordings folder",
      call("/status")["robots"]["r2"]["state"] == "up" and reader.get("control") and reader.get("recordings_dir"), row.get("sensors"))

probe = Seam(reader["control"])
started = probe("streams.list")
probe.close()
check("the host service started the reader with the profile's `record_streams` (RFC-0053 Q1: --start), and no controller was needed", started["result"]["active"] == ["depth", "color"], started)

# ---- the referee, with stand-ins for the navigator's process, the truth and the simulator ---------------------------------------------------------------------------------------
own = tmp / "own.json"
own.write_text(json.dumps({"sensors": {"cam": dict(READER_SENSOR)}, "profile_version": 4, "id": "r2", "label": "R2", "kind": "rover", "factsheet": {"typeSpecification": {"seriesName": "R2", "mobileRobotKinematics": "DIFFERENTIAL"},
                                                                                                   "physicalParameters": {"maximumSpeed": 0.5}},
                           "control": {"deadman_s": 0.5, "lease_s": 20.0}, "footprint": {"radius_m": 0.1, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
                           "evaluator": {"fall_z_m": 0.05, "drop_margin_m": 0.15, "reached_m": 0.25, "bounds_margin_m": 0.05}, "locomotion": {"cruise_mps": 0.3},
                           "plugins": {"locomotion": "wheels@1", "range_sensing": "range1d@1"}, "variants": {"sim": {}, "real": {}}}))
fake = types.SimpleNamespace(NAME="r2", PAYLOAD=["/bin/false"], NAVIGATOR_API=["r2-nav"], SIM=tmp, PROFILE=own)
api_calls = []


class Proc:
    pid, returncode = 4242, None

    def __init__(self, cmd, **kw):
        self.cmd = cmd

    def poll(self):
        return None

    def terminate(self):
        pass

    def wait(self, t=None):
        pass


def api(self, method, params=None):
    api_calls.append(method)
    if method == "hello":
        return {"name": "r2", "version": "1", "contract": CONTRACT, "kinds": [], "camera": False}
    if method == "goal.start":
        return {"run_key": f"r2/apartment/g{self.goals + 1}", "profile": None}
    return {}


real_get, real_popen, real_api, real_connect, real_start, real_module = (robots.get, navapi.subprocess.Popen, navapi.NavRunner.api, navapi.NavRunner._connect,
                                                                         navapi.GoalWatch.start, registry.module)
robots.get = lambda name=None: fake
registry.module = lambda name, inst=False: fake
navapi.subprocess.Popen = lambda cmd, *a, **kw: real_popen(cmd, *a, **kw) if cmd[0] == "git" else Proc(cmd, **kw)
navapi.NavRunner.api, navapi.NavRunner._connect = api, lambda self: None
navapi.GoalWatch.start = lambda self: self      # no watch thread: the test pumps and finishes the goal itself
os.environ[installation.ENV] = str(tmp / "installation-missing.json")
robots._resolved.clear()

host = types.SimpleNamespace(source=tmp / "host-source", kind="pollen-duck-sim", truth_port=None, microduck_rl=None, sockets={"depth": tmp / "d.sock", "gate": tmp / "g.sock"})


def referee(name, **kw):
    api_calls.clear()
    try:
        return navapi.NavRunner(host, tmp / f"data-{name}", tmp / name, **kw), None
    except Exception as e:      # noqa: BLE001 - said by the check, not a crash of the script
        return None, f"{type(e).__name__}: {e}"


def run_goal(r, seconds):
    """A goal as the referee gets it: `goal.start`, then the navigator's own run written beside the referee's (ticks, 0.1 s apart, in real time), pumped as the watch would; ended `passed`."""
    reply = r.call("goal.start", {"kind": "point", "goal": [0, 0], "conditions": {"guardrails": []}})
    if "error" in reply:
        return reply, None
    key, g = reply["run_key"], r.goal
    start = time.time_ns()
    rec = mcapio.Recorder(keys.run_dir(r.payload_data, key), mcapio.new_run(key, {"name": "r2", "radius": 0.1, "height": 0.1}, "apartment", "goal-run", start, "writer"))
    for i in range(1, int(seconds * 10) + 1):
        time.sleep(0.1)
        rec.add(i / 10, "tick", {"belief": [0.01 * i, 0.0, 0.0], "t_src": i / 10, "raw": {"wall_ns": start + i * 100_000_000}})
        if i % 3 == 0:
            g.pump()
    rec.close()
    g.state = "passed"
    g.finish()
    return reply, g


try:
    served = navapi.served_by_service(url)
    check("the referee reads the reader's control address from the service's row, with the face and the routes it read before",
          len(served) == 3 and served[0] is None and {("127.0.0.1", int(reader[k].rstrip("/").rpartition(":")[2])) for k in ("ws", "control", "recordings")} == set(served[1])
          and served[2] == reader["control"], served)
    control = served[2] if len(served) == 3 else None

    r, err = referee("recorded", **({"reader": control} if control else {}))
    check("a referee given the reader's control address is made", r is not None and control is not None, err)
    if r is not None:
        reply, g = run_goal(r, 2.2)
        check("the goal starts, and the reader is recording for it", "run_key" in reply and g is not None and g.part is not None and g.part.path is not None, reply)
        key = reply.get("run_key")
        official = keys.run_dir(r.data, key) if key else None
        recs = mcapio.read(official, keep_raw=True) if official and official.exists() else []
        topics = sorted({p["topic"] for _, k, p in recs if k == "sensor"})
        run = next((p for _, k, p in recs if k == "run"), {})
        check("the official run's MCAP holds the reader's topics, each a sensor channel",
              {"/r2/depth", "/r2/color"} <= set(topics) and all(sensors.channel(t) for t in topics), topics)
        check("the run record's `parts` names the reader's recording, its sensor and program, and the profile's rate (`record_hz`, RFC-0053 Q4)", len(run.get("parts") or []) == 1 and run["parts"][0]["sensor"] == "r2" and run["parts"][0]["rate_hz"] == 2.0
              and run["parts"][0]["program"] == "outpost-sensor" and run["parts"][0]["recording"] == g.part.path.name, run.get("parts"))
        sensor_recs = [p for _, k, p in recs if k == "sensor"]
        check("no sensor record has a truth, a pose or a tick part; every tick is whole", all(set(p) == {"topic", "schema", "metadata", "ns", "bytes", "data"} for p in sensor_recs)
              and len([1 for _, k, _ in recs if k == "tick"]) == 22, (len(sensor_recs), len(recs)))
        check("the copy's figures count the part, and `runner.json` names the recording", g.summary()["truth_copy"]["parts"]["merged"] == len(sensor_recs) > 0
              and g.summary()["part"]["recording"] == g.part.path.name, g.summary().get("part"))
        after = Seam(reader["control"])
        check("the goal's end stopped the recording and released the controller: the reader is free for the operator again",
              after("record.status")["result"].get("recording") is False and "result" in after("controller.acquire"), after("record.status"))
        after.close()
        check("the payload's own run holds nothing of the reader", not any(k == "sensor" for _, k, _ in mcapio.read(keys.run_dir(r.payload_data, key))))
        r.close()

    # --- the referee's own control connection is not the navigator's: with the controller held, the count of the navigator's connections stays 0 (RFC-0053 1.4 step 5) -------------
    r, err = referee("counted", **({"reader": control, "reader_routes": served[1]} if control else {}))
    if r is not None:
        stand = real_popen([sys.executable, "-c",
                                  "import socket, sys\n"
                                  "held = []\n"
                                  "for address in sys.argv[1:]:\n"
                                  "    sys.stdin.readline()\n"
                                  "    host, _, port = address.rpartition(':')\n"
                                  "    held.append(socket.create_connection((host, int(port))))\n"
                                  "    print('connected', flush=True)\n"
                                  "sys.stdin.read()\n", control, reader["recordings"].rstrip("/").rpartition("//")[2]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        spawned.append(stand)
        reply = r.call("goal.start", {"kind": "point", "goal": [0, 0], "conditions": {"guardrails": []}})
        g, r.proc.pid = r.goal, stand.pid
        other_client = Seam(reader["control"])
        held = other_client("controller.acquire")
        other_client.close()
        check("the referee holds the controller for the goal: another client is refused it", "error" in held, held)
        g._count_route()
        check("the referee's own connection to the control address is not counted: the navigator's pid holds none, `max` 0", g.route["checks"] == 1 and g.route["max"] == 0, g.route)
        stand.stdin.write("go\n")
        stand.stdin.flush()
        said = stand.stdout.readline().strip()
        g._count_route()
        check("a connection of the navigator's own pid to the control address (a stand-in) is counted: `max` 1", said == "connected" and g.route["max"] == 1, (said, g.route))
        stand.stdin.write("go\n")
        stand.stdin.flush()
        said = stand.stdout.readline().strip()
        g._count_route()
        check("... and one to the recordings address, which the row gives with a trailing slash (`http://127.0.0.1:PORT/`), is counted too: `max` 2 (it was skipped)",
              said == "connected" and g.route["max"] == 2, (said, g.route, reader["recordings"]))
        stand.stdin.close()
        stand.wait(10)
        g.state = "passed"
        g.finish()
        r.close()
        time.sleep(0.3)

    # --- no reader: nothing here runs (RFC-0053 rule 5) -----------------------------------------------------------------------------------------------------------------------
    r, err = referee("noreader")
    if r is not None:
        reply, g = run_goal(r, 1.0)
        recs = mcapio.read(keys.run_dir(r.data, reply["run_key"]), keep_raw=True)
        run = next((p for _, k, p in recs if k == "run"), {})
        check("a referee with no reader makes no connection and adds nothing: no `part` in runner.json, no `parts` in the run, no sensor record",
              g is not None and g.part is None and "part" not in g.summary() and "part_refused" not in g.summary() and "parts" not in run
              and not any(k == "sensor" for _, k, _ in recs) and "parts" not in g.summary()["truth_copy"], (g and sorted(g.summary()), run.get("parts")))
        r.close()

    # --- the reader's controller is another's: the goal is refused, nothing starts ---------------------------------------------------------------------------------------------
    other = Seam(reader["control"])
    other("controller.acquire")
    r, err = referee("held", **({"reader": control} if control else {}))
    if r is not None:
        reply = r.call("goal.start", {"kind": "point", "goal": [0, 0], "conditions": {"guardrails": []}})
        check("a reader whose controller another client holds refuses the goal, in a sentence, and the navigator is never asked",
              reply.get("error", {}).get("code") == "reader_refused" and "goal.start" not in api_calls and r.goal is None, (reply, api_calls))
        r.close()
    other.close()
    time.sleep(0.3)

    # --- a recording with a topic outside the sensor rule is refused, not skipped ---------------------------------------------------------------------------------------------
    bad = tmp / "bad-topic.mcap"
    with open(bad, "wb") as fh:
        w = McapWriter(fh, use_chunking=False)
        w.start(profile="", library="test")
        w.add_metadata("outpost.recording", {"kind": "record", "sensor": "r2", "created_utc": "2026-12-25T12:00:00.000+00:00", "streams": '["depth"]', "decimate_hz": "5.0",
                                             "reader.contract": "1", "reader.version": "0.1.0", "host.os": "Linux", "unit.maker": "Fake", "unit.model": "FakeCam",
                                             "unit.serial": "FAKE0001", "unit.firmware": "1", "link.usb_speed": "3", "link.port_path": "x", "calibration.sha256": "a" * 64,
                                             "settings_dump.sha256": "b" * 64, "settings_dump.format": "fake"})
        name = "foxglove.RawImage"
        enc, sdata = schemas.schema_for(name)
        ch = w.register_channel("/belief/pose", "protobuf", w.register_schema(name, enc, sdata))
        w.add_message(ch, time.time_ns() + 500_000_000, b"x", time.time_ns() + 500_000_000)
        w.finish()

    class Stub(socketserver.StreamRequestHandler):
        """A reader's control seam that answers a recording the real reader would never write."""

        def handle(self):
            for line in self.rfile:
                req = json.loads(line)
                m = req["method"]
                result = {"active": ["depth"]} if m == "streams.list" else {"path": str(bad)} if m == "record.start" else {}
                self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}) + "\n").encode())

    stub = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Stub)
    stub.daemon_threads = True
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    r, err = referee("refused", **({"reader": f"127.0.0.1:{stub.server_address[1]}"} if control else {}))
    if r is not None:
        reply, g = run_goal(r, 1.5)
        check("a recording with a non-sensor topic (/belief/pose) is refused: the goal is cancelled, and `runner.json` says which recording and why",
              g is not None and g.part_refused and "/belief/pose" in g.part_refused and "goal.cancel" in api_calls and g.summary().get("part_refused") == g.part_refused,
              (g and g.part_refused, api_calls))
        official = keys.run_dir(r.data, reply["run_key"])
        try:
            leaked = [p for _, k, p in mcapio.read(official, keep_raw=True) if k == "sensor"]
        except Exception as e:      # noqa: BLE001 - a run that was never compacted may not be readable: that is not a record of the refused topic either
            leaked = []
        check("... and nothing of it is in the official run", not any(p["topic"] == "/belief/pose" for p in leaked), leaked[:1])
        r.close()
    stub.shutdown()

    # --- the batch courses (RFC-0053 1.3a): one recording per copy, handed to the copy `Remote` builds -----------------------------------------------------------------------------
    from outpost_runner import hostsession, partrecord, remote
    from runfile.truthcopy import TruthLog
    navapi.subprocess.Popen = real_popen        # a Remote starts a real stand-in navigator
    STAND_IN = tmp / "stand_in.py"
    STAND_IN.write_text("""
import argparse, json, os, socketserver, sys, threading, time
from runfile import keys, mcapio
ap = argparse.ArgumentParser()
for flag in ("--bind", "--data", "--scene", "--name"):
    ap.add_argument(flag)
a, _ = ap.parse_known_args()
# not the environment: a navigator's carries only the allowlist's names (RFC-0053 part 2), so the test's setting is in a file beside this one
cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "stand_in.json")))
key = keys.make_key("r2", a.scene, a.name)
start = time.time_ns()
rec = mcapio.Recorder(keys.run_dir(a.data, key), mcapio.new_run(key, {"name": "r2", "radius": 0.1, "height": 0.1}, a.scene, "goal-run", start, "writer"))
class H(socketserver.StreamRequestHandler):
    def handle(self):
        for line in self.rfile:
            req = json.loads(line)
            m = req["method"]
            if m == "hello":
                r = {"name": "stand-in", "version": "0", "contract": cfg["contract"], "kinds": ["point"], "camera": False}
            elif m == "goal.start":
                for i in range(1, 16):
                    time.sleep(0.1)
                    rec.add(i / 10, "tick", {"belief": [0.01 * i, 0.0, 0.0], "t_src": i / 10, "raw": {"wall_ns": start + i * 100_000_000}})
                r = {"run_key": key}
            elif m == "goal.status":
                r = {"state": "reached", "reason": "said by the stand-in", "result": {"time_s": 1.5}, "broken": None, "pose": [0, 0, 0]}
            else:
                r = {"ok": True}
            self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": r}) + "\\n").encode()); self.wfile.flush()
            if m == "stop":
                rec.close()
                os._exit(0)
socketserver.UnixStreamServer(a.bind, H).serve_forever()
""")
    (tmp / "stand_in.json").write_text(json.dumps({"contract": CONTRACT}))
    chost = types.SimpleNamespace(source=tmp / "host-source", kind="pollen-duck-sim", truth_port=1, microduck_rl=None,
                                  sockets={"robot": tmp / "r.sock", "depth": tmp / "d.sock", "map": tmp / "m.sock"})
    session = hostsession.Session("r2", "real", url)
    check("a session's row names the reader's control address (the batch courses read it where the referee does), and a row with no reader names none",
          hostsession.reader_control(session.row()) == reader["control"] and hostsession.reader_control({"robot": "r"}) is None and partrecord.begin(types.SimpleNamespace(row=lambda: {"robot": "r"})) is None,
          session.row().get("sensors"))

    def course_remote(out, name, part, copy=None, key="r2/apartment/course"):
        out.mkdir(parents=True, exist_ok=True)
        return remote.Remote(chost, out, "apartment", name, tmp / "course-data", key, TruthLog(), copy=copy, part=part, payload=[sys.executable, str(STAND_IN)])

    # one Remote, one copy: the run a go-to or a challenge seed writes
    part = partrecord.begin(session)
    check("a course takes the reader's controller before it builds its Remote, recording the streams that run", part is not None and part.path is not None, part and part.path)
    refused = None
    try:
        partrecord.begin(session)
    except Exception as exc:        # noqa: BLE001 - the refusal's type is checked below
        refused = exc
    check("a second course on a reader whose controller is held is refused `reader_refused`, in a sentence (never skipped)",
          getattr(refused, "code", None) == "reader_refused" and "holds the controller" in str(refused), refused)
    nav = course_remote(tmp / "course1", "c1", part, key="r2/apartment/c1")
    nav.go_to((1.0, 0.0), 5)
    nav.close()
    run = keys.run_dir(tmp / "course-data", "r2/apartment/c1")
    recs = mcapio.read(run, keep_raw=True)
    topics = sorted({p["topic"] for _, k, p in recs if k == "sensor"})
    parts_field = next(p for _, k, p in recs if k == "run").get("parts") or []
    check("a course run on the stand-in reader has the reader's topics in its official run, and `parts` names the recording",
          {"/r2/depth", "/r2/color"} <= set(topics) and len(parts_field) == 1 and parts_field[0]["recording"] == part.path.name
          and parts_field[0]["rate_hz"] == 2.0, (topics, parts_field))
    after = Seam(reader["control"])
    check("... and the course's end stopped the recording and released the controller", after("record.status")["result"].get("recording") is False and "result" in after("controller.acquire"), after("record.status"))
    after.close()
    time.sleep(0.3)

    # two Remotes on one copy (the evaluation's goals): one recording, in one part, with the records of both windows
    part = partrecord.begin(session)
    first = course_remote(tmp / "course2", "c2-g1", part, key="r2/apartment/c2")
    first.go_to((1.0, 0.0), 5)
    first.close(finish=False)
    check("a course whose runs share a copy holds one recording across them: the controller is still the course's after the first run closed",
          "error" in Seam(reader["control"])("controller.acquire") and part.path is not None and part._sock is not None)
    second = course_remote(tmp / "course2b", "c2-g2", part, copy=first.copy, key="r2/apartment/c2")
    second.go_to((1.0, 0.0), 5)
    second.close()
    recs = mcapio.read(keys.run_dir(tmp / "course-data", "r2/apartment/c2"), keep_raw=True)
    run_rec = next(p for _, k, p in recs if k == "run")
    sensor_t = [t for t, k, _ in recs if k == "sensor"]
    ticks_t = [t for t, k, _ in recs if k == "tick"]
    check("... one `parts` entry for the course, and the reader's records are placed in both windows (the second's at its offset)",
          len(run_rec.get("parts") or []) == 1 and any(t < 1.6 for t in sensor_t) and any(t > first.copy.offset - 0.5 for t in sensor_t) and len(ticks_t) == 30, (run_rec.get("parts"), sensor_t[:3], sensor_t[-3:], len(ticks_t)))
    check("... and the second Remote's close stopped it: the controller is free", "result" in Seam(reader["control"])("controller.acquire"), "")
    part.stop()
    time.sleep(0.3)
finally:
    robots.get, navapi.subprocess.Popen, navapi.NavRunner.api, navapi.NavRunner._connect = real_get, real_popen, real_api, real_connect
    navapi.GoalWatch.start, registry.module = real_start, real_module
    robots._resolved.clear()
    os.environ.pop(installation.ENV, None)
    try:
        call("/down", {"robot": "r2"})
        end = time.monotonic() + 15
        while time.monotonic() < end and call("/status")["robots"]["r2"]["state"] != "down":
            time.sleep(0.1)
    finally:
        svc.shutdown()

print()
print("PART HAND-OFF", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
