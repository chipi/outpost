"""Self-test of scripts/stabilize/night_ab.sh's order around the machine's simulator lock, with no simulator: a stand-in for the operator's host service (8050) whose `down`
and `up` take the flock themselves, as service.py's `_sim_lock` does in its own process. The night of 2026-12-19 ran the script under `outpost-host lock` and its `down`
waited on the lock the script held. Now the duck goes down with no lock held, the loop runs under the lock, and the duck comes back with it released; run under the lock
the script refuses.

    python3 scripts/test_night_ab.py"""

import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(os.environ.get("NIGHT_AB_SCRIPT") or ROOT / "scripts" / "stabilize" / "night_ab.sh")      # NIGHT_AB_SCRIPT: another copy under test
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


if shutil.which("flock") is None:
    print("SKIP no flock(1) on this machine")
    sys.exit(0)

tmp = Path(tempfile.mkdtemp(prefix="night-ab-"))
lock, calls, status = tmp / "lock", tmp / "calls", tmp / "status"
STATE = '{"robots": {"duck": {"state": "%s"%s}}}'
stub = tmp / "outpost-host"
stub.write_text(f"""#!/bin/sh
echo "$1" >> {calls}
set_state() {{ flock -w 2 {lock} -c "echo '$1' > {status}" || {{ echo "$2: the lock was not free" >> {calls}; echo '{STATE % ("up", ', "op": "down"')}' > {status}; exit 1; }}; }}
case $1 in
  down) set_state '{STATE % ("down", "")}' down ;;
  up) set_state '{STATE % ("up", "")}' up ;;
  lock) shift 2; exec flock {lock} env OUTPOST_SIM_LOCK_HELD={lock} "$@" ;;
esac
""")
stub.chmod(stub.stat().st_mode | stat.S_IXUSR)


def run(held: bool = False):
    calls.unlink(missing_ok=True)
    status.write_text(STATE % ("up", ""))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("OUTPOST_SIM_LOCK", "NIGHT_AB"))}
    env.update(NIGHT_AB_HOST=str(stub), NIGHT_AB_OPERATORS=f"file://{tmp}", NIGHT_AB_DRY="1", NIGHT_AB_SETTLE_TRIES="1", NIGHT_AB_SETTLE_S="0", OUTPOST_SIM_LOCK=str(lock))
    if held:
        env["OUTPOST_SIM_LOCK_HELD"] = str(lock)
    p = subprocess.run(["bash", str(SCRIPT), str(tmp / "out")], env=env, capture_output=True, text=True, timeout=60)
    return p, calls.read_text().split() if calls.exists() else []


calls.unlink(missing_ok=True)
p = subprocess.run(["flock", str(lock), str(stub), "down"], capture_output=True, text=True, timeout=60)      # the old order: a down asked while a job holds the lock
check("the stand-in's `down` cannot finish under a lock the caller holds (the 2026-12-19 deadlock)", p.returncode == 1 and "down: the lock was not free" in calls.read_text(), (p.returncode, calls.read_text()))
p, asked = run()
check("the duck goes down, the loop runs under the lock, the duck comes back: down, lock, up, and no `down` found the lock held",
      p.returncode == 0 and asked == ["down", "lock", "up"] and "phase 2 holds the lock" in p.stdout, (p.returncode, asked, p.stdout[-300:], p.stderr[-300:]))
check("... and the duck is up at the end", "up" in status.read_text() and '"op"' not in status.read_text(), status.read_text())
p, asked = run(held=True)
check("run under the simulator lock it refuses before asking the service anything", p.returncode == 2 and asked == [] and "not under the simulator lock" in p.stderr, (p.returncode, asked, p.stderr[-200:]))
shutil.rmtree(tmp, True)
print("FAIL" if failures else "PASS")
sys.exit(1 if failures else 0)
