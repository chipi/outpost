"""The loop with a user that is no robot (RFC-0064): a shopping list. What a robot's task does with it is tested in libs/missions, against the same loop.
Run: cd libs/harness && uv run python tests/test_loop.py"""

import ast
import sys
from pathlib import Path

import harness
from harness.errors import PlanError
from harness.loop import ASKS, REFUSALS, Loop

failures = []


def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail != "" and not cond else ""))
    if not cond:
        failures.append(name)


class Shopping(Loop):
    STOPPED, NO_STEP = "the shopping was stopped", "anything I can put on the list"

    def check(self, step):
        if step["tool"] not in self.tools:
            raise PlanError("bad_tool", f"there is no tool {step['tool']!r}")
        if set(step["inputs"]) != {"what"}:
            raise PlanError("bad_inputs", "add takes {what}")

    def say_all(self, ended):
        return " ".join(f"{s['inputs']['what']}: {s['result']['state']}." for s in ended if s["inputs"])


def says(*answers):
    """A planner that gives these answers in turn, then says it is done."""
    left = list(answers)
    seen = []

    def think(view):
        seen.append(view)
        out = left.pop(0) if left else {"next": {"report": "done", "answer": "All on the list."}}
        if isinstance(out, Exception):
            raise out
        return out
    think.seen = seen
    return think


def add(what, **more):
    return {"next": {"tool": "add", "inputs": {"what": what}, "say": f"add {what}"}, "why": f"you asked for {what}", **more}


def work(planner, **more):
    t = Shopping("milk and bread", planner, ["add"], now=0.0, **more)
    t.propose(0.0)
    if t.state == "proposed":
        t.start(0.0)
    n = 0
    while t.ready():
        n += 1
        t.launched(n)
        t.finished({"state": "done"}, 1.0)
    return t


t = work(says(add("milk", plan=[{"tool": "add", "inputs": {"what": "bread"}, "say": "add bread"}]), add("bread")))
ok("two steps, then the answer", t.state == "done" and [s["say"] for s in t.steps] == ["add milk", "add bread"] and t.answer == "All on the list.", t.to_json())
ok("every version of the plan is kept, with its reason", [v["why"] for v in t.versions][:2] == ["you asked for milk", "you asked for bread"], t.versions)
p = says(add("milk"))
work(p)
ok("the planner sees what came of each step, not what it hoped", p.seen[1]["steps"][0]["result"] == {"state": "done"}, p.seen[1])
t = work(says({"next": {"tool": "burn", "inputs": {}}}, add("milk")))
ok("a tool that is not offered is refused, and the planner may do better", t.state == "done" and t.steps[0]["result"]["state"] == "refused" and "burn" in t.steps[0]["result"]["reason"], t.steps)
t = work(says(*[{"next": {"tool": "burn", "inputs": {}}}] * 9))
ok("... but not for ever, and it says so in its user's words", t.state == "failed" and len(t.steps) == REFUSALS and "anything I can put on the list" in t.answer and "robot" not in t.answer, t.answer)
for odd in (None, [], 5, {"next": 5}, {"next": {"tool": ["add"], "inputs": 3}}, {"next": {"tool": "add", "inputs": None}}):
    t = work(says(*[odd] * 9))
    ok(f"a planner that answers {odd!r} ends the task, and nothing is thrown", t.state == "failed", t.to_json())
t = work(says(RuntimeError("boom")))
ok("a planner that falls over ends the task in words", t.state == "failed" and "boom" in t.answer, t.answer)
t = work(says(*[add("milk")] * 99), budget={"steps": 3})
ok("the budget ends it", t.state == "failed" and len([s for s in t.steps if "result" in s]) == 3 and "ran out of steps" in t.answer, t.answer)
t = Shopping("milk", says({"next": {"ask": "Which milk?", "options": ["whole", "oat"]}}, add("oat milk")), ["add"], now=0.0)
t.propose(0.0)
ok("a question waits for its answer", t.state == "asking" and t.asked["options"] == ["whole", "oat"])
t.reply("oat", 1.0)
ok("... and the planner has it", t.state == "proposed" and t.current()["inputs"] == {"what": "oat milk"} and t.questions == [{"question": "Which milk?", "answer": "oat"}])
t.start(1.0)
t.launched(1)
t.stop("you pressed STOP", 2.0)
ok("a STOP ends it", t.state == "stopped" and t.current() is None)
t.finished({"state": "done"}, 3.0)
t.take(add("bread"), 3.0)
ok("... and nothing that comes after it starts anything", t.state == "stopped" and len(t.steps) == 1)
t = Shopping("milk", says(add("milk")), ["add"], now=0.0)
t.propose(0.0)
t.start(0.0)
t.launched(1)
t.finished({"state": "cancelled"}, 1.0)
ok("a step that was cancelled ends the task, in its user's words", t.state == "stopped" and "the shopping was stopped" in t.answer, t.answer)
t = Shopping("milk", says(*[{"next": {"ask": "Which?"}}] * 20), ["add"], now=0.0)
t.propose(0.0)
n = 0
while t.state == "asking" and n < 20:
    n += 1
    t.reply("any", 0.0)
ok(f"at most {ASKS} questions", t.state == "failed" and n == ASKS, (t.state, n))
t = Shopping("milk", says(), ["add"], now=0.0, later=True)
t.propose(0.0)
ok("a slow planner is asked by the caller, not from inside", t.wants and t.planner.seen == [])
t.take(t.think(t.view(0.0)), 0.0)
ok("... and its answer is taken as any other", t.state == "done")

for f in sorted(Path(harness.__file__).parent.glob("*.py")):
    tree = ast.parse(f.read_text())
    names = {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and not n.level} | {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    ok(f"{f.name} imports only the standard library", names <= set(sys.stdlib_module_names), sorted(names))

# --- money: the thoughts and what the steps spent, towards one limit -----------------------------------------------------
def paid(cost, *whats):
    return says(*[{**add(w), "call": {"cost_usd": cost}} for w in whats], *[{"next": {"report": "done", "answer": "All."}, "call": {"cost_usd": cost}}])


t = work(paid(0.004, "milk", "bread"), by="m", budget={"usd": 0.5})
ok("every thought is counted", t.state == "done" and t.spent == {"usd": 0.012, "unpriced": 0, "unknown": False} and t.money_left() == 0.488, (t.state, t.spent))
t = work(paid(0.004, "milk", "bread"), by="m", budget={"usd": 0.015 - 0.004})
ok("... and none is asked for that would go over: it ends, and says what was done and why it stopped", t.state == "failed" and t.spent["usd"] == 0.008 and "spending limit of $0.01" in t.answer and "milk" in t.answer, (t.state, t.spent, t.answer))
t = work(paid(0.0, "milk", "bread"), by="m", budget={"usd": 0.0101})
ok("a free model never reaches it", t.state == "done" and t.spent["usd"] == 0.0, (t.state, t.spent))
t = work(paid(None, "milk"), by="m", budget={"usd": 0.5})
ok("a reply that names no price is counted at the assumed one, and said to be", t.spent == {"usd": 0.02, "unpriced": 2, "unknown": False}, t.spent)
asked = paid(0.004, "milk")
t = work(asked, by="m", budget={"usd": 0.0})
ok("nothing to spend: a model is never asked", t.state == "failed" and asked.seen == [] and t.steps == [], (t.state, t.answer))


def silent(view):
    raise PlanError("planner_failed", "the planner did not answer: TimeoutError")


t = work(silent, by="m", budget={"usd": 0.5})
ok("a call that brought no answer may still be billed: it is counted, as one with no price", t.state == "failed" and t.spent == {"usd": 0.01, "unpriced": 1, "unknown": False}, (t.state, t.spent))
t = work(paid(0.004, "milk", "bread"), by="m")
ok("with no limit it is counted and nothing ends", t.state == "done" and t.money_left() is None and t.spent["usd"] == 0.012, t.spent)

t = Shopping("milk and bread", says(add("milk"), add("bread")), ["add"], now=0.0, budget={"usd": 0.5})
t.propose(0.0)
t.start(0.0)
t.launched(1)
t.finished({"state": "done"}, 1.0, spend={"usd": 0.3, "unpriced": 1})
ok("what a step spent counts too", t.money_left() == 0.2 and t.spent["unpriced"] == 1 and t.state == "running", t.spent)
t.launched(2)
t.finished({"state": "done"}, 2.0, spend={})
ok("a step that does not say what it spent leaves nothing to spend, and the record says it is not known", t.money_left() == 0.0 and t.to_json()["spent"]["unknown"] is True, t.spent)
ok("... and a plan that needs no model still finishes", t.state == "done", (t.state, t.answer))

print(f"{'FAIL' if failures else 'PASS'} test_loop: {len(failures)} failed" + (f": {failures}" if failures else ""))
sys.exit(1 if failures else 0)
