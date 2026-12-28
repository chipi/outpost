#!/usr/bin/env python3
"""Local preflight before asking for a training run. Read only: it touches no training machine, no docker, no network except `git ls-remote`
(a read), and writes nothing. It checks what the project's repo and the machine's own file can tell, and prints the request to send.

    preflight.py /work/microduck-nav --machine dgx --task Mjlab-Nav-OneWall-MicroDuck --num-envs 4096 --max-runtime 30m \\
        --args="--agent.max-iterations 200 --agent.save-interval 50 --agent.logger tensorboard" [--start 2026-11-27T04:00Z]

Checks, one line each (PASS / FAIL / WARN / INFO):
  repo       the working tree is clean (untracked files count) and HEAD is on origin (git ls-remote), so the machine can check out the commit
  lock       uv.lock pins torch to the build the machine needs, with a wheel for its processor, and no +cpu torch resolves there
  task       the task id is registered in the repo (a source file names it)
  walker     the walker policy file's sha256 is ce894d30...63e0a (policies v10), at $MICRODUCK_WALKER_ONNX or ~/.cache/duck-sim/policies/current
  args       --agent.save-interval (rsl_rl does not save on a stop) and --agent.logger tensorboard (mjlab's default, W&B, stops without a key)
  runtime    ROBOTICS_MAX_RUNTIME is one number and one unit (`210m`; GNU timeout refuses `3h30m`)
  window     the run, with the machine's swaps, starts and ends inside the hours its owner keeps for training

--machine names a file in references/machines/ (what is true of one machine only), or `none` for one with no file: then lock and window are
said not to be checked, never skipped in silence. Ends `TRAINING-PREFLIGHT READY` or `NOT READY` and, when ready, the request block. Exit 0 / 1. Python 3.11+ (tomllib)."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

WALKER_SHA = "ce894d30b3343036d499bfac1102bdaa58d59a21c1b58401ecb70fb6a2f63e0a"
WALKER_ENV = "MICRODUCK_WALKER_ONNX"
WALKER_DEFAULT = "~/.cache/duck-sim/policies/current/velstand.onnx"
MACHINES = Path(__file__).resolve().parent.parent / "references" / "machines"
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}

results: list = []


def line(status: str, name: str, detail: str = "") -> None:
    results.append(status)
    print(f"{status:5} {name}  {detail}", flush=True)


def git(repo: Path, *a: str) -> tuple:
    p = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def check_repo(repo: Path) -> str | None:
    rc, sha, err = git(repo, "rev-parse", "HEAD")
    if rc:
        line("FAIL", "repo", f"{repo} is not a git repository: {err}")
        return None
    _, porcelain, _ = git(repo, "status", "--porcelain")
    _, branch, _ = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if porcelain:
        line("FAIL", "repo clean", f"{len(porcelain.splitlines())} changed or untracked paths (the machine checks out a commit, not your tree): {porcelain.splitlines()[0]} ...")
        return None
    line("PASS", "repo clean", f"branch {branch}, HEAD {sha[:12]}")
    rc, out, err = git(repo, "ls-remote", "origin", f"refs/heads/{branch}")
    if rc == 0 and out:
        remote = out.split()[0]
        if remote == sha:
            line("PASS", "pushed", f"origin/{branch} is {sha[:12]} (git ls-remote)")
            return sha
        rc2, _, _ = git(repo, "merge-base", "--is-ancestor", sha, remote)
        line("PASS" if rc2 == 0 else "FAIL", "pushed",
             f"origin/{branch} is {remote[:12]}, HEAD {sha[:12]} " + ("is in it (origin is ahead)" if rc2 == 0 else "is NOT on origin: push it first"))
        return sha if rc2 == 0 else None
    rc3, tracked, _ = git(repo, "rev-parse", f"origin/{branch}")
    if rc3 == 0 and tracked == sha:
        line("WARN", "pushed", f"git ls-remote failed ({err or 'no such branch'}); the local origin/{branch} is {sha[:12]} as of the last fetch, not proof")
        return sha
    line("FAIL", "pushed", f"HEAD {sha[:12]} is not on origin/{branch} ({err or 'ls-remote empty'}): push it first")
    return None


def check_lock(repo: Path, want: dict | None) -> None:
    if want is None:
        line("WARN", "lock", "not checked: no machine file says which torch build it needs")
        return
    build, wheel, arch = want["build"], want["wheel"], want["arch"]
    lock = repo / "uv.lock"
    try:
        data = tomllib.loads(lock.read_text())
    except (OSError, tomllib.TOMLDecodeError) as exc:
        line("FAIL", "lock", f"{lock}: {exc}")
        return
    torch = [p for p in data.get("package", []) if p["name"] == "torch"]
    cu = [p for p in torch if p["version"].endswith(build)]
    arm_wheels = [w["url"] for p in cu for w in p.get("wheels", []) if arch in w["url"] and wheel in w["url"]]
    cpu_arm = [p["version"] for p in torch if p["version"].endswith("+cpu") and any(arch in m for m in p.get("resolution-markers", []))]
    if not cu:
        line("FAIL", "lock", f"no torch {build} in {lock.name} (versions: {[p['version'] for p in torch]}): the machine would get a CPU torch")
    elif not arm_wheels:
        line("FAIL", "lock", f"torch {cu[0]['version']} has no {wheel} {arch} wheel in the lock")
    elif cpu_arm:
        line("FAIL", "lock", f"a +cpu torch resolves for {arch}: {cpu_arm}")
    else:
        line("PASS", "lock", f"torch {cu[0]['version']} from {cu[0]['source']['registry']}, wheel {arm_wheels[0].rsplit('/', 1)[-1]}")


def check_task(repo: Path, task: str) -> None:
    hits = [str(p.relative_to(repo)) for p in (repo / "src").rglob("*.py") if task in p.read_text(errors="replace")] if (repo / "src").is_dir() else []
    line("PASS" if hits else "FAIL", "task", f"{task!r} " + (f"is named in {hits[0]}" if hits else "is named nowhere under src/: the trainer will not find it"))


def check_walker(copy: str | None) -> None:
    path = Path(os.path.expanduser(os.environ.get(WALKER_ENV) or WALKER_DEFAULT))
    try:
        h = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        line("FAIL", "walker", f"{path}: {exc}")
        return
    line("PASS" if h == WALKER_SHA else "FAIL", "walker", f"{path} sha256 {h[:8]}...{h[-5:]} " + ("matches policies v10 (ce894d30...63e0a)" if h == WALKER_SHA else "is NOT ce894d30...63e0a"))
    print(f"      the machine's own copy{f' ({copy})' if copy else ''} is its owner's to check")


def check_args(args: str) -> None:
    norm = args.replace("_", "-")
    miss = []
    if not re.search(r"--agent\.save-interval[ =]\d+", norm):
        miss.append("--agent.save-interval N (rsl_rl does not save when a run is stopped: only model_0 would survive a timeout)")
    if not re.search(r"--agent\.logger[ =]tensorboard", norm):
        miss.append("--agent.logger tensorboard (W&B stops at once without a key)")
    if miss:
        line("FAIL", "args", "missing " + "; ".join(miss))
    else:
        line("PASS", "args", args)
    if "--agent.max-iterations" not in norm:
        line("WARN", "args", "no --agent.max-iterations: the task's own length applies (a full task is tens of hours) and only the timeout ends it")


def parse_runtime(s: str) -> int | None:
    m = re.fullmatch(r"(\d+)([smhd])", s)
    return int(m[1]) * UNITS[m[2]] if m else None


def check_window(runtime: str, start: dt.datetime, m: dict | None) -> None:
    secs = parse_runtime(runtime)
    if secs is None:
        line("FAIL", "runtime", f"{runtime!r}: one number and one unit (210m), as GNU timeout reads it; `3h30m` failed the first swap on 2026-11-14")
        return
    line("PASS", "runtime", f"{runtime} = {secs // 60} min")
    if m is None:
        line("WARN", "window", "not checked: no machine file says when it may train; ask its owner")
        return
    swaps, first, last = m["swap_in_min"] + m["swap_out_min"], dt.time.fromisoformat(m["earliest_start_utc"]), dt.time.fromisoformat(m["back_by_utc"])
    end = start + dt.timedelta(minutes=swaps) + dt.timedelta(seconds=secs)
    back = dt.datetime.combine(start.date(), last, tzinfo=dt.timezone.utc)
    open_at = dt.datetime.combine(start.date(), first, tzinfo=dt.timezone.utc)
    when = f"start {start:%Y-%m-%d %H:%MZ}, runtime {runtime}, swaps +{swaps} min: the machine is back at {end:%Y-%m-%d %H:%MZ}"
    if start < open_at:
        line("FAIL", "window", f"{when}; the start is before {first:%H:%M}Z (kept clear: {m['keep_clear']})")
    elif end > back:
        line("FAIL", "window", f"{when}; that is after {last:%H:%M}Z, when it must be back")
    else:
        line("PASS", "window", f"{when}, before {last:%H:%M}Z; the operator still gives the window and the owner checks the machine is free")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("repo", type=Path)
    ap.add_argument("--machine", required=True, choices=sorted(p.stem for p in MACHINES.glob("*.json")) + ["none"], help="a file in references/machines/, or none")
    ap.add_argument("--task", required=True)
    ap.add_argument("--entry", default="train")
    ap.add_argument("--num-envs", type=int, default=4096)
    ap.add_argument("--args", dest="train_args", default="", help='the trainer flags to send, as ROBOTICS_TRAIN_ARGS (a string)')
    ap.add_argument("--max-runtime", required=True)
    ap.add_argument("--start", help="when the swap would start, e.g. 2026-11-27T04:00Z (default: now, UTC)")
    a = ap.parse_args()
    start = dt.datetime.fromisoformat(a.start.replace("Z", "+00:00")) if a.start else dt.datetime.now(dt.timezone.utc)
    start = start.astimezone(dt.timezone.utc)

    m = None if a.machine == "none" else json.loads((MACHINES / f"{a.machine}.json").read_text())
    sha = check_repo(a.repo)
    check_lock(a.repo, m and m["torch"])
    check_task(a.repo, a.task)
    check_walker(m and m["walker_copy"])
    check_args(a.train_args)
    check_window(a.max_runtime, start, m)
    ok = "FAIL" not in results
    print("TRAINING-PREFLIGHT " + ("READY" if ok else "NOT READY"))
    if ok:
        print(f"REQUEST for {m['owner'] if m else 'the owner of the machine'}; we run nothing on it ourselves:")
        print(f"  project {a.repo.name}  commit {sha}")
        print(f"  entry {a.entry}  task {a.task}  num-envs {a.num_envs}  max runtime {a.max_runtime}")
        print(f"  args {a.train_args}")
        print(f"  window start {start:%Y-%m-%dT%H:%MZ}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
