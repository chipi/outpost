"""Self-test of scripts/check_names.py: each old name planted in a file fails, the allowlisted B2 leftovers and the folders it does not read pass, a stale
allowlist entry fails, and the tree as it is passes. Run by `make check-boundaries`.

    python3 scripts/test_check_names.py"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_names as cn  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def run(files: dict, allow=(), whole=False) -> list:
    with tempfile.TemporaryDirectory() as tmp:
        for rel, text in files.items():
            f = Path(tmp) / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
        return cn.check(Path(tmp), list(files), allow=allow, whole=whole)


PLANTED = {
    "a ROBOTICS_LAB_ variable in Python": {"apps/x/src/x/a.py": 'import os\nos.environ.get("ROBOTICS_LAB_FOO")\n'},
    "a NXT_LAB_ variable in a unit file": {"scripts/nightly/x.service": "[Service]\nEnvironment=NXT_LAB_BAR=1\n"},
    "a MINIVIEW_ variable in a script": {"scripts/run.sh": "MINIVIEW_DATA=/x python3 y.py\n"},
    "a variable in a current document": {"libs/x/README.md": "Set `$ROBOTICS_LAB_HOST` first.\n"},
    "a variable in a Makefile": {"Makefile": "go:\n\t@NXT_LAB_DATA=/x ./go\n"},
    "an import of nxt_lab": {"apps/x/src/x/a.py": "from nxt_lab.config import Config\n"},
    "an import of labrunner": {"apps/x/src/x/a.py": "import labrunner\n"},
    "a package folder named lab_x": {"libs/y/src/lab_x/__init__.py": ""},
    "a module file named lab.py": {"libs/y/src/y/lab.py": ""},
    "the retired command outpost-runner pass": {"docs/guides/x.md": "run `outpost-runner pass run profile-check`\n"},
    "a retired pass module": {"libs/y/src/y/a.py": "from outpost_runner import pass_run\n"},
    "the retired record pass.json": {"libs/y/src/y/a.py": "p = d / \"pass.json\"\n"},
    "the retired Make target test-pass": {"Makefile": "x: ## see test-pass\n"},
    "the retired tag pass:<id>": {"libs/y/CONTRACT.md": "tagged `pass:<id>/item`\n"},
    "a project named duck-lab": {"libs/y/pyproject.toml": '[project]\nname = "duck-lab"\n'},
    "a robot-named project outside robots/": {"libs/y/pyproject.toml": '[project]\nname = "ev3-gate"\n'},
    "a robot-named package outside robots/": {"libs/y/src/nxt_gate/__init__.py": ""},
    "a command lab-new": {"libs/y/pyproject.toml": '[project]\nname = "y"\n[project.scripts]\nlab-new = "y:main"\n'},
    "a command named for a robot": {"robots/duck/pyproject.toml": '[project]\nname = "duck"\n[project.scripts]\nduck-new = "duck:main"\n'},
    "an entry-point group with lab": {"libs/y/pyproject.toml": '[project]\nname = "y"\n[project.entry-points."robotics_lab.plugins"]\na = "y:a"\n'},
    "a Make target named for a robot": {"Makefile": "sim-spike3r: ## x\n\t@true\n"},
    "a Make target with lab": {"Makefile": "lab-up:\n\t@true\n"},
    "a Make variable named for a robot": {"Makefile": "DUCK_NEW ?= 1\n"},
    "an image tag nxt-lab-x": {"apps/y/Dockerfile": "FROM nxt-lab-x:2\n"},
}
for what, files in PLANTED.items():
    found = run(files)
    check(f"must fail: {what}", len(found) >= 1, found)

allow = [("env", "NXT_LAB_DATA", None, "B2")]
check("an allowlisted variable passes anywhere", run({"a/b.py": 'X = "NXT_LAB_DATA"\n', "c.md": "`NXT_LAB_DATA`\n"}, allow) == [])
check("a path-bound entry passes only at its path",
      run({"a.md": "$MINIVIEW_X\n"}, [("env", "MINIVIEW_X", "a.md", "w")]) == [] and len(run({"b.md": "$MINIVIEW_X\n"}, [("env", "MINIVIEW_X", "a.md", "w")])) == 1)
check("a stale allowlist entry fails on a whole run", len(run({"a.py": "x = 1\n"}, allow, whole=True)) == 1)
check("a stale allowlist entry is not read on a staged-files run", run({"a.py": "x = 1\n"}, allow, whole=False) == [])
check("the robot's own package under robots/ is allowed", run({"robots/duck/src/duck/__init__.py": "", "robots/duck/pyproject.toml": '[project]\nname = "duck"\n'}) == [])
check("a label is not lab", run({"a/src/b/labels.py": "import labels\n", "libs/c/pyproject.toml": '[project]\nname = "labelling"\n'}) == [])
for where in ("docs/history/a.md", "docs/wip/a.md", "docs/adr/ADR-0001-x.md", "docs/rfc/RFC-0001-x.md", "site/a.html"):
    check(f"{where} is not read", run({where: "ROBOTICS_LAB_X and NXT_LAB_Y\n"}) == [])
check("a recorded run (JSON, MCAP) is not read", run({"runs/a.json": '{"e": "NXT_LAB_X"}', "runs/a.mcap": "NXT_LAB_X"}) == [])
check("a Make recipe line and a := assignment are not targets", run({"Makefile": "A := 1\nok:\n\t@echo sim-duck: x\n"}) == [])

real = cn.check(Path(__file__).resolve().parents[1], cn.tracked(Path(__file__).resolve().parents[1]))
check("the tree: no old name outside the allowlist, no stale entry", real == [], real)

if failures:
    print(f"FAIL test_check_names: {len(failures)} failed: {failures}")
    sys.exit(1)
print("PASS test_check_names")
