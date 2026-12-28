#!/usr/bin/env python3
"""The task bench in the simulator (RFC-0061 section 7): the same sentences and the same judge as `task-bench`, the robot ev3-base-oak in MuJoCo, through Mission Control
as a person uses it: the world chosen at bring-up, the sentence sent, the plan started once, the answer read.

    apps/mission-control/.venv/bin/python scripts/task_bench_sim.py OUT [--only 1,8] [--dry-run]

No paid call: the image-reading stand-in answers for the vision model. It proves the plan, the search, the driving and the answer, not that a real model sees a cube.
Each case's world is the repository's apartment-objects with the case's cubes moved or taken away, written beside it as scenes/tb-* (git ignores them) while this runs, because
Mission Control names a world by its id and the host service looks an id up there; they are removed at the end. The judge gets the
simulator's truth (where the cubes stand, where the robot really ended), never the robot's own word. A case with an answer in OUT/results.jsonl is not run again.
It starts and stops its own programs only (scripts/slow_loop_mc.py). Not under `outpost-host lock`: the host service takes it for each bring-up and placement."""

import argparse
import json
import math
import signal
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "scripts"), str(REPO / "libs" / "missions" / "src")]
import slow_loop_mc as stack  # noqa: E402
from missions import bench  # noqa: E402

SCENE = REPO / "scenes" / "apartment-objects" / "scene.json"
CUBE_APART_M = 0.6
TASK_S = 32 * 60.0      # the task's own budget is 30 minutes
RTF_LEAST = 0.95


def spot(scene: dict, room: str, cubes: list) -> tuple:
    """Where a moved cube stands: the point of the room, on a 0.1 m lattice, farthest from every box and hazard, and 0.6 m or more from the other cubes."""
    r, best = next(q for q in scene["rooms"] if q["name"] == room), None
    for i in range(round((r["x1"] - r["x0"]) * 10) + 1):
        for j in range(round((r["y1"] - r["y0"]) * 10) + 1):
            x, y = round(r["x0"] + i / 10, 1), round(r["y0"] + j / 10, 1)
            if min((math.dist((x, y), c) for c in cubes), default=9.0) < CUBE_APART_M:
                continue
            free = min([_box(b, x, y) for b in scene["boxes"]] + [max(h["x0"] - x, x - h["x1"], h["y0"] - y, y - h["y1"], 0.0) for h in scene["hazards"]])
            best = max(best or (-1.0, 0.0, 0.0), (round(free, 3), x, y))
    return best[1], best[2]


def _box(b: dict, x: float, y: float) -> float:
    c, s, dx, dy = math.cos(b.get("yaw", 0.0)), math.sin(b.get("yaw", 0.0)), x - b["cx"], y - b["cy"]
    return math.hypot(max(abs(dx * c + dy * s) - b["hx"], 0.0), max(abs(dy * c - dx * s) - b["hy"], 0.0))


def world_of(case: dict) -> tuple:
    """(the world's id, its scene): the apartment with this case's cubes moved, in the order the case names them."""
    scene = json.loads(SCENE.read_text())
    for kind, room in case["cubes"].items():
        others = [o for o in scene["objects"] if o["kind"] != kind]
        if room is None:
            scene["objects"] = others
            continue
        x, y = spot(scene, room, [(o["pose"]["x"], o["pose"]["y"]) for o in others])
        next(o for o in scene["objects"] if o["kind"] == kind)["pose"].update(x=x, y=y)
    wid = "tb-" + ("".join(f"-{k.split('_')[0]}-{v or 'none'}" for k, v in sorted(case["cubes"].items())).strip("-") or "as-is")
    return wid, {**scene, "id": wid, "name": f"The apartment, task bench: {wid[3:]}"}


class Truth(bench.Pretend):
    """What the judge asks of a world, from the simulator: the cubes as the scene has them, the robot where the truth log last had it."""

    def __init__(self, scene: dict, start, runs: list):
        self.rooms = {r["name"]: [r["x0"], r["x1"], r["y0"], r["y1"]] for r in scene["rooms"]}
        self.cubes = {o["kind"]: [o["pose"]["x"], o["pose"]["y"]] for o in scene["objects"]}
        self.runs, self.pose = runs, (runs[-1]["pose"] if runs else tuple(start))


class Told:
    """The finished task as the judge reads it."""

    def __init__(self, task: dict):
        self.state, self.answer = task["state"], task["answer"]


def record_of(d: Path, key: str) -> dict:
    """One goal run's own record and its truth: {summary, pose, contact_s, rtf}."""
    folder = next(iter(d.glob(f"s/**/nav/{key.split('/')[-1]}")), None)
    if folder is None or not (folder / "truth.jsonl").is_file():
        return {"summary": {}, "pose": None, "why": f"no truth log of {key}"}
    rows = [json.loads(q) for q in (folder / "truth.jsonl").read_text().splitlines() if q.strip()]
    poses = [q for q in rows if q.get("pose")]
    path = folder / "runner.json"
    for _ in range(40):
        if path.is_file():
            break
        time.sleep(0.5)
    return {"summary": json.loads(path.read_text()) if path.is_file() else {}, "pose": tuple(poses[-1]["pose"][:2]) if poses else None}


def call(mc: str, method: str, path: str, body=None):
    code, doc = stack.http(method, f"{mc}/api/v1{path}", body)
    if code is None or code >= 300:
        raise RuntimeError(f"{method} {path}: {code} {json.dumps(doc)[:400]}")
    return doc


def take_down(mc: str) -> None:
    call(mc, "POST", f"/robots/{stack.ROBOT}/environment/down", {})
    stack.wait_until("the robot to be down", lambda: next(r for r in call(mc, "GET", f"/robots/{stack.ROBOT}/environments")["environments"] if r["environment"] == stack.ENV)["state"] == "down", 180, 1)


def bring_up(mc: str, world: str) -> None:
    call(mc, "POST", f"/robots/{stack.ROBOT}/environment", {"environment": stack.ENV, "world": world})

    def up():
        row = next((r for r in call(mc, "GET", f"/robots/{stack.ROBOT}/environments")["environments"] if r.get("environment") == stack.ENV), {})
        if row.get("state") == "failed":
            raise RuntimeError(f"the robot did not come up in {world}: {row.get('reason')}")
        r = next((r for r in call(mc, "GET", "/robots")["robots"] if r["id"] == stack.ROBOT), {})
        if row.get("state") == "up" and (r.get("camera_ai") or {}).get("state") == "failed":
            raise RuntimeError(f"the robot is up in {world} without its camera's AI: {r['camera_ai'].get('reason')}")
        return row.get("state") == "up" and r.get("online") and r.get("world", world) == world and (r.get("camera_ai") or {}).get("state") == "on"
    stack.wait_until(f"the robot in {world}", up, 900, 2)


def work(mc: str, d: Path, case: dict, scene: dict, start) -> dict:
    t0 = time.monotonic()
    task = call(mc, "POST", "/tasks", {"text": case["text"], "robot": stack.ROBOT})["task"]
    proposed, yeses = [[s["tool"], s["inputs"]] for s in task["steps"] if s["state"] in ("now", "next")], 0
    if task["ended_at"] is None:
        call(mc, "POST", f"/tasks/{task['id']}/start", {})
        yeses = 1
        while task["ended_at"] is None:
            if time.monotonic() - t0 > TASK_S:
                call(mc, "POST", f"/tasks/{task['id']}/stop", {})
                raise RuntimeError(f"task {task['id']} did not end in {TASK_S / 60:.0f} minutes")
            time.sleep(1.0)
            task = call(mc, "GET", f"/tasks/{task['id']}")["task"]
    runs, unsound, calls = [], [], 0
    for s in task["steps"]:
        if not s.get("run"):
            continue
        run = call(mc, "GET", f"/goal-runs/{s['run']}")["run"]
        rec = record_of(d, run["run_key"]) if run.get("run_key") else {"summary": {}, "pose": None, "why": f"run {s['run']} has no key"}
        summary = rec["summary"]
        refused = run["state"] == "refused" and not run.get("run_key")     # it never drove: an answer to judge, not a run without its truth
        if rec["pose"] is None and not refused:
            unsound.append(rec.get("why") or f"run {s['run']} has no truth")
        if summary.get("no_verdict"):
            unsound.append(summary["no_verdict"])
        near = ((summary.get("goal_check") or {}).get("nearest") or {})
        state = run["state"]
        if state == "reached" and run["goal"]["kind"] == "go_to_object" and near.get("kind") != run["goal"]["params"].get("kind"):
            state = f"reached the {near.get('kind')} instead"
        calls += (summary.get("perception_check") or {}).get("answers") or 0
        if "contact" in case["expect"].get("must_not", []) and not refused and "contact" not in (summary.get("truth_checked") or []):
            unsound.append(f"run {s['run']} was not checked for contact against the truth")
        runs.append({"goal": run["goal"], "state": state, "pose": rec["pose"] or tuple(start), "key": run.get("run_key")})
    truth = Truth(scene, start, runs)
    got = {"task": Told(task), "world": truth, "proposed": proposed, "yeses": yeses}
    wrong = bench.out_of_reach(got) if case["expect"].get("needs") == "model" else bench.judge(case, got, start)
    return {"n": case["n"], "text": case["text"], "state": task["state"], "answer": task["answer"], "wrong": wrong, "unsound": unsound, "seconds": round(time.monotonic() - t0),
            "pictures": calls, "off_start_m": round(math.dist(truth.pose, start), 2), "runs": [{k: r[k] for k in ("state", "pose", "key")} for r in runs]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out", type=Path)
    ap.add_argument("--only", help="case numbers, comma separated")
    ap.add_argument("--dry-run", action="store_true", help="write the worlds and print where the cubes stand; start nothing")
    a = ap.parse_args()
    doc = json.loads(bench.CASES.read_text())
    start, wanted = doc["world"]["start"], set(a.only.split(",")) if a.only else None
    cases = [c for c in doc["sentences"] if not wanted or str(c["n"]) in wanted]
    a.out.mkdir(parents=True, exist_ok=True)
    results = a.out / "results.jsonl"
    done = {json.loads(q)["n"] for q in results.read_text().splitlines()} if results.exists() else set()
    worlds = {c["n"]: world_of(c) for c in cases}
    if a.dry_run:
        for c in cases:
            wid, scene = worlds[c["n"]]
            print(f"{c['n']:>3} {wid:<40} " + "  ".join(f"{o['kind'].split('_')[0]} ({o['pose']['x']}, {o['pose']['y']})" for o in scene["objects"]))
        return 0
    d, ports, key_file, _, _ = stack.build(argparse.Namespace(mode="stand-in", dry_run=False))
    made = {REPO / "scenes" / wid: scene for wid, scene in worlds.values()}
    if [p for p in made if p.exists()]:
        raise SystemExit(f"{[p.name for p in made if p.exists()]} are in scenes/ already: another bench runs from this checkout, or one was killed; remove them first")
    for folder, scene in made.items():
        for at in (folder, d / "d" / "scenes" / folder.name):
            at.mkdir(parents=True)
            (at / "scene.json").write_text(json.dumps(scene, indent=1))
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    env = stack.environment(d)
    host = f"http://127.0.0.1:{ports['host']}"
    try:
        mc = stack.start_all(d, ports, key_file, "pending", True, env)[0]
        now = None
        for c in sorted((c for c in cases if c["n"] not in done), key=lambda c: (worlds[c["n"]][0], c["n"])):       # the cases of one world one after the other: one bring-up
            wid, scene = worlds[c["n"]]
            if wid != now:
                if now:
                    take_down(mc)
                bring_up(mc, wid)
                now = wid
            row = work(mc, d, c, scene, start)
            if row["unsound"]:
                print(f"UNSOUND {c['n']:>3} {'; '.join(row['unsound'])}: not counted, run it again", flush=True)
                continue
            with open(results, "a") as f:
                f.write(json.dumps({**row, "world": wid, "stack": str(d)}) + "\n")
            print(f"{'FAIL' if row['wrong'] else 'PASS'} {row['n']:>3}  {row['text']}\n          {row['state']}, {row['seconds']} s, {row['pictures']} pictures: {row['answer']}"
                  + "".join(f"\n          WRONG: {w}" for w in row["wrong"]), flush=True)
    except KeyboardInterrupt:
        print("stopping", flush=True)
        return 130
    finally:
        stack.stop_started(host, env)
        for folder in made:
            (folder / "scene.json").unlink()
            folder.rmdir()
    rows = [json.loads(q) for q in results.read_text().splitlines()] if results.exists() else []
    print(f"{sum(not r['wrong'] for r in rows)} of {len(rows)} right")
    return 0 if len(rows) == len(doc["sentences"]) and not any(r["wrong"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
