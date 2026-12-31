"""NOT in CI (a simulator): how much of a right turn the camera robot's gyro leaves out, measured by the robot itself against a wall (docs/wip/TURN-CALIBRATION.md), started and kept in Mission
Control as an operator does. The robot stands in an empty room made for it, 1.5 m from a wall; the value it runs with is changed, and each run must find the same one.

    outpost-host lock -- uv run --frozen python tests/sim_turn_scale.py --out FOLDER [--from 0,0.02,0.04] [--at X,Y,YAW]

With --at it stands there in the furnished home instead of the empty room.

A run's own answer is judged by the simulator's truth (`check`), which the robot never sees: within CLOSE of it, each way."""

import argparse
import json
import shutil
import time
from pathlib import Path

from common import check, finish
from corepath import REPO, WORLD, Stop, check_imports, pose, wait_for
from runfile import scenefile
from sim_made_world import WithWorkshop

ROBOT, ENV, CLOSE, WITHIN_S = "ev3-base-oak", "mujoco", 0.001, 400
ROOM = {"world": 1, "name": "One wall to turn by", "kind": "room", "steps": [
    {"do": "site", "size": [5, 6], "start": [3.5, 3, 0]}, {"do": "room", "name": "Room", "rect": [0, 5, 0, 6]}]}


def with_share(v: float, folder: Path) -> Path:
    """The registered profile with another gyro_cw_short (none at 0), written in `folder`."""
    own = json.loads((REPO / "robots" / ROBOT / "profile.json").read_text())
    odo = own["variants"]["sim"]["localisation"]["odometry"]
    if v:
        odo["gyro_cw_short"] = v
    else:
        odo.pop("gyro_cw_short")
        odo["provenance"].pop("gyro_cw_short")
    path = folder / f"profile-{v:g}.json"
    path.write_text(json.dumps(own, indent=1))
    return path


def measured(s) -> dict:
    path = f"/robots/{ROBOT}/calibration"
    listed = [p["id"] for p in s.j("GET", path)["calibration"]["procedures"]]
    check("Mission Control offers it for this robot", "turn_scale" in listed, listed)
    st, b = s.api("POST", path, {"procedure": "turn_scale"})
    if st != 201:
        raise Stop(f"not started: {b}")
    end, last = time.monotonic() + WITHIN_S, None
    while time.monotonic() < end:
        run = s.j("GET", path)["calibration"]["run"]
        if run["step"] != last:
            print(time.strftime("%H:%M:%S"), run["phase"], run["step"] or "", flush=True)
            last = run["step"]
        if run["phase"] != "running":
            return run
        time.sleep(0.5)
    raise Stop("it did not end")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--from", dest="start", default="0,0.02,0.04", help="the values the robot runs with, one bring-up each")
    ap.add_argument("--at", help="x,y,yaw in the furnished home, 1 to 2 m from a flat wall and facing it")
    a = ap.parse_args()
    check_imports(Path(__file__), Path(__file__).with_name("corepath.py"))
    a.out.mkdir(parents=True)
    found = {}
    for v in (float(x) for x in a.start.split(",")):
        with WithWorkshop(ROBOT, ENV, prefix="tc-", seed_profile=with_share(v, a.out)) as s:
            try:
                if not wait_for(lambda: s.worlds("GET")[0] == 200, 60):
                    raise Stop("the Workshop did not come up: " + s.log_tail("workshop", 600))
                if a.at:
                    world = WORLD
                else:
                    st, w = s.worlds("POST", "", {"description": ROOM})
                    check("the room is made", st == 201, (st, w))
                    world = scenefile.content_id(s.worlds("GET", f"/{w['id']}")[1]["scene"])
                if not s.up_in(world):
                    raise Stop(f"the robot did not come up: {s.host('GET', '/status')[1]}")
                if a.at:
                    s.referee("runner.place", {"start_pose": pose(tuple(float(x) for x in a.at.split(",")))})
                    placed = wait_for(lambda: (p := (s.referee("runner.status").get("placement") or {})).get("state") in ("placed", "failed") and p, 180, 1.0)
                    if not placed or placed["state"] != "placed":
                        raise Stop(f"not placed: {placed}")
                run = measured(s)
                (a.out / f"run-{v:g}.json").write_text(json.dumps(run, indent=1))
                print(json.dumps({k: run[k] for k in ("phase", "reason", "measured", "check", "value")}), flush=True)
                check(f"from {v:g}: measured", run["phase"] == "measured", run["reason"])
                if run["phase"] != "measured":
                    continue
                m, truth = run["measured"], (run["check"] or {}).get("turned_deg") or {}
                for way in ("right", "left"):
                    said, real = m[way]["wall_deg"], abs(truth.get(f"{way}-{m[way]['turns']}", 0.0))
                    check(f"from {v:g}: what the wall said it turned {way} is what it turned, within {CLOSE:.1%}", real and abs(said / real - 1) <= CLOSE, (said, real))
                found[v] = run["value"]
                kept = s.api("POST", f"/robots/{ROBOT}/calibration/keep", {})[1]
                check(f"from {v:g}: it is kept as the next version", (kept.get("run") or {}).get("phase") == "kept", kept)
            finally:
                for name in ("gate.log", "referee.log"):
                    if (s.entry_folder / name).is_file():
                        shutil.copy(s.entry_folder / name, a.out / f"{v:g}-{name}")
    print("found", found, flush=True)
    check(f"whatever it ran with, it finds the same value within {CLOSE:g}", len(found) == len(a.start.split(",")) and max(found.values()) - min(found.values()) <= CLOSE, found)


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        check("stopped at the first step that cannot proceed", False, str(exc))
    finish("TURN SCALE")
