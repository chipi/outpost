"""The connector's state: the core's minimum (RFC-0038 section 3.4), built from a LEGO gate's `robot.state`.

    wall_ns         the connector's wall clock at receipt (RFC-0025 section 3.6 rule 2: the connector is where the clocks meet)
    t_ns            when the wheels were read: the receipt less the `age_s` the gate gives with its reading (the receipt itself from a gate
                    that gives none); it never goes back. A picture is paired with the pose of its instant by it
    epoch           counts the times the dead-reckoning frame restarted (the gate was lost and came back: its tachos start again, so
                    odom restarts at the origin); a consumer pairing states across a reset reads it
    odom            {"position": [x, y, 0.0], "yaw"}: the tachos by dead reckoning, counter-clockwise positive, as the recorder's; the
                    heading from the gate's gyro instead (settings.gyro, the EV3's: its angle is clockwise positive, so the yaw is its change
                    reversed, from the first sample), the distance still the tachos'
    move            {"applied": [vx, 0.0, vyaw], "limited_by": [...]}: the tracks' powers as a twist (zero when the gate stopped
                    itself), and what stopped it
    safety          {"obstacle_stop", "deadman_stop"}: the gate's own stops, its 15 cm forward stop and its deadman, as flags
    joints          the measured angles in radians, one per name of the profile's joints.names and in its order (robotd's shape), from the gate's
                    `joints` {name: radians}; left out when the profile names none or the gate did not measure every one of them: a joint the
                    robot does not measure is not in the profile's names, and a list with a hole in it would put an angle on the wrong joint

Everything else the gate reports is left out: the core reads the rest with `.get`."""

import dataclasses
import math

from runfile.adapters import nxt as nxt_run

from .settings import Settings, to_twist

STOPS = ("obstacle_stop", "deadman_stop")
OLDEST_S = 1.0              # an age over this is no reading's: the gate reads every 0.05 s


class NoTachos(RuntimeError):
    """The gate's state has no tacho counts: it cannot be dead-reckoned and nothing is made up for it."""


NXT_NOTHING_CM = 255        # what the NXT's ultrasonic reads with nothing in range


def _reading(gate: dict) -> tuple:
    """(has a reading, metres or None for nothing in range) from the gate's state in either gate's words: the EV3 gate's `range_m` and
    `has_range`, or the NXT gate's `sensors[port] = {kind: ultrasonic, value: cm}` (255 is nothing; a null value is no reading)."""
    if "has_range" in gate:
        m = gate.get("range_m")
        return bool(gate["has_range"]), None if m is None else float(m)
    for reading in (gate.get("sensors") or {}).values():
        if isinstance(reading, dict) and reading.get("kind") == "ultrasonic" and reading.get("value") is not None:
            cm = float(reading["value"])
            return True, None if cm >= NXT_NOTHING_CM else cm / 100.0
    return False, None


def range_frame(gate: dict, t_ns: int, seq: int) -> dict | None:
    """The range frame of the navigator's depth socket, from the same gate state as the robot state (so `t_ns` pairs them): `range_m`
    the nearest echo in metres, None for nothing in range. None (no frame at all) when the gate gave no reading: a robot with no
    sensor, or a sensor not read this sample, is silent, not blind-and-clear."""
    has, m = _reading(gate)
    return {"t_ns": t_ns, "range_m": m, "seq": seq} if has else None


SETTLE_S = 0.5              # after its wheels stop a robot still rocks and coasts: what the gyro says until then is a turn
LEARN_S = 2.0               # a stand shorter than this says too little of the drift: the gyro's angle comes in whole degrees
REMEMBER_S = 60.0           # how much standing the learnt drift weighs at most: a gyro's drift changes as it warms
STEP_DEG = 1.0              # the smallest change the EV3's gyro reports


class GyroRest:
    """A gyro read by a robot that knows when it stands (docs/wip/NAVIGATION-PLAN.md step 4). With the wheels still, a change no faster than `rest_deg_s` is the gyro's drift: the heading stays, and the
    drift's rate is learnt and taken off while the robot drives. A faster one is a turn (somebody turned the robot) and is taken whole. Off (every change is a turn) without `rest_deg_s`."""

    def __init__(self, rest_deg_s: float | None):
        self.rest, self.drift = rest_deg_s, 0.0       # deg/s, in the gyro's own direction
        self._learnt, self._t, self._moved, self._stand = 0.0, None, None, None

    def turned(self, angle: float, was: float, wheels: bool, t: float) -> float:
        """The degrees turned since the last sample, the gyro reading `angle` now and `was` then; `wheels`: a wheel turned."""
        if self.rest is None:
            return angle - was
        dt = 0.0 if self._t is None else max(0.0, t - self._t)
        self._t = t
        if wheels or self._moved is None:
            self._learn(was, t - dt)
            self._moved = t
        if t - self._moved < SETTLE_S:
            return angle - was - self.drift * dt
        if self._stand is None:
            self._stand = (t - dt, was)
        since, start = self._stand
        if abs(angle - start) > self.rest * (t - since) + STEP_DEG:
            self._stand = (t, angle)
            return angle - start
        return 0.0

    def gap(self) -> None:
        self._t = self._stand = None

    def _learn(self, angle: float, t: float) -> None:
        if self._stand is None:
            return
        (since, start), self._stand = self._stand, None
        stood = t - since
        if stood >= LEARN_S:
            self._learnt = min(REMEMBER_S, self._learnt + stood)
            self.drift += (stood / self._learnt if stood < self._learnt else 1.0) * ((angle - start) / stood - self.drift)


class ShortTurns:
    """A gyro that reads a clockwise turn short by the share `short` of it: what is missing is put back. A change within one step of the gyro's reading is
    not yet a turn: the angle comes in whole degrees, and the steps of a straight drive would add up to one that was never made."""

    def __init__(self, short: float):
        self._more = 1.0 / (1.0 - short) - 1.0
        self._over = 0.0                    # degrees clockwise of the last left-most heading, up to STEP_DEG: the play

    def whole(self, turned: float) -> float:
        """The degrees really turned, clockwise positive, when the gyro says `turned`."""
        at = max(0.0, self._over + turned)
        self._over = min(at, STEP_DEG)
        return turned + self._more * (at - self._over)


class GyroOdometry(nxt_run.Odometry):
    """The tachos' distance along a heading the gyro gives: the gyro's change since the last sample, reversed (its angle counts clockwise), is the
    yaw turned. A sample with no gyro reading, or the first after a gap in them, turns by the tachos' own difference: the gyro's angle across
    a gap is not a turn the robot made while it was unseen.

    `slip` (the profile's localisation.odometry.turn_slip_m_per_rad, 0 when it names none): the metres the robot is carried backwards for each radian
    it turns, either way, which the tachos do not count. It is taken off the distance only while a wheel turns: the gyro's noise at a stand is no turn.
    `cw_short` (localisation.odometry.gyro_cw_short): the share of a clockwise turn the gyro does not report."""

    def __init__(self, g, slip: float = 0.0, rest_deg_s: float | None = None, cw_short: float = 0.0):
        super().__init__(g)
        self._angle, self._slip, self._rest, self._short = None, slip, GyroRest(rest_deg_s), ShortTurns(cw_short)

    def step(self, tacho: dict, angle=None, t: float = 0.0) -> tuple:
        g = self.g
        cur = (tacho.get(g.left), tacho.get(g.right))
        if None in cur:
            return self.pose()
        if self.last is not None:
            dl = (cur[0] - self.last[0]) * (-1 if g.invert_left else 1) * self.m_per_deg
            dr = (cur[1] - self.last[1]) * (-1 if g.invert_right else 1) * self.m_per_deg
            if angle is not None and self._angle is not None:
                dyaw = -math.radians(self._short.whole(self._rest.turned(angle, self._angle, bool(dl or dr), t)))
            else:
                dyaw = (dr - dl) / g.track_width_m
                self._rest.gap()
            d = (dl + dr) / 2.0 - (self._slip * abs(dyaw) if dl or dr else 0.0)
            self.x += d * math.cos(self.yaw + dyaw / 2.0)
            self.y += d * math.sin(self.yaw + dyaw / 2.0)
            self.yaw += dyaw
        self.last, self._angle = cur, angle
        return self.pose()


def _angle(gate: dict):
    """The gate's gyro angle in degrees, or None when it sends none or not a finite number."""
    gyro = gate.get("gyro")
    a = gyro.get("angle") if isinstance(gyro, dict) else None
    return float(a) if isinstance(a, (int, float)) and not isinstance(a, bool) and math.isfinite(a) else None


def _read_ns(gate: dict, wall_ns: int) -> int:
    """When the gate's reading was taken, on the connector's clock."""
    age = gate.get("age_s")
    ok = isinstance(age, (int, float)) and not isinstance(age, bool) and 0.0 <= age <= OLDEST_S
    return wall_ns - round(age * 1e9) if ok else wall_ns


class StateBuilder:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.epoch = 0
        self._t_ns = 0
        self._seen = False
        self._new_odometry()

    def _new_odometry(self) -> None:
        s = self.settings
        g = nxt_run.Geometry(s.sprocket_diameter_m, s.track_width_m, s.left, s.right, s.invert_left, s.invert_right, "connector settings")
        self.odom = GyroOdometry(g, s.turn_slip_m_per_rad, s.gyro_rest_deg_s, s.gyro_cw_short) if s.gyro else nxt_run.Odometry(g)

    def _ports(self, gate: dict) -> None:
        """The ports are the gate's own when it says them (`motors`, the EV3's and nxt-web's status): the odometry reads its tachos by port, and
        the settings' defaults are the NXT's. Adopted at the first sample; a gate that later says otherwise starts a new epoch."""
        motors = gate.get("motors")
        if not isinstance(motors, dict) or not all(isinstance(motors.get(k), str) and motors[k] for k in ("left", "right")):
            return
        if (motors["left"], motors["right"]) != (self.settings.left, self.settings.right):
            moved = self._seen
            self.settings = dataclasses.replace(self.settings, left=motors["left"], right=motors["right"])
            if moved:
                self.new_epoch()
            else:
                self._new_odometry()

    def new_epoch(self) -> None:
        """The gate's counters start again: the dead-reckoning frame does too."""
        self.epoch += 1
        self._new_odometry()

    def build(self, gate: dict, wall_ns: int) -> dict:
        tacho = gate.get("tacho")
        if not isinstance(tacho, dict):
            raise NoTachos("the gate's robot.state has no `tacho` (nxt-web before the connector): no odometry to give")
        self._ports(gate)
        read_ns = _read_ns(gate, wall_ns)
        x, y, yaw = self.odom.step(tacho, _angle(gate), read_ns / 1e9) if self.settings.gyro else self.odom.step(tacho)
        self._seen = True
        stops = gate.get("stops") or {}
        flags = {k: bool(stops.get(k)) for k in STOPS}
        halted = any(flags.values())        # a brick that stopped itself is not moving, whatever was last commanded
        vx, vyaw = (0.0, 0.0) if halted else to_twist(self.settings, gate.get("left") or 0, gate.get("right") or 0)
        self._t_ns = max(read_ns, self._t_ns + 1)
        out = {"t_ns": self._t_ns, "wall_ns": wall_ns, "epoch": self.epoch,
               "odom": {"position": [x, y, 0.0], "yaw": yaw},
               "move": {"applied": [vx, 0.0, vyaw], "limited_by": [k for k in STOPS if flags[k]]},
               "safety": flags}
        angles = self._joints(gate.get("joints"))
        if angles is not None:
            out["joints"] = angles
        return out

    def _joints(self, measured) -> list | None:
        names = self.settings.joints
        if not names or not isinstance(measured, dict):
            return None
        angles = [measured.get(n) for n in names]
        ok = all(isinstance(a, (int, float)) and not isinstance(a, bool) and math.isfinite(a) for a in angles)
        return [float(a) for a in angles] if ok else None
