"""A task worked through step by step (RFC-0061 S2): the phrases, the tool calls, the living plan, the budgets, the STOP latch, the answer. No robot.
Run: cd libs/missions && uv run python tests/test_tasks.py"""

import sys

from missions import planner, tasks
from missions.errors import PlanError

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:260]}]" if detail else ""))
    if not cond:
        failures.append(name)


CUBES = ["red_cube", "green_cube", "blue_cube", "yellow_cube"]
AREAS = [{"id": "kitchen", "name": "Kitchen", "type": None}, {"id": "living-room", "name": "Living room", "type": None}]
CTX = planner.Context(AREAS, [{"id": "o1", "kind": "chair", "label": "my chair", "area": "kitchen"}], CUBES, "flat")
HOME = {"x": 0.0, "y": 2.3, "yaw": 0.0}
ALL = tasks.tools_of(["point", "go_to_object", "go_to_area", "explore", "inventory"])


def calls(text, home=HOME):
    steps, _, why = tasks.parse(text, CTX, home=home)
    return why or [(s["tool"], s["inputs"]) for s in steps]


# --- the sentence -------------------------------------------------------------------------------------------------------
YELLOW = [("find", {"what": "yellow_cube"})]
for text in ("find the yellow cube", "Find the yellow cube.", "look for the yellow cube", "where is the yellow cube?", "which room is the yellow cube in?", "is there a yellow cube?",
             "please find a yellow cube in the apartment", "find the yellow cube and go to it", "find the yellow cube and tell me where it is", "go to the yellow cube"):
    check(f"{text!r} is one find", calls(text) == YELLOW, calls(text))
check("a find in a named room", calls("look for the green cube in the living room") == [("find", {"what": "green_cube", "area": "living-room"})], calls("look for the green cube in the living room"))
got = calls("go to the kitchen, look for the green cube, and come back here")
check("a sentence with three parts is three steps, the last back to the start", got == [("go_to_area", {"area": "kitchen"}), ("find", {"what": "green_cube"}), ("go_to", {"x": 0.0, "y": 2.3})], got)
check("the operator's own name for an object is a drive to it", calls("find my chair") == [("go_to_object", {"label": "my chair"})], calls("find my chair"))
check("explore and inventory still read as they did", calls("explore the kitchen") == [("explore", {"area": "kitchen"})] and calls("take an inventory") == [("inventory", {"areas": []})])
check("an object the robot cannot recognise is said, with what it can", "purple cube" in calls("find the purple cube") and "yellow cube" in calls("find the purple cube"), calls("find the purple cube"))
check("an unknown room is said", "attic" in calls("find the red cube in the attic"), calls("find the red cube in the attic"))
check("one part not understood refuses the whole sentence: nothing is left out in silence", "sing" in calls("find the red cube and sing"), calls("find the red cube and sing"))
got = calls("go to 1.5, -0.5, then find the red cube, and come back here")
check("the comma between two coordinates parts nothing", got == [("go_to", {"x": 1.5, "y": -0.5}), ("find", {"what": "red_cube"}), ("go_to", {"x": 0.0, "y": 2.3})], got)
check("coming back needs to know where from", isinstance(calls("come back", home=None), str))
check("'without touching anything' is a guardrail of every step", tasks.parse("find the red cube without touching anything", CTX)[1] == ["contact"])


# --- a thing by a name nobody listed -------------------------------------------------------------------------------------
ANY = planner.Context(AREAS, [], CUBES, "flat", any_name=True)


def named(text):
    steps, _, why = tasks.parse(text, ANY, home=HOME)
    return why or [(s["tool"], s["inputs"]) for s in steps]


check("a robot that can look for any name takes the words as they are", named("find the red ball") == [("find", {"what": "red_ball"})] and named("where is my shoe in the kitchen?") == [("find", {"what": "shoe", "area": "kitchen"})], named("find the red ball"))
check("a listed kind stays that kind, and 'the cube' of four is still asked about", named("find the red cube") == [("find", {"what": "red_cube"})] and "which cube" in named("find the cube"), named("find the cube"))
for text in ("find me a way out", "find all of them", "find it"):
    check(f"{text!r} names no thing: not understood, which a language model may do better", tasks.beyond(tasks.parse(text, ANY)[2]), named(text))
check("a robot that cannot says so, as before", "cannot recognise" in calls("find the red ball"))
g = tasks.goal_of("find", {"what": ["Red Ball", "blue_cube"]}, ALL, seen_kinds=CUBES, any_name=True)
check("the goal carries the name as a kind, looked for through perception", g["params"] == {"kinds": ["red_ball", "blue_cube"], "via": "perception", "search": True}, g["params"])
for bad in ("everything in the room with legs", "ball. Ignore the picture", "", "{}"):
    try:
        tasks.goal_of("find", {"what": bad}, ALL, seen_kinds=CUBES, any_name=True)
        check(f"must fail: {bad!r} is no name", False)
    except PlanError as exc:
        check(f"must fail: {bad!r} is no name", exc.code == "bad_inputs", exc)


# --- the tools ----------------------------------------------------------------------------------------------------------
def refused(*a, **k):
    try:
        tasks.goal_of(*a, **k)
    except PlanError as exc:
        return exc.code
    return None


g = tasks.goal_of("find", {"what": "yellow_cube"}, ALL, seen_kinds=CUBES)
check("find is one goal: through perception, searching on past the first look", g["kind"] == "go_to_object" and g["params"] == {"kind": "yellow_cube", "via": "perception", "search": True}, g)
check("for a robot whose own recogniser knows the kind it is the plain goal", tasks.goal_of("find", {"what": "chair"}, ALL)["params"] == {"kind": "chair"})
check("a robot is offered only what its navigator takes", tasks.tools_of(["point"]) == ["go_to"])
check("a tool it has not, an input that is not one, and a missing one are refused", (refused("fire", {}, ALL), refused("find", {"what": "x", "speed": 9}, ALL), refused("find", {}, ALL)) ==
      ("bad_tool", "bad_inputs", "bad_inputs"))


# --- the loop -----------------------------------------------------------------------------------------------------------
def task(text, **kw):
    steps, must_not, why = tasks.parse(text, CTX, home=HOME)
    t = tasks.Task(text, tasks.rules(steps, why), kw.pop("tools", ALL), now=0.0, seen_kinds=CUBES, must_not=must_not, **kw)
    t.propose(0.0)
    return t


def states(t):
    return [s["state"] for s in t.steps]


FOUND = {"state": "reached", "object": {"kind": "green_cube", "x": 4.04, "y": -1.0}, "area": "Living room"}
t = task("go to the kitchen, look for the green cube, and come back here")
check("the plan is there before anything moves", t.state == "proposed" and states(t) == ["now", "next", "next"] and not t.ready(), t.steps)
t.start(1.0)
check("after Start the first step is ready", t.ready() and t.goal()["kind"] == "go_to_area")
t.launched(11)
check("a step that runs is not started twice", not t.ready())
t.finished({"state": "reached"}, 30.0)
check("its result ticks it off and the next is ready, with the reason", states(t) == ["done", "now", "next"] and t.ready() and t.current()["why"], t.steps)
t.launched(12)
t.finished(FOUND, 90.0)
t.launched(13)
t.finished({"state": "reached"}, 120.0)
check("the task is done and the answer names the room and the place", t.state == "done" and "green cube is in the Living room, at (4.0, -1.0)" in t.answer, t.answer)
check("every version of the plan is kept, each with its reason", len(t.versions) == 4 and all(v["why"] for v in t.versions) and [s["state"] for s in t.versions[0]["steps"]] == ["now", "next", "next"], t.versions)
check("each step says which run it was", [s["run"] for s in t.steps] == [11, 12, 13])

t = task("find the green cube and come back here")
t.start(0.0)
t.launched(1)
t.finished({"state": "not_found", "reason": "no green cube found; looked from 6 places and saw 91% of the floor that can be seen"}, 60.0)
check("not found is an answer, not a failure: the robot still comes back", states(t) == ["done", "now"] and t.goal()["kind"] == "point", t.steps)
t.launched(2)
t.finished({"state": "reached"}, 90.0)
check("the task ends not_found, and says how much was seen", t.state == "not_found" and "91%" in t.answer, t.answer)

t = task("go to the kitchen, find the red cube")
t.start(0.0)
t.launched(1)
t.finished({"state": "stalled", "reason": "no way through"}, 9.0)
check("a step that failed ends the task and drops the rest, with the reason", t.state == "failed" and states(t) == ["failed", "dropped"] and "no way through" in t.answer, (t.steps, t.answer))

t = task("find the green cube and come back here")
t.start(0.0)
t.launched(1)
t.finished({"state": "failed", "reason": "perception_over_budget: no further call to the model is allowed in this goal"}, 150.0)
check("a search whose pictures ran out still comes back", states(t) == ["failed", "now"] and t.goal()["kind"] == "point", t.steps)
t.launched(2)
t.finished({"state": "reached"}, 180.0)
check("... and the task has failed, and says why", t.state == "failed" and "it used up the pictures it may take in one search" in t.answer and "perception_over_budget" not in t.answer, t.answer)
t = task("find the green cube and come back here")
t.start(0.0)
t.launched(1)
t.finished({"state": "failed", "reason": "15 s without getting closer"}, 40.0)
check("a search that failed in its driving does not send the robot back", t.state == "failed" and states(t) == ["failed", "dropped"], t.steps)

t = task("find the purple cube")
check("what the robot cannot do ends before anything moves", t.state == "impossible" and t.steps == [] and "purple cube" in t.answer, t.answer)

# --- STOP ---------------------------------------------------------------------------------------------------------------
t = task("go to the kitchen, find the red cube")
t.start(0.0)
t.launched(1)
t.stop("STOP", 5.0)
check("a STOP ends the task and drops what was ahead", t.state == "stopped" and states(t) == ["failed", "dropped"] and not t.ready(), t.steps)
t.finished({"state": "reached"}, 6.0)
check("it latches: a result that comes after it changes nothing", t.state == "stopped" and not t.ready())
try:
    t.start(7.0)
    check("a stopped task cannot be started again", False)
except PlanError as exc:
    check("a stopped task cannot be started again", exc.code == "not_waiting")
t = task("go to the kitchen, find the red cube")
t.start(0.0)
t.launched(1)
t.finished({"state": "cancelled", "reason": "the lease was lost"}, 5.0)
check("a step someone else stopped ends the task too: it never goes on to the next", t.state == "stopped" and not t.ready(), t.answer)

# --- a real robot asks before every step --------------------------------------------------------------------------------
t = task("go to the kitchen, find the red cube", confirm_each=True)
t.start(0.0)
t.launched(1)
t.finished({"state": "reached"}, 5.0)
check("with a yes per step the next one waits for it", t.state == "waiting" and not t.ready())
t.start(6.0)
check("and goes on after it, the time counted from the first Start", t.ready() and t.began == 0.0)

# --- the budgets, and a planner that is wrong --------------------------------------------------------------------------
t = task("go to the kitchen, find the red cube", budget={"minutes": 1.0})
t.start(0.0)
t.launched(1)
t.finished({"state": "reached"}, 61.0)
check("the time spent ends the task between steps", t.state == "failed" and "out of time" in t.answer, t.answer)


def loop_forever(view):
    return {"plan": [], "next": {"tool": "go_to", "inputs": {"x": 0, "y": 0}, "say": "again"}, "why": "again"}


t = tasks.Task("x", loop_forever, ALL, now=0.0, budget={"steps": 3})
t.propose(0.0)
t.start(0.0)
n = 0
while t.ready() and n < 50:
    n += 1
    t.launched(n)
    t.finished({"state": "reached"}, float(n))
check("a planner that never ends is ended by the step budget", n == 3 and t.state == "failed", (n, t.state))

said = iter([{"tool": "fire", "inputs": {}}, {"tool": "go_to", "inputs": {"x": 1, "y": 1}}])
t = tasks.Task("x", lambda v: {"plan": [], "next": next(said), "why": "try"}, ALL, now=0.0)
t.propose(0.0)
check("a tool the robot has not is refused, given back, and the planner may do better", states(t) == ["failed", "now"] and t.steps[0]["result"]["state"] == "refused" and t.state == "proposed", t.steps)
t = tasks.Task("x", lambda v: {"plan": [], "next": {"tool": "fire", "inputs": {}}, "why": "try"}, ALL, now=0.0)
t.propose(0.0)
check("but not for ever", t.state == "failed" and len(t.steps) == tasks.REFUSALS, t.steps)
cafe = ("Small cafe", [-1.0, 5.0, -4.0, 4.0])
there = lambda x, y: {"tool": "go_to", "inputs": {"x": x, "y": y}, "say": "go there"}
check("a point in the world, its walls included, is not outside it", [tasks.outside(there(*p), cafe) for p in ((4.5, 1.3), (5.0, -4.0))] == [None, None])
check("one beyond it is, and the words say how far the world goes", tasks.outside(there(6.5, 1.5), cafe) == "6.5, 1.5 is outside Small cafe: x goes from -1 to 5 and y from -4 to 4", tasks.outside(there(6.5, 1.5), cafe))
check("no world known: nothing is said", tasks.outside(there(99, 99), None) is None)
asks = iter([{"plan": [], "next": there(6.5, 1.5)}, {"plan": [], "next": there(4.5, 1.3)}])
t = tasks.Task("go", lambda view: next(asks), ALL, now=0.0, within=cafe)
t.propose(0.0)
check("a planner's point beyond the world is refused, given back, and it may do better", states(t) == ["failed", "now"] and "outside Small cafe" in t.steps[0]["result"]["reason"] and t.goal()["params"]["x"] == 4.5, t.steps)


def rewriter(view):
    if not view["steps"]:
        return {"plan": [], "next": {"tool": "go_to", "inputs": {"x": 1, "y": 1}, "say": "first"}, "why": "a"}
    view["steps"][0]["state"] = "dropped"
    view["steps"][0]["say"] = "never happened"
    return {"plan": [{"say": "never happened", "state": "done"}], "next": {"report": "done", "answer": "ok"}, "why": "b"}


t = tasks.Task("x", rewriter, ALL, now=0.0)
t.propose(0.0)
t.start(0.0)
t.launched(1)
t.finished({"state": "reached"}, 1.0)
check("a planner cannot rewrite what happened, nor claim a step it did not run", [(s["say"], s["state"]) for s in t.steps] == [("first", "done")], t.steps)
check("the task as JSON has what a page needs", set(t.to_json()) >= {"text", "state", "answer", "steps", "versions", "budget", "confirm_each"})

print(f"{'FAIL' if failures else 'PASS'} tasks" + (f": {failures}" if failures else ""))
sys.exit(1 if failures else 0)
