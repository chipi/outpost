"""A run's build identity and the depth impairment, from the runner (runfile/build.py, outpost_runner.remote.Remote): the official run's
record carries the identity and its parts beside the evaluator's fields, the runner's `--depth-impairment SEED` reaches the payload as
its own option and is the `tof@` part of the identity, and a real robot refuses it before any process starts. No robot's package: a
stand-in registration, no simulator. Run: cd libs/runner && uv run python tests/test_build_record.py"""

import argparse
import atexit
import shutil
import subprocess
import tempfile
import re
import types
from pathlib import Path

from outpost_runner import remote, robots
from runfile import build

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="build-record-"))
atexit.register(shutil.rmtree, tmp, True)
own = Path(__file__).resolve().parents[3] / "robots" / "duck" / "profile.json"      # a valid profile, with the simulator's impairment block (off)
fake = types.SimpleNamespace(NAME="rover", PAYLOAD=["rover-payload"], NAVIGATOR_API=["rover-nav"], SIM=tmp, PROFILE=own)
head = subprocess.run(["git", "-C", str(Path(remote.__file__).parent), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()

sim_repo = tmp / "rl"
sim_repo.mkdir()
for args in (("init", "-q"), ("commit", "-q", "--allow-empty", "-m", "x")):
    subprocess.run(["git", "-C", str(sim_repo), "-c", "user.name=t", "-c", "user.email=t@e.com", *args], check=True, capture_output=True)
sim_head = subprocess.run(["git", "-C", str(sim_repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
state = tmp / "state"
state.mkdir()
policy = tmp / "velstand.onnx"
policy.write_bytes(b"walk")
(state / "robotd-duck-a.toml").write_text(f'[policy]\nwalk = "{policy}"\n')
host = types.SimpleNamespace(sockets={"robot": tmp / "r.sock", "depth": tmp / "d.sock", "map": tmp / "m.sock"}, truth_port=1, kind="pollen-duck-sim",
                             microduck_rl=sim_repo, state=state, robot="duck-a")


class Started(Exception):
    pass


def start(variant="sim", profile=None, **kw):
    """Remote up to the payload's start: what its command and its official run's record were; `profile`: the file the robot runs on (default the duck's)."""
    seen = {}
    real_get, real_popen, real_copy = robots.get, remote.subprocess.Popen, remote.TruthCopy
    robots.get = lambda name=None: fake
    robots._resolved.clear()
    robots._resolved["rover"] = (None, profile or own)

    def popen(cmd, *a, **k):
        if cmd[0] == "git":          # the build reads the commit with git through the same subprocess module
            return real_popen(cmd, *a, **k)
        seen["cmd"] = cmd
        raise Started()

    def copy(*a, run=None, **k):
        seen["run"] = run
        return types.SimpleNamespace()
    remote.subprocess.Popen, remote.TruthCopy = popen, copy
    out = tmp / f"run{len(list(tmp.glob('run*')))}"
    out.mkdir()
    tempfile.tempdir = str(tmp)
    try:
        remote.Remote(host, out, "apartment", "r", tmp / "data", "rover/apartment/r", truth_log=types.SimpleNamespace(nearest=None),
                      variant=variant, run={"kind": "challenge"}, **kw)
    except Started:
        pass
    except Exception as e:      # noqa: BLE001 - the refusal is the answer
        seen["error"] = e
    finally:
        remote.subprocess.Popen, remote.TruthCopy, robots.get = real_popen, real_copy, real_get
        robots._resolved.clear()
        tempfile.tempdir = None
    return seen


# ---- the official run's record carries the build ---------------------------------------------------------------------------------
seen = start()
b = (seen.get("run") or {}).get("build") or {}
check("a run on a data folder with no scene file gives it the repository's scene (the Observatory draws it, no manual step)",
      (tmp / "data" / "scenes" / "apartment" / "scene.json").exists())
check("the run record has `build`: the string and its parts", {"id", "brain", "ctrl", "walker", "sim", "tof", "seed", "dirty"} <= set(b), b)
check("brain is this checkout's HEAD, 12 characters (-dirty when a tracked file differs)", b.get("brain", "").startswith(head[:12]), (b.get("brain"), head[:12]))
check("ctrl is the local controller of today, rules@1", b.get("ctrl") == "rules@1", b.get("ctrl"))
check("sim is the simulator checkout's HEAD, 8 characters; walker 8 of the policy file's sha256",
      b.get("sim") == sim_head[:8] and b.get("walker") == build.sha8(policy) != "unknown", b)
check("off by default: tof@off-s0, and the payload is not handed the option",
      b.get("id", "").endswith("+tof@off-s0") and "--depth-impairment" not in seen.get("cmd", []), (b.get("id"), seen.get("cmd")))
check("the runner's own fields stay beside it", (seen.get("run") or {}).get("kind") == "challenge" and "evaluator_truth" in seen["run"], seen.get("run"))

# ---- the impairment, from the runner ------------------------------------------------------------------------------------------------
seen = start(depth_impairment=7)
cmd = seen.get("cmd") or []
check("--depth-impairment SEED reaches the payload as its own option", "--depth-impairment" in cmd and cmd[cmd.index("--depth-impairment") + 1] == "7", cmd)
check("and is the identity's tof part: tof@nvidia-s7", seen["run"]["build"]["id"].endswith("+tof@nvidia-s7")
      and seen["run"]["build"]["tof"] == "nvidia" and seen["run"]["build"]["seed"] == 7, seen["run"]["build"])
seen = start(depth_impairment=0)
check("seed 0 is a seed, not off", "--depth-impairment" in (seen.get("cmd") or []) and seen["run"]["build"]["tof"] == "nvidia", seen.get("cmd"))
seen = start(variant="real", depth_impairment=7)
check("must fail: a real robot refuses it, before any process starts or any run is written",
      isinstance(seen.get("error"), ValueError) and "cmd" not in seen and "run" not in seen, seen.get("error"))
seen = start(variant="real")
check("a real robot with no impairment runs: sim is real, walker unknown", seen["run"]["build"]["sim"] == "real"
      and seen["run"]["build"]["walker"] == "unknown", seen.get("run"))

# ---- the local controller, from the profile (RFC-0044 step 6b: no command line chooses it) -------------------------------------------
import json
model = tmp / "policy.onnx"
model.write_bytes(b"a navigation policy")
sha = __import__("hashlib").sha256(model.read_bytes()).hexdigest()
learned = f"learned@{sha[:8]}"


def learned_profile(**options):
    """The duck's profile with its sim variant naming the model and these options, as `outpost-runner profile candidate` writes one."""
    raw = json.loads(own.read_text())
    sim = raw.setdefault("variants", {}).setdefault("sim", {})
    sim["plugins"] = {**raw["plugins"], **sim.get("plugins", {}), "local_controller": learned}      # a variant's plugins name every interface
    sim["models"] = {"local_controller": {"sha256": sha, "options": {o: bool(options.get(o)) for o in ("lateral", "floor", "pivot")}}}
    f = tmp / f"learned-{'-'.join(sorted(o for o, v in options.items() if v)) or 'plain'}.json"
    f.write_text(json.dumps(raw))
    return f


seen = start(profile=learned_profile())
cmd = seen.get("cmd") or []
check("must fail: a profile naming a learned model is the identity's ctrl part, learned@<8 of its sha256>, not rules@1",
      seen.get("run") and seen["run"]["build"]["ctrl"] == learned and f"+ctrl@{learned}+" in seen["run"]["build"]["id"], seen.get("run", {}).get("build") if seen.get("run") else seen.get("error"))
check("... and the payload is handed no controller option: it reads the profile it is given", not {"--local-controller", "--model"} & set(cmd), cmd)
seen = start(profile=learned_profile(lateral=True, pivot=True))
check("must fail: the profile's options follow in ctrl, in the order lateral, floor, pivot, so the runs are told apart",
      seen.get("run") and seen["run"]["build"]["ctrl"] == f"{learned}-lateral-pivot", seen.get("run", {}).get("build") if seen.get("run") else seen.get("error"))
check("... and none of them is a payload option", not {"--lateral", "--floor", "--pivot"} & set(seen.get("cmd") or []), seen.get("cmd"))
seen = start(profile=learned_profile(floor=True), recover_refusals=True)
check("must fail: -recover follows a learned controller's own suffixes", seen.get("run") and seen["run"]["build"]["ctrl"] == f"{learned}-floor-recover",
      seen.get("run", {}).get("build") if seen.get("run") else seen.get("error"))
seen = start(recover_refusals=True)
cmd = seen.get("cmd") or []
check("recover_refusals reaches the payload as --recover-refusals with the rules too, and -recover follows the controller in ctrl",
      "--recover-refusals" in cmd and seen["run"]["build"]["ctrl"] == "rules@1-recover", (cmd, seen["run"]["build"]))
check("off (the default): no --recover-refusals, ctrl as before", "--recover-refusals" not in (start().get("cmd") or []))
rap = argparse.ArgumentParser()
remote.add_recover_arg(rap)
check("--recover-refusals is its own option (a challenge's), off by default",
      rap.parse_args([]).recover_refusals is False and rap.parse_args(["--recover-refusals"]).recover_refusals is True)
seen = start(nav_fixes=("stuck-gap",), recover_refusals=True)
cmd = seen.get("cmd") or []
check("nav_fixes reach the payload as --nav-fix, and -fix-<name> follows -recover in ctrl",
      cmd[cmd.index("--nav-fix") + 1:cmd.index("--nav-fix") + 2] == ["stuck-gap"] and seen["run"]["build"]["ctrl"] == "rules@1-recover-fix-stuck-gap",
      (cmd, seen["run"]["build"]))
check("none (the default): no --nav-fix", "--nav-fix" not in (start().get("cmd") or []))
seen = start(nav_fixes=("stuck-gap", "stand-memory"))
cmd = seen.get("cmd") or []
check("stand-memory: handed to the payload and in the build tag, the fixes sorted",
      cmd[cmd.index("--nav-fix") + 1:cmd.index("--nav-fix") + 2] == ["stand-memory,stuck-gap"]
      and seen["run"]["build"]["ctrl"] == "rules@1-fix-stand-memory-fix-stuck-gap", (cmd, seen["run"]["build"]))
seen = start(nav_fixes=("sweep-guard", "stand-memory"))
cmd = seen.get("cmd") or []
check("sweep-guard: handed to the payload and in the build tag, after the others (sorted)",
      cmd[cmd.index("--nav-fix") + 1:cmd.index("--nav-fix") + 2] == ["stand-memory,sweep-guard"]
      and seen["run"]["build"]["ctrl"] == "rules@1-fix-stand-memory-fix-sweep-guard", (cmd, seen["run"]["build"]))
fap = argparse.ArgumentParser()
remote.add_nav_fix_arg(fap)
check("--nav-fix: none by default, a named fix parsed", fap.parse_args([]).nav_fix == () and fap.parse_args(["--nav-fix", "stuck-gap"]).nav_fix == ("stuck-gap",))
check("--nav-fix stand-memory parses, with another, sorted", fap.parse_args(["--nav-fix", "stuck-gap,stand-memory"]).nav_fix == ("stand-memory", "stuck-gap"))
check("--nav-fix sweep-guard parses, with another, sorted", fap.parse_args(["--nav-fix", "sweep-guard,stuck-gap"]).nav_fix == ("stuck-gap", "sweep-guard"))
try:
    fap.parse_args(["--nav-fix", "stuck-gap,nonesuch"])
    unknown_taken = True
except SystemExit:
    unknown_taken = False
check("must fail: a fix that does not exist is a usage error, not silently nothing", not unknown_taken)
check("the runner's fixes are the navigator's (navcore.goals.NAV_FIXES)",
      remote.NAV_FIXES == tuple(re.search(r'^NAV_FIXES = \(([^)]*)\)', (Path(__file__).resolve().parents[3] / "libs/navcore/src/navcore/goals.py").read_text(), re.M).group(1)
                                .replace('"', "").replace(" ", "").strip(",").split(",")), remote.NAV_FIXES)
seen = start()
check("the duck's own profile (rules@1): ctrl rules@1, no controller option", "--local-controller" not in (seen.get("cmd") or []) and seen["run"]["build"]["ctrl"] == "rules@1")

check("must fail: the runner has no controller options left (add_controller_args, controller_setting, controller_options are gone)",
      not any(hasattr(remote, n) for n in ("add_controller_args", "controller_setting", "controller_options")))

on_in_profile = types.SimpleNamespace(sensors=types.SimpleNamespace(tof8x8={"impairment": {"enabled": True, "seed": 3}}))
check("a profile version with the impairment on (and no option) is recorded as on, with its seed",
      build.tof(remote.impairment_in_force("sim", None, on_in_profile)) == ("nvidia", 3))
check("the option overrides the profile's setting; a real robot has none", remote.impairment_in_force("sim", 9, on_in_profile) == {"enabled": True, "seed": 9}
      and remote.impairment_in_force("real", None, on_in_profile) is None)

said = lambda **kw: (start(**kw).get("run") or {}).get("sensor_noise")      # noqa: E731
check("the run's own record says the noise it was given and who set it: the option, over a profile that says off", said(depth_impairment=7) == {"applied": True, "seed": 7, "source": "option"}
      and said(depth_impairment=0) == {"applied": True, "seed": 0, "source": "option"})
check("... none given: off, and a real robot too", said() == said(variant="real") == {"applied": False, "seed": None, "source": None}, said())
check("... the profile's own setting is named as its source", remote.sensor_noise("sim", None, on_in_profile) == {"applied": True, "seed": 3, "source": "profile"})
real_profile = robots.profile
def unreadable(variant=None):
    raise ValueError("not a profile")
robots.profile = unreadable
check("... a profile that has no such sensor is off; one that cannot be read is not recorded, never off", remote.sensor_noise("sim", None, types.SimpleNamespace())["applied"] is False
      and remote.sensor_noise("sim", None) is None)
robots.profile = real_profile
real_noise, remote.sensor_noise = remote.sensor_noise, lambda *a: None
check("... and its record says so with a null, never by leaving the field out (the build says off for it)", "sensor_noise" in (r := start()["run"]) and r["sensor_noise"] is None and r["build"]["tof"] == "off")
remote.sensor_noise = real_noise

# ---- the command line ------------------------------------------------------------------------------------------------------------
ap = argparse.ArgumentParser()
remote.add_impairment_arg(ap)
check("the option is --depth-impairment SEED (an integer), absent: None", ap.parse_args([]).depth_impairment is None
      and ap.parse_args(["--depth-impairment", "4"]).depth_impairment == 4)
check("run i of a batch has seed + i; a probe (one fixed seed) keeps it",
      [remote.impairment_seed(4, i) for i in range(3)] == [4, 5, 6] and remote.impairment_seed(None, 2) is None
      and remote.impairment_seed(4, 2, probe=True) == 4)

print()
print("BUILD RECORD", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
