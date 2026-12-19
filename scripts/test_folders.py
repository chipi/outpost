"""Self-test of scripts/folders.py, the program the Makefile, the nightly's script and viewers.sh ask for the lab's folders (ADR-0043): each name's
value is what runfile.layout resolves for the installation; every name at once is KEY=value lines; an installation that names nothing (CI) is a
refusal on stderr with nothing on stdout, so a Makefile target that needs a folder stops, and one that does not is untouched; the Makefile uses it.

    python3 scripts/test_folders.py"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "folders.py"
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def ask(installation, *args):
    env = {**os.environ, "OUTPOST_INSTALLATION": str(installation)}
    p = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env)
    return p.returncode, p.stdout, p.stderr


def plan(installation, *targets, **var):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("OBSERVATORY_", "MISSION_CONTROL_"))}
    p = subprocess.run(["make", "-n", "-C", str(ROOT), *targets, *[f"{k}={v}" for k, v in var.items()]], capture_output=True, text=True,
                       env={**env, "OUTPOST_INSTALLATION": str(installation)})
    return p.returncode, p.stdout, p.stderr


with tempfile.TemporaryDirectory(prefix="lab-paths-", dir=os.environ.get("TMPDIR")) as t:
    tmp = Path(t)
    # the shape of the operator's installation, with scratch paths: it names data, index and state itself
    full = tmp / "full.json"
    full.write_text(json.dumps({"installation": 1, "data": str(tmp / "data"), "index": str(tmp / "old/miniview/index.sqlite"), "state": str(tmp / "home/state")}))
    root = tmp / "root.json"
    root.write_text(json.dumps({"installation": 1, "data": str(tmp / "lab")}))
    none = tmp / "none.json"
    none.write_text(json.dumps({"installation": 1}))
    want_full = {"OBSERVATORY_DATA": tmp / "data", "OBSERVATORY_STATE": tmp / "data/state/observatory", "OBSERVATORY_INDEX": tmp / "old/miniview/index.sqlite",
                 "OBSERVATORY_INDEX_DIR": tmp / "old/miniview", "MISSION_CONTROL_STATE": tmp / "data/state/control", "DEPLOY_STATE": tmp / "data/state/deploy",
                 "NIGHTLY_DIR": tmp / "data/state/nightly", "OUTPOST_STATE": tmp / "home/state"}
    for name, value in want_full.items():
        code, out, err = ask(full, name)
        check(f"{name}: its folder alone on stdout, newline-ended", (code, out) == (0, f"{value}\n"), (code, out, err))
    code, out, err = ask(full)
    check("no name: every one as KEY=value, a line each", code == 0 and dict(l.split("=", 1) for l in out.splitlines()) == {k: str(v) for k, v in want_full.items()}, out)
    code, out, err = ask(root)
    check("the root alone: the defaults under it", code == 0 and f"OBSERVATORY_INDEX={tmp / 'lab/index/index.sqlite'}" in out.splitlines()
          and f"OBSERVATORY_INDEX_DIR={tmp / 'lab/index'}" in out.splitlines(), out)
    code, out, err = ask(none, "OBSERVATORY_DATA")
    check("nothing named: exit 2, stderr names the key, stdout empty", code == 2 and out == "" and "`data`" in err, (code, out, err))
    code, out, err = ask(tmp / "absent.json", "OBSERVATORY_DATA")
    check("no installation file: exit 2, stderr names the file", code == 2 and out == "" and "absent.json" in err, (code, out, err))
    # the old defaults beside the data folder, the new ones absent: refused in one line, and a variable given still works
    (tmp / "state/control").mkdir(parents=True)
    code, out, err = ask(full, "MISSION_CONTROL_STATE")
    check("an old default folder present, the new absent: exit 2, one line naming both and the guide, nothing on stdout",
          code == 2 and out == "" and str(tmp / "state/control") in err and str(tmp / "data/state/control") in err and "migrate-the-layout.md" in err
          and len(err.strip().splitlines()) == 1, (code, out, err))
    code, out, err = ask(full, "OBSERVATORY_DATA")
    check("... a folder that has no old default beside it is not refused", code == 0, (code, err))
    code, out, err = plan(full, "up-mission-control", MISSION_CONTROL_STATE=str(tmp / "state/control"))
    check("... and `make` given the folder explicitly goes on", code == 0 and f"MISSION_CONTROL_STATE_DIR={tmp / 'state/control'} " in out, (code, err[-300:]))
    code, out, err = plan(full, "up-mission-control")
    check("... and `make` without it stops", code != 0 and "migrate-the-layout.md" in err, (code, err[-300:]))
    code, out, err = ask(full, "NOT_A_NAME")
    check("an unknown name: exit 2 with the known names", code == 2 and out == "" and "OBSERVATORY_DATA" in err, (code, out, err))
    code, out, err = ask(none, "--help")
    check("--help runs", code == 0 and "folders" in out, (code, err))

with tempfile.TemporaryDirectory(prefix="lab-paths-make-", dir=os.environ.get("TMPDIR")) as t:
    tmp = Path(t)
    inst = tmp / "i.json"
    inst.write_text(json.dumps({"installation": 1, "data": str(tmp / "d"), "index": str(tmp / "old/miniview/index.sqlite")}))
    code, out, err = plan(inst, "up-observatory")
    check("make up-observatory hands compose the data folder and the index folder from the installation",
          code == 0 and f"OBSERVATORY_DATA={tmp / 'd'} " in out and f"OBSERVATORY_INDEX_DIR={tmp / 'old/miniview'} " in out, (code, out[-500:], err))
    code, out, err = plan(inst, "up-mission-control")
    check("make up-mission-control: the control folder under <data>/state", code == 0 and f"MISSION_CONTROL_STATE_DIR={tmp / 'd/state/control'} " in out, (code, out[-300:], err))
    code, out, err = plan(inst, "up-observatory", OBSERVATORY_DATA="/x/data")
    check("a variable given on the command line wins", code == 0 and "OBSERVATORY_DATA=/x/data " in out, (code, out[-300:]))
    bare = tmp / "bare.json"
    bare.write_text(json.dumps({"installation": 1}))
    code, out, err = plan(bare, "up-observatory")
    check("an installation naming no `data`: a target that needs a folder stops, saying what to name", code != 0 and "OBSERVATORY_DATA" in err and "`data`" in err, (code, err[-300:]))
    for target in ("help", "lint", "test-deploy", "test-makefile"):
        code, out, err = plan(bare, target)
        check(f"... and `make {target}`, which uses no folder, plans without one", code == 0 and "not set" not in err, (code, err[-300:]))

make = (ROOT / "Makefile").read_text()
check("the Makefile's paths come from the script, not from a path of this machine", "scripts/folders.py" in make and "/work/robotics-lab/" not in make, "")
check("the compose files take their folders from variables with no default path",
      all("/work/robotics-lab" not in (ROOT / f).read_text() for f in ("apps/observatory/compose.yml", "apps/mission-control/compose.yml")), "")

if failures:
    sys.exit(f"FAIL: {failures}")
print("folders PASS")
