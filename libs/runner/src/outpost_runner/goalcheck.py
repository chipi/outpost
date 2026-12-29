"""The referee's after-the-goal check of a `go_to_object` through perception (RFC-0058 section 9): which object the robot really stands at, how far from it and facing where, by the truth log's last
sample and the scene's `objects`, and how far the navigator's own answer was from it. Truth judges here and never feeds back: it runs when the goal is over, and the navigator and the perception
process are given nothing of it, the kind the goal's name resolved to included (ADR-0022). It sets no threshold and changes no verdict (D7): the goal's `done_when` is repeated beside the numbers."""

import math

from outpost_runner.perceptioncheck import _camera, _in_field, _objects
from runfile.navcontract import by_perception
from worldmodel.site import inside

NO_THRESHOLD = "no threshold is set (RFC-0058 D7): the numbers are read, not judged; the check changes no verdict"


def _norm(name) -> str:
    return "_".join(str(name).strip().lower().split())


def _kind(name, profile_data: dict | None) -> str:
    """The vocabulary's kind the goal's name is (its own name or an alias), else the name as a kind."""
    n = _norm(name)
    for sid, e in ((profile_data or {}).get("sensors") or {}).items():
        if isinstance(e, dict) and e.get("kind", sid) == "perception":
            return next((k for k, row in (e.get("vocabulary") or {}).items() if n == k or n in map(_norm, row.get("aliases", ()))), n)
    return n


def _nearest(objects: list, x: float, y: float) -> tuple:
    return min(((math.hypot(o["x"] - x, o["y"] - y), o) for o in objects), key=lambda t: t[0])


def _brief(at: tuple) -> dict:
    return {"id": at[1]["id"], "kind": at[1]["kind"], "centre_m": round(at[0], 3)}


def _area(goal: dict, of_kind: list) -> dict:
    """The room the goal was limited to and how many of the kind stand in it, so that a "not found" can be judged; nothing for a goal over the whole site."""
    aid = goal["params"].get("area")
    if aid is None:
        return {}
    room = next((a for a in (goal.get("seed") or {}).get("areas") or [] if a.get("id") == aid), None)
    outline = (room or {}).get("outline")
    return {"area": {"id": aid, "name": (room or {}).get("name"), "of_kind": sum(inside((o["x"], o["y"]), outline) for o in of_kind) if outline else None}}


def _several(goal: dict, state: str | None, result: dict | None, truth, objects: list | None, profile_data: dict | None) -> dict:
    """The check of a search for several kinds (contract 1.15): each kind's own, with how near the robot ever came to one of them (`closest_m`), since it stands at the last alone when the goal ends."""
    found = {_kind((f.get("object") or {}).get("kind"), profile_data): f for f in (result or {}).get("found") or []}
    missed = "not_found" if state in ("reached", "not_found") else state      # a tour cut short or stopped says nothing of a kind it did not get to
    each = []
    for name in goal["params"]["kinds"]:
        kind = _kind(name, profile_data)
        one = {**goal, "params": {**{k: v for k, v in goal["params"].items() if k != "kinds"}, "kind": name}}
        got = check(one, "reached" if kind in found else missed, found.get(kind), truth, objects, profile_data)
        of_kind = [o for o in _objects(objects) if o["kind"] == kind]
        got.pop("stand_error_m", None)       # of the last stand only: the robot has driven on from the others
        if of_kind and truth is not None and truth.samples:
            got["closest_m"] = round(min(_nearest(of_kind, *s["pose"][:2])[0] for s in truth.samples), 3)
        each.append(got)
    return {"state": each[0]["state"] if len({e["state"] for e in each}) == 1 else "checked", "by": "truth", "goal_state": state, "asked": goal["params"]["kinds"], "note": NO_THRESHOLD, "each": each}


def check(goal: dict, state: str | None, result: dict | None, truth, objects: list | None, profile_data: dict | None) -> dict | None:
    """`goal_check` for `runner.json`; None for a goal it is not about. `result`: the navigator's, or None; `truth`: the run's TruthLog, or None; `objects`: the scene's."""
    if not by_perception(goal):
        return None
    if "kinds" in goal["params"]:
        return _several(goal, state, result, truth, objects, profile_data)
    kind = _kind(goal["params"].get("kind"), profile_data)
    out = {"by": "truth", "goal_state": state, "asked": goal["params"].get("kind"), "kind": kind, "note": NO_THRESHOLD}
    placed = _objects(objects)
    if not placed:
        return {"state": "no_objects", **out, "why": "the scene names no `objects`: nothing to measure the goal against"}
    if truth is None or not truth.samples:
        return {"state": "no_truth", **out, "why": "the run has no truth sample"}
    of_kind = [o for o in placed if o["kind"] == kind]
    pose = truth.samples[-1]["pose"]
    out = {**out, "of_kind": len(of_kind), "nearest": _brief(_nearest(placed, *pose[:2])), **_area(goal, of_kind)}
    if not of_kind:
        return {"state": "none_of_kind", **out, "why": f"the scene has no {kind}"}
    away, target = _nearest(of_kind, *pose[:2])
    bearing = math.remainder(math.atan2(target["y"] - pose[1], target["x"] - pose[0]) - pose[2], math.tau)
    done = (goal.get("conditions") or {}).get("done_when") or {}
    out.update({"target": {"id": target["id"], "centre_m": round(away, 3), "side_m": round(away - target["radius"], 3), "bearing_deg": round(math.degrees(bearing), 1)},
                "done_when": {k: done.get(k) for k in ("within_m", "facing_deg")}, "robot": [round(v, 3) for v in pose],
                "object_error_m": None, "object_is": None, "claimed_nearest": None, "stand_error_m": None, "in_view_after_s": None})
    claimed, stand = (result or {}).get("object") or {}, (result or {}).get("stand") or {}
    if isinstance(claimed.get("x"), (int, float)) and isinstance(claimed.get("y"), (int, float)):
        error, really = _nearest(of_kind, claimed["x"], claimed["y"])
        out.update(object_error_m=round(error, 3), object_is=really["id"], claimed_nearest=_brief(_nearest(placed, claimed["x"], claimed["y"])))
    if isinstance(stand.get("x"), (int, float)) and isinstance(stand.get("y"), (int, float)):
        out["stand_error_m"] = round(math.hypot(stand["x"] - pose[0], stand["y"] - pose[1]), 3)
    camera = _camera(profile_data)
    if camera is not None:          # occlusion is not modelled: the earliest it can have been seen; the depth's shortest range is no limit of the colour image
        camera = {**camera, "range_min": 0.0}
        first = next((s["wall_ns"] for s in truth.samples if any(_in_field(camera, s["pose"], o) for o in of_kind)), None)
        out["in_view_after_s"] = None if first is None else round((first - truth.ns[0]) / 1e9, 1)
    return {"state": "checked", **out}
