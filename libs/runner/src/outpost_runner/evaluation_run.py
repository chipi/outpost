"""`outpost-runner evaluation run DATASET --arm CHECKOUT`: one arm played over one dataset (RFC-0045 section 4.3 and Amendment 1).

    outpost-host lock -- outpost-runner evaluation run profile-check --arm ../before --label before-profile-change

The evaluation starts a host service of its own from the arm's checkout (outpost_runner.privatehost; never the operator's on 127.0.0.1:8050), then plays each item as the challenge
course does for an operator, `outpost-runner challenge` in a child process with OUTPOST_INSTALLATION set to the evaluation's installation and `--tag evaluation:<evaluation id>/<item>`, so every
run is an Observatory run whose goal_run.name is `evaluation:<evaluation id>/<item>/<seed>`. The course and the evaluator are this checkout's; the arm is the checkout whose host service,
registrations (navigator, profile, models) and simulators the runs use. Run it after the arm's `make sync-libs sync-gate` (and `sync-robots` for the duck).

It writes `<data>/evaluations/<evaluation id>/evaluation.json` (the data folder of --data, $OBSERVATORY_DATA or the installation's `data`; the runs are in the same folder), rewritten after each item: the dataset (name, rev, sha256), the arm (commit, whether its tree is clean, untracked files included, the profiles'
checksums, the simulator check), the load at the start and at each item, and each item's runs with their tags, verdicts and final errors. An evaluation records; it does not judge: the
comparison is `outpost-runner evaluation compare`. It refuses to start above the load limit ($LOAD_MAX, default 8, as the nightly), waits before each seed for the load to drop under it (--load-wait-s) and keeps each seed's load
peak: a seed that could not start, or peaked at or over the limit, is no_verdict `load` (evaluation_load). It refuses without the machine's simulator lock held, and for a
dataset or an arm it cannot play. It ends 75 (EX_TEMPFAIL) when the load is over the limit, 2 when refused, 1 when an item has runs missing, else 0.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from outpost_runner import dataset as datasets
from outpost_runner import evaluation_goal, evaluation_load
from outpost_runner.privatehost import HostError, PrivateHost, program_env
from runfile import installation, registry
from runfile.catalog import default_data, evaluations_folder
from runfile.profilestore import describe

REPO = datasets.REPO
LOAD_MAX = 8.0                 # the 1-minute load under which the machine is quiet enough for the simulators' timing (the nightly's guard, scripts/nightly/nightly-sim.sh)
EX_TEMPFAIL = 75
LOAD_WAIT_S = 600.0            # how long a seed waits for the load to drop under the limit before it is set aside (evaluation_load)
SEED_TIMEOUT_S = 1500.0        # one seed of the course, bring-up included, the longest (the duck's restart is about 45 s); a child over it is killed by its pid
LOADAVG = "LOADAVG_FILE"       # the same override the nightly has: a file in place of /proc/loadavg


class Refused(Exception):
    """The evaluation is not started; the message says why, and `code` is the exit status."""

    def __init__(self, message: str, code: int = 2):
        super().__init__(message)
        self.code = code


def load_now(path: str | None = None) -> float:
    return float(Path(path or os.environ.get(LOADAVG) or "/proc/loadavg").read_text().split()[0])


def refuse_if_loaded(limit: float, load=load_now) -> float:
    """The 1-minute load, or Refused (75) when it is at or over `limit`: an evaluation is timing-bound, and one run at load says nothing of the change under test."""
    now = load()
    if now >= limit:
        raise Refused(f"evaluation run: the machine's 1-minute load is {now:g}, not under the limit {limit:g} ($LOAD_MAX or --load-max): nothing was started", EX_TEMPFAIL)
    return now


def git(path: Path, *args) -> str | None:
    r = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def checkout_state(path: Path) -> dict:
    """A checkout's identity: its commit and branch, and whether its tree is clean, untracked files included (an ignored file is not a change); `changed` the first paths."""
    status = git(path, "status", "--porcelain", "--untracked-files=all")
    changed = ["unreadable"] if status is None else [line[3:] for line in status.splitlines()]
    return {"path": str(path), "commit": git(path, "rev-parse", "HEAD"), "branch": git(path, "rev-parse", "--abbrev-ref", "HEAD"), "dirty": bool(changed), "changed": changed[:20],
            "changed_count": len(changed)}


def evaluation_id(label: str | None, now: datetime | None = None) -> str:
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    slug = re.sub(r"[^a-z0-9]+", "-", (label or "").lower()).strip("-")
    return f"{stamp}-{slug}" if slug else stamp


def seed_groups(seeds) -> list:
    """The item's seeds as runs of consecutive ones, [(first, count)]: the course runs `--runs N --seed S` as one bring-up."""
    out: list = []
    for s in sorted(seeds):
        if out and s == out[-1][0] + out[-1][1]:
            out[-1] = (out[-1][0], out[-1][1] + 1)
        else:
            out.append((s, 1))
    return out


def challenge_argv(item, first: int, count: int, url: str, data: Path, out: Path, tag: str) -> list:
    return [sys.executable, "-m", "outpost_runner.main", "challenge", item.challenge, "--runs", str(count), "--seed", str(first), "--robot", item.robot, "--environment", item.env,
            "--host-service", url, "--data", str(data), "--out", str(out), "--tag", tag]


def run_child(argv: list, env: dict, log: Path, timeout: float) -> int:
    """A command, its own process group, stopped by the pid captured at its start when it outlasts `timeout` or this process is interrupted; its exit status (None: killed)."""
    with open(log, "a") as f:
        p = subprocess.Popen(argv, env=env, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            return p.wait(timeout)
        except BaseException as exc:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(p.pid, sig)
                    p.wait(30)
                    break
                except (OSError, subprocess.TimeoutExpired):
                    continue
            if isinstance(exc, subprocess.TimeoutExpired):
                return None
            raise


def verdict_of(row: dict) -> str:
    return "no_verdict" if row.get("pass") is None else "pass" if row["pass"] else "fail"


def read_rows(folder: Path, challenge: str) -> dict:
    """seed -> the run's result.json under `folder` (the course's, one folder per item): the last one when a seed ran twice."""
    rows: dict = {}
    for p in sorted(folder.glob("*/run-*/result.json")):
        try:
            r = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if str(r.get("challenge")) == challenge and isinstance(r.get("seed"), int):
            rows[r["seed"]] = r
    return rows


def run_record(seed: int, tag: str, row: dict | None) -> dict:
    if row is None:
        return {"seed": seed, "tag": f"{tag}/{seed}", "verdict": "missing"}
    build = row.get("build")
    return {"seed": seed, "tag": f"{tag}/{seed}", "run": row.get("run"), "scene": row.get("scene"), "verdict": verdict_of(row), "final_error_m": row.get("error_m"),
            "failed": row.get("failed") or [], "no_verdict": row.get("no_verdict"), "status": row.get("status"), "rtf": row.get("rtf"),
            "lag_s": (row.get("lag") or {}).get("state_age_max_s"), "build": build.get("id") if isinstance(build, dict) else build}


def play_item(item, pid: str, host, data: Path, folder: Path, seeds, child=run_child, load=load_now, clock=time.time, guard=None) -> dict:
    """The course's item, one bring-up per run of consecutive seeds. The load is waited on before each group and its peak kept while the group runs: a group that could not start
    under the limit, or peaked at or over it, is `no_verdict` `load` (a group's seeds share one peak: the course runs them in one bring-up)."""
    guard = guard or evaluation_load.LoadGuard(load)
    tag = f"evaluation:{pid}/{item.id}"
    folder.mkdir(parents=True, exist_ok=True)
    rec = {"id": item.id, "robot": item.robot, "env": item.env, "challenge": item.challenge, "seeds": list(seeds), "band": item.band, "thin": list(item.thin), "tag": tag,
           "started": datetime.fromtimestamp(clock()).isoformat(timespec="seconds"), "load_start": load(), "exits": []}
    seen: dict = {}
    for first, count in seed_groups(seeds):
        group = range(first, first + count)
        waited = guard.wait(f"{item.id} seeds {first}-{first + count - 1}")
        if not waited["ok"]:
            seen.update({s: (None, waited) for s in group})
            continue
        argv = challenge_argv(item, first, count, host.url, data, folder, tag)
        with guard.watch() as peak:
            rec["exits"].append(child(argv, host.env(), folder / "challenge.log", SEED_TIMEOUT_S * count))
        seen.update({s: (peak.value, waited) for s in group})
    rows = read_rows(folder, item.challenge)
    rec["runs"] = [evaluation_load.skipped(s, tag, seen[s][1], guard.limit) if seen[s][0] is None
                   else evaluation_load.judged_under(run_record(s, tag, rows.get(s)), seen[s][0], guard.limit, seen[s][1]["waited_s"]) for s in seeds]
    rec["load_end"] = load()
    rec["load_peak"] = evaluation_load.item_peak(rec)
    rec["ended"] = datetime.fromtimestamp(clock()).isoformat(timespec="seconds")
    rec["counts"] = {v: sum(r["verdict"] == v for r in rec["runs"]) for v in ("pass", "fail", "no_verdict", "missing")}
    return rec


def simulator_check(arm: Path, installed: Path, run=subprocess.run) -> dict:
    """`outpost-host check` of the arm's own service over the evaluation's installation: the Pollen checkouts' heads and patches, the machine's requirements (RFC-0045 4.2)."""
    exe = Path(arm) / "libs" / "simhost" / ".venv" / "bin" / "outpost-host"
    if not exe.is_file():
        return {"rc": None, "text": f"not run: {exe} does not exist (make sync-libs in the arm)"}
    r = run([str(exe), "check", "--installation", str(installed)], capture_output=True, text=True, timeout=180)
    return {"rc": r.returncode, "text": (r.stdout + r.stderr).strip()}


def profiles_of(installed: Path, robots) -> dict:
    inst = installation.load(installed)
    return {r: describe(registry.profile_file(r, inst)) for r in sorted(robots)}


def write_json(path: Path, doc: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1))
    tmp.replace(path)


def run_evaluation(ds, arm: Path, out: Path, host, data: Path, load_max: float, label: str | None = None, only=None, seed_limit: int | None = None, child=run_child, load=load_now,
             check=simulator_check, now=datetime.now, goal=evaluation_goal.play_goal_item, load_wait_s: float = LOAD_WAIT_S, guard_load=None, wait_sleep=time.sleep, wait_clock=time.monotonic,
             sample_s: float = evaluation_load.SAMPLE_S) -> dict:
    """Play the dataset's items on `host` (a started PrivateHost: .url, .env(), .installation) and write `<out>/<evaluation id>/evaluation.json`; returns it.
    `guard_load` reads the load for the per-seed wait and the sampling (default `load`); `wait_sleep`, `wait_clock` and `sample_s` are the guard's, for a test."""
    items = [i for i in ds.items if not only or i.id in only]
    if not items:
        raise Refused(f"evaluation run: no item of {ds.name} is named by --only {sorted(only or [])}")
    pid = evaluation_id(label, now())
    folder = Path(out) / pid
    folder.mkdir(parents=True)
    doc = {"evaluation": 1, "id": pid, "label": label, "state": "running", "dataset": {"name": ds.name, "rev": ds.rev, "sha256": ds.sha256, "path": str(ds.path)},
           "selection": {"only": sorted(only or []), "seeds": seed_limit}, "started": now().isoformat(timespec="seconds"),
           "load": {"limit": load_max, "start": load(), "wait_s": load_wait_s},
           "arm": {**checkout_state(Path(arm)), "runner": checkout_state(REPO), "host_service": host.url, "installation": str(host.installation),
                   "profiles": profiles_of(host.installation, {i.robot for i in items}),
                   "check": check(Path(arm), host.installation) if any(i.env == "pollen" for i in items) else None},
           "items": []}
    write_json(folder / "evaluation.json", doc)
    guard = evaluation_load.LoadGuard(guard_load or load, limit=load_max, wait_s=load_wait_s, interval=sample_s, sleep=wait_sleep, clock=wait_clock)
    try:
        for item in items:
            seeds = item.seeds[:seed_limit] if seed_limit else item.seeds
            doc["items"].append(goal(item, pid, host, data, folder / item.id, seeds, load=load, guard=guard) if item.kind == "goal"
                              else play_item(item, pid, host, data, folder / item.id, seeds, child, load, guard=guard))
            write_json(folder / "evaluation.json", doc)
        doc["state"] = "complete"
    except BaseException:
        doc["state"] = "interrupted"
        raise
    finally:
        doc["ended"] = now().isoformat(timespec="seconds")
        write_json(folder / "evaluation.json", doc)
    return doc


def resolve_data(data: Path | None) -> Path:
    """`--data`, else $OBSERVATORY_DATA, else the installation's `data` (runfile.catalog.default_data, as every command), read from the installation this process runs in
    (never the private one of the evaluation, which is the children's); refused when none names one."""
    data = data or default_data()
    if data is None:
        raise Refused("evaluation run: no data folder (--data, OBSERVATORY_DATA or `data` in the installation file): the runs and the evaluation's record are kept there")
    return data


def resolve_dataset(name: str) -> Path:
    p = Path(name)
    return p if p.suffix == ".json" or "/" in name else REPO / "datasets" / f"{name}.json"


def summary(doc: dict) -> str:
    lines = [f"PASS {doc['id']}: {doc['dataset']['name']} rev {doc['dataset']['rev']} on {doc['arm']['commit'][:12] if doc['arm']['commit'] else '?'}"
             f"{' (dirty)' if doc['arm']['dirty'] else ''}, load {doc['load']['start']:g} at the start"]
    for i in doc["items"]:
        c = i["counts"]
        said = (f"{c['pass']} reached, {c['refused']} refused, {c['fail']} failed" if i.get("kind") == "goal" else f"{c['pass']} passed, {c['fail']} failed")
        aside = sum(r.get("no_verdict") == evaluation_load.REASON for r in i["runs"])
        lines.append(f"  {i['id']}: {said}, {c['no_verdict']} no verdict{f' ({aside} for load)' if aside else ''}, {c['missing']} missing of {len(i['seeds'])}; load {i['load_start']:g} to {i['load_end']:g}"
                     + (f", peak {i['load_peak']:g}" if i.get("load_peak") is not None else ""))
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(prog="outpost-runner evaluation run", description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dataset", help="a dataset's file, or its name in datasets/ (profile-check)")
    ap.add_argument("--arm", type=Path, required=True, help="the checkout under test: its host service, registrations and simulators are used")
    ap.add_argument("--label", help="words for the evaluation's id and record")
    ap.add_argument("--data", type=Path, default=None, help="the data folder the runs are written to, the Observatory's; the record goes to <data>/evaluations/<evaluation id>/ (default $OBSERVATORY_DATA, else the installation's `data`)")
    ap.add_argument("--load-max", type=float, default=float(os.environ.get("LOAD_MAX", LOAD_MAX)), help="refuse to start when the 1-minute load is at or over this (default $LOAD_MAX or 8)")
    ap.add_argument("--load-wait-s", type=float, default=LOAD_WAIT_S, help="before each seed, wait up to this many seconds for the 1-minute load to drop under --load-max; a seed that "
                    "cannot start is recorded no_verdict `load` (default 600)")
    ap.add_argument("--only", help="comma-separated item ids: play only these")
    ap.add_argument("--seeds", type=int, help="play only the first N seeds of each item")
    ap.add_argument("--keep", action="store_true", help="keep the private host service's scratch folder")
    args = ap.parse_args()
    from outpost_host import lock
    try:
        ds = datasets.load(resolve_dataset(args.dataset), REPO)
        arm = args.arm.resolve()
        args.data = resolve_data(args.data)
        args.out = evaluations_folder(args.data)
        if os.environ.get(lock.HELD) != lock.path():
            raise Refused(f"evaluation run: run it under the machine's simulator lock: outpost-host lock -- outpost-runner evaluation run ... (the lock file {lock.path()})")
        missing = [r for r in sorted({i.robot for i in ds.items}) if not (arm / "robots" / r / "registration.json").is_file()]
        if missing or not (arm / "libs" / "simhost" / "pyproject.toml").is_file():
            raise Refused(f"evaluation run: {arm} is not an arm of this dataset: no libs/simhost, or no robots/<robot>/registration.json for {missing}")
        only = set(args.only.split(",")) if args.only else None
        refuse_if_loaded(args.load_max)
    except (datasets.Refusal, Refused) as e:
        print(e, file=sys.stderr)
        return e.code if isinstance(e, Refused) else 2
    pairs = sorted({(i.robot, i.env) for i in ds.items if not only or i.id in only})
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))      # a terminated evaluation still unwinds: the robots go down, the service stops
    try:
        with PrivateHost(arm, pairs, args.data, keep=args.keep) as host:
            print(f"evaluation run: {ds.name} on {arm}, private host service {host.url}, scratch {host.tmp}", flush=True)
            doc = run_evaluation(ds, arm, args.out, host, args.data, args.load_max, args.label, only, args.seeds, load_wait_s=args.load_wait_s)
    except (Refused, HostError) as e:
        print(e, file=sys.stderr)
        return e.code if isinstance(e, Refused) else 2
    print(summary(doc), flush=True)
    print(f"evaluation.json: {args.out / doc['id'] / 'evaluation.json'}", flush=True)
    left = any(i["counts"]["missing"] for i in doc["items"]) or bool(host.leaked)
    print("PASS RUN " + ("INCOMPLETE" if left else "COMPLETE"), flush=True)
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
