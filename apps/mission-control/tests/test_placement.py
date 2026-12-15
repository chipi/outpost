"""A goal run with a start pose is placed before it starts (ADR-0040 decision 3, amendment 2 changes 2 and 3; core.py `_place_step`, wire.py
`NavigatorClient.place`). Mission Control against the fake robot, its navigator wrapped in a stand-in for the referee's `runner.place` and the
`placement` of `runner.status`, on a fake clock; and the wire itself against a stub navigator server.

  - POST /goal-runs with a start pose inserts the run `queued` and answers; it calls nothing of the navigator (the step loop does);
  - the step loop calls place once, polls the placement at its pace, and on `placed` sends goal.start (its shape unchanged); the run is `running`
    and carries `placement` with the truth pose;
  - `failed` ends the run `refused` with the placement's reason (the duck's: cannot_place), goal.start never sent; a refused or lost call, a
    placement that never ends, a cancel and a STOP before it is placed end the run with no goal started;
  - a navigator that cannot place (the fake's own) and a goal with no start pose are as they were; a simulated robot's dock is never the robot's pose.
Run: cd apps/mission-control && uv run python tests/test_placement.py"""

import json
import socketserver
import threading

from common import Clock, check, finish, make_mc, robot_file, run_for

from mission_control import core
from mission_control.wire import NavigatorClient

POINT = {"kind": "point", "params": {"x": -3.0, "y": 0.5}}
SP = {"x": -2.0, "y": 0.5, "yaw": 0.0}
TRUTH = [-2.0, 0.5, 0.0]


class PlacingNav:
    """The fake navigator with the referee's two calls on it. `answers`: what runner.status's placement says at each poll, in turn (the last one repeats);
    an Exception in the list is raised by that poll (a call that failed or timed out)."""

    def __init__(self, inner):
        self.inner, self.calls, self.answers, self.place_answer, self.placed = inner, [], [], {"state": "placing", "pose": SP, "truth_pose": None}, []
        self.polls = 0

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def place(self, start_pose):
        self.calls.append("place")
        self.placed.append(start_pose)
        if isinstance(self.place_answer, Exception):
            raise self.place_answer
        return self.place_answer

    def placement(self):
        self.calls.append("placement")
        a = self.answers[min(self.polls, len(self.answers) - 1)] if self.answers else None
        self.polls += 1
        if isinstance(a, Exception):
            raise a
        return a

    def goal_start(self, spec):
        self.calls.append("goal.start")
        return self.inner.goal_start(spec)


PLACING = {"state": "placing", "pose": SP, "truth_pose": None, "reason": None, "code": None}
PLACED = {"state": "placed", "pose": SP, "truth_pose": TRUTH, "reason": None, "code": None}


def boot(**over):
    clock = Clock()
    mc = make_mc(clock, robot_file(**over))
    run_for(mc, clock, 0.2)
    rt = mc.robots["fake-1"]
    nav = PlacingNav(rt.navigator)
    rt.navigator = nav
    return mc, clock, rt, nav


def start(mc, goal=POINT, **body):
    return mc.run_adhoc({"goal": goal, "robots": ["fake-1"], **body})


# --- queued, placing, running ---------------------------------------------------------------------------------------------------------
mc, clock, rt, nav = boot()
nav.answers = [PLACING, PLACING, PLACED]
run = start(mc, start_pose=SP)
check("a start pose: the run is inserted `queued` and answered, whatever the navigator is doing", run["state"] == "queued" and run["placement"] is None, run)
check("nothing of the navigator was called by the request: no place, no poll, no goal.start", nav.calls == [] and rt.active is not None
      and rt.active.id == run["id"], nav.calls)
check("the run's conditions keep the start pose it was asked", run["conditions"]["start_pose"] == SP, run["conditions"])
run_for(mc, clock, 0.2)
got = mc.get_run(run["id"])
check("the first tick places: runner.place was called once with the start pose, the run is still queued, and its placement says placing",
      nav.calls == ["place"] and nav.placed == [SP] and got["state"] == "queued" and got["placement"]["state"] == "placing", (nav.calls, got["state"], got["placement"]))
run_for(mc, clock, 0.4)
check("the polls follow at their pace, not every tick (0.5 s)", nav.calls.count("placement") <= 1, nav.calls)
check("while it places the goal has not been started and the robot is not free", "goal.start" not in nav.calls and rt.active is not None, nav.calls)
run_for(mc, clock, 3.0, until=lambda: mc.get_run(run["id"])["state"] != "queued")
got = mc.get_run(run["id"])
check("placed: goal.start is sent and the run is running", got["state"] == "running" and nav.calls.count("goal.start") == 1 and nav.calls.index("goal.start") > nav.calls.index("place"), (got["state"], nav.calls))
check("goal.start's shape is unchanged: it carries the start pose, as it always did", nav.inner.run.spec["start_pose"] == SP and nav.inner.run.spec["kind"] == "point", nav.inner.run.spec.get("start_pose"))
check("the placement is copied into the goal run, with the simulator's truth pose", got["placement"]["state"] == "placed" and got["placement"]["truth_pose"] == TRUTH, got["placement"])
check("... and the run read again (GET /goal-runs/{id}) says the same", mc.get_run(run["id"])["placement"]["truth_pose"] == TRUTH)
check("the placement is on the event stream when it changes", [e["placement"]["state"] for e in mc.bus.since(0, 10000)[0] if e["kind"] == "goal-run" and e.get("placement")][-2:]
      == ["placing", "placed"], [e.get("placement") for e in mc.bus.since(0, 10000)[0] if e["kind"] == "goal-run" and e.get("placement")])
done = core.goals.TERMINAL
run_for(mc, clock, 120.0, until=lambda: mc.get_run(run["id"])["state"] in done)
check("the run goes on to its end as any run (reached), its placement kept", mc.get_run(run["id"])["state"] == "reached" and mc.get_run(run["id"])["placement"]["state"] == "placed",
      mc.get_run(run["id"])["state"])
check("a run listed has its placement too", mc.list_runs()[0]["placement"]["truth_pose"] == TRUTH)

# --- a placement that fails: the run is refused with its reason, the goal never started --------------------------------------------------
mc, clock, rt, nav = boot()
why = "cannot_place: Pollen's simulator cannot place the duck: it starts at its dock"
nav.answers = [{"state": "failed", "pose": SP, "truth_pose": None, "reason": why, "code": "cannot_place"}]
run = start(mc, start_pose=SP)
check("the duck's start pose is not an HTTP error: the run is inserted queued, always", run["state"] == "queued")
run_for(mc, clock, 3.0, until=lambda: mc.get_run(run["id"])["state"] != "queued")
got = mc.get_run(run["id"])
check("a failed placement ends the run refused with the placement's reason: cannot_place", got["state"] == "refused" and got["reason"] == why and got["as_expected"] is False, got)
check("... the placement is kept with the refused run, no goal was started and the robot is free", got["placement"]["code"] == "cannot_place" and "goal.start" not in nav.calls
      and rt.active is None, (got["placement"], nav.calls))
run2 = start(mc)
check("the next goal, with no start pose, starts at once on the robot as it stands", run2["state"] == "running", run2["state"])

# --- by hand: a real robot's placement is the operator's ------------------------------------------------------------------------------
mc, clock, rt, nav = boot()
nav.place_answer = {"state": "by_hand", "pose": SP, "truth_pose": None, "reason": None, "code": None}
nav.answers = [nav.place_answer]
run = start(mc, start_pose=SP)
run_for(mc, clock, 3.0, until=lambda: mc.get_run(run["id"])["state"] != "queued")
got = mc.get_run(run["id"])
check("by_hand: the goal is sent with the start pose, the placement is kept (no truth_pose)", got["state"] == "running" and got["placement"]["state"] == "by_hand"
      and got["placement"]["truth_pose"] is None and nav.inner.run.spec["start_pose"] == SP, got)

# --- the calls that fail ---------------------------------------------------------------------------------------------------------------------
mc, clock, rt, nav = boot()
nav.place_answer = {"error": {"code": "goal_running", "message": "a goal is running: cancel it before the robot is placed"}}
run = start(mc, start_pose=SP)
run_for(mc, clock, 1.0, until=lambda: mc.get_run(run["id"])["state"] != "queued")
got = mc.get_run(run["id"])
check("a navigator server that refuses the call: the run is refused with its code and message, nothing started", got["state"] == "refused"
      and "goal_running" in got["reason"] and "goal.start" not in nav.calls and rt.active is None, got)
mc, clock, rt, nav = boot()
nav.place_answer = ConnectionError("connection refused")
run = start(mc, start_pose=SP)
run_for(mc, clock, 1.0, until=lambda: mc.get_run(run["id"])["state"] != "queued")
got = mc.get_run(run["id"])
check("a runner.place that cannot be sent (the server is down): refused, saying so", got["state"] == "refused" and "did not take the placement" in got["reason"], got)
mc, clock, rt, nav = boot()
nav.answers = [PLACING, TimeoutError("no answer in 5 s"), PLACING]
run = start(mc, start_pose=SP)
run_for(mc, clock, 8.0)
check("a poll that times out is one failure in a row, not the run's end (each call is bounded by CALL_TIMEOUT_S; the next one tries again)",
      mc.get_run(run["id"])["state"] == "queued" and nav.polls > 1, (mc.get_run(run["id"])["state"], nav.polls))
mc, clock, rt, nav = boot()
nav.answers = [PLACING, ConnectionError("gone")]
run = start(mc, start_pose=SP)
run_for(mc, clock, core.PLACE_FAILS * core.PLACE_POLL_S + 5.0, until=lambda: mc.get_run(run["id"])["state"] != "queued")
got = mc.get_run(run["id"])
check("a server that stops answering for good fails the run (not refused: the goal may have been placed), nothing started",
      got["state"] == "failed" and "stopped answering" in got["reason"] and "goal.start" not in nav.calls and rt.active is None, got)
mc, clock, rt, nav = boot()
nav.answers = [PLACING]
run = start(mc, start_pose=SP)
run_for(mc, clock, core.PLACE_STALL_S + 5.0, until=lambda: mc.get_run(run["id"])["state"] != "queued")
got = mc.get_run(run["id"])
check("a placement that does not move fails the run after PLACE_STALL_S, saying where it stood", got["state"] == "failed" and "did not move" in got["reason"]
      and "placing" in got["reason"] and rt.active is None, got)
# the duck's up or place can take 12 restarts of 420 s: the bound is on a stall, never on the total (the referee waits by progress too)
STEP_POLLS = 250       # polls per host step: about 150 s of the fake clock (a poll is 0.5 to 0.6 s), seven steps over 1000 s, against the old fixed 300 s
mc, clock, rt, nav = boot()
nav.answers = [{**PLACING, "progress": {"step": n, "phase": "restarting"}} for n in range(1, 8) for _ in range(STEP_POLLS)] + [PLACED]
run = start(mc, start_pose=SP)
run_for(mc, clock, 7 * STEP_POLLS * 0.65 + 60.0, until=lambda: mc.get_run(run["id"])["state"] != "queued")
got = mc.get_run(run["id"])
check("a placement whose host steps keep coming is waited for past the old fixed 300 s (1000 s here) and the goal then starts",
      got["state"] == "running" and got["placement"]["state"] == "placed", got)
mc, clock, rt, nav = boot()
nav.answers = [{**PLACING, "progress": {"step": n, "phase": "restarting"}} for n in range(1, 3) for _ in range(STEP_POLLS)] + [{**PLACING, "progress": {"step": 3}}]
run = start(mc, start_pose=SP)
run_for(mc, clock, 2 * STEP_POLLS * 0.65 + core.PLACE_STALL_S + 60.0, until=lambda: mc.get_run(run["id"])["state"] != "queued")
got = mc.get_run(run["id"])
check("a placement that moved and then stands still fails the run a stall bound after its last step, not after the first", got["state"] == "failed"
      and "did not move" in got["reason"] and got["placement"]["progress"]["step"] == 3, got)
mc, clock, rt, nav = boot()
nav.answers = [{"state": "unheard-of"}]
run = start(mc, start_pose=SP)
run_for(mc, clock, 3.0, until=lambda: mc.get_run(run["id"])["state"] != "queued")
check("a placement state the contract does not have fails the run, never waits on it", mc.get_run(run["id"])["state"] == "failed" and "goal.start" not in nav.calls)

# --- cancel and STOP before the robot is placed -----------------------------------------------------------------------------------------------
mc, clock, rt, nav = boot()
nav.answers = [PLACING]
run = start(mc, start_pose=SP)
run_for(mc, clock, 1.0)
cancelled = mc.cancel_run(run["id"])
check("a cancel while it is placed ends the run cancelled at once; the goal never started and the robot is free", cancelled["state"] == "cancelled"
      and "never started" in cancelled["reason"] and "goal.start" not in nav.calls and rt.active is None, cancelled)
run_for(mc, clock, 2.0)
check("... and the run stays cancelled (nothing later starts it)", mc.get_run(run["id"])["state"] == "cancelled" and "goal.start" not in nav.calls)
mc, clock, rt, nav = boot()
nav.answers = [PLACING]
run = start(mc, start_pose=SP)
run_for(mc, clock, 1.0)
mc.stop("fake-1")
got = mc.get_run(run["id"])
check("STOP while it is placed ends the run cancelled; the goal never started", got["state"] == "cancelled" and "STOP" in got["reason"] and "goal.start" not in nav.calls
      and rt.active is None, got)
mc, clock, rt, nav = boot()
nav.answers = [PLACING]
run = start(mc, start_pose=SP)
try:
    start(mc)
    code = None
except core.ApiError as exc:
    code = exc.code
check("while a run is queued for its placement the robot is busy: a second goal is refused robot_busy", code == "robot_busy", code)

# --- as they were -------------------------------------------------------------------------------------------------------------------------------
mc, clock, rt, nav = boot()
run = start(mc)
check("a goal with no start pose is not placed: it starts at once, runner.place is never called", run["state"] == "running" and "place" not in nav.calls and run["placement"] is None, nav.calls)
clock2 = Clock()
mc2 = make_mc(clock2, robot_file())
run_for(mc2, clock2, 0.2)
run = mc2.run_adhoc({"goal": POINT, "robots": ["fake-1"], "start_pose": SP})
check("a navigator that cannot place (the fake's own) takes the start pose in goal.start as before: running at once, no placement", run["state"] == "running"
      and run["placement"] is None, run["state"])

# --- the frame invariant: a simulated robot's dock is never its own pose ----------------------------------------------------------------------
mc, clock, rt, nav = boot()
mc.sites.create("Home", "apartment")
mc.assign_site("fake-1", "home")
run = start(mc)
run_for(mc, clock, 120.0, until=lambda: mc.get_run(run["id"])["state"] in done)
check("a simulated robot whose navigator places, a goal with no start pose: the dock is not set from the robot's own pose", mc.sites.get("home")["dock_pose"] is None,
      mc.sites.get("home")["dock_pose"])
nav.answers = [PLACING, PLACED]
run = start(mc, start_pose=SP)
run_for(mc, clock, 0.4)
check("... nor from a start that was not placed yet: the dock waits for the placement", mc.sites.get("home")["dock_pose"] is None, mc.sites.get("home")["dock_pose"])
run_for(mc, clock, 3.0, until=lambda: mc.get_run(run["id"])["state"] != "queued")
dock = mc.sites.get("home")["dock_pose"]
check("... it is set from the placed start once the robot stands there (set_from placed_start)", dock and dock["set_from"] == "placed_start"
      and (dock["x"], dock["y"], dock["yaw"]) == (SP["x"], SP["y"], SP["yaw"]), dock)
mc, clock, rt, nav = boot()
mc.sites.create("Home", "apartment")
mc.assign_site("fake-1", "home")
nav.answers = [{"state": "failed", "pose": SP, "truth_pose": None, "reason": "cannot_place: no", "code": "cannot_place"}]
run = start(mc, start_pose=SP)
run_for(mc, clock, 3.0, until=lambda: mc.get_run(run["id"])["state"] != "queued")
check("a refused placement sets no dock: the robot never stood at that start", mc.sites.get("home")["dock_pose"] is None, mc.sites.get("home")["dock_pose"])


# --- the wire: NavigatorClient against a stub navigator server -----------------------------------------------------------------------------
class Stub:
    def __init__(self):
        self.seen, self.placement = [], {"state": "placing", "pose": SP, "truth_pose": None, "reason": None, "code": None}
        stub = self

        class H(socketserver.StreamRequestHandler):
            def handle(self):
                for line in self.rfile:
                    req = json.loads(line)
                    stub.seen.append((req["method"], req.get("params")))
                    result = {"state": "placing"} if req["method"] == "runner.place" else \
                        {"navigator_pid": 1, "placement": stub.placement} if req["method"] == "runner.status" else {}
                    self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}) + "\n").encode())

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        self.address = f"127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


stub = Stub()
client = NavigatorClient(stub.address)
answer = client.place({"x": 1.0, "y": 2.0, "yaw": 0.5, "frame": "site"})
check("NavigatorClient.place sends runner.place with {x, y, yaw} only, and returns the server's answer", answer == {"state": "placing"}
      and stub.seen == [("runner.place", {"start_pose": {"x": 1.0, "y": 2.0, "yaw": 0.5}})], stub.seen)
check("NavigatorClient.placement is runner.status's placement", client.placement()["state"] == "placing" and stub.seen[-1][0] == "runner.status")
stub.placement = None
check("... None from a server that has not placed", client.placement() is None)
stub.server.shutdown()
stub.server.server_close()

finish("test_placement")
