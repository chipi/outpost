"""The core path on a `real` environment (DUCK-BRINGUP.md N2; ADR-0040 decisions 3, 4 and 11; ADR-0022): the same five stages as test_core_path.py, with a brick that is a stand-in.
Mission Control lists the robot's `real` environment, asks the host service for `up`, and gives a goal to the referee the service started beside it: no simulator row, no
placement (the operator's word), no truth connection, and a run in the Observatory that says `real`.

    cd apps/mission-control && uv run python tests/test_real_core_path.py [--keep]

Nothing here talks to a real robot. The brick is `nxt-web --fake` and the connector in front of it is an operator's `outpost-connect` (tests/standin.py, the one place a Mission Control
test starts such a program); the installation names their addresses in the robot's `connections`, as an operator names a real NXT's. The host service's `real` driver starts nothing of
them. Not in `make test-core-path` (ADR-0040 decision 11: a stack of processes); `make test-mission-control` runs it."""

import argparse
import json
import sys
import tempfile
from pathlib import Path

from common import check, failures, finish
from corepath import API, ENDED, Stack, Stop, call, check_imports, free_port, scratch_root, wait_for
from standin import nxt_beside_real_brick, stop_process

ROBOT = "nxt-shooterbot"
RUN_WITHIN_S = 120
GOAL = (0.5, 0.0)       # inside the fake brick's wall, 1 m away all round (standin.py fixes its range: the clock's 20 to 100 cm walled the robot in)

ap = argparse.ArgumentParser()
ap.add_argument("--keep", action="store_true")
ARGS = ap.parse_args()


def main() -> None:
    brick = None
    folder = Path(tempfile.mkdtemp(prefix="rb-", dir=scratch_root()))        # short: a Unix socket's path is at most 107 bytes
    try:
        check_imports(Path(__file__), Path(__file__).with_name("corepath.py"))
        brick = nxt_beside_real_brick(folder, free_port(), free_port())
        connections = {"nxt-gate": brick["gate"], "nxt-robot": brick["robot"], "nxt-depth": brick["depth"]}
        with Stack(ROBOT, "real", robots={"connections": connections}, entry={"allow_real_runs": True}, keep=ARGS.keep) as s:
            s.bring_up()
            row = s.env_row()
            check("2. the host service gives the real robot's gate (the brick's, as the installation names it) and a referee, and no truth address",
                  row.get("gate") == brick["gate"] and bool(row.get("referee")) and "truth" not in row and "truth_token" not in row, row)
            check("2. its host is of the kind `real`: a host with no truth, not a simulator's", (row.get("host_json") or {}).get("kind") == "real", row.get("host_json"))
            status = s.referee("runner.status")
            check("2. the referee answers, with no goal yet and no truth connection counted", (status or {}).get("goals") == 0 and (status or {}).get("truth_connections") == {"checks": 0, "max": None}, status)

            # RFC-0014's simulator-first rule (a real run needs a passing simulator run of the goal within 24 h) is Mission Control's own and untouched here: this goal opts out of it, as an operator's may
            request = {"goal": {"kind": "point", "params": {"x": GOAL[0], "y": GOAL[1]}, "done_when": {"within_s": 60}, "sim_first": False}, "robots": [ROBOT],
                       "start_pose": {"x": 0.0, "y": 0.0, "yaw": 0.0}}
            st, body = s.api("POST", "/goal-runs", request)
            run = (body or {}).get("run") or {}
            check("3. a goal with a start_pose is accepted on the real environment", st == 201 and "id" in run, (st, body))
            if st != 201 or "id" not in run:
                raise Stop(f"the goal was not accepted: {body}")
            finished = s.finished(run["id"], RUN_WITHIN_S, 1.0)
            check("3. the run is given to the referee and the goal is reached (on the stand-in brick, a wall 1 m away all round, the goal 0.5 m ahead), under the referee's key",
                  bool(finished) and finished.get("state") == "reached" and bool(finished.get("run_key")), finished or s.run(run["id"]))
            if not finished or finished.get("state") != "reached":
                print("the run:", json.dumps({k: finished.get(k) for k in ("state", "reason", "run_key", "placement", "decisions")} if finished else s.run(run["id"]))[:1200], flush=True)
                print("the referee's log:", s.log_tail("host", 600), "|", (s.entry_folder / "referee.log").read_text()[-900:] if (s.entry_folder / "referee.log").is_file() else "", flush=True)
            if not finished:
                raise Stop("the goal run did not end")
            check("3. its placement is the operator's word: `by_hand`, no truth pose", (finished.get("placement") or {}).get("state") == "by_hand"
                  and not (finished.get("placement") or {}).get("truth_pose"), finished.get("placement"))
            status = s.referee("runner.status")
            last = (status or {}).get("last_goal") or {}
            check("4. the referee ran the goal: one goal, no truth connection (checks made, none found), no truth sampled, the truth not available",
                  (status or {}).get("goals") == 1 and (status.get("truth_connections") or {}).get("max") in (0, None) and last.get("truth_samples") == 0
                  and (last.get("evaluator_truth") or {}).get("available") is False, status)
            check("4. ... and it asked for no truth: `runner.truth` is refused", ((s.referee("runner.truth") or {}).get("error") or {}).get("code") == "no_truth", s.referee("runner.truth"))
            key = finished.get("run_key") or ""
            st, record = s.observatory(f"/runs/{key}") if key else (None, None)
            check("4. the Observatory has the goal run under the key Mission Control gives it", st == 200, (key, st))
            summaries = [json.loads(f.read_text()) for f in sorted(s.nav_folder().rglob("runner.json")) if key.rsplit("/", 1)[-1] in str(f)]
            mine = summaries[0] if summaries else {}
            seen = record if isinstance(record, dict) else {}
            check("4. its record says real: the Observatory has no simulator for it and no truth to judge it by, and the referee's own record of the goal is the real build's (`sim@real`)",
                  seen.get("simulator") is None and (seen.get("evaluator_truth") or {}).get("available") is False and (mine.get("build") or {}).get("sim") == "real"
                  and (mine.get("evaluator_truth") or {}).get("available") is False, ({k: seen.get(k) for k in ("simulator", "evaluator_truth")}, mine.get("build")))
            check("4. truth_connections is 0: none of the navigator's connections to the referee's own port (the one route a real host has) was found, in as many checks as the goal ran",
                  (mine.get("truth_connections") or {}).get("max") in (0, None) and mine.get("truth_samples") == 0 and mine.get("truth_checked") == [], mine.get("truth_connections"))
            s.down()
    except Stop as why:
        check("the session stopped at the first stage that cannot proceed", False, str(why))
    finally:
        for p in (brick or {}).get("procs", []):
            stop_process(p)
    finish("core path on the real environment of a stand-in brick")


if __name__ == "__main__":
    main()
