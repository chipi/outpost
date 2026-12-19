"""outpost-runner referee on a real robot (DUCK-BRINGUP.md N2; ADR-0022, ADR-0040 decision 11): the host service's row for a `real` entry has a host of the kind `real` (the
sockets the installation names, no truth, no simulator), and that is all the referee needs: it reads it from the service as it reads a simulator's (`referee_host`), starts the
navigator on the gate and the sockets, serves no camera, samples no truth, places nothing (`by_hand`), counts the navigator's connections to the referee's own port and finds none,
and the run it records says `real` (the profile's real variant, no simulator in its build, no truth). A stand-in robot, host service and navigator process: nothing starts.
Run: cd libs/runner && uv run python tests/test_navapi_real.py"""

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


tmp = Path(tempfile.mkdtemp(prefix="navapi-real-"))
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
    pid, returncode = os.getpid(), None        # a process with no connection to anything: the count of its connections is the real function's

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
navapi.CameraServer, navapi.Sampler, navapi.TruthGuard, navapi.TruthCopy = Camera, Sampler, Guard, copy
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


GATE = tmp / "g.sock"


def description(without=()):
    """What the host service gives as `host_json` for a real entry."""
    sockets = {"gate": str(GATE), "robot": str(tmp / "r.sock"), "depth": str(tmp / "d.sock"), "map": str(tmp / "m.sock")}
    for n in without:
        del sockets[n]
    return {"host": 1, "kind": "real", "robot": "rover", "sockets": sockets}


def real_host(without=()):
    return outpost_host.parse(description(without), tmp / "service")


def runner(name, on=None, **kw):
    for k in made:
        made[k].clear()
    try:
        r = navapi.NavRunner(on or real_host(), tmp / "data", tmp / name, **kw)
    except Exception as e:      # noqa: BLE001 - said by the check, not a crash of the script
        return None, f"{type(e).__name__}: {e}"
    return r, None


def goal(r, guardrails):
    r.goal = None
    r.call("goal.start", {"kind": "point", "goal": [0, 0], "conditions": {"guardrails": guardrails}})
    return r.goal


import hostservice

try:
    # --- the referee reads its host from the host service's row, which is a real robot's: no simulator row anywhere --------------------------------------
    srv, url = hostservice.serve("rover", "real", description)
    host_url = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        got = navapi.referee_host(host_url, wait_s=3.0)
        check("N2: referee_host takes the host of a `real` row: the kind `real`, no truth, the sockets the service named",
              got.kind == "real" and not outpost_host.has_truth(got) and outpost_host.gate(got) == GATE and outpost_host.socket(got, "depth") == tmp / "d.sock", got)
    except SystemExit as exc:
        check("N2: referee_host takes the host of a `real` row", False, exc)
    finally:
        srv.shutdown()
        srv.server_close()

    # --- the referee on it: the navigator is given the gate and the sockets, and nothing of a truth -------------------------------------------------------
    r, err = runner("real")
    cmd = made["popen"][0].cmd if made["popen"] else []
    check("N2: the referee starts on a real host and hands the navigator the gate as --robot and the depth and map sockets, no --camera, and no camera is served",
          r is not None and cmd[cmd.index("--robot") + 1] == str(GATE) and cmd[cmd.index("--depth") + 1] == str(tmp / "d.sock")
          and cmd[cmd.index("--map") + 1] == str(tmp / "m.sock") and "--camera" not in cmd and made["camera"] == [], err or cmd)
    check("N2: it runs the robot's real variant: the navigator is given --variant real, the evaluator reads real",
          r is not None and r.variant == "real" and cmd[cmd.index("--variant") + 1] == "real" and not r.has_truth, cmd)
    g = goal(r, [{"name": "contact"}, {"name": "stuck"}]) if r else None
    check("N2: a goal has no sampler, no truth log, no truth guard and no truth read", g is not None and g.sampler is None and g.truth_log is None and g.guard is None
          and made["sampler"] == [] and made["guard"] == [], (made["sampler"], made["guard"]))
    run = made["copy"][-1].run if made["copy"] else {}
    check("a real run's record says real: no simulator in its build, the truth not available (and why), what no one checked", run.get("build", {}).get("sim") == "real"
          and run.get("build", {}).get("id", "").find("+sim@real+") > 0 and run.get("evaluator_truth", {}).get("available") is False
          and run["evaluator_truth"]["unenforced"] == ["contact"], run)
    check("N2: runner.truth is refused: a real robot has no truth, and none is read for the evaluator either", r is not None
          and (r.call("runner.truth", {}) or {}).get("error", {}).get("code") == "no_truth", r and r.call("runner.truth", {}))
    # truth_connections 0: the count is the real function's, on a navigator process that holds no connection to the referee's own port (the one route a real host has)
    if r is not None and g is not None:
        r.listen_port = 1       # the referee's own port: nothing listens there, and the stand-in navigator holds nothing
        g._count_route()
        g.finish()
        s = json.loads((g.dir / "runner.json").read_text())
        check("truth_connections is 0 on real: one check was made, the most connections found are none", s["truth_connections"] == {"checks": 1, "max": 0}
              and s["truth_samples"] == 0 and s["truth_checked"] == [], s["truth_connections"])
        check("... and runner.json says the same of the record: real build, no truth", s["build"]["sim"] == "real" and s["evaluator_truth"]["available"] is False, s["build"])
    placed = r.call("runner.place", {"start_pose": {"x": 0.0, "y": 1.0, "yaw": 0.0}}) if r else None
    check("N2: runner.place on a real robot is `by_hand` (the operator's word), the host service is not asked", placed is not None and placed.get("state") == "by_hand"
          and r.host_service is None, placed)
    if r:
        r.close()

    # --- what a real host does not have is refused, not guessed -----------------------------------------------------------------------------------------
    r, err = runner("real-nodepth", on=real_host(without=("map",)))
    check("a profile that names a map source on a real host with no map socket is refused naming it (the duck's mapd forward)", r is None and "no 'map' socket" in (err or ""), err)
    with_variant("sim")
    r, err = runner("real-sim-variant")
    check("an installation that runs the robot as `sim` on a real host is refused: a real robot's run is never recorded as a simulator's", r is None and "real" in (err or "")
          and "variant" in (err or ""), err)
    with_variant(None)
    r, err = runner("real-blind", no_truth=True)
    check("--no-truth on a real host (an entry whose referee says truth: false) changes nothing: it has none", r is not None and not r.has_truth, err)
    if r:
        r.close()
finally:
    robots.get, navapi.subprocess.Popen, navapi.NavRunner.api, navapi.NavRunner._connect = real_get, real_popen, real_api, real_connect
    navapi.GoalWatch.start, registry.module = real_start, real_module
    for n, v in reals.items():
        setattr(navapi, n, v)
    robots._resolved.clear()
    os.environ.pop(installation.ENV, None)

print()
print("NAVAPI REAL", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
