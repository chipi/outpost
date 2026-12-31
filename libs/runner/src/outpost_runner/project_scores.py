"""outpost-runner project scores RUNS... --project ID --target baseline|aN --set NAME: a finished comparison's drives entered as one score of a training project (RFC-0059).

It reads result.json of every drive under RUNS (a folder named `void` is skipped: drives set aside as unsound) and prints the score. Nothing is written without --send, and then only
through the Workshop's API. It refuses what a project must not hold: a drive with no verdict or a slow simulator, rooms driven an unequal number of times, two commits, two drivers, uncommitted code,
and a score this project already has from the same source."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

from runfile import ending
from runfile.decision import RTF_MIN

CLIENT = "outpost-runner"


class Refused(Exception):
    pass


def drives(roots) -> list:
    """Every drive's result under the folders, once each by its run's key."""
    found = {}
    for root in roots:
        if not Path(root).is_dir():
            raise Refused(f"{root} is not a folder")
        for f in sorted(Path(root).glob("**/result.json")):
            if "void" in f.relative_to(root).parts:
                continue
            r = json.loads(f.read_text())
            if "scene" in r and "run" in r:
                found[r["run"]] = r
    if not found:
        raise Refused("no drive with a result.json there")
    return [found[k] for k in sorted(found)]


def scene_of(r: dict, families: dict) -> str:
    """The room's id: the scene the run was filed under (`ch26-s2`), or `<family>-s2` when --family names the challenge."""
    name = families.get(str(r.get("challenge")))
    return f"{name}-s{r['seed']}" if name else r["run"].split("/")[1]


def score(results: list, target: str, set_name: str, source: str, families: dict | None = None) -> dict:
    rooms, builds, drivers = {}, set(), set()
    for r in results:
        rtf = (r.get("clock") or {}).get("rtf", r.get("rtf"))
        if r.get("pass") is None:
            raise Refused(f"{r['run']} has no verdict ({r.get('no_verdict') or 'not said'}): drive it again first")
        if rtf is not None and rtf < RTF_MIN:
            raise Refused(f"{r['run']}: the simulator ran at {rtf:.2f} of real time: drive it again first")
        b = r.get("build") or {}
        if not b.get("brain"):
            raise Refused(f"{r['run']} does not say which commit drove it")
        if b.get("dirty"):
            raise Refused(f"{r['run']} was driven by code that was not committed")
        builds.add(b["brain"])
        drivers.add(b.get("ctrl"))
        e = ending.code(r)
        rooms.setdefault(scene_of(r, families or {}), []).append({"run": r["run"], "passed": bool(r["pass"]), "ended": e, "contacts": int(e == "touch")})
    if len(builds) > 1:
        raise Refused(f"the drives are of more than one commit: {', '.join(sorted(builds))}")
    if len(drivers) > 1:
        raise Refused(f"the drives are of more than one driver ({', '.join(sorted(map(str, drivers)))}): one side at a time")
    times = Counter(len(d) for d in rooms.values())
    if len(times) > 1:
        few = [s for s, d in sorted(rooms.items()) if len(d) != max(times)]
        raise Refused(f"every room is driven the same number of times: {max(times)}, but not {', '.join(few[:6])}")
    by = [{"scene": s, "passes": sum(d["passed"] for d in ds), "contacts": sum(d["contacts"] for d in ds), "drives": ds} for s, ds in sorted(rooms.items())]
    return {"target": target, "set": set_name, "passes": sum(b["passes"] for b in by), "scenes": len(by), "runs_per_scene": max(times), "contacts": sum(b["contacts"] for b in by),
            "commit": builds.pop(), "by_scene": by, "source": {"type": "lab_run", "id": source}}


def said(s: dict) -> str:
    ends = Counter(d["ended"] for b in s["by_scene"] for d in b["drives"])
    lines = [f"{s['target']} on {s['set']}: {s['passes']} of {s['scenes'] * s['runs_per_scene']} reached the goal, {s['contacts']} with a touch; {s['scenes']} rooms, "
             f"{s['runs_per_scene']} drives each, commit {s['commit']}"]
    return "\n".join(lines + [f"  {n:3d}  {c}: {ending.CODES[c]}" for c, n in ends.most_common()])


def ask(url: str, body=None) -> dict:
    q = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json", "X-Client": CLIENT})
    try:
        with urllib.request.urlopen(q, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read())["error"]["message"]
        except (ValueError, KeyError, TypeError):
            why = e.reason
        raise Refused(f"the Workshop refused it ({e.code}): {why}") from None
    except (urllib.error.URLError, OSError) as e:
        raise Refused(f"the Workshop does not answer at {url}: {getattr(e, 'reason', e)}") from None


def rows_of(project: dict, target: str) -> list:
    if target == "baseline":
        return project["baseline_scores"]
    a = next((a for a in project["attempts"] if a["id"] == target), None)
    if a is None:
        raise Refused(f"the project has no attempt {target}")
    return a["scores"]


def has_drives(s: dict) -> bool:
    return any("drives" in b for b in s.get("by_scene") or [])


def bare(s: dict) -> tuple:
    """A score without its drives, to tell the same one from another. The commit may be written shorter on one side."""
    return s["passes"], s["scenes"], s["runs_per_scene"], s["contacts"], s["commit"][:12], sorted((b["scene"], b["passes"], b["contacts"]) for b in s.get("by_scene") or [])


def send(base: str, pid: str, s: dict) -> str:
    """Write the score. A Workshop that does not say it keeps each drive (`score_drives`) gets the rooms' totals alone."""
    api = base.rstrip("/") + "/api/v1/projects"
    keeps = bool(ask(api).get("score_drives"))
    at = api + "/" + urllib.parse.quote(pid, safe="")
    there = [x for x in rows_of(ask(at), s["target"]) if x["set"] == s["set"] and x["source"] == s["source"]]
    if any(not keeps or has_drives(x) or bare(x) != bare(s) for x in there):       # the same score with its drives added is the one thing that may be sent again
        raise Refused(f"{s['target']} has a score on {s['set']} from {s['source']['id']} already")
    body = s if keeps else {**s, "by_scene": [{k: v for k, v in b.items() if k != "drives"} for b in s["by_scene"]]}
    after = [x for x in rows_of(ask(at + "/scores", body), s["target"]) if x["set"] == s["set"] and x["source"] == s["source"]]
    if len(after) != 1 or (after[0]["passes"], after[0]["contacts"]) != (s["passes"], s["contacts"]):
        raise Refused("the Workshop answered, but the project does not show this score: look at its page")
    return "entered" + ("" if keeps else "; this Workshop keeps no single drives yet, so how each one ended was not sent")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="outpost-runner project scores", description=__doc__.split("\n\n")[0])
    ap.add_argument("runs", nargs="+", type=Path, help="folders with the finished drives of ONE side on ONE set")
    ap.add_argument("--project", required=True, help="the project's id, as in its page's address")
    ap.add_argument("--target", required=True, help="baseline, or the attempt (a1, a2, ...)")
    ap.add_argument("--set", required=True, dest="set_name", help="the test set's name in the project")
    ap.add_argument("--source", required=True, help="a name for this comparison: the score's reference")
    ap.add_argument("--only", action="append", default=[], metavar="N", help="only this challenge's drives (may be repeated)")
    ap.add_argument("--family", action="append", default=[], metavar="N=NAME", help="name challenge N's rooms NAME-s<seed>, as the project's drawings do (may be repeated)")
    ap.add_argument("--url", default="http://127.0.0.1:8075", help="the Workshop's own address on this machine (default %(default)s)")
    ap.add_argument("--json", action="store_true", help="print the whole score, not its summary")
    ap.add_argument("--send", action="store_true", help="write it; without this nothing is sent")
    a = ap.parse_args(argv)
    try:
        if any("=" not in f for f in a.family):
            raise Refused("--family is N=NAME, like 26=chair_cluster")
        got = [r for r in drives(a.runs) if not a.only or str(r.get("challenge")) in a.only]
        if not got:
            raise Refused("no drive of those challenges there")
        s = score(got, a.target, a.set_name, a.source, dict(f.split("=", 1) for f in a.family))
        print(json.dumps(s, indent=1) if a.json else said(s))
        print(send(a.url, a.project, s) if a.send else "nothing sent (--send writes it)", file=sys.stderr)
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    return 0
