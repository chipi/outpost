"""The referee's after-the-run check of the perception process's answers (RFC-0053 3.8.6, step c7): it reads the recording it holds and its own truth log, places each detection in the world with the
TRUTH pose at the capture, matches it to the nearest scene object of its kind, and reports. Truth judges here and never feeds back: this runs in the referee after the goal, the process, the
gateway and the navigator receive nothing of it (ADR-0022). A detection counts as a match within MATCH_LIMIT_M of an object of its kind; past
that it sets no threshold (Q43, A) and changes no verdict, no guardrail and no `as_expected`; `runner.json` carries it, read and not
compared as arms.

What it needs and how it gets it:
- the answers: `/perception/answers` and `/perception/calls` of the part file (`runfile.perceptionmsg`, `runfile.modelcallmsg`);
- the truth pose at `captured_at_ns`: between the two samples of the run's truth log on both sides of it, or the nearest one when only one is within
  `truthcopy.MAX_GAP_NS` (`truth_pose_by` says which), else the answer is `unplaced` and none of its detections is judged;
- the scene's objects: the `objects` list of the scene JSON, the only truth source (agreed with the computer vision session, 2026-12-26), each
  `{id, kind, label, colour, pose {x, y, yaw}, size_m [x, y, z]}` in the world frame, `kind` as the profile's vocabulary names it. The referee reads them; the perception process never does.
  The world builder adds each as a coloured geom named `obj/<id>`, and nothing reads identity from MJCF names. A scene with no `objects` has nothing to judge against, and the check says so
  instead of reporting zero error. An object's size is `size_m` (its footprint's larger half, `object_radius_m`, is reported beside the error, with no threshold);
- the camera's place and field, from the evaluator's profile (its `depth_image` sensor whose source is `image`): the mount's x, y and yaw, the horizontal field and the range.
A missed object is one in the camera's field and range at a capture that no detection of its kind matched; occlusion is not modelled, so a miss is an upper bound."""

import math
import statistics
from pathlib import Path

from runfile import modelcallmsg, perceptionmsg
from runfile.mcapio import PartFollower
from runfile.truthcopy import MAX_GAP_NS

MATCH_LIMIT_M = 0.25      # the operator, 2026-12-27 (Q43), after reading the first runs: right answers were up to 0.15 m off, a green cube called red up to 1.55 m from the red one
NO_THRESHOLD = f"a detection matches within {MATCH_LIMIT_M} m of an object of its kind; no threshold is set on the counts or the error (RFC-0053 Q43): they are read, not judged; the check changes no verdict"


def _camera(profile_data: dict | None) -> dict | None:
    """The camera's place and field in the robot frame, from the merged profile; None when the profile has no `depth_image` sensor with source `image`."""
    for sid, entry in ((profile_data or {}).get("sensors") or {}).items():
        if isinstance(entry, dict) and entry.get("kind", sid) == "depth_image" and entry.get("source") == "image":
            mount = entry.get("mount") or {}
            try:
                return {"x": float(mount.get("x_m", 0.0)), "y": float(mount.get("y_m", 0.0)), "yaw": math.radians(float(mount.get("yaw_deg", 0.0))),
                        "half": math.radians(float(entry["hfov_deg"])) / 2, "range": float(entry["range_m"]), "range_min": float(entry["range_min_m"])}
            except (KeyError, TypeError, ValueError):
                return None
    return None


def _objects(raw) -> list:
    """The scene's `objects` as flat dicts {id, kind, x, y, radius}; an entry without an id, a kind, a pose x and y, or a `size_m` of three positive numbers is left out."""
    out = []
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    for o in raw or ():
        if not isinstance(o, dict) or not isinstance(o.get("kind"), str) or o.get("id") is None:
            continue
        pose, size = o.get("pose"), o.get("size_m")
        if not (isinstance(pose, dict) and num(pose.get("x")) and num(pose.get("y")) and isinstance(size, (list, tuple)) and len(size) == 3 and all(num(v) and v > 0 for v in size)):
            continue
        out.append({"id": o["id"], "kind": o["kind"], "x": float(pose["x"]), "y": float(pose["y"]), "radius": round(max(size[0], size[1]) / 2, 4)})
    return out


def _world(pose, x: float, y: float) -> tuple:
    c, s = math.cos(pose[2]), math.sin(pose[2])
    return pose[0] + x * c - y * s, pose[1] + x * s + y * c


def _in_field(camera: dict, pose, obj: dict) -> bool:
    cx, cy = _world(pose, camera["x"], camera["y"])
    dx, dy = obj["x"] - cx, obj["y"] - cy
    r = math.hypot(dx, dy)
    if not camera["range_min"] <= r <= camera["range"]:
        return False
    bearing = math.atan2(dy, dx) - (pose[2] + camera["yaw"])
    return abs(math.atan2(math.sin(bearing), math.cos(bearing))) <= camera["half"]


def read_part(path: Path) -> tuple:
    """(answers, calls) of a perception part file, decoded; a file the follower cannot read raises ValueError with the path in it."""
    return _read(path)[:2]


def _read(path: Path) -> tuple:
    """`read_part`, and whether the file says its gateway was a stand-in."""
    follower = PartFollower(Path(path))
    answers, calls = [], []
    for topic, _, _, _, data in follower.poll():
        if topic == "/perception/answers":
            answers.append(perceptionmsg.decode_record(data))
        elif topic == "/perception/calls":
            calls.append(modelcallmsg.decode_record(data))
    errors = follower.take_errors()
    if errors:
        raise ValueError(f"{path}: {errors[0]}")
    return answers, calls, follower.meta.get("outpost.recording", {}).get("perception.stand_in") == "true"


def remote_of(part: Path | None) -> str | None:
    """The label the run's build takes from the perception process's recording (ADR-0028's amendment, rule 2): `live` when a call of the part reached a model, else None. A part that cannot be
    read, or has no call, labels nothing; the check says why it could not read (`unreadable`)."""
    try:
        return "live" if part is not None and _remote(*_read(part)[1:]) == "live" else None
    except (OSError, ValueError):
        return None


def check(part: Path | None, truth, objects: list | None, profile_data: dict | None, impairment=None) -> dict:
    """`perception_check` for `runner.json`. `truth`: the run's `TruthLog` (or None for a run with no truth: every answer is unplaced); `objects`: the scene's, or None."""
    if part is None:
        return {"state": "none", "why": "the perception process recorded nothing for this goal", "note": NO_THRESHOLD}
    try:
        if not Path(part).is_file():
            raise FileNotFoundError(f"{part}: the recording is not there")
        answers, calls, stand_in = _read(part)
    except (OSError, ValueError) as exc:
        return {"state": "unreadable", "why": str(exc), "note": NO_THRESHOLD}
    camera = _camera(profile_data)
    objects = _objects(objects)
    placed = unplaced = 0
    errors, false, missed, per_answer = [], 0, 0, []
    detections = 0
    for a in answers:
        row = {"seq": a["seq"], "status": a["status"], "reason": a.get("reason"), "detections": len(a["detections"])}
        detections += len(a["detections"])
        per_answer.append(row)
        if not a["detections"] and a["status"] != "answer":
            continue
        sample = truth.pose_at(a["captured_at_ns"], MAX_GAP_NS) if truth is not None and a.get("captured_at_ns") is not None else None
        if sample is None:
            unplaced += 1
            row["placed"] = False
            continue
        placed += 1
        pose, row["truth_pose_by"] = sample
        row["placed"] = True
        taken = set()
        row["matches"] = []
        for d in a["detections"]:
            x, y = _world(pose, d["x"], d["y"])
            near = sorted(((math.hypot(o["x"] - x, o["y"] - y), i) for i, o in enumerate(objects) if o["kind"] == d["kind"] and i not in taken))
            if not near or near[0][0] > MATCH_LIMIT_M:
                false += 1
                row["matches"].append({"kind": d["kind"], "false": True, **({"nearest": objects[near[0][1]]["id"], "nearest_m": round(near[0][0], 4)} if near else {})})
                continue
            err, i = near[0]
            taken.add(i)
            errors.append(err)
            row["matches"].append({"kind": d["kind"], "object": objects[i]["id"], "error_m": round(err, 4), "object_radius_m": objects[i]["radius"]})
        if camera is not None:
            row["missed"] = [o["id"] for i, o in enumerate(objects) if i not in taken and _in_field(camera, pose, o)]
            missed += len(row["missed"])
    reasons = {}
    for a in answers:
        key = a["status"] if a.get("reason") is None else f"{a['status']}:{a['reason']}"
        reasons[key] = reasons.get(key, 0) + 1
    out = {"state": "checked" if objects else "no_objects", "by": "truth", "answers": len(answers), "answers_placed": placed, "answers_unplaced": unplaced, "detections": detections,
           "match_limit_m": MATCH_LIMIT_M, "matched": len(errors), "false_detections": false, "missed": missed if camera is not None else None, "results": reasons,
           "match_error_m": {"median": round(statistics.median(errors), 4), "max": round(max(errors), 4)} if errors else None,
           "scene_objects": len(objects), "depth_impairment": impairment, "remote": _remote(calls, stand_in), "per_answer": per_answer, "note": NO_THRESHOLD}
    if not objects:
        out["why"] = "the scene names no `objects`: nothing to judge the detections against, so no error is reported (RFC-0053 3.8.6: how a MuJoCo world's objects are read is not designed)"
    if camera is None:
        out["missed_why"] = "the profile has no depth camera with source `image`: the field of view is not known"
    return out


def _remote(calls: list, stand_in: bool = False) -> str | None:
    """`live` when any call of the part reached a model, `replay` or `stand-in` for the others (RFC-0053 3.9.4: a run with a live call is labelled so); None with no call."""
    modes = {c.get("mode") for c in calls}
    if not modes:
        return None
    if stand_in:                # a call record's `live` says a call went out, not to what
        return "stand-in"
    return "live" if "live" in modes else ",".join(sorted(m for m in modes if m)) or None
