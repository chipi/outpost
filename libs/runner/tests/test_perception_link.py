"""The perception process's socket reaches the navigator as `--perception` (RFC-0053 3.4, RFC-0058 a1, contract 1.13), in both of the runner's ways to start one (the referee's
NavRunner, from the host service's perception row, and a course's Remote): only when there is a socket. Without one the command is what it was, item for item; an off or failed row
hands nothing; a navigator older than 1.13 dies of the unknown option and the runner says so. Stand-in processes: no simulator, no model.
Run: cd libs/runner && uv run python tests/test_perception_link.py"""

import atexit
import json
import os
import shutil
import sys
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


tmp = Path(tempfile.mkdtemp(prefix="perception-link-"))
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
SOCK = tmp / "perception.sock"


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


def referee(name, row=None):
    started.clear()
    mode["stop"] = False
    navapi.NavRunner(host, tmp / "data", tmp / name, perception=row)
    return started[-1][0]


def course(name, sock=None):
    started.clear()
    mode["stop"] = True
    out = tmp / f"{name}-course"
    out.mkdir()
    try:
        remote.Remote(host, out, "apartment", name, tmp / "data", f"rover/apartment/{name}", truth_log=types.SimpleNamespace(nearest=None), **({"perception": sock} if sock else {}))
    except Stop:
        pass
    return started[-1][0]


def bare(cmd):
    """The command without what differs from one start to the next: the temporary socket."""
    c = list(cmd)
    c[c.index("--bind") + 1] = "S"
    return c


IMAGE = tmp / "image.sock"
RUNS = {"state": "running", "control": "127.0.0.1:4100", "socket": str(IMAGE)}        # the row's `socket` is the image socket: never the navigator's
try:
    install(None)
    shutil.rmtree(tmp / "same", True)
    plain = bare(referee("same"))
    check("the referee: no perception row, no --perception", "--perception" not in plain, plain)
    for label, row in (("a row with only the image socket (a process before RFC-0058 a2)", RUNS), ("an off row", {"state": "off", "reason": "no gateway block", "navigator_socket": str(SOCK)}),
                       ("a failed row", {"state": "failed", "reason": "died", "navigator_socket": str(SOCK)})):
        cmd = bare(referee("same", row))
        check(f"the referee: {label} starts the navigator with the same command, item for item", cmd == plain, cmd)
    cmd = bare(referee("same", {**RUNS, "navigator_socket": str(SOCK)}))
    check("the referee: a row with a socket adds `--perception SOCKET` and changes nothing else",
          after(cmd, "--perception") == str(SOCK) and [v for i, v in enumerate(cmd) if i not in (cmd.index("--perception"), cmd.index("--perception") + 1)] == plain, cmd)
    check("the referee: neither the process's control address nor the image socket is in the command (ADR-0022)", not any("4100" in v or v == str(IMAGE) for v in cmd), cmd)
    env = started[-1][1]
    check("... nor in the navigator's environment", not any("4100" in v or str(IMAGE) in v for v in env.values()), sorted(env))
    a, b = course("c1"), course("c2", SOCK)
    strip = lambda c: [v.replace("c1", "N").replace("c2", "N") for v in bare(c)]
    k = b.index("--perception") if "--perception" in b else None
    check("a course: no socket, no --perception; with one, `--perception SOCKET` is all that is added",
          "--perception" not in a and k is not None and b[k + 1] == str(SOCK) and strip(b[:k] + b[k + 2:]) == strip(a), (a, b))
finally:
    navapi.subprocess.Popen, navapi.NavRunner._connect, navapi.NavRunner.api = real_popen, real_connect, real_api

# an old navigator: its parser does not know the option
old = tmp / "old.py"
old.write_text("import argparse\nap = argparse.ArgumentParser()\nfor k in ('robot', 'depth', 'map', 'bind', 'client', 'data', 'out', 'scene', 'name', 'variant', 'profile'):\n    ap.add_argument('--' + k)\nap.parse_args()\n")
fake.NAVIGATOR_API = fake.PAYLOAD = [sys.executable, str(old)]
try:
    navapi.NavRunner(host, tmp / "data", tmp / "old-nav", perception={**RUNS, "navigator_socket": str(SOCK)})
    said = "started"
except RuntimeError as e:
    said = str(e)
check("the referee: a navigator that does not take --perception fails to start, and the message says that and names the log",
      "does not take --perception" in said and "navigator.log" in said, said)
(tmp / "old-course").mkdir()
try:
    remote.Remote(host, tmp / "old-course", "apartment", "old", tmp / "data", "rover/apartment/old", truth_log=types.SimpleNamespace(nearest=None), perception=SOCK)
    said = "started"
except remote.PayloadError as e:
    said = str(e)
check("a course: the same, as a PayloadError naming payload.log", "does not take --perception" in said and "payload.log" in said, said)
fake.NAVIGATOR_API = [sys.executable, "-c", "raise SystemExit(3)"]
try:
    navapi.NavRunner(host, tmp / "data", tmp / "other", perception={**RUNS, "navigator_socket": str(SOCK)})
    said = "started"
except RuntimeError as e:
    said = str(e)
check("must fail: a navigator that dies of something else is not said to refuse --perception", "ended before it answered" in said and "--perception" not in said, said)

print("\nPERCEPTION LINK " + ("FAIL" if failures else "PASS"))
raise SystemExit(1 if failures else 0)
