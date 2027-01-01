"""NOT in CI (a simulator): the square that tests a turning calibration (docs/wip/TURN-CALIBRATION.md). In the calibration's empty room the camera robot drives a 2 m square LAPS times round to the
right, then to the left, a corner a goal; what its odometry counted is laid beside the simulator's truth. It measures nothing the robot uses.

    outpost-host lock -- uv run --frozen python tests/sim_turn_square.py --out FOLDER [--share 0.02,0.025]

--share: the values of gyro_cw_short to drive with, each in a copy of the profile in this run's own folder."""

import argparse
import json
import math
import shutil
import time
from pathlib import Path

from common import check, finish
from corepath import Stop, check_imports, pose, wait_for
from runfile import scenefile
from sim_made_world import WithWorkshop
from sim_turn_scale import ENV, ROBOT, ROOM, with_share

LAPS, WITHIN_S, STAND_S = 3, 90, 3.0        # it stands before every corner, as when it draws its own map: a gyro's drift is learned only while the robot stands
RIGHT = [(2.0, 0.0), (2.0, -2.0), (0.0, -2.0), (0.0, 0.0)]       # from where the robot starts, ahead and to its left: no map is given, so it counts from there
WAYS = {"right": ((-2.5, 1.0, 0.0), RIGHT), "left": ((-2.5, -1.0, 0.0), [(x, -y) for x, y in RIGHT])}        # the starts are the room's


def turned(rows: list) -> tuple:
    """(degrees turned left, degrees turned right) along the headings."""
    left = right = 0.0
    for a, b in zip(rows, rows[1:]):
        d = math.remainder(b - a, math.tau)
        left, right = left + max(d, 0.0), right + min(d, 0.0)
    return math.degrees(left), math.degrees(right)


def end_in_start(a, b) -> tuple:
    c, s = math.cos(a[2]), math.sin(a[2])
    return c * (b[0] - a[0]) + s * (b[1] - a[1]), c * (b[1] - a[1]) - s * (b[0] - a[0])


def drive(s, way: str) -> dict:
    start, corners = WAYS[way]
    s.referee("runner.place", {"start_pose": pose(start)})
    placed = wait_for(lambda: (p := (s.referee("runner.status").get("placement") or {})).get("state") in ("placed", "failed") and p, 180, 1.0)
    if not placed or placed["state"] != "placed":
        raise Stop(f"not placed: {placed}")
    odom, truth = {}, {}
    for i, (x, y) in enumerate(corners * LAPS):
        time.sleep(STAND_S)
        said = s.referee("goal.start", {"kind": "point", "params": {"x": x, "y": y}, "done_when": {"within_s": WITHIN_S}, "goal_run": {"id": i + 1, "name": f"{way} corner {i + 1}"}}, timeout=180.0)
        if "run_key" not in said:
            raise Stop(f"corner {i + 1} not taken: {said}")
        st = wait_for(lambda: (q := s.referee("goal.status")).get("state") != "running" and q, WITHIN_S + 60, 0.5)
        if not st or st["state"] != "reached":
            raise Stop(f"corner {i + 1} not reached: {st}")
        folder = s.nav_folder() / said["run_key"].split("/")[-1]
        wait_for(lambda: (folder / "runner.json").is_file(), 60)
        for line in open(folder / "ticks.jsonl"):
            k = json.loads(line)
            if k.get("odom_raw") and k.get("odom_raw_t_ns"):
                odom[k["odom_raw_t_ns"]] = k["odom_raw"]
        for line in open(folder / "truth.jsonl"):
            k = json.loads(line)
            if k.get("pose"):
                truth[k["wall_ns"]] = k["pose"]
    t = sorted(odom)
    o = [odom[k] for k in t]
    at = sorted(k for k in truth if t[0] <= k <= t[-1])
    r = [truth[k] for k in at]
    (ol, oright), (tl, tright) = turned([p[2] for p in o]), turned([p[2] for p in r])
    a, b = end_in_start(o[0], o[-1]), end_in_start(r[0], r[-1])
    return {"way": way, "seconds": round((t[-1] - t[0]) / 1e9), "counted_deg": [round(ol, 1), round(oright, 1)], "true_deg": [round(tl, 1), round(tright, 1)],
            "heading_error_deg": round((ol + oright) - (tl + tright), 2), "end_error_m": round(math.dist(a, b), 3)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--share", default="0.02,0.025")
    a = ap.parse_args()
    check_imports(Path(__file__), Path(__file__).with_name("corepath.py"))
    a.out.mkdir(parents=True)
    for v in (float(x) for x in a.share.split(",")):
        with WithWorkshop(ROBOT, ENV, prefix="ts-", seed_profile=with_share(v, a.out)) as s:
            if not wait_for(lambda: s.worlds("GET")[0] == 200, 60):
                raise Stop("the Workshop did not come up: " + s.log_tail("workshop", 600))
            st, w = s.worlds("POST", "", {"description": ROOM})
            check("the room is made", st == 201, (st, w))
            if not s.up_in(scenefile.content_id(s.worlds("GET", f"/{w['id']}")[1]["scene"])):
                raise Stop(f"the robot did not come up: {s.host('GET', '/status')[1]}")
            try:
                for way in WAYS:
                    row = {"share": v, **drive(s, way)}
                    print("SQUARE", json.dumps(row), flush=True)
                    with open(a.out / "squares.jsonl", "a") as f:
                        f.write(json.dumps(row) + "\n")
                    check(f"with {v:g}, {LAPS} times round to the {way}", True)
            finally:
                if s.nav_folder().is_dir():
                    shutil.copytree(s.nav_folder(), a.out / f"nav-{v:g}")


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        check("stopped at the first step that cannot proceed", False, str(exc))
    finish("TURN SQUARE")
