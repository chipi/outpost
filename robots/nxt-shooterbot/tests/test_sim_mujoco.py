"""SimRobot on the MuJoCo world (RFC-0037 step 3, ADR-0039): the SimRobot tests the 2D world once had, on the physics world that is now the only one.
Run: make test-gate, or robots/nxt-shooterbot/.venv/bin/python robots/nxt-shooterbot/tests/test_sim_mujoco.py from the repo.

Same injected clock as test_sim.py, so a 10 s drive takes a fraction of a second of wall time; the one server test runs in real time.
Needs the meshes `make build-robot ROBOT=lego` builds (not committed): without them it prints SKIP and says why. The numbers are the physics
model's assumptions, not the brick's."""

import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from runfile import keys, mcapio
from runfile.adapters import nxt as nxt_run

failures = []
REPO = Path(__file__).resolve().parents[3]
NXT_DIR = Path(__file__).resolve().parents[1]
APARTMENT = REPO / "scenes" / "apartment" / "scene.json"


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


if not (REPO / "robots" / "nxt-shooterbot" / "meshes" / "chassis_collision.stl").is_file():
    print("SKIP SimRobot on MuJoCo: no meshes in robots/nxt-shooterbot/meshes (make ldraw-fetch build-robot ROBOT=lego builds them)")
    sys.exit(0)

from outpost_brick.config import Config
from outpost_mujoco.mj_world import MjWorld
from outpost_brick.robot import SimRobot
from outpost_mujoco import world as world_module
from outpost_mujoco.world import Box, WorldParams


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def run(self, robot, seconds, left=None, right=None, every=0.1):
        for _ in range(round(seconds / every)):
            if left is not None:
                robot.drive(left, right)
            self.t += every
            robot._advance()


def wall_world(distance_m, **params):
    wall = Box("wall", distance_m + 0.05, 0.0, 0.0, 1.0, 0.05, 5.0)
    return MjWorld([wall], None, WorldParams(**params), (0.0, 0.0, 0.0))


def sim(world, clock, **config):
    robot = SimRobot(Config(**config), world=world, clock=clock)
    robot.set_deadman(config.get("drive_mode", "deadman") == "deadman")
    return robot


# ---- drive into a wall and stop (direct mode: only the physics holds the robot) ---------------------------------------
clock = Clock()
world = wall_world(1.0)
robot = sim(world, clock, drive_mode="direct")
check("the link says which engine it is", robot.link == "sim" and "mujoco simulator" in robot.link_detail, robot.link_detail)
clock.run(robot, 10.0, 100, 100)
check("direct drive into a wall stops at its face, the hull's 9.2 cm off, in contact", abs(world.pose()[0] - (1.0 - 0.0915)) < 0.005 and world.contact, world.pose())
check("it did not penetrate, nor turn or slide", world.pose()[0] < 1.0 and abs(world.pose()[1]) < 0.01 and abs(world.pose()[2]) < 0.02, world.pose())
tachos = robot.read_tachos()
check("tachos kept counting against the wall: the wheels spin on, the belief is wrong, as on a real wall", tachos["C"] > 5000, tachos)
check("and they are the wheels' own angle: the world's tacho of the left track, not the commanded power", abs(tachos["C"] - world.tacho_deg("left")) <= 1, (tachos, world.tacho_deg("left")))
clock.run(robot, 1.0, -100, -100)
check("backing out of contact works", world.pose()[0] < 1.0 - 0.0915 - 0.2 and not world.contact, world.pose())

# ---- the ultrasonic through the robot --------------------------------------------------------------------------------
clock = Clock()
world = wall_world(1.0)
robot = sim(world, clock)
sensors = robot.read_sensors()
check("read_sensors gives the simulated distance on the ultrasonic's port: the wall's 90 cm from the sensor, within 1 cm", abs(sensors["4"]["value"] - 90) <= 1, sensors)
check("colour is not modelled: it reads empty", sensors["3"] == {"value": None, "label": None}, sensors)

# ---- the obstacle stop (deadman mode: robotd-lite's 15 cm rule on the real simulated distance) ----------------------
clock = Clock()
world = wall_world(1.0)
robot = sim(world, clock)
clock.run(robot, 10.0, 100, 100)
state = robot.deadman_query()
stop_x = 1.0 - 0.15 - world.params.us_forward_m
print(f"INFO the obstacle stop on MuJoCo: the robot rests at x = {world.pose()[0]:.4f} m (the sensor 0.15 m from the wall would be x = {stop_x:.4f}), dist {state['dist']} cm")
check("the obstacle stop fires at 15 cm from the wall, before any contact",
      state["obstacle_stop"] and not world.contact and stop_x - 0.015 < world.pose()[0] <= stop_x + 0.015, (state, world.pose()))
check("it read the real distance", 14 <= state["dist"] <= 15, state)
check("the server's own command is untouched, as on the brick", (robot.left, robot.right) == (100, 100))
clock.run(robot, 1.0, -40, -40)
check("backing away from the obstacle is allowed", world.pose()[0] < stop_x - 0.1, world.pose())
check("and the flag clears with the new command", not robot.deadman_query()["obstacle_stop"])

# ---- STOP and the deadman still hold ----------------------------------------------------------------------------------
clock = Clock()
world = wall_world(50.0)
robot = sim(world, clock)
clock.run(robot, 1.0, 100, 100)
robot.stop()
clock.run(robot, 1.0)
x_stopped = world.pose()[0]
clock.run(robot, 2.0)
check("STOP holds: after a second's braking the robot does not move", abs(world.pose()[0] - x_stopped) < 1e-3 and (robot.left, robot.right) == (0, 0), world.pose())

clock = Clock()
world = wall_world(50.0)
robot = sim(world, clock)
robot.drive(100, 100)
clock.run(robot, 3.0)
state = robot.deadman_query()
check("the deadman stops the tracks 0.5 s after the last command", state["deadman_stop"] and (state["left"], state["right"]) == (0, 0), state)
check("and the robot travelled only those 0.5 s", abs(world.pose()[0] - 0.5 * 0.3) < 0.03, world.pose())
robot.drive(100, 100)
clock.run(robot, 0.2)
check("a new command moves it again", world.pose()[0] > 0.15 + 0.03, world.pose())

# ---- inverted tracks ---------------------------------------------------------------------------------------------------
clock = Clock()
world = wall_world(50.0)
robot = sim(world, clock, invert_left=True, invert_right=True)
clock.run(robot, 1.0, 100, 100)
check("inverted ports: forward is forward", abs(world.pose()[0] - 0.3) < 0.04, world.pose())
check("and the tachos run backwards", robot.read_tachos()["C"] < -800 and robot.read_tachos()["B"] < -800, robot.read_tachos())

# ---- reset -------------------------------------------------------------------------------------------------------------
robot.reset_world()
check("reset_world: start pose exactly, tachos zero, motors stopped",
      world.pose() == (0.0, 0.0, 0.0) and robot.read_tachos()["C"] == 0 and (robot.left, robot.right) == (0, 0), (world.pose(), robot.read_tachos()))
robot.reset_world((0.5, 0.25, 1.0))
check("reset_world with a pose puts it exactly there", world.pose() == (0.5, 0.25, 1.0), world.pose())

# ---- truth is not odometry ---------------------------------------------------------------------------------------------
clock = Clock()
world = wall_world(50.0)
robot = sim(world, clock, drive_mode="direct")
odom = nxt_run.Odometry(nxt_run.geometry_from({}, "test", (0.3 / 900 * 360 / math.pi, 2 * 0.3 / 1.5)))      # the 2D world's 0.4 m track: the number this check is about
odom.step(robot.read_tachos())
for _ in range(10):
    clock.run(robot, 0.1, 40, -40)
    odom.step(robot.read_tachos())
t_ns, pose = robot.truth()
belief_yaw = -0.4 * 1.5 * 1.0
print(f"INFO 40/-40 for 1 s: truth yaw {pose[2]:.3f} rad, odometry (the 2D world's 0.4 m track width) {odom.pose()[2]:.3f} rad, "
      f"the commanded turn on that width {belief_yaw:.3f}")
check("truth() is (wall_ns, (x, y, yaw)) and is the model's pose", isinstance(t_ns, int) and pose == world.pose(), (t_ns, pose))
check("odometry from the wheels' tachos and truth differ: the robot's real track is narrower than the width the 2D world implies",
      abs(odom.pose()[2] - belief_yaw) < 0.05 and abs(pose[2] - odom.pose()[2]) > 0.3, (pose, odom.pose()))

# ---- the server: --sim over HTTP (MuJoCo is its default), once, in real time -----------------------------------------------------
def http(base, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


GATE = os.environ.get("OUTPOST_GATE", str(NXT_DIR / ".venv" / "bin" / "outpost-gate"))
tmp = Path(tempfile.mkdtemp())
env = dict(os.environ, OUTPOST_GATE_DATA=str(tmp), OBSERVATORY_DATA=str(tmp / "obs"))
check("the kinematic world is gone: outpost_mujoco.world has WorldParams, Box, load_scene and no World", not hasattr(world_module, "World") and not hasattr(world_module, "ray_box_distance")
      and not hasattr(WorldParams(), "turn_slip"))
bad = subprocess.run([GATE, "--robot", "nxt-shooterbot", "--bind", "127.0.0.1:0", "--engine", "mujoco", "--fake"], capture_output=True, text=True, env=env)
check("--engine is not an option any more (MuJoCo is the only engine)", bad.returncode == 2 and "unrecognized arguments: --engine" in bad.stderr, bad.stderr[-160:])
(tmp / "params.json").write_text(json.dumps({"speed_m_s": 0.6}))
try:
    bad = subprocess.run([GATE, "--robot", "nxt-shooterbot", "--env", "mujoco", "--world", str(APARTMENT), "--sim-params", str(tmp / "params.json"), "--page", "127.0.0.1:9184",
                          "--bind", "127.0.0.1:0"], capture_output=True, text=True, env=env, timeout=30)
    check("--sim-params is not an option any more: the world's numbers are the profile's (RFC-0044 step 4d)",
          bad.returncode == 2 and "unrecognized arguments: --sim-params" in bad.stderr, bad.stderr[-200:])
except subprocess.TimeoutExpired:
    check("--sim-params is not an option any more: the world's numbers are the profile's (RFC-0044 step 4d)", False, "the gate started instead of refusing")

# the gate builds its world from its profile: a copy whose range_m is 0.5 gives a sensor that reads nothing beyond 50 cm, from the same start and the same wall
(tmp / "config.json").write_text(json.dumps(Config().to_dict()))


def ultrasonic_cm(page, truth_port, profile):
    """The distance the gate's ultrasonic reads at the start (0, 2) facing the north wall, with the gate started on `profile`."""
    p = subprocess.Popen([GATE, "--robot", "nxt-shooterbot", "--env", "mujoco", "--world", str(APARTMENT), "--start", "0", "2", "90", "--page", f"127.0.0.1:{page}",
                          "--truth-port", str(truth_port), "--bind", "127.0.0.1:0", "--config", str(tmp / "config.json"), "--profile", str(profile)],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    try:
        p.stdout.readline()
        end = time.monotonic() + 15
        while time.monotonic() < end:
            try:
                samples = http(f"http://127.0.0.1:{page}", "/api/live?since=0")[1]["samples"]
            except OSError:
                samples = []                # the page is not up yet
            if samples and samples[-1]["sensors"]["4"]["value"] is not None:
                return samples[-1]["sensors"]["4"]["value"]
            time.sleep(0.2)
        return None
    finally:
        p.terminate()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()


short = json.loads((NXT_DIR / "profile.json").read_text())
short["sensors"]["ultrasonic"]["range_m"] = 0.5
(tmp / "short.json").write_text(json.dumps(short))
own, cut = ultrasonic_cm(9182, 9186, NXT_DIR / "profile.json"), ultrasonic_cm(9183, 9187, tmp / "short.json")
check("a gate started on the profile reads the north wall 84 cm away; one started on a copy with sensors.ultrasonic.range_m 0.5 reads 50, nothing in range",
      own is not None and abs(own - 84) <= 2 and cut == 50, (own, cut))

(tmp / "config.json").write_text(json.dumps(Config().to_dict()))
port, truth_port = 9181, 9185
proc = subprocess.Popen([GATE, "--robot", "nxt-shooterbot", "--env", "mujoco", "--world", str(APARTMENT), "--start", "0", "2", "90", "--page", f"127.0.0.1:{port}",
                         "--truth-port", str(truth_port), "--bind", "127.0.0.1:0", "--config", str(tmp / "config.json"),
                         "--profile", str(NXT_DIR / "profile.json")],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
try:
    print("server:", proc.stdout.readline().strip())
    base = f"http://127.0.0.1:{port}"
    for _ in range(150):                 # the first line is the truth port's, printed before the page is listening
        try:
            http(base, "/api/status")
            break
        except OSError:
            time.sleep(0.1)
    status = http(base, "/api/status")[1]
    check("status: connected, link sim, the engine in the link's detail",
          status["connected"] and status["link"] == "sim" and "mujoco simulator" in status["link_detail"], status["link_detail"])
    check("N2: status says the engine is mujoco, and the brick is not named 'fake'",
          status.get("simulator") == {"engine": "mujoco"} and status["name"] != "fake", {k: status.get(k) for k in ("name", "simulator")})
    tbase = f"http://127.0.0.1:{truth_port}"
    code, truth = http(tbase, "/api/sim/truth")
    check("GET /api/sim/truth on the truth port: the chassis' pose at the start given",
          code == 200 and abs(truth["pose"][1] - 2.0) < 1e-3 and abs(truth["pose"][2] - math.pi / 2) < 1e-3, truth)
    code, geometry = http(tbase, "/api/sim/geometry")
    check("GET /api/sim/geometry on the truth port: the model's own tacho geometry",
          code == 200 and set(geometry) == {"sprocket_diameter_m", "track_width_m"} and 0.13 < geometry["track_width_m"] < 0.2, geometry)
    check("the truth port serves nothing else: status, drive and lock are 404 there",
          [http(tbase, p)[0] for p in ("/api/status", "/api/drive", "/api/lock", "/")] == [404] * 4)
    check("and the page's port no longer serves the truth", http(base, "/api/sim/truth")[0] == 404)
    rec = http(base, "/api/record/start", {})[1]["recording"][:-4]
    session = http(base, "/api/lock", {"action": "acquire", "client": "sim-test"})[1]["session"]
    deadline = time.monotonic() + 12.0
    flag = None
    while time.monotonic() < deadline and not flag:
        http(base, "/api/drive", {"left": 100, "right": 100, "session": session})
        time.sleep(0.2)
        flag = (http(base, "/api/status")[1]["deadman"]["state"] or {}).get("obstacle_stop")
    status = http(base, "/api/status")[1]
    check("driving north at the wall over HTTP: the obstacle stop fires, from the physics world's distance", flag, status["deadman"]["state"])
    pose = http(tbase, "/api/sim/truth")[1]["pose"]
    check("and the truth is 15 cm + 10 cm short of the north wall's face at y = 2.94 (within 2 cm)", abs(pose[1] - (2.94 - 0.25)) < 0.02, pose)
    samples = http(base, "/api/live?since=0")[1]["samples"]
    check("the live samples carry the world's ultrasonic", samples and samples[-1]["sensors"]["4"]["value"] is not None
          and samples[-1]["sensors"]["4"]["value"] <= 15, samples[-1]["sensors"] if samples else None)
    http(base, "/api/stop", {"session": session})
    http(base, "/api/record/stop", {})
    run = mcapio.read(keys.run_dir(tmp / "obs", f"nxt/apartment/{rec}"), keep_raw=True)[0][2]
    check("the run it recorded says which engine made it: simulator.engine is mujoco", run.get("simulator") == {"engine": "mujoco"}, run.get("simulator"))
    check("and its belief's wheel geometry is the profile's, which is the model's (an effective track width near the rows' 0.14 m), not the 2D world's 0.4 m",
          run["odometry"]["source"] == "profile sim" and 0.14 <= run["odometry"]["track_width_m"] <= 0.18, run.get("odometry"))
finally:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    shutil.rmtree(tmp, ignore_errors=True)

# the world's own time in the truth (ADR-0027 decision 4): this program makes up the whole of a stall, so none of it is lost
clock = Clock()
timed = sim(wall_world(1.0), clock)
t0 = timed.sim_truth()["sim_time"]
clock.t += 1.0
t1 = timed.sim_truth()["sim_time"]
clock.t += 3.0
t2 = timed.sim_truth()["sim_time"]
check("the truth carries the world's own time: a second of the clock is a second of it, and so are the 3 s of a stall", abs(t1 - t0 - 1.0) < 0.006 and abs(t2 - t1 - 3.0) < 0.006, (t0, t1, t2))

print("SIM MUJOCO", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
