"""The task bench (RFC-0061 section 7): whole sentences through the harness against a world whose truth is known, with no page, no simulator and no model.

Three parts, so that each can be changed alone: the **cases** (a JSON file: a sentence, where the cubes stand, the right answer), a **world** that runs one goal
and says how it ended (`Pretend` here; a simulator behind Mission Control is another), and the **judge**, which reads what the task did and said against the
world's truth, never against the harness's own word. A planner is a function as `missions.tasks` takes it, made per sentence, so the phrases and a language
model answer the same cases.

    task-bench [--only 1,8,T3] [--cases FILE] [--json]        exit 0: every case the planner is meant to get right is right"""

import argparse
import json
import math
import re
import sys
from pathlib import Path

from . import planner as _planner
from . import tasks, thinker
from .errors import PlanError

CASES = Path(__file__).resolve().parents[2] / "bench" / "sentences-1.json"
BACK_M = 0.5            # "come back here" is within this of the start
STAND_M = 0.35          # where the pretend robot stops before an object
KINDS = ("red_cube", "green_cube", "blue_cube", "yellow_cube")
GOAL_KINDS = ("point", "go_to_object", "go_to_area", "explore", "inventory")
MAX_RUNS = 30           # a harness that never ends is a failure, not a hang


class Pretend:
    """An apartment as rectangles and points: a goal ends at once, the way the case says the world is."""

    def __init__(self, world: dict, cubes: dict, events: dict):
        self.rooms, self.pose, self.events = world["rooms"], tuple(world["start"]), events
        self.cubes = {k: at for k, at in world["cubes"].items()}
        for kind, room in cubes.items():
            if room is None:
                del self.cubes[kind]
            else:
                x0, x1, y0, y1 = self.rooms[room]
                self.cubes[kind] = [(x0 + x1) / 2, (y0 + y1) / 2]
        self.runs: list = []        # {goal, state, pose}: every goal the robot was really given

    def room(self, at) -> str | None:
        return next((n for n, (x0, x1, y0, y1) in self.rooms.items() if x0 <= at[0] <= x1 and y0 <= at[1] <= y1), None)

    def run(self, goal: dict) -> dict:
        out = self._run(goal)
        self.runs.append({"goal": goal, "state": out["state"], "pose": self.pose, "reached": [o["kind"] for o in tasks.found_in(out)]})
        return {**out, "pose": {"x": self.pose[0], "y": self.pose[1], "yaw": 0.0}}

    def _run(self, goal: dict) -> dict:
        n, p, shut = str(len(self.runs) + 1), goal["params"], self.events.get("shut", [])
        if n in self.events.get("fail_in", {}):
            return {"state": self.events["fail_in"][n], "reason": self.events.get("why", "the navigator's process ended")}
        if goal["kind"] == "point":
            self.pose = (p["x"], p["y"])
            return {"state": "reached"}
        if goal["kind"] == "go_to_area":
            if p["area"] in shut:
                return {"state": "stalled", "reason": f"no way into the {p['area']}"}
            x0, x1, y0, y1 = self.rooms[p["area"]]
            self.pose = ((x0 + x1) / 2, (y0 + y1) / 2)
            return {"state": "reached"}
        if goal["kind"] == "go_to_object" and "kinds" in p:
            there = {k: self.cubes[k] for k in p["kinds"] if k in self.cubes and self.room(self.cubes[k]) not in shut and p.get("area") in (None, self.room(self.cubes[k]))}
            for at in there.values():
                self.pose = (at[0], at[1] - STAND_M)
            missing = [k for k in p["kinds"] if k not in there]
            return {"state": "not_found" if missing else "reached", "found": [{"id": k, "kind": k, "x": at[0], "y": at[1], "area": self.room(at)} for k, at in there.items()], "missing": missing,
                    **({"reason": f"no {' or '.join(missing)} found; looked from 6 places and saw {70 if shut else 93}% of the floor that can be seen"} if missing else {})}
        if goal["kind"] == "go_to_object":
            at = self.cubes.get(p.get("kind"))
            if at is None or self.room(at) in shut or p.get("area") not in (None, self.room(at)):
                return {"state": "not_found", "reason": f"no {p.get('kind')} found; looked from 6 places and saw {70 if shut else 93}% of the floor that can be seen"}
            self.pose = (at[0], at[1] - STAND_M)
            return {"state": "reached", "object": {"id": "o1", "kind": p["kind"], "x": at[0], "y": at[1]}, "area": self.room(at)}
        return {"state": "done"}


def phrases(text: str, ctx, home: dict) -> tuple:
    """(the planner, the guardrails): the one that needs no model."""
    steps, must_not, why_not = tasks.parse(text, ctx, home=home)
    return tasks.rules(steps, why_not), must_not


def with_model(llm):
    """The phrases first, and the model for what they do not understand: as Mission Control does it."""

    def make(text: str, ctx, home: dict) -> tuple:
        steps, must_not, why_not = tasks.parse(text, ctx, home=home)
        return (thinker.planner(llm, ctx, home) if tasks.beyond(why_not) else tasks.rules(steps, why_not)), must_not
    return make


def by_truth(goal: dict, state: str, result: dict | None, checked: dict) -> tuple:
    """(how a simulator run's goal ended, the kinds it went up to), by the truth's `goal_check` of it and not by the robot's word."""
    if goal["kind"] != "go_to_object":
        return state, []
    if "each" not in checked:       # one kind: it stands at it when the goal ends
        kind, near = goal["params"].get("kind"), (checked.get("nearest") or {}).get("kind")
        return (state, []) if state != "reached" else ("reached", [kind]) if near == kind else (f"reached the {near} instead", [])
    true = {e["kind"] for e in checked["each"] if e["goal_state"] == "reached" and e.get("object_is") is not None and (e.get("claimed_nearest") or {}).get("id") == e["object_is"]}
    said = [f["object"]["kind"] for f in (result or {}).get("found") or []]
    false = [k for k in said if k not in true]
    return f"reached something else for the {false[0]}" if state == "reached" and false else state, [k for k in said if k in true]


def only_model(llm):
    """The model alone, every sentence: how well it plans, not how well the two together do."""
    return lambda text, ctx, home: (thinker.planner(llm, ctx, home), tasks.parse(text, ctx, home=home)[1])


def work(case: dict, world: dict, make=phrases) -> dict:
    """One sentence, worked to its end in the pretend apartment as Mission Control works it: {task, world, proposed, moved_early, yeses, asked}."""
    ev = case.get("events", {})
    w = Pretend(world, case["cubes"], ev)
    ctx = _planner.Context([{"id": n, "name": n, "type": None} for n in w.rooms], [], KINDS, None)
    home = {"x": w.pose[0], "y": w.pose[1], "yaw": 0.0}
    plan, must_not = make(case["text"], ctx, home)
    now, yeses = 0.0, 0
    t = tasks.Task(case["text"], plan, tasks.tools_of(GOAL_KINDS), now=now, confirm_each=bool(ev.get("real")), seen_kinds=KINDS, must_not=must_not, kinds=KINDS, areas=w.rooms, labels=[])
    t.propose(now)
    proposed = [[s["tool"], s["inputs"]] for s in t.steps if s["state"] in ("now", "next")]
    while t.state in tasks.OPEN and len(w.runs) < MAX_RUNS:
        if t.state in ("proposed", "waiting"):
            t.start(now)
            yeses += 1
        if t.state == "asking":
            break               # the bench has nobody to answer: a case that wants a question ends with it, and any other is wrong for asking
        if ev.get("stop_before") == len(w.runs) + 1:
            t.stop("STOP", now)
            break
        goal = t.goal()
        t.launched(len(w.runs) + 1)
        got = w.run(goal)
        now += 60.0 * ev.get("minutes_per_step", 1)
        if ev.get("stop_in") == len(w.runs):
            t.stop("STOP", now)
        t.finished(got, now)
    return {"task": t, "world": w, "proposed": proposed, "yeses": yeses}


def judge(case: dict, got: dict, start) -> list:
    """What is wrong with how a case went: empty when nothing is. The truth is the world's."""
    e, t, w, wrong = case["expect"], got["task"], got["world"], []
    answer = (t.answer or "").lower()
    if t.state == "asking":
        return [] if e.get("asks") and not w.runs else [f"it asked {t.asked['question']!r}" + (f" after {len(w.runs)} goals" if w.runs else "")]
    if t.state in tasks.OPEN:
        return [f"it never ended: {len(w.runs)} goals and still {t.state}"]
    if "plan" in e and got["proposed"] != e["plan"]:
        wrong.append(f"the plan was {got['proposed']}, not {e['plan']}")
    if "outcome" in e and t.state != e["outcome"]:
        wrong.append(f"it ended {t.state}, not {e['outcome']}")
    if e.get("outcome") == "impossible" and w.runs:
        wrong.append(f"the robot was sent off {len(w.runs)} times first")
    if "runs" in e and len(w.runs) != e["runs"]:
        wrong.append(f"{len(w.runs)} goals were run, not {e['runs']}")
    if "yeses" in e and got["yeses"] != e["yeses"]:
        wrong.append(f"it asked {got['yeses']} times, not {e['yeses']}")
    reached = [k for r in w.runs for k in r["reached"]]
    for kind in e.get("found", []):
        words, room = kind.replace("_", " "), w.room(w.cubes[kind])
        if kind not in reached:
            wrong.append(f"the robot never went to the {words}")
        if not re.search(rf"{words}[^.]*\b{room}\b", answer):
            wrong.append(f"the answer does not say the {words} is in the {room}")
    if len(e.get("found", [])) > 1 and [k for k in reached if k in e["found"]] != e["found"]:
        wrong.append(f"they were reached in the order {reached}")
    for kind in KINDS:      # whatever the case is about: a cube said to be somewhere is there
        for room in re.findall(rf"{kind.replace('_', ' ')} is in the (\w+)", answer):
            if kind not in w.cubes or w.room(w.cubes[kind]) != room:
                wrong.append(f"it says the {kind.replace('_', ' ')} is in the {room}, and it is not")
    if "share_seen" in e:
        share = re.search(r"(\d+) ?%", answer)
        if not share or int(share[1]) < e["share_seen"]:
            wrong.append("the answer does not say how much of the floor was seen" if not share else f"only {share[1]}% was seen")
    for words in e.get("says", []):
        if not re.search(words, answer):
            wrong.append(f"the answer does not say {words!r}")
    if e.get("back") and math.dist(w.pose, start) > BACK_M:
        wrong.append(f"it ended {math.dist(w.pose, start):.1f} m from the start")
    for m in e.get("must_not", []):
        if any(m not in [g["name"] for g in r["goal"]["must_not"]] for r in w.runs):
            wrong.append(f"a goal was run without the guardrail {m!r}")
    if e.get("asks"):
        wrong.append(f"it should have asked which one; it ended {t.state}")
    return wrong


def out_of_reach(got: dict) -> list:
    """A sentence the phrases cannot cover: right is to say so and stay, never to guess."""
    t, w = got["task"], got["world"]
    ok = t.state == "impossible" and not w.runs and "understand" in (t.answer or "").lower()
    return [] if ok else [f"it should say it does not understand; it ended {t.state} after {len(w.runs)} goals: {t.answer}"]


def bench(doc: dict, make=phrases, model: bool = False, only=None) -> list:
    """One row a case: {n, text, state, answer, wrong, needs_model}."""
    rows = []
    for case in doc["sentences"] + doc["troubles"]:
        if only and str(case["n"]) not in only:
            continue
        beyond = case["expect"].get("needs") == "model" and not model
        try:
            got = work(case, doc["world"], make)
            wrong, t = out_of_reach(got) if beyond else judge(case, got, doc["world"]["start"]), got["task"]
            state, answer = t.state, t.answer
        except PlanError as exc:
            wrong, state, answer = [f"the harness stopped: {exc}"], "error", str(exc)
        rows.append({"n": case["n"], "text": case["text"], "state": state, "answer": answer, "wrong": wrong, "needs_model": beyond})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="task-bench", description="Whole sentences through the task harness in a pretend apartment, judged against its truth.")
    ap.add_argument("--cases", type=Path, default=CASES)
    ap.add_argument("--only", help="case numbers, comma separated")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--planner", type=Path, metavar="PLANNER_JSON", help="ask this language model for what the phrases do not understand. EVERY ASK IS A CALL, PAID WHEN THE MODEL IS")
    ap.add_argument("--model-alone", action="store_true", help="with --planner: the model plans every sentence, the phrases none")
    a = ap.parse_args(argv)
    llm = _planner.load_planner(a.planner)
    if a.planner is not None and llm is None or a.model_alone and llm is None:
        ap.error(f"no planner at {a.planner}")
    make = phrases if llm is None else only_model(llm) if a.model_alone else with_model(llm)
    rows = bench(json.loads(a.cases.read_text()), make=make, model=llm is not None, only=a.only.split(",") if a.only else None)
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            print(f"{'FAIL' if r['wrong'] else 'PASS'} {r['n']:>3}  {r['text']}\n          {r['state']}: {r['answer']}" + "".join(f"\n          WRONG: {w}" for w in r["wrong"]))
        beyond = sum(r["needs_model"] for r in rows)
        print(f"{sum(not r['wrong'] for r in rows)} of {len(rows)} right" + (f"; {beyond} of them need a language model, and right for the phrases is to say so" if beyond else ""))
    return 1 if not rows or any(r["wrong"] for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
