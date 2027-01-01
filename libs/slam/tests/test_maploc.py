"""The Rust mapper `maploc` behind the line, on the made-up homes (RFC-0069 step 1). No simulator.
Run: cd libs/slam && uv run python tests/test_maploc.py

It builds the program (cargo, the locked packages), runs its own tests, and drives homes.py's three homes with a depth camera and a lidar, three seeds each, with the
simulated robot's own wheel and gyro faults. Every drive prints its numbers; only what holds with a clear margin on all of them is a
check. The rest are numbers to read. Without cargo it says so and exits 0: that is a skip, not a pass."""

import dataclasses
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

import homes
from slam import compare
from slam.process import ProcessMapper

HERE = Path(__file__).resolve().parent
CRATE = HERE.parent / "maploc"
failures = []


def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:240]}]" if detail != "" else ""))
    if not cond:
        failures.append(name)


def cargo():
    return shutil.which("cargo") or next((str(p) for p in (Path.home() / ".cargo/bin/cargo",) if p.exists()), None)


class Timed(ProcessMapper):
    """The program, with the time each answer took."""

    def __init__(self, command):
        super().__init__(command, 30.0)
        self.took, self.events, self.states = [], [], []

    def view(self, view):
        t = time.perf_counter()
        a = super().view(view)
        self.took.append(time.perf_counter() - t)
        self.events += [e["what"] for e in a.events]
        self.states.append(a.state)
        return a


def drive(binary, home, sensor, seed):
    mapper = Timed([binary])
    t = time.perf_counter()
    d = homes.Drive(home, sensor, mapper, seed, homes.profile_faults()).run()
    d.computing_s = time.perf_counter() - t
    d.shape = mapper.map()
    mapper.close()
    return d


def row(name, d):
    got = compare.path(d.start, [a.pose for a in d.answers], d.true)
    wheels = compare.path(d.start, d.wheels, d.true)
    w = compare.walls(d.start, d.shape, d.home.walls, d.home.doors)
    m = d.mapper
    r = dict(name=name, largest=got["largest_m"], end=got["end_m"], wheels=wheels["end_m"], shown=w["shown"], off=w["off_p95_m"],
             shut=len(w["shut"]), doors=len(d.home.doors), lost=m.events.count("lost"), lost_views=m.states.count("lost"),
             loops=m.events.count("recognised"), maps=d.answers[-1].map, slowest=max(m.took), median=statistics.median(m.took),
             computing=d.computing_s, driving=d.answers[-1].t_ns / 1e9, unsure=m.states.count("unsure"), n=len(d.answers))
    print(f"{name:26s} largest {r['largest']:.2f} end {r['end']:.2f} wheels {r['wheels']:.2f} shown {r['shown']:.2f} off_p95 {r['off']:.2f} "
          f"doors shut {r['shut']}/{r['doors']} lost {r['lost']} ({r['lost_views']} views) recognised {r['loops']} put right {r['maps']} "
          f"unsure {r['unsure']} slowest answer {r['slowest'] * 1000:.0f} ms, median {r['median'] * 1000:.0f} ms, computing {r['computing']:.0f} s for {r['driving']:.0f} s", flush=True)
    return r


cg = cargo()
if cg is None:
    if os.environ.get("CI"):
        sys.exit("FAIL: GitHub must build the mapper, and cargo is not there")
    print("SKIP: cargo is not installed here, so the Rust mapper is not built and these drives were not run")
    sys.exit(0)


def rust(*what):
    """cargo with the locked packages: from this machine's own store, and only where they are missing (a fresh GitHub runner) from the net."""
    for where in (["--offline"], []):
        done = subprocess.run(["nice", "-n", "10", cg, *what, "--release", "--locked", *where, "-j", "8"], cwd=CRATE, capture_output=True, text=True)
        if not done.returncode or "offline" not in done.stderr:
            break
    return done


built = rust("build")
if built.returncode:
    print(built.stderr[-2000:])
    ok("the mapper builds", False)
    sys.exit(1)
BINARY = str(CRATE / "target/release/maploc")
tested = rust("test")
ok("the mapper's own tests", not tested.returncode, [t for t in tested.stdout.splitlines() if "test result" in t or "FAILED" in t] or tested.stderr[-600:])

HOMES = {"four rooms": homes.FOUR_ROOMS, "alike": homes.ALIKE, "hall": homes.HALL}
rows = []
for hname, home in HOMES.items():
    for sensor in (homes.DEPTH, homes.LIDAR):
        for seed in (1, 2, 3):
            d = drive(BINARY, home, sensor, seed)
            rows.append(row(f"{hname} {sensor.name} {seed}", d))

# --- what holds with a clear margin on all eighteen drives -------------------------------------------------------------------
lidar = [r for r in rows if "lidar" in r["name"]]
depth = [r for r in rows if "depth" in r["name"]]
ok("every drive was answered at every view", all(r["n"] > 100 for r in rows), min(r["n"] for r in rows))
ok("no answer took a second", max(r["slowest"] for r in rows) < 1.0, f"{max(r['slowest'] for r in rows) * 1000:.0f} ms")
ok("the computing keeps up with the driving", all(r["computing"] < r["driving"] for r in rows), max(r["computing"] / r["driving"] for r in rows))
ok("lidar: never lost, no door shut", all(r["lost"] == 0 and r["shut"] == 0 for r in lidar))
ok("lidar: the place is within 0.3 m on the way", all(r["largest"] < 0.3 for r in lidar), [(r["name"], round(r["largest"], 2)) for r in lidar if r["largest"] >= 0.3])
ok("lidar: with loops it ends within 0.1 m; in the hall, which has none, no worse than the wheels",
   all(r["end"] < 0.1 for r in lidar if "hall" not in r["name"]) and all(r["end"] <= r["wheels"] + 0.02 for r in lidar if "hall" in r["name"]))
ok("lidar: most of the true wall is drawn, and drawn near it", all(r["shown"] > 0.7 and r["off"] < 0.25 for r in lidar),
   [(r["name"], round(r["shown"], 2), round(r["off"], 2)) for r in lidar if r["shown"] <= 0.7 or r["off"] >= 0.25])
ok("lidar: in the homes with loops it ends far nearer than the wheels do", all(r["end"] < r["wheels"] / 4 for r in lidar if "hall" not in r["name"]))
ok("depth: in the four rooms it ends far nearer than the wheels do", all(r["end"] < r["wheels"] / 3 for r in depth if "four" in r["name"]),
   [(r["name"], round(r["end"], 2), round(r["wheels"], 2)) for r in depth if "four" in r["name"]])

# --- a saved home is taken ---------------------------------------------------------------------------------------------------
first = Timed([BINARY])
d1 = homes.Drive(homes.FOUR_ROOMS, homes.LIDAR, first, 1, homes.profile_faults()).run()
saved = dataclasses.asdict(first.home())
first.close()
second = Timed([BINARY])
d2 = homes.Drive(homes.FOUR_ROOMS, homes.LIDAR, second, 2, homes.profile_faults(), saved=saved).run()
print(f"from a saved home: {len(saved['views'])} views kept, first drive {len(d1.answers)} views; second drive started {second.states[0]}, "
      f"found {second.events.count('found')} times, lost {second.events.count('lost')} times, states {sorted(set(second.states))}")
ok("a saved home is read, and a robot that starts in it is answered", len(d2.answers) == len(second.states) and len(saved["views"]) > 10)
second.close()

# --- the places it draws from --------------------------------------------------------------------------------------------------------
def told(answers):
    """Every place told, as it lay when told last: {t_ns: pose}, and how often anything was told."""
    place, times = {}, 0
    for a in answers:
        if a.stands is not None:
            place, times = {t: (x, y, yaw) for t, x, y, yaw in a.stands}, times + 1
    return place, times


place, times = told(d1.answers)
ok("it tells where the places lie that it draws from, and not with every answer", len(place) > 10 and 0 < times < len(d1.answers), (len(place), times, len(d1.answers)))
print(f"{'FAIL' if failures else 'PASS'}: {len(failures)} failed" + (f": {failures}" if failures else ""))
sys.exit(1 if failures else 0)
