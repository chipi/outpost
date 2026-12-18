"""C1 of docs/wip/CORE-PATH-PLAN.md (ADR-0040 decision 11 and amendments 1 and 2): the core path, shaped like an operator's session, over HTTP only.

    make test-core-path ROBOT=nxt-shooterbot ENV=mujoco        (under the simulator lock; NOT in ci-fast or ci)
    make test-core-path ROBOT=duck ENV=pollen
    cd apps/mission-control && uv run python tests/test_core_path.py --robot nxt-shooterbot --env mujoco [--keep]

The stages run in order and the first that cannot proceed stops the session with its reason (corepath.py has the programs and the stage helpers):
  1. Inputs: a scratch installation (this machine's is never read) naming the robot, the data, the index, the state, the Observatory and, in `environments`, the entry per
     robot and environment (amendment 2, change 1); for the duck also `simulators.pollen`, Pollen's checkouts, from OUTPOST_POLLEN_DIR (never the operator's host file). Started as processes:
     `outpost-host serve`, `mission-control serve`, `observatory serve`. Nothing else is started: no gate, connector, referee or simulator, and no host file is written.
     This module and corepath import none of outpost_host, outpost_runner, outpost_connect, duck, outpost_brick.
  2. Bring-up: Mission Control lists the robot's environments (from the host service); asking for one brings it up and Mission Control reports `up`.
  3. Placement: a goal with a start_pose that is not the spawn (the installation entry's). NXT/EV3 on MuJoCo: the goal run's `placement.truth_pose`
     (the simulator's truth read by the referee once the restart settled, amendment 2, change 3) is the start within 0.05 m. The duck on Pollen's (ADR-0040 decision 3,
     as amended: it takes a start equal to its dock and refuses another): the run turns `refused`, reason starting `cannot_place`; then the goal from the dock is placed
     (a restart at the dock) and runs.
  4. The run: ends, and the Observatory's API lists it with a verdict.
  5. Down: the host service's `/down`; its `/status` says the robot is `down`.

`--stages-out FILE` (make test-core-path VERIFY=1, RFC-0046 CAT-5) writes `{"stages": {name: "PASS"}, "run_keys": [...]}` there when, and only when, all five stages passed
and no check failed: the names are verifyrun.STAGES. Nothing is written for a failed or stopped session, and `--env real` is refused: real is verified by the operator, after
a goal driven on the real robot, never by this test. The Makefile then runs verify_write.py after the robot's whole suite has passed.

Interfaces this test fixes (the implementation meets them or the plan and this test change together):
  - Mission Control: GET {API}/robots/{robot}/environments -> {"ok": true, "environments": [{"environment": "mujoco", "up": bool, ...}]};
    POST {API}/robots/{robot}/environment {"environment": E} -> 2xx at once; {API} is /api/v1 as Mission Control's other routes.
  - Host service GET /environments -> {"environments": [{"robot": R, "environment": E, "up": bool, ...}]}; GET /status -> {"robots": {R: {"state": ...}}}.
  - POST {API}/goal-runs with a start_pose -> 201 and the run, `queued`, always. A refused placement is the run turning `refused` with reason
    `cannot_place` (GET {API}/goal-runs/{id}: {"run": {"state", "reason", "placement", ...}}), not an HTTP error: one shape for every placement failure.
  - The goal run's `placement` carries `truth_pose` [x, y, yaw]: the simulator's truth once the restart settled, before the goal started."""

import argparse
import json
import math
import sys
from pathlib import Path

from common import check, failures, finish
from corepath import API, ENDED, Stack, Stop, call, check_imports, pose, wait_for

START = (-0.4, 2.3, math.pi / 2)
GOAL = (1.0, 2.0)
DOCK_WITHIN_M, DOCK_YAW_WITHIN = 0.10, 0.05      # the host driver's STAND_TOL (libs/simhost drivers.py): where the duck may stand and still be at its dock
DUCK_GOAL = (1.5, 0.5)       # sim_duck's point goal, in Pollen's apartment from the dock
PLACED_WITHIN_M = 0.05
RUN_WITHIN_S = 180

ap = argparse.ArgumentParser()
ap.add_argument("--robot", default="nxt-shooterbot")
ap.add_argument("--env", default="mujoco")
ap.add_argument("--keep", action="store_true", help="keep the working folder to read after a failure")
ap.add_argument("--stages-out", help="write the five stages' results and the run key here when all pass (VERIFY=1)")
ARGS = ap.parse_args()
ROBOT, ENV = ARGS.robot, ARGS.env
if ARGS.stages_out and ENV == "real":
    sys.exit("core path: --stages-out with --env real is refused: real is verified only by the operator, after a goal driven on the real robot (AGENTS.md rule 6)")


def stage_place(s: Stack) -> str:
    goal = {"kind": "point", "params": {"x": GOAL[0], "y": GOAL[1]}, "done_when": {"within_s": RUN_WITHIN_S}}
    request = {"goal": goal, "robots": [ROBOT], "start_pose": pose(START), **({} if ENV == "pollen" else {"map_mode": "scene"})}
    if ENV == "pollen":
        far = [s.spawn[0] + 0.5, s.spawn[1], s.spawn[2]]
        st, body = s.api("POST", "/goal-runs", dict(request, start_pose=pose(far)))
        run = (body or {}).get("run") or {}
        check("3. a goal whose start pose is 0.5 m from the spawn is accepted: the refusal is the run's state", st == 201 and "id" in run, (st, body))
        if st != 201 or "id" not in run:
            raise Stop(f"the duck's goal was not accepted as a run: {body}")
        refused = wait_for(lambda: s.run(run["id"]).get("state") == "refused" and s.run(run["id"]), 120, 0.5)
        check("3. the run turns refused with reason cannot_place", bool(refused) and str(refused.get("reason")).startswith("cannot_place"), refused or s.run(run["id"]))
        if not refused or not str(refused.get("reason")).startswith("cannot_place"):
            raise Stop("the duck's goal run was not refused as cannot_place")
        st, body = s.api("POST", "/goal-runs", dict(request, goal={**goal, "params": {"x": DUCK_GOAL[0], "y": DUCK_GOAL[1]}}, start_pose=pose(s.spawn)))
        run = (body or {}).get("run") or {}
        check("3. the same goal from the dock is accepted", st == 201 and "id" in run, (st, body))
        if st != 201 or "id" not in run:
            raise Stop(f"the duck's goal from its dock was not accepted: {body}")
        placed = wait_for(lambda: (s.run(run["id"]).get("placement") or {}).get("state") in ("placed", "failed") and s.run(run["id"]).get("placement"), 240, 0.5)
        check("3. the dock start is placed (a restart at the dock), not refused", bool(placed) and placed.get("state") == "placed", placed or s.run(run["id"]))
        if not placed or placed.get("state") != "placed":
            raise Stop("the duck was not placed at its dock")
        seen = placed.get("truth_pose")
        dock_off = math.dist(seen[:2], s.spawn[:2]) if seen else None
        yaw_off = abs(math.remainder(seen[2] - s.spawn[2], math.tau)) if seen else None
        check(f"3. the duck's placement.truth_pose is its dock {s.spawn[:2]} within the stand-up bound ({DOCK_WITHIN_M} m, {DOCK_YAW_WITHIN} rad)",
              bool(seen) and dock_off <= DOCK_WITHIN_M and yaw_off <= DOCK_YAW_WITHIN, (seen, dock_off, yaw_off))
        if not seen or dock_off > DOCK_WITHIN_M or yaw_off > DOCK_YAW_WITHIN:
            raise Stop("the duck's placement truth_pose is not at its dock")
        return str(run["id"])
    st, body = s.api("POST", "/goal-runs", request)
    run = (body or {}).get("run") or {}
    check("3. the goal with a start_pose is accepted", st == 201 and "id" in run, (st, body))
    if st != 201 or "id" not in run:
        raise Stop(f"the goal was refused: {body}")
    placed = wait_for(lambda: (s.run(run["id"]).get("placement") or {}).get("truth_pose"), 120, 0.5)
    row = s.env_row()
    mine = s.referee("runner.truth")
    check("3. the LEGO truth port answers 401 without the token and with a wrong one; the host service gives the token to no caller (not in /environments), and the referee, "
          "which holds it, reads the truth (ADR-0022)", s.truth_status(None) == 401 and s.truth_status("not-the-token") == 401 and "truth_token" not in row
          and "pose" in (mine or {}), (s.truth_status(None), "truth_token" in row, mine))
    off = math.dist(placed[:2], START[:2]) if placed else None
    check(f"3. the goal run's placement.truth_pose is the start {START[:2]} within {PLACED_WITHIN_M} m", bool(placed) and off < PLACED_WITHIN_M,
          (placed, f"{off:.2f} m off" if placed else s.run(run["id"])))
    if not placed or off >= PLACED_WITHIN_M:
        raise Stop("the simulator was not placed at the goal's start")
    return str(run["id"])


def stage_run(s: Stack, run_id: str) -> str:
    run = s.finished(run_id, RUN_WITHIN_S, 1.0)
    check(f"4. the goal run ends within {RUN_WITHIN_S} s", bool(run) and run.get("state") in ENDED, s.run(run_id))
    if not run:
        raise Stop("the goal run did not end")
    st, body = s.observatory(f"/runs?robot={ROBOT}")
    runs = body.get("runs", body) if isinstance(body, dict) else body
    verdicts = [r.get("verdict") for r in runs if isinstance(r, dict)] if st == 200 else []
    check("4. the Observatory's API lists the run with a verdict", any(v not in (None, "") for v in verdicts), (st, verdicts))
    if not any(v not in (None, "") for v in verdicts):
        raise Stop("the Observatory lists no run with a verdict")
    key = run.get("run_key") or ""
    st, body = s.observatory(f"/runs/{key}") if key else (None, None)
    check("4. the Observatory has the goal run under the key Mission Control gives it", st == 200, (key, st))
    if st != 200:
        raise Stop("the Observatory does not have the goal run under its run key")
    return key


def main() -> None:
    results: dict = {}
    keys: list = []

    def staged(name: str) -> None:
        """A stage passed when it ended with no new failed check."""
        results[name] = "PASS" if len(failures) == before[0] else "FAIL"
        before[0] = len(failures)

    before = [len(failures)]
    try:
        check_imports(Path(__file__), Path(__file__).with_name("corepath.py"))
        with Stack(ROBOT, ENV, keep=ARGS.keep) as s:
            staged("inputs")
            s.bring_up()
            staged("bring-up")
            run_id = stage_place(s)
            staged("placement")
            keys.append(stage_run(s, run_id))
            staged("run")
            s.down()
            staged("down")
    except Stop as why:
        check("the session stopped at the first stage that cannot proceed", False, str(why))
    if ARGS.stages_out and not failures and list(results) == ["inputs", "bring-up", "placement", "run", "down"] and set(results.values()) == {"PASS"}:
        Path(ARGS.stages_out).write_text(json.dumps({"stages": results, "run_keys": keys}))
        print(f"core path: the five stages passed; their results are in {ARGS.stages_out} for verify_write.py", flush=True)
    finish(f"core path {ROBOT} on {ENV}")


if __name__ == "__main__":
    main()
