"""The EV3 gate's hardware on the Track3r's MuJoCo model (robots/ev3-track3r/robot.xml): ev3_sim_mujoco.MujocoHardware drives the tracked robot, whose sprocket
joints are the URDF's `left_wheel` and `right_wheel`, and the gate's own 15 cm forward stop acts on what its range sensor reads. In-process, on a virtual clock;
nothing touches a brick.

The Track3r's profile declares no speed, cone or mount, and has no `sim` variant (the operator's to give, AGENTS.md rule 1), so the world's numbers here are STAND-INS
in a WorldParams of this test, not values for the robot and not read from its profile.

Needs the meshes `make build-robot ROBOT=lego` builds and MuJoCo in nxt-web's venv (make sync-gate): without them it prints SKIP and says why.
Run: make test-gate ROBOT=ev3-base, or robots/nxt-shooterbot/.venv/bin/python apps/ev3-gate/tests/test_sim_track3r.py"""

import math
import sys
from pathlib import Path

from ev3test import check, finish

REPO = Path(__file__).resolve().parents[3]
XML = REPO / "robots" / "ev3-track3r" / "robot.xml"
SCENE = REPO / "scenes" / "apartment" / "scene.json"

if not (XML.parent / "meshes" / "chassis_collision.stl").is_file() or not XML.is_file():
    print("SKIP the EV3 gate on the Track3r in MuJoCo: no model or meshes in {} (make ldraw-fetch build-robot ROBOT=lego builds them)".format(XML.parent))
    sys.exit(0)
try:
    import mujoco  # noqa: F401
except ImportError:
    print("SKIP the EV3 gate on the Track3r in MuJoCo: this interpreter has no mujoco (nxt-web's venv does: make sync-gate)")
    sys.exit(0)

import ev3_gate  # noqa: E402
import ev3_sim_mujoco  # noqa: E402

STAND_IN = ev3_sim_mujoco.WorldParams(speed_m_s=0.25, body_radius_m=0.172, body_height_m=0.107, us_cone_deg=30.0, us_max_cm=70, us_forward_m=0.0792)


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now

    def run(self, gate, seconds, every=0.02):
        for _ in range(round(seconds / every)):
            self.now += every
            gate.tick()


clock = Clock()
hw = ev3_sim_mujoco.MujocoHardware(XML, None, (0.0, 0.0, 0.0), clock=clock, params=STAND_IN)
check("the hardware builds on the Track3r's model: its drive joints are the sprockets", [hw.world.model.joint(hw.world.drive_joint(s)).name for s in ("left", "right")] == ["left_wheel", "right_wheel"])
hw.set_duty(100, 100)
for _ in range(100):
    clock.now += 0.02
    hw.read()
read = hw.read()
x = hw.sim_truth()["pose"][0]
check("2 s at full power: the robot drove about 0.5 m (the stand-in's 0.25 m/s less the spin-up), straight, both tachos forward and alike, the speeds forward",
      0.3 < x < 0.6 and abs(hw.sim_truth()["pose"][1]) < 0.01 and read["positions"][0] > 500 and abs(read["positions"][0] - read["positions"][1]) < 20
      and min(read["speeds"]) > 100, (hw.sim_truth(), read))
hw.set_duty(-60, 60)
for _ in range(100):
    clock.now += 0.02
    hw.read()
st = hw.read()
check("a counter-clockwise turn reads negative on the gyro (clockwise positive, as for the EV3 base)", st["gyro"]["angle"] < -30.0 and st["gyro"]["rate"] < 0, st["gyro"])
hw.brake()
hw.reset((0.0, 0.0, 0.0))
read = hw.read()
check("nothing in range reads None, not 70: the infrared's full scale (the world's us_max_cm) is no echo, as the gate reads IR-PROX 100 percent", read["range_cm"] is None, read)
check("reset puts it back with the tachos at zero, the gyro at zero and the motors told zero", read["positions"] == [0, 0] and read["gyro"]["angle"] == 0.0 and hw.duty == [0, 0], read)

# --- the stop does not tip it, as for the base: a brake from full power, level --------------------------------------------------------------
clock = Clock()
bare = ev3_sim_mujoco.MujocoHardware(XML, None, (0.0, 0.0, 0.0), clock=clock, params=STAND_IN)
bare.set_duty(100, 100)
worst = 0.0


def pitch_deg(world):
    w_, x_, y_, z_ = world.data.xquat[1]
    return math.degrees(math.asin(max(-1.0, min(1.0, 2.0 * (w_ * y_ - z_ * x_)))))


for i in range(100):
    clock.now += 0.02
    bare.read()
    worst = max(worst, abs(pitch_deg(bare.world)))
x_brake = bare.sim_truth()["pose"][0]
bare.brake()
for i in range(100):
    clock.now += 0.02
    bare.read()
    worst = max(worst, abs(pitch_deg(bare.world)))
stop_m = bare.sim_truth()["pose"][0] - x_brake
check("a brake from full power stops it level (under 5 degrees of pitch at any time, under 1 at rest) in 0.01 to 0.2 m: {:.1f} deg, {:.3f} m".format(worst, stop_m),
      worst < 5.0 and abs(pitch_deg(bare.world)) < 1.0 and 0.01 < stop_m < 0.2, (worst, pitch_deg(bare.world), stop_m))

# --- the gate's 15 cm stop on the Track3r's range sensor, in the apartment ------------------------------------------------------------------
clock = Clock()
hw = ev3_sim_mujoco.MujocoHardware(XML, SCENE, (0.0, 2.5, math.pi / 2), clock=clock, params=STAND_IN)
gate = ev3_gate.Gate(hw, clock=clock)
conn = ev3_gate.Conn()
gate.call(conn, "hello", {"client": "t"})
gate.call(conn, "gate.acquire", {})
for _ in range(8):                                      # a move every 0.25 s, inside the 0.6 s deadman, as a driver sends them
    gate.call(conn, "robot.move", {"left": 100, "right": 100})
    clock.run(gate, 0.25)
after = hw.sim_truth()["pose"]
check("the gate's 15 cm stop holds it off the wall, on the sensor's reading, not touching it: obstacle_stop set, y {:.3f}".format(after[1]),
      gate.stops["obstacle_stop"] is True and not hw.world.contact and after[1] > 2.5 + 0.1, (gate.stops, after))
finish("EV3 gate on the Track3r in MuJoCo")
