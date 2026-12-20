"""RFC-0044 step 6b: the learned controller is chosen by the profile only. No command line of the runner takes
--local-controller, --model, --model-rate, --lateral, --floor or --pivot (a stored profile version names the model and its options:
`outpost-runner profile candidate`), and --depth-impairment stays a per-run seed (the operator, 2026-12-20). Read from each program's
--help, run as the program, so a flag kept in any parser fails here."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GONE = ("--local-controller", "--model", "--model-rate", "--lateral", "--floor", "--pivot")
FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def flags(cmd, cwd):
    p = subprocess.run(cmd + ["--help"], cwd=cwd, capture_output=True, text=True, timeout=120)
    return p.returncode, set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", p.stdout))


PROGRAMS = [      # the runner's own; the duck's navigator and payload are robots/duck/tests/test_local_controller.py's, the generic payload test_generic_payload.py's
    ("outpost-runner challenge", [sys.executable, "-m", "outpost_runner.main", "challenge"], ROOT / "libs/runner", False),
    ("outpost-runner explore", [sys.executable, "-m", "outpost_runner.main", "explore"], ROOT / "libs/runner", False),
    ("outpost-runner referee", [sys.executable, "-m", "outpost_runner.main", "referee"], ROOT / "libs/runner", False),
]
for name, cmd, cwd, takes_models in PROGRAMS:
    code, seen = flags(cmd, cwd)
    check(f"{name}: --help answers", code == 0, code)
    check(f"must fail: {name} takes none of {', '.join(GONE)}", not (seen & set(GONE)), sorted(seen & set(GONE)))
    if takes_models:
        check(f"{name}: --models (the installation's folder, where the profile's model is found) stays", "--models" in seen, sorted(seen))
    check(f"{name}: --depth-impairment stays, a per-run seed", "--depth-impairment" in seen, sorted(seen))

print(("FAIL test_flags_gone: " + str(FAILS)) if FAILS else "PASS test_flags_gone")
sys.exit(1 if FAILS else 0)
