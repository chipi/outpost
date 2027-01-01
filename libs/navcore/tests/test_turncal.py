"""How far a robot turns by a wall it sees (navcore.turncal), in a square room where the next wall looks the same: a robot with a clock of its own, no simulator."""
import math
import random
import sys

from navcore import turncal
from navcore.client import LeaseLost

failures, SEEDS = [], 60


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        failures.append(name)


class World:
    """A robot in a room: what it is told turns it, its odometry reads each way by its own share, and its camera sees the walls 69 degrees wide to 4 m."""

    def __init__(self, right=1.0, left=1.0, room=(1.5, 3.0, 2.5, 3.0), noise=0.0, facing=0.0, stuck_at=None, block=None, seed=1, bend=0.0):
        self.t, self.true, self.odom, self.rate = 0.0, facing, 0.3, 0.0
        self.share, self.room, self.noise, self.stuck_at, self.block = {-1: right, 1: left}, room, noise, stuck_at, block
        self.bend, self.bent = bend, None         # a slow bend across the picture, another one at every stand
        self.rng, self.moves, self.lost, self.turned = random.Random(seed), [], None, 0.0

    # the clock turncal reads
    def monotonic(self):
        return self.t

    def time_ns(self):
        return int(self.t * 1e9)

    def sleep(self, s):
        self.t += s
        if self.stuck_at is not None and self.turned > self.stuck_at:
            return
        d = self.rate * s
        self.turned += abs(d)
        self.true += d
        self.odom += d / self.share[1 if d > 0 else -1]

    # the robot and its camera
    def call(self, method, p=None):
        if method == "robot.move":
            if self.lost and self.turned > self.lost:
                raise _lost()
            self.rate = p["vyaw"]
            if self.rate:
                self.bent = None
            self.moves.append(p)
        if method == "range.view":
            self.t += 0.01
            return {"status": "answer", "captured_at_ns": self.time_ns(), "points": self.points()}
        return {}

    def close(self):
        pass

    @property
    def latest(self):
        return {"odom": {"position": [0, 0, 0], "yaw": math.remainder(self.odom, math.tau)}}

    def points(self):
        out = []
        self.bent = self.bent or [self.rng.gauss(0, self.bend) for _ in range(3)]
        for i in range(60):
            u = (i + 0.5) / 30 - 1
            a = math.radians(34.5 - 69 * (i + 0.5) / 60)
            w = a + self.true
            far = min(d / math.cos(w - k * math.pi / 2) for k, d in enumerate(self.room) if math.cos(w - k * math.pi / 2) > 1e-6)
            if self.block and abs(math.remainder(w - self.block[0], math.tau)) < self.block[1]:
                far = self.block[2]
            far += self.rng.gauss(0, self.noise) + self.bent[0] * u + self.bent[1] * (u * u - 0.33) + self.bent[2] * math.sin(3 * u)
            if 0.2 < far <= 4.0:
                out.append((far * math.cos(a), far * math.sin(a)))
        return out


def _lost():
    e = LeaseLost.__new__(LeaseLost)
    Exception.__init__(e, "gone")
    e.code, e.reason, e.holder = "lease_lost", "stopped_by_operator", None
    return e


def run(world, legs=turncal.LEGS, cancel_at=None, yaw_rad_s=4.2):
    turncal.time = world
    cal = turncal.TurnCalibration({"robot": "r", "view": "v"}, "test", {"yaw_rad_s": yaw_rad_s}, legs)
    cal._robot = cal._stream = cal._view = world
    cal.cw_short = 0.02
    if cancel_at is not None:
        cal._stop_asked = lambda: world.t > cancel_at
    cal._work()
    return cal


cal = run(World(right=1.025, left=1.0))
m = cal.measured
check("a gyro 2.5 in 100 short to the right is found within 0.05 in 100", cal.state == "done" and abs(m["right"]["ratio"] - 1.025) < 5e-4, (cal.state, cal.reason, m))
check("and nothing is found to the left", abs(m["left"]["ratio"] - 1.0) < 5e-4, m)
check("the last leg is ten turns, and says how long it took", m["right"]["turns"] == 10 and m["right"]["seconds"] > 10 and abs(m["right"]["wall_deg"] - 3600) < 30, m)
check("the speed it turned at is in the result, and what the robot corrected by", m["yaw_rad_s"] == 4.2 and m["cw_short"] == 0.02)
check("each leg is marked at its start and end", [x["name"] for x in cal.marks[:2]] == ["right-1-start", "right-1-end"] and len(cal.marks) == 12)
check("it stands at the end", cal.state == "done" and cal.step is None)

found = [run(World(right=r, left=2 - r)).measured for r in (0.96, 0.98, 1.005, 1.04)]
check("found alike whatever it starts from", all(abs(f["right"]["ratio"] - r) < 5e-4 and abs(f["left"]["ratio"] - (2 - r)) < 5e-4 for f, r in zip(found, (0.96, 0.98, 1.005, 1.04))), found)

noisy = [run(World(right=1.025, noise=0.03, seed=s)) for s in range(5)]
check("with 3 cm of noise on every ray: within 0.1 in 100", all(c.state == "done" and abs(c.measured["right"]["ratio"] - 1.025) < 1e-3 for c in noisy), [(c.state, c.reason, c.measured) for c in noisy])

hard = [run(World(right=1.025, noise=0.05, bend=0.02, seed=s)) for s in range(100, 100 + SEEDS)]
ends = [c.measured["right"]["ratio"] / 1.025 - 1 for c in hard if c.state == "done"]
refused = [c.reason for c in hard if c.state != "done"]
print(f"     the hard picture, {SEEDS} runs: refused {len(refused)}, the worst of the rest off by {max(map(abs, ends)):.2%}, middle {sorted(map(abs, ends))[len(ends) // 2]:.2%}")
check("5 cm on every ray and a 2 cm bend, another at every stand: never the wrong wall", all(abs(e) < 0.01 for e in ends), ends)
check("... and seldom refused: one in twenty at the most", len(refused) <= SEEDS / 20, refused)

straight = run(World(right=1.025), legs=(10,))
check("ten turns at once would take the next wall for the first: with 1, 3 and 10 it does not", straight.state == "failed" or abs(straight.measured["right"]["ratio"] - 1.025) > 5e-3, straight.measured)
far_off = run(World(right=1.12))
check("a robot too far off to be sure after one turn is refused, not guessed", far_off.state == "failed" and "too far to be sure" in far_off.reason, (far_off.state, far_off.reason))

for name, w, says in (("no wall in reach", World(room=(9, 9, 9, 9)), "sees too little"), ("not facing the wall", World(facing=math.radians(40)), ""),
                      ("a thing before the wall", World(block=(0.0, 0.35, 0.7)), "one flat wall")):
    c = run(w)
    check(f"{name}: failed, and says why; it did not turn", c.state == "failed" and says in c.reason and w.turned < 1e-6, (c.state, c.reason, w.turned))
stuck = run(World(stuck_at=2.0))
check("a robot that stops turning is said so", stuck.state == "failed" and "stopped turning" in stuck.reason, stuck.reason)
w = World()
c = run(w, cancel_at=12.0)
check("a cancel ends it, standing, with nothing measured", c.state == "cancelled" and c.measured is None and w.moves[-1]["vyaw"] == 0.0, (c.state, w.moves[-1]))
w = World()
w.lost = 3.0
c = run(w)
check("a STOP that takes the lease ends it as cancelled", c.state == "cancelled" and c.measured is None, (c.state, c.reason))


class Old(World):
    def call(self, method, p=None):
        self.asked = [*getattr(self, "asked", []), method]
        return super().call(method, p)


old = Old()
real_rpc, turncal.Rpc = turncal.Rpc, lambda *a, **k: old
try:
    turncal.TurnCalibration({"robot": "r", "view": "v"}, "test", {"yaw_rad_s": 4.2}).start()
    check("a robot that does not say how it corrects its gyro is refused at the start", False)
except RuntimeError as exc:
    check("a robot that does not say how it corrects its gyro is refused at the start, not taken for 0, and is never held or moved", "does not say" in str(exc)
          and "robot.move" not in old.asked and "gate.acquire" not in old.asked, (exc, old.asked))
finally:
    turncal.Rpc = real_rpc


class Profile(dict):
    def get(self, key, default=None):
        d = self
        for k in key.split("."):
            d = dict.get(d, k) if isinstance(d, dict) else None
        return default if d is None else d


full = Profile(sensors={"g": {"kind": "gyro"}}, locomotion={"yaw_max_rad_s": 4.2})
check("offered with a gyro and views of distances, not without either", turncal.offered(full, {"view": "v"}) and not turncal.offered(full, {"robot": "r"})
      and not turncal.offered(Profile(sensors={"r": {"kind": "range"}}), {"view": "v"}))
check("the rate is the profile's unless given", turncal.params(full, {}) == {"yaw_rad_s": 4.2} and turncal.params(full, {"yaw_rad_s": 1}) == {"yaw_rad_s": 1.0})
for bad in ({"yaw_rad_s": 5}, {"yaw_rad_s": 0}, {"yaw_rad_s": True}, {"yaw_rad_s": "2"}, {"seconds": 3}):
    try:
        turncal.params(full, bad)
        check(f"refused: {bad}", False)
    except ValueError:
        check(f"refused: {bad}", True)

print("TURNCAL PASS" if not failures else "TURNCAL FAIL " + ", ".join(failures))
sys.exit(1 if failures else 0)
