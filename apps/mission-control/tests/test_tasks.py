"""Tasks in Mission Control and from the command line (RFC-0061 S2), on the fake robot: the plan before anything moves, each step an ordinary goal run, the
next step carrying on without a placement, STOP latching the whole task, a real robot asked before every step, a restart, the store's new table.
Run: cd apps/mission-control && uv run python tests/test_tasks.py"""

import contextlib
import io
import json
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

from common import Clock, check, finish, make_mc, robot_file, run_for

from mission_control import do
from mission_control.api import serve
from mission_control.errors import ApiError
from mission_control.store import SCHEMA_VERSION, Store

KITCHEN = [[2.0, 0.5], [3.9, 0.5], [3.9, 2.9], [2.0, 2.9]]


def boot(state_dir=None, *files):
    clock = Clock()
    mc = make_mc(clock, *files, state_dir=state_dir)
    if not mc.sites.list():
        mc.sites.create("Home", "apartment")
        mc.assign_site("fake-1", "home")
        mc.sites.create_area("home", "Kitchen", "kitchen", KITCHEN)
    run_for(mc, clock, 0.3)
    return mc, clock


def new(mc, text, **kw):
    return mc.tasks.create({"text": text, "robot": "fake-1", **kw}, "tester", False)


def refusal(fn, *a, **k):
    try:
        fn(*a, **k)
    except ApiError as exc:
        return exc.code
    return None


def until_end(mc, clock, tid, seconds=900.0):
    run_for(mc, clock, seconds, until=lambda: mc.tasks.get(tid)["ended_at"] is not None)
    return mc.tasks.get(tid)


# --- a search for several kinds: what the navigator says of each, with the room it is in ---------------------------------
from types import SimpleNamespace as NS  # noqa: E402

from mission_control.goals import capability_refusal  # noqa: E402
from mission_control.tasks import Tasks  # noqa: E402

rooms = NS(rooms=[("Flat", [[0, 0], [9, 0], [9, 9], [0, 9]]), ("Kitchen", KITCHEN)])
spot = {"id": "o1", "kind": "red_cube", "x": 3.0, "y": 1.0, "label": None}
said = Tasks._facts(NS(_place=Tasks._place), rooms, None, {"state": "not_found", "reason": "no blue cube found", "progress": None,
                    "result": {"found": [{"object": spot, "stand": None}], "missing": ["blue_cube"], "seen_share": 0.9, "seen_but": {}}})
check("each object found is told with the smallest room it is in, and what was not found", said["found"] == [{"id": "o1", "kind": "red_cube", "x": 3.0, "y": 1.0, "area": "Kitchen"}] and said["missing"] == ["blue_cube"], said)
one = Tasks._facts(NS(_place=Tasks._place), rooms, None, {"state": "reached", "reason": None, "progress": None, "result": {"object": spot}})
check("one object is told as before", one == {"state": "reached", "object": {"id": "o1", "kind": "red_cube", "x": 3.0, "y": 1.0}, "area": "Kitchen"}, one)
caps = {"navigator": {"goal_kinds": ["go_to_object"]}, "recognisers": [{"interface": "perception", "kinds": ["red_cube"]}]}
both = {"kind": "go_to_object", "params": {"kinds": ["red_cube", "blue_cube"], "via": "perception", "search": True}}
check("a robot that cannot recognise one of the kinds is refused the search, and which is said", "blue_cube" in (capability_refusal(caps, both, [], has_site=True) or ""), capability_refusal(caps, both, [], has_site=True))
free = {**caps, "recognisers": [{**caps["recognisers"][0], "any_name": True}]}
check("one that looks for any name takes it", capability_refusal(free, both, [], has_site=True) is None, capability_refusal(free, both, [], has_site=True))

# --- one Start, the whole plan ------------------------------------------------------------------------------------------
mc, clock = boot()
t = new(mc, "go to the kitchen, find the plant and come back here")
check("the plan is shown and nothing runs", t["state"] == "proposed" and [s["say"] for s in t["steps"]] == ["go to the Kitchen", "find the plant", "come back to where I started"]
      and mc.list_runs() == [], t["steps"])
run_for(mc, clock, 2.0)
check("nor does time start it", mc.tasks.get(t["id"])["state"] == "proposed" and mc.list_runs() == [])
mc.tasks.start(t["id"], False)
run_for(mc, clock, 1.0)
now = mc.tasks.get(t["id"])
check("Start runs the first step as an ordinary goal run, which the step names", now["steps"][0]["state"] == "now" and mc.get_run(now["steps"][0]["run"])["goal"]["kind"] == "go_to_area", now["steps"][0])
check("another goal is refused while the task has the robot", refusal(mc.run_adhoc, {"goal": {"kind": "point", "params": {"x": 1, "y": 0}}, "robots": ["fake-1"]}) == "robot_busy")
check("and so is another task", refusal(new, mc, "find the desk") == "robot_busy")
end = until_end(mc, clock, t["id"])
runs = [s.get("run") for s in end["steps"]]
check("it runs to its end on one Start", end["state"] == "done" and [s["state"] for s in end["steps"]] == ["done"] * 3, (end["state"], end["answer"], end["steps"]))
check("three goal runs, one per step, in order", None not in runs and runs == sorted(set(runs)) and len(mc.list_runs()) == 3, runs)
check("the answer says where the plant is, from what the robot reported", "plant is" in end["answer"], end["answer"])
check("a version of the plan per step, each with a reason", len(end["versions"]) == 4 and all(v["why"] for v in end["versions"]))
check("the robot is free again", refusal(new, mc, "find the desk") is None)

# --- what it cannot do -----------------------------------------------------------------------------------------------------
t = new(mc, "find the unicorn")
check("an object the robot cannot recognise: impossible, said, nothing moved", t["state"] == "impossible" and "unicorn" in t["answer"] and refusal(mc.tasks.start, t["id"], False) == "task_ended", t["answer"])
check("a field the API does not know is refused (no way to ask for an unattended real run)", refusal(mc.tasks.create, {"text": "find the desk", "robot": "fake-1", "confirm_each": False}, "x", False) == "invalid")

# --- STOP -------------------------------------------------------------------------------------------------------------------
for how in ("the robot's STOP", "STOP ALL", "the task's stop", "a cancel of the step's run"):
    mc, clock = boot()
    t = new(mc, "go to the kitchen, find the plant")
    mc.tasks.start(t["id"], False)
    run_for(mc, clock, 1.0)
    run = mc.tasks.get(t["id"])["steps"][0]["run"]
    {"the robot's STOP": lambda: mc.stop("fake-1"), "STOP ALL": lambda: mc.stop_all(), "the task's stop": lambda: mc.tasks.stop(t["id"], "x"),
     "a cancel of the step's run": lambda: mc.cancel_run(run)}[how]()
    run_for(mc, clock, 30.0)
    end = mc.tasks.get(t["id"])
    check(f"{how} ends the task, and the next step never starts", end["state"] == "stopped" and [s["state"] for s in end["steps"]] == ["failed", "dropped"] and len(mc.list_runs()) == 1
          and mc.get_run(run)["state"] == "cancelled", (end["state"], [s["state"] for s in end["steps"]], len(mc.list_runs())))
    check("... and it cannot be started again", refusal(mc.tasks.start, t["id"], False) == "task_ended")

mc, clock = boot()
t = new(mc, "go to the kitchen, find the plant")
mc.tasks.start(t["id"], False)
mc.stop("fake-1")
run_for(mc, clock, 30.0)
check("a STOP between Start and the first tick: no goal ever runs", mc.tasks.get(t["id"])["state"] == "stopped" and mc.list_runs() == [], mc.tasks.get(t["id"])["steps"])

# --- carrying on, and placing only once -----------------------------------------------------------------------------------
mc, clock = boot()
placed, sent, nav = [], [], mc.robots["fake-1"].navigator
nav.place = lambda pose: placed.append(pose) or {"state": "placed", "pose": pose}
nav.placement = lambda: {"state": "placed"}
start = nav.goal_start
nav.goal_start = lambda spec: sent.append(spec.get("start_pose")) or start(spec)
t = new(mc, "go to the kitchen and come back here", start_pose={"x": 0.5, "y": 0.0, "yaw": 0.0})
mc.tasks.start(t["id"], False)
end = until_end(mc, clock, t["id"])
check("the first step places the robot, the second does not", end["state"] == "done" and placed == [{"x": 0.5, "y": 0.0, "yaw": 0.0}] and len(sent) == 2, (end["state"], end["answer"], placed, sent))
check("the second starts from where the robot believes it is", len(sent) == 2 and sent[1] == end["steps"][0]["result"]["pose"] and sent[1] != sent[0], sent)

# --- a robot that runs real is asked before every step -----------------------------------------------------------------------
mc, clock = boot()
mc._real = lambda rt, target: True
t = new(mc, "go to the kitchen, find the plant")
mc.tasks.start(t["id"], False, {"step": 1})
end = until_end(mc, clock, t["id"])
check("a step is held to the simulator-first rule as any goal is: not rehearsed, not run on a real robot", end["state"] == "failed" and "simulator-first" in end["answer"], end["answer"])
mc._rehearsal = lambda *a: None         # from here, as if each step had passed in the simulator
t = new(mc, "go to the kitchen, find the plant")
mc.tasks.start(t["id"], False, {"step": 1})
run_for(mc, clock, 300.0, until=lambda: mc.tasks.get(t["id"])["state"] != "running")
now = mc.tasks.get(t["id"])
n = len(mc.list_runs())
run_for(mc, clock, 60.0)
check("after a step it waits, however long", now["confirm_each"] is True and now["state"] == "waiting" and len(mc.list_runs()) == n == 2, (now["state"], n))
got = (refusal(mc.tasks.start, t["id"], False), refusal(mc.tasks.start, t["id"], False, {"step": 1}))
check("a yes that names no step is refused, and so is a late or doubled yes to the step before: nothing starts",
      got == ("step_unnamed", "step_moved") and mc.tasks.get(t["id"])["state"] == "waiting" and len(mc.list_runs()) == 2, got)
mc.tasks.start(t["id"], False, {"step": 2})
check("a yes runs the next", until_end(mc, clock, t["id"])["state"] == "done")
check("a token that cannot move a real robot cannot make or start one", refusal(mc.tasks.create, {"text": "find the plant", "robot": "fake-1", "target": "real"}, "x", True) is not None)

# --- a restart ---------------------------------------------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    mc, clock = boot(tmp)
    t = new(mc, "go to the kitchen, find the plant")
    mc.tasks.start(t["id"], False)
    run_for(mc, clock, 1.0)
    mc.close()
    mc, clock = boot(tmp)
    end = mc.tasks.get(t["id"])
    run_for(mc, clock, 10.0)
    check("a restart of Mission Control ends the task and nothing resumes it", end["state"] == "stopped" and "restarted" in end["answer"] and len(mc.list_runs()) == 1, end["answer"])
    mc.close()

# --- the store: 12 to 15 ----------------------------------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "s.sqlite"
    fresh = Store(path)
    want = fresh.one("SELECT sql FROM sqlite_master WHERE name = 'tasks'")["sql"]
    fresh.close()
    db = sqlite3.connect(path)
    db.executescript("DROP TABLE tasks; DROP TABLE promotions; DROP TABLE world_rooms; DROP TABLE object_notes; PRAGMA user_version = 12;")
    db.close()
    old = Store(path)
    check("a store of version 12 gains the tasks table a new one has", SCHEMA_VERSION == 16 and old.one("SELECT sql FROM sqlite_master WHERE name = 'tasks'")["sql"] == want)
    old.close()

# --- the command line, against a running Mission Control ---------------------------------------------------------------------
do.POLL_S = 0.05
mc, clock = boot()
srv = serve(mc, "127.0.0.1", 0)
URL = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
going = threading.Event()
going.set()


def turn():
    while going.is_set():
        run_for(mc, clock, 0.5)
        time.sleep(0.002)


ticker = threading.Thread(target=turn, daemon=True)
ticker.start()


def cli(*argv, url=URL):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = do.main([*argv, "--url", url])
    return code, out.getvalue(), err.getvalue()


code, out, err = cli("find the plant", "--yes")
check("outpost-do finds the plant: the plan, the step ticked off, the answer, exit 0", code == 0 and "1. find the plant" in out and "[x] find the plant" in out and "The plant is" in out, (code, out, err))
code, out, _ = cli("go", "to", "the", "kitchen", "--yes", "--json")
check("words without quotes, and the task as JSON on the last line", code == 0 and json.loads(out.strip().splitlines()[-1])["state"] == "done", (code, out[-200:]))
code, out, _ = cli("find the unicorn", "--yes")
check("what it cannot do is exit 1, with the reason", code == 1 and "unicorn" in out, (code, out))
n = len(mc.list_runs())
code, out, _ = cli("find the plant", "--plan")
check("--plan shows it and moves nothing", code == 0 and "find the plant" in out and len(mc.list_runs()) == n, (code, out))
do.input = lambda q="": "n"
code, out, _ = cli("find the plant")
check("a no at Start moves nothing", code == 2 and len(mc.list_runs()) == n, (code, out))
code, _, err = cli("find the plant", "--robot", "nope")
check("an unknown robot is exit 4, naming the ones there are", code == 4 and "fake-1" in err, (code, err))
code, _, err = cli("find the plant", url="http://127.0.0.1:9")
check("no Mission Control is exit 4", code == 4 and "does not answer" in err, (code, err))

real_follow = do.follow


def interrupted(api, task, robot):
    end = time.monotonic() + 10.0
    while not api("GET", f"/tasks/{task['id']}")["task"]["steps"][0].get("run") and time.monotonic() < end:
        time.sleep(0.01)
    raise KeyboardInterrupt


do.follow = interrupted
code, out, _ = cli("go to the kitchen, find the plant, go to the kitchen", "--yes")
do.follow = real_follow
last = mc.tasks.list("fake-1", 1)[0]
check("Ctrl-C stops the robot, waits for its word, and the task is over", code == 2 and "confirmed the stop" in out and last["state"] == "stopped", (code, out, last["state"]))

# --- a language model plans what the phrases do not understand (S3), with one written here: no call leaves this process ----------
ODD = "I have lost my plant, help"


class Model:
    """Finds the plant and says where it is. `gate`: closed, it does not answer until it is opened."""

    model = "a-test-model"

    def __init__(self, ask=False):
        self.ask, self.gate, self.calls = ask, threading.Event(), []
        self.gate.set()

    def chat(self, system, user):
        self.calls.append(user)
        self.gate.wait(20)
        if self.ask and not user["questions"]:
            nxt = {"ask": "Which plant?", "options": ["the tall one", "any plant"]}
        elif not user["steps"]:
            nxt = {"tool": "find", "inputs": {"what": "plant"}, "say": "look for the plant"}
        else:
            nxt = {"report": "done", "answer": "There it is: I am in front of the plant."}
        return json.dumps({"why": "a test", "next": nxt, "plan": []}), {"model": self.model}


def soon(cond, seconds=20.0):
    end = time.monotonic() + seconds
    while not cond() and time.monotonic() < end:
        time.sleep(0.01)
    return cond()


mc.planner = model = Model()
code, out, err = cli("find the plant", "--yes")
check("a sentence the phrases understand never reaches the model", code == 0 and model.calls == [], (code, out, err))
code, out, err = cli(ODD, "--yes")
last = mc.tasks.list("fake-1", 1)[0]
check("one they do not is planned by it, run, and answered", code == 0 and "[x] look for the plant" in out and "in front of the plant" in out and len(model.calls) == 2, (code, out, err))
check("the record says who planned it", last["planner"] == "a-test-model" and last["thoughts"] == 2 and last["thinking"] is False, last)
mc.planner = model = Model(ask=True)
said = iter(["2"])
do.input = lambda q="": next(said)
code, out, err = cli(ODD, "--yes")
check("its question is put to the person, and an option may be taken by its number", code == 0 and "2. any plant" in out and model.calls[1]["questions"] == [{"question": "Which plant?", "answer": "any plant"}], (code, out, err))
n = len(mc.list_runs())
do.input = lambda q="": ""
code, out, err = cli(ODD, "--yes")
check("no answer moves nothing", code == 2 and len(mc.list_runs()) == n and mc.tasks.list("fake-1", 1)[0]["state"] == "stopped", (code, out))
t = new(mc, ODD)
check("a task that asks cannot be started, and an answer is text", t["state"] == "asking" and refusal(mc.tasks.start, t["id"], False) == "not_waiting" and refusal(mc.tasks.answer, t["id"], {"answer": 7}) is not None, t["state"])
check("it does not hold the robot before its Start", mc.tasks.holds("fake-1") is None)
mc.tasks.stop(t["id"], "tester")

mc.planner = model = Model()
t = new(mc, ODD)
model.gate.clear()
mc.tasks.start(t["id"], False)
thinking = soon(lambda: mc.tasks.get(t["id"])["thinking"] and len(model.calls) == 2)
check("while it thinks between two steps the task says so and keeps the robot", thinking and mc.tasks.holds("fake-1") == t["id"], mc.tasks.get(t["id"]))
t0 = time.monotonic()
mc.stop("fake-1", "tester")
stopped = soon(lambda: mc.tasks.get(t["id"])["state"] == "stopped", 5.0)
check("a STOP waits for no model", stopped and time.monotonic() - t0 < 5.0, time.monotonic() - t0)
runs = len(mc.list_runs())
model.gate.set()
time.sleep(0.3)
check("and what the model says after it starts nothing", mc.tasks.get(t["id"])["state"] == "stopped" and len(mc.list_runs()) == runs and mc.tasks.holds("fake-1") is None)
# --- what a request may spend: its own limit, the model's calls and the camera's towards it -------------------------------
class Priced(Model):
    def chat(self, system, user):
        said, call = super().chat(system, user)
        return said, {**call, "cost_usd": 0.004}


mc.planner = model = Priced()
t = new(mc, ODD)
check("a request that names no sum may spend 0.50 dollars, and what planning cost is on it", t["budget"]["usd"] == 0.5 and t["spent"]["usd"] == 0.004, (t["budget"], t["spent"]))
mc.tasks.stop(t["id"], "tester")
t = new(mc, ODD, spend_usd=0.006)
check("the sum is the person's to set", t["budget"]["usd"] == 0.006 and t["state"] in ("proposed", "failed"), (t["budget"], t["state"]))
check("... and the page is offered it again for this robot", mc.tasks.tools("fake-1")["spend_usd"] == 0.006, mc.tasks.tools("fake-1"))
if t["state"] == "proposed":
    mc.tasks.stop(t["id"], "tester")
for bad in (-1, "0.5", True, None, float("inf"), float("nan")):
    check(f"a sum of {bad!r} is refused", refusal(new, mc, ODD, spend_usd=bad) == "bad_spend")
calls = len(model.calls)
t = new(mc, ODD, spend_usd=0)
check("with nothing to spend no model is asked, and it says so", t["state"] == "failed" and len(model.calls) == calls and "spending limit of $0.00" in t["answer"], (t["state"], t["answer"]))

looks = {"kind": "go_to_object", "params": {"kind": "plant", "via": "perception", "search": True}}
ran = {"state": "reached", "conditions": {"spend_usd": 0.4}, "progress": {"spend": {"usd": 0.12, "calls": 50, "unpriced": 0}}}
check("a step's cost is what its referee said", Tasks._spend(ran) == {"usd": 0.12, "calls": 50, "unpriced": 0})
check("... not known when nobody said", Tasks._spend({**ran, "progress": None}) == {} and Tasks._spend({**ran, "state": "failed", "progress": {"elapsed_s": 3}}) == {})
check("... and nothing for a step that asks no model, or was refused", Tasks._spend({**ran, "conditions": {}}) is None and Tasks._spend({**ran, "state": "refused"}) is None)

mc.planner = None
rt, sent = mc.robot("fake-1"), []
real_start, real_caps = rt.navigator.goal_start, rt.cfg.capabilities
rt.navigator.goal_start = lambda spec: (sent.append(spec), real_start(spec))[1]
rt.cfg.capabilities = {**real_caps, "recognisers": [*real_caps.get("recognisers", []), {"interface": "perception", "kinds": ["plant"]}]}
try:
    for spend, want in (({"spend_usd": 0.2}, 0.2), ({}, 0.5)):
        run = mc.run_adhoc({"goal": {**looks, "budget": {"minutes": 8.0}}, "robots": ["fake-1"], "map_mode": "scene", "start_pose": {"x": 0.0, "y": 0.0, "yaw": 0.0}, **spend}, "tester", False)
        run_for(mc, clock, 5.0, until=lambda: len(sent) > 0 or mc.get_run(run["id"])["ended_at"] is not None)
        got = mc.get_run(run["id"])
        check(f"a goal the camera's model is asked for is sent with what it may spend: {want}", sent and sent[-1]["budget"] == {"minutes": 8.0, "usd": want} and got["conditions"]["spend_usd"] == want, (sent, got["state"], got["reason"]))
        check("... and the goal itself says no sum: it can be saved and run again", got["goal"]["budget"] == {"minutes": 8.0}, got["goal"])
        mc.stop("fake-1", "tester")
        run_for(mc, clock, 2.0)
        sent.clear()
finally:
    rt.navigator.goal_start, rt.cfg.capabilities = real_start, real_caps
run = mc.run_adhoc({"goal": {"kind": "point", "params": {"x": 1.0, "y": 0.0}}, "robots": ["fake-1"]}, "tester", False)
check("a goal that asks no model is sent as it was", "spend_usd" not in run["conditions"], run["conditions"])
mc.stop("fake-1", "tester")
run_for(mc, clock, 2.0)

t = new(mc, "find the plant")
held = mc.tasks.held["fake-1"]
rt = mc.robot("fake-1")


class Meets:
    """The robot's lock, taken by a stop just after another client's Start had it."""

    def __init__(self, lock):
        self.lock, self.done = lock, False

    def __enter__(self):
        if threading.current_thread() is threading.main_thread() and not self.done:
            self.done = True
            with self.lock:
                held.task.start(mc.wall())
        return self.lock.__enter__()

    def __exit__(self, *a):
        return self.lock.__exit__(*a)


lock = rt.mutex
rt.mutex = Meets(lock)
out = mc.tasks.stop(t["id"], "tester")
rt.mutex = lock
check("a stop that meets a Start stops the robot, not only the task", out["stop"] is not None, out)
soon(lambda: mc.tasks.get(t["id"])["ended_at"] is not None)
check("with no model configured such a sentence is said not to be understood", new(mc, ODD)["state"] == "impossible")

going.clear()
ticker.join(5)
srv.shutdown()
mc.close()
finish("tasks")
