"""`outpost-mapping serve` with the real mapper, the Rust `maploc` (libs/slam/maploc), on made-up homes (libs/slam/tests/homes.py, RFC-0069 step 1) replayed through real Unix sockets: a stand-in robot streams the drive's odometry, a stand-in view
socket gives its views (each carrying its sigma, origin and free rays, so the profile names no sensor), one view at a time, and the poses and the map are read from the process's socket. No simulator.

It builds the mapper (cargo, locked, offline where the packages are in this machine's store) and FAILS where cargo is not there: it does not skip.
What it proves: a drive through the process gives the same poses as the same drive straight into the mapper (the process adds and loses nothing); the poses and the map are as good as the bars of libs/slam/tests/test_maploc.py for the lidar; the process
ends the mapper when told.
Run: cd apps/mapping && uv run --frozen python tests/test_real_mapper.py"""

import math
import shutil
import subprocess
import sys
import time
from pathlib import Path

from rig import Checks, Program, RobotServer, ViewServer, jsonrpc, scratch, state, wait_for, write_profile

import homes  # noqa: E402 (rig puts libs/slam/tests on the path)
from slam import compare
from slam.line import Answer, Map, Moved, View
from slam.process import ProcessMapper

check = Checks("MAPPING REAL MAPPER")
CRATE = Path(__file__).resolve().parents[3] / "libs" / "slam" / "maploc"
tmp = scratch("mr-")


def cargo():
    return shutil.which("cargo") or next((str(p) for p in (Path.home() / ".cargo/bin/cargo",) if p.exists()), None)


cg = cargo()
check("cargo is here (a test of the real mapper does not skip)", cg is not None)
if cg is None:
    check.done()
for where in (["--offline"], []):
    built = subprocess.run(["nice", "-n", "12", cg, "build", "--release", "--locked", *where, "-j", "4"], cwd=CRATE, capture_output=True, text=True)
    if not built.returncode or "offline" not in built.stderr:
        break
check("the mapper builds", built.returncode == 0, built.stderr[-600:])
BINARY = str(CRATE / "target/release/maploc")
if built.returncode:
    check.done()


class Recorder:
    """A mapper that only writes down what the drive says, in order."""

    def __init__(self):
        self.said = []

    def start(self, s):
        self.said.append(s)

    def moved(self, m):
        self.said.append(m)

    def view(self, v):
        self.said.append(v)
        return Answer(v.t_ns, (0.0, 0.0, 0.0), [[0.0] * 3] * 3, "ok", 0)

    def close(self):
        pass


def record(home, sensor, seed):
    r = Recorder()
    return homes.Drive(home, sensor, r, seed, homes.profile_faults()).run(), r.said


def answer_of(v: View) -> dict:
    return {"status": "answer", "captured_at_ns": v.t_ns, "points": [list(p[:2]) for p in v.points], "free": [list(p[:2]) for p in v.free], "origin": list(v.origin), "sigma_m": v.sigma_m, "sensor": v.sensor}


def straight(home, sensor, seed):
    """The drive's messages straight into the mapper: its poses, and its map."""
    said = record(home, sensor, seed)[1]
    m = ProcessMapper([BINARY], 30.0)
    poses = []
    for x in said:
        if isinstance(x, View):
            poses.append(m.view(x))
        elif isinstance(x, Moved):
            m.moved(x)
        else:
            m.start(x)
    shape = m.map()
    m.close()
    return poses, shape


def through(name, home, sensor, seed):
    """The drive through the process, one view at a time. Returns (the drive, the poses as the process gave them, the states, the map, the seconds)."""
    d, said = record(home, sensor, seed)
    start = said[0]
    prof = write_profile(tmp / f"{name}.json", odometry={"along_per_m": start.along_per_m, "turn_per_rad": start.turn_per_rad}, sensor=False)
    robot, view = RobotServer(tmp / f"{name}-r.sock"), ViewServer(tmp / f"{name}-v.sock")
    views = [x for x in said if isinstance(x, View)]
    view.answer = answer_of(views[0])
    prog = Program(tmp, prof, robot, view, [BINARY], ("--answer-timeout-s", "30"), name=name)
    assert prog.wait_ready(), prog.err()
    assert robot.wait_subscribed(), prog.err()
    client = jsonrpc.Client(prog.sock, timeout=60.0)
    poses, states, k = [], [], 0
    t0 = time.monotonic()
    for x in said:
        if isinstance(x, Moved):
            robot.push(state(x.t_ns, x.x, x.y, x.yaw))
        elif isinstance(x, View):
            if k:
                view.answer = answer_of(x)
            k += 1
            got = wait_for(lambda: (s := client.call("map.status"))["counts"]["views"] >= k and s, timeout=60.0, step=0.002)
            assert got and got["state"]["t_ns"] == x.t_ns, (k, got, prog.err())
            poses.append(got["state"])
    took = time.monotonic() - t0
    grid = client.call("map.grid")
    client.close()
    kids = Path(f"/proc/{prog.proc.pid}/task/{prog.proc.pid}/children").read_text().split()
    prog.stop()
    exit_code = prog.exit_code()
    robot.close(), view.close()
    prog.mapper_left = [k for k in kids if Path(f"/proc/{k}").exists()]
    prog.mapper_was = kids
    return d, poses, grid, took, exit_code, prog


# ---- a short drive, the same through the process and straight in -------------------------------------------------------------------------------
d, got, grid, took, code, prog = through("hall", homes.HALL, homes.DEPTH, 1)
direct, direct_map = straight(homes.HALL, homes.DEPTH, 1)
check("every view of the hall drive was answered", len(got) == len(direct) > 200, (len(got), len(direct)))
gap = max(math.dist((a["pose"]["x"], a["pose"]["y"]), b.pose[:2]) for a, b in zip(got, direct) if a["pose"])
check("the process's poses are the mapper's own, view by view: the same to a micrometre", gap < 1e-6 and all(a["state"] == b.state for a, b in zip(got, direct)), gap)
check("... and so is the map it gives: the same cells", grid["cells"] == direct_map.cells and (grid["width"], grid["height"]) == (direct_map.width, direct_map.height) and grid["origin"] == list(direct_map.origin), (grid["width"], grid["height"]))
check("SIGTERM ended the process, and the mapper with it", code == 0 and len(prog.mapper_was) == 1 and not prog.mapper_left, (code, prog.mapper_was, prog.mapper_left))

# ---- the lidar in the four rooms, against the bars of test_maploc --------------------------------------------------------------------------------
d, got, grid, took, code, prog = through("four", homes.FOUR_ROOMS, homes.LIDAR, 1)
poses = [(s["pose"]["x"], s["pose"]["y"], s["pose"]["yaw"]) for s in got if s["pose"]]
shape = Map(grid["t_ns"], grid["map"], grid["res_m"], tuple(grid["origin"]), grid["width"], grid["height"], grid["cells"])
mine, wheels = compare.path(d.start, poses, d.true), compare.path(d.start, d.wheels, d.true)
w = compare.walls(d.start, shape, d.home.walls, d.home.doors)
print(f"four rooms, lidar, through the process: {len(got)} views in {took:.0f} s, largest {mine['largest_m']:.2f} m, end {mine['end_m']:.2f} m (the wheels' {wheels['end_m']:.2f}), shown {w['shown']:.2f}, "
      f"off p95 {w['off_p95_m']:.2f}, doors shut {len(w['shut'])}/{len(d.home.doors)}, states {sorted({s['state'] for s in got})}")
check("every view was answered with a pose", len(poses) == len(got) > 1000, (len(poses), len(got)))
check("the place is within 0.3 m on the whole way, and ends within 0.1 m (the wheels' is far off)", mine["largest_m"] < 0.3 and mine["end_m"] < 0.1 and mine["end_m"] < wheels["end_m"] / 4, (mine["largest_m"], mine["end_m"], wheels["end_m"]))
check("most of the true wall is drawn, near it, and no door is shut", w["shown"] > 0.7 and w["off_p95_m"] < 0.25 and not w["shut"], (w["shown"], w["off_p95_m"], w["shut"]))
check("the map's cells are the navigator's letters, and the process is never lost on the way", set(grid["cells"]) <= set("#.?") and all(s["state"] != "lost" for s in got), sorted({s["state"] for s in got}))
check("the same on the long drive", code == 0 and len(prog.mapper_was) == 1 and not prog.mapper_left, (code, prog.mapper_was, prog.mapper_left))

shutil.rmtree(tmp, ignore_errors=True)
check.done()
