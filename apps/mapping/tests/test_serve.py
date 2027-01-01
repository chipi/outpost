"""`outpost-mapping serve` as a program, over real Unix sockets: a stand-in robot streams odometry, a stand-in view socket answers `range.view`, a stand-in mapper (tests/standin_mapper.py) stands behind the line. What the process passes on to the
mapper, what it answers on its socket, what it refuses at start by name, and what it says when the mapper ends, hangs or says lost. No simulator, no render, no real mapper (test_real_mapper.py has the Rust one).
Run: cd apps/mapping && uv run --frozen python tests/test_serve.py"""

import os
import shutil
import signal
import subprocess
import sys
import time

from outpost_mapping import cli, feeds
from rig import PROGRAM, STANDIN, T0, Checks, Program, RobotServer, ViewServer, jsonrpc, mapper_log, scratch, state, view_answer, wait_for, write_profile
from runfile import parentwatch
from slam.line import Moved, Start, View, from_line

check = Checks("MAPPING SERVE")
tmp = scratch("ms-")
S = 1_000_000_000
profile = write_profile(tmp / "profile.json")
MAPPER = [sys.executable, str(STANDIN)]
programs = []


def stand(name, mapper_args=(), profile_path=None, extra=("--sensor", "lidar"), views=True, refuses=False):
    robot, view = RobotServer(tmp / f"{name}-r.sock"), ViewServer(tmp / f"{name}-v.sock")
    robot.refuses = refuses
    log = tmp / f"{name}.log"
    prog = Program(tmp, profile_path or profile, robot, view, [*MAPPER, str(log), *mapper_args], extra, name=name)
    programs.append(prog)
    return robot, view, log, prog


def feed(robot, n, t0=T0, step=0.1):
    """n odometry samples from where the robot started, (2, 1, 0.5), driving 0.1 m ahead of its heading each."""
    import math
    for i in range(n):
        robot.push(state(t0 + round(i * step * S), 2.0 + 0.1 * i * math.cos(0.5), 1.0 + 0.1 * i * math.sin(0.5), 0.5))


def views_answered(prog, n):
    return wait_for(lambda: prog.ask("map.status")["counts"]["views"] >= n)


# ---- the happy way ----------------------------------------------------------------------------------------------------------------------
robot, view, log, prog = stand("a")
check("it starts: its socket is there", prog.wait_ready(), prog.err())
check("it asks the robot to subscribe, at the profile's rate", robot.wait_subscribed() and robot.asked == [{"hz": 10}] and isinstance(robot.asked[0]["hz"], int), robot.asked)
hello = prog.ask("hello")
check("hello names the program, its contract and the two methods", hello["name"] == "outpost-mapping" and hello["contract"] == 1 and hello["methods"] == ["map.status", "map.grid"], hello)
st = prog.ask("map.status")
check("before a view the state is unsure and has no pose", st["state"]["state"] == "unsure" and st["state"]["pose"] is None, st["state"])
feed(robot, 10)
wait_for(lambda: prog.ask("map.status")["counts"]["moved"] == 10)
view.answer = view_answer(T0 + int(0.5 * S), [(1.0, 0.2), (1.1, 0.1)])
check("a view is answered", views_answered(prog, 1), prog.ask("map.status"))
time.sleep(0.5)
st = prog.ask("map.status")
check("the view socket was asked many times for the one view, and the mapper had it once", view.calls > 5 and st["counts"]["views"] == 1 and sum(isinstance(m, View) for m in mapper_log(log)) == 1, (view.calls, st["counts"]))
check("the state is ok, with a pose in the mapper's frame (it begins where the robot stood at its first movement), the view's instant and a spread (the stand-in gives the newest movement's)",
      st["state"]["state"] == "ok" and st["state"]["t_ns"] == T0 + int(0.5 * S) and abs(st["state"]["pose"]["x"] - 0.9) < 1e-9 and abs(st["state"]["pose"]["y"]) < 1e-9 and len(st["state"]["spread"]) == 3, st["state"])
sent = mapper_log(log)
check("the mapper was started once, told the profile's faults", sum(isinstance(m, Start) for m in sent) == 1 and sent[0] == Start(0.02, 0.03), sent[0])
moved = [m for m in sent if isinstance(m, Moved)]
check("every odometry sample went on as it came: the robot's own instants and numbers", len(moved) >= 6 and moved[0] == Moved(T0, 2.0, 1.0, 0.5), moved[:2])
v = next(m for m in sent if isinstance(m, View))
check("the view has the profile's sigma and origin and the sensor's id, the height of the origin for each point, and no free rays", (v.t_ns, v.sensor, v.sigma_m, list(v.origin), [list(p) for p in v.points], v.free) == (T0 + int(0.5 * S), "lidar", 0.011, [0.05, 0.0, 0.2], [[1.0, 0.2, 0.2], [1.1, 0.1, 0.2]], []), v)
view.answer = view_answer(T0 + int(0.8 * S), [(2.0, 0.0)], free=[[3.0, 0.5]], origin=[0.1, 0.0, 0.3], sigma_m=0.02, sensor="depth")
views_answered(prog, 2)
v = [m for m in mapper_log(log) if isinstance(m, View)][-1]
check("a view's own sigma_m, origin, sensor and free beat the profile's and the fallbacks", (v.sensor, v.sigma_m, list(v.origin), [list(p) for p in v.free]) == ("depth", 0.02, [0.1, 0.0, 0.3], [[3.0, 0.5, 0.3]]), v)
view.answer = None
time.sleep(0.3)
check("an unavailable view socket gives no view and the process goes on", prog.proc.poll() is None and "no_camera" in prog.err(), prog.err())
g = prog.ask("map.grid", {"res_m": 0.05})
check("map.grid gives the mapper's map with the cell letters of the navigator", g["cells"] == "#.?..#" and (g["width"], g["height"], g["res_m"], g["origin"]) == (3, 2, 0.05, [-0.05, 0.0]) and set(g["cells"]) <= set("#.?"), g)
try:
    prog.ask("map.nothing")
    unknown = None
except jsonrpc.RpcError as exc:
    unknown = exc.code
check("a method it does not have is the table's method-not-found", unknown == jsonrpc.METHOD_NOT_FOUND, unknown)

# time is the messages': the odometry going on with no view makes the pose lost, and a view makes it good again
feed(robot, 60, t0=T0 + 1 * S)
st = wait_for(lambda: (s := prog.ask("map.status"))["state"]["state"] == "lost" and s)
check("with 6 s of odometry and no view the state is lost, says so, and gives no pose", st and st["state"]["pose"] is None and "odometry" in st["state"]["why"], st and st["state"])
view.answer = view_answer(T0 + 6 * S, [(1.0, 0.0)])
st = wait_for(lambda: (s := prog.ask("map.status"))["state"]["state"] == "ok" and s)
check("a view answered puts it right", st and st["state"]["t_ns"] == T0 + 6 * S, st and st["state"])
prog.stop()
check("SIGTERM ends it, and it takes its socket away", prog.exit_code() == 0 and not prog.sock.exists(), (prog.proc.returncode, prog.err()))
robot.close(), view.close()

# ---- what the mapper was given is kept, and a view is asked for by the clock ------------------------------------------------------------------
kept = tmp / "kept.jsonl"
robot, view, log, prog = stand("k", extra=("--sensor", "lidar", "--keep", str(kept)))
prog.wait_ready() and robot.wait_subscribed()
feed(robot, 10)
view.answer = view_answer(T0 + int(0.5 * S), [(1.0, 0.2)])
views_answered(prog, 1)
prog.stop()
check("--keep: the file holds every line the mapper had, in order", [from_line(t) for t in kept.read_text().splitlines()] == mapper_log(log) and len(mapper_log(log)) > 5, len(mapper_log(log)))
robot.close(), view.close()

robot, view, log, prog = stand("taken", extra=("--sensor", "lidar", "--keep", str(kept)))
was = kept.read_text()
prog.wait_ready() and robot.wait_subscribed()
feed(robot, 10)
view.answer = view_answer(T0 + int(0.5 * S), [(1.0, 0.2)])
ok = views_answered(prog, 1)
prog.stop()
check("a file that is there already is not written over: said once, and the map goes on", ok and kept.read_text() == was and prog.err().count("not kept") == 1, prog.err())
robot.close(), view.close()
full, told = cli.Kept(tmp / "full.jsonl"), []
full._to._fh.close()
full._to._fh, cli.say = open("/dev/full", "w"), told.append
for _ in range(200):
    full("x" * 2000 + "\n")
    time.sleep(0.002)
full.close()
check("a disk that is full is said once and raises nothing into the mapper's line", len(told) == 1 and "No space" in told[0], told)


class Slow(feeds.Views):
    """A socket that takes 60 ms to answer."""

    def __init__(self):
        super().__init__("/nowhere", None, None, lambda m: None, 10.0)
        self.at = []

    def step(self):
        self.at.append(time.monotonic())
        time.sleep(0.06)
        return True


slow = Slow()
slow.start()
time.sleep(2.05)
slow.close()
check("ten views a second asked for are ten, though each takes 60 ms to come", 17 <= len(slow.at) <= 20, len(slow.at))

# ---- the mapper ends: lost, with the reason, not started again ----------------------------------------------------------------------------
robot, view, log, prog = stand("b", ["--die-after", "1"])
prog.wait_ready()
robot.wait_subscribed()
feed(robot, 10)
view.answer = view_answer(T0 + int(0.3 * S))
views_answered(prog, 1)
check("the first view is answered", prog.ask("map.status")["state"]["state"] == "ok")
view.answer = view_answer(T0 + int(0.6 * S))
st = wait_for(lambda: (s := prog.ask("map.status"))["state"]["state"] == "lost" and s)
check("the mapper ending makes the state lost, with its own last words, and no pose though it had given one", st and st["state"]["pose"] is None and "boom" in st["state"]["why"], st and st["state"])
feed(robot, 30, t0=T0 + 1 * S)
view.answer = view_answer(T0 + 2 * S)
time.sleep(0.8)
check("it is not started again: one Start in all, and the process goes on", sum(isinstance(m, Start) for m in mapper_log(log)) == 1 and prog.proc.poll() is None, prog.err())
try:
    prog.ask("map.grid")
    err = None
except jsonrpc.RpcError as exc:
    err = exc
check("map.grid is refused, with the reason", err is not None and err.code == jsonrpc.REFUSED and "boom" in err.message, err)
check("the state stays lost", prog.ask("map.status")["state"]["state"] == "lost")
prog.stop()
robot.close(), view.close()

# ---- the mapper does not answer ---------------------------------------------------------------------------------------------------------------
robot, view, log, prog = stand("c", ["--hang-after", "1"], extra=("--sensor", "lidar", "--answer-timeout-s", "1"))
prog.wait_ready()
robot.wait_subscribed()
feed(robot, 10)
view.answer = view_answer(T0 + int(0.3 * S))
views_answered(prog, 1)
view.answer = view_answer(T0 + int(0.6 * S))
st = wait_for(lambda: (s := prog.ask("map.status"))["state"]["state"] == "lost" and s, timeout=10)
check("a mapper that gives no answer in time makes the state lost, naming the wait", st and st["state"]["pose"] is None and "no answer in 1 s" in st["state"]["why"], st and st["state"])
prog.stop()
check("... and the process still ends when told, though the mapper hung", prog.exit_code() == 0, prog.proc.returncode)
robot.close(), view.close()

# ---- the mapper says it is lost ------------------------------------------------------------------------------------------------------------------
robot, view, log, prog = stand("d", ["--lost-after", "2"])
prog.wait_ready()
robot.wait_subscribed()
feed(robot, 10)
view.answer = view_answer(T0 + int(0.3 * S))
views_answered(prog, 1)
view.answer = view_answer(T0 + int(0.6 * S))
st = wait_for(lambda: (s := prog.ask("map.status"))["state"]["state"] == "lost" and s)
check("a mapper that says lost: the state is lost and the pose is not given", st and st["state"]["pose"] is None and st["state"]["t_ns"] == T0 + int(0.6 * S), st and st["state"])
prog.stop()
robot.close(), view.close()

# ---- what is refused at start ---------------------------------------------------------------------------------------------------------------------
# a robot that refuses to give its odometry (the first drive in the simulator stood still for it, and nothing said why)
robot, view, log, prog = stand("refused", refuses=True)
said = prog.wait_ready() and wait_for(lambda: (q := prog.ask("map.status"))["state"]["state"] == "lost" and q, 5)
check("a robot that refuses its odometry makes the state lost for good, with the robot's own reason, on the socket and in the log",
      bool(said) and "refused its odometry: hz must be" in said["state"]["why"] and said["mapper"]["ended"] and "refused its odometry" in prog.err(), said or prog.err())

robot, view, log, prog = stand("e", profile_path=write_profile(tmp / "noodo.json", odometry={"turn_per_s": 0.001}))
code = prog.exit_code()
check("a profile without the wheels' faults: exit 2, one line naming every key, no socket, the mapper never started",
      code == 2 and "sensors.odometry.noise.along_per_m" in prog.err() and "sensors.odometry.noise.turn_per_rad" in prog.err() and not prog.sock.exists() and not log.exists(), (code, prog.err()))
robot.close(), view.close()

bare = write_profile(tmp / "bare.json", sensor=False)
robot, view, log, prog = stand("f", profile_path=bare, extra=())
view.answer = view_answer(T0 + 1)
code = prog.exit_code()
check("views with no sigma and no profile sensor to say it: exit 2, naming the missing sigma_m, the mapper never started", code == 2 and "sigma_m" in prog.err() and not log.exists(), (code, prog.err()))
robot.close(), view.close()

robot, view, log, prog = stand("g", profile_path=write_profile(tmp / "nosig.json", view_noise={"rate_hz": 10.0}))
view.answer = view_answer(T0 + 1, origin=[0.0, 0.0, 0.2])
code = prog.exit_code()
check("a sensor in the profile without range_sd_m, and views with no sigma: exit 2, naming sensors.lidar.noise.range_sd_m", code == 2 and "sensors.lidar.noise.range_sd_m" in prog.err(), (code, prog.err()))
robot.close(), view.close()

robot, view, log, prog = stand("h", profile_path=bare, extra=())
view.answer = view_answer(T0 + 1, sigma_m=0.01, origin=[0.0, 0.0, 0.2])
check("views that carry their own sigma and origin need no profile sensor: it starts", prog.wait_ready(), prog.err())
prog.stop()
robot.close(), view.close()

robot, view, log, prog = stand("i", profile_path=bare, extra=("--ready-s", "1"))
code = prog.exit_code()
check("a view socket that gives no view, when the profile cannot stand in, is refused after the wait, naming the socket", code == 2 and "gave no view" in prog.err(), (code, prog.err()))
robot.close(), view.close()

robot, view, log, prog = stand("j")
prog.stop()
missing = Program(tmp, profile, robot, view, ["/nonexistent/maploc"], ("--sensor", "lidar"), name="k")
code = missing.exit_code()
check("a mapper that is not there: exit 2, naming it", code == 2 and "/nonexistent/maploc" in missing.err(), (code, missing.err()))
absent = Program(tmp, profile, tmp / "no-robot.sock", view, [*MAPPER, str(tmp / "l.log")], ("--sensor", "lidar"), name="l")
code = absent.exit_code()
check("a robot socket that is not there: exit 2, naming it", code == 2 and "no-robot.sock" in absent.err(), (code, absent.err()))
robot.close(), view.close()

# ---- the one that started it is killed --------------------------------------------------------------------------------------------------
robot, view = RobotServer(tmp / "m-r.sock"), ViewServer(tmp / "m-v.sock")
START = """import subprocess, sys, time
from runfile import parentwatch
p = subprocess.Popen([*sys.argv[1:3], "--ends-with", parentwatch.of_this_process()[parentwatch.STARTER_ENV], *sys.argv[3:]], start_new_session=True)
print(p.pid, flush=True); time.sleep(120)"""
starter = subprocess.Popen([sys.executable, "-c", START, str(PROGRAM), "serve", "--profile", str(profile), "--robot-socket", str(robot.path), "--view-socket", str(view.path), "--socket", str(tmp / "m.sock"),
                            "--sensor", "lidar", "--mapper", *MAPPER, str(tmp / "m.log")], stdout=subprocess.PIPE, text=True)
pid = int(starter.stdout.readline())
up = wait_for((tmp / "m.sock").exists)
mapper_up = parentwatch.started_at(pid) is not None
starter.kill(), starter.wait()
check("started by one that is killed, it ends by itself", up and mapper_up and wait_for(lambda: parentwatch.started_at(pid) is None, 15), (up, mapper_up))
if parentwatch.started_at(pid) is not None:
    os.kill(pid, signal.SIGKILL)
robot.close(), view.close()

for p in programs:
    p.stop()
shutil.rmtree(tmp, ignore_errors=True)
check.done()
