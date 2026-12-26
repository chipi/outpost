"""The camera AI's score of a run, read for a person (the slow loop, RFC-0053): `GET .../perception`.

The referee's `perception_check` (libs/runner `perceptioncheck`) is written into the run's `runner.json`; the Observatory reads it from the run's own folder, `<run>/runner.json`, beside `run.mcap`.
It computes nothing: it names the numbers the check gave and says in words who answered. The check sets no threshold (RFC-0053 Q43), so there is no pass or fail here, and none is made up.

`state`: `scored` (the check judged the answers: `score` has the numbers), `no_score` (the check ran and judged nothing: `reason` is its own), `off` (the run's record says the camera AI was
off, with the reason), `none` (nothing about a camera AI in this run: an older run, or a robot with none; `expected` says whether the run's profile has a perception sensor, so a page can
tell the two apart), `damaged` (a record that cannot be read: `reason` says which)."""

import json
from pathlib import Path

from observatory import anomalies

RUNNER = "runner.json"
MAX_BYTES = 8 << 20             # a runner.json with a long per_answer list is tens of KB; more than this is not one

NO_THRESHOLD = "the check sets no threshold: these numbers are read, not judged"

# who answered, in words (the lab's label contract, 2026-12-26): `stand-in` is the free stand-in, `live` a call that went out, `replay` recorded answers. A `live` record made before the
# stand-in label existed cannot be told from a stand-in's: from that change on every placed answer in `per_answer` has `truth_pose_by`, and that is the only proof of the newer record.
BY = {"stand-in": "stand-in, no AI model used", "replay": "replayed answers, no AI model called"}
LIVE_NEWER = "real AI model"
LIVE_OLDER = "a model call was made (a record from before the stand-in label: it cannot say whether a real AI model or a stand-in answered)"
NOT_STATED = "not stated"

WHY_NO_SCORE = {"none": "the perception process recorded nothing for this goal", "unreadable": "the perception recording could not be read", "no_objects": "the scene names no objects to judge against",
                "error": "the check failed"}


def answered_by(check: dict) -> dict:
    """`{label, words}` of who answered, from the check's own `remote`."""
    label = check.get("remote") if isinstance(check, dict) else None
    if not isinstance(label, str) or not label:
        return {"label": None, "words": NOT_STATED}
    if label == "live":
        placed = [a for a in check.get("per_answer") or [] if isinstance(a, dict) and a.get("placed")]
        newer = bool(placed) and all("truth_pose_by" in a for a in placed)
        return {"label": label, "words": LIVE_NEWER if newer else LIVE_OLDER}
    return {"label": label, "words": BY.get(label, f"labelled {label!r}")}


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _score(check: dict):
    """The numbers of a `checked` check, or None when one it must have is not a number (a damaged record, never a guess)."""
    try:
        results = check["results"] if isinstance(check.get("results"), dict) else {}
        err = check.get("match_error_m")
        out = {"asks": check["answers"], "answers": results.get("answer", 0), "found": check["detections"], "matched": check["matched"], "wrong": check["false_detections"],
               "missed": check.get("missed"), "placed": check["answers_placed"], "scene_objects": check["scene_objects"],
               "median_error_m": err["median"] if isinstance(err, dict) else None, "largest_error_m": err["max"] if isinstance(err, dict) else None}
    except (KeyError, TypeError):
        return None
    required = ("asks", "answers", "found", "matched", "wrong", "placed", "scene_objects")
    optional = ("missed", "median_error_m", "largest_error_m")
    if any(not _num(out[k]) for k in required) or any(out[k] is not None and not _num(out[k]) for k in optional):
        return None
    return out


def _line(score: dict, by: dict) -> str:
    err = (f"median error {score['median_error_m']:.2f} m, largest {score['largest_error_m']:.2f} m" if score["median_error_m"] is not None and score["largest_error_m"] is not None
           else "no error to give (nothing matched)")
    missed = "missed not known" if score["missed"] is None else f"missed {score['missed']}"
    return f"{score['asks']} asks, {score['answers']} answered; found {score['found']}, matched {score['matched']}, wrong {score['wrong']}, {missed}; {err}. Answered by: {by['words']}."


def _expected(run: dict, robots_root: Path) -> bool:
    """Whether the profile the run was judged by has a perception sensor."""
    try:
        sensors = (anomalies.judged_profile(run, robots_root).get("profile") or {}).get("sensors") or {}
        return any(isinstance(s, dict) and s.get("kind", i) == "perception" for i, s in sensors.items())
    except (OSError, ValueError, AttributeError, TypeError, KeyError):
        return False


def _answer(state: str, reason, score=None, by=None, line=None, note=NO_THRESHOLD, **more) -> dict:
    return {"available": state != "none", "state": state, "reason": reason, "score": score, "answered_by": by, "line": line, "note": note, **more}


def reading(run: dict, run_dir: Path, robots_root: Path) -> dict:
    """The route's answer for a run (`run`: its record, as the catalog has it)."""
    path = Path(run_dir) / RUNNER
    doc = None
    if path.is_file():
        try:
            if path.stat().st_size > MAX_BYTES:
                raise ValueError("it is too large to be a runner.json")
            doc = json.loads(path.read_text())
            if not isinstance(doc, dict):
                raise ValueError("it is not a JSON object")
        except (OSError, ValueError) as exc:
            return _answer("damaged", f"{RUNNER} cannot be read: {exc}")
    doc = doc or {}
    check = doc.get("perception_check")
    if check is None:
        off = next((o for o in (doc.get("perception"), run.get("perception")) if isinstance(o, dict) and o.get("state") == "off"), None)
        if off:
            why = off.get("reason") or "no reason given"
            return _answer("off", why, line=f"Camera AI was off for this run: {why}")
        expected = _expected(run, robots_root)
        why = (f"this run has no camera AI score: its robot's profile has a perception sensor, so it ran before the score was kept, or {RUNNER} was not put beside the run"
               if expected else "this run has no camera AI record")
        return _answer("none", why, expected=expected)
    if not isinstance(check, dict) or not isinstance(check.get("state"), str):
        return _answer("damaged", "the run's perception_check is not a record with a state")
    by = answered_by(check)
    if check["state"] == "checked":
        score = _score(check)
        if score is None:
            return _answer("damaged", "the run's perception_check says checked but its numbers are missing or not numbers", by=by)
        return _answer("scored", None, score, by, _line(score, by), check.get("note") or NO_THRESHOLD)
    why = check.get("why") if isinstance(check.get("why"), str) and check["why"] else WHY_NO_SCORE.get(check["state"], f"the check's state is {check['state']!r}")
    return _answer("no_score", why, by=by, line=f"No score: {why}", note=check.get("note") or NO_THRESHOLD)
