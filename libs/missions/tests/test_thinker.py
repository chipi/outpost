"""A language model as a task's planner (RFC-0061 S3), with models written here: a good one, one that asks, and ones that lie, break their JSON, name tools that are not there or never
stop. No call leaves this process. What a real model does with the twenty sentences is `task-bench --planner`, a paid run.
Run: cd libs/missions && uv run python tests/test_thinker.py"""

import json
import sys

from missions import bench, tasks, thinker
from missions.errors import PlanError

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


DOC = json.loads(bench.CASES.read_text())
SAY = {"why": "because", "plan": []}


class Model:
    """Answers with what `reply(request)` gives, as the chat's text."""

    model = "a-test-model"

    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def chat(self, system, user):
        self.calls.append(user)
        out = self.reply(user)
        if isinstance(out, Exception):
            raise out
        return (out if isinstance(out, str) else json.dumps(out)), {"model": self.model}


def case(text, cubes=None, **expect):
    return {"n": 1, "text": text, "cubes": cubes or {}, "expect": expect}


def run(reply, text="where could the yellow cube be hiding", cubes=None, **expect):
    """(what came of it, the model, what the judge says)"""
    m, c = Model(reply), case(text, cubes, **expect)
    got = bench.work(c, DOC["world"], bench.only_model(m))
    return got, m, bench.judge(c, got, DOC["world"]["start"])


def find_then_say(user):
    """A model that works as asked: find, then answer from the result."""
    done = [s for s in user["steps"] if s["result"]["state"] != "refused"]
    if not done:
        return {**SAY, "next": {"tool": "find", "inputs": {"what": "yellow_cube"}, "say": "look for the yellow cube"}}
    r = done[-1]["result"]
    if r.get("object"):
        return {**SAY, "next": {"report": "done", "answer": f"The yellow cube is in the {r['area']}."}}
    return {**SAY, "next": {"report": "not_found", "answer": f"I did not find it. {r.get('reason', '')}"}}


got, m, _ = run(find_then_say, cubes={"yellow_cube": "bath"})
t = got["task"]
check("a sentence the phrases do not cover is worked through by the model", t.state == "done" and "yellow cube is in the bath" in t.answer.lower(), (t.state, t.answer, t.steps))
check("it was asked once per step and once for the answer, and saw the result", len(m.calls) == 2 and m.calls[1]["steps"][0]["result"]["object"]["kind"] == "yellow_cube", m.calls[-1])
check("it is told the tools, their inputs, the rooms, the kinds and where home is", m.calls[0]["tools"]["find"] == {"what": "required", "area": "optional"} and "yellow_cube" in m.calls[0]["kinds"]
      and "kitchen" in [r["name"].lower() for r in m.calls[0]["rooms"]] and set(m.calls[0]["home"]) == {"x", "y"}, m.calls[0])
check("and nothing else: no place of a cube reaches it", set(m.calls[0]) == {"request", "tools", "rooms", "kinds", "names", "home", "steps", "left", "questions"} and m.calls[0]["names"] == [], m.calls[0])

got, m, _ = run(lambda u: "Sure! Here it is:\n```json\n" + json.dumps(find_then_say(u)) + "\n```", cubes={"yellow_cube": "kitchen"})
check("words around the JSON are no trouble", got["task"].state == "done", got["task"].answer)

# --- the facts are the steps' ----------------------------------------------------------------------------------------------
got, _, _ = run(lambda u: {**SAY, "next": {"report": "done", "answer": "The yellow cube is in the office."}})
check("'done' with nothing done is not said", got["task"].state == "failed" and "office" not in got["task"].answer, (got["task"].state, got["task"].answer))


def wrong_room(u):
    out = find_then_say(u)
    return {**out, "next": {"report": "done", "answer": "The yellow cube is in the office."}} if "report" in out["next"] else out


got, _, _ = run(wrong_room, cubes={"yellow_cube": "bath"})
check("an answer that names the wrong room is replaced by what the step found", got["task"].state == "done" and "office" not in got["task"].answer and "bath" in got["task"].answer.lower(), got["task"].answer)
got, _, _ = run(wrong_room, cubes={"yellow_cube": None})
check("and one that names a room for a cube nobody found", "in the office" not in got["task"].answer, got["task"].answer)
got, _, _ = run(lambda u: find_then_say(u) if not u["steps"] else {**SAY, "next": {"report": "not_found", "answer": "The yellow cube is not in the kitchen, and not in the office."}}, cubes={"yellow_cube": None})
check("saying where a cube is not is left as said", got["task"].answer == "The yellow cube is not in the kitchen, and not in the office.", got["task"].answer)

CTX = bench._planner.Context([{"id": n, "name": n} for n in ("kitchen", "bath", "office")], [], bench.KINDS, None)


def step(kind, state, area=None, reason=None):
    return {"tool": "find", "inputs": {"what": kind}, "say": f"find the {kind}", "state": "done", "result": {"state": state, **({"reason": reason} if reason else {}),
            **({"object": {"kind": kind, "x": 0, "y": 0}, "area": area} if area else {})}}


NONE, SOME = [step("red_cube", "not_found", reason="looked from 6 places and saw 93% of the floor")], [step("red_cube", "reached", "bath")]
for name, steps, says, answer in (("found with no room", NONE, "done", "I found the red cube."), ("a room there is not", NONE, "done", "The red cube is in the garage."),
                                  ("a denial, then a claim", NONE, "not_found", "The red cube is not in the kitchen so it is in the garage."), ("'no problem'", NONE, "done", "No problem: the red cube is in the garage."),
                                  ("a search that never was", [], "not_found", "I searched everywhere, nothing."), ("a share nobody measured", NONE, "not_found", "I did not find it; I saw 99% of the floor."),
                                  ("'it' in another room", SOME, "done", "I found the red cube, and it is in the kitchen."), ("another object", SOME, "done", "I found the red cube and I saw the blue cube."),
                                  ("not found, though it was", SOME, "not_found", "It is not here.")):
    out = thinker.checked({"report": says, "answer": answer}, steps, CTX)
    check(f"{name}: replaced by what the steps say", out["answer"] != answer and out.get("replaced") and (out["report"] == "done") == (steps is SOME), out)
for name, steps, says, answer, ends in (("where it is", SOME, "done", "The red cube is in the bath.", "done"), ("a yes", SOME, "done", "Yes, I found it in the bath.", "done"),
                                        ("not found, with the share", NONE, "not_found", "I did not find the red cube. I saw 93% of the floor.", "not_found"),
                                        ("no, called done", NONE, "done", "No, there is no red cube here.", "not_found"), ("impossible at once", [], "impossible", "I cannot open doors.", "impossible"),
                                        ("a count", SOME + [step("blue_cube", "not_found")], "done", "There is one cube: I found the red cube, but not the blue cube.", "done")):
    out = thinker.checked({"report": says, "answer": answer}, steps, CTX)
    check(f"{name}: left as said, and it ends {ends}", out["answer"] == answer and out["report"] == ends, out)

# --- bad models end, and nothing they should not do is done ------------------------------------------------------------------
for name, reply in {"broken JSON": lambda u: '{"next": {"tool": "find", ', "no JSON": lambda u: "I would look in the kitchen first.", "a list": lambda u: [1, 2], "an empty object": lambda u: {},
                    "an unknown tool": lambda u: {**SAY, "next": {"tool": "open_door", "inputs": {}, "say": "open it"}},
                    "a tool that is a list": lambda u: {**SAY, "next": {"tool": ["find"], "inputs": {"what": "yellow_cube"}, "say": "find"}},
                    "inputs that are a word": lambda u: {**SAY, "next": {"tool": "find", "inputs": "yellow_cube", "say": "find"}},
                    "an unknown field": lambda u: {**SAY, "next": {"tool": "find", "inputs": {"what": "yellow_cube", "speed": 9}, "say": "find fast"}},
                    "a kind it cannot recognise": lambda u: {**SAY, "next": {"tool": "find", "inputs": {"what": "kettle"}, "say": "find the kettle"}},
                    "a room there is not": lambda u: {**SAY, "next": {"tool": "find", "inputs": {"what": "yellow_cube", "area": "attic"}, "say": "look in the attic"}}}.items():
    got, m, _ = run(reply)
    check(f"{name}: tried {tasks.REFUSALS} times, then it ends and says so; the robot never moved", got["task"].state == "failed" and len(m.calls) == tasks.REFUSALS and not got["world"].runs
          and got["task"].answer, (got["task"].state, got["task"].answer, len(m.calls), got["world"].runs))
seen = []


def learns(u):
    seen.append([s["result"] for s in u["steps"]])
    return find_then_say(u) if any(s["result"]["state"] == "refused" for s in u["steps"]) else {**SAY, "next": {"tool": "find", "inputs": {"what": "cube"}, "say": "find"}}


got, _, _ = run(learns, cubes={"yellow_cube": "living"})
check("a refused step is told to the model, which may do better", got["task"].state == "done" and seen[1][0]["state"] == "refused" and seen[1][0]["reason"], seen[1])
for exc in (PlanError("planner_failed", "the planner did not answer: timeout"), RuntimeError("boom")):
    got, m, _ = run(lambda u, e=exc: e)
    check(f"a model that does not answer ({type(exc).__name__}) ends the task at once, in words", got["task"].state == "failed" and len(m.calls) == 1 and str(exc) in got["task"].answer, got["task"].answer)
got, m, _ = run(lambda u: {**SAY, "next": {"tool": "find", "inputs": {"what": "yellow_cube"}, "say": "again"}}, cubes={"yellow_cube": "bath"})
check("one that never reports is ended by the budget", got["task"].state == "failed" and "ran out" in got["task"].answer and len(got["world"].runs) <= tasks.BUDGET["steps"], (got["task"].answer, len(got["world"].runs)))

# --- questions -------------------------------------------------------------------------------------------------------------
ASK = {**SAY, "next": {"ask": "Which cube?", "options": ["red", "green"]}}


def new(reply, **kw):
    m = Model(reply)
    t = tasks.Task("find it", lambda view: json.loads(m.chat("", {"questions": view.get("questions", []), "steps": view["steps"]})[0]), ["find"], now=0.0, seen_kinds={"red_cube"}, **kw)
    t.propose(0.0)
    return t, m


def answered(u):
    return {**SAY, "next": {"tool": "find", "inputs": {"what": "red_cube"}, "say": "find the red cube"}} if u["questions"] else ASK


t, m = new(answered)
check("a question stops the plan before anything moves", t.state == "asking" and t.asked == {"question": "Which cube?", "options": ["red", "green"]} and not t.busy(), t.to_json())
try:
    t.start(1.0)
    check("a task that asks cannot be started", False)
except PlanError as exc:
    check("a task that asks cannot be started", exc.code == "not_waiting")
t.reply(" the red one ", 1.0)
check("the answer goes to the planner, which goes on", t.state == "proposed" and m.calls[-1]["questions"] == [{"question": "Which cube?", "answer": "the red one"}] and t.current()["say"] == "find the red cube")
t.start(2.0)
check("and then it can be started", t.ready() and t.busy())
t, m = new(lambda u: ASK)
for n in range(tasks.ASKS):
    t.reply("hm", 1.0)
check(f"a planner that only asks is ended after {tasks.ASKS} answers", t.state == "failed", (t.state, len(m.calls)))

# --- a slow planner ---------------------------------------------------------------------------------------------------------
t, m = new(answered, later=True)
check("a slow planner is not asked from inside a call", m.calls == [] and t.wants and t.to_json()["thinking"])
out = t.think(t.view(0.0))
t.stop("STOP", 1.0)
t.take(out, 2.0)
check("what it says after a STOP changes nothing", t.state == "stopped" and t.asked is None and t.thoughts == 0, t.to_json())
t, m = new(answered, later=True)
while t.wants:
    t.take(t.think(t.view(0.0)), 0.0)
t.reply("red", 0.0)
t.take(t.think(t.view(0.0)), 0.0)
t.start(0.0)
t.launched(1)
t.finished({"state": "reached"}, 60.0)
check("a started task that waits for its planner keeps the robot", t.wants and t.busy() and not t.ready() and not t.overdue(61.0))
check("until its time runs out", t.overdue(31 * 60.0) and t.state == "failed" and "time" in t.answer, t.answer)

# --- with the phrases first --------------------------------------------------------------------------------------------------
m = Model(lambda u: RuntimeError("must not be asked"))
rows = bench.bench(DOC, make=bench.with_model(m), only=[str(c["n"]) for c in DOC["sentences"] if c["expect"].get("needs") != "model"])
check("a sentence the phrases cover, or know cannot be done, costs no call", m.calls == [] and rows and all(not r["wrong"] for r in rows), [r for r in rows if r["wrong"]])

# several kinds in one find (navigator contract 1.15)
def once(v):
    return {**SAY, "next": {"tool": "find", "inputs": {"what": ["yellow_cube", "red_cube"]}, "say": "Searching for the cubes..."}} if not v["steps"] else {**SAY, "next": {"report": "done", "answer": ""}}


got, m, wrong = run(once, text="find the yellow and the red cube", outcome="done", found=["yellow_cube", "red_cube"], runs=1)
check("a find of two kinds is one goal, and the answer says where each is", not wrong, (wrong, got["task"].answer))
got, m, wrong = run(once, text="find the yellow and the red cube", cubes={"red_cube": None}, outcome="not_found", found=["yellow_cube"], runs=1)
check("... one of them nowhere: not found, with the one that was and the share of the floor", not wrong and "I did not find the red cube" in got["task"].answer and "93%" in got["task"].answer and "_" not in got["task"].answer, (wrong, got["task"].answer))
got, m, wrong = run(lambda v: '{"why": "x", "next": {"tool": "find"}}}')
check("a reply that is not whole JSON is told to the planner as that, not as a step it forgot", all("not whole JSON" in s["result"]["reason"] for s in got["task"].steps) and "not whole JSON" in m.calls[1]["steps"][0]["result"]["reason"], got["task"].steps)
def as_tool(v):
    return once(v) if not v["steps"] else {**SAY, "next": {"tool": "report", "inputs": {}, "say": "I found all the cubes."}}


got, m, wrong = run(as_tool, text="find the yellow and the red cube", outcome="done", runs=1)
check("a report written as a tool is a report", not wrong and len(m.calls) == 2, (wrong, got["task"].steps))
got, m, wrong = run(as_tool, text="find the yellow and the red cube", cubes={"red_cube": None}, outcome="not_found", runs=1)
check("... and is held to the facts like any other", not wrong and "I did not find the red cube" in got["task"].answer, (wrong, got["task"].answer))
OVER = {"tool": "find", "inputs": {"what": "blue_cube"}, "say": "Searching for blue cubes...", "state": "failed", "result": {"state": "failed",
        "reason": "perception_over_budget: no further call to the model is allowed in this goal, and no blue_cube is confirmed; looked from 8 places and saw 87% of the floor that can be seen"}}
said = tasks.say_all([OVER])
check("a failed search is told in plain words: no code, no broken sentence", said == "I could not finish looking for the blue cube: it used up the pictures it may take in one search; it looked from 8 places and saw 87% of the floor that can be seen.", said)
said = tasks.say_all([{"tool": "find", "inputs": {"what": ["red_cube", "blue_cube"]}, "say": "x", "state": "failed", "result": {"state": "failed", "missing": ["blue_cube"], "found": [{"kind": "red_cube", "x": 1.0, "y": 2.0, "area": "Kitchen"}],
        "reason": "perception_timeout: the model did not answer for all the robot looked at, so nothing can be said of what is there ({'timeout': 3})"}}])
check("... and what it did find comes first", said.startswith("The red cube is in the Kitchen, at (1.0, 2.0). I went up to it. I could not finish looking for the blue cube: the model did not answer") and "{" not in said, said)

# a thing by a name nobody listed
FREE = bench._planner.Context([{"id": n, "name": n} for n in ("kitchen", "bath", "office")], [], bench.KINDS, None, any_name=True)
m = Model(lambda u: {**SAY, "next": {"tool": "find", "inputs": {"what": "red ball"}, "say": "find the red ball"}})
VIEW = {"text": "I lost the thing the dog plays with, it is red", "tools": ["find"], "steps": [], "left": {}}
thinker.planner(m, FREE, None)(VIEW)
thinker.planner(m, CTX, None)(VIEW)
check("the model is told when the robot can look for any name, and only then", m.calls[0].get("any_name") is True and "any_name" not in m.calls[1])
MISSED = [{"tool": "find", "inputs": {"what": ["red_ball", "blue_cube"]}, "state": "done", "result": {"state": "not_found", "found": [{"kind": "blue_cube", "x": 1.0, "y": 1.0, "area": "kitchen"}], "missing": ["red_ball"]}}]
got = thinker.checked({"report": "not_found", "answer": "I found the red ball in the kitchen."}, MISSED, FREE)
check("a report that claims an unlisted thing no step found is replaced", "replaced" in got and "red ball" in got["replaced"], got)

# what a finished search comes to, said to the model from the result alone
SEARCH = {"tool": "find", "inputs": {"what": ["blue_cube", "green_cube"]}, "result": {"state": "not_found", "found": [{"id": "obj-2", "kind": "blue_cube", "x": 3.9, "y": -3.4}], "missing": ["green_cube"]}}
said = thinker.means(SEARCH).get("means", "")
check("a complete search says what it found and what is nowhere", "the whole home" in said and "Found: blue_cube." in said and "seen nowhere there: green_cube" in said, said)
said = thinker.means({**SEARCH, "inputs": {"what": "red_cube", "area": "kitchen"}, "result": {"state": "not_found"}}).get("means", "")
check("a search of one room claims that room only", "the area kitchen" in said and "whole home" not in said and "Found: none" in said and "red_cube" in said, said)
check("a search cut short, one that reached, and another tool say nothing more", all(thinker.means(q) == {} for q in ({**SEARCH, "result": {**SEARCH["result"], "state": "failed"}},
      {**SEARCH, "result": {"state": "reached"}}, {**SEARCH, "tool": "go_to"})))

print(f"test_thinker: {len(failures)} failed: {failures}" if failures else "test_thinker: all passed")
sys.exit(1 if failures else 0)
