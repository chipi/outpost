"""The goal.start body of the runner's API (runfile.goalspec): built in one place for Mission Control and for a pass's goal items, so the two cannot drift. Its fields, what is left
out when it has no start pose, no map or no map mode, the point goal's default done_when. Standard library only.
Run: cd libs/runfile && uv run python tests/test_goalspec.py"""

from helpers import Checks
from runfile import goalspec

check = Checks("GOAL SPEC")
goal = {"name": "g", "kind": "point", "params": {"x": 1.0, "y": 2.0}, "done_when": {"within_m": 0.25, "within_s": 150.0}, "budget": None}
guards = [{"name": "contact"}]
seed = {"objects": [], "areas": []}
ref = goalspec.goal_run_ref(7, goal, "nxt-shooterbot", None)
check("the goal run reference: id, name, kind, robot, site", ref == {"id": 7, "name": "g", "kind": "point", "robot": "nxt-shooterbot", "site": None}, ref)

bare = goalspec.start_spec(goal, goal["params"], guards, seed, ref)
check("a bare goal: kind, params, budget, conditions {done_when, guardrails}, seed, goal_run; no start_pose, map_mode or map",
      bare == {"kind": "point", "params": {"x": 1.0, "y": 2.0}, "budget": None, "conditions": {"done_when": goal["done_when"], "guardrails": guards}, "seed": seed, "goal_run": ref}, bare)
pose = {"x": 0.0, "y": 2.3, "yaw": 1.57}
placed = goalspec.start_spec(goal, goal["params"], guards, seed, ref, start_pose=pose, map_mode="scene")
check("a start pose and the scene mode are carried", placed["start_pose"] == pose and placed["map_mode"] == "scene" and "map" not in placed, placed)
prior = {"path": "/m/plan.yaml", "sha256": "ab", "source": "floor_plan", "anchor": {"x": 0.0, "y": 0.0, "yaw": 0.0}}
withmap = goalspec.start_spec(goal, goal["params"], guards, seed, ref, start_pose=pose, map_mode="prior", map=prior)
check("a prior map is carried as `map`; `prior` is no map_mode of the runner's (only `scene` is)", withmap["map"] == prior and "map_mode" not in withmap, withmap)
check("the point goal's default done_when is the one the goals have (0.25 m, 60 s)", goalspec.POINT_DONE_WHEN == {"within_m": 0.25, "within_s": 60.0})
check("the caller's dicts are not shared with the spec", bare["conditions"]["done_when"] is not goal["done_when"])
check.done()
