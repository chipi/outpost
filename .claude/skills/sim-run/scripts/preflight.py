#!/usr/bin/env python3
"""Preflight before a simulator job, read only: who holds the simulator lock, whether the installation a run would read names the duck's Pollen checkouts
(`simulators.pollen`) and an `environments` entry for the duck in `pollen`, whether duck-sim is patched not to ask sudo, whether the duck's venv is there, and whether a
host service answers. It starts nothing, takes no lock, runs no sudo, writes nothing. There is no host file: the installation and the host service are where the
simulator's settings and state are (ADR-0040 decision 11).

    preflight.py                  # the lock, the venv, the installation, Pollen's checkouts and patch, the host service
    preflight.py --json
    preflight.py --root PATH      # check another worktree (default: the one this script is in)

One line per check (PASS / WARN / FAIL / INFO), then `SIM-PREFLIGHT READY`, `BUSY` or `NOT READY`.
Exit 0 READY, 3 BUSY (another job holds the lock: wait, do not start), 1 NOT READY.
Standard library only; Linux (/proc/locks) with a fallback that says it cannot tell."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SUDO_ASK = 'if sudo systemctl is-active --quiet "$name"'     # outpost_host.simulator.SUDO_ASK: the unpatched duck-sim's line
DEFAULT_INSTALLATION = Path("~/.config/outpost/installation.json").expanduser()
DEFAULT_SERVICE = "http://127.0.0.1:8050"
ROBOT, ENVIRONMENT = "duck", "pollen"

lines: list = []


def line(status: str, name: str, detail: str = "") -> None:
    lines.append({"status": status, "check": name, "detail": detail})


def lock_path() -> Path:
    """The file `outpost-host lock` and the library lock (outpost_host.lock.path(), repeated here so this script imports nothing of the lab)."""
    explicit = os.environ.get("OUTPOST_SIM_LOCK")
    if explicit:
        return Path(os.path.expanduser(explicit))
    return Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / "robotics-lab-sim.lock"


def holder_pids(path: Path) -> list | None:
    """Pids holding a flock on `path`, from /proc/locks (no lock is taken); None when it cannot be read."""
    try:
        st = path.stat()
        table = Path("/proc/locks").read_text()
    except OSError:
        return None
    tag = f"{os.major(st.st_dev):02x}:{os.minor(st.st_dev):02x}:{st.st_ino}"
    pids = []
    for row in table.splitlines():
        f = row.split()
        if len(f) >= 6 and f[1] == "FLOCK" and f[5] == tag:
            pids.append(int(f[4]))
    return pids


def cmdline(pid: int) -> str:
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()[:160]
    except OSError:
        return "(gone)"


def read_json(p: Path):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError) as exc:
        return exc


def check_lock() -> bool:
    """True when the lock is free."""
    path = lock_path()
    default = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / "robotics-lab-sim.lock"
    info = f"{path}" + ("" if path == default else f"  (not the default {default}: every job on this machine must name this same file)")
    if not path.exists():
        line("PASS", "lock", f"{info} does not exist yet: nobody has taken it")
        return True
    pids = holder_pids(path)
    if pids is None:
        line("WARN", "lock", f"{info}: /proc/locks unreadable, cannot tell who holds it; `outpost-host lock` will say when it waits")
        return True
    if not pids:
        line("PASS", "lock", f"{info} is free")
        return True
    note = ""
    try:
        note = path.read_text().strip()[:200]
    except OSError:
        pass
    line("FAIL", "lock", f"{info} is HELD by pid {pids[0]} ({cmdline(pids[0])})" + (f"; its record: {note}" if note else "") +
         ": wait for it, do not start a second job")
    return False


def check_venv(root: Path) -> None:
    """The navigator a challenge starts runs from robots/duck/.venv; a fresh git worktree has none until `make sync-robots`."""
    py = root / "robots" / "duck" / ".venv" / "bin" / "python"
    if py.exists():
        line("PASS", "duck venv", f"{py} exists")
    else:
        line("FAIL", "duck venv", f"{py} is missing: the navigator runs from it and `outpost-runner challenge` cannot start; run `make sync-robots` in {root}")


def check_installation() -> tuple:
    """(path, content) of the installation a run reads: $OUTPOST_INSTALLATION, else the operator's. WARN when it is the operator's own or shares its folders."""
    env = os.environ.get("OUTPOST_INSTALLATION")
    f = Path(os.path.expanduser(env)) if env else DEFAULT_INSTALLATION
    inst = read_json(f)
    if isinstance(inst, Exception) or not isinstance(inst, dict):
        line("FAIL", "installation", f"{f}: {inst if isinstance(inst, Exception) else 'not an object'}")
        return f, None
    if not env:
        line("WARN", "installation", f"OUTPOST_INSTALLATION is not set: a run reads {f}, the operator's own file, and writes its data, index and state. Set it to a "
             "scratch file outside the repo (docs/wip/NXT-SIM.md 'A test installation file'); never edit the operator's")
        return f, inst
    if f.resolve() == DEFAULT_INSTALLATION.resolve():
        line("WARN", "installation", f"{f} IS the operator's installation file: runs write its data, index and state; use a scratch copy")
        return f, inst
    base = read_json(DEFAULT_INSTALLATION)
    shared = []
    if isinstance(base, dict):
        for k in ("data", "index", "state"):
            if inst.get(k) and base.get(k) and os.path.expanduser(str(inst[k])) == os.path.expanduser(str(base[k])):
                shared.append(k)
    detail = f"{f} (scratch: not the operator's {DEFAULT_INSTALLATION})"
    if shared:
        line("WARN", "installation", detail + f"; but its {', '.join(shared)} is the operator's own folder: runs would write there")
    else:
        line("PASS", "installation", detail + f"; data {inst.get('data')}, state {inst.get('state')}, robots {sorted((inst.get('robots') or {}))}")
    return f, inst


def check_entry(f: Path, inst: dict | None) -> str:
    """The installation's `environments` entry for the duck in pollen: where the host service is, its scene and spawn. The host service's URL, else the default."""
    if inst is None:
        return DEFAULT_SERVICE
    entries = [e for e in inst.get("environments") or [] if isinstance(e, dict) and (e.get("robot"), e.get("environment")) == (ROBOT, ENVIRONMENT)]
    if not entries:
        line("FAIL", "installation entry", f"{f} has no `environments` entry for robot {ROBOT} in {ENVIRONMENT}: the host service cannot bring the duck up. "
             f'Add {{"robot": "{ROBOT}", "environment": "{ENVIRONMENT}", "host": "{DEFAULT_SERVICE}"}} (docs/wip/W3-MACHINE-STEPS.md)')
        return DEFAULT_SERVICE
    e = entries[0]
    line("PASS", "installation entry", f"{ROBOT}/{ENVIRONMENT}: host service {e.get('host')}, scene {e.get('scene')}, spawn {e.get('spawn')}")
    if not inst.get("state"):
        line("FAIL", "installation state", f"{f} names no `state` folder, where the host service keeps an environment's pid files, logs and sockets")
    return str(e.get("host") or DEFAULT_SERVICE)


def check_pollen(f: Path, inst: dict | None) -> None:
    """`simulators.pollen`: Pollen's two checkouts, and duck-sim in the first, patched so `down` never asks sudo."""
    cfg = ((inst or {}).get("simulators") or {}).get("pollen")
    if not isinstance(cfg, dict) or not {"microduck", "microduck_rl"} <= set(cfg):
        line("FAIL", "simulators.pollen", f"{f} names no `simulators.pollen` with `microduck` and `microduck_rl` (Pollen's checkouts): the duck cannot be brought up "
             "(docs/wip/W3-MACHINE-STEPS.md; `outpost-host setup` clones them)")
        return
    missing = [k for k in ("microduck", "microduck_rl") if not Path(os.path.expanduser(str(cfg[k]))).is_dir()]
    if missing:
        line("FAIL", "simulators.pollen", f"{f}: {', '.join(f'{k} {cfg[k]}' for k in missing)} is not a folder (`outpost-host setup` clones Pollen's checkouts)")
        return
    line("PASS", "simulators.pollen", f"microduck {cfg['microduck']}, microduck_rl {cfg['microduck_rl']}")
    script = Path(os.path.expanduser(str(cfg["microduck"]))) / "scripts" / "duck-sim"
    try:
        body = script.read_text()
    except OSError as exc:
        line("FAIL", "duck-sim", f"{script}: {exc}")
        return
    if SUDO_ASK in body:
        line("FAIL", "duck-sim sudo patch", f"{script} still asks sudo on every `down`: ten failures with no terminal lock the user's sudo; "
             "apply robots/duck/sim/patches/duck-sim-sudo-free-down.patch (docs/wip/DUCK-SIM-FOR-AGENTS.md)")
    else:
        line("PASS", "duck-sim sudo patch", "applied (the unpatched sudo check is absent)")


def check_service(url: str) -> None:
    """Whether a host service answers at the entry's URL, and what it says of the duck: INFO, never a failure (a job starts its own, or asks the operator's)."""
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/status", timeout=2) as r:
            st = json.loads(r.read())
    except (OSError, ValueError, urllib.error.URLError):
        line("INFO", "host service", f"none answers at {url}: `outpost-host serve` starts one (a test starts its own on a port of its own)")
        return
    duck = (st.get("robots") or {}).get(ROBOT) or {}
    line("INFO", "host service", f"answers at {url}: {ROBOT} is {duck.get('state', 'not listed')}"
         + (f" in {duck['environment']}" if duck.get("environment") else "") + ". Every run restarts the simulator (~45 s): never share it with a job that is running")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--root", type=Path, default=ROOT, help="the worktree whose duck venv to check")
    a = ap.parse_args()
    free = check_lock()
    check_venv(a.root.resolve())
    f, inst = check_installation()
    url = check_entry(f, inst)
    check_pollen(f, inst)
    check_service(url)
    bad = [x for x in lines if x["status"] == "FAIL"]
    busy = not free
    verdict = "BUSY" if busy else ("NOT READY" if bad else "READY")
    if a.json:
        print(json.dumps({"checks": lines, "verdict": verdict}, indent=1))
    else:
        for x in lines:
            print(f"{x['status']:5} {x['check']}  {x['detail']}")
        print(f"SIM-PREFLIGHT {verdict}")
    return 3 if busy else (1 if bad else 0)


if __name__ == "__main__":
    sys.exit(main())
