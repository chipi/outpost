"""The run debrief (RFC-0050): a finished run told in sentences, each from a rule, with the records it was computed from.

A rule reads a `Run` (anomalies.Run, as the detectors do) and returns at most one claim (RFC-0050 section 3.2): its id and version, a
verdict (`held`, `weak`, or None for a fact with no judgement), its words with the numbers named (`{n}`, filled by the page, each opening
its evidence rows), a pin (`at`, a world point) and a time, `basis`, and the evidence rows. No language model writes a sentence: the same
run and the same rule version give the same words.

Built (D-0): the three rules on events only (found_object, goals_reached, refused_legs), the headline rule, the claim and the route.
None of the three judges against a threshold, so each claim's `thresholds` is empty and the profile the run was judged by is only named
(`how.judged_by`); reading a threshold from it (runfile.profilestore) comes with the first rule that has one (D-1). Not built: the rules on
truth, belief and the scene, `basis` other than `recorded`, the index cache (D-1), the page (D-2), Try next run, Ready for and the MCP tool
(D-3)."""

from observatory.anomalies import Run

TERMINAL = ("reached", "refused", "stalled")
GOAL_EVENTS = ("clearance", "plan", "plan_kept", "held_off") + TERMINAL     # the navigator's events that name the goal it walks to


class Rule:
    def __init__(self, id: str, version: int, fn, needs: tuple, rule: str):
        self.id, self.version, self.fn, self.needs, self.rule = id, version, fn, needs, rule


def claim(rule: Rule, verdict, words: str, numbers: dict, evidence: list, at=None, t=None) -> dict:
    return {"rule": rule.id, "version": rule.version, "verdict": verdict, "words": words, "numbers": numbers,
            "at": {"frame": "world", "p": at} if at is not None else None, "t": t, "basis": "recorded", "evidence": evidence,
            "thresholds": {}, "try": None}


def _pt(v):
    return isinstance(v, (list, tuple)) and len(v) >= 2 and all(isinstance(c, (int, float)) for c in v[:2])


def _world(run: Run, t: float, p) -> list:
    x, y = run.to_world(t, p[0], p[1])
    return [round(x, 3), round(y, 3)]


def _why(e: dict):
    """An event's reason: its own `why`, else its decision's (the navigator's "no path" refusal keeps it only there)."""
    return e.get("why") or (e.get("decision") or {}).get("reason") or None


def _at(p) -> str:
    return f"({p[0]:.2f}, {p[1]:.2f})"


def places(run: Run) -> list:
    """The places the run set out for, in order: [{goal (the map's frame), t, status, why, from}]. An explorer's legs when it has them
    (each leg is one place, its status the leg's); else each walk the navigator made, from the first event naming a goal to its last word
    (reached, refused, stalled), None when the run ended with no word on it. A walk is one place however its goal moves on the way: the
    duck's goal moves a few centimetres as its map is corrected (2026-12-22, 31 of 163 passed duck challenges were two places by distance)."""
    legs = [e for e in run.events if e["kind"] == "leg" and _pt(e.get("target"))]
    if legs:
        return [{"goal": e["target"], "t": e["t"], "status": e.get("status"), "why": e.get("why"), "from": "events · leg"} for e in legs]
    out, cur = [], None
    for e in run.events:
        g = e.get("goal") if e["kind"] in GOAL_EVENTS else None
        if not _pt(g):
            if cur is not None and e["kind"] in TERMINAL:      # a refusal about the pose names no goal ("no room to turn"): it ends the walk
                cur.update(t=e["t"], status=e["kind"], why=_why(e), **{"from": "events · " + e["kind"]})
                cur = None
            continue
        if cur is None:
            cur = {"goal": list(g[:2]), "t": e["t"], "status": None, "why": None, "from": "events · " + e["kind"]}
            out.append(cur)
        cur.update(goal=list(g[:2]), t=e["t"])
        if e["kind"] in TERMINAL:
            cur.update(status=e["kind"], why=_why(e), **{"from": "events · " + e["kind"]})
            cur = None
    return out


def _ending(run: Run) -> str:
    v = run.run.get("verdict")
    return f"the run ended ({v}) with no word on it" if v and v not in ("live", "ended") else "the run ended with no word on it"


def goals_reached(rule: Rule, run: Run):
    ps = places(run)
    if not ps:
        return None
    rows = [{"t": round(p["t"], 3), "words": f"{_at(p['goal'])}: " + ("reached" if p["status"] == "reached" else
                                                                       f"{p['status']}: {p['why']}" if p["status"] and p["why"] else
                                                                       p["status"] or _ending(run)),
             "from": [p["from"]]} for p in ps]
    hit = [i for i, p in enumerate(ps) if p["status"] == "reached"]
    miss = [i for i, p in enumerate(ps) if p["status"] != "reached"]
    every = list(range(len(ps)))
    if len(ps) == 1:
        words = "Reached the one place it set out for." if hit else "Did not reach the one place it set out for."
        numbers = {}
    elif not miss:
        words, numbers = "Reached all {of} places it set out for.", {"of": {"v": len(ps), "ev": every}}
    else:
        words = "Reached {n} of the {of} places it set out for; {m} not reached."
        numbers = {"n": {"v": len(hit), "ev": hit}, "of": {"v": len(ps), "ev": every}, "m": {"v": len(miss), "ev": miss}}
    pin = ps[miss[0]] if miss else ps[-1]
    return claim(rule, "weak" if miss else "held", words, numbers, rows, at=_world(run, pin["t"], pin["goal"]), t=round(pin["t"], 3))


def refused_legs(rule: Rule, run: Run):
    if not places(run):
        return None
    refused = [e for e in run.events if e["kind"] == "refused"]
    if not refused:
        return claim(rule, "held", "No leg was refused.", {}, [])
    rows = [{"t": round(e["t"], 3), "words": (_why(e) or "no reason recorded") + (f" at {_at(e['goal'])}" if _pt(e.get("goal")) else ""),
             "from": ["events · refused"]} for e in refused]
    whys = sorted({_why(e) or "" for e in refused})
    every = list(range(len(refused)))
    if len(refused) == 1:
        words, numbers = "Refused one leg.", {}
    elif len(whys) == 1:
        words, numbers = "Refused {n} legs, all for one reason.", {"n": {"v": len(refused), "ev": every}}
    else:
        words, numbers = "Refused {n} legs, for {r} reasons.", {"n": {"v": len(refused), "ev": every}, "r": {"v": len(whys), "ev": every}}
    first = refused[0]
    at = _world(run, first["t"], first["goal"]) if _pt(first.get("goal")) else None
    return claim(rule, "weak", words, numbers, rows, at=at, t=round(first["t"], 3))


def found_object(rule: Rule, run: Run):
    found = [e for e in run.events if e["kind"] == "found"]
    if not found:
        return None
    last = found[-1]
    known = [e for e in found if isinstance(e.get("object"), dict)]
    what = next((e["object"].get("kind") for e in reversed(known) if isinstance(e["object"].get("kind"), str)), None)
    # the found event's own `kind` (the object's) is the event's name in the record: the object's kind is in its summary, and a "not found" has
    # none, so its sentence says "the object it looked for" and its row keeps the navigator's own reason
    name = f"the {what}" if what else "the object it looked for"
    rows = [{"t": round(e["t"], 3), "words": f"{e.get('status')}" + (f": {e['why']}" if e.get("why") else "")
             + (f" ({(e.get('decision') or {}).get('reason')})" if e.get("status") == "not_found" and (e.get("decision") or {}).get("reason") else ""),
             "from": ["events · found"]} for e in found]
    obj = last.get("object") if isinstance(last.get("object"), dict) else (known[-1]["object"] if known else None)
    at = _world(run, last["t"], (obj["x"], obj["y"])) if obj and isinstance(obj.get("x"), (int, float)) and isinstance(obj.get("y"), (int, float)) else None
    tries = [i for i, e in enumerate(found) if e.get("status") != "not_found"]
    if last.get("status") == "reached":
        first = round(known[0]["t"], 1) if known else round(last["t"], 1)
        if len(tries) == 1:
            words, numbers = f"Stood at {name} at {{t}} s, on the first try.", {"t": {"v": round(last["t"], 1), "ev": [len(found) - 1]}}
        else:
            words = f"Stood at {name} at {{t}} s, on try {{k}}; it was known from {{k0}} s."
            numbers = {"t": {"v": round(last["t"], 1), "ev": [len(found) - 1]}, "k": {"v": len(tries), "ev": tries}, "k0": {"v": first, "ev": [found.index(known[0])] if known else []}}
        return claim(rule, "held", words, numbers, rows, at=at, t=round(last["t"], 3))
    if not known:
        return claim(rule, "weak", f"Never saw {name}.", {}, rows, at=None, t=round(last["t"], 3))
    k0 = {"v": round(known[0]["t"], 1), "ev": [found.index(known[0])]}
    if not tries:
        words, numbers = f"Knew where {name} was from {{k0}} s, but never tried to stand at it.", {"k0": k0}
    elif len(tries) == 1:
        words, numbers = f"Knew where {name} was from {{k0}} s, but did not stand at it on its one try.", {"k0": k0}
    else:
        words = f"Knew where {name} was from {{k0}} s, but never stood at it: {{k}} tries."
        numbers = {"k0": k0, "k": {"v": len(tries), "ev": tries}}
    return claim(rule, "weak", words, numbers, rows, at=at, t=round(last["t"], 3))


# the list's order is the rank the headline chooses by (RFC-0050 section 2): the object a run looked for before the places it walked to on the
# way, the places before the refusals that explain them
RULES = {r.id: r for r in (
    Rule("found_object", 1, found_object, ("events",), "the object it looked for: whether it stood at it, and when it was first known"),
    Rule("goals_reached", 1, goals_reached, ("events",), "the places it set out for (an explorer's legs, else the navigator's goals) and which it reached"),
    Rule("refused_legs", 1, refused_legs, ("events",), "the navigator's refusals, with their reasons"),
)}

WHY_NONE = {
    "goals_reached": "the run set out for no place: no leg and no goal in its events",
    "refused_legs": "the run set out for no place, so it could refuse none",
    "found_object": "the run looked for no object: no found event",
}


OUTCOME = {"pass": "The evaluator passed it.", "fail": "The evaluator failed it.", "no_verdict": "The evaluator gave no verdict."}
HEADLINE_VERSION = 1


def outcome_words(run: Run) -> str:
    """The run's outcome in one sentence: the evaluator's (a challenge's own verdict, RFC-0050 section 5), else how the run ended."""
    out = run.run.get("outcome")
    if out in OUTCOME:
        return OUTCOME[out]
    v = run.run.get("verdict")
    if v in (None, "ended", "live"):
        return "It ended."
    if v == "stopped":
        return "It was stopped."
    return f"It ended: {str(v).replace('_', ' ')}."


def headline(run: Run, held: list, weak: list) -> dict:
    """The headline rule (RFC-0050 section 2): the outcome, then the weak claim the rule list ranks first, else the held one it ranks first.
    The chosen claim's numbers and evidence come with it, so its numbers open the same rows; `from` names it."""
    rank = list(RULES)
    pick = min(weak, key=lambda c: rank.index(c["rule"])) if weak else min(held, key=lambda c: rank.index(c["rule"])) if held else None
    head = outcome_words(run)
    if pick is None:
        return {"rule": "headline", "version": HEADLINE_VERSION, "words": head, "numbers": {}, "evidence": [], "from": None, "outcome": run.run.get("outcome")}
    return {"rule": "headline", "version": HEADLINE_VERSION, "words": f"{head} {pick['words']}", "numbers": pick["numbers"], "evidence": pick["evidence"],
            "from": pick["rule"], "outcome": run.run.get("outcome")}


def debrief(run: Run) -> dict:
    """The debrief of one finished run (RFC-0050 section 3.4): {headline, held, weak, try, ready, how}. A rule that raises is in
    `how.failed`, and the others still run; a rule with nothing to say of this run is in `how.not_applied` with why."""
    held, weak, ran, skipped, failed = [], [], [], {}, {}
    for r in RULES.values():
        try:
            c = r.fn(r, run)
        except Exception as e:          # a rule's own bug is its result, not the run's
            failed[r.id] = f"{type(e).__name__}: {e}"
            continue
        if c is None:
            skipped[r.id] = WHY_NONE[r.id]
            continue
        ran.append(r.id)
        (held if c["verdict"] == "held" else weak if c["verdict"] == "weak" else []).append(c)
    judged = run.run.get("evaluator_profile")
    return {"headline": headline(run, held, weak), "held": held, "weak": weak, "try": [], "ready": None,
            "how": {"read": ["events"], "ran": ran, "not_applied": skipped, "failed": failed,
                    "rules": {r.id: {"version": r.version, "needs": list(r.needs), "rule": r.rule} for r in RULES.values()},
                    "judged_by": judged if isinstance(judged, dict) else None,
                    "not_built": "Try next run and Ready for (RFC-0050 step D-3); the rules on truth, belief and the scene, and thresholds read "
                                 "from the profile the run was judged by (D-1)"}}
