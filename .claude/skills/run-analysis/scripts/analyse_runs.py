#!/usr/bin/env python3
"""What happened in a set of finished runs, asked of the Observatory, from a scratch installation of its own.

    analyse_runs.py RUNS [RUNS ...] --out DIR                 # RUNS: a run's folder, or any folder above several
    analyse_runs.py lab/before lab/after --out DIR --pictures # one group per RUNS argument, compared side by side
    analyse_runs.py RUNS --data FOLDER --out DIR              # the data folder that holds the runs' run.mcap, when it is not found

It writes only under --out: links to the recordings, a scratch index, report.md, report.json and the pictures. The recordings and
the operator's installation, data folder and index are not written.
Per group and scene: passes, contacts, falls, the settings that differ between the groups. Per run that failed or touched something: the
Observatory's anomalies and tightest point, and for the duck the touched obstacle's chain (chain.py): seen, kept, planned round.
Exit 0 analysed, 1 some run could not be read (named in the report), 2 nothing to analyse."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
OBSERVATORY = REPO / "apps" / "observatory" / ".venv" / "bin" / "observatory"
DUCK_PYTHON = REPO / "robots" / "duck" / ".venv" / "bin" / "python"
LEVELS_UP = 6           # how far above a run's folder its data folder is looked for


def jload(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def installation_data() -> Path | None:
    d = (jload(Path(os.environ.get("OUTPOST_INSTALLATION") or "~/.config/outpost/installation.json").expanduser()) or {}).get("data")
    return Path(d).expanduser() if d else None


def data_folder(folder: Path, key: str, given: list) -> Path | None:
    """The data folder whose runs/<key>/run.mcap is this run's recording: a given one, one beside or above the run, the installation's."""
    near = []
    for up in list(folder.parents)[:LEVELS_UP]:
        near += [up, *sorted(p for p in up.glob("data*") if p.is_dir())]
    return next((d for d in [*given, *near, installation_data()] if d and (d / "runs" / key / "run.mcap").exists()), None)


def near_data(root: Path) -> list:
    """Data folders under root: a goal's recording is not above its navigator's folder but beside it (the task bench: d/ and s/)."""
    return sorted({p.parent for p in root.rglob("runs") if p.is_dir() and next(p.glob("*/*/*/run.mcap"), None)})


def calibration(folder: Path) -> dict:
    """The navigator's own record of the settings it ran with (the log's calibration event), {} when there is none."""
    try:
        with (folder / "ticks.jsonl").open() as f:
            for line in f:
                if '"calibration"' in line[:200]:
                    r = json.loads(line)
                    prof = r.get("profile") or {}
                    return {**(r.get("resolved") or {}), "nav_fixes": r.get("nav_fixes"), "profile": str(prof.get("checksum"))[:19]}
    except (OSError, ValueError):
        pass
    return {}


def build(run: dict) -> str | None:
    """The build without the sensor's noise seed, which follows the scene's seed and is no difference between two sides."""
    return re.sub(r"-s\d+$", "", run["build"]) if run.get("build") else None


def group_names(roots: list) -> list:
    """The shortest endings of the paths that tell them apart: .../runs/before and .../runs/after are before and after."""
    parts = [r.resolve().parts for r in roots]
    n = next((n for n in range(1, max(map(len, parts)) + 1) if len({p[-n:] for p in parts}) == len(set(parts))), 1)
    return ["/".join(p[-n:]) for p in parts]


def tool(cmd: list, env: dict | None = None) -> tuple:
    p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, env={**os.environ, **(env or {})})
    return p.returncode, p.stdout, p.stderr.strip()


def link(at: Path, to: Path) -> None:
    at.parent.mkdir(parents=True, exist_ok=True)
    if not at.is_symlink():
        at.symlink_to(to.resolve())


def scratch(out: Path, data: Path, sources: dict) -> dict:
    """A scratch installation for one data folder's runs; the environment its commands need."""
    root = out / f"observatory-{sources.setdefault(str(data), len(sources))}"
    (root / "state").mkdir(parents=True, exist_ok=True)
    (root / "data").mkdir(exist_ok=True)
    f = root / "installation.json"
    f.write_text(json.dumps({"installation": 1, "data": str(root / "data"), "index": str(root / "state" / "index.sqlite"),
                             "state": str(root / "state"), "robots": {}}))
    return {"OUTPOST_INSTALLATION": str(f), "OBSERVATORY_DATA": str(root / "data"), "OBSERVATORY_INDEX": str(root / "state" / "index.sqlite")}


def judged(state: str | None, g: dict) -> tuple:
    """(whether a goal's answer was right by the truth, or None; what to say of one left open), for one kind asked."""
    there = (g.get("area") or {}).get("of_kind", g.get("of_kind"))      # in the room asked for, when the goal named one and the run says so
    if there == 0:
        return state == "not_found", None
    if g.get("target") and state == "not_found" and (g.get("area") or {}).get("of_kind") is None:
        # right when the goal named another room, wrong otherwise: the run does not record the room
        return None, f"not found, and the scene has {g['of_kind']}: right only if another room was asked for, which the run does not say"
    if g.get("target"):
        return state == "reached" and g.get("object_is") == g["target"].get("id"), None
    return state in ("reached", "done"), None


def goal_result(runner: dict, ended: str | None = None) -> dict:
    """A goal's `runner.json` (Mission Control, the task bench) as a challenge's result.json says it. A goal has no pass of its own: for a
    search the truth's `goal_check` tells whether the answer was right (the asked thing found, or "not found" where there is none); one for
    several kinds (contract 1.15) is right when it is for each; any other goal passed when it was reached or done. This is this skill's
    reading, not a verdict of the referee."""
    state, g = runner.get("state"), runner.get("goal_check") or {}
    parts = []
    for e in g.get("each") or [{**g, "goal_state": state}]:
        got = e.get("goal_state")
        right, open_ = judged(got, e)
        if g.get("each") and got == "reached" and "object_is" in e:
            # the robot has driven on, so the kind's nearest object at the end is not the one it named: what stands nearest to the named place is
            right = e["object_is"] is not None and (e.get("claimed_nearest") or {}).get("id") == e["object_is"]
        parts.append((right, open_, f"{got}" + (f", asked for {e['asked']}" if e.get("asked") else "") + (f", {e['of_kind']} there" if "of_kind" in e else "")))
    rights = [r for r, _, _ in parts]
    right = None if runner.get("no_verdict") else False if False in rights else None if None in rights else True
    said = [o for _, o, _ in parts if o] if not runner.get("no_verdict") else []
    ended = "; ".join(said + ([ended] if ended else [])) or None
    return {"run": runner.get("key"), "scene": (runner.get("evaluator_scene") or {}).get("id"), "pass": right,
            "failed": [w for r, _, w in parts if r is False] if right is False else [],
            "no_verdict": runner.get("no_verdict"), "why": ended, "build": runner.get("build"), "goal": state}


def last_reason(folder: Path) -> str | None:
    """The reason of the last decision that ended a leg, a look or the goal, in the navigator's own words."""
    said = None
    try:
        with (folder / "ticks.jsonl").open() as f:
            for line in f:
                if '"event"' in line and '"decision"' in line:
                    r = json.loads(line)
                    if r.get("event") in ("refused", "stalled", "timeout", "not_found", "seek_end", "stopped_by_guardrail", "failed", "budget"):
                        said = f"{r['event']} at {r.get('t')} s: {(r.get('decision') or {}).get('reason')}"
    except (OSError, ValueError):
        pass
    return said


def find_runs(root: Path) -> list:
    """(the run's folder, its result) of every run under root: a challenge's result.json, and a goal's runner.json that no result.json is for,
    each key once; a goal's folder is the navigator's, with its ticks.jsonl, when it is under root too."""
    found = [(p.parent.resolve(), jload(p)) for p in sorted(root.rglob("result.json"))]
    keys = {(r or {}).get("run") for _, r in found if isinstance(r, dict)}
    logs = {p.parent.name: p.parent.resolve() for p in root.rglob("ticks.jsonl")}
    for p in sorted(root.rglob("runner.json")):
        r = jload(p)
        if isinstance(r, dict) and r.get("key") and r["key"] not in keys:
            keys.add(r["key"])
            folder = logs.get(r["key"].rsplit("/", 1)[-1], p.parent.resolve())
            found.append((folder, goal_result(r, last_reason(folder))))
    return found


def read_run(folder: Path, r: dict | None, group: str, given: list, out: Path, sources: dict) -> dict:
    if not isinstance(r, dict) or not r.get("run"):
        return {"folder": str(folder), "group": group, "error": "result.json has no run key"}
    c = r.get("contact") or {}
    run = {"folder": str(folder), "group": group, "key": r["run"], "scene": r.get("scene"), "pass": r.get("pass"), "failed": r.get("failed"),
           "no_verdict": r.get("no_verdict"), "why": r.get("why"), "build": (r.get("build") or {}).get("id"), "clearance_m": r.get("min_clearance_m"),
           "contact": c.get("first_obstacle") if c.get("contact_samples") else None, "contact_t": c.get("first_t") if c.get("contact_samples") else None,
           "contact_checked": bool(c.get("checked")), "goal": r.get("goal"), "settings": calibration(folder)}
    data = data_folder(folder, r["run"], given)
    if data is None:
        return {**run, "error": "its run.mcap was not found: give --data"}
    run["env"] = scratch(out, data, sources)
    own = Path(run["env"]["OBSERVATORY_DATA"])
    link(own / "runs" / r["run"], data / "runs" / r["run"])
    if (data / "scenes" / str(r.get("scene"))).exists():
        link(own / "scenes" / r["scene"], data / "scenes" / r["scene"])
    return run


def ask(run: dict, out: Path, pictures: bool) -> None:
    """The Observatory's answers about one run, and the duck's chain for what it touched. A tool that fails is named, not skipped."""
    env, key, run["asked"], run["tool_errors"] = run["env"], run["key"], True, []
    for name in ("anomalies", "clearance"):
        code, text, err = tool([OBSERVATORY, name, key, "--json"], env)
        if code:
            run["tool_errors"].append(f"{name}: {err[-300:]}")
        else:
            run[name] = json.loads(text)
    if run["contact"] and key.startswith("duck/"):
        code, text, err = tool([DUCK_PYTHON, HERE / "chain.py", run["folder"], Path(env["OBSERVATORY_DATA"]) / "runs" / key, run["contact"], run["contact_t"]])
        if code:
            run["tool_errors"].append(f"chain: {err[-300:]}")
        else:
            run["chain"] = json.loads(text)
    if pictures:
        at = run["contact_t"] if run["contact_t"] is not None else ((run.get("clearance") or {}).get("runs") or [{}])[0].get("tightest", {}).get("t")
        if at is not None:
            png = out / "pictures" / (key.replace("/", "_") + ".png")
            png.parent.mkdir(exist_ok=True)
            code, _, err = tool([OBSERVATORY, "frame", key, "--at", f"{at:.2f}", "--view", "top", "-o", png], env)
            if code or not png.exists():
                run["tool_errors"].append(f"picture: {err[-300:]}")
            else:
                run["picture"] = str(png)


def differing(runs: list) -> list:
    """The settings that are not the same in every run, each value with the groups it was in: the first thing to look at when two groups differ."""
    rows = []
    for k in sorted({k for r in runs for k in [*r.get("settings", {}), "build"]}):
        values: dict = {}
        for r in runs:
            v = build(r) if k == "build" else r.get("settings", {}).get(k)
            values.setdefault(json.dumps(v), Counter())[r["group"]] += 1
        if len(values) > 1:
            rows.append((k, {v: dict(n) for v, n in values.items()}))
    return rows


def report(runs: list, pictures: bool) -> str:
    good = [r for r in runs if "key" in r]
    out = ["# Run analysis", "", f"{len(runs)} runs in {len({r['group'] for r in runs})} group(s).", "", "## Outcome", "",
           "| group | scene | runs | passed | no verdict | with a contact | touched |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for g, s in sorted({(r["group"], str(r["scene"])) for r in good}):
        z = [r for r in good if (r["group"], str(r["scene"])) == (g, s)]
        hit = Counter(r["contact"] for r in z if r["contact"])
        out.append(f"| {g} | {s} | {len(z)} | {sum(r['pass'] is True for r in z)} | {sum(r['pass'] is None for r in z)} | {sum(hit.values())} | "
                   + ", ".join(f"{k} {n}" for k, n in hit.most_common()) + " |")
    unchecked = sum(not r["contact_checked"] for r in good)
    if unchecked:
        out += ["", f"{unchecked} run(s) have no contact check: no contact there means not measured."]
    out += ["", "## Settings that differ between the runs", ""]
    diff = differing(good)
    out += [f"- `{k}`: " + "; ".join(f"{v} in {n}" for v, n in vs.items()) for k, vs in diff] or ["None found in the runs' own records."]
    if any(r.get("goal") for r in good):
        out += ["", "A goal (no result.json) counts as passed when its answer was right by the truth: the asked thing found, or \"not found\" where there "
                "is none. \"Not found\" where the scene has one is no verdict when the run does not say which room was asked for (runs before 2026-12-29). That is this report's reading; the referee sets no threshold (`goal_check`)."]
    chains = [r for r in good if r.get("chain")]
    if chains:
        out += ["", "## What the duck knew of what it touched", "",
                "| group | run | obstacle | verdict | seen as an obstacle | seen as low | within the reach | of those, in a look | remembered before the contact | last plan passed at |",
                "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        for r in chains:
            c = r["chain"]
            m = lambda v, u: "-" if v is None else f"{v:g} {u}"  # noqa: E731
            out.append(f"| {r['group']} | {r['key']} | {r['contact']} | {c['verdict']} | {c['seen_frames']} frames, nearest {m(c['seen_nearest_m'], 'm')} | {c['seen_low_frames']} frames | "
                       f"{c['in_reach_frames']} frames | {c['in_look_frames']} | {m(c['remembered_before_s'], 's')} | {m(c['plan_gap_m'], 'm')} |")
        out += ["", "Verdicts: " + ", ".join(f"{v} {n}" for v, n in Counter(r["chain"]["verdict"] for r in chains).most_common()) + "."]
    asked = [r for r in good if r.get("asked")]
    if asked:
        out += ["", "## The runs looked at", ""]
    for r in asked:
        tight = (((r.get("clearance") or {}).get("runs") or [{}])[0].get("tightest")) or {}
        out.append(f"- **{r['key']}** ({r['group']}): " + ("passed" if r["pass"] else "no verdict" if r["pass"] is None else f"failed {r['failed']}")
                   + (f", touched {r['contact']} at {r['contact_t']} s" if r["contact"] else "") + (f"; {r['why']}" if r["why"] else ""))
        if tight:
            out.append(f"  - tightest {tight['clearance_m']} m from {tight['obstacle']} at {tight['t']} s; of the path error "
                       f"{tight.get('split', {}).get('following_m')} m is following, {tight.get('split', {}).get('localization_m')} m localisation")
        out += [f"  - {a['t']} s {a['anomaly']} ({a['severity']}): {a['summary']}" for a in (r.get("anomalies") or {}).get("anomalies", [])[:8]]
        out += [f"  - picture: {r['picture']}"] if r.get("picture") else []
        out += [f"  - NOT READ: {e}" for e in r["tool_errors"]]
    bad = [r for r in runs if r.get("error")]
    if bad:
        out += ["", "## Not analysed", "", *[f"- {r['folder']}: {r['error']}" for r in bad]]
    out += ["", "## Not covered", "", "- Why a remembered obstacle was touched, and why a plan passed near it: read the run's plan and world events.",
            "- Chance: with few runs a side, say the count and the test, not \"better\".",
            *([] if pictures else ["- No picture was made (--pictures)."])]
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--data", type=Path, action="append", default=[])
    ap.add_argument("--pictures", action="store_true", help="one Observatory picture per run looked at, at the contact or the tightest point")
    ap.add_argument("--all", action="store_true", help="ask the Observatory about the runs that passed clean too")
    a = ap.parse_args()
    if not OBSERVATORY.exists():
        print(f"no {OBSERVATORY}: make sync-observatory in this checkout", file=sys.stderr)
        return 2
    a.out.mkdir(parents=True, exist_ok=True)
    out, sources, runs = a.out.resolve(), {}, []
    for root, group in zip(a.runs, group_names(a.runs)):
        found = find_runs(root)
        if not found:
            print(f"no result.json and no runner.json under {root}", file=sys.stderr)
        runs += [read_run(f, r, group, [*a.data, *near_data(root)], out, sources) for f, r in found]
    if not runs:
        return 2
    for env in {json.dumps(r["env"]): r["env"] for r in runs if r.get("env")}.values():
        code, _, err = tool([OBSERVATORY, "index"], env)
        if code:
            print(f"observatory index: {err[-400:]}", file=sys.stderr)
            return 2
    for r in runs:
        if not r.get("error") and (a.all or r["pass"] is not True or r["contact"]):
            ask(r, out, a.pictures)
    text = report(runs, a.pictures)
    (out / "report.md").write_text(text)
    (out / "report.json").write_text(json.dumps([{k: v for k, v in r.items() if k != "env"} for r in runs], indent=1))
    print(text)
    broken = sum(bool(r.get("error") or r.get("tool_errors")) for r in runs)
    print(f"RUN-ANALYSIS {'PARTIAL' if broken else 'DONE'}: {len(runs)} runs, {broken} not fully read; {out / 'report.md'}")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
