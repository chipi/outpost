"""The task bench (RFC-0061 section 7): the phrases get every sentence they are meant to, and the judge catches a planner that lies, guesses, wanders or never ends.
Run: cd libs/missions && uv run python tests/test_bench.py"""

import json
import sys

from missions import bench, tasks

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


DOC = json.loads(bench.CASES.read_text())
rows = bench.bench(DOC)
check("every sentence and every trouble ends as it is written that it should", len(rows) == 32 and not [r for r in rows if r["wrong"]], [(r["n"], r["wrong"]) for r in rows if r["wrong"]])
check("the three that need a language model are said not to be understood, and counted as such", [r["n"] for r in rows if r["needs_model"]] == [17, 18, 19])


def wrong(n, planner, must_not=()):
    """What the judge says of one case worked by another planner."""
    return " | ".join(bench.bench(DOC, make=lambda text, ctx, home: (planner, list(must_not)), model=True, only=[str(n)])[0]["wrong"])


def find(kind, **more):
    return {"plan": [], "next": {"tool": "find", "inputs": {"what": kind}, "say": "find it"}, "why": "w", **more}


def report(outcome, answer):
    return {"plan": [], "next": {"report": outcome, "answer": answer}, "why": "w"}


# a simulator run's end, by the truth's check of it (scripts/task_bench_sim.py): what the robot says it reached and did not is not reached
def ended(state, check, **params):
    found = check.pop("found", None)
    return bench.by_truth({"kind": "go_to_object", "params": params}, state, {"found": [{"object": {"kind": f}} for f in found]} if found is not None else None, check)


one = {"nearest": {"kind": "red_cube"}}
check("one cube: the thing it stands at by the truth", ended("reached", dict(one), kind="red_cube") == ("reached", ["red_cube"]) and ended("reached", dict(one), kind="blue_cube") == ("reached the red_cube instead", []))
check("one not found, and a goal that is no search, reached nothing", ended("not_found", dict(one), kind="red_cube") == ("not_found", []) and bench.by_truth({"kind": "point", "params": {}}, "reached", None, {}) == ("reached", []))
each = lambda kind, at, state="reached": {"kind": kind, "goal_state": state, "object_is": kind if state == "reached" else None, "claimed_nearest": {"id": at} if state == "reached" else None}  # noqa: E731
got = ended("reached", {"each": [each("red_cube", "red_cube"), each("green_cube", "green_cube")], "found": ["green_cube", "red_cube"]}, kinds=["red_cube", "green_cube"])
check("several kinds: each that truly stands where it said, in the order it went to them", got == ("reached", ["green_cube", "red_cube"]), got)
got = ended("reached", {"each": [each("red_cube", "red_cube"), each("green_cube", "blue_cube")], "found": ["green_cube", "red_cube"]}, kinds=["red_cube", "green_cube"])
check("... and one that stands at another thing is not reached", got == ("reached something else for the green_cube", ["red_cube"]), got)
got = ended("not_found", {"each": [each("red_cube", "red_cube"), each("green_cube", "", "not_found")], "found": ["red_cube"]}, kinds=["red_cube", "green_cube"])
check("... and a tour that missed one still reached the other", got == ("not_found", ["red_cube"]), got)
got = wrong(1, lambda v: report("done", "The yellow cube is in the kitchen."))
check("a planner that says it found the cube and never looked is caught", "never went to the yellow cube" in got, got)
got = wrong(1, lambda v: report("done", "The yellow cube is in the office.") if v["steps"] else find("yellow_cube"))
check("one that went there and names the wrong room is caught, against the world's truth", "in the office, and it is not" in got and "does not say the yellow cube is in the kitchen" in got, got)
got = wrong(8, lambda v: report("not_found", "I did not find it.") if v["steps"] else find("yellow_cube"))
check("a not found that does not say how much it saw is caught", "how much of the floor" in got, got)
got = wrong(10, lambda v: report("impossible", "I cannot recognise a purple cube.") if v["steps"] else find("red_cube"))
check("one that drives off first and says it cannot afterwards is caught", "sent off 1 times" in got, got)
got = wrong(16, lambda v: report("done", "The red cube is in the bath.") if v["steps"] else find("red_cube"))
check("one that loses 'without touching anything' is caught", "guardrail 'contact'" in got, got)
got = wrong(11, lambda v: report("done", "The red cube is in the kitchen.") if v["steps"] else find("red_cube"))
check("one that does not come back is caught", "m from the start" in got, got)
got = wrong(12, lambda v: report("done", "The red cube is in the kitchen. The blue cube is in the bedroom.") if len(v["steps"]) == 2 else find("red_cube" if v["steps"] else "blue_cube"))
check("the two in the wrong order are caught", "in the order" in got, got)
got = wrong(1, lambda v: find("yellow_cube"))
check("one that never ends is ended by the budget, and is caught", "it ended failed" in got, got)
got = wrong(17, lambda v: report("done", "There are three cubes."))
check("a wrong count is caught", "4|four" in got, got)
check("a model that answers one right passes: the bench is not only for the phrases", wrong(17, lambda v: report("done", "There are four cubes.")) == "")

CTX = bench._planner.Context([{"id": "kitchen", "name": "kitchen", "type": None}], [], bench.KINDS, None)
for text in ("bring me to the kitchen", "take me to the kitchen", "take an inventory"):
    check(f"{text!r} is not carrying", "carry" not in (tasks.parse(text, CTX)[2] or ""), tasks.parse(text, CTX))
for text in ("fetch the red cube", "get me the red cube", "take the red cube to the kitchen", "please carry the blue cube here"):
    check(f"{text!r} is said to be out of reach", "carry" in (tasks.parse(text, CTX)[2] or ""), tasks.parse(text, CTX))

print(f"test_bench: {len(failures)} failed: {failures}" if failures else "test_bench: all passed")
sys.exit(1 if failures else 0)
