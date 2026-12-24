"""The EV3 gate's hardware on MuJoCo (LEGO-V1 step 2, RFC-0037): FakeHardware's interface (set_duty, brake, read) over outpost_mujoco's MjWorld on
robots/ev3-base/robot.xml, so ev3_sim.py runs the gate's own rules (the 0.6 s deadman, the 15 cm forward stop) on a robot
with physics. Workstation only: it imports outpost_mujoco and mujoco, which are in nxt-web's venv (`uv sync --extra mujoco`), and ev3_gate.py
never imports this module (ev3_sim.py does), so the brick's file stays Python 3.5 standard library.

The clock: the world advances in real time, lazily. Each call (the gate's watchdog reads every 50 ms) first steps the world up to now on the
powers the motors had until now, then applies the call. A stalled process lags in sim time (at most MAX_STEP_S is made up in one go).

What is read, and what it is not:
- positions: the wheel joints' degrees, positive going forward (the tacho's degrees: the wheel sits on the motor's shaft).
  The gate's `joints` are the same angles in radians (ev3_gate.py).
- speeds: the wheel joints' angular speed in degrees per second, positive going forward, as the tacho's `speed` is (counts per second on a
  360-count motor).
- gyro: the chassis yaw, accumulated (no wrap) from zero at start and at reset, in degrees and degrees per second, CLOCKWISE POSITIVE as
  ev3dev's gyro is believed to be (not verified on a brick), so a counter-clockwise turn (the world's positive yaw) reads negative. No drift
  and no noise: a real gyro has both.
- range_cm: the range site's ray fan (MjWorld.range_cm), whole centimetres; the profile's full scale (the world's us_max_cm: 255 for the ultrasonic, 70 for the
  infrared, whose IR-PROX reads 100 percent there) is nothing in range, None, as Ev3devHardware reads it (ev3_gate.py: 255 cm, 100 percent).
- battery: BATTERY_MV, a fixed value. SIMULATED: nothing drains it.
Every number of the physics is the model's assumption (robots/ev3-base/robot.xml's header), not the brick's."""

import math
import threading
import time
from pathlib import Path

from outpost_mujoco.mj_world import MjWorld
from outpost_mujoco.world import WorldParams
from runfile.profile import load_profile

BATTERY_MV = 7400               # SIMULATED, a fixed value: six AA cells, fresh
MAX_STEP_S = 0.25
CHUNK_S = 0.02
# A power that falls (a brake, a lower command, a reversal) falls at most this fast, in power units per second: the motors' stop is not
# instant. ASSUMED, not measured on the brick: the model's own stop, the wheels held at zero speed at the 0.4 N.m stall torque, stops from
# 0.25 m/s in 2.4 cm and pitches the robot 20 degrees onto its nose (the ultrasonic then reads the floor, 7 cm ahead, and the gate's forward stop
# holds it there); at 250 per second a stop from full power takes 0.4 s and 9.5 cm, level (measured on the model, pitch under 2 degrees).
BRAKE_SLEW_PER_S = 250.0


def _slewed(applied, target, dt):
    if target * applied >= 0 and abs(target) >= abs(applied):          # speeding up, or the same: at once
        return float(target)
    step = BRAKE_SLEW_PER_S * dt
    return max(applied - step, float(target)) if target < applied else min(applied + step, float(target))


def range_port(profile):
    """The port the profile's one range sensor is on (a string), or None when the profile is not given or names none."""
    ranges = [] if profile is None else [s for s in (profile.get("sensors") or {}).values() if isinstance(s, dict) and s.get("kind") == "range"]
    port = ranges[0].get("port") if len(ranges) == 1 else None
    return str(port) if port is not None else None


class MujocoHardware(object):
    """The brick's motors and sensors as the gate reads them, from a MjWorld."""

    fake = False
    simulated = True
    engine = "mujoco"

    def __init__(self, robot_xml, scene=None, start=(0.0, 0.0, 0.0), clock=time.monotonic, params=None, us_port=None):
        robot_xml = Path(robot_xml)
        self.clock = clock
        self.lock = threading.RLock()
        # the world's cone, range and body are the robot's profile's, in the simulator's variant (RFC-0044 step 4d); the profile beside the model when none is given
        profile = load_profile(robot_xml.parent / "profile.json", "sim") if params is None else None
        params = params or WorldParams.from_profile(profile)
        self.us_port = us_port if us_port is not None else range_port(profile)       # the port the profile names for the range sensor: where `sensors` puts the simulated ultrasonic
        if scene:
            self.world = MjWorld.from_scene(scene, params, tuple(start), robot=robot_xml)
        else:
            self.world = MjWorld([], None, params, tuple(start), robot=robot_xml)
        self.has_gyro, self.has_range = True, True
        self.ports = ["B", "C"]
        self.drive = params.drive          # False when the profile declares body.drive none (the bench rig): no wheels, no tachos, and the gate refuses `robot.move` (`no_drive`)
        self._wheel_dof = [int(self.world.model.jnt_dofadr[self.world.drive_joint(side)]) for side in ("left", "right")] if self.drive else []
        self.duty = [0, 0]
        self.braked = 0
        self.start = tuple(start)
        self._dof = self.world.model.jnt_dofadr[self.world._jid("chassis_free")]
        self.reset(self.start)

    def reset(self, start=None):
        """Back to a start pose at rest: wheels at zero, the gyro at zero, the motors told zero."""
        with self.lock:
            self.world.reset(None if start is None else tuple(start))
            self.duty = [0, 0]
            self.applied = [0.0, 0.0]
            self._yaw = self.world.pose()[2]
            self._turned = 0.0              # the yaw turned since, radians, counter-clockwise positive, not wrapped
            self._at = self.clock()

    def _advance(self):
        now = self.clock()
        dt = min(now - self._at, MAX_STEP_S)
        self._at = now
        while dt > 1e-9:
            h = min(dt, CHUNK_S)
            dt -= h
            self.applied = [_slewed(a, t, h) for a, t in zip(self.applied, self.duty)]
            self.world.step(self.applied[0], self.applied[1], h)
            yaw = self.world.pose()[2]
            self._turned += math.atan2(math.sin(yaw - self._yaw), math.cos(yaw - self._yaw))
            self._yaw = yaw

    def set_duty(self, left, right):
        if not self.drive:
            raise RuntimeError("this robot has no drive: its profile declares body.drive none")
        with self.lock:
            self._advance()
            self.duty = [left, right]

    def brake(self):
        with self.lock:
            self._advance()
            self.duty = [0, 0]
            self.braked += 1

    def read(self):
        with self.lock:
            self._advance()
            cm = self.world.range_cm()
            nothing = cm >= self.world.params.us_max_cm
            sensors = {self.us_port: {"kind": "ultrasonic", "unit": "cm", "value": None if nothing else float(cm)}} if self.us_port else {}
            rate = float(self.world.data.qvel[self._dof + 5])           # the body's z rate: the yaw rate, the model being level to a degree
            gyro = {"angle": -math.degrees(self._turned), "rate": -math.degrees(rate)}    # once: the mutation tests change this text and need it to be one place
            if not self.drive:
                return {"positions": None, "speeds": None, "gyro": gyro,
                        "range_cm": None if nothing else float(cm), "has_range": True, "sensors": sensors, "battery_mv": BATTERY_MV}
            speeds = [round(math.degrees(float(self.world.data.qvel[d])) * self.world._tacho_ratio, 1) for d in self._wheel_dof]
            return {"positions": [int(round(self.world.tacho_deg("left"))), int(round(self.world.tacho_deg("right")))], "speeds": speeds,
                    "gyro": gyro,
                    "range_cm": None if nothing else float(cm), "has_range": True, "sensors": sensors, "battery_mv": BATTERY_MV}

    def sim_truth(self):
        """The chassis pose now, and its height `z`, from the world itself: read-only, no command, no lease."""
        with self.lock:
            self._advance()
            return {"wall_ns": time.time_ns(), "pose": [round(v, 5) for v in self.world.pose()], "z": round(self.world.height(), 5)}

    def sim_geometry(self):
        """(sprocket diameter, effective track width) in metres that read this model's tachos back as its motion: what a recording's
        odometry needs. Measured by MjWorld on first use (a few seconds), so it is asked of a gate that is not driving."""
        with self.lock:
            d, w = self.world.track_geometry()
            self._at = self.clock()             # the measurement took wall time that is not this world's
            return {"sprocket_diameter_m": d, "track_width_m": w}
