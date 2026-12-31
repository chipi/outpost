"""Made-up homes and a made-up robot that drives in them, for every mapper alike (RFC-0069 section 7, step 1). No simulator.

The robot's faults are the simulated robot's own, read from its profile: the gyro's drift and its short clockwise turns, the
heading held below a turning rate, and the metres it is carried backwards while it turns. `drive` gives the mapper the line's
messages and keeps the truth on the test's side."""

import json
import math
import random
from dataclasses import dataclass
from pathlib import Path

from slam.line import Moved, Start, View

REPO = Path(__file__).resolve().parents[3]


def box(x0, y0, x1, y1):
    return [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)]


@dataclass(frozen=True)
class Home:
    walls: list
    doors: list
    start: tuple
    way: list
    round_at: tuple = ()


FOUR_ROOMS = Home(
    walls=box(0, 0, 8, 6) + [(4, 0, 4, 1.2), (4, 2.0, 4, 4.0), (4, 4.8, 4, 6), (0, 3, 1.5, 3), (2.3, 3, 5.7, 3), (6.5, 3, 8, 3)]
    + box(0, 4.9, 0.6, 6) + box(7.2, 0, 8, 0.9) + box(2.6, 0, 3.6, 0.5) + box(5, 5.4, 6.4, 6) + box(0, 1.0, 0.4, 2.0),
    doors=[(4, 1.2, 4, 2.0), (4, 4.0, 4, 4.8), (1.5, 3, 2.3, 3), (5.7, 3, 6.5, 3)],
    start=(1.0, 2.2, 0.0), way=[(1.9, 1.6), (1.9, 4.4), (6.1, 4.4), (6.1, 1.6), (1.9, 1.6), (1.9, 4.4)], round_at=(0, 1, 2, 3))

# Two rooms alike to the last box, side by side on a hall: only the way between them tells which one the robot is in.
ALIKE = Home(
    walls=box(0, 0, 9, 5) + [(0, 1.5, 1.6, 1.5), (2.4, 1.5, 6.6, 1.5), (7.4, 1.5, 9, 1.5), (4.0, 1.5, 4.0, 5), (5.0, 1.5, 5.0, 5)]
    + box(0, 4.2, 1.0, 5) + box(5.0, 4.2, 6.0, 5),
    doors=[(1.6, 1.5, 2.4, 1.5), (6.6, 1.5, 7.4, 1.5)],
    start=(2.0, 0.75, 0.0), way=[(2.0, 3.2), (2.0, 0.75), (7.0, 0.75), (7.0, 3.2), (7.0, 0.75), (2.0, 0.75)], round_at=(0, 3))

HALL = Home(walls=box(0, 0, 14, 1.2), doors=[], start=(1.0, 0.6, 0.0), way=[(12.5, 0.6)])


@dataclass(frozen=True)
class Sensor:
    name: str
    fov: float
    rays: int
    near_m: float
    far_m: float
    ahead_m: float
    up_m: float
    sigma_m: float
    hz: float


DEPTH = Sensor("depth", math.radians(69), 60, 0.8, 4.0, 0.08, 0.145, 0.015, 5.0)
LIDAR = Sensor("lidar", math.tau, 360, 0.05, 12.0, 0.0, 0.205, 0.01, 10.0)
SMALL = Sensor("small", math.radians(45), 8, 0.05, 3.5, 0.05, 0.15, 0.02, 10.0)


@dataclass(frozen=True)
class Faults:
    drift_rad_s: float = 0.0
    cw_under: float = 0.0
    rest_rad_s: float = 0.0
    slip_m_per_rad: float = 0.0
    slip_known: float = 1.0     # the share of the slip the odometry already takes out
    scale_sd: float = 0.01


def profile_faults() -> Faults:
    v = json.loads((REPO / "robots/ev3-base-oak/profile.json").read_text())["variants"]["sim"]
    o, n = v["localisation"]["odometry"], v["sensors"]["gyro"]["noise"]
    return Faults(math.radians(n["drift_deg_s"]), n["cw_under"], math.radians(o["gyro_rest_deg_s"]), o["turn_slip_m_per_rad"])


def cast(walls, x, y, a):
    dx, dy, best = math.cos(a), math.sin(a), math.inf
    for ax, ay, bx, by in walls:
        ex, ey = bx - ax, by - ay
        d = dx * ey - dy * ex
        if abs(d) < 1e-12:
            continue
        t = ((ax - x) * ey - (ay - y) * ex) / d
        u = ((ax - x) * dy - (ay - y) * dx) / d
        if 0 < t < best and 0 <= u <= 1:
            best = t
    return best


TURN_RAD_S = 0.6     # while it turns the gyro drifts too: at this rate the drift is so much for each radian


class Drive:
    """One drive of `home` with one sensor. `answers`, `true` and `wheels` are pose by pose, one for each view."""

    def __init__(self, home: Home, sensor: Sensor, mapper, seed: int, faults: Faults, start_at=None, saved=None):
        self.home, self.sensor, self.mapper, self.faults = home, sensor, mapper, faults
        self.rng = random.Random(seed)
        self.start = self.pose = tuple(start_at or home.start)
        self.wheel, self.scale = (0.0, 0.0, 0.0), 1.0 + self.rng.gauss(0, faults.scale_sd)
        self.t, self.next_view = 0.0, 0.0
        self.answers, self.true, self.wheels = [], [], []
        self.walls = list(home.walls)
        mapper.start(Start(along_per_m=2 * faults.scale_sd, turn_per_rad=max(faults.cw_under + faults.drift_rad_s / TURN_RAD_S, 0.005), home=saved))
        mapper.moved(Moved(0, 0.0, 0.0, 0.0))

    def see(self) -> View:
        s, (x, y, yaw), points, free = self.sensor, self.pose, [], []
        ox, oy = x + s.ahead_m * math.cos(yaw), y + s.ahead_m * math.sin(yaw)
        for i in range(s.rays):
            a = -s.fov / 2 + s.fov * (i + 0.5) / s.rays
            d = cast(self.walls, ox, oy, yaw + a)
            hit = s.near_m <= d <= s.far_m
            if d < s.near_m:
                continue
            r = d + self.rng.gauss(0, s.sigma_m) if hit else s.far_m
            (points if hit else free).append((s.ahead_m + r * math.cos(a), r * math.sin(a), s.up_m))
        return View(round(self.t * 1e9), s.name, (s.ahead_m, 0.0, s.up_m), s.sigma_m, points, free)

    def step(self, v, w, dt=0.05):
        f, (x, y, yaw) = self.faults, self.pose
        back = f.slip_m_per_rad * abs(w) * dt
        mid = yaw + w * dt / 2
        self.pose = (x + (v * dt - back) * math.cos(mid), y + (v * dt - back) * math.sin(mid), yaw + w * dt)
        said = w * (1 - f.cw_under if w < 0 else 1) - f.drift_rad_s
        said = said if abs(said) > f.rest_rad_s else 0.0
        gone = v * dt * self.scale - back * f.slip_known
        wx, wy, wa = self.wheel
        mid = wa + said * dt / 2
        self.wheel = (wx + gone * math.cos(mid), wy + gone * math.sin(mid), wa + said * dt)
        self.t += dt
        self.mapper.moved(Moved(round(self.t * 1e9), *self.wheel))
        if self.t + 1e-9 >= self.next_view:
            self.next_view = self.t + 1 / self.sensor.hz
            self.answers.append(self.mapper.view(self.see()))
            self.true.append(self.pose)
            self.wheels.append(self.wheel)

    def turn(self, by, rate=TURN_RAD_S):
        n = max(1, math.ceil(abs(by) / rate / 0.05))
        for _ in range(n):
            self.step(0.0, by / n / 0.05)

    def go(self, x, y, speed=0.25):
        while (d := math.hypot(x - self.pose[0], y - self.pose[1])) > 0.03:
            off = math.remainder(math.atan2(y - self.pose[1], x - self.pose[0]) - self.pose[2], math.tau)
            if abs(off) > 0.3:
                self.turn(off)
            else:
                self.step(min(speed, d / 0.05), max(-0.6, min(0.6, 2 * off)))

    def run(self):
        for i, (x, y) in enumerate(self.home.way):
            self.go(x, y)
            if i in self.home.round_at:
                self.turn(math.tau)
        return self
