"""An evaluation's goal items (outpost_runner.evaluation_goal, RFC-0045 Amendment 2): the goal.start body is runfile.goalspec's (the one Mission Control sends), tagged `evaluation:<id>/<item>/<n>` in its goal_run;
the order of calls to the referee (hello, runner.place, runner.status until placed, goal.start, goal.status to its end, runner.truth); the verdict (reached by the truth within the profile's
reached_m, a belief of reached with the truth far away is a failure, refused, rtf_low is no verdict); the robot up first and down after, also when a repeat raises; the prior map made from
the scene for the robot (a file of source floor_plan). A stand-in referee and host service, no simulator. Run: cd libs/runner && uv run python tests/test_evaluation_goal.py"""

import json
import shutil
import tempfile
import types
from pathlib import Path

from outpost_runner import dataset, evaluation_goal
from outpost_runner.placement import Refused

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:500]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
tmp = Path(tempfile.mkdtemp(prefix="evaluation-goal-"))
GATE = {"id": "nxt-gap", "robot": "nxt-shooterbot", "env": "mujoco", "start": [-0.4, 2.3, 1.5708], "goal": {"x": 1.0, "y": 2.0, "within_s": 150}, "map": "prior", "repeats": 3, "band": 1}
(tmp / "ds.json").write_text(json.dumps({"dataset": "t", "rev": 1, "items": [GATE, {**GATE, "id": "nxt-scene", "map": "scene"}]}))
ds = dataset.load(tmp / "ds.json")
item, scene_item = ds.items
PRIOR = {"path": "/m/plan.yaml", "sha256": "ab", "source": "floor_plan", "anchor": {"x": 0.0, "y": 0.0, "yaw": 0.0}}


class Referee:
    """A navigator server that answers by a script: `ends` is the goal.status end of each goal in turn, `truth` the pose runner.truth gives after it."""

    def __init__(self, ends, truths, hello=None, place_fails=False, start_error=None, no_verdict=None):
        self.calls, self.ends, self.truths, self.n = [], list(ends), list(truths), 0
        self.hello, self.place_fails, self.start_error, self.no_verdict = hello or {"contract": "1.12", "name": "stand-in"}, place_fails, start_error, no_verdict
        self.polls, self.cancelled = 0, 0

    def __call__(self, address, method, params=None, timeout=30.0):
        self.calls.append((address, method, params))
        if method == "hello":
            return self.hello
        if method == "runner.place":
            self.polls = 0
            return {"state": "placing"}
        if method == "runner.status":
            self.polls += 1
            if self.polls < 2:
                return {"placement": {"state": "placing"}, "last_goal": None}
            state = {"state": "failed", "reason": "cannot_place: the simulator takes no start", "code": "cannot_place"} if self.place_fails else {"state": "placed", "truth_pose": [-0.4, 2.3, 1.57]}
            return {"placement": state, "last_goal": {"state": "reached", "no_verdict": self.no_verdict} if self.n else None}
        if method == "goal.start":
            if self.start_error:
                return {"error": self.start_error}
            self.n += 1
            self.polls = 0
            return {"run_key": f"nxt-shooterbot/apartment/run-{self.n}", "placed": True}
        if method == "goal.status":
            self.polls += 1
            return {"state": "running"} if self.polls < 3 else {"state": self.ends[self.n - 1], "reason": None}
        if method == "goal.cancel":
            self.cancelled += 1
            return {}
        if method == "runner.truth":
            return {"pose": self.truths[self.n - 1]}
        raise AssertionError(method)


class Service:
    def __init__(self, fail_up=False):
        self.log, self.fail_up = [], fail_up

    def up(self, robot, environment, **kw):
        self.log.append(("up", robot, environment, kw))
        return {"state": "starting"}

    def wait(self, robot, timeout, **kw):
        return {"state": "failed", "reason": "no simulator"} if self.fail_up else {"state": "up"}

    def environments(self):
        return [{"robot": "nxt-shooterbot", "environment": "mujoco", "up": True, "referee": "127.0.0.1:41000"}]

    def down(self, robot, force=False):
        self.log.append(("down", robot))
        return {}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def play(it, referee, svc=None, tick=None, reached_m=0.35, seeds=None):
    clock = tick or Clock()
    svc = svc or Service()
    host = types.SimpleNamespace(url="http://127.0.0.1:43111", env=lambda: {})
    rec = evaluation_goal.play_goal_item(it, "p1", host, tmp / "data", tmp / "item", seeds or it.seeds, svc=svc, call=referee, reached_m=reached_m, prior_map=lambda: PRIOR, load=lambda: 1.0,
                                   clock=clock, sleep=clock.sleep)
    return rec, svc


# ---- the body: goalspec's, tagged ---------------------------------------------------------------------------------------------------------------
spec, pose = evaluation_goal.goal_spec(item, "evaluation:p1/nxt-gap", 2, PRIOR)
check("the start pose is {x, y, yaw}, as Mission Control hands the referee", pose == {"x": -0.4, "y": 2.3, "yaw": 1.5708}, pose)
check("the body is runfile.goalspec's: a point goal, done_when from the goals' defaults with the item's within_s, no guardrails, a prior map, the tag in goal_run",
      spec["kind"] == "point" and spec["params"] == {"x": 1.0, "y": 2.0} and spec["conditions"] == {"done_when": {"within_m": 0.25, "within_s": 150.0}, "guardrails": []}
      and spec["map"] == PRIOR and "map_mode" not in spec and spec["start_pose"] == pose and spec["goal_run"]["name"] == "evaluation:p1/nxt-gap/2" and isinstance(spec["goal_run"]["id"], int)
      and spec["budget"] is None and spec["seed"] == {"objects": [], "areas": []}, spec)
from runfile import goalspec    # noqa: E402
check("it is exactly what goalspec.start_spec builds from those parts", spec == goalspec.start_spec(
    {"name": "evaluation:p1/nxt-gap/2", "kind": "point", "done_when": {"within_m": 0.25, "within_s": 150.0}, "budget": None}, {"x": 1.0, "y": 2.0}, [], {"objects": [], "areas": []},
    spec["goal_run"], start_pose=pose, map=PRIOR), spec)
sc, _ = evaluation_goal.goal_spec(scene_item, "evaluation:p1/nxt-scene", 1, None)
check("the scene map is the runner's mode: `map_mode: scene` and no map", sc["map_mode"] == "scene" and "map" not in sc, sc)

# ---- the order of the calls, a run to its end ----------------------------------------------------------------------------------------------------
ref = Referee(["reached", "reached", "timeout"], [[1.02, 2.01, 0.0], [1.40, 2.0, 0.0], [0.2, 2.3, 0.0]])
rec, svc = play(item, ref)
methods = [m for _, m, _ in ref.calls]
check("the robot is brought up first (with the referee), the item's runs follow, and the robot is taken down at the end", svc.log[0][:3] == ("up", "nxt-shooterbot", "mujoco") and "referee" not in svc.log[0][3]
      and svc.log[-1] == ("down", "nxt-shooterbot"), svc.log)
check("every call goes to the referee the service names (the row's `referee`)", {a for a, _, _ in ref.calls} == {"127.0.0.1:41000"})
check("per repeat: hello, runner.place, runner.status until placed, goal.start, goal.status to its end, runner.truth", methods[:3] == ["hello", "runner.place", "runner.status"]
      and methods.index("goal.start") > methods.index("runner.status") and methods.count("goal.start") == 3 and methods.count("runner.place") == 3 and methods.count("runner.truth") == 3
      and methods.index("runner.truth") > methods.index("goal.status"), methods[:14])
starts = [p for _, m, p in ref.calls if m == "goal.start"]
check("each goal.start carries the tag with its repeat's number and a start pose", [s["goal_run"]["name"] for s in starts] == [f"evaluation:p1/nxt-gap/{n}" for n in (1, 2, 3)]
      and all(s["start_pose"] == pose and s["map"] == PRIOR for s in starts), [s["goal_run"] for s in starts])
check("the place call is the start pose, never a scene (the evaluation's scene is the service entry's)", [p for _, m, p in ref.calls if m == "runner.place"][0] == {"start_pose": pose})
runs = rec["runs"]
check("repeat 1 reached by the truth: verdict pass, the truth's distance to the goal, the run key, the end state",
      runs[0]["verdict"] == "pass" and abs(runs[0]["final_error_m"] - 0.0224) < 0.001 and runs[0]["run"] == "nxt-shooterbot/apartment/run-1" and runs[0]["state"] == "reached"
      and runs[0]["tag"] == "evaluation:p1/nxt-gap/1" and runs[0]["seed"] == 1, runs[0])
check("repeat 2 said reached but the truth is 0.40 m from the goal, over reached_m 0.35: a fail", runs[1]["verdict"] == "fail" and abs(runs[1]["final_error_m"] - 0.4) < 0.001, runs[1])
check("repeat 3 ended `timeout`: a fail, with its error", runs[2]["verdict"] == "fail" and runs[2]["state"] == "timeout" and runs[2]["final_error_m"] > 0.8, runs[2])
check("the item's counts say reached and refused apart from the failed; load is read at its start and end", rec["counts"] == {"pass": 1, "fail": 2, "no_verdict": 0, "missing": 0, "refused": 0}
      and rec["load_start"] == 1.0 and rec["load_end"] == 1.0 and rec["kind"] == "goal" and rec["tag"] == "evaluation:p1/nxt-gap" and rec["map"] == "prior" and rec["goal"]["x"] == 1.0
      and rec["start"] == [-0.4, 2.3, 1.5708] and rec["challenge"] is None, rec)

# ---- the refusals are an outcome, not a crash -------------------------------------------------------------------------------------------------
rec, svc = play(item, Referee([], [], place_fails=True), seeds=(1,))
check("a placement that failed is a `refused` run with the host service's code in its reason, and the robot is still taken down", rec["runs"][0]["verdict"] == "refused"
      and "cannot_place" in rec["runs"][0]["reason"] and rec["counts"]["refused"] == 1 and svc.log[-1][0] == "down", rec["runs"][0])
rec, _ = play(item, Referee([], [], start_error={"code": "free_box_blind_hazard", "message": "plans on the free box"}), seeds=(1,))
check("a goal.start the referee refuses is a `refused` run naming its code", rec["runs"][0]["verdict"] == "refused" and "free_box_blind_hazard" in rec["runs"][0]["reason"], rec["runs"][0])
rec, _ = play(item, Referee(["refused"], [[0.0, 2.3, 0.0]]), seeds=(1,))
check("a goal the navigator ended `refused` is a `refused` run", rec["runs"][0]["verdict"] == "refused", rec["runs"][0])
rec, _ = play(item, Referee(["reached"], [[1.0, 2.0, 0.0]], no_verdict="rtf_low: 0.4 under 0.8"), seeds=(1,))
check("a run the referee gave no verdict (rtf_low) is `no_verdict`, whatever the truth says", rec["runs"][0]["verdict"] == "no_verdict" and "rtf_low" in (rec["runs"][0].get("no_verdict") or ""), rec["runs"][0])
rec, svc = play(item, Referee([], []), svc=Service(fail_up=True), seeds=(1, 2))
check("a robot that does not come up: every repeat is `missing` with the service's reason, nothing is called on a referee", [r["verdict"] for r in rec["runs"]] == ["missing", "missing"]
      and "no simulator" in rec["runs"][0]["reason"] and rec["counts"]["missing"] == 2, rec["runs"])
rec, _ = play(item, Referee([], [], hello={"contract": "9.0", "name": "x"}), seeds=(1,))
check("a navigator of another contract is refused before anything moves", rec["runs"][0]["verdict"] == "refused" and "contract" in rec["runs"][0]["reason"], rec["runs"][0])

# ---- a goal that never ends is cancelled at its deadline ---------------------------------------------------------------------------------------
class Stuck(Referee):
    def __call__(self, address, method, params=None, timeout=30.0):
        if method == "goal.status":
            self.calls.append((address, method, params))
            return {"state": "running"}
        return super().__call__(address, method, params, timeout)


stuck = Stuck([], [[0.0, 2.3, 0.0]])
stuck.truths = [[0.0, 2.3, 0.0]]
clock = Clock()
rec, _ = play(item, stuck, tick=clock, seeds=(1,))
check("a goal running past its time limit and the harness's margin is cancelled and recorded `fail` (state `unfinished`)", stuck.cancelled == 1 and rec["runs"][0]["verdict"] == "fail"
      and rec["runs"][0]["state"] == "unfinished", rec["runs"][0])

# ---- the robot goes down when a repeat raises -------------------------------------------------------------------------------------------------
class Raises(Referee):
    def __call__(self, address, method, params=None, timeout=30.0):
        if method == "goal.start":
            raise KeyboardInterrupt()
        return super().__call__(address, method, params, timeout)


svc = Service()
try:
    play(item, Raises([], []), svc=svc, seeds=(1,))
except KeyboardInterrupt:
    pass
check("an interrupted item still takes the robot down", svc.log[-1] == ("down", "nxt-shooterbot"), svc.log)

# ---- the load guard, per repeat -----------------------------------------------------------------------------------------------------------------
from outpost_runner.evaluation_load import LoadGuard    # noqa: E402

gref = Referee(["reached", "reached", "reached"], [[1.0, 2.0, 0.0]] * 3)
gclock, said = Clock(), []
guard = LoadGuard(lambda: 15.0 if gref.n >= 2 else 1.0, limit=8.0, wait_s=20.0, interval=0.001, poll_s=5.0, sleep=gclock.sleep, clock=gclock, say=lambda *a, **k: said.append(a))
clock = Clock()
svc = Service()
host = types.SimpleNamespace(url="http://127.0.0.1:43111", env=lambda: {})
rec = evaluation_goal.play_goal_item(item, "p1", host, tmp / "data", tmp / "item", item.seeds, svc=svc, call=gref, reached_m=0.35, prior_map=lambda: PRIOR, load=lambda: 1.0, guard=guard,
                               clock=clock, sleep=clock.sleep)
r1, r2, r3 = rec["runs"]
check("a repeat run in a quiet machine keeps its verdict and records its load peak", r1["verdict"] == "pass" and r1["load_peak"] == 1.0 and "verdict_under_load" not in r1, r1)
check("a repeat whose peak reached the limit is no_verdict `load`, its verdict kept as verdict_under_load", r2["verdict"] == "no_verdict" and r2["no_verdict"] == "load"
      and r2["verdict_under_load"] == "pass" and r2["load_peak"] == 15.0, r2)
check("a repeat that finds the load still over the limit after the wait is not run: no_verdict `load`, no goal.start for it, the wait logged",
      r3["verdict"] == "no_verdict" and r3["no_verdict"] == "load" and r3["run"] is None and [m for _, m, _ in gref.calls].count("goal.start") == 2 and gclock.t >= 20.0 and any("waiting" in a[0] for a in said), (r3, said))
check("the item's counts keep the set-aside repeats as no_verdict, and its load_peak is the highest", rec["counts"]["no_verdict"] == 2 and rec["counts"]["pass"] == 1 and rec["load_peak"] == 15.0, rec["counts"])

# ---- the prior map is a file made from the scene for the robot ---------------------------------------------------------------------------------
from outpost_runner import robots    # noqa: E402

SCENE_FILE = REPO / "scenes" / "apartment" / "scene.json"


def profile_of(robot):
    return robots.read_profile(REPO / "robots" / robot / "profile.json", "sim")


made = evaluation_goal.make_prior_map(SCENE_FILE, profile_of("nxt-shooterbot"), tmp / "maps")
check("the prior map is a floor plan: a pgm and yaml pair for the robot's cell and height, source floor_plan, the identity anchor, its sha256 the pair's",
      made["source"] == "floor_plan" and made["anchor"] == {"x": 0.0, "y": 0.0, "yaw": 0.0} and Path(made["path"]).is_file() and len(made["sha256"]) >= 16 and str(tmp) in made["path"], made)
check("the same scene and robot make the same file", evaluation_goal.make_prior_map(SCENE_FILE, profile_of("nxt-shooterbot"), tmp / "maps") == made)
check("the EV3's is made the same way, from its own profile", evaluation_goal.make_prior_map(SCENE_FILE, profile_of("ev3-base"), tmp / "maps")["source"] == "floor_plan")

shutil.rmtree(tmp, True)
print("test_evaluation_goal FAIL" if failures else "test_evaluation_goal PASS")
raise SystemExit(1 if failures else 0)
