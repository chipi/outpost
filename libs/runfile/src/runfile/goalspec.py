"""The body of `goal.start` for the runner's API (libs/runner/CONTRACT.md "A goal"): one builder for Mission Control's goal runs and for a pass's goal items (RFC-0045), so a pass
gives the referee the goal exactly as an operator's session does. Standard library only; Mission Control calls it, so does the runner, and neither copies the shape.

    spec = goalspec.start_spec(goal, params, guardrails, seed, goalspec.goal_run_ref(run_id, goal, robot, site), start_pose=..., map_mode="scene")
"""

from __future__ import annotations

# the point goal's done_when as missions.goals.DEFAULT_DONE_WHEN says (ADR-0015's REACHED_M, RFC-0014 3.4.1); apps/mission-control/tests/test_goals.py pins the two together
POINT_DONE_WHEN = {"within_m": 0.25, "within_s": 60.0}


def goal_run_ref(run_id: int, goal: dict, robot: str, site) -> dict:
    """The run's own reference, which the run record carries as `goal_run` (RFC-0014 3.11 item 4)."""
    return {"id": run_id, "name": goal["name"], "kind": goal["kind"], "robot": robot, "site": site}


def start_spec(goal: dict, params: dict, guardrails: list, seed: dict, goal_run: dict, start_pose: dict | None = None, map_mode: str | None = None,
               map: dict | None = None) -> dict:  # noqa: A002 - the contract's own key
    """`goal.start`'s body for `goal` (a validated goal: kind, done_when, budget). `params` are the goal's own, canonical; `guardrails` the merged list; `seed` the site's objects and
    areas. `start_pose` {x, y, yaw} says where the robot was placed; `map_mode` is only ever `scene` (the runner converts the scene itself); `map` {path, sha256, source, anchor}
    is a prior map the caller names. Each is left out when it is not given."""
    return {"kind": goal["kind"], "params": params, "budget": goal.get("budget"),
            "conditions": {"done_when": dict(goal["done_when"]), "guardrails": guardrails}, "seed": seed, "goal_run": goal_run,
            **({"start_pose": start_pose} if start_pose else {}),
            **({"map_mode": "scene"} if map_mode == "scene" else {}), **({"map": map} if map else {})}
