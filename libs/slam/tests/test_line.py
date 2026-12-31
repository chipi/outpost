"""The line a mapper stands behind, a mapper as a program, and the comparison with a true home (RFC-0069). No simulator.
Run: cd libs/slam && uv run python tests/test_line.py"""

import ast
import math
import sys
from pathlib import Path

import homes
import stand_ins
from slam import compare
from slam.line import Answer, Ask, LineError, Map, Moved, Start, View, from_line, to_line
from slam.process import MapperGone, ProcessMapper

HERE = Path(__file__).resolve().parent
failures = []


def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:240]}]" if detail != "" else ""))
    if not cond:
        failures.append(name)


def refused(name, do, kind, words):
    try:
        do()
    except kind as exc:
        ok(name, words in str(exc), exc)
    else:
        ok(name, False, "not refused")


# --- the line ---------------------------------------------------------------------------------------------------------------
view = View(5, "depth", (0.1, 0.0, 0.2), 0.01, [(1.0, 0.5, 0.2)], [(4.0, 0.0, 0.2)])
back = from_line(to_line(view))
ok("a view comes through whole", to_line(back) == to_line(view) and back.points == [[1.0, 0.5, 0.2]])
refused("a number that is none is refused", lambda: to_line(Moved(1, math.nan, 0.0, 0.0)), LineError, "finite")
refused("a time in seconds is refused", lambda: to_line(Moved(1.5, 0.0, 0.0, 0.0)), LineError, "nanoseconds")
refused("a word the line does not have is refused", lambda: from_line('{"is":"moved","t_ns":1,"x":0,"y":0,"yaw":0,"scene":"home"}'), LineError, "scene")
refused("another version is refused", lambda: from_line('{"is":"start","along_per_m":0,"turn_per_rad":0,"version":2}'), LineError, "version")
refused("a map with cells missing is refused", lambda: to_line(Map(1, 0, 0.05, (0, 0), 2, 2, "#..")), LineError, "2 by 2")
refused("a state of its own is refused", lambda: to_line(Answer(1, (0, 0, 0), [[0] * 3] * 3, "fine", 0)), LineError, "lost")

# --- nothing that maps may know the truth -----------------------------------------------------------------------------------
for f in ("line.py", "process.py"):
    tree = ast.parse((HERE.parent / "src/slam" / f).read_text())
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {
        f"{n.module}.{a.name}" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    ok(f"{f} does not know the comparison", not any("compare" in n for n in names))

# --- the bars bite ----------------------------------------------------------------------------------------------------------
clean = homes.Faults(scale_sd=0.0)
faults = homes.profile_faults()
ok("the faults are the profile's", faults.drift_rad_s > 0 and faults.cw_under > 0 and faults.slip_m_per_rad > 0, faults)


def score(home, sensor, faults, mapper=None, seed=1):
    d = homes.Drive(home, sensor, mapper or stand_ins.Wheels(), seed, faults).run()
    return d, {**compare.path(d.start, [a.pose for a in d.answers], d.true), **compare.walls(d.start, d.mapper.map(), home.walls, home.doors)}


for sensor in (homes.DEPTH, homes.LIDAR, homes.SMALL):
    d, good = score(homes.FOUR_ROOMS, sensor, clean)
    ok(f"{sensor.name}: with true wheels the map is the home", good["largest_m"] < 1e-6 and good["off_p95_m"] < 0.08 and not good["shut"],
       {k: v for k, v in good.items() if k != "off_m"})
    d, bad = score(homes.FOUR_ROOMS, sensor, faults)
    ok(f"{sensor.name}: with the robot's own wheels it is worse on every count that matters", bad["largest_m"] > 0.1 and bad["off_p95_m"] > good["off_p95_m"],
       {k: v for k, v in bad.items() if k != "off_m"})
_, turned = score(homes.Home(homes.FOUR_ROOMS.walls, homes.FOUR_ROOMS.doors, (1.9, 1.6, 1.1), [(1.9, 1.6)], (0,)), homes.LIDAR, clean)
ok("a start that is turned lays the map right", turned["off_p95_m"] < 0.1, turned["off_p95_m"])
one = Map(0, 0, 0.05, (0.0, 0.0), 4, 1, "####")
w = compare.walls((0, 0, 0), one, [(0, 0, 0.2, 0), (0, 5, 9, 5)])
ok("one good wall alone does not look perfect", w["off_p95_m"] < 0.05 and w["shown"] < 0.05, w)
gap = Map(0, 0, 0.05, (0.0, 0.0), 20, 1, "." * 20)
ok("a wall the map calls free is counted", compare.walls((0, 0, 0), gap, [(0, 0.02, 1, 0.02)])["opened"] == 1.0)
ok("a door with a wall drawn across it is shut", compare.walls((0, 0, 0), one, [(0, 0, 0.2, 0)], [(0, 0.02, 0.2, 0.02)])["shut"] == [0])

# --- a mapper as a program --------------------------------------------------------------------------------------------------
program = ProcessMapper([sys.executable, str(HERE / "stand_ins.py")], 20.0)
d, apart = score(homes.HALL, homes.DEPTH, faults, program)
program.home()
program.close()
_, inside = score(homes.HALL, homes.DEPTH, faults)
ok("a mapper as a program answers as it does inside", apart == inside, len(d.answers))


def said(code, timeout=20.0):
    p = ProcessMapper([sys.executable, "-c", code], timeout)
    try:
        p.start(Start(0.01, 0.01))
        p.view(view)
    finally:
        p.close()


refused("a mapper that ends is named with its reason", lambda: said("import sys; sys.stdin.readline(); sys.exit('no map here')"), MapperGone, "no map here")
refused("a mapper that says nothing is not waited for without end", lambda: said("import sys; sys.stdin.read()", 1.0), MapperGone, "no answer")
refused("a mapper that chats is refused", lambda: said("import sys; sys.stdin.readline(); print('hello', flush=True); sys.stdin.read()"), MapperGone, "something else")

print(f"{'FAIL' if failures else 'PASS'}: {len(failures)} failed" + (f": {failures}" if failures else ""))
sys.exit(1 if failures else 0)
