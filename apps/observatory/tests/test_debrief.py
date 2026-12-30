"""The run debrief (RFC-0050 step D-0): the three rules on events only (found_object, goals_reached, refused_legs) and the headline rule
on made-up runs, on the duck's (the analysis's fixture slices, tests/fixtures/anomalies) and on the NXT's (two MuJoCo challenge runs whole,
tests/fixtures/debrief), the claim's shape, and the route (GET .../debrief: a finished run's answer, 409 while it is live).
Run: cd apps/observatory && uv run python tests/test_debrief.py"""

import json
import os
import re
import shutil
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from helpers import T0_NS, Checks, catalog, import_fixture, run_record, serve
from observatory import anomalies as A, debrief as D, server
from runfile import keys, mcapio
from runfile.adapters import duck

FIX = Path(__file__).resolve().parent / "fixtures" / "anomalies"
CLAIM_KEYS = {"rule", "version", "verdict", "words", "numbers", "at", "t", "basis", "evidence", "thresholds", "try"}
NXT = Path(__file__).resolve().parent / "fixtures" / "debrief"
check = Checks("DEBRIEF")


def make(events=(), end=None, m2w=(0.0, 0.0, 0.0), name="syn"):
    """A run of events (t, kind, raw, decision) only, the identity map-to-world unless m2w says; `end` its last verdict."""
    recs = [(0.0, "epoch", {"map_to_world": list(m2w)})]
    recs += [(e[0], "event", {"kind": e[1], "text": "", "notable": True, "t_src": e[0], "raw": e[2], **({"decision": e[3]} if len(e) > 3 else {})})
             for e in events]
    if end:
        recs.append((max([e[0] for e in events] or [0.0]) + 0.5, "end", {"verdict": end}))
    run = mcapio.new_run(f"duck/apartment/{name}", {"name": "duck", "radius": 0.083, "height": 0.272}, "apartment", "exploration", T0_NS, "writer")
    return A.Run([(0.0, "run", run)] + sorted(recs, key=lambda r: r[0]))


def sliced(name):
    run = mcapio.new_run(f"duck/apartment/{name}", duck.ROBOT, "apartment", "exploration", T0_NS, "writer")
    return A.Run([(0.0, "run", run)] + duck.records(FIX / name, "apartment"))


def by_rule(out):
    return {c["rule"]: c for c in out["held"] + out["weak"]}


def filled(c):
    return re.sub(r"\{(\w+)\}", lambda m: str(c["numbers"][m.group(1)]["v"]), c["words"])


def shaped(c):
    """Every claim has the RFC's keys, a basis, thresholds only with a verdict, every named number in its numbers pointing at evidence rows
    that exist."""
    names = set(re.findall(r"\{(\w+)\}", c["words"]))
    return (set(c) == CLAIM_KEYS and c["basis"] in ("recorded", "scene-unrecorded") and isinstance(c["thresholds"], dict)
            and all(isinstance(v.get("v"), (int, float)) for v in c["thresholds"].values()) and (c["verdict"] is not None or c["thresholds"] == {})
            and names == set(c["numbers"])
            and (c["at"] is None or (c["at"]["frame"] == "world" and len(c["at"]["p"]) == 2))
            and all(0 <= i < len(c["evidence"]) for n in c["numbers"].values() for i in n["ev"])
            and all(set(r) == {"t", "words", "from"} for r in c["evidence"]))


NO_PATH = {"rule": "refused", "reason": "no path on the map", "values": {}}

# ---- an explorer: three legs, two reached, one refused (its reason only in the decision, as the navigator records it) ----
legs = make([
    (1.0, "plan_kept", {"goal": [1.0, 0.0]}),
    (5.0, "reached", {"goal": [1.0, 0.0], "held_off_m": None}),
    (5.0, "leg", {"n": 1, "target": [1.0, 0.0], "status": "reached", "why": None}),
    (9.0, "refused", {"goal": [2.0, 1.0], "start_cost": 1.0, "goal_cost": 1e9}, NO_PATH),
    (9.0, "leg", {"n": 2, "target": [2.0, 1.0], "status": "refused", "why": "no path on the map"}),
    (14.0, "reached", {"goal": [0.5, 0.5], "held_off_m": None}),
    (14.0, "leg", {"n": 3, "target": [0.5, 0.5], "status": "reached", "why": None}),
], m2w=(10.0, 20.0, 0.0))
out = D.debrief(legs)
c = by_rule(out)
g = c["goals_reached"]
check("three legs, two reached: goals_reached is weak, 2 of the 3 places, 1 not reached, each number's rows the legs it counts",
      g["verdict"] == "weak" and filled(g) == "Reached 2 of the 3 places it set out for; 1 not reached."
      and g["numbers"]["n"]["ev"] == [0, 2] and g["numbers"]["of"]["ev"] == [0, 1, 2] and g["numbers"]["m"]["ev"] == [1], g)
check("the pin is the first place not reached, in the world's frame (the run's map-to-world applied), at its time",
      g["at"] == {"frame": "world", "p": [12.0, 21.0]} and g["t"] == 9.0, (g["at"], g["t"]))
check("the leg not reached says why, from the leg's own record", g["evidence"][1] == {"t": 9.0, "words": "(2.00, 1.00): refused: no path on the map", "from": ["events · leg"]},
      g["evidence"][1])
r = c["refused_legs"]
check("one refusal: refused_legs is weak, 'Refused one leg.', its row the decision's reason where the event has no why",
      r["verdict"] == "weak" and r["words"] == "Refused one leg." and r["evidence"] == [{"t": 9.0, "words": "no path on the map at (2.00, 1.00)", "from": ["events · refused"]}], r)
check("no found event: found_object is not applied, and says why", out["how"]["not_applied"].get("found_object") == D.WHY_NONE["found_object"], out["how"])
check("every claim has the RFC's shape, its named numbers pointing at rows that exist", all(shaped(x) for x in out["held"] + out["weak"]))
check("the answer's parts: how names what ran, the lists' version, what is not built, and no profile judged a run that records none",
      out["how"]["ran"] == ["goals_reached", "refused_legs"] and out["how"]["judged_by"] is None and out["how"]["try_version"] == D.TRY_VERSION
      and "comparison" in out["how"]["not_built"] and set(out["how"]["rules"]) == set(D.RULES), out["how"])
# Try next run (RFC-0050 section 2, step D-3): fixed words, one for each weak claim in the rule list's rank, then the inputs it went without
check("Try next run: the place not reached, the map where it refused with no path, then the profile it was not judged by; at most three",
      [(x["id"], x["for"]) for x in out["try"]] == [("rerun_missed", "goals_reached"), ("check_map", "refused_legs"), ("record_profile", "input")], out["try"])
check("... each weak claim carries its own suggestion, the same words; a held claim none",
      c["goals_reached"]["try"] == {"id": "rerun_missed", "words": out["try"][0]["words"]} and c["refused_legs"]["try"]["id"] == "check_map"
      and all(x["try"] is None for x in out["held"]), (c["goals_reached"]["try"], c["refused_legs"]["try"]))
rd = out["ready"]
check("Ready for: a comparison is only partly ready without the truth and the profile it was judged by; a map is not, with no navigator's map recorded",
      rd["version"] == D.TRY_VERSION and rd["comparison"]["state"] == "partly" and any("profile" in m for m in rd["comparison"]["missing"])
      and rd["map"]["state"] == "no" and rd["map"]["missing"][0].startswith("the navigator's map"), rd)
h = out["headline"]
check("the headline: the outcome (a run with no end yet: 'It ended.'), then the weak claim the rule list ranks first, its numbers and rows with it",
      h["words"] == "It ended. Reached {n} of the {of} places it set out for; {m} not reached." and h["from"] == "goals_reached"
      and h["numbers"] == g["numbers"] and h["evidence"] == g["evidence"] and h["version"] == D.HEADLINE_VERSION, h)
check("the same run gives the same words, numbers and evidence", json.dumps(D.debrief(legs), sort_keys=True) == json.dumps(out, sort_keys=True))

# ---- a point goal: the navigator's goal, reached ----
point = make([(0.5, "clearance", {"goal": [2.0, 0.0], "ring_m": 0.14}), (3.0, "plan_kept", {"goal": [2.0, 0.0]}),
              (12.0, "reached", {"goal": [2.0, 0.0], "held_off_m": None})], end="ended")
c = by_rule(D.debrief(point))
check("a point goal reached: 'Reached the one place it set out for.', held, pinned at the goal when it was reached",
      c["goals_reached"]["verdict"] == "held" and c["goals_reached"]["words"] == "Reached the one place it set out for." and c["goals_reached"]["at"] == {"frame": "world", "p": [2.0, 0.0]}
      and c["goals_reached"]["t"] == 12.0 and c["goals_reached"]["evidence"] == [{"t": 12.0, "words": "(2.00, 0.00): reached", "from": ["events · reached"]}], c["goals_reached"])
check("and no refusal: refused_legs is held, 'No leg was refused.', with no pin", c["refused_legs"]["verdict"] == "held"
      and c["refused_legs"]["words"] == "No leg was refused." and c["refused_legs"]["at"] is None and c["refused_legs"]["evidence"] == [], c["refused_legs"])
h = D.debrief(point)["headline"]
check("all held: the headline is the outcome and the held claim the list ranks first", h["words"] == "It ended. Reached the one place it set out for."
      and h["from"] == "goals_reached", h)

# ---- a point goal the run ended before reaching ----
cut = make([(3.0, "plan_kept", {"goal": [1.5, 0.5]}), (27.0, "stopped_by_guardrail", {"why": "guardrail contact"})], end="timeout")
g = by_rule(D.debrief(cut))["goals_reached"]
check("a goal with no word by the end: weak, 'Did not reach the one place it set out for.', its row naming the run's end",
      g["verdict"] == "weak" and g["words"] == "Did not reach the one place it set out for." and g["evidence"][0]["words"] == "(1.50, 0.50): the run ended (timeout) with no word on it",
      g)
check("its headline says how it ended, in words", D.debrief(cut)["headline"]["words"] == "It ended: timeout. Did not reach the one place it set out for.")

# ---- places: a walk is one place however its goal moves; its last word ends it ----
moved = make([(1.0, "clearance", {"goal": [2.21, 0.28]}), (5.0, "plan_kept", {"goal": [2.215, 0.27]}), (34.0, "reached", {"goal": [2.205, 0.25]})], end="ended")
ps = D.places(moved)
check("a walk whose goal moved 3 cm on the way (the duck's map corrected) is one place, reached (ch1 seed 1 of 2026-12-20 counted two)",
      [(p["status"], p["t"], p["goal"]) for p in ps] == [("reached", 34.0, [2.205, 0.25])], ps)
two = make([(1.0, "plan_kept", {"goal": [1.0, 1.0]}), (2.0, "refused", {"goal": [1.0, 1.0]}, NO_PATH),
            (7.0, "plan_kept", {"goal": [3.0, 1.0]}), (9.0, "reached", {"goal": [3.0, 1.0]})])
ps = D.places(two)
check("a refusal ends its walk, and the next goal is the next place", [(p["status"], p["t"]) for p in ps] == [("refused", 2.0), ("reached", 9.0)], ps)
turn = make([(1.0, "plan_kept", {"goal": [1.0, 1.0]}), (4.0, "refused", {"why": "no room to turn", "room_m": 0.16})], end="ended")
check("a refusal that names no goal (no room to turn) ends the walk it was on, with its reason (the evaluator's 'refused: no room to turn')",
      [(p["status"], p["why"], p["t"]) for p in D.places(turn)] == [("refused", "no room to turn", 4.0)], D.places(turn))
check("so one of two reached, and one refused", filled(by_rule(D.debrief(two))["goals_reached"]) == "Reached 1 of the 2 places it set out for; 1 not reached."
      and by_rule(D.debrief(two))["refused_legs"]["words"] == "Refused one leg.")

# ---- nothing set out for ----
none = D.debrief(make([(1.0, "pace", {"pace": "caution"})], end="ended"))
check("a run that set out for no place: no claim, and goals_reached and refused_legs say why they are not applied",
      none["held"] == [] and none["weak"] == [] and set(none["how"]["not_applied"]) == set(D.RULES), none["how"])
check("and its headline is the outcome alone", none["headline"]["words"] == "It ended." and none["headline"]["from"] is None and none["headline"]["numbers"] == {})

# ---- found_object ----
FRIDGE = {"id": "fridge_1", "kind": "fridge", "x": -3.6, "y": 2.7, "n": 31, "confirmed": True}
found = make([(29.0, "found", {"object": FRIDGE, "status": "refused", "why": "no way to any of 36 places to stand"}),
              (77.0, "found", {"object": FRIDGE, "status": "refused", "why": "no way to any of 36 places to stand"}),
              (169.2, "found", {"object": FRIDGE, "stand": [-3.2, 2.6, 3.1], "status": "reached", "why": None})])
f = by_rule(D.debrief(found))["found_object"]
check("the fridge reached on the third try: held, the time it stood there, the tries and when it was first known, pinned at the object",
      f["verdict"] == "held" and filled(f) == "Stood at the fridge at 169.2 s, on try 3; it was known from 29.0 s." and f["at"] == {"frame": "world", "p": [-3.6, 2.7]}
      and f["numbers"]["k"]["ev"] == [0, 1, 2] and f["numbers"]["k0"]["ev"] == [0] and shaped(f), f)
once = make([(50.0, "found", {"object": FRIDGE, "status": "refused", "why": "no path on the map"})])
f = by_rule(D.debrief(once))["found_object"]
check("known, one try refused: weak, 'did not stand at it on its one try'", f["verdict"] == "weak"
      and filled(f) == "Knew where the fridge was from 50.0 s, but did not stand at it on its one try." and f["evidence"][0]["words"] == "refused: no path on the map", f)
never = make([(700.0, "found", {"status": "not_found", "why": "never seen"}, {"rule": "found", "reason": "no fridge: never seen", "values": {}})])
f = by_rule(D.debrief(never))["found_object"]
check("never seen: weak, 'Never saw the object it looked for.' (a not_found has no object), the navigator's own reason in its row",
      f["verdict"] == "weak" and f["words"] == "Never saw the object it looked for." and f["at"] is None
      and f["evidence"][0]["words"] == "not_found: never seen (no fridge: never seen)", f)
lost = make([(10.0, "plan_kept", {"goal": [1.0, 0.0]}), (20.0, "reached", {"goal": [1.0, 0.0]}),
             (700.0, "found", {"status": "not_found", "why": "never seen"})], end="ended")
check("a run that reached its places but never saw its object: the headline is the object (the list ranks it first), not the places",
      D.debrief(lost)["headline"]["from"] == "found_object" and D.debrief(lost)["headline"]["words"] == "It ended. Never saw the object it looked for.")

# a search for several: what it found, one box listed twice counted once, and never "try 4" at the last of them
BOX = lambda i, kind, x, y: {"object": {"id": f"{kind}_{i}", "kind": kind, "x": x, "y": y, "n": 3, "confirmed": True}, "status": "reached", "why": None}
boxes = D.debrief(make([(94.6, "found", BOX(1, "yellow_cube", 2.8, 2.6)), (110.4, "found", BOX(2, "yellow_cube", 2.9, 2.5)),
                        (261.1, "found", BOX(1, "blue_cube", 4.0, -3.4)), (392.6, "found", BOX(1, "red_cube", -4.0, -3.4))], end="not_found"))
f = by_rule(boxes)["found_object"]
check("three boxes, one of them listed twice: held, 'Found 3 boxes: yellow, blue and red.', its rows all four looks", f["verdict"] == "held"
      and filled(f) == "Found 3 boxes: yellow, blue and red." and f["numbers"]["n"]["ev"] == [0, 1, 2, 3] and f["t"] == 392.6 and shaped(f), f)
check("and that is the headline: 'not found' is only that another one is missing", boxes["headline"]["words"] == f["words"] and boxes["headline"]["from"] == "found_object", boxes["headline"])
mugs = by_rule(D.debrief(make([(1.0, "found", BOX(1, "mug", 0, 0)), (2.0, "found", BOX(2, "mug", 2, 0)), (3.0, "found", BOX(1, "red_cube", 4, 0))])))["found_object"]
check("things of different kinds are named, two of a kind counted", filled(mugs) == "Found 3 things: mug (x2) and red box.", mugs["words"])

# ---- a rule that raises is its own result ----
bad = D.Rule("boom", 1, lambda rule, run, ctx: 1 / 0, ("events",), "raises")
D.RULES["boom"] = bad
try:
    out = D.debrief(point)
finally:
    del D.RULES["boom"]
check("a rule that raises is in how.failed, and the others still ran", out["how"]["failed"] == {"boom": "ZeroDivisionError: division by zero"}
      and out["how"]["ran"] == ["goals_reached", "refused_legs"], out["how"])

# ---- the analysis's fixtures: slices of real recordings ----
c = by_rule(D.debrief(sliced("edge_b11_r2")))
check("edge_b11_r2 (the stairwell's rim, then refusals, then trapped): ten places, none reached; ten refusals, for two reasons",
      filled(c["goals_reached"]) == "Reached 0 of the 10 places it set out for; 10 not reached." and filled(c["refused_legs"]) == "Refused 10 legs, for 2 reasons."
      and all(shaped(x) for x in c.values()), {k: filled(v) for k, v in c.items()})
c = by_rule(D.debrief(sliced("graze_b10b_r2")))
check("graze_b10b_r2: its one place reached, no refusal", c["goals_reached"]["words"] == "Reached the one place it set out for." and c["refused_legs"]["verdict"] == "held",
      {k: filled(v) for k, v in c.items()})
out = D.debrief(sliced("dock_b9_r2"))
check("dock_b9_r2 (3 s of a run, no goal in it): no claim", out["held"] == [] and out["weak"] == [], out["how"])

# ---- hazard_margin: the truth's closest approach to the scene's drops, against the profile's drop_lethal_m ----
STAIRS = {"id": "apartment", "hazards": [{"name": "stairs", "kind": "drop", "x0": -0.4, "x1": 0.0, "y0": -1.4, "y1": -0.7, "depth": 0.4}]}


def walked(ys, name="walk"):
    """A run whose truth walks x = -0.2 at each y (the stairs span y -1.4 to -0.7): 10 ticks a second."""
    recs = [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})]
    recs += [(round(0.1 * i, 3), "tick", {"belief": [-0.2, y, 0.0], "truth": [-0.2, y, 0.0], "tilt": None, "cmd": [0.2, 0.0], "depth": None, "t_src": 0.1 * i, "raw": {}})
             for i, y in enumerate(ys)]
    run = mcapio.new_run(f"duck/apartment/{name}", {"name": "duck", "radius": 0.083, "height": 0.272}, "apartment", "exploration", T0_NS, "writer")
    return A.Run([(0.0, "run", run)] + recs)


def judged(lethal=0.35, exact=True):
    return {"profile": {"error_budget": {"drop_lethal_m": lethal}}, "exact": exact, "why": "the profile the run was judged by, kept in the run", "path": None}


near = walked([0.0, -0.2, -0.4, -0.5, -0.45, -0.3, 0.0])         # 0.20 m from the stairs at its closest, inside 0.35 m once
h = by_rule(D.debrief(near, scene=STAIRS, scene_basis="recorded", judged=judged()))["hazard_margin"]
check("inside the planner's drop ring (0.20 m < 0.35 m): weak, the distance, the ring and how often, pinned at the closest moment",
      h["verdict"] == "weak" and filled(h) == "Came within 0.2 m of the stairs, inside the 0.35 m its planner keeps from a drop."
      and h["at"] == {"frame": "world", "p": [-0.2, -0.5]} and h["thresholds"]["drop_lethal_m"]["v"] == 0.35 and h["basis"] == "recorded"
      and h["evidence"][1]["words"].startswith("inside 0.35 m of a drop for"), h)
far = walked([1.0, 0.8, 0.6, 0.8])
h = by_rule(D.debrief(far, scene=STAIRS, scene_basis="recorded", judged=judged()))["hazard_margin"]
check("never inside it: held, its closest distance and the ring", h["verdict"] == "held"
      and filled(h) == "Kept 1.3 m from the stairs at its closest, outside the 0.35 m its planner keeps from a drop.", h)
out = D.debrief(near, scene=STAIRS, scene_basis="scene-unrecorded", judged=judged(exact=False))
h = next(c for c in out["facts"] if c["rule"] == "hazard_margin")
check("a profile that is not the one the run was judged by gives no verdict: the distance, as a fact, and no threshold; dashed (scene-unrecorded)",
      h["verdict"] is None and filled(h) == "Came within 0.2 m of the stairs at its closest." and h["thresholds"] == {} and h["basis"] == "scene-unrecorded"
      and h not in out["held"] + out["weak"], h)
check("and a fact is not the headline's pick", out["headline"]["from"] != "hazard_margin", out["headline"])
check("a judged profile with no drop_lethal_m (the NXT's, the EV3's): the distance, no verdict",
      next(c for c in D.debrief(near, scene=STAIRS, judged=judged(lethal=None))["facts"] if c["rule"] == "hazard_margin")["verdict"] is None)
twice = walked([0.0, -0.5, 0.0, -0.5, 0.0])
check("inside twice: the count is a number of its own, its rows the two spans", filled(by_rule(D.debrief(twice, scene=STAIRS, judged=judged()))["hazard_margin"])
      == "Came within 0.2 m of the stairs, inside the 0.35 m its planner keeps from a drop, 2 times.")
check("no truth (a real run): not applied, and says so", "no truth" in D.debrief(make([(1.0, "pace", {})]), scene=STAIRS, judged=judged())["how"]["not_applied"]["hazard_margin"])
check("a scene with no drop: not applied, and says so", D.debrief(near, scene={"id": "x", "hazards": []}, judged=judged())["how"]["not_applied"]["hazard_margin"] == "the run's scene has no drop")
check("no scene file: not applied, and says so", "no scene file" in D.debrief(near, judged=judged())["how"]["not_applied"]["hazard_margin"])

# ---- rooms_entered: in an exploration, which rooms the truth entered ----
ROOMS = {"id": "apartment", "rooms": [{"name": "kitchen", "x0": -4.0, "x1": -1.0, "y0": 0.5, "y1": 3.0}, {"name": "corridor", "x0": -1.0, "x1": 0.5, "y0": -3.0, "y1": 3.0},
                                      {"name": "office", "x0": 0.5, "x1": 4.0, "y0": -1.0, "y1": 1.0}]}
r = by_rule(D.debrief(walked([0.0, 0.5, 1.0]), scene=ROOMS, scene_basis="recorded"))["rooms_entered"]
check("an exploration that stayed in the corridor: weak, 1 of 3, the rooms never entered named, pinned at the first of them",
      r["verdict"] == "weak" and filled(r) == "Entered 1 of the 3 rooms; never the kitchen, office." and r["at"] == {"frame": "world", "p": [-2.5, 1.75]}
      and [x["words"] for x in r["evidence"]] == ["kitchen: never entered", "corridor: first entered at 0.0 s", "office: never entered"] and shaped(r), r)
tour = A.Run([(0.0, "run", mcapio.new_run("duck/apartment/tour", {"name": "duck", "radius": 0.083, "height": 0.272}, "apartment", "exploration", T0_NS, "writer")),
              (0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})]
             + [(t, "tick", {"belief": p, "truth": p, "tilt": None, "cmd": [0.2, 0.0], "depth": None, "t_src": t, "raw": {}})
                for t, p in ((0.0, [0.0, 0.0, 0.0]), (5.0, [-2.0, 1.0, 0.0]), (9.0, [1.0, 0.0, 0.0]))])
check("every room entered: held", by_rule(D.debrief(tour, scene=ROOMS))["rooms_entered"]["words"] == "Entered all {of} rooms.")
to_place = walked([0.0, 0.5], name="mc1")
to_place.run.update(kind="goal-run", goal_run={"id": 1, "name": "a point", "kind": "point"})
check("a run to a place (a goal run of kind point) is not judged by rooms: not applied",
      "not an exploration" in D.debrief(to_place, scene=ROOMS)["how"]["not_applied"]["rooms_entered"], D.debrief(to_place, scene=ROOMS)["how"]["not_applied"])
check("a scene with no rooms: not applied", D.debrief(walked([0.0]), scene={"id": "x"})["how"]["not_applied"]["rooms_entered"] == "the run's scene has no rooms")

# ---- the facts: belief_drift and stood_still (no profile key: no verdict), and analysis_clean ----
def ticked(rows):
    """A run of ticks (t, belief, truth, cmd)."""
    recs = [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})]
    recs += [(t, "tick", {"belief": b, "truth": tr, "tilt": None, "cmd": c, "depth": None, "t_src": t, "raw": {}}) for t, b, tr, c in rows]
    return A.Run([(0.0, "run", mcapio.new_run("duck/apartment/ticks", {"name": "duck", "radius": 0.083, "height": 0.272}, "apartment", "exploration", T0_NS, "writer"))] + recs)


drift = ticked([(0.0, [0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.2, 0.0]), (10.0, [1.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0]),
                (40.0, [2.0, 0.0, 0.0], [2.0, 0.1, 0.0], [0.0, 0.0]), (50.0, [3.0, 0.0, 0.0], [3.0, 0.2, 0.0], [0.2, 0.0])])
out = D.debrief(drift)
facts = {c["rule"]: c for c in out["facts"]}
check("belief_drift: the median early and late and the worst, in cm, as a fact with no verdict, pinned where it was worst",
      filled(facts["belief_drift"]) == "It knew where it was to within 20.0 cm: 0.0 cm off (median) in the first 20 s, 20.0 cm in the last."
      and facts["belief_drift"]["verdict"] is None and facts["belief_drift"]["at"] == {"frame": "world", "p": [3.0, 0.2]} and shaped(facts["belief_drift"]), facts.get("belief_drift"))
check("stood_still: the share of the run with no speed and no turn commanded (40 of 50 s), a fact",
      filled(facts["stood_still"]) == "Stood still for 80 % of the run, 40.0 s." and facts["stood_still"]["verdict"] is None, facts.get("stood_still"))
check("and neither is the headline's pick", out["headline"]["from"] not in ("belief_drift", "stood_still"), out["headline"])
ac = lambda answer: D.debrief(drift, findings=answer)
c = by_rule(ac({"available": True, "found": [], "ran": ["a", "b"], "not_applied": {}}))["analysis_clean"]
check("analysis_clean: nothing found and every detector ran: held", c["verdict"] == "held" and filled(c) == "The analysis found nothing; all 2 of its detectors ran.", c)
c = by_rule(ac({"available": True, "found": [], "ran": ["a"], "not_applied": {"b": "no depth"}}))["analysis_clean"]
check("nothing found, but a detector could not run: held, and says how many ran", filled(c) == "The analysis found nothing, but only 1 of its 2 detectors could run."
      and "b: could not run: no depth" in [r["words"] for r in c["evidence"]], c)
c = by_rule(ac({"available": True, "ran": ["a", "b"], "not_applied": {}, "found": [
    {"anomaly": "dithering", "severity": "minor", "detector": "a", "t": 1.0, "t_end": 2.0, "summary": "back and forth", "where": {}},
    {"anomaly": "fell", "severity": "major", "detector": "b", "t": 3.0, "t_end": 3.5, "summary": "", "where": {"truth": [1.0, 2.0]}}]}))["analysis_clean"]
check("two things found: weak, the worst severity named and pinned where it was", c["verdict"] == "weak" and filled(c) == "The analysis found 2 things, the worst major."
      and c["at"] == {"frame": "world", "p": [1.0, 2.0]} and shaped(c), c)
check("the analysis not readable: not applied, with its why", ac({"available": False, "why": "no layout"})["how"]["not_applied"]["analysis_clean"]
      == "the analysis could not be read on this run: no layout")

# ---- the NXT's: two MuJoCo challenge runs, whole ----
def nxt(name):
    return D.debrief(A.Run(mcapio.read(NXT / name, keep_raw=True)))


out = nxt("nxt-ch2-s4-refused")
c = by_rule(out)
check("NXT ch2 seed 4 (failed): its one place refused 'no path on the map' (the reason from the navigator's decision), one leg refused",
      c["goals_reached"]["words"] == "Did not reach the one place it set out for." and c["goals_reached"]["evidence"][0]["words"].endswith("refused: no path on the map")
      and c["refused_legs"]["words"] == "Refused one leg." and all(shaped(x) for x in c.values()), {k: filled(v) for k, v in c.items()})
check("its headline is the evaluator's verdict, then the claim", out["headline"]["words"] == "The evaluator failed it. Did not reach the one place it set out for."
      and out["headline"]["outcome"] == "fail", out["headline"])
check("how names the profile the run was judged by, as the run recorded it (path, checksum, version)",
      set(out["how"]["judged_by"] or {}) >= {"path", "checksum"} and out["how"]["judged_by"]["checksum"].startswith("sha256:"), out["how"]["judged_by"])
check("NXT ch2 seed 4: Try next run is the place not reached, then the map where it refused; Ready for a comparison and a map (a sim run, its "
      "profile and map recorded), the profile not looked up so nothing said of a change",
      [x["id"] for x in out["try"]] == ["rerun_missed", "check_map"] and out["ready"]["comparison"] == {"state": "yes", "missing": []}
      and out["ready"]["map"] == {"state": "yes", "missing": []}, (out["try"], out["ready"]))
changed = D.debrief(A.Run(mcapio.read(NXT / "nxt-ch2-s4-refused", keep_raw=True)), judged={"profile": {}, "path": "p", "why": "now", "exact": False})
check("... judged by a profile that has changed since: Try next run adds running it again, and a comparison is only partly ready",
      changed["try"][-1]["id"] == "same_profile" and changed["ready"]["comparison"]["state"] == "partly"
      and changed["ready"]["comparison"]["missing"] == ["the same profile (it has changed since the run)"], (changed["try"], changed["ready"]))
out = nxt("nxt-ch1-s5-reached")
check("NXT ch1 seed 5 (passed): its place reached, no refusal, and the headline says the evaluator passed it",
      [x["verdict"] for x in out["held"]] == ["held", "held"] and out["weak"] == []
      and out["headline"]["words"] == "The evaluator passed it. Reached the one place it set out for.", out["headline"])

# ---- the route ----
def body_run_scene(run_dir):
    """Whether the run recorded the scene file it ran in (evaluator_scene with a checksum)."""
    return bool((A.Run(mcapio.read(run_dir, keep_raw=True)).run.get("evaluator_scene") or {}).get("checksum"))



with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    run_dir = import_fixture(data, "explore9")
    (data / "scenes" / "apartment").mkdir(parents=True, exist_ok=True)
    shutil.copy(Path(__file__).resolve().parents[3] / "scenes" / "apartment" / "scene.json", data / "scenes" / "apartment" / "scene.json")
    key = keys.make_key("duck", "apartment", "explore9")
    live_run = "duck/apartment/live1"
    rec = mcapio.Recorder(keys.run_dir(data, live_run), run_record(live_run, started_at_ns=T0_NS + 10**12))
    rec.add(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})
    rec.add(1.0, "event", {"kind": "plan_kept", "text": "", "notable": True, "t_src": 1.0, "raw": {"goal": [1.0, 0.0]}})
    kept_run = "duck/apartment/kept1"
    raw = json.loads((Path(__file__).resolve().parents[3] / "robots" / "duck" / "profile.json").read_text())
    from runfile.profile import checksum
    rk = mcapio.Recorder(keys.run_dir(data, kept_run), {**run_record(kept_run, started_at_ns=T0_NS + 2 * 10**12),
                                                       "evaluator_profile": {"path": "/elsewhere/1.json", "checksum": checksum(raw), "version": 1},
                                                       "evaluator_profile_copy": {"checksum": checksum(raw), "variant": "sim", "profile": raw}})
    rk.add(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})
    rk.add(1.0, "end", {"verdict": "ended"})
    rk.close()
    cat = catalog(data)
    httpd, base = serve(cat, follow=True)
    try:
        def get(path):
            try:
                with urllib.request.urlopen(base + path, timeout=60) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())
        status, body = get(f"/api/v1/runs/{key}/debrief")
        claims = body.get("held", []) + body.get("weak", []) + body.get("facts", [])
        check("GET .../debrief of a finished run: 200, {available, headline, held, weak, facts, try, ready, how, track, belief_track}, its claims in the RFC's shape",
              status == 200 and set(body) == {"available", "headline", "held", "weak", "facts", "try", "ready", "how", "track", "belief_track"} and body["available"] is True
              and claims and all(shaped(x) for x in claims), (status, list(body)))
        bt = body.get("belief_track") or {}
        check("... and the belief's track beside it: [t, x, y] in time order in the world frame, thinned the same way",
              0 < len(bt.get("points", [])) <= server.TRACK_MAX and all(len(q) == 3 for q in bt["points"]) and bt["ticks"] >= len(bt["points"])
              and [q[0] for q in bt["points"]] == sorted(q[0] for q in bt["points"]), {k: (v if k != "points" else len(v)) for k, v in bt.items()})
        tr = body.get("track") or {}
        check("... and the map's track: the truth's path in the world frame, [t, x, y] in time order, at most 800 points of all the ticks with truth",
              0 < len(tr.get("points", [])) <= server.TRACK_MAX and all(len(q) == 3 for q in tr["points"]) and tr["ticks"] >= len(tr["points"])
              and [q[0] for q in tr["points"]] == sorted(q[0] for q in tr["points"]), {k: (v if k != "points" else len(v)) for k, v in tr.items()})
        check("explore9 over the route: the answer run_debrief gives for the run's own folder",
              json.dumps(body, sort_keys=True) == json.dumps(server.run_debrief(data, run_dir), sort_keys=True))
        mine = {c["rule"]: c for c in body["held"] + body["weak"] + body["facts"]}
        check("the route reads the data folder's scene file: rooms_entered and hazard_margin applied, dashed when the run did not record its scene",
              {"rooms_entered", "hazard_margin"} <= set(mine) and mine["hazard_margin"]["basis"] == ("recorded" if body_run_scene(run_dir) else "scene-unrecorded"),
              {k: (v["verdict"], v.get("basis")) for k, v in mine.items()})
        check("the route gives the analysis's own answer to analysis_clean, and the facts rules run on truth",
              {"analysis_clean", "belief_drift", "stood_still"} <= set(mine) and mine["belief_drift"]["verdict"] is None, sorted(mine))
        calls = []
        real_now = server._debrief_now
        server._debrief_now = lambda d, r: calls.append(r) or real_now(d, r)
        try:
            server._debriefs.clear()
            asked = {"key": key, "scene": "apartment"}
            first = server.run_debrief(data, run_dir, asked)
            again = server.run_debrief(data, run_dir, asked)
            check("a second ask of the same run is the kept answer: computed once", len(calls) == 1 and again == first, len(calls))
            mc = run_dir / "run.mcap"
            os.utime(mc, ns=(mc.stat().st_atime_ns, mc.stat().st_mtime_ns + 10**9))
            server.run_debrief(data, run_dir, asked)
            check("a run file that changed is read again", len(calls) == 2, len(calls))
            old = D.RULES["stood_still"]
            D.RULES["stood_still"] = D.Rule(old.id, old.version + 1, old.fn, old.needs, old.rule)
            try:
                server.run_debrief(data, run_dir, asked)
            finally:
                D.RULES["stood_still"] = old
            check("a new rule version is read again", len(calls) == 3, len(calls))
            sc = data / "scenes" / "apartment" / "scene.json"
            os.utime(sc, ns=(sc.stat().st_atime_ns, sc.stat().st_mtime_ns + 10**9))
            server.run_debrief(data, run_dir, asked)
            check("a rewritten scene file is read again", len(calls) == 4, len(calls))
        finally:
            server._debrief_now = real_now
        status, body = get(f"/api/v1/runs/{live_run}/debrief")
        check("a live run: 409, a debrief is of a finished run", status == 409 and "finished run" in body.get("error", ""), (status, body))
        status, body = get(f"/api/v1/runs/{kept_run}")
        check("a run that keeps its judged profile: the run route leaves the copy out (tens of KB, the readers' only), evaluator_profile stays",
              status == 200 and "evaluator_profile_copy" not in body and body.get("evaluator_profile", {}).get("checksum") == checksum(raw), (status, sorted(body)))
        check("and the store keeps it, for the analysis and the debrief to read", "evaluator_profile_copy" in cat.get(kept_run).data.run)
        status, body = get("/api/v1/runs/duck/apartment/no-such-run/debrief")
        check("no such run: 404", status == 404, (status, body))
    finally:
        httpd.shutdown()
        rec.close()

check.done()
