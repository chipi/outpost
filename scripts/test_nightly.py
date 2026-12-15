"""Self-test of scripts/nightly/nightly-sim.sh's load guard and plan, with no simulator and no make: a loaded machine ends 75 and runs nothing,
a quiet one reaches the targets (a stub `make` on PATH records what it was asked), a failing target fails the night, and the unit files name the script.

    python3 scripts/test_nightly.py"""

import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "nightly" / "nightly-sim.sh"
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="nightly-"))
stub = tmp / "bin"
stub.mkdir()
calls = tmp / "calls"


def make_stub(code: int) -> None:
    f = stub / "make"
    f.write_text(f'#!/bin/sh\necho "make $*" >> {calls}\necho "PASS stub"\nexit {code}\n')
    f.chmod(f.stat().st_mode | stat.S_IXUSR)


def run(load: str, wait: int = 0, args=()):
    la = tmp / "loadavg"
    la.write_text(f"{load} 1.00 1.00 1/100 1\n")
    env = dict(os.environ, LOADAVG_FILE=str(la), LOAD_WAIT_S=str(wait), NIGHTLY_DIR=str(tmp / "n"), PATH=f"{stub}:{os.environ['PATH']}")
    calls.unlink(missing_ok=True)
    p = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60)
    return p, calls.read_text().splitlines() if calls.exists() else []


make_stub(0)
p, asked = run("12.50")
check("load 12.5, no wait left: ends 75, says it skipped, and runs no target", p.returncode == 75 and "NIGHTLY SKIPPED" in p.stdout and asked == [], (p.returncode, asked))
p, asked = run("7.99")
check("load 7.99: both duck targets run, in order, and the night passes",
      p.returncode == 0 and asked == ["make sim-duck", "make test-core-path ROBOT=duck ENV=pollen"] and "NIGHTLY DUCK PASS" in p.stdout, (p.returncode, asked))
p, asked = run("8.00")
check("load exactly at the limit is not below it: skipped", p.returncode == 75 and asked == [], (p.returncode, asked))
make_stub(2)
p, asked = run("1.00")
check("a failing target fails the night (and the next target still runs)", p.returncode == 1 and len(asked) == 2 and "NIGHTLY DUCK FAIL" in p.stdout, (p.returncode, asked))
p, asked = run("12.50", args=("--dry-run",))
check("--dry-run names the plan, says it would wait, and starts nothing", p.returncode == 0 and "would wait" in p.stdout and asked == [], p.stdout[-200:])

service = (ROOT / "scripts" / "nightly" / "outpost-nightly.service").read_text()
timer = (ROOT / "scripts" / "nightly" / "outpost-nightly.timer").read_text()
exec_start = next((line.split("=", 1)[1] for line in service.splitlines() if line.startswith("ExecStart=")), "")
# the unit names this machine's checkout; any checkout (a CI runner's) checks the path inside the repository
check("the service runs this script, as a oneshot",
      exec_start.endswith("/" + str(SCRIPT.relative_to(ROOT))) and "Type=oneshot" in service, exec_start)
check("the timer fires that service, nightly", "Unit=outpost-nightly.service" in timer and "OnCalendar=" in timer)
check("the script is executable", os.access(SCRIPT, os.X_OK))
print("NIGHTLY SELF-TEST", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
