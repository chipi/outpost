"""The EV3 Track3r (robots/ev3-track3r, LEGO's 31313 as LDraw OMR by Philo, posed by robots/ldraw/from_ldraw.py) in MuJoCo, through outpost_mujoco.mj_world.MjWorld.
Run: make test-mujoco, or cd libs/mujoco && uv run python tests/test_mj_ev3_track3r.py
EV3_TRACK3R_DIR=<copy of robots/ev3-track3r> runs the same checks on a copy; PYTHONPATH may point at a copy of outpost_mujoco.

Needs the meshes `make build-robot ROBOT=lego` builds (not committed): without them it prints SKIP and says why.

The Track3r's profile declares no speed, no infrared cone, no mount and has no `sim` variant: those are the operator's (AGENTS.md rule 1), so no test here reads the
real profile for a number. A speed, a cone and a mount are STAND-INS in a profile written to a temporary folder, to show the world builds from a profile of the
shape the operator's will have; none of them is a value for the robot. What the tests pin is that the model is the URDF's, that its numbers come from the
LDraw placement and not from a constant typed twice, and that it stands, drives, turns and senses as its own numbers say."""

import json
import math
import os
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

failures = []
REPO = Path(__file__).resolve().parents[3]
BOT = Path(os.environ.get("EV3_TRACK3R_DIR", REPO / "robots" / "ev3-track3r"))


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail is not None else ""))
    if not cond:
        failures.append(name)


if not (BOT / "meshes" / "chassis_collision.stl").is_file():
    print(f"SKIP the EV3 Track3r in MuJoCo: no meshes in {BOT}/meshes (make ldraw-fetch build-robot ROBOT=lego builds them)")
    sys.exit(0)
if not (BOT / "robot.xml").is_file():
    print(f"FAIL {BOT}/robot.xml is missing: make build-robot ROBOT=ev3-track3r writes it")
    sys.exit(1)

import mujoco

from outpost_mujoco.mj_world import MjWorld
from outpost_mujoco.world import Box, WorldParams
from runfile.profile import load_profile

XML = BOT / "robot.xml"
STAND_IN_SPEED_M_S = 0.25           # a stand-in, not the robot's: WorldParams' own default is the NXT's 0.3
TMP = Path(tempfile.mkdtemp(prefix="mj-track3r-"))


def wall_world(distance_m, params=None, **kw):
    """A single wall whose face is at x = distance_m, the robot at the origin facing it."""
    wall = Box("wall", distance_m + 0.05, 0.0, 0.0, 1.0, 0.05, 5.0)
    return MjWorld([wall], None, params or WorldParams(speed_m_s=STAND_IN_SPEED_M_S), kw.get("start", (0.0, 0.0, 0.0)), robot=XML)


def run(world, left, right, seconds, dt=0.02):
    for _ in range(round(seconds / dt)):
        world.step(left, right, dt)


class Yaw:
    """The unwrapped yaw: a spin is many turns of atan2."""

    def __init__(self, world):
        self.world, self.last, self.total = world, world.pose()[2], 0.0

    def step(self, left, right, dt=0.02):
        self.world.step(left, right, dt)
        now = self.world.pose()[2]
        self.total += (now - self.last + math.pi) % (2 * math.pi) - math.pi
        self.last = now


name = lambda kind, i: mujoco.mj_id2name(model, kind, i)
# ---- the model and its URDF ---------------------------------------------------------------------------------------------
urdf = ET.parse(BOT / "robot.urdf").getroot()
u_links = sorted(l.get("name") for l in urdf.findall("link"))
u_joints = {j.get("name"): j for j in urdf.findall("joint")}
w = wall_world(50.0)
model = w.model
bodies = sorted(name(mujoco.mjtObj.mjOBJ_BODY, b) for b in range(1, model.nbody))
check("the MJCF has a body for every URDF link, and the track's road wheels besides (two a side, between the sprocket and the idler)",
      sorted(set(bodies) - set(u_links)) == ["left_w1", "left_w2", "right_w1", "right_w2"] and set(u_links) <= set(bodies), (bodies, u_links))
hinges = sorted(name(mujoco.mjtObj.mjOBJ_JOINT, j) for j in range(model.njnt) if model.jnt_type[j] == mujoco.mjtJoint.mjJNT_HINGE)
check("its hinges are the URDF's continuous joints (the sprockets, the idlers, the rotor) and the road wheels",
      sorted(set(hinges) - {n for n, j in u_joints.items() if j.get("type") == "continuous"}) == ["left_w1", "left_w2", "right_w1", "right_w2"]
      and {n for n, j in u_joints.items() if j.get("type") == "continuous"} <= set(hinges), hinges)
worst = 0.0
for jname, j in u_joints.items():
    body = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, jname)
    want = [float(v) for v in j.find("origin").get("xyz").split()]
    worst = max(worst, float(np.abs(model.body_pos[body] - want).max()))
    jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, jname)
    axis = [float(v) for v in j.find("axis").get("xyz").split()]
    check(f"joint {jname}: the axis is the URDF's, {axis}", np.allclose(model.jnt_axis[jid], axis, atol=1e-5), model.jnt_axis[jid])
check("every body sits where the URDF's joint origin puts it, within 1 micron", worst < 1e-6, worst)
check("the model's mass is the assumed 1.0 kg", abs(model.body_mass.sum() - 1.0) < 1e-6, model.body_mass.sum())
check("the world finds each side's drive joint: the URDF's `left_wheel` and `right_wheel`",
      [name(mujoco.mjtObj.mjOBJ_JOINT, w.drive_joint(s)) for s in ("left", "right")] == ["left_wheel", "right_wheel"])

# ---- the numbers come from the LDraw placement -------------------------------------------------------------------------
stand_z = float(model.numeric("stand_z_m").data[0])
robot_json = json.loads((BOT / "robot.json").read_text())
check("robot.json's stand_z is the model's", abs(robot_json["stand_z"] - stand_z) < 1e-4, (robot_json["stand_z"], stand_z))
radius = float(model.numeric("wheel_radius_m").data[0])
axle_z = -float(u_joints["left_wheel"].find("origin").get("xyz").split()[2])
check("the sprocket's radius is its axle's height above the floor, from the URDF: the root's stand_z less the joint's drop (22 mm), within 0.1 mm",
      abs(radius - (stand_z - axle_z)) < 1e-4, (radius, stand_z - axle_z))
check("the idlers' axles are at that height too (a track's wheels share one radius)",
      all(abs(radius - (stand_z + float(u_joints[j].find("origin").get("xyz").split()[2]))) < 1e-4 for j in ("left_idler", "right_idler")))
cyl = [g for g in range(model.ngeom) if model.geom_type[g] == mujoco.mjtGeom.mjGEOM_CYLINDER]
mujoco.mj_forward(model, w.data)
ys = sorted(round(float(w.data.geom_xpos[g][1]), 4) for g in cyl)
check("eight collision cylinders, four a side, all in the track's line (the idler's, 88 mm from the middle): the sprocket's own pivot is on its motor, 56 mm",
      len(cyl) == 8 and ys == [-0.088] * 4 + [0.088] * 4, ys)
gauge = 2 * float(u_joints["left_idler"].find("origin").get("xyz").split()[1])
check("the track gauge is 176 mm (2 x 220 LDU, the wheel rims' centre)", abs(gauge - 0.176) < 1e-5, gauge)

# ---- the sensor is where the LDraw puts it ------------------------------------------------------------------------------
site = lambda n: model.site_pos[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, n)]
site_axis = lambda n: w.data.site_xmat[mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, n)].reshape(3, 3)[:, 2]
check("the infrared sensor's site (named `ultrasonic`, the world's name for its one range sensor) is on the front, 79 mm ahead of the chassis' centre, on its axis",
      abs(float(site("ultrasonic")[0]) - 0.0792) < 5e-4 and abs(float(site("ultrasonic")[1])) < 1e-4, site("ultrasonic"))
check("it faces forward, along +x of the robot, within 2 degrees", site_axis("ultrasonic")[0] > math.cos(math.radians(2)), site_axis("ultrasonic"))

# ---- it rests on its eight wheels --------------------------------------------------------------------------------------
w = wall_world(50.0)
z0 = []
for _ in range(1000):                                       # 2 s of MuJoCo at 2 ms
    mujoco.mj_step(w.model, w.data)
    z0.append(w.data.qpos[2])
check("it does not explode over 2 s at rest: the height stays within 5 mm of the rest height and the pose is finite",
      np.isfinite(w.data.qpos).all() and max(abs(np.array(z0) - z0[-1])) < 0.005, (min(z0), max(z0)))
check("it comes to rest: under 1 mm/s and 0.05 rad/s at the end", np.abs(w.data.qvel[:3]).max() < 1e-3 and np.abs(w.data.qvel[3:6]).max() < 0.05,
      (np.abs(w.data.qvel[:3]).max(), np.abs(w.data.qvel[3:6]).max()))
check("it rests at its stand height, within 1 mm", abs(w.height() - stand_z) < 1e-3, (w.height(), stand_z))
floor = mujoco.mj_name2id(w.model, mujoco.mjtObj.mjOBJ_GEOM, "floor")
touching = set()
for c in w.data.contact[:w.data.ncon]:
    if floor in (c.geom1, c.geom2):
        touching.add(int(w.model.geom_bodyid[c.geom2 if c.geom1 == floor else c.geom1]))
names = sorted(mujoco.mj_id2name(w.model, mujoco.mjtObj.mjOBJ_BODY, b) for b in touching)
check("what touches the floor is the eight track wheels, and nothing else (the chassis hull and the rotor are clear of it)",
      names == sorted(["left_wheel", "right_wheel", "left_idler", "right_idler", "left_w1", "left_w2", "right_w1", "right_w2"]), names)
rotor = mujoco.mj_name2id(w.model, mujoco.mjtObj.mjOBJ_JOINT, "rotor")
check("the rotor holds its place on its spring: it sags under 0.1 rad (its weight, 16 mm off its axle, on the 0.2 N.m/rad spring) in 2 s", abs(float(w.data.qpos[w.model.jnt_qposadr[rotor]])) < 0.1,
      float(w.data.qpos[w.model.jnt_qposadr[rotor]]))

# ---- straight: full power, on the stand-in speed --------------------------------------------------------------------------
w = wall_world(50.0)
run(w, 100, 100, 1.0)
x1 = w.pose()[0]
run(w, 100, 100, 1.0)
speed = w.pose()[0] - x1
check(f"full power: {speed:.4f} m/s over the second second, the stand-in's {STAND_IN_SPEED_M_S} within 3 % (the track's speed is the world's speed_m_s, from the "
      "profile)", abs(speed - STAND_IN_SPEED_M_S) < 0.03 * STAND_IN_SPEED_M_S, speed)
check("and it goes straight: under 1 cm sideways and 0.01 rad of heading in 2 s", abs(w.pose()[1]) < 0.01 and abs(w.pose()[2]) < 0.01, w.pose())
w = wall_world(50.0)
run(w, -100, -100, 2.0)
check("reverse is reverse", w.pose()[0] < -0.5 * STAND_IN_SPEED_M_S, w.pose())
w = wall_world(50.0)
run(w, 100, 100, 1.0)
check("the tacho counts the sprocket's degrees, positive going forward, both sides alike",
      w.tacho_deg("left") > 0 and abs(w.tacho_deg("left") - w.tacho_deg("right")) < 0.02 * w.tacho_deg("left"), (w.tacho_deg("left"), w.tacho_deg("right")))
w = wall_world(50.0)
run(w, 100, 100, 2.0)
check("with nothing in the way, no contact is reported", not w.contact)

# ---- a turn on the spot -------------------------------------------------------------------------------------------------
ideal = 2 * STAND_IN_SPEED_M_S / gauge
w = wall_world(50.0)
yaw = Yaw(w)
for _ in range(50):                                          # 1 s of spin-up, not counted
    yaw.step(-100, 100)
t1 = yaw.total
for _ in range(50):
    yaw.step(-100, 100)
rate = yaw.total - t1
frac = rate / ideal
print(f"INFO turn on the spot at -100/+100: {rate:.2f} rad/s over the second second, the ideal 2v/gauge is {ideal:.2f}: fraction {frac:.3f}; "
      f"drift of the centre {math.hypot(*w.pose()[:2]) * 100:.1f} cm in 2 s")
check("-100 / +100 turns it counter-clockwise, at 0.2 to 1.02 of 2v/gauge (a skid-steer scrubs: a track 176 mm apart and 96 mm long turns at a fraction of the no-slip rate)",
      0.2 < frac < 1.02, frac)
w = wall_world(50.0)
yaw = Yaw(w)
for _ in range(50):
    yaw.step(100, -100)
check("+100 / -100 turns it clockwise", yaw.total < -1.0, yaw.total)

# ---- the infrared reads a wall (the site is the sensor's own; the profile's mount is not read when the model has one) -----
for metres in (0.4, 0.6):
    w = wall_world(metres)
    mujoco.mj_forward(w.model, w.data)
    sensor_x = float(w.data.site_xpos[mujoco.mj_name2id(w.model, mujoco.mjtObj.mjOBJ_SITE, "ultrasonic")][0])
    reading = w.range_cm()
    check(f"the range sensor reads a wall {metres} m from the origin: {100 * (metres - sensor_x):.1f} cm by the geometry, within 1 cm", abs(reading - 100 * (metres - sensor_x)) <= 1, reading)
check("with no wall in range it reads the world's maximum, 255 by default", wall_world(5.0).range_cm() == 255)
behind = MjWorld([Box("behind", -0.5, 0.0, 0.0, 1.0, 0.05, 5.0)], None, WorldParams(speed_m_s=STAND_IN_SPEED_M_S), (0.0, 0.0, 0.0), robot=XML)
check("a wall behind the robot is no echo", behind.range_cm() == 255, behind.range_cm())

# ---- it stops at a wall it is driven into ---------------------------------------------------------------------------------
w = wall_world(0.5)
run(w, 100, 100, 3.0)
check("driven at a wall it stops against it: the nose (0.135 m at most) under the wall's face at 0.5 m, contact reported, and it stays upright",
      0.3 < w.pose()[0] < 0.5 and w.contact and abs(w.height() - stand_z) < 0.01, (w.pose(), w.contact, w.height()))

# ---- reset is exact -----------------------------------------------------------------------------------------------------
w = wall_world(50.0)
run(w, 100, 60, 1.5)
w.reset((1.0, 2.0, 0.5))
check("reset(start): exactly there", w.pose() == (1.0, 2.0, 0.5), w.pose())
check("with no velocity at all, wheels at zero and the motors told zero",
      not np.any(w.data.qvel) and not np.any(w.data.ctrl) and w.tacho_deg("left") == 0.0 and w.tacho_deg("right") == 0.0 and w.data.time == 0.0,
      (np.abs(w.data.qvel).max(), w.data.time))
w.step(0, 0, 0.5)
check("and it stays there at rest, half a second on (under 2 mm of x and y, 1 mrad of yaw)",
      np.hypot(w.pose()[0] - 1.0, w.pose()[1] - 2.0) < 2e-3 and abs(w.pose()[2] - 0.5) < 1e-3, w.pose())
w = wall_world(50.0)
run(w, 100, 100, 1.0)
a = w.pose()
w.reset((0.0, 0.0, 0.0))
run(w, 100, 100, 1.0)
check("the same drive from the same reset is the same path (deterministic)", w.pose() == a, (a, w.pose()))

# ---- the world from a profile of the shape the operator's will have: a stand-in in a temporary folder -------------------
raw = json.loads((BOT / "profile.json").read_text())
raw["variants"]["sim"] = {}
raw["locomotion"]["cruise_mps"] = STAND_IN_SPEED_M_S
raw["locomotion"]["provenance"] = {"cruise_mps": "assumed"}
ir = raw["sensors"]["infrared"]
ir["fov_deg"] = 30
ir["mount"] = {"x_m": 0.0792, "y_m": 0.0}
ir["provenance"] = {k: "assumed" for k in ("range_m", "emergency_mm", "fov_deg", "mount.x_m", "mount.y_m")}
stand_in = TMP / "profile.json"
stand_in.write_text(json.dumps(raw))
check("the stand-in profile is in a temporary folder, not the repository's", REPO not in stand_in.parents, stand_in)
p = WorldParams.from_profile(load_profile(stand_in, "sim"))
check("from_profile on it: the speed, the cone, the range and the body are the profile's (the footprint's 0.172 m radius is the real profile's)",
      (p.speed_m_s, p.us_cone_deg, p.us_max_cm, p.body_radius_m, p.body_height_m) == (STAND_IN_SPEED_M_S, 30, 70, 0.172, 0.107), p)
w = wall_world(0.6, p)
check("a world built with it reads the wall from the model's site: 0.6 m less the 7.9 cm mount, within 1 cm, and the profile's 70 cm range is the sensor's",
      abs(w.range_cm() - (60 - 7.92)) <= 1, w.range_cm())
check("a wall beyond that range reads the range, 70", wall_world(1.2, p).range_cm() == 70, wall_world(1.2, p).range_cm())
try:
    WorldParams.from_profile(load_profile(BOT / "profile.json", "real"))
    refused = ""
except ValueError as exc:
    refused = str(exc)
check("a profile with no speed, no cone and no mount is refused, saying which (the world takes none from anywhere else)",
      all(k in refused for k in ("speed_m_s", "us_cone_deg", "us_forward_m")) or "no such variant" in refused, refused)

# ---- the profile's sim variant (the operator's 2026-12-20 values, assumed) builds the world -----------------------------------------------------
real_sim = WorldParams.from_profile(load_profile(BOT / "profile.json", "sim"))
check("the sim variant gives the world a speed, a 30 degree cone and the model's mount (0.0792), and its 70 cm range",
      (real_sim.speed_m_s, real_sim.us_cone_deg, real_sim.us_max_cm) == (0.39, 30, 70) and abs(real_sim.us_forward_m - 0.0792) < 1e-4, real_sim)
check("its speed is the sprocket's radius at the EV3 Large Motor's no-load 17.8 rad/s, within 1 %", abs(real_sim.speed_m_s - 17.8 * radius) < 0.01 * real_sim.speed_m_s,
      (real_sim.speed_m_s, 17.8 * radius))

# ---- the committed robot.xml is what the generator writes ----------------------------------------------------------------
library = Path(os.environ.get("LDRAW_DIR", Path.home() / "opt" / "ldraw" / "ldraw"))
if "EV3_TRACK3R_DIR" in os.environ:
    print("SKIP robot.xml against its generator: this is a copy under test")
elif not (library / "LDConfig.ldr").is_file():
    print(f"SKIP robot.xml against its generator: no LDraw library in {library} (make ldraw-fetch unpacks it)")
else:
    sys.path.insert(0, str(REPO / "robots" / "ldraw"))
    import from_ldraw

    with tempfile.TemporaryDirectory() as tmp:
        from_ldraw.build(BOT, from_ldraw.Library(library), out=Path(tmp))
        check("robot.xml is what robots/ldraw/from_ldraw.py writes from kinematics.json and the .mpd (regenerate with make build-robot ROBOT=ev3-track3r)",
              (Path(tmp) / "robot.xml").read_text() == XML.read_text())
        check("and robot.urdf too", (Path(tmp) / "robot.urdf").read_text() == (BOT / "robot.urdf").read_text())

print("MJ EV3 TRACK3R", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
