"""The Workshop's training projects (RFC-0059 sections 2, 3, 4.1, 4.3, 5 and 8; build step P1): what is wrong, what would prove it better, every attempt with its one change and its
counts, and how the project ended. The record only: nothing here starts a job, scores or calls another app (`launch` checks a job; the page records it with Mission Control). On a `decide_on` set the decision rule is read from the counts (`decisions`).

Where: `<state>/projects/<id>/events.jsonl`, one JSON event a line, appended, never rewritten. An event is `{n, prev, time, client, kind, ...}`: `n` counts from 1, `prev` is the sha256 of the
previous line's bytes (null for the first), and the first event, `create`, names the format's version. The project is what its events add up to (`fold`), so a history can be read, and a
check of it can be made, by anyone with the file.

What this module decides (each is one place to change):
 - a line that cannot be read, a `prev` that is not the hash of the line before, a gap in `n` or an event that breaks a rule is a broken chain: a read reports it (`chain.ok` false, and the
   project as far as it was sound), nothing is repaired, and every further write is refused. Only a torn LAST line, one with no newline after it (a crash in the middle of a write that was
   never answered), is not a break: a read ignores it, and the next write cuts it off first;
 - a write holds a file lock (`flock`, so two threads and two processes queue), re-reads and re-checks the file, and then appends one line in one write, flushed to disk;
 - the goal is `{measure, direction, limits, decision_rule}`; its sha256 (canonical JSON) is written at the lock. Before it `edit_goal` replaces the plan; after it only `amend_goal` changes
   the goal or the sets, dated, with a reason and the old text kept in the event;
 - a score is counts per set and the commit it was played at, with its source as a typed reference. A score at a commit other than the baseline's is kept and marked `comparable: false`;
 - a score may carry each scene's own result (`by_scene`), which must add up to its totals, and a set may carry its rooms' shapes (`record_rooms`, the newest is drawn); both are optional;
 - a score sent again with the drives it lacked is the same score told in full, not a second one: the set was read once (`_same_but_drives`);
 - a reference is typed and names a thing by its own id or checksum, never a copy of it; `external` is a record outside the lab and says so."""
import errno
import fcntl
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from runfile import decision, keys

FORMAT = 1
ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*-[0-9]{4}-[0-9]{2}-[0-9]{2}(?:-[0-9]{1,2})?")   # a slug of the title, the date, and a number only when the id was taken
ID_MAX = 80
CLIENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
SHA = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{7,40}")
REF_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}")
ATTEMPT = re.compile(r"a[1-9][0-9]{0,3}")
KINDS = ("policy", "vision")
DIRECTIONS = ("higher", "lower")
OUTCOMES = ("done", "failed", "stopped")
CONCLUSIONS = ("winner", "none_good_enough", "stopped")
# RFC-0059 section 4.1: each set has one role, said in the words of the question it answers
ROLES = {"select_on": "picks a checkpoint inside one attempt", "choose_on": "ranks the attempts: which is most promising (it proves nothing)",
         "must_hold": "checks that what already works still works", "decide_on": "decides whether the chosen one is better than the baseline"}
REF_TYPES = {"request": "Mission Control request", "job": "trainer job", "training_run": "training run", "model": "model by its sha256", "evaluation": "evaluation",
             "lab_run": "lab run", "external": "record outside the lab"}
LIMITS = {"projects": 500, "events": 1000, "event_bytes": 65536, "file_bytes": 2 << 20, "attempts": 200, "sets": 12, "refs": 50, "launches": 20, "scores": 400, "limits": 20, "rooms": 200, "boxes": 80, "path": 40, "practice": 100,
          "title": 120, "problem": 4000, "text": 2000, "line": 200, "reason": 1000}


PRACTICE_FROM = ("test", "corrected")      # why a thing is on the list: a test's model missed it, or a person said in Mission Control what it is


class ProjectError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def bad(message: str, code: str = "bad_request", status: int = 400) -> ProjectError:
    return ProjectError(status, code, message)


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def goal_sha256(goal: dict) -> str:
    return sha256_hex(canonical(goal))


def slug(title: str) -> str:
    folded = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")[:40].strip("-")
    return s or "project"


# ---- the shapes a body may take: each returns the clean value or raises ProjectError(400) ----
def _str(v, name: str, limit: int, required: bool = True, multiline: bool = False):
    if v is None and not required:
        return None
    if not isinstance(v, str):
        raise bad(f"{name} must be text")
    v = v.strip()
    if not v:
        if required:
            raise bad(f"{name} is required")
        return None
    if len(v) > limit:
        raise bad(f"{name} is at most {limit} characters, not {len(v)}", "too_long")
    try:
        v.encode("utf-8")
    except UnicodeEncodeError:
        raise bad(f"{name} has a character that is not text") from None
    if any(unicodedata.category(c) == "Cc" and not (multiline and c in "\n\t") for c in v):
        raise bad(f"{name} has a control character" + ("" if multiline else " (a new line too: it is one line)"))
    return v


def _int(v, name: str, low: int, high: int):
    if not isinstance(v, int) or isinstance(v, bool) or not low <= v <= high:
        raise bad(f"{name} must be a whole number from {low} to {high}, not {v!r}")
    return v


def _only(body, allowed: set, required: set, what: str) -> dict:
    if not isinstance(body, dict):
        raise bad(f"the body of {what} is a JSON object")
    extra, missing = set(body) - allowed, required - set(body)
    if extra:
        raise bad(f"{what} has no field {sorted(extra)[0]!r} (its fields are {sorted(allowed)})")
    if missing:
        raise bad(f"{what} needs {sorted(missing)[0]!r}")
    return body


def parse_ref(raw, what: str = "a reference") -> dict:
    """`{type, id}`; a model's id is its sha256; `external` is `{type, label, repository, commit, record_id}` and is marked as outside the lab."""
    if not isinstance(raw, dict) or not isinstance(raw.get("type"), str) or raw["type"] not in REF_TYPES:
        raise bad(f"{what} needs a type, one of {list(REF_TYPES)}")
    if raw["type"] == "external":
        _only(raw, {"type", "label", "repository", "commit", "record_id"}, {"type", "label", "repository", "commit", "record_id"}, what)
        commit = _str(raw["commit"], f"{what}: commit", 40)
        if not COMMIT.fullmatch(commit):
            raise bad(f"{what}: commit is 7 to 40 lower-case hex digits")
        return {"type": "external", "label": _str(raw["label"], f"{what}: label", LIMITS["line"]), "repository": _str(raw["repository"], f"{what}: repository", LIMITS["line"]),
                "commit": commit, "record_id": _str(raw["record_id"], f"{what}: record_id", 128)}
    _only(raw, {"type", "id"}, {"type", "id"}, what)
    rid = _str(raw["id"], f"{what}: id", 128)
    if raw["type"] == "model":
        if not SHA.fullmatch(rid):
            raise bad(f"{what}: a model is named by its sha256 (64 lower-case hex digits)")
    elif not REF_ID.fullmatch(rid):
        raise bad(f"{what}: id is 1 to 128 letters, digits and . _ : / @ + -")
    return {"type": raw["type"], "id": rid}


def parse_goal(raw) -> dict:
    g = _only(raw, {"measure", "direction", "limits", "decision_rule"}, {"measure", "direction"}, "the goal")
    limits = g.get("limits", [])
    if not isinstance(limits, list):
        raise bad("the goal's limits are a list of sentences")
    if len(limits) > LIMITS["limits"]:
        raise bad(f"the goal has at most {LIMITS['limits']} limits", "too_many")
    if g["direction"] not in DIRECTIONS:
        raise bad(f"the goal's direction is one of {list(DIRECTIONS)}")
    rule = _only(g.get("decision_rule", {}), {"runs_per_scene", "alpha", "candidates_per_set", "text", "good_enough"}, set(), "the decision rule")
    alpha = rule.get("alpha", 0.05)
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)) or not 0 < alpha <= 0.5:
        raise bad("alpha is a number above 0 and at most 0.5")
    enough = {}                 # only when given: a goal without it keeps the bytes, and so the sha256, it always had
    if rule.get("good_enough") is not None:
        e = _only(rule["good_enough"], {"at_most_fewer", "drives"}, {"at_most_fewer", "drives"}, "good_enough")
        drives = _int(e["drives"], "good_enough: drives", 1, 1_000_000)
        enough = {"good_enough": {"at_most_fewer": _int(e["at_most_fewer"], "good_enough: at_most_fewer", 0, drives), "drives": drives}}
        if g["direction"] != "higher":
            raise bad("good_enough compares passes, so the goal's direction is higher")
    return {"measure": _str(g["measure"], "the goal's measure", LIMITS["line"]), "direction": g["direction"],
            "limits": [_str(x, "a limit", LIMITS["line"]) for x in limits],
            "decision_rule": {"runs_per_scene": _int(rule.get("runs_per_scene", 3), "runs_per_scene", 1, 20), "alpha": alpha,
                              "candidates_per_set": _int(rule.get("candidates_per_set", 1), "candidates_per_set", 1, 10),
                              "text": _str(rule.get("text"), "the decision rule's text", LIMITS["text"], False, True), **enough}}


def parse_sets(raw) -> list:
    if not isinstance(raw, list):
        raise bad("sets are a list of test sets")
    if len(raw) > LIMITS["sets"]:
        raise bad(f"a project has at most {LIMITS['sets']} test sets", "too_many")
    out, names = [], set()
    for s in raw:
        s = _only(s, {"name", "role", "scenes", "note"}, {"name", "role"}, "a test set")
        name = _str(s["name"], "a set's name", 64)
        if name in names:
            raise bad(f"the set {name!r} is listed twice")
        if not isinstance(s["role"], str) or s["role"] not in ROLES:
            raise bad(f"a set's role is one of {list(ROLES)}")
        names.add(name)
        out.append({"name": name, "role": s["role"], "scenes": None if s.get("scenes") is None else _int(s["scenes"], "a set's scenes", 1, 1_000_000),
                    "note": _str(s.get("note"), "a set's note", LIMITS["line"], False)})
    return out


def parse_baseline(raw) -> dict:
    b = _only(raw, {"used", "model_sha256", "commit", "note"}, {"used", "commit"}, "the baseline")
    commit = _str(b["commit"], "the baseline's commit", 40)
    if not COMMIT.fullmatch(commit):
        raise bad("the baseline's commit is the repository commit it was scored at: 7 to 40 lower-case hex digits")
    sha = b.get("model_sha256")
    if sha is not None and not (isinstance(sha, str) and SHA.fullmatch(sha)):
        raise bad("the baseline's model is named by its sha256 (64 lower-case hex digits), or left out for the rules")
    return {"used": _str(b["used"], "what is used today", LIMITS["line"]), "model_sha256": sha, "commit": commit, "note": _str(b.get("note"), "the baseline's note", LIMITS["line"], False)}


def same_commit(a: str, b: str) -> bool:
    return a.startswith(b) or b.startswith(a)


def confirmed(body, what: str) -> None:
    if not isinstance(body, dict) or body.get("confirm") is not True:
        raise ProjectError(428, "confirmation_required", f"{what} needs \"confirm\": true in the body: it is written once and not undone")


# ---- the events: parse a body into an event's own fields ----
def parse_create(body) -> dict:
    b = _only(body, {"title", "problem", "kind", "robot", "environment", "baseline", "goal", "sets"}, {"title", "problem", "kind", "baseline", "goal"}, "a project")
    if b["kind"] not in KINDS:
        raise bad(f"kind is one of {list(KINDS)}")
    robot = _str(b.get("robot"), "robot", 64, b["kind"] == "policy")
    env = _str(b.get("environment"), "environment", 64, b["kind"] == "policy")
    return {"format": FORMAT, "title": _str(b["title"], "title", LIMITS["title"]), "problem": _str(b["problem"], "problem", LIMITS["problem"], True, True), "project_kind": b["kind"],
            "robot": robot, "environment": env, "baseline": parse_baseline(b["baseline"]), "goal": parse_goal(b["goal"]), "sets": parse_sets(b.get("sets", []))}


def parse_edit_goal(body) -> dict:
    b = _only(body, {"problem", "baseline", "goal", "sets"}, set(), "the plan")
    if not b:
        raise bad("name what to change: problem, baseline, goal or sets")
    out = {}
    if "problem" in b:
        out["problem"] = _str(b["problem"], "problem", LIMITS["problem"], True, True)
    if "baseline" in b:
        out["baseline"] = parse_baseline(b["baseline"])
    if "goal" in b:
        out["goal"] = parse_goal(b["goal"])
    if "sets" in b:
        out["sets"] = parse_sets(b["sets"])
    return out


def parse_amend(body) -> dict:
    b = _only(body, {"goal", "sets", "reason", "confirm"}, {"reason"}, "an amendment")
    confirmed(b, "an amendment")
    if "goal" not in b and "sets" not in b:
        raise bad("an amendment changes the goal or the sets")
    out = {"reason": _str(b["reason"], "the reason", LIMITS["reason"], True, True)}
    if "goal" in b:
        out["goal"] = parse_goal(b["goal"])
    if "sets" in b:
        out["sets"] = parse_sets(b["sets"])
    return out


def parse_attempt(body) -> dict:
    b = _only(body, {"label", "parent", "change", "expected"}, {"change", "expected"}, "an attempt")
    parent = b.get("parent")
    if parent is not None and not (isinstance(parent, str) and ATTEMPT.fullmatch(parent)):
        raise bad("parent is an attempt's id (a1, a2, ...), or left out for the baseline")
    return {"label": _str(b.get("label"), "label", 80, False), "parent": parent, "change": _str(b["change"], "the one change", LIMITS["text"], True, True),
            "expected": _str(b["expected"], "what is expected", LIMITS["text"], True, True)}


def parse_target(v, allow_baseline: bool = False):
    if v == "project" or (allow_baseline and v == "baseline") or (isinstance(v, str) and ATTEMPT.fullmatch(v)):
        return v
    raise bad("target is " + ("'project', " if not allow_baseline else "'baseline', ") + "or an attempt's id (a1, a2, ...)")


def parse_attach(body) -> dict:
    b = _only(body, {"target", "ref"}, {"target", "ref"}, "a reference")
    return {"target": parse_target(b["target"]), "ref": parse_ref(b["ref"])}


def parse_outcome(body) -> dict:
    b = _only(body, {"attempt", "state", "reason"}, {"attempt", "state"}, "an outcome")
    if b["state"] not in OUTCOMES:
        raise bad(f"state is one of {list(OUTCOMES)}")
    attempt = parse_target(b["attempt"])
    if attempt == "project":
        raise bad("attempt is an attempt's id (a1, a2, ...)")
    reason = _str(b.get("reason"), "the reason", LIMITS["reason"], b["state"] != "done", True)
    return {"attempt": attempt, "state": b["state"], "reason": reason}


def _number(v, name: str, low: float = -1000.0, high: float = 1000.0) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
        raise bad(f"{name} must be a number from {low:g} to {high:g}")
    return v


def _scene_id(v) -> str:
    if not (isinstance(v, str) and REF_ID.fullmatch(v)):
        raise bad("a scene's id is 1 to 128 letters, digits and . _ : / @ + -")
    return v


ENDED = re.compile(r"[a-z][a-z_]{0,39}")


def parse_drives(raw, sid: str, runs: int, passes: int, contacts: int) -> list:
    """One scene's drives, `[{run, passed, ended, contacts, path?}]`: the run's key in the Observatory, whether it counted, the runner's code for how it ended (`runfile.ending`; one this version does not
    know is kept, and the page shows it as it is) and whether it touched something. `path` is where it really went, `[[x, y], ...]` in metres in the frame of the set's drawing (`record_rooms`), which a run's own may be turned against: whoever sends it brings it there. Thinned before it is sent; a drawing only. They add up to the scene's own counts."""
    if not isinstance(raw, list) or len(raw) != runs:
        raise bad(f"the scene {sid!r} was driven {runs} times: drives lists each of them")
    out = []
    for x in raw:
        x = _only(x, {"run", "passed", "ended", "contacts", "path"}, {"run", "passed", "ended", "contacts"}, "a drive")
        try:
            keys.split_key(x["run"])
        except (ValueError, TypeError, AttributeError):
            raise bad("a drive's run is its key in the Observatory, robot/scene/run") from None
        if not isinstance(x["passed"], bool) or not (isinstance(x["ended"], str) and ENDED.fullmatch(x["ended"])):
            raise bad("a drive's passed is true or false, and its ended a code in lower-case letters and _")
        out.append({"run": x["run"], "passed": x["passed"], "ended": x["ended"], "contacts": _int(x["contacts"], "a drive's contacts", 0, 10_000_000)})
        if x.get("path") is not None:
            if not isinstance(x["path"], list) or not 2 <= len(x["path"]) <= LIMITS["path"] or not all(isinstance(q, list) and len(q) == 2 for q in x["path"]):
                raise bad(f"a drive's path is 2 to {LIMITS['path']} points [x, y] in metres")
            out[-1]["path"] = [[_number(v, "a point of a path") for v in q] for q in x["path"]]
    got = (sum(d["passed"] for d in out), sum(d["contacts"] for d in out))
    if got != (passes, contacts):
        raise bad(f"the drives of {sid!r} add up to {got[0]} passes and {got[1]} contacts, and the scene says {passes} and {contacts}")
    return out


def parse_by_scene(raw, scenes: int, runs: int, passes: int, contacts: int):
    """Each scene's own result, `[{scene, passes, contacts, drives?}]`, or None when only the totals are known. It must add up to the totals beside it: a score never says two things."""
    if raw is None:
        return None
    if not isinstance(raw, list) or len(raw) > LIMITS["rooms"]:
        raise bad(f"by_scene is a list of at most {LIMITS['rooms']} scenes")
    out, seen = [], set()
    for x in raw:
        x = _only(x, {"scene", "passes", "contacts", "drives"}, {"scene", "passes", "contacts"}, "a scene's result")
        sid = _scene_id(x["scene"])
        if sid in seen:
            raise bad(f"the scene {sid!r} is listed twice in by_scene")
        seen.add(sid)
        out.append({"scene": sid, "passes": _int(x["passes"], "a scene's passes", 0, runs), "contacts": _int(x["contacts"], "a scene's contacts", 0, 10_000_000)})
        if "drives" in x:
            out[-1]["drives"] = parse_drives(x["drives"], sid, runs, out[-1]["passes"], out[-1]["contacts"])
    got = (len(out), sum(x["passes"] for x in out), sum(x["contacts"] for x in out))
    if got != (scenes, passes, contacts):
        raise bad(f"by_scene adds up to {got[0]} scenes, {got[1]} passes and {got[2]} contacts, and the score says {scenes}, {passes} and {contacts}")
    listed = [d["run"] for x in out for d in x.get("drives", ())]
    if listed and not all("drives" in x for x in out):
        raise bad("drives are given for every scene or for none")
    if len(set(listed)) != len(listed):
        raise bad("a drive is listed twice in by_scene")
    return out


def parse_rooms(body) -> dict:
    """The shapes of a set's scenes, seen from above, to draw them, and the set's name in plain words: `{set, title?, rooms: [{id, family?, start, goal, boxes: [[name, x, y, half_x, half_y, yaw]]}]}`, metres and radians. A drawing only."""
    b = _only(body, {"set", "title", "rooms"}, {"set", "rooms"}, "the rooms")
    if not isinstance(b["rooms"], list) or not 1 <= len(b["rooms"]) <= LIMITS["rooms"]:
        raise bad(f"rooms is a list of 1 to {LIMITS['rooms']} rooms")
    out, seen = [], set()
    for x in b["rooms"]:
        x = _only(x, {"id", "family", "start", "goal", "boxes"}, {"id", "start", "goal", "boxes"}, "a room")
        sid = _scene_id(x["id"])
        if sid in seen:
            raise bad(f"the room {sid!r} is listed twice")
        seen.add(sid)
        points = {}
        for k in ("start", "goal"):
            if not isinstance(x[k], list) or len(x[k]) != 2:
                raise bad(f"a room's {k} is [x, y] in metres")
            points[k] = [_number(v, f"a room's {k}") for v in x[k]]
        if not isinstance(x["boxes"], list) or len(x["boxes"]) > LIMITS["boxes"]:
            raise bad(f"a room has at most {LIMITS['boxes']} boxes")
        boxes = []
        for q in x["boxes"]:
            if not isinstance(q, list) or len(q) != 6:
                raise bad("a box is [name, x, y, half_x, half_y, yaw]")
            boxes.append([_str(q[0], "a box's name", 64), _number(q[1], "a box's x"), _number(q[2], "a box's y"), _number(q[3], "a box's half_x", 0), _number(q[4], "a box's half_y", 0), _number(q[5], "a box's yaw", -7, 7)])
        out.append({"id": sid, "family": _str(x.get("family"), "a room's family", 64, False), **points, "boxes": boxes})
    title = _str(b.get("title"), "the set's title", 64, False)
    return {"set": _str(b["set"], "set", 64), "rooms": out} | ({"title": title} if title else {})


def parse_scores(body) -> dict:
    b = _only(body, {"target", "set", "passes", "scenes", "runs_per_scene", "contacts", "commit", "source", "by_scene"}, {"target", "set", "passes", "scenes", "runs_per_scene", "contacts", "commit", "source"}, "scores")
    target = parse_target(b["target"], True)
    if target == "project":
        raise bad("target is 'baseline' or an attempt's id (a1, a2, ...)")
    scenes, runs = _int(b["scenes"], "scenes", 1, 1_000_000), _int(b["runs_per_scene"], "runs_per_scene", 1, 100)
    passes = _int(b["passes"], "passes", 0, scenes * runs)
    commit = _str(b["commit"], "commit", 40)
    if not COMMIT.fullmatch(commit):
        raise bad("commit is the repository commit the set was played at: 7 to 40 lower-case hex digits")
    contacts = _int(b["contacts"], "contacts", 0, 10_000_000)
    by_scene = parse_by_scene(b.get("by_scene"), scenes, runs, passes, contacts)
    return {"target": target, "set": _str(b["set"], "set", 64), "passes": passes, "scenes": scenes, "runs_per_scene": runs, "contacts": contacts,
            "commit": commit, "source": parse_ref(b["source"], "the source"), **({} if by_scene is None else {"by_scene": by_scene})}


def parse_conclusion(body, final: bool) -> dict:
    allowed = {"outcome", "winner", "reason", "learned"} | ({"confirm"} if final else set())
    b = _only(body, allowed, {"outcome", "reason", "learned"}, "a conclusion")
    if final:
        confirmed(b, "concluding")
    if b["outcome"] not in CONCLUSIONS:
        raise bad(f"outcome is one of {list(CONCLUSIONS)}")
    winner = b.get("winner")
    if winner is not None and not (b["outcome"] == "winner" and isinstance(winner, str) and ATTEMPT.fullmatch(winner)):
        raise bad("winner is an attempt's id, and only for the outcome 'winner'")
    if final and b["outcome"] == "winner" and winner is None:
        raise bad("the outcome 'winner' names the attempt that won (winner: a1, a2, ...)")
    return {"outcome": b["outcome"], "winner": winner, "reason": _str(b["reason"], "the reason", LIMITS["reason"], True, True),
            "learned": _str(b["learned"], "what was learned", LIMITS["text"], True, True)}


def parse_launch(body) -> dict:
    """The event of a job that Mission Control has: which request it is, by the page's word, and the job's own id, trainer and goal, which api.Workshop worked out from the job itself."""
    b = _only(body, {"attempt", "request_id", "job_id", "trainer", "trainer_kind", "goal_sha256", "changed", "confirm"}, {"attempt", "request_id", "job_id", "trainer", "trainer_kind", "goal_sha256"}, "a launch")
    confirmed(b, "launching")
    attempt = parse_target(b["attempt"])
    if attempt == "project":
        raise bad("attempt is an attempt's id (a1, a2, ...)")
    for k in ("job_id", "goal_sha256"):
        if not (isinstance(b[k], str) and SHA.fullmatch(b[k])):
            raise bad(f"{k} is a sha256 (64 lower-case hex digits)")
    changed = b.get("changed")
    return {"attempt": attempt, "request_id": _int(b["request_id"], "request_id", 1, 2 ** 53), "job_id": b["job_id"], "trainer": _str(b["trainer"], "trainer", LIMITS["line"]),
            "trainer_kind": _str(b["trainer_kind"], "trainer_kind", 40), "goal_sha256": b["goal_sha256"], "changed": None if changed is None else [_str(x, "a change", 64) for x in changed]}


PARSERS = {"launch": parse_launch, "add_attempt": parse_attempt, "attach_ref": parse_attach, "record_outcome": parse_outcome, "record_scores": parse_scores, "record_rooms": parse_rooms, "edit_goal": parse_edit_goal, "amend_goal": parse_amend,
           "draft_conclusion": lambda b: parse_conclusion(b, False), "conclude": lambda b: parse_conclusion(b, True)}


def parse_lock(body) -> dict:
    _only(body, {"confirm"}, set(), "the lock")
    confirmed(body, "locking the goal")
    return {}


PARSERS["lock_goal"] = parse_lock


def parse_practice(body) -> dict:
    """What a person chose for a vision model to practise, the whole list each time: names of things, never a test's pictures. A model trained on the pictures it is tested with passes that test and shows nothing."""
    raw = _only(body, {"things"}, {"things"}, "the practice list")["things"]
    if not isinstance(raw, list) or len(raw) > LIMITS["practice"]:
        raise bad(f"things is a list of at most {LIMITS['practice']}")
    out = []
    for t in raw:
        t = _only(t, {"name", "from", "taken_for", "object"}, {"name", "from"}, "a thing to practise")
        if t["from"] not in PRACTICE_FROM:
            raise bad(f"from is one of {list(PRACTICE_FROM)}")
        if t["from"] == "test" and (t.get("object") is not None or t.get("taken_for") is not None):
            raise bad("a thing the test missed has no object and no word it was taken for")
        out.append({"name": _str(t["name"], "name", 80), "from": t["from"], "taken_for": _str(t.get("taken_for"), "taken_for", 80, False), "object": _str(t.get("object"), "object", 200, t["from"] == "corrected")})
    if len({(t["from"], t["object"] or t["name"]) for t in out}) != len(out):
        raise bad("a thing is in the list twice")
    return {"things": out}


PARSERS["practice"] = parse_practice


# ---- the fold ----
def new_project() -> dict:
    return {"id": None, "format": None, "title": None, "problem": None, "kind": None, "robot": None, "environment": None, "created_at": None, "created_by": None, "baseline": None,
            "baseline_scores": [], "rooms": {}, "titles": {}, "baseline_refs": [], "refs": [], "goal": None, "sets": [], "lock": None, "amendments": [], "edits": 0, "attempts": [], "draft": None, "conclusion": None, "practice": None,
            "status": "open", "updated_at": None, "events": 0}


def _attempt(p: dict, aid: str) -> dict:
    for a in p["attempts"]:
        if a["id"] == aid:
            return a
    raise ProjectError(404, "no_such_attempt", f"this project has no attempt {aid!r} (it has {[a['id'] for a in p['attempts']] or 'none'})")


def launchable(p: dict, aid: str) -> dict:
    """The attempt, when a job can still be launched for it."""
    if p["conclusion"] is not None:
        raise ProjectError(409, "concluded", "this project is concluded and takes no more writes")
    a = _attempt(p, aid)
    if a["outcome"]["state"] != "planned":
        raise ProjectError(409, "attempt_ended", f"attempt {aid} is recorded as {a['outcome']['state']}: make a new attempt, so that its result stays its own")
    if len(a["launches"]) >= LIMITS["launches"]:
        raise ProjectError(409, "limit", f"an attempt holds at most {LIMITS['launches']} launches")
    return a


def _check_sets_in_use(p: dict, sets: list) -> None:
    kept = {s["name"] for s in sets}
    used = {sc["set"] for a in p["attempts"] for sc in a["scores"]} | {sc["set"] for sc in p["baseline_scores"]}
    if used - kept:
        raise ProjectError(409, "set_in_use", f"the set {sorted(used - kept)[0]!r} has scores kept against it: it stays")


def apply(p: dict, ev: dict) -> None:
    """Add one event to the project, or raise ProjectError for the rule it breaks. The writer calls it before it appends, a read calls it for every line: one set of rules."""
    kind, first = ev["kind"], p["events"] == 0
    if first != (kind == "create"):
        raise ProjectError(409, "bad_history", "the first event is create, and no other is" if first else "a second create")
    if p["conclusion"] is not None:
        raise ProjectError(409, "concluded", "this project is concluded and takes no more writes")
    by, at = ev["client"], ev["time"]
    if kind == "create":
        if ev["format"] != FORMAT:
            raise ProjectError(409, "unknown_format", f"this project's format is {ev['format']!r}; this Workshop reads {FORMAT}")
        p.update(format=ev["format"], title=ev["title"], problem=ev["problem"], kind=ev["project_kind"], robot=ev["robot"], environment=ev["environment"], baseline=ev["baseline"],
                 goal=ev["goal"], sets=ev["sets"], created_at=at, created_by=by)
    elif kind == "edit_goal":
        if p["lock"]:
            raise ProjectError(409, "goal_locked", "the goal is locked: change it with an amendment (amend), which keeps the old text")
        if "sets" in ev:
            _check_sets_in_use(p, ev["sets"])
        for k in ("problem", "baseline", "goal", "sets"):
            if k in ev:
                p[k] = ev[k]
        p["edits"] += 1
    elif kind == "lock_goal":
        if p["lock"]:
            raise ProjectError(409, "goal_locked", "the goal is already locked")
        if ev["goal_sha256"] != goal_sha256(p["goal"]):
            raise ProjectError(409, "bad_history", "the lock's hash is not the goal's")
        p["lock"] = {"at": at, "by": by, "goal_sha256": ev["goal_sha256"]}
    elif kind == "launch":
        a = launchable(p, ev["attempt"])
        if ev["goal_sha256"] != goal_sha256(p["goal"]):
            raise ProjectError(409, "goal_changed", "the goal was changed after this job was checked: check it again, so that the request names the goal in force")
        if any(x["job_id"] == ev["job_id"] for other in p["attempts"] for x in other["launches"]):
            raise ProjectError(409, "already_launched", "this exact job was launched from this project already: a new try is another number in `attempt`")
        if not p["lock"]:      # RFC-0059 section 2: the goal locks at the first launch
            p["lock"] = {"at": at, "by": by, "goal_sha256": ev["goal_sha256"], "launch": a["id"]}
        a["launches"].append({k: ev[k] for k in ("request_id", "job_id", "trainer", "trainer_kind", "goal_sha256", "changed")} | {"at": at, "by": by})
    elif kind == "amend_goal":
        if not p["lock"]:
            raise ProjectError(409, "goal_not_locked", "the goal is not locked yet: edit it, an amendment is for a locked goal")
        if "sets" in ev:
            _check_sets_in_use(p, ev["sets"])
        change = {"at": at, "by": by, "reason": ev["reason"]}
        for k in ("goal", "sets"):
            if k in ev:
                change[k] = {"old": p[k], "new": ev[k]}
                p[k] = ev[k]
        change["goal_sha256"] = goal_sha256(p["goal"])
        p["amendments"].append(change)
    elif kind == "add_attempt":
        if len(p["attempts"]) >= LIMITS["attempts"]:
            raise ProjectError(409, "limit", f"a project holds at most {LIMITS['attempts']} attempts")
        if ev["id"] != f"a{len(p['attempts']) + 1}":
            raise ProjectError(409, "bad_history", "an attempt's id is not the next one")
        if ev["parent"] is not None:
            _attempt(p, ev["parent"])
        p["attempts"].append({"id": ev["id"], "label": ev["label"] or ev["id"], "parent": ev["parent"], "change": ev["change"], "expected": ev["expected"], "created_at": at, "created_by": by,
                              "outcome": {"state": "planned", "reason": None, "at": None, "by": None}, "refs": [], "launches": [], "scores": []})
    elif kind == "attach_ref":
        holder = p if ev["target"] == "project" else _attempt(p, ev["target"])
        if len(holder["refs"]) >= LIMITS["refs"]:
            raise ProjectError(409, "limit", f"a project or an attempt holds at most {LIMITS['refs']} references")
        holder["refs"].append({**ev["ref"], "at": at, "by": by})
    elif kind == "record_outcome":
        _attempt(p, ev["attempt"])["outcome"] = {"state": ev["state"], "reason": ev["reason"], "at": at, "by": by}
    elif kind == "record_scores":
        if ev["set"] not in {s["name"] for s in p["sets"]}:
            raise ProjectError(422, "no_such_set", f"this project has no test set {ev['set']!r} (it has {[s['name'] for s in p['sets']] or 'none'})")
        held = p["baseline_scores"] if ev["target"] == "baseline" else _attempt(p, ev["target"])["scores"]
        if any("drives" in x for x in ev.get("by_scene") or ()):
            told = next((s for s in held if _same_but_drives(s, ev)), None)
            if told:        # the drives behind a score already here: the same score told in full, not a second reading of the set
                told["by_scene"] = ev["by_scene"]
                p["events"], p["updated_at"] = p["events"] + 1, at
                return
        if sum(len(a["scores"]) for a in p["attempts"]) + len(p["baseline_scores"]) >= LIMITS["scores"]:
            raise ProjectError(409, "limit", f"a project holds at most {LIMITS['scores']} scores")
        held.append({k: ev[k] for k in ("set", "passes", "scenes", "runs_per_scene", "contacts", "commit", "source")} | {"by_scene": ev.get("by_scene"), "at": at, "by": by})
    elif kind == "record_rooms":
        if ev["set"] not in {s["name"] for s in p["sets"]}:
            raise ProjectError(422, "no_such_set", f"this project has no test set {ev['set']!r} (it has {[s['name'] for s in p['sets']] or 'none'})")
        p["rooms"][ev["set"]] = ev["rooms"]
        if ev.get("title"):
            p["titles"][ev["set"]] = ev["title"]        # beside the sets: an edit of the plan replaces those
    elif kind == "practice":
        if p["kind"] != "vision":
            raise ProjectError(409, "not_vision", "things to practise are a vision project's: a robot policy practises in rooms")
        p["practice"] = {"things": ev["things"], "at": at, "by": by}
    elif kind == "draft_conclusion":
        _check_winner(p, ev, False)
        p["draft"] = {k: ev[k] for k in ("outcome", "winner", "reason", "learned")} | {"at": at, "by": by}
    elif kind == "conclude":
        _check_winner(p, ev, True)
        p["conclusion"] = {k: ev[k] for k in ("outcome", "winner", "reason", "learned")} | {"at": at, "by": by}
        p["status"] = "concluded"
    else:
        raise ProjectError(409, "bad_history", f"an event of kind {kind!r}")
    p["events"] += 1
    p["updated_at"] = at


def _same_but_drives(score: dict, ev: dict) -> bool:
    """Whether the event says a score already held again, and only adds the drives it was held without."""
    if not score["by_scene"] or any("drives" in x for x in score["by_scene"]):
        return False
    counts = lambda rows: sorted((x["scene"], x["passes"], x["contacts"]) for x in rows)      # noqa: E731
    return (all(score[k] == ev[k] for k in ("set", "passes", "scenes", "runs_per_scene", "contacts", "source")) and same_commit(score["commit"], ev["commit"])
            and counts(score["by_scene"]) == counts(ev["by_scene"]))


def _check_winner(p: dict, ev: dict, final: bool) -> None:
    if ev["winner"] is not None:
        a = _attempt(p, ev["winner"])
        if final and a["outcome"]["state"] != "done":
            raise ProjectError(409, "winner_did_not_finish", f"attempt {a['id']} is recorded as {a['outcome']['state']}: only one recorded as done can be the winner")


def present(p: dict, pid: str, chain: dict) -> dict:
    """The project as the API gives it: the fold with its id, each score's comparability with the baseline's commit, each set's role in words, and the chain's state."""
    out = {**p, "id": pid, "chain": chain, "ref_types": REF_TYPES}
    if p["baseline"]:
        base = p["baseline"]["commit"]
        for sc in [*p["baseline_scores"], *(s for a in p["attempts"] for s in a["scores"])]:
            sc["comparable"] = same_commit(sc["commit"], base)
        out["sets"] = [{**s, "title": p["titles"].get(s["name"]), "role_text": ROLES[s["role"]]} for s in p["sets"]]
        out["decisions"] = decisions(p)
        out["goal_sha256"] = goal_sha256(p["goal"])
        out["goal_state"] = ("amended" if p["amendments"] else "locked") if p["lock"] else "open"
    return out


def decisions(p: dict) -> list:
    """Section 4.2's rule on each `decide_on` set (runfile.decision, the comparison's own): every attempt scored there against what is used today, in the order they were read, the first
    `candidates_per_set` of them. {set, attempt, verdict: better | worse | not_shown | None, words, p, level, up, down, level_scenes}. A goal with `decision_rule.good_enough` asks section
    4.2a's question instead: the verdict is good_enough | not_good_enough | None, with `fewer`, `at_most_fewer` and `broken` (the limits not kept, in words). Each side's first score on the set counts: a set is
    spent once read. The counts do not say whether every run was judged and at full speed, so the words do. Whoever reads this, the operator concludes."""
    out = []
    if not p["goal"]:
        return out
    rule = p["goal"]["decision_rule"]
    for s in (s for s in p["sets"] if s["role"] == "decide_on"):
        first = lambda scores: next((sc for sc in scores if sc["set"] == s["name"]), None)      # noqa: E731
        base = first(p["baseline_scores"])
        read = sorted(((sc["at"], i, a, sc) for i, a in enumerate(p["attempts"]) if (sc := first(a["scores"]))), key=lambda x: x[:2])
        for n, (_, _, a, sc) in enumerate(read, 1):
            row = {"set": s["name"], "attempt": a["id"], "verdict": None, "words": None, "p": None, "level": None, "up": None, "down": None, "level_scenes": None}
            why = _no_decision(p, rule, base, sc, n)
            if why:
                out.append({**row, "words": f"No verdict: {why}."})
                continue
            if rule.get("good_enough"):
                out.append({**row, **_good_enough(p, rule["good_enough"], a, base, sc)})
                continue
            was = {x["scene"]: x["passes"] for x in base["by_scene"]}
            j = decision.judge([x["passes"] - was[x["scene"]] for x in sc["by_scene"]], rule["candidates_per_set"], rule["alpha"])
            what = {"better": "Better than what is used today", "worse": "Worse than what is used today", "not_shown": "No difference is shown, which is not the same as equal"}[j["verdict"]]
            of = sc["scenes"] * sc["runs_per_scene"]
            out.append({**row, **j, "words": f"{what}: {sc['passes']} of {of} against {base['passes']}; it did better in {j['up']} of {sc['scenes']} scenes, worse in {j['down']}. "
                        "These counts do not say whether every run was judged and played at full speed; the evaluation does."})
    return out


def _falls(score: dict) -> int | None:
    """How many of a score's drives ended in a fall; None when it does not list its drives."""
    rows = score["by_scene"] or []
    return sum(d["ended"] == "fall" for x in rows for d in x["drives"]) if rows and all("drives" in x for x in rows) else None


def _held(scores: list, name: str, commit: str) -> dict | None:
    """A side's score on a `must_hold` set beside a deciding score: its first one at the deciding drives' own commit, since such a set is played again on a later version; with none there, its first."""
    on = [x for x in scores if x["set"] == name]
    return next((x for x in on if same_commit(x["commit"], commit)), on[0] if on else None)


def _good_enough(p: dict, rule: dict, a: dict, base: dict, sc: dict) -> dict:
    """Section 4.2a for one attempt: at most `at_most_fewer` passes fewer than what is used today, and every limit the counts can show is kept: no more touches than today's on this set, and on each
    `must_hold` set no pass lost and no touch. A limit that cannot be read yet leaves no verdict. The goal's limits in words are the operator's to read."""
    out = {"fewer": None, "at_most_fewer": rule["at_most_fewer"], "broken": []}
    of = sc["scenes"] * sc["runs_per_scene"]
    if of < rule["drives"]:
        return {**out, "words": f"No verdict: {rule['drives']} drives a side were agreed and {of} were played."}
    broken = []
    if sc["contacts"] > base["contacts"]:
        broken.append(f"it touched something {sc['contacts']} times, today's {base['contacts']}")
    fell, fell_today = _falls(sc), _falls(base)
    if fell is not None and fell_today is not None and fell > fell_today:
        broken.append(f"it fell {fell} times, today's {fell_today}")
    for h in (s["name"] for s in p["sets"] if s["role"] == "must_hold"):
        was, now = (_held(scores, h, sc["commit"]) for scores in (p["baseline_scores"], a["scores"]))
        if was is None or now is None:
            return {**out, "words": f"No verdict: {h}, where what works must still work, is not scored for {'what is used today' if was is None else 'this attempt'}."}
        if not same_commit(was["commit"], now["commit"]) or (was["scenes"], was["runs_per_scene"]) != (now["scenes"], now["runs_per_scene"]) or \
                {x["scene"] for x in was["by_scene"] or ()} != {x["scene"] for x in now["by_scene"] or ()}:
            return {**out, "words": f"No verdict: the two were not played alike on {h}, where what works must still work."}
        if now["passes"] < was["passes"]:
            broken.append(f"on {h}, which must keep working, it passed {now['passes']} against {was['passes']}")
        if now["contacts"]:
            broken.append(f"on {h}, which must keep working, it touched something {now['contacts']} times")
        if _falls(now):
            broken.append(f"on {h}, which must keep working, it fell {_falls(now)} times")
    unsaid = " Falls are not counted here: a score does not list its drives." if fell is None or fell_today is None else ""
    j = decision.good_enough(base["passes"], sc["passes"], rule["at_most_fewer"])
    fewer = f"{j['fewer']} fewer" if j["fewer"] > 0 else "as many" if not j["fewer"] else f"{-j['fewer']} more"
    ok = j["verdict"] == "good_enough" and not broken
    words = f"{'Good enough' if ok else 'Not good enough'}: {sc['passes']} of {of} against {base['passes']}, {fewer}; at most {rule['at_most_fewer']} fewer was agreed."
    if broken:
        words += f" A limit was not kept: {'; '.join(broken)}. With counts this small that is no proof that it is less safe."
    return {**out, "fewer": j["fewer"], "broken": broken, "verdict": "good_enough" if ok else "not_good_enough",
            "words": words + unsaid + " These counts do not say whether every run was judged and played at full speed; the evaluation does."}


def _no_decision(p: dict, rule: dict, base: dict | None, sc: dict, n: int) -> str | None:
    if p["goal"]["direction"] != "higher":
        return "the goal is a measure to lower, and the rule here compares passes"
    if not p["lock"] or sc["at"] < p["lock"]["at"]:
        return "the goal was not locked before the set was read"
    if any(am["at"] > sc["at"] for am in p["amendments"]):
        return "the goal was changed after the set was read"
    if n > rule["candidates_per_set"]:
        return f"the set was kept for {rule['candidates_per_set']} and this is number {n} to read it, so it needs a new set"
    if base is None:
        return "what is used today has no score on this set"
    if not same_commit(sc["commit"], base["commit"]):
        return "the two were played at different commits"
    if sc["runs_per_scene"] != base["runs_per_scene"] or sc["runs_per_scene"] != rule["runs_per_scene"]:
        return f"each scene must be played {rule['runs_per_scene']} times by both"
    if not sc["by_scene"] or not base["by_scene"]:
        return "a score has no result for each scene"
    if {x["scene"] for x in sc["by_scene"]} != {x["scene"] for x in base["by_scene"]}:
        return "the two did not play the same scenes"
    return None


def summary(p: dict, pid: str, chain: dict) -> dict:
    return {"id": pid, "title": p["title"], "kind": p["kind"], "robot": p["robot"], "environment": p["environment"], "status": p["status"], "created_at": p["created_at"],
            "updated_at": p["updated_at"], "goal_measure": p["goal"]["measure"] if p["goal"] else None, "attempts": len(p["attempts"]), "locked": bool(p["lock"]), "amended": len(p["amendments"]),
            "outcome": p["conclusion"]["outcome"] if p["conclusion"] else None, "chain": chain}


def replay(raw: bytes) -> tuple[dict, str | None, dict]:
    """(project, hash of the last good line, chain): the lines of `raw` folded in order. A torn last line is left out and said in `chain.torn_tail`; the first line that breaks the chain
    or a rule stops the fold, and `chain` says where and why (the project is what came before it)."""
    chain = {"ok": True, "events": 0, "torn_tail": 0, "head": None, "error": None}
    p, head = new_project(), None
    lines = raw.split(b"\n")
    tail = lines.pop()   # what follows the last newline: nothing when the file ends well, else a write that never finished
    chain["torn_tail"] = len(tail)
    for i, line in enumerate(lines, 1):
        try:
            ev = json.loads(line)
            if not isinstance(ev, dict) or ev.get("n") != i:
                raise ValueError(f"its number is {ev.get('n') if isinstance(ev, dict) else None!r}, not {i}")
            if ev.get("prev") != head:
                raise ValueError("its `prev` is not the sha256 of the line before: the history was changed or cut")
            if not all(isinstance(ev.get(k), str) for k in ("time", "client", "kind")):
                raise ValueError("it has no time, client and kind")
            apply(p, ev)
        except (ValueError, KeyError, TypeError, AttributeError, ProjectError) as e:
            chain.update(ok=False, error={"event": i, "message": e.message if isinstance(e, ProjectError) else str(e)})
            break
        head = sha256_hex(line)
        chain["events"], chain["head"] = i, head
    return p, head, chain


class ProjectStore:
    def __init__(self, root: Path, clock=None):
        self.root = Path(root)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._create_lock = threading.Lock()

    # ---- paths ----
    def _dir(self, pid) -> Path:
        if not (isinstance(pid, str) and len(pid) <= ID_MAX and ID.fullmatch(pid)):
            raise ProjectError(404, "not_found", "no such project")   # a name that is not an id names nothing, and never reaches the disk
        d = self.root / pid
        if os.path.realpath(d) != os.path.join(os.path.realpath(self.root), pid):
            raise ProjectError(404, "not_found", "no such project")
        return d

    def _raw(self, pid: str) -> bytes:
        try:
            return (self._dir(pid) / "events.jsonl").read_bytes()
        except FileNotFoundError:
            raise ProjectError(404, "not_found", f"no project {pid!r}") from None

    # ---- reads ----
    def read(self, pid: str) -> dict:
        raw = self._raw(pid)
        p, _, chain = replay(raw)
        if p["events"] == 0:
            return {"id": pid, "title": None, "chain": chain, "events": 0, "status": "broken" if not chain["ok"] else "empty"}
        return present(p, pid, chain)

    def list(self) -> dict:
        out, problems = [], []
        for d in sorted(self.root.iterdir()) if self.root.is_dir() else []:
            if not (d.is_dir() and not d.is_symlink() and ID.fullmatch(d.name)):
                continue
            try:
                p, _, chain = replay((d / "events.jsonl").read_bytes())
            except OSError as e:
                problems.append({"id": d.name, "reason": f"its events cannot be read: {e.strerror or e}"})
                continue
            if p["events"] == 0:
                problems.append({"id": d.name, "reason": chain["error"]["message"] if chain["error"] else "it has no events yet"})
                continue
            out.append(summary(p, d.name, chain))
        out.sort(key=lambda s: s["updated_at"] or "", reverse=True)
        return {"projects": out, "problems": problems, "limits": LIMITS, "roles": ROLES, "ref_types": REF_TYPES}

    # ---- writes ----
    def _client(self, client) -> str:
        if not (isinstance(client, str) and CLIENT.fullmatch(client)):
            raise ProjectError(400, "client_required", "a project write says who it is from in the header X-Client (1 to 40 letters, digits and . _ -; the page sends `operator`)")
        return client

    def _stamp(self) -> str:
        return self.clock().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _event(self, p: dict, head, kind: str, client: str, fields: dict) -> bytes:
        ev = {"n": p["events"] + 1, "prev": head, "time": self._stamp(), "client": client, "kind": kind, **fields}
        apply(p, ev)
        line = canonical(ev)
        if len(line) > LIMITS["event_bytes"]:
            raise ProjectError(413, "too_large", f"an event is at most {LIMITS['event_bytes']} bytes")
        return line

    @staticmethod
    def _append(fd: int, line: bytes) -> None:
        os.write(fd, line + b"\n")
        os.fsync(fd)

    def create(self, body, client) -> dict:
        client = self._client(client)
        fields = parse_create(body)
        day = self.clock().astimezone(timezone.utc).date().isoformat()
        line = self._event(new_project(), None, "create", client, fields)
        with self._create_lock:
            self.root.mkdir(parents=True, exist_ok=True)
            if sum(1 for d in self.root.iterdir() if d.is_dir() and ID.fullmatch(d.name)) >= LIMITS["projects"]:
                raise ProjectError(409, "limit", f"a Workshop holds at most {LIMITS['projects']} projects")
            base = f"{slug(fields['title'])}-{day}"
            # made whole under a name that is no project's id, then renamed: a crash leaves no half-made project, and a rename onto one that exists fails, so an id is taken once across processes
            new = Path(tempfile.mkdtemp(prefix=".new-", dir=self.root))
            try:
                new.chmod(0o755)
                fd = os.open(new / "events.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
                try:
                    self._append(fd, line)
                finally:
                    os.close(fd)
                _sync_dir(new)
                for n in range(1, 100):
                    pid = base if n == 1 else f"{base}-{n}"
                    try:
                        os.rename(new, self.root / pid)
                        break
                    except OSError as e:
                        if e.errno not in (errno.EEXIST, errno.ENOTEMPTY, errno.ENOTDIR):
                            raise
                else:
                    raise ProjectError(409, "limit", "this title has been used 99 times today")
            except BaseException:
                shutil.rmtree(new, ignore_errors=True)
                raise
            _sync_dir(self.root)
        return self.read(pid)

    def _locked(self, d: Path):
        return _FileLock(d / ".lock")

    def write(self, pid: str, kind: str, body, client) -> dict:
        if kind not in PARSERS:
            raise ProjectError(404, "not_found", f"no such write {kind!r}")
        client = self._client(client)
        d = self._dir(pid)
        if not (d / "events.jsonl").is_file():
            raise ProjectError(404, "not_found", f"no project {pid!r}")
        fields = PARSERS[kind](body)
        with self._locked(d):
            path = d / "events.jsonl"
            raw = path.read_bytes()
            p, head, chain = replay(raw)
            if not chain["ok"]:
                raise ProjectError(409, "chain_broken", f"this project's history is broken at event {chain['error']['event']}: {chain['error']['message']}. Nothing more is written to it; it is not repaired here")
            if len(raw) >= LIMITS["file_bytes"] or p["events"] >= LIMITS["events"]:
                raise ProjectError(409, "limit", f"a project's history holds at most {LIMITS['events']} events and {LIMITS['file_bytes']} bytes")
            if kind == "add_attempt":
                fields = {"id": f"a{len(p['attempts']) + 1}", **fields}
            elif kind == "lock_goal":
                fields = {"goal_sha256": goal_sha256(p["goal"])}
            line = self._event(p, head, kind, client, fields)
            fd = os.open(path, os.O_WRONLY | os.O_APPEND)
            try:
                if chain["torn_tail"]:   # a write that was never answered: its bytes are cut off, so the new line starts on its own
                    os.ftruncate(fd, len(raw) - chain["torn_tail"])
                self._append(fd, line)
            finally:
                os.close(fd)
        return self.read(pid)


def _sync_dir(d: Path) -> None:
    fd = os.open(d, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class _FileLock:
    """An exclusive `flock` on a file of its own: two threads (each opens its own descriptor) and two processes wait for each other."""
    def __init__(self, path: Path):
        self.path = path

    def __enter__(self):
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        fcntl.flock(self.fd, fcntl.LOCK_EX)

    def __exit__(self, *exc):
        os.close(self.fd)   # closing drops the lock
