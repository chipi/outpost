"""The goals of the LEGO robots on the core path (C6 of docs/wip/CORE-PATH-PLAN.md, ADR-0040 decision 7): the goal runs the page sends, through Mission Control's HTTP API,
on a robot the host service brought up in the simulator, judged by the simulator's truth and the Observatory.

    make sim-core-goals ROBOT=nxt-shooterbot ENV=mujoco        (under the simulator lock; NOT in ci-fast or ci)
    make sim-core-goals ROBOT=ev3-base ENV=mujoco
    cd apps/mission-control && uv run python tests/sim_core_goals.py --robot nxt-shooterbot --env mujoco [--keep]

The runner's and the navigator's own checks (the plan through the door gap, the prior floor plan, the truth guard along the track, the referee's refusal on its own
API) are libs/runner/tests/test_nxt_navigator_sim.py and test_ev3_navigator_sim.py. Here, over HTTP only, as an operator's session (corepath.py has the programs):
  1. the free box: a goal with a start_pose and no map is taken `queued`, always; the placement happens after, and the run turns `refused` with the runner's whole
     reason (the stairs, no drops sensed, what to name); its placement says where the robot was put, the simulator's truth at the start within 0.05 m;
  2. the scene mode: `POST /goal-runs` with `map_mode: scene` is taken, runs, and Mission Control tracks it to `reached`, as expected, with a run key under
     <robot>/apartment/; judged by the simulator's truth (the host service's truth address, and the truth log the referee wrote in its own folder), and the Observatory's
     API lists the run, ended, with no reject;
  3. the host service takes the robot down.
This module imports none of outpost_host, outpost_runner, outpost_connect, duck, outpost_brick or mission_control (stage 1 of corepath checks it)."""

import argparse
import json
import math
from pathlib import Path

from common import check, finish
from corepath import ENDED, REPO, Stack, Stop, check_imports, pose, wait_for

START = (0.0, 2.3, math.pi / 2)
GOAL = (1.0, 2.3)
GOAL_WITHIN_S = 150
PLACED_WITHIN_M = 0.05
QUEUE_WITHIN_S = 240

ap = argparse.ArgumentParser()
ap.add_argument("--robot", default="nxt-shooterbot", choices=("nxt-shooterbot", "ev3-base"))
ap.add_argument("--env", default="mujoco")
ap.add_argument("--keep", action="store_true", help="keep the working folder to read after a failure")
ARGS = ap.parse_args()
ROBOT, ENV = ARGS.robot, ARGS.env


def jsonl(path: Path) -> list:
    out = []
    for line in path.read_text().splitlines() if path.is_file() else []:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def reached_m() -> float:
    """The profile's evaluator.reached_m: the number the referee judges a goal reached by (read as data, the profile being the only source of a robot value)."""
    return float(json.loads((REPO / "robots" / ROBOT / "profile.json").read_text())["evaluator"]["reached_m"])


def left_queue(s: Stack, run_id) -> dict | None:
    """A goal with a start pose waits `queued` while the referee places the robot (a restart of the simulator), then starts or is refused."""
    return wait_for(lambda: (r := s.run(run_id)).get("state") != "queued" and r, QUEUE_WITHIN_S)


def post(s: Stack, goal: dict, **more) -> tuple:
    st, body = s.api("POST", "/goal-runs", {"goal": goal, "robots": [ROBOT], "start_pose": pose(START), **more})
    return st, body, (body or {}).get("run") or {}


def stage_free_box(s: Stack, goal: dict) -> None:
    st, body, run = post(s, goal)
    check(f"3. a goal with a start pose is taken `queued`, always: the placement happens after", st == 201 and run.get("state") == "queued", (st, body))
    if st != 201:
        raise Stop(f"the goal was not accepted: {body}")
    refused = left_queue(s, run["id"])
    check(f"3. the free box through the API: a goal that names no map is a refused run, with the runner's whole reason (the stairs, no drops sensed, what to name)",
          bool(refused) and refused["state"] == "refused" and "free box" in refused["reason"] and "stairs" in refused["reason"] and "map_mode: scene" in refused["reason"],
          refused or s.run(run["id"]))
    placement = (refused or {}).get("placement") or {}
    check("3. the run says where the robot was put: the simulator's truth at the start, within 0.05 m",
          placement.get("state") == "placed" and math.dist(placement["truth_pose"][:2], START[:2]) < PLACED_WITHIN_M, placement)


def stage_scene(s: Stack, goal: dict) -> None:
    st, body, run = post(s, goal, map_mode="scene")
    posted = left_queue(s, run["id"]) if st == 201 else {}
    check("4. POST /goal-runs with map_mode scene is taken: a running goal run, its conditions say map_mode scene",
          st == 201 and (posted or {}).get("state") == "running" and posted["conditions"].get("map_mode") == "scene", (st, body, posted))
    if not posted or posted.get("state") != "running":
        raise Stop(f"the scene-mode goal did not start: {posted or body}")
    ended = wait_for(lambda: (r := s.run(run["id"])).get("state") in ENDED and r, GOAL_WITHIN_S + 60, 1.0)
    key = (ended or {}).get("run_key") or ""
    check(f"4. the goal run Mission Control tracked ended `reached`, as_expected, with a run key the runner wrote under {ROBOT}/apartment/",
          bool(ended) and ended["state"] == "reached" and ended["as_expected"] is True and key.startswith(f"{ROBOT}/apartment/"), ended or s.run(run["id"]))
    if not key:
        raise Stop("the goal run has no run key")

    folder = s.nav_folder() / key.split("/")[-1]
    wait_for(lambda: (folder / "runner.json").is_file(), 30)
    samples = jsonl(folder / "truth.jsonl")
    end_pose = samples[-1]["pose"] if samples else None
    final = s.truth()
    runner_json = json.loads((folder / "runner.json").read_text()) if (folder / "runner.json").is_file() else {}
    m = reached_m()
    check(f"4. by the simulator's truth: the referee sampled the truth {len(samples)} times and the last sample is within {m} m (the profile's evaluator.reached_m) of the goal "
          f"{GOAL}; the host service's truth address now says the same",
          len(samples) >= 20 and end_pose is not None and math.dist(end_pose[:2], GOAL) <= m and math.dist(final[:2], GOAL) <= m, (len(samples), end_pose, final))
    check(f"4. the run's own record is the referee's: its truth samples were taken and copied (truth_samples {runner_json.get('truth_samples')}), and the clock rule has nothing "
          f"to say: the simulator kept its time (clock {runner_json.get('clock')}, no_verdict {runner_json.get('no_verdict')})",
          runner_json.get("truth_samples") == len(samples) and runner_json.get("no_verdict") is None and (runner_json.get("clock") or {}).get("rtf", 0) >= 0.95 and (runner_json.get("evaluator_truth") or {}).get("available") is True,
          runner_json.get("truth_samples"))

    wait_for(lambda: s.observatory(f"/runs/{key}")[1].get("status") == "ended", 30, 1.0)       # the Observatory closes the run a moment after the goal ends
    st, got = s.observatory(f"/runs/{key}")
    st_list, listed = s.observatory(f"/runs?robot={ROBOT}")
    runs = listed.get("runs", listed) if isinstance(listed, dict) else listed
    row = next((r for r in runs if isinstance(r, dict) and r.get("key") == key), None) if st_list == 200 else None
    check("4. the Observatory's API has the run: ended, no reject, and its run list carries it with a verdict",
          st == 200 and got.get("status") == "ended" and not got.get("rejects") and bool(row) and row.get("verdict") not in (None, ""), (st, st_list, row, {k: got.get(k) for k in ("status", "rejects")}))


def main() -> None:
    try:
        check_imports(Path(__file__), Path(__file__).with_name("corepath.py"))
        goal = {"kind": "point", "params": {"x": GOAL[0], "y": GOAL[1]}, "done_when": {"within_s": GOAL_WITHIN_S}}
        with Stack(ROBOT, ENV, keep=ARGS.keep) as s:
            s.bring_up()
            stage_free_box(s, goal)
            stage_scene(s, goal)
            s.down()
    except Stop as why:
        check("the session stopped at the first stage that cannot proceed", False, str(why))
    finish(f"core goals {ROBOT} on {ENV}")


if __name__ == "__main__":
    main()
