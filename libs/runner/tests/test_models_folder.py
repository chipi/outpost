"""The models folder reaches the navigator (RFC-0044 section 4.3): the runner reads the installation's `models` key and hands the folder on as `--models DIR`, as it
hands `--profile`, in both of its ways to start a navigator (the referee's NavRunner and a course's Remote); the navigator's environment still lacks the installation
(ADR-0022, the operator's decision i: the allowlist of runfile.childenv). An installation with no `models` gives no `--models`. Stand-in processes: nothing starts.
Run: cd libs/runner && uv run python tests/test_models_folder.py"""

import atexit
import json
import os
import shutil
import tempfile
import types
from pathlib import Path

from outpost_runner import navapi, remote, robots
from runfile import installation, registry

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="models-folder-"))
atexit.register(shutil.rmtree, tmp, True)
tempfile.tempdir = str(tmp)
profile = {"profile_version": 4, "id": "rover", "label": "Rover", "kind": "rover",
           "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"}, "physicalParameters": {"maximumSpeed": 0.5}},
           "control": {"deadman_s": 0.5, "lease_s": 20.0}, "footprint": {"radius_m": 0.1, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
           "evaluator": {"fall_z_m": 0.05, "drop_margin_m": 0.15, "reached_m": 0.25, "bounds_margin_m": 0.05},
           "locomotion": {"cruise_mps": 0.3}, "plugins": {"locomotion": "wheels@1"}, "variants": {"sim": {}, "real": {}}}
own = tmp / "own.json"
own.write_text(json.dumps(profile))
fake = types.SimpleNamespace(NAME="rover", PAYLOAD=["rover-payload"], NAVIGATOR_API=["rover-nav"], SIM=tmp, PROFILE=own)
robots.get = lambda name=None: fake
registry.module = lambda name, inst=False: fake
FOLDER = tmp / "the-models"


def install(models):
    f = tmp / "installation.json"
    f.write_text(json.dumps({"installation": 1, "robots": {"rover": {"profile": str(own)}}, **({"models": str(models)} if models else {})}))
    os.environ[installation.ENV] = str(f)
    robots._resolved.clear()


started = []


class Stop(Exception):
    pass


class Proc:
    pid, returncode = 4242, None

    def __init__(self, cmd, **kw):
        started.append((list(cmd), dict(kw.get("env") or {})))
        self.cmd = cmd

    def poll(self):
        return None

    def terminate(self):
        pass

    def wait(self, t=None):
        pass


class Copy:
    rec, follower = None, types.SimpleNamespace(dir=tmp / "no-run")

    def __init__(self, *a, **kw):
        pass

    def pump(self):
        pass


def after(cmd, flag):
    return cmd[cmd.index(flag) + 1] if flag in cmd else None


host = types.SimpleNamespace(sockets={"robot": tmp / "r.sock", "depth": tmp / "d.sock", "map": tmp / "m.sock", "gate": tmp / "g.sock"}, truth_port=None,
                             kind="pollen-duck-sim", microduck_rl=None, source=tmp / "host-source")
real_popen, real_connect, real_api = navapi.subprocess.Popen, navapi.NavRunner._connect, navapi.NavRunner.api     # navapi and remote share one `subprocess`
mode = {"stop": False}


def stub(cmd, *a, **kw):
    if cmd[0] == "git":
        return real_popen(cmd, *a, **kw)         # the run's build reads the commit
    started.append((list(cmd), dict(kw.get("env") or {})))
    if mode["stop"]:
        raise Stop                                # a course's navigator: nothing more is built than its command
    return Proc(cmd, **kw)


navapi.subprocess.Popen = stub
navapi.NavRunner._connect = lambda self: None
navapi.NavRunner.api = lambda self, method, params=None: {"name": "rover", "version": "1", "contract": "1.0", "kinds": [], "camera": False}
remote.TruthCopy = Copy


def referee(name):
    started.clear()
    mode["stop"] = False
    navapi.NavRunner(host, tmp / "data", tmp / name)
    return started[-1]


def course(name):
    started.clear()
    mode["stop"] = True
    out = tmp / f"{name}-course"
    out.mkdir()
    try:
        remote.Remote(host, out, "apartment", name, tmp / "data", f"rover/apartment/{name}", truth_log=types.SimpleNamespace(nearest=None))
    except Stop:
        pass
    return started[-1]


try:
    install(FOLDER)
    for label, start in (("the referee's navigator (NavRunner)", referee), ("a course's navigator (Remote)", course)):
        cmd, env = start("with")
        check(f"{label}: --models is the installation's folder", after(cmd, "--models") == str(FOLDER), cmd)
        check(f"{label}: its environment still lacks the installation (and the tokens)", "OUTPOST_INSTALLATION" not in env and "OUTPOST_TRUTH_TOKEN" not in env, sorted(env)[:6])
        check(f"{label}: the profile is still handed as --profile, as before", after(cmd, "--profile") == str(own), cmd)
    install(None)
    for label, start in (("the referee's navigator (NavRunner)", referee), ("a course's navigator (Remote)", course)):
        cmd, env = start("without")
        check(f"{label}: an installation with no `models` hands no --models", "--models" not in cmd, cmd)
    check("the navigator is never given the installation file as an argument either", str(tmp / "installation.json") not in cmd, cmd)
finally:
    navapi.subprocess.Popen, navapi.NavRunner._connect, navapi.NavRunner.api = real_popen, real_connect, real_api

print("\nMODELS FOLDER " + ("FAIL" if failures else "PASS"))
raise SystemExit(1 if failures else 0)
