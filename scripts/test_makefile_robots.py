"""Self-test of the Makefile's `robots` target: the command the pages' "not built on this machine (make robots)" names
plans (make -n; nothing is built) the duck's meshes on a machine with no Pollen checkout (a fresh worktree on any machine) by falling back to build-robot ROBOT=duck.

    python3 scripts/test_makefile_robots.py"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def plan(**var) -> str:
    args = ["make", "-n", "-C", str(ROOT), "robots"] + [f"{k}={v}" for k, v in var.items()]
    return subprocess.run(args, capture_output=True, text=True).stdout


pollen = plan(MUJOCO_PYTHON=sys.executable)
check("with a MuJoCo python, robots plans to build from it", f"{sys.executable} robots/duck/from_mjcf.py" in pollen and "fetch-simulator ENV=pollen" not in pollen, pollen)
absent = plan(MUJOCO_PYTHON="/nonexistent/python")
check("without one, robots falls back to the pinned model and a venv of its own (build-robot ROBOT=duck)",
      "simulator-mujoco-venv" in absent and "from_mjcf.py" in absent and "/nonexistent/python" not in absent, absent)

def core_path(**var):
    p = subprocess.run(["make", "-n", "-C", str(ROOT), "test-core-path"] + [f"{k}={v}" for k, v in var.items()], capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


code, out, err = core_path(ROBOT="nxt-shooterbot", ENV="mujoco")
check("test-core-path without VERIFY writes nothing: no stages file, no verify_write", code == 0 and "verify_write" not in out and "--stages-out" not in out, out[-300:])
code, out, err = core_path(ROBOT="nxt-shooterbot", ENV="mujoco", VERIFY=1)
check("VERIFY=1 has the core path write its stages, and writes the summary only after the whole recipe passed (verify_write is last)",
      code == 0 and "--stages-out" in out and "verify_write.py" in out and out.index("test_core_path.py") < out.index("sim_nxt.py") < out.index("verify_write.py"), out[-600:])
code, out, err = core_path(ROBOT="nxt-shooterbot", ENV="real", VERIFY=1)
check("VERIFY=1 with ENV=real is refused by the Makefile itself, planning nothing: real is the operator's (AGENTS.md rule 6)",
      code != 0 and "real" in err and "operator" in err and "test_core_path" not in out, (code, err[-300:]))
code, out, err = core_path(ROBOT="nxt-shooterbot", ENV="mujoco", VERIFY=1, VERIFY_OUT="/x/out")
check("VERIFY_OUT=<dir> sends verify_write.py's records there", code == 0 and 'verify_write.py --robot nxt-shooterbot --env mujoco --stages' in out and '--out "/x/out"' in out, out[-300:])
code, out, err = core_path(ROBOT="nxt-shooterbot", ENV="mujoco", VERIFY=1, ARGS="--only wall")
check("VERIFY=1 with ARGS (a subset of the suite) is refused: a subset verifies nothing", code != 0 and "whole default suite" in err and "test_core_path" not in out, (code, err[-200:]))

code, out, err = core_path(ROBOT="bench-rig", ENV="mujoco")
check("test-core-path ROBOT=bench-rig is refused by the Makefile itself, with a sentence that points to make test-bench-rig, planning nothing (the rig has no navigator, goal or scenario suite; it did run sim_nxt.py)",
      code != 0 and "test-bench-rig" in err and "test_core_path" not in out and "sim_nxt.py" not in out, (code, err[-300:]))
code, out, err = core_path(ROBOT="ev3-base", ENV="mujoco")
check("another robot is planned as it was", code == 0 and "sim_ev3.py" in out, (code, err[-200:]))

for robot, flag in (("ev3-track3r", "--robot ev3-track3r"), ("ev3-base-oak", "--robot ev3-base-oak")):
    code, out, err = core_path(ROBOT=robot, ENV="mujoco")
    check(f"an EV3-gate robot ({robot}) takes the EV3's suite and is named to it, by its robot.json's backend and not by a list of names", code == 0 and f"sim_ev3.py {flag}" in out and "sim_nxt.py" not in out, (code, out[-300:]))
code, out, err = core_path(ROBOT="ev3-base-oak", ENV="mujoco", ARGS="--only payload")
check("the payload check (RFC-0039 R7) is asked for by name through ARGS, and only then: the plan has it after the core path's stages", code == 0 and "sim_ev3.py --robot ev3-base-oak --only payload" in out, out[-300:])
for robot in ("ev3-base", "ev3-base-oak", "ev3-track3r", "nxt-shooterbot"):
    code, out, err = core_path(ROBOT=robot, ENV="mujoco")
    check(f"{robot}: a default core path never runs the payload check", code == 0 and "payload" not in out, out[-200:])
code, out, err = core_path(ROBOT="ev3-base", ENV="mujoco")
check("the base is not told its own name (as it was)", code == 0 and "sim_ev3.py --robot" not in out, out[-300:])
code, out, err = core_path(ROBOT="nxt-shooterbot", ENV="mujoco")
check("the NXT keeps its suite", code == 0 and "sim_nxt.py" in out and "sim_ev3.py" not in out, out[-300:])

if failures:
    sys.exit(f"FAIL: {failures}")
print("test_makefile_robots PASS")
