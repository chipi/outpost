"""The forgetting rule before and after (docs/wip/OPEN-ITEMS.md, the camera's near range entry, candidate (a)): replay
worldmodel's SemanticMap.integrate and forget over every recorded duck run that has sightings, with the rule as it was (every
look not seen is a miss) and with the new one (a miss only from a new vantage: the profile's looking.forget), and count per run what
each arm marks gone, and for each gone object whether the scene's truth still has an object of its kind there (a false forget).

What it replays: the run's recorded sightings (belief pose, field, range, detections) in time order, the grid at a look being the
last `world` record before it (what mapd's grid held when the navigator looked, or an older one: the world row is written when the
map changes; tests/test_forget_replay.py does the same), and the site's seeded objects of the first semantic snapshot. What it does
not replay: the belief's frame changes (a relocalisation or a loop closure moves the objects: `SemanticMap.move`), so an object the
run moved is placed by the sighting poses alone. `faithful` counts the runs whose old-rule arm marks gone what the run recorded.

Sources: the Observatory's runs (runfile's catalog, as remeasure.py reads them) and the nav folders of a host service's state (ticks.jsonl
with sighting, world and semantic events).
Run (the duck's venv): python forget_replay.py <data root> <nav folders glob> <out.json> [wall]
`wall`: a sight line counts unless mapd's grid has a wall on it (the rule of before K45, 2026-11-22, which the Observatory's November
explore runs were recorded with): the two arms are then compared on the runs that rule marked gone. Reading the catalog takes
minutes: the extracted runs are kept in the file named by FORGET_REPLAY_CACHE (pickle) when it is set."""

import bisect
import glob
import json
import math
import sys
from dataclasses import replace
from pathlib import Path

from duck.profile import load
from outpost_runner.sim_camera import SimCamera
from worldmodel import semantic_map as SM
from worldmodel.objects import DUCK_LIMITS, Limits, load_kinds

SIM = Path(__file__).resolve().parents[4] / "robots" / "duck" / "sim"
KINDS = load_kinds()
PROFILE = load("sim")
LOOK = PROFILE.looking
NEW = replace(DUCK_LIMITS, vantage_m=LOOK.forget.vantage_m, vantage_rad=math.radians(LOOK.forget.vantage_deg))
OLD = replace(DUCK_LIMITS, vantage_m=-1.0, vantage_rad=-1.0)
CAM = SimCamera(SIM / "apartment_layout.json", SIM / "apartment_objects.json", config={"hfov_deg": 60, "range_m": 3.0, "p_detect": 0.8})
TRUTH = []                                           # (id, kind, (x, y)) of the apartment's objects: the scene every recorded duck run has
for oid, kind, parts in CAM.objects:
    TRUTH.append((oid, kind, (sum(q.x for q in parts) / len(parts), sum(q.y for q in parts) / len(parts))))


def still_there(kind: str, at: tuple) -> tuple:
    """(whether the scene has an object of this kind within the robot's own association gate of `at`, the nearest one's distance)."""
    gate = DUCK_LIMITS.unique_m if KINDS.get(kind, {}).get("unique") else DUCK_LIMITS.assoc_m
    ds = [math.dist(at, p) for _, k, p in TRUTH if k == kind]
    d = min(ds) if ds else math.inf
    return d <= gate, d


def run_from_catalog(data) -> dict:
    sem, fr = data.sem, data.frames
    return {"sightings": [{"t": s["t"], "pose": s["pose"], "hfov_deg": s["hfov_deg"], "range_m": s["range_m"], "seen": s["seen"]}
                          for s in sem["sightings"]],
            "worlds": [{"t": w["t"], "grid": w["grid"]} for w in fr["worlds"]],
            "snapshots": [{"t": s["t"], "objects": s["objects"]} for s in sem["objects"]],
            "forgets": [], "scene": data.run.get("scene")}


def run_from_nav(folder: str) -> dict:
    out = {"sightings": [], "worlds": [], "snapshots": [], "forgets": [], "scene": "apartment"}
    for line in open(folder + "/ticks.jsonl"):
        r = json.loads(line)
        ev = r.get("event")
        if ev == "sighting":
            out["sightings"].append({k: r[k] for k in ("t", "pose", "hfov_deg", "range_m", "seen")})
        elif ev == "world":
            out["worlds"].append({"t": r["t"], "grid": r["grid"]})
        elif ev == "semantic":
            out["snapshots"].append({"t": r["t"], "objects": r["objects"]})
        elif ev == "forget":
            out["forgets"].append({"t": r["t"], "id": r["id"], "change": r["change"], "misses": r["misses"]})
    return out


def recorded_gone(run: dict) -> set:
    ids = {f["id"] for f in run["forgets"] if f["change"] == "gone"}
    for s in run["snapshots"]:
        ids |= {o["id"] for o in s["objects"] if o.get("gone")}
    return ids


def replay(run: dict, limits: Limits) -> dict:
    seeds = []
    if run["snapshots"]:
        seeds = [{**o, "n": max(o["n"], SM.CONFIRM_N), "misses": 0, "gone": False, "gone_t": None, "missing": False}
                 for o in run["snapshots"][0]["objects"] if "site" in (o.get("sources") or [])]
    m = SM.SemanticMap.from_json({"objects": seeds}, KINDS, limits=limits)
    wt = [w["t"] for w in run["worlds"]]
    gone, backs = {}, 0
    for s in run["sightings"]:
        i = bisect.bisect_right(wt, s["t"]) - 1
        grid = run["worlds"][i]["grid"] if i >= 0 else None
        dets = [SM.Detection(**{k: d[k] for k in ("kind", "x", "y", "radius", "z0", "z1", "range_m", "confidence", "source")}) for d in s["seen"]]
        pose = tuple(s["pose"])
        backs += sum(1 for c, _ in m.integrate(dets, pose, s["t"]) if c == "back")
        for c, o in m.forget(pose, s["hfov_deg"] or 60.0, s["range_m"] or 3.0, grid, s["t"]):
            if c in ("gone", "missing"):
                gone[o.oid] = {"change": c, "kind": o.kind, "at": [round(o.x, 3), round(o.y, 3)], "t": round(s["t"], 1), "misses": o.misses}
    return {"gone": gone, "back": backs, "objects": len([o for o in m.objects if o.n >= SM.CONFIRM_N])}


def load_runs(root: str, nav_glob: str) -> dict:
    import os
    import pickle
    cache = os.environ.get("FORGET_REPLAY_CACHE")
    if cache and os.path.exists(cache):
        return pickle.load(open(cache, "rb"))
    from runfile.catalog import Catalog
    cat = Catalog(Path(root))
    cat.scan_paths()
    runs = {}
    for rid in sorted(k for k in cat.paths if k.startswith("duck/")):
        try:
            data = cat.get(rid).data
        except Exception as e:                                      # an unreadable run is said, not skipped silently
            print(f"UNREADABLE {rid}: {str(e)[:80]}", flush=True)
            continue
        if data.sem["sightings"]:
            runs["obs:" + rid] = run_from_catalog(data)
    for folder in sorted(glob.glob(nav_glob)):
        try:
            r = run_from_nav(folder)
        except FileNotFoundError:
            continue
        if r["sightings"]:
            runs["nav:" + folder.split("/state/")[0].rsplit("/", 1)[-1] + "/" + folder.rstrip("/").rsplit("/", 1)[-1]] = r
    if cache:
        pickle.dump(runs, open(cache, "wb"))
    return runs


def main(root: str, nav_glob: str, out_path: str, era: str = "") -> None:
    runs = load_runs(root, nav_glob)
    if era == "wall":
        SM.sight_clear = lambda grid, a, b: not SM.wall_between(grid, a, b)
    rows = {}
    for name, run in runs.items():
        rec = recorded_gone(run)
        row = {"looks": len(run["sightings"]), "recorded_gone": sorted(rec)}
        for arm, lim in (("old", OLD), ("new", NEW)):
            res = replay(run, lim)
            for oid, g in res["gone"].items():
                g["truth_still_there"], g["truth_d_m"] = still_there(g["kind"], tuple(g["at"]))
                g["truth_d_m"] = round(g["truth_d_m"], 2) if math.isfinite(g["truth_d_m"]) else None
            row[arm] = res
        row["faithful"] = sorted(row["old"]["gone"]) == sorted(rec)
        rows[name] = row
    json.dump(rows, open(out_path, "w"), indent=1)
    print(f"{'run':62s} looks  rec | old: gone false | new: gone false | faithful")
    tot = {"old": [0, 0], "new": [0, 0]}
    for name, r in rows.items():
        line = f"{name[:62]:62s} {r['looks']:5d} {len(r['recorded_gone']):4d} |"
        for arm in ("old", "new"):
            g = r[arm]["gone"]
            false = sum(1 for v in g.values() if v["truth_still_there"])
            tot[arm][0] += len(g)
            tot[arm][1] += false
            line += f" {len(g):4d} {false:5d} |"
        print(line, "yes" if r["faithful"] else "NO")
    print(f"runs {len(rows)}; faithful {sum(r['faithful'] for r in rows.values())}; "
          f"old gone {tot['old'][0]} (false {tot['old'][1]}), new gone {tot['new'][0]} (false {tot['new'][1]})")


if __name__ == "__main__":
    main(*sys.argv[1:5])
