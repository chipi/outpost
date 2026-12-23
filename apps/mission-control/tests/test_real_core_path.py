"""The core path on a `real` environment (DUCK-BRINGUP.md N2; ADR-0040 decisions 3, 4 and 11; ADR-0022): the same five stages as test_core_path.py, with a brick that is a stand-in.
Mission Control lists the robot's `real` environment, asks the host service for `up`, and gives a goal to the referee the service started beside it: no simulator row, no
placement (the operator's word), no truth connection, and a run in the Observatory that says `real`.

    cd apps/mission-control && uv run python tests/test_real_core_path.py [--keep]

Nothing here talks to a real robot. The brick is `nxt-web --fake` and the connector in front of it is an operator's `outpost-connect` (tests/standin.py, the one place a Mission Control
test starts such a program); the installation names their addresses in the robot's `connections`, as an operator names a real NXT's. The host service's `real` driver starts nothing of
them. The sensor reader (ADR-0042's amendment of 2026-12-22 (second), integration step d6): the host service's `real` driver starts libs/sensor's own reader (`--device fake`, no camera) for a robot whose
profile names a sensor page with a driver, gives it the brick's gate, and publishes its addresses in the row; a unit that is not there leaves the robot up with a failed reader row.
Not in `make test-core-path` (ADR-0040 decision 11: a stack of processes); `make test-mission-control` runs it."""

import argparse
import json
import os
import socket
import sys
import tempfile
from pathlib import Path

from common import check, failures, finish
from corepath import API, ENDED, Stack, Stop, call, check_imports, free_port, scratch_root, wait_for
from standin import nxt_beside_real_brick, stop_process

ROBOT = "nxt-shooterbot"
RUN_WITHIN_S = 120
GOAL = (0.5, 0.0)       # inside the fake brick's wall, 1 m away all round (standin.py fixes its range: the clock's 20 to 100 cm walled the robot in)

REPO = Path(__file__).resolve().parents[3]
READER = REPO / "libs" / "sensor" / ".venv" / "bin" / "outpost-sensor"
FAKE_SERIAL = "FAKE0001"       # libs/sensor's fake device's own serial

ap = argparse.ArgumentParser()
ap.add_argument("--keep", action="store_true")
ARGS = ap.parse_args()


def rpc(address: str, method: str, **params) -> dict:
    host, _, port = address.rpartition(":")
    with socket.create_connection((host, int(port)), timeout=5) as s:
        s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}) + "\n").encode())
        return json.loads(s.makefile().readline())


def reader_world(folder: Path, connections: dict, with_unit: bool) -> dict:
    """`robots` and `top` for a Stack: the NXT's profile with a camera that names the page `fakecam` (its driver is `fake`), a private catalog with that page, and a units file that has
    the unit on the camera's port, or none."""
    page = folder / "catalog" / "sensors" / "fakecam"
    page.mkdir(parents=True, exist_ok=True)
    (page / "sensor.json").write_text(json.dumps({"sensor_version": 1, "id": "fakecam", "driver": "fake"}))
    unit = {"sensor": "fakecam", "serial": FAKE_SERIAL, "hardware_revision": None, "firmware": None, "where": {"robot": ROBOT, "port": "usb1"}, "since": "2026-12-01", "acquired": None,
            "status": "ok", "history": [], "calibration": {}, "notes": ""}
    units = folder / ("units.json" if with_unit else "units-none.json")
    units.write_text(json.dumps({"U-1": unit} if with_unit else {}))
    profile = json.loads((REPO / "robots" / ROBOT / "profile.json").read_text())
    profile["sensors"]["cam"] = {"kind": "depth_image", "sensor": "fakecam", "port": "usb1"}
    (folder / "profile.json").write_text(json.dumps(profile))
    return {"robots": {"connections": connections, "profile": str(folder / "profile.json")}, "top": {"catalog": str(folder / "catalog"), "units": str(units)}}


def reader_stage(folder: Path, connections: dict, brick: dict) -> None:
    if not READER.exists():
        raise Stop(f"{READER} is not built: cd libs/sensor && uv sync --frozen")
    world = reader_world(folder, connections, True)
    with Stack(ROBOT, "real", entry={"allow_real_runs": True}, keep=ARGS.keep, prefix="rr-", **world) as s:
        s.bring_up()
        row = s.env_row()
        mine = ((row.get("sensors") or {}).get(ROBOT) or {}).get(ROBOT) or {}
        check("6. the real robot is up and its row publishes the reader the profile's page names: ws, control, recordings and a device that has the unit's serial",
              row.get("up") is True and mine.get("ws", "").startswith("ws://127.0.0.1:") and (mine.get("device") or {}).get("serial") == FAKE_SERIAL, row)
        pid_file = s.entry_folder / f"outpost-sensor-{ROBOT}.pid"
        pid = int(pid_file.read_text()) if pid_file.is_file() else 0
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace") if pid else ""
        check("6. the reader was started with the page's driver, the unit's serial, the brick's gate and free ports", "--device fake" in cmd and f"--serial {FAKE_SERIAL}" in cmd
              and f"--gate {brick['gate']}" in cmd and "--ws-port 0" in cmd, cmd)
        st, body = s.api("GET", f"/robots/{ROBOT}/readers")
        check("6. Mission Control lists the reader from the host service's status, view only (name, ws, device, contract)", st == 200 and [r.get("name") for r in body.get("readers", [])] == [ROBOT]
              and body["readers"][0].get("ws") == mine.get("ws"), (st, body))
        read = rpc(mine["control"], "device.identity")
        watched = rpc(mine["control"], "controller.acquire")
        refused = rpc(mine["control"], "settings.apply", settings={})
        check("6. a read answers, watching needs no lease, and a setting is refused with `lease_not_held`: the reader asked the brick's gate, which nobody holds",
              "result" in read and watched.get("result") == {"controller": True} and refused.get("error", {}).get("data", {}).get("code") == "lease_not_held", (read, watched, refused))
        s.down()
        gone = bool(wait_for(lambda: not Path(f"/proc/{pid}").exists() or "outpost-sensor" not in Path(f"/proc/{pid}/cmdline").read_text(), 30, 0.5))
        check("6. down stops the reader: no process, no pid file, no address file", gone and not pid_file.exists() and not (s.entry_folder / "outpost-sensor.address.json").exists(),
              sorted(p.name for p in s.entry_folder.iterdir()))
    world = reader_world(folder, connections, False)
    with Stack(ROBOT, "real", entry={"allow_real_runs": True}, keep=ARGS.keep, prefix="rn-", **world) as s:
        s.bring_up()
        row = s.env_row()
        mine = ((row.get("sensors") or {}).get(ROBOT) or {}).get(ROBOT) or {}
        check("6. a camera with no unit on its port does not stop the robot: it is up with its gate, its reader row says failed and which port, and no reader was started",
              row.get("up") is True and row.get("gate") == brick["gate"] and mine.get("state") == "failed" and "usb1" in mine.get("reason", "")
              and not list(s.entry_folder.glob("outpost-sensor*")), (row.get("up"), mine))
        st, body = s.api("GET", f"/robots/{ROBOT}/readers")
        check("6. ... and Mission Control lists it as failed, with the reason and no address", st == 200 and [(r.get("name"), r.get("state"), "usb1" in r.get("reason", ""), "ws" in r) for r in body.get("readers", [])] == [(ROBOT, "failed", True, False)], (st, body))
        s.down()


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
        reader_stage(folder, connections, brick)
    except Stop as why:
        check("the session stopped at the first stage that cannot proceed", False, str(why))
    finally:
        for p in (brick or {}).get("procs", []):
            stop_process(p)
    finish("core path on the real environment of a stand-in brick")


if __name__ == "__main__":
    main()
