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

import math
import re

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


def goals_reached(rule: Rule, run: Run, ctx=None):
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


def refused_legs(rule: Rule, run: Run, ctx=None):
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


SAME_M = 0.3                    # two of a kind this near each other are one thing the navigator listed twice (the run's tile counts them so too, card.py)
COLOURS = ("red", "blue", "green", "yellow")


def thing_words(kind: str) -> str:
    """A kind as a person says it: the lab's coloured cubes are boxes."""
    return re.sub(r"\bcube\b", "box", kind.replace("_", " "))


def _listed(words: list) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _stood_at(run: Run, found: list) -> list:
    """The different things a search stood at, [{kind, p, rows: [index in `found`]}], in the order it did."""
    out = []
    for i, e in enumerate(found):
        o = e.get("object")
        if e.get("status") != "reached" or not isinstance(o, dict) or not isinstance(o.get("kind"), str) or not _pt([o.get("x"), o.get("y")]):
            continue
        p = _world(run, e["t"], (o["x"], o["y"]))
        same = next((x for x in out if x["kind"] == o["kind"] and (x["id"] == o.get("id") or math.dist(x["p"], p) <= SAME_M)), None)
        if same:
            same["rows"].append(i)
        else:
            out.append({"kind": o["kind"], "id": o.get("id"), "p": p, "rows": [i]})
    return out


def _several(rule: Rule, things: list, rows: list, t: float):
    words = [thing_words(x["kind"]) for x in things]
    pairs = [w.split(" ") for w in words]
    n = {"n": {"v": len(things), "ev": [i for x in things for i in x["rows"]]}}
    if all(len(p) == 2 and p[0] in COLOURS and p[1] == pairs[0][1] for p in pairs) and len(set(words)) == len(words):
        noun = pairs[0][1]
        return claim(rule, "held", f"Found {{n}} {noun}{'es' if noun.endswith('x') else 's'}: {_listed([p[0] for p in pairs])}.", n, rows, t=t)
    count = {w: words.count(w) for w in words}
    return claim(rule, "held", f"Found {{n}} things: {_listed([w if c == 1 else f'{w} (x{c})' for w, c in count.items()])}.", n, rows, t=t)


def found_object(rule: Rule, run: Run, ctx=None):
    """One object: whether it stood at it, on which try. Several different ones (a search for more than one): what it found."""
    found = [e for e in run.events if e["kind"] == "found"]
    if not found:
        return None
    last = found[-1]
    known = [e for e in found if isinstance(e.get("object"), dict)]
    what = next((e["object"].get("kind") for e in reversed(known) if isinstance(e["object"].get("kind"), str)), None)
    # the found event's own `kind` (the object's) is the event's name in the record: the object's kind is in its summary, and a "not found" has
    # none, so its sentence says "the object it looked for" and its row keeps the navigator's own reason
    name = f"the {thing_words(what)}" if what else "the object it looked for"
    rows = [{"t": round(e["t"], 3), "words": f"{e.get('status')}" + (f": {e['why']}" if e.get("why") else "")
             + (f" ({(e.get('decision') or {}).get('reason')})" if e.get("status") == "not_found" and (e.get("decision") or {}).get("reason") else ""),
             "from": ["events · found"]} for e in found]
    things = _stood_at(run, found)
    if len(things) > 1:
        return _several(rule, things, rows, round(found[things[-1]["rows"][0]]["t"], 3))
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


def _rect_m(x: float, y: float, h: dict) -> float:
    """A point's distance to an axis-aligned rectangle {x0, x1, y0, y1} (0 inside it)."""
    return math.hypot(max(h["x0"] - x, 0.0, x - h["x1"]), max(h["y0"] - y, 0.0, y - h["y1"]))


def hazard_margin(rule: Rule, run: Run, ctx=None):
    """How near the true position came to the scene's drops. Weak inside the profile's error_budget.drop_lethal_m: the ring the robot's own
    planner treats as lethal around a drop (the operator's choice of 2026-12-23, over cliff_stop_m: 18 of 73 duck apartment runs with truth
    came inside 0.35 m, 43 inside 0.60, many passing the stairs sideways as the navigator allows). With no exact profile, or no such key, the
    distance is stated with no verdict."""
    ctx = ctx or {}
    if not run.has_truth:
        return "no truth: a real run, or a recording without the simulator's"
    scene = ctx.get("scene")
    drops = [h for h in (scene or {}).get("hazards") or () if h.get("kind") == "drop" and all(isinstance(h.get(k), (int, float)) for k in ("x0", "x1", "y0", "y1"))]
    if not scene:
        return "no scene file for the run's scene in the data folder"
    if not drops:
        return "the run's scene has no drop"
    best, inside, was_in, start = None, [], False, None
    judged = ctx.get("judged") or {}
    prof = judged.get("profile") if judged.get("exact") else None
    lethal = ((prof or {}).get("error_budget") or {}).get("drop_lethal_m")
    lethal = lethal if isinstance(lethal, (int, float)) and not isinstance(lethal, bool) and lethal > 0 else None
    for i, p in enumerate(run.truth):
        if p is None:
            continue
        d, h = min(((_rect_m(p[0], p[1], h), h) for h in drops), key=lambda x: x[0])
        if best is None or d < best[0]:
            best = (d, run.t[i], [round(p[0], 3), round(p[1], 3)], h.get("name") or "drop")
        now = lethal is not None and d < lethal
        if now and not was_in:
            start = run.t[i]
        if was_in and not now:
            inside.append((start, run.t[i - 1]))
        was_in = now
    if was_in:
        inside.append((start, run.t[-1]))
    if best is None:
        return "no truth: the run's truth track is empty"
    d, t, at, name = best
    rows = [{"t": round(t, 3), "words": f"{d:.2f} m from the {name} at ({at[0]:.2f}, {at[1]:.2f}), the closest", "from": ["frames.truth", "scene.hazards"]}]
    rows += [{"t": [round(a, 3), round(b, 3)], "words": f"inside {lethal:.2f} m of a drop for {b - a:.1f} s", "from": ["frames.truth", "scene.hazards"]} for a, b in inside]
    numbers = {"d": {"v": round(d, 2), "ev": [0]}}
    c = claim(rule, None, f"Came within {{d}} m of the {name} at its closest.", numbers, rows, at=at, t=round(t, 3))
    c["basis"] = ctx.get("scene_basis") or "scene-unrecorded"
    if lethal is None:
        return c
    c["thresholds"] = {"drop_lethal_m": {"v": lethal, "profile": (ctx.get("judged_checksum"))}}
    numbers["l"] = {"v": lethal, "ev": [0]}
    if inside:
        if len(inside) == 1:
            c.update(verdict="weak", words=f"Came within {{d}} m of the {name}, inside the {{l}} m its planner keeps from a drop.")
        else:
            numbers["n"] = {"v": len(inside), "ev": list(range(1, len(rows)))}
            c.update(verdict="weak", words=f"Came within {{d}} m of the {name}, inside the {{l}} m its planner keeps from a drop, {{n}} times.")
    else:
        c.update(verdict="held", words=f"Kept {{d}} m from the {name} at its closest, outside the {{l}} m its planner keeps from a drop.")
    return c


EXPLORING = ("explore", "inventory")            # goal kinds that set out to see the rooms (runfile.navcontract.GOAL_KINDS)


def rooms_entered(rule: Rule, run: Run, ctx=None):
    """Which of the scene's rooms the true position entered, in an exploration: held when every room, weak when some were never entered.
    A room is entered at the first truth inside its rectangle: no threshold. Only explorations (the run's kind, or its goal run's) set out
    to see the rooms; a run to a place is not judged by the rooms it did not pass through."""
    ctx = ctx or {}
    exploring = run.run.get("kind") == "exploration" or (run.run.get("goal_run") or {}).get("kind") in EXPLORING
    if not exploring:
        return "not an exploration: a run to a place is not judged by the rooms it did not pass"
    if not run.has_truth:
        return "no truth: a real run, or a recording without the simulator's"
    scene = ctx.get("scene")
    rooms = [r for r in (scene or {}).get("rooms") or () if all(isinstance(r.get(k), (int, float)) for k in ("x0", "x1", "y0", "y1"))]
    if not scene:
        return "no scene file for the run's scene in the data folder"
    if not rooms:
        return "the run's scene has no rooms"
    first = {}
    for i, p in enumerate(run.truth):
        if p is None:
            continue
        for r in rooms:
            if r["name"] not in first and r["x0"] <= p[0] <= r["x1"] and r["y0"] <= p[1] <= r["y1"]:
                first[r["name"]] = (run.t[i], [round(p[0], 3), round(p[1], 3)])
    names = [r["name"] for r in rooms]
    rows = [{"t": round(first[n][0], 3) if n in first else None, "words": f"{n}: first entered at {first[n][0]:.1f} s" if n in first else f"{n}: never entered",
             "from": ["frames.truth", "scene.rooms"]} for n in names]
    hit = [i for i, n in enumerate(names) if n in first]
    miss = [i for i, n in enumerate(names) if n not in first]
    if not miss:
        c = claim(rule, "held", "Entered all {of} rooms.", {"of": {"v": len(names), "ev": hit}}, rows)
    else:
        never = ", ".join(names[i] for i in miss)
        c = claim(rule, "weak", f"Entered {{n}} of the {{of}} rooms; never the {never}.",
                  {"n": {"v": len(hit), "ev": hit}, "of": {"v": len(names), "ev": list(range(len(names)))}}, rows)
        r = next(r for r in rooms if r["name"] == names[miss[0]])
        c["at"] = {"frame": "world", "p": [round((r["x0"] + r["x1"]) / 2, 3), round((r["y0"] + r["y1"]) / 2, 3)]}
    c["basis"] = ctx.get("scene_basis") or "scene-unrecorded"
    return c


WINDOW_S = 20.0     # the belief's first and last stretch the sentence compares (the mockup's "in the last 20 s"): a span to report, not a verdict


def belief_drift(rule: Rule, run: Run, ctx=None):
    """How far the belief was from the truth: the median over the first and the last WINDOW_S seconds, and the worst. No profile key says
    how far is too far, so (RFC-0050 section 5, answer 1) the claim is a fact with no verdict."""
    if not run.has_truth:
        return "no truth: a real run, or a recording without the simulator's"
    errs = []
    for i, tr in enumerate(run.truth):
        b = run.belief[i] if i < len(run.belief) else None
        if tr is None or b is None:
            continue
        bw = run.belief_world(i)
        errs.append((run.t[i], math.hypot(bw[0] - tr[0], bw[1] - tr[1]), [round(tr[0], 3), round(tr[1], 3)]))
    if len(errs) < 2:
        return "the run has under two ticks with both a belief and a truth"
    t0, t1 = errs[0][0], errs[-1][0]
    early = sorted(e[1] for e in errs if e[0] <= t0 + WINDOW_S)
    late = sorted(e[1] for e in errs if e[0] >= t1 - WINDOW_S)
    worst = max(errs, key=lambda e: e[1])
    med = lambda xs: xs[len(xs) // 2]
    rows = [{"t": [round(t0, 3), round(min(t0 + WINDOW_S, t1), 3)], "words": f"median {med(early) * 100:.1f} cm over the first {WINDOW_S:.0f} s", "from": ["frames.belief", "frames.truth"]},
            {"t": [round(max(t1 - WINDOW_S, t0), 3), round(t1, 3)], "words": f"median {med(late) * 100:.1f} cm over the last {WINDOW_S:.0f} s", "from": ["frames.belief", "frames.truth"]},
            {"t": round(worst[0], 3), "words": f"{worst[1] * 100:.1f} cm at {worst[0]:.1f} s, the worst", "from": ["frames.belief", "frames.truth"]}]
    numbers = {"a": {"v": round(med(early) * 100, 1), "ev": [0]}, "b": {"v": round(med(late) * 100, 1), "ev": [1]}, "c": {"v": round(worst[1] * 100, 1), "ev": [2]}}
    return claim(rule, None, "It knew where it was to within {c} cm: {a} cm off (median) in the first 20 s, {b} cm in the last.",
                 numbers, rows, at=worst[2], t=round(worst[0], 3))


def stood_still(rule: Rule, run: Run, ctx=None):
    """The share of the run its commands stood still (no speed, no turn). No profile key gives a share that is too much: a fact, no verdict."""
    cmds = [(run.t[i], c) for i, c in enumerate(run.cmd) if c is not None and i < len(run.t)]
    if len(cmds) < 2:
        return "the run has under two ticks with a command"
    still, total = 0.0, 0.0
    for (ta, ca), (tb, _) in zip(cmds, cmds[1:]):
        dt = max(0.0, tb - ta)
        total += dt
        if abs(ca[0]) < 1e-9 and abs(ca[1] if len(ca) > 1 else 0.0) < 1e-9:
            still += dt
    if total <= 0:
        return "the run's commands span no time"
    rows = [{"t": [round(cmds[0][0], 3), round(cmds[-1][0], 3)], "words": f"{still:.1f} s of {total:.1f} s with no speed and no turn", "from": ["frames.cmd"]}]
    return claim(rule, None, "Stood still for {p} % of the run, {s} s.", {"p": {"v": round(100 * still / total), "ev": [0]}, "s": {"v": round(still, 1), "ev": [0]}}, rows)


def analysis_clean(rule: Rule, run: Run, ctx=None):
    """What the analysis's default detectors found in the run (RFC-0019; server.found_anomalies): held when nothing, weak when anything, the
    worst severity named. The detectors carry their own thresholds; this rule adds none."""
    answer = (ctx or {}).get("findings")
    if not isinstance(answer, dict) or not answer.get("available"):
        return "the analysis could not be read on this run" + (f": {answer['why']}" if isinstance(answer, dict) and answer.get("why") else "")
    found, ran, skipped = answer.get("found") or [], answer.get("ran") or [], answer.get("not_applied") or {}
    if not ran:
        return "none of the analysis's detectors could run on this run"
    if not found:
        rows = [{"t": None, "words": f"{d}: ran", "from": ["anomalies · " + d]} for d in ran]
        rows += [{"t": None, "words": f"{d}: could not run: {why}", "from": ["anomalies · " + d]} for d, why in skipped.items()]
        every = len(ran) + len(skipped)
        if not skipped:
            return claim(rule, "held", "The analysis found nothing; all {k} of its detectors ran.", {"k": {"v": every, "ev": list(range(len(rows)))}}, rows)
        return claim(rule, "held", "The analysis found nothing, but only {r} of its {k} detectors could run.",
                     {"r": {"v": len(ran), "ev": list(range(len(ran)))}, "k": {"v": every, "ev": list(range(len(rows)))}}, rows)
    order = ("info", "minor", "major", "critical")
    worst = max(found, key=lambda a: order.index(a.get("severity")) if a.get("severity") in order else 0)
    rows = [{"t": [a.get("t"), a.get("t_end")], "words": f"{a.get('severity')}: {a.get('anomaly')}: {a.get('summary') or ''}".rstrip(": "),
             "from": ["anomalies · " + str(a.get("detector"))]} for a in found]
    where = worst.get("where") or {}
    p = where.get("truth") or where.get("belief")
    at = [round(p[0], 3), round(p[1], 3)] if _pt(p) else None
    words = "The analysis found one thing, {sev}." if len(found) == 1 else "The analysis found {n} things, the worst {sev}."
    words = words.replace("{sev}", str(worst.get("severity")))
    numbers = {} if len(found) == 1 else {"n": {"v": len(found), "ev": list(range(len(found)))}}
    return claim(rule, "weak", words, numbers, rows, at=at, t=worst.get("t"))


# the list's order is the rank the headline chooses by (RFC-0050 section 2): the object a run looked for before the places it walked to on the
# way, the places before the refusals that explain them
RULES = {r.id: r for r in (
    Rule("found_object", 2, found_object, ("events",), "the object it looked for: whether it stood at it, and when it was first known; of several, which it found"),
    Rule("goals_reached", 1, goals_reached, ("events",), "the places it set out for (an explorer's legs, else the navigator's goals) and which it reached"),
    Rule("rooms_entered", 1, rooms_entered, ("truth", "scene.rooms"), "in an exploration, which of the scene's rooms the true position entered"),
    Rule("hazard_margin", 1, hazard_margin, ("truth", "scene"), "the true position's closest approach to the scene's drops, against the profile's drop_lethal_m"),
    Rule("refused_legs", 1, refused_legs, ("events",), "the navigator's refusals, with their reasons"),
    Rule("analysis_clean", 1, analysis_clean, ("anomalies",), "what the analysis's default detectors found"),
    Rule("belief_drift", 2, belief_drift, ("belief", "truth"), "the belief's distance from the truth, early, late and at worst (a fact)"),
    Rule("stood_still", 1, stood_still, ("frames.cmd",), "the share of the run with no speed and no turn commanded (a fact)"),
)}

WHY_NONE = {
    "goals_reached": "the run set out for no place: no leg and no goal in its events",
    "refused_legs": "the run set out for no place, so it could refuse none",
    "found_object": "the run looked for no object: no found event",
}


OUTCOME = {"pass": "The evaluator passed it.", "fail": "The evaluator failed it.", "no_verdict": "The evaluator gave no verdict."}
HEADLINE_VERSION = 2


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
    several = next((c for c in held if c["rule"] == "found_object" and "n" in c["numbers"]), None)
    if several and run.run.get("outcome") not in OUTCOME:       # a search for several says what it found: "not found" is only that one of them is missing
        return {"rule": "headline", "version": HEADLINE_VERSION, "words": several["words"], "numbers": several["numbers"], "evidence": several["evidence"],
                "from": several["rule"], "outcome": run.run.get("outcome")}
    if pick is None:
        return {"rule": "headline", "version": HEADLINE_VERSION, "words": head, "numbers": {}, "evidence": [], "from": None, "outcome": run.run.get("outcome")}
    return {"rule": "headline", "version": HEADLINE_VERSION, "words": f"{head} {pick['words']}", "numbers": pick["numbers"], "evidence": pick["evidence"],
            "from": pick["rule"], "outcome": run.run.get("outcome")}


# ---- Try next run and Ready for (RFC-0050 section 2, step D-3): fixed words from each rule's own list, chosen by what its claim says; never
# written freehand. TRY_VERSION names the lists, as a rule's version names its claim.
TRY_VERSION = 1
TRY_MAX = 3


def _try_for(c: dict) -> tuple | None:
    """The one suggestion a weak claim's rule has for it: (id, words), or None."""
    rule, words = c["rule"], c["words"]
    if rule == "goals_reached":
        return "rerun_missed", "Run the places it did not reach again, one goal at a time, to see whether each miss repeats."
    if rule == "refused_legs":
        if any("no path" in (r.get("words") or "") for r in c["evidence"]):
            return "check_map", "Look at the map where it refused: with no path on the map, something drawn there blocks every way through."
        return "read_refusal", "Open the first refusal in Run and read the navigator's decision there."
    if rule == "found_object":
        if words.startswith("Never saw"):
            return "look_longer", "Explore longer, or start nearer: the object was never in view."
        return "stand_at", "Give the goal more time at the object: it knew where the object was and did not stand at it."
    if rule == "rooms_entered":
        return "more_rooms", "Give the exploration more time, or start it nearer the rooms it never entered."
    if rule == "hazard_margin":
        return "drop_margin", "Open the moment it came closest in Run: the robot stood inside the ring its planner keeps from a drop."
    if rule == "analysis_clean":
        return "worst_finding", "Open the worst finding in Run and read its evidence."
    return None


def _missing(run: Run, ev: dict | None, exact: bool | None, claims: list) -> list:
    """The inputs the debrief went without that a next run can record: (id, words), in the order they matter for a verdict. `exact` None:
    the profile was not looked up, so nothing is said of whether it changed."""
    out = []
    if ev is None:
        out.append(("record_profile", "Run it through the referee, which records the profile it judges by, so a threshold gives a verdict."))
    elif exact is False:
        out.append(("same_profile", "The robot's profile has changed since this run: run it again to judge it by the profile as it is now."))
    if any(c.get("basis") == "scene-unrecorded" for c in claims):
        out.append(("record_scene", "Run it again with its scene file recorded, so the claims on the scene are not dashed."))
    return out


def try_next(run: Run, held: list, weak: list, facts: list, ev: dict | None, exact: bool | None) -> list:
    """At most TRY_MAX suggestions: the weak claims' first, in the rule list's rank, then the missing inputs. Each {id, words, for}."""
    rank = list(RULES)
    out = []
    for c in sorted(weak, key=lambda x: rank.index(x["rule"]) if x["rule"] in rank else len(rank)):
        t = _try_for(c)
        c["try"] = {"id": t[0], "words": t[1]} if t else None
        if t and len(out) < TRY_MAX:
            out.append({"id": t[0], "words": t[1], "for": c["rule"]})
    for i, words in _missing(run, ev, exact, held + weak + facts):
        if len(out) < TRY_MAX:
            out.append({"id": i, "words": words, "for": "input"})
    return out


def ready_for(run: Run, ran: list, ev: dict | None, exact: bool | None, claims: list) -> dict:
    """Whether the run can serve a before-and-after comparison, and a map to keep: {comparison, map}, each {state: yes|partly|no, missing}.
    A comparison wants goals, the truth, the profile it was judged by (exact) and its scene recorded; a map wants the navigator's map
    recorded, the truth to check it by and its scene recorded."""
    unrecorded = any(c.get("basis") == "scene-unrecorded" for c in claims)

    def state(needs: list, essential: list) -> dict:
        missing = [w for ok, w in needs if not ok]
        return {"state": "no" if any(not ok for ok, _ in essential) else "partly" if missing else "yes", "missing": missing}

    goals = "goals_reached" in ran
    comp_needs = [(goals, "goals (the run set out for no place)"), (run.has_truth, "the truth (a real run has none)"),
                  (ev is not None, "the profile it was judged by (none recorded)"), (ev is None or exact is not False, "the same profile (it has changed since the run)"),
                  (not unrecorded, "its scene file (not recorded with the run)")]
    mapped = bool(run.worlds)
    map_needs = [(mapped, "the navigator's map (none recorded)"), (run.has_truth, "the truth to check it by (a real run has none)"),
                 (not unrecorded, "its scene file (not recorded with the run)")]
    return {"version": TRY_VERSION, "comparison": state(comp_needs, comp_needs[:1]), "map": state(map_needs, map_needs[:1])}


def debrief(run: Run, scene: dict | None = None, scene_basis: str | None = None, judged: dict | None = None, findings: dict | None = None) -> dict:
    """The debrief of one finished run (RFC-0050 section 3.4): {headline, held, weak, facts, try, ready, how}. `scene`: the run's scene file
    (the data folder's), `scene_basis` "recorded" when it is the one the run recorded, else "scene-unrecorded"; `judged`: the profile the run
    was judged by (anomalies.judged_profile), whose thresholds give a verdict only when `exact`. A rule that raises is in `how.failed`, and the
    others still run; a rule with nothing to say of this run is in `how.not_applied` with why; a claim with no verdict is in `facts`."""
    ev = run.run.get("evaluator_profile") if isinstance(run.run.get("evaluator_profile"), dict) else None
    ctx = {"scene": scene, "scene_basis": scene_basis, "judged": judged, "judged_checksum": (ev or {}).get("checksum"), "findings": findings}
    held, weak, facts, ran, skipped, failed = [], [], [], [], {}, {}
    for r in RULES.values():
        try:
            c = r.fn(r, run, ctx)
        except Exception as e:          # a rule's own bug is its result, not the run's
            failed[r.id] = f"{type(e).__name__}: {e}"
            continue
        if c is None or isinstance(c, str):
            skipped[r.id] = c or WHY_NONE[r.id]
            continue
        ran.append(r.id)
        (held if c["verdict"] == "held" else weak if c["verdict"] == "weak" else facts).append(c)
    reads = sorted({n for r in RULES.values() if r.id in ran for n in r.needs})
    exact = None if judged is None else bool(judged.get("exact"))
    suggestions = try_next(run, held, weak, facts, ev, exact)
    ready = ready_for(run, ran, ev, exact, held + weak + facts)
    return {"headline": headline(run, held, weak), "held": held, "weak": weak, "facts": facts, "try": suggestions, "ready": ready,
            "how": {"read": reads, "ran": ran, "not_applied": skipped, "failed": failed,
                    "rules": {r.id: {"version": r.version, "needs": list(r.needs), "rule": r.rule} for r in RULES.values()},
                    "judged_by": ev, "thresholds_from": (judged or {}).get("why") if (judged or {}).get("exact") else None,
                    "try_version": TRY_VERSION,
                    "not_built": "a before-and-after comparison itself (its own RFC; Ready for is the hand-off to it)"}}
