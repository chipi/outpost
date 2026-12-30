"""outpost-runner referee and the camera's face (VIEWER-PLATFORM-PLAN step 4): with no face given (every robot with no reader) the referee serves the camera from
a thread and hands the navigator its socket, as it always did; with the face a host service serves (`face=`), it serves nothing and hands the navigator the face's
socket, and takes nothing of it down. A reader's stream address given (`reader_routes=`) is one more address whose connections from the navigator are counted
(ADR-0022, expected 0); none given, only the truth's (and the referee's own port) is. A stand-in robot, host and navigator process: nothing starts.
Run: cd libs/runner && uv run python tests/test_navapi_face.py"""

import atexit
import json
import os
import shutil
import tempfile
import types
from pathlib import Path

import outpost_host
from outpost_runner import navapi, robots
from runfile import installation, registry
from runfile.navcontract import CONTRACT

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="navapi-face-"))
atexit.register(shutil.rmtree, tmp, True)
profile = {"profile_version": 4, "id": "rover", "label": "Rover", "kind": "rover",
           "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"},
                         "physicalParameters": {"maximumSpeed": 0.5}},
           "control": {"deadman_s": 0.5, "lease_s": 20.0}, "footprint": {"radius_m": 0.1, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
           "evaluator": {"fall_z_m": 0.05, "drop_margin_m": 0.15, "reached_m": 0.25, "bounds_margin_m": 0.05},
           "locomotion": {"cruise_mps": 0.3},
           "localisation": {"source": "mapd"},       # a map source: the navigator is given the map socket (RFC-0038 6d iii, step 9b)
           "plugins": {"locomotion": "wheels@1", "localisation": "mapd@1"}, "variants": {"sim": {}, "real": {}}}
own = tmp / "own.json"
own.write_text(json.dumps(profile))
bare = {k: v for k, v in profile.items() if k != "localisation"}       # a pose only (the NXT's): no localisation block
bare["plugins"] = {"locomotion": "wheels@1"}
bare_file = tmp / "bare.json"
bare_file.write_text(json.dumps(bare))
fake = types.SimpleNamespace(NAME="rover", PAYLOAD=["/bin/false"], NAVIGATOR_API=["rover-nav"], SIM=tmp, PROFILE=own)

made = {"camera": [], "popen": [], "sampler": [], "guard": [], "copy": [], "connections": [], "api": []}


class Camera:
    def __init__(self, host, sock):
        self.path = Path(sock)
        made["camera"].append(self)

    def start(self):
        return self

    def stop(self):
        pass


class Proc:
    pid, returncode = 4242, None

    def __init__(self, cmd, **kw):
        self.cmd = cmd
        made["popen"].append(self)

    def poll(self):
        return None

    def terminate(self):
        pass

    def wait(self, t=None):
        pass


class Sampler:
    def __init__(self, host, on_sample):
        self.samples, self.error = 1, None
        made["sampler"].append(self)

    def start(self):
        pass

    def timing(self):
        return {}

    def stop(self):
        pass

    clock = lambda self: None                # noqa: E731 - no simulated time here: no clock, no rtf_low
    rtf_low = lambda self, below=0.95: None  # noqa: E731


class Guard:
    checked = ["contact"]

    def __init__(self, guardrails, profile=None, scene=None):
        made["guard"].append(guardrails)

    def check(self, pose, z):
        return None


def copy(src, dst, key, truth, run=None):
    c = types.SimpleNamespace(truth=truth, run=run, finish=lambda: None, pump=lambda: None, stats=lambda: {}, ended=[])
    c.truth_ended = c.ended.append
    made["copy"].append(c)
    return c


def connections(pid, address):
    made["connections"].append((pid, address))
    return 1


def api(self, method, params=None):
    made["api"].append((method, params))
    if method == "hello":
        return {"name": "rover", "version": "1", "contract": CONTRACT, "kinds": [], "camera": False}
    if method == "goal.start":
        return {"run_key": f"rover/apartment/g{self.goals}", "profile": None}
    return {}


reals = {n: getattr(navapi, n) for n in ("CameraServer", "Sampler", "TruthGuard", "TruthCopy", "truth_connections")}
real_module = registry.module
real_get, real_popen, real_api, real_connect, real_start = (robots.get, navapi.subprocess.Popen, navapi.NavRunner.api,
                                                             navapi.NavRunner._connect, navapi.GoalWatch.start)
robots.get = lambda name=None: fake
registry.module = lambda name, inst=False: fake
navapi.subprocess.Popen = lambda cmd, *a, **kw: real_popen(cmd, *a, **kw) if cmd[0] == "git" else Proc(cmd, **kw)     # git: the run's build reads the commit
navapi.CameraServer, navapi.Sampler, navapi.TruthGuard, navapi.TruthCopy, navapi.truth_connections = Camera, Sampler, Guard, copy, connections
navapi.NavRunner.api, navapi.NavRunner._connect = api, lambda self: None
navapi.GoalWatch.start = lambda self: self
os.environ[installation.ENV] = str(tmp / "installation-missing.json")
robots._resolved.clear()


variants = []
real_read = robots.read_profile


def read_profile(path, variant="sim"):
    variants.append(variant)
    return real_read(path, variant)


def with_variant(value):
    """The installation, naming the robot's variant (or not)."""
    f = tmp / f"installation-{value}.json"
    f.write_text(json.dumps({"installation": 1, "robots": {"rover": {"variant": value} if value else {}}}))
    os.environ[installation.ENV] = str(f)


def host(truth, camera=True, without=()):
    socks = {"depth": tmp / "d.sock", "map": tmp / "m.sock", "camera": tmp / "c.sock", "gate": tmp / "g.sock"}
    for name in ("camera",) * (not camera) + tuple(without):
        del socks[name]
    return types.SimpleNamespace(source=tmp / "host-source", kind="pollen-duck-sim", truth_port=7000 if truth else None, microduck_rl=None,
                                 sockets=socks)


def runner(truth, name, camera=True, on=None, **kw):
    for k in made:
        made[k].clear()
    try:
        r = navapi.NavRunner(on or host(truth, camera), tmp / "data", tmp / name, **kw)
    except Exception as e:      # noqa: BLE001 - said by the check, not a crash of the script
        return None, f"{type(e).__name__}: {e}"
    return r, None


def goal(r, guardrails):
    r.goal = None
    r.call("goal.start", {"kind": "point", "goal": [0, 0], "conditions": {"guardrails": guardrails}})
    return r.goal


try:
    # --- no face, no reader: the referee's own camera and the count it always made ------------------------------------------------
    r, err = runner(True, "plain")
    cmd = made["popen"][0].cmd if made["popen"] else []
    check("no face given: the referee serves the camera itself, on the host's camera socket, and hands the navigator --camera with it",
          r is not None and len(made["camera"]) == 1 and made["camera"][0].path == tmp / "c.sock" and cmd[cmd.index("--camera") + 1] == str(tmp / "c.sock"), err or cmd)
    g = goal(r, [{"name": "contact"}]) if r else None
    if g is not None:
        g._count_route()
    check("... and counts the navigator's connections to the truth's address, and to the referee's own port when it has one, as it always did",
          g is not None and made["connections"] == [(4242, ("127.0.0.1", 7000))], made["connections"])
    if r:
        r.listen_port = 7777
        made["connections"].clear()
        g._count_route()
        check("... with the referee's port: two addresses, the truth's first", made["connections"] == [(4242, ("127.0.0.1", 7000)), (4242, ("127.0.0.1", 7777))], made["connections"])
        r.close()

    # --- a face the host service serves: the referee serves nothing, hands the navigator the face's socket --------------------------
    face = tmp / "face.sock"
    face.write_text("")
    r, err = runner(True, "faced", face=face)
    cmd = made["popen"][0].cmd if made["popen"] else []
    check("a face given: no camera server is made by the referee", r is not None and made["camera"] == [] and r.camera is None, err)
    check("... and the navigator is handed the face's socket as --camera, once, with the rest of its command line as it was",
          cmd.count("--camera") == 1 and cmd[cmd.index("--camera") + 1] == str(face) and "--depth" in cmd and "--map" in cmd and "--profile" in cmd, cmd)
    if r:
        r.close()
    check("... closing the referee takes nothing of the face down: its socket is still there (the service stops the face)", face.exists())
    r, err = runner(False, "faced-blind", face=face)
    cmd = made["popen"][0].cmd if made["popen"] else []
    check("a face given to a host with no truth is not handed on: no truth, no camera, as with none", r is not None and "--camera" not in cmd, err or cmd)
    if r:
        r.close()
    r, err = runner(True, "faced-nocam", camera=False, face=face)
    cmd = made["popen"][0].cmd if made["popen"] else []
    check("a face given to a host with no camera socket is not handed on either: the host's kind decides", r is not None and "--camera" not in cmd, err or cmd)
    if r:
        r.close()

    # --- a reader's stream: one more address counted, expected 0 -------------------------------------------------------------------
    r, err = runner(True, "readered", reader_routes=(("127.0.0.1", 8123),))
    g = goal(r, [{"name": "contact"}]) if r else None
    if g is not None:
        g._count_route()
    check("a reader's stream address given: the navigator's connections to it are counted with the truth's (ADR-0022), and the sum is what the run keeps as `max`",
          g is not None and made["connections"] == [(4242, ("127.0.0.1", 7000)), (4242, ("127.0.0.1", 8123))] and g.route["max"] == 2 and g.route["checks"] == 1,
          (made["connections"], g and g.route))
    if r:
        r.close()

    # --- what the service's row says: pure -------------------------------------------------------------------------------------------
    from outpost_runner import hostsession
    check("a row with no `face` gives none, and no reader routes", hostsession.face_of({"robot": "r"}) is None and hostsession.reader_routes({"robot": "r"}) == (),
          (hostsession.face_of({"robot": "r"}), hostsession.reader_routes({"robot": "r"})))
    row = {"robot": "r", "face": {"socket": str(face)}, "sensors": {"r": {"r": {"ws": "ws://127.0.0.1:8123", "control": "127.0.0.1:8124", "recordings": "http://127.0.0.1:8125"}}}}
    check("a row with a face gives its socket", hostsession.face_of(row) == face, hostsession.face_of(row))
    check("... and a reader's routes are its three addresses (the stream, the control seam, the recordings), loopback ports",
          hostsession.reader_routes(row) == (("127.0.0.1", 8123), ("127.0.0.1", 8124), ("127.0.0.1", 8125)), hostsession.reader_routes(row))
    watch = {"robot": "r", "sensors": {"r": {"r": {"name": "r", "ws": "ws://127.0.0.1:8123", "device": {"maker": "Simulator"}, "contract": 1}}}}      # the row of outpost_host.reader for a simulated camera
    check("a reader for watching only: its stream is still counted (ADR-0022), and it gives no control address, so no goal records through it",
          hostsession.reader_routes(watch) == (("127.0.0.1", 8123),) and hostsession.reader_control(watch) is None, (hostsession.reader_routes(watch), hostsession.reader_control(watch)))
finally:
    robots.get, navapi.subprocess.Popen, navapi.NavRunner.api, navapi.NavRunner._connect = real_get, real_popen, real_api, real_connect
    navapi.GoalWatch.start, registry.module = real_start, real_module
    for n, v in reals.items():
        setattr(navapi, n, v)
    robots._resolved.clear()
    os.environ.pop(installation.ENV, None)

print()
print("NAVAPI FACE", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
