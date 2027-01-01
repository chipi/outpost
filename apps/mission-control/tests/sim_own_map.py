"""NOT in CI (a simulator): the camera robot in a home it does not know (RFC-0069 step 4). It is told to explore with `map_mode: live`: no map is given, it draws its own from its depth camera and drives on it.
The goal goes to the robot's own referee, as a test run's does; no vision model is asked.

    outpost-host lock -- uv run --frozen python tests/sim_own_map.py --out FOLDER [--minutes 20] [--start 0,2.3,1.5708]

FOLDER keeps the run's folder (truth.jsonl, ticks.jsonl, runner.json), the mapper's log, and maps.jsonl: the robot's own map every MAP_EVERY seconds, read from the mapping process beside the navigator."""

import argparse
import json
import shutil
import tempfile
import time
from pathlib import Path

from common import check, finish
from corepath import Stack, Stop, check_imports, pose, wait_for
from runfile import jsonrpc

ROBOT, ENV, MAP_EVERY = "ev3-base-oak", "mujoco", 15.0
ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True, type=Path)
ap.add_argument("--minutes", type=float, default=20.0)
ap.add_argument("--start", default="0,2.3,1.5708")
ARGS = ap.parse_args()
START = tuple(float(v) for v in ARGS.start.split(","))


def own_map(since: float) -> dict | None:
    socks = [p for p in Path(tempfile.gettempdir()).glob("nr-*/map.sock") if p.stat().st_mtime >= since]
    if not socks:
        return None
    try:
        rpc = jsonrpc.Client(max(socks, key=lambda p: p.stat().st_mtime), timeout=5.0)
        try:
            return {"wall_ns": time.time_ns(), "status": rpc.call("map.status"), "grid": rpc.call("map.grid")}
        finally:
            rpc.close()
    except Exception as exc:      # noqa: BLE001 - a map not read now is read the next time
        return {"wall_ns": time.time_ns(), "error": f"{type(exc).__name__}: {exc}"}


def drive(s: Stack, since: float) -> dict:
    s.referee("runner.place", {"start_pose": pose(START)})
    placed = wait_for(lambda: (p := (s.referee("runner.status").get("placement") or {})).get("state") in ("placed", "failed") and p, 180, 1.0)
    check("the robot is placed", bool(placed) and placed["state"] == "placed", placed)
    said = s.referee("goal.start", {"kind": "explore", "params": {}, "budget": {"minutes": ARGS.minutes}, "goal_run": {"id": 1, "name": "explore a home it does not know"}, "map_mode": "live",
                                    "start_pose": pose(START)}, timeout=180.0)
    check("the goal is taken on a map of its own", "run_key" in said, said)
    if "run_key" not in said:
        raise Stop(f"not taken: {said}")
    end, last = time.monotonic() + ARGS.minutes * 60 + 90, None
    with open(ARGS.out / "maps.jsonl", "w") as f:
        while time.monotonic() < end:
            st = s.referee("goal.status")
            got = own_map(since)
            f.write(json.dumps(got) + "\n")
            f.flush()
            now = ((got or {}).get("status") or {}).get("state") or {}
            line = f"{st.get('state')} legs {(st.get('progress') or {}).get('legs')} pose {[round(v, 2) for v in st['pose']] if st.get('pose') else None} map {now.get('state')} {now.get('why') or ''}"
            if line != last:
                print(time.strftime("%H:%M:%S"), line, flush=True)
            last = line
            if st.get("state") != "running":
                break
            time.sleep(MAP_EVERY)
    folder = s.nav_folder() / said["run_key"].split("/")[-1]
    wait_for(lambda: (folder / "runner.json").is_file(), 60)
    return {"state": st.get("state"), "reason": st.get("reason"), "result": st.get("result"), "run": folder.name, "start": START}


def main() -> None:
    check_imports(Path(__file__), Path(__file__).with_name("corepath.py"))
    ARGS.out.mkdir(parents=True)
    since = time.time()
    with Stack(ROBOT, ENV, prefix="om-") as s:
        try:
            s.bring_up()
            r = drive(s, since)
            (ARGS.out / "drive.json").write_text(json.dumps(r, indent=1))
            print(json.dumps(r)[:1500], flush=True)
            check("the tour ended by itself", r["state"] == "done" and (r["result"] or {}).get("ended_by") == "no_frontier_left", r)
        finally:
            if s.nav_folder().is_dir():
                shutil.copytree(s.nav_folder(), ARGS.out / "nav", dirs_exist_ok=True)
            if (runs := s.data / "runs").is_dir():        # the recording with the true path in it: what the Observatory opens
                shutil.copytree(runs, ARGS.out / "data" / "runs", dirs_exist_ok=True)
            for name in ("gate.log", "referee.log"):
                if (s.entry_folder / name).is_file():
                    shutil.copy(s.entry_folder / name, ARGS.out / name)


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        check("the drive stopped at the first step that cannot proceed", False, str(exc))
    finish("A HOME IT DOES NOT KNOW")
