"""Self-test of scripts/nightly/nightly-sim.sh's load guard and plan, with no simulator and no make: a loaded machine ends 75 and runs nothing,
a quiet one reaches the targets (a stub `make` on PATH records what it was asked), a failing target fails the night, and the unit files name the script.

    python3 scripts/test_nightly.py"""

import datetime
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
    # like VERIFY_OUT=<dir>: a passing target leaves its record in that folder, and nowhere else
    # ARGS="--only payload --payload-out <dir>" (the payload check): a passing target leaves payload-check.json in <dir>/<robot>, and nowhere else
    f.write_text(f'#!/bin/sh\necho "make $*" >> {calls}\nfor a in "$@"; do case $a in ROBOT=*) r=${{a#ROBOT=}};; VERIFY_OUT=*) o=${{a#VERIFY_OUT=}};; ARGS=*payload-out*) q=${{a##*--payload-out }};; esac; done\n'
                 f'[ {code} -eq 0 ] && [ -n "$o" ] && mkdir -p "$o/$r" && echo "{{}}" > "$o/$r/verified-x.json"\n[ {code} -eq 0 ] && [ -n "$q" ] && mkdir -p "$q/$r" && echo "{{}}" > "$q/$r/payload-check.json"\necho "PASS stub"\nexit {code}\n')
    f.chmod(f.stat().st_mode | stat.S_IXUSR)


STATES = tmp / "states"


def say_states(*lines: str) -> None:
    STATES.write_text("#!/bin/sh\n" + "".join(f"echo \"{l}\"\n" for l in lines))
    STATES.chmod(STATES.stat().st_mode | stat.S_IXUSR)


def run(load: str, wait: int = 0, args=()):
    la = tmp / "loadavg"
    la.write_text(f"{load} 1.00 1.00 1/100 1\n")
    env = dict(os.environ, LOADAVG_FILE=str(la), LOAD_WAIT_S=str(wait), NIGHTLY_DIR=str(tmp / "n"), PATH=f"{stub}:{os.environ['PATH']}", STATES_COMMAND=str(STATES))
    calls.unlink(missing_ok=True)
    p = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60)
    return p, calls.read_text().splitlines() if calls.exists() else []


make_stub(0)
say_states("nxt-shooterbot mujoco verified", "ev3-base mujoco verified", "duck pollen draft", "duck real draft")
p, asked = run("12.50")
check("load 12.5, no wait left: ends 75, says it skipped, and runs no target", p.returncode == 75 and "NIGHTLY SKIPPED" in p.stdout and asked == [], (p.returncode, asked))
tree_before = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout
p, asked = run("7.99")
OUTDIR = f"{tmp}/n/{datetime.date.today().isoformat()}/verified"
VERIFY = [f"make test-core-path ROBOT={r} ENV={e} VERIFY=1 VERIFY_OUT={OUTDIR}" for r, e in (("nxt-shooterbot", "mujoco"), ("ev3-base", "mujoco"), ("duck", "pollen"))]
PAYLOAD_DIR = f"{tmp}/n/{datetime.date.today().isoformat()}/payload"
PAYLOAD = f"make test-core-path ROBOT=ev3-base-oak ENV=mujoco ARGS=--only payload --payload-out {PAYLOAD_DIR}"
check("load 7.99: each simulated robot's core path runs with VERIFY=1 (never real), then the kit variant's payload check by name (the opt-in scenario, its record to the night's folder), and the night passes",
      p.returncode == 0 and asked == VERIFY + [PAYLOAD] and "NIGHTLY SIM PASS" in p.stdout, (p.returncode, asked))
check("the payload record is in the night's output folder, never in the checkout, and the night reports it as left there",
      (Path(PAYLOAD_DIR) / "ev3-base-oak" / "payload-check.json").is_file() and "NIGHTLY CHANGED (not committed" in p.stdout and "payload/ev3-base-oak/payload-check.json" in p.stdout
      and "verify" not in PAYLOAD and "VERIFY" not in PAYLOAD, p.stdout[-600:])
check("... and its target has a log of its own", "payload-check-ev3-base-oak.log" in p.stdout and (Path(PAYLOAD_DIR).parent / "payload-check-ev3-base-oak.log").is_file(), p.stdout[-300:])
tree_after = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout
check("the night leaves the checkout's `git status --porcelain` as it was: its records go to $NIGHTLY_DIR/<date>/verified", tree_before == tree_after
      and (tmp / "n" / datetime.date.today().isoformat() / "verified" / "duck" / "verified-x.json").is_file(), (tree_before, tree_after))
check("... and says what it left there, as NIGHTLY CHANGED", "NIGHTLY CHANGED (not committed" in p.stdout and "verified/nxt-shooterbot/verified-x.json" in p.stdout, p.stdout[-500:])
check("... each target has a log of its own, and the registry's reading of every environment is in the output",
      all(f"test-core-path-{r}.log" in p.stdout for r in ("nxt-shooterbot", "ev3-base", "duck")) and "NIGHTLY STATE nxt-shooterbot mujoco verified" in p.stdout
      and "NIGHTLY STALE" not in p.stdout, p.stdout[-600:])
say_states("nxt-shooterbot mujoco stale", "ev3-base mujoco verified", "nxt-shooterbot real stale")
p, asked = run("1.00")
check("an environment that reads stale after the night is reported as stale, by name, and the night says so (the unit's output is the report)",
      "NIGHTLY STALE nxt-shooterbot mujoco" in p.stdout and "NIGHTLY STALE nxt-shooterbot real" in p.stdout and "NIGHTLY SIM PASS (2 stale)" in p.stdout, p.stdout[-400:])
say_states("nxt-shooterbot mujoco verified")
p, asked = run("8.00")
check("load exactly at the limit is not below it: skipped", p.returncode == 75 and asked == [], (p.returncode, asked))
make_stub(2)
p, asked = run("1.00")
check("a failing target fails the night, and every target still runs and is named (the payload check too)", p.returncode == 1 and len(asked) == 4 and "NIGHTLY SIM FAIL" in p.stdout
      and p.stdout.count("EXIT=2") == 4, (p.returncode, asked))
p, asked = run("12.50", args=("--dry-run",))
check("--dry-run names the plan (the payload check among it), says it would wait, and starts nothing", p.returncode == 0 and "would wait" in p.stdout and asked == []
      and "would run: make test-core-path ROBOT=ev3-base-oak ENV=mujoco ARGS=\"--only payload --payload-out" in p.stdout, p.stdout[-300:])

# the recorder: a program of the robot that has to share one processor with a busy one is seen waiting, and the other is named
import json
import time

BUSY = ROOT / "scripts" / "nightly" / "busy.py"
p, _ = run("1.00")
check("the night starts the recorder, reads it at its end, and leaves none running", "NIGHTLY BUSY" in p.stdout
      and subprocess.run(["pgrep", "-f", f"busy.py record {tmp}"], capture_output=True).returncode == 1, p.stdout[-300:])
cpu, spin = min(os.sched_getaffinity(0)), "while True: pass"
fake = tmp / "mapd"
fake.write_text(spin)
pair = [subprocess.Popen([sys.executable, *a, "robotd-duck-a-map.toml"], preexec_fn=lambda n=n: (os.sched_setaffinity(0, {cpu}), os.nice(n))) for a, n in (([str(fake)], 10), (["-c", spin], 0))]
rec = subprocess.Popen([sys.executable, str(BUSY), "record", str(tmp / "busy.jsonl")])
time.sleep(4.5)
for q in (*pair, rec):
    q.kill()
    q.wait()
rows = [json.loads(x) for x in (tmp / "busy.jsonl").read_text().splitlines()]
mine = [t for r in rows[1:] for t in r["threads"] if t["tid"] == pair[0].pid]
check("a robot's program that waits for a processor is recorded with how long and where", len(mine) >= 2 and max(t["waited"] for t in mine) > 100 and all(t["of"] == "mapd" and t["nice"] == min(19, os.nice(0) + 10) and t["on"] == cpu for t in mine), mine)
p = subprocess.run([sys.executable, str(BUSY), "read", str(tmp / "busy.jsonl"), "2"], capture_output=True, text=True)
check("... and the reading names it, and what ran beside it", p.returncode == 0 and "mapd/" in p.stdout and "beside it" in p.stdout, p.stdout)

# the nightly's output folder: NIGHTLY_DIR, else <data>/nightly from the installation; its scratch is never under `data`

inst = tmp / "installation.json"
inst.write_text(json.dumps({"installation": 1, "data": str(tmp / "labdata")}))
la = tmp / "loadavg"
base = {k: v for k, v in os.environ.items() if k not in ("NIGHTLY_DIR", "NIGHTLY_TMP", "OUTPOST_INSTALLATION")}
# this interpreter answers the script's `python3`: a version manager's shim (mise) reads its trust from the HOME the case below replaces, and refuses
base["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{base.get('PATH', '')}"
p = subprocess.run(["bash", str(SCRIPT), "--dry-run"], env={**base, "OUTPOST_INSTALLATION": str(inst), "LOADAVG_FILE": str(la), "HOME": str(tmp / "home")},
                   capture_output=True, text=True, timeout=60)
check("no NIGHTLY_DIR: the output is <data>/nightly (the installation's layout), the scratch is under ~/.cache, not under data",
      p.returncode == 0 and f"output {tmp / 'labdata/nightly'}/" in p.stdout and f"scratch {tmp / 'home/.cache/robotics-lab-nightly'}," in p.stdout, (p.returncode, p.stdout, p.stderr))
p = subprocess.run(["bash", str(SCRIPT), "--dry-run"], env={**base, "OUTPOST_INSTALLATION": str(tmp / "absent.json"), "LOADAVG_FILE": str(la)}, capture_output=True, text=True, timeout=60)
check("no NIGHTLY_DIR and no installation: exit 2 saying what to set", p.returncode == 2 and "NIGHTLY_DIR" in p.stderr, (p.returncode, p.stderr))

# the units are rendered from templates: the operator's values give the bytes of the units that run today; no path of a machine in a template
units = tmp / "units"
r = subprocess.run([sys.executable, str(ROOT / "scripts" / "nightly" / "render_units.py"), "--out", str(units), "--repo", str(ROOT), "--pollen-dir", "/p", "--nightly-dir", "/n"],
                   capture_output=True, text=True)
service = (units / "outpost-nightly.service").read_text()
host_unit = (units / "outpost-host.service").read_text()
timer = (units / "outpost-nightly.timer").read_text()
check("the units render with this checkout's path, Pollen's folder and the nightly's, no @ left", r.returncode == 0 and f"WorkingDirectory={ROOT}\n" in service
      and "Environment=NIGHTLY_DIR=/n\n" in service and "OUTPOST_POLLEN_DIR=/p" in host_unit and "@" not in service + host_unit, r.stderr)
r2 = subprocess.run([sys.executable, str(ROOT / "scripts" / "nightly" / "render_units.py"), "--out", str(tmp / "units2"), "--pollen-dir", "/p"], capture_output=True, text=True)
check("without --nightly-dir the unit names none, and no @ is left", r2.returncode == 0 and "NIGHTLY_DIR" not in (tmp / "units2/outpost-nightly.service").read_text()
      and "@" not in (tmp / "units2/outpost-nightly.service").read_text(), r2.stderr)
r3 = subprocess.run([sys.executable, str(ROOT / "scripts" / "nightly" / "render_units.py"), "--out", str(tmp / "units3")], capture_output=True, text=True)
check("a unit that names Pollen's folder is refused without --pollen-dir, writing nothing", r3.returncode == 2 and not (tmp / "units3").exists(), r3.stderr)
check("no template names a path of this machine", all("/work/" not in (ROOT / "scripts/nightly" / f).read_text() and "/home/" not in (ROOT / "scripts/nightly" / f).read_text()
                                                       for f in ("outpost-nightly.service.in", "outpost-host.service.in", "outpost-nightly.timer")))
exec_start = next((line.split("=", 1)[1] for line in service.splitlines() if line.startswith("ExecStart=")), "")
check("the service runs this script, as a oneshot",
      exec_start.endswith("/" + str(SCRIPT.relative_to(ROOT))) and "Type=oneshot" in service, exec_start)
check("the timer fires that service, nightly", "Unit=outpost-nightly.service" in timer and "OnCalendar=" in timer)
check("the script is executable", os.access(SCRIPT, os.X_OK))
script = SCRIPT.read_text()
check("the night never commits, adds or pushes what VERIFY=1 wrote", not any(w in script for w in ("git commit", "git add", "git push", "git checkout", "git stash")))
print("NIGHTLY SELF-TEST", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
