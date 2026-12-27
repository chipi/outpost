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
mc.tasks.start(t["id"], False)
end = until_end(mc, clock, t["id"])
check("a step is held to the simulator-first rule as any goal is: not rehearsed, not run on a real robot", end["state"] == "failed" and "simulator-first" in end["answer"], end["answer"])
mc._rehearsal = lambda *a: None         # from here, as if each step had passed in the simulator
t = new(mc, "go to the kitchen, find the plant")
mc.tasks.start(t["id"], False)
run_for(mc, clock, 300.0, until=lambda: mc.tasks.get(t["id"])["state"] != "running")
now = mc.tasks.get(t["id"])
n = len(mc.list_runs())
run_for(mc, clock, 60.0)
check("after a step it waits, however long", now["confirm_each"] is True and now["state"] == "waiting" and len(mc.list_runs()) == n == 2, (now["state"], n))
mc.tasks.start(t["id"], False)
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

# --- the store: 12 to 13 ----------------------------------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "s.sqlite"
    fresh = Store(path)
    want = fresh.one("SELECT sql FROM sqlite_master WHERE name = 'tasks'")["sql"]
    fresh.close()
    db = sqlite3.connect(path)
    db.executescript("DROP TABLE tasks; PRAGMA user_version = 12;")
    db.close()
    old = Store(path)
    check("a store of version 12 gains the tasks table a new one has", SCHEMA_VERSION == 13 and old.one("SELECT sql FROM sqlite_master WHERE name = 'tasks'")["sql"] == want)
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

going.clear()
ticker.join(5)
srv.shutdown()
mc.close()
finish("tasks")
