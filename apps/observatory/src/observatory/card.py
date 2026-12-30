"""A run as its tile on the start page shows it: the route on the floor plan, what it found, and what was asked (GET /api/v1/runs/{key}/card).

The route is the truth's where the run has one, else where the robot believed it was; `basis` says which. A thing found is an object the navigator says
it stood at (a `found` event `reached`), at its last place in the run's semantic map, in the world frame. The navigator lists one thing twice when two
looks placed it a little apart, so two of a kind within SAME_M are one here, at the later place."""

import math
import re

from observatory import query
from runfile.se2 import compose

VERSION = 1
POINTS_MAX = 160
SAME_M = 0.3


def _num(*v) -> bool:
    return all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in v)


def _world(run: dict, t: float, p) -> tuple | None:
    m2w = query.epoch_at(run, t)
    return tuple(compose(m2w, (p[0], p[1], 0.0)))[:2] if m2w else None


def route(run: dict, frames: dict, n: int) -> dict | None:
    ts = frames["t"]
    pts = [(p[0], p[1]) for p in frames["truth"][:n] if p is not None]
    basis = "truth"
    if not pts:
        basis = "belief"
        pts = [w for i, p in enumerate(frames["belief"][:n]) if p is not None and (w := _world(run, ts[i], p)) is not None]
    if not pts:
        return None
    step = max(1, -(-len(pts) // (POINTS_MAX - 1)))
    kept = pts[::step]
    if kept[-1] != pts[-1]:
        kept.append(pts[-1])
    return {"basis": basis, "points": [[round(x, 2), round(y, 2)] for x, y in kept]}


def found(run: dict, sem: dict) -> list:
    last = {}
    for snap in sem.get("objects") or []:
        for o in snap.get("objects") or []:
            if isinstance(o, dict) and isinstance(o.get("id"), str) and _num(o.get("x"), o.get("y")):
                last[o["id"]] = (snap["t"], o)
    out = []
    for e in run["events"]:
        v = (e.get("decision") or {}).get("values") or {}
        if e["kind"] != "found" or v.get("status") != "reached" or not isinstance(v.get("object"), str):
            continue
        t, o = last.get(v["object"], (None, None))
        kind = (o or {}).get("kind")
        kind = kind if isinstance(kind, str) and kind else re.sub(r"_\d+$", "", v["object"])
        at = _world(run, t, (o["x"], o["y"])) if o else None
        row = {"kind": kind, "id": v["object"], "t": round(e["t"], 3), "at": [round(at[0], 3), round(at[1], 3)] if at else None}
        same = next((i for i, x in enumerate(out) if x["kind"] == kind and (x["id"] == row["id"] or (x["at"] and row["at"] and math.dist(x["at"], row["at"]) <= SAME_M))), None)
        if same is None:
            out.append(row)
        else:
            out[same] = {**row, "t": out[same]["t"]}
    return out


def card(run: dict, frames: dict, n: int, sem: dict) -> dict:
    g = run.get("goal_run") if isinstance(run.get("goal_run"), dict) else {}
    return {"goal": {"name": g.get("name") if isinstance(g.get("name"), str) else None, "kind": g.get("kind") if isinstance(g.get("kind"), str) else None},
            "route": route(run, frames, n), "found": found(run, sem)}
