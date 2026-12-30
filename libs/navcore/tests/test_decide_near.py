"""A thing looked for in the person's own words is decided from about a metre, where it is whole in the picture and has a depth, before the robot drives up to it (find-things run 2, 2026-12-30: one
answer of "ball" at a teddy bear's place, 0.26 m from it, was a false "reached"). No model, no simulator: the robot steps from place to place and `says(pose, n)` is what the model answers there.
Run: `uv run python tests/test_decide_near.py` in libs/navcore."""

import math
import threading
import types

from navcore.plugins.perception_sensor import deciding
from navcore.seen import Seeker
from worldmodel.objects import Limits
from worldmodel.semantic_map import Detection, SemanticMap

from support import check, finish

LIMITS = Limits(walk_over_m=0.01, overhead_m=0.3, stand_m=0.25, assoc_m=0.15, unique_m=1.5, vantage_m=0.25, vantage_rad=0.26)
DECIDE = types.SimpleNamespace(at_m=1.1, near_m=1.0, far_m=3.8, radius_m=0.08)      # the distance tried first, and the nearest and farthest that will do
RADIUS = 0.08
THING = (3.0, 0.0)
START = (0.0, 0.0, 0.0)
FAR = 1.7       # farther than this the robot has not come to look yet


def away(pose, at=THING) -> float:
    return math.dist(pose[:2], at)


class Robot:
    """The navigator and the explorer a Seeker is given, in one. `free(x, y)`: whether the robot can stand there; `stands`: whether its own sensors have something at the thing's place on arrival."""

    def __init__(self, says, free=lambda x, y: True, stands=True, named=True, seen=3):
        self.pose, self.says, self.free, self.n = START, says, free, 0
        self.semantic = SemanticMap({"ball": {"named": True} if named else {}, "teddy": {}}, limits=LIMITS)
        self.semantic.places_needed = 2
        self.perception_info, self.perception_hfov_deg, self.limits = {"period_s": 0.02, "max_answer_age_s": 0.1}, 69.0, LIMITS
        self.decide, self._sem_lock, self.abort, self.stood, self.notes = DECIDE, threading.RLock(), None, [], []
        self.loc = types.SimpleNamespace(pose=lambda: self.pose)
        self.intake = types.SimpleNamespace(moving=False, final=None, placed=[], far=set(), why=None, counts={"placed": 1, "unavailable": {}})
        self.state = types.SimpleNamespace(latest={"t_ns": 0})
        self.something_at = (lambda obj: stands(self, obj)) if callable(stands) else lambda obj: stands
        self.range = types.SimpleNamespace(half_cone_rad=math.radians(15))
        for _ in range(seen):
            self.keep_lease()

    def keep_lease(self) -> None:
        """One more answer of the model, to a picture taken where the robot stands."""
        self.n += 1
        got = self.says(self.pose, self.n)
        if got is None:
            return
        x, y, yaw = self.pose
        c, s = math.cos(yaw), math.sin(yaw)
        found = [Detection(kind=k, x=c * (a - x) + s * (b - y), y=-s * (a - x) + c * (b - y), radius=RADIUS, z0=0.0, z1=0.3, range_m=math.hypot(a - x, b - y), confidence=0.5, source="t") for k, a, b in got]
        with self._sem_lock:
            self.semantic.integrate(found, self.pose)
        self.intake.placed.append({"captured_ns": self.n, "at": [(k, a, b) for k, a, b in got], "toward": []})

    def go_to_object(self, obj, pose, costs, timeout_s=0.0, face=None, back_m=0.0, apart=(), **_) -> dict:
        r = LIMITS.stand_m + RADIUS + back_m
        ring = [(obj.x + r * math.cos(math.radians(a)), obj.y + r * math.sin(math.radians(a))) for a in range(0, 360, 10)]
        ring = [p for p in ring if self.free(*p) and all(math.dist(p, q[:2]) > LIMITS.vantage_m for q in apart)]
        if not ring:
            return {"status": "refused", "why": "nowhere free to stand", "stand": None}
        x, y = min(ring, key=lambda p: math.dist(p, pose[:2]))
        self.pose = (x, y, math.atan2(obj.y - y, obj.x - x))
        self.stood.append(self.pose)
        self.state.latest["t_ns"] = self.n
        return {"status": "reached", "stand": self.pose, "why": None}

    def note(self, **e) -> None:
        self.notes.append(e)

    def grid(self):
        return None

    def nearer_than_placed(self, obj) -> float:
        return 0.0

    def second_look(self, *a) -> bool:
        return False


def search(robot, rounds=1) -> tuple:
    """The goal's (state, reason, result) when the look round finds what the robot has already seen, and nothing after that."""
    s = Seeker(robot, robot, "ball", "ball", 30.0)
    s.costs = lambda: None
    s.face = lambda heading: setattr(robot, "pose", (*robot.pose[:2], heading)) or True
    s.look_round = lambda: (True, None) if s.known() else (False, s.nothing(0))
    return s.run()


def outcomes(robot) -> list:
    return [e["outcome"] for e in robot.notes if e.get("event") == "decided"]


def ball(pose, n):
    return [("ball", *THING)]


# ---- it is the thing ----
r = Robot(ball)
got = search(r)
check("a ball seen from afar is decided from about 1.1 m and then driven up to", got[0] == "reached" and outcomes(r) == ["it"], (got, outcomes(r)))
check("... the first place the robot stops at is that far from it, the last is the arrival's", len(r.stood) >= 2 and abs(away(r.stood[0]) - 1.1) < 0.02 and away(r.stood[-1]) < 0.4, [round(away(p), 2) for p in r.stood])

r = Robot(lambda pose, n: ball(pose, n) if away(pose) > 0.6 else [])
got = search(r)
check("a thing whole at 1.1 m of which only an edge is in view on arrival is reached: no name is asked for there (the bottle, 0.26 m)", got[0] == "reached", got)

r = Robot(ball, stands=False)
got = search(r)
check("one taken away before the last stretch is not", got[0] != "reached" and outcomes(r)[:1] == ["it"], (got, outcomes(r)))

def beside(robot, obj):
    """The thing really stands 31 degrees to the right of where the robot faces it: in the range sensor's cone only after a turn (the bottle of find-things run 2, 0 of 60 readings)."""
    x, y, yaw = robot.pose
    return abs(math.remainder(math.atan2(obj.y - y, obj.x - x) - math.radians(31) - yaw, math.tau)) <= math.radians(15)


r = Robot(ball, stands=beside)
got = search(r)
check("one a little to the side of where it was placed is found by turning a cone's width each way", got[0] == "reached", got)
check("... and the run says that the turn found it", [(e["there"], e["turned_deg"]) for e in r.notes if e.get("event") == "stands_there"] == [(True, -30.0)], r.notes[-2:])

# ---- it is not ----
r = Robot(lambda pose, n: [("ball", *THING)] if away(pose) > FAR or n % 3 == 1 else [("teddy", *THING)])       # answer 4, the first after the drive, is the wrong one
got = search(r)
check("a teddy bear the model calls a ball once in three answers is not the ball", got[0] == "not_found" and set(outcomes(r)) == {"not_it"}, (got, outcomes(r)))
check("... and the robot never drives up to it", r.stood and min(away(p) for p in r.stood) > 0.9, [round(away(p), 2) for p in r.stood])

r = Robot(lambda pose, n: [("ball", *THING)] if away(pose) > FAR else [])
got = search(r)
check("answers that have nothing there decide against it too", got[0] == "not_found" and set(outcomes(r)) == {"not_it"}, (got, outcomes(r)))

r = Robot(lambda pose, n: [("ball", *THING), ("teddy", THING[0], 0.25)])
got = search(r)
check("a teddy bear 0.25 m beside the ball does not speak against it", got[0] == "reached" and outcomes(r) == ["it"] and got[2]["object"]["y"] == 0.0, (got, outcomes(r)))
r = Robot(lambda pose, n: [("ball", 3.0, 0.25)] if away(pose) > FAR else [("teddy", 3.0, 0.25), ("ball", *THING)])
got = search(r)
check("... and a bear taken for the ball from afar, with the ball beside it, ends at the ball", got[0] == "reached" and abs(got[2]["object"]["y"]) < 0.05, (got, outcomes(r)))

# ---- seen from one place only ----
START = (1.9, 0.0, 0.0)
r = Robot(ball)
got = search(r)
places = [START, *r.stood[:-1]]
check("a ball first seen from 1.1 m is looked at from a second place before it is decided, and is then found", got[0] == "reached" and any(math.dist(p[:2], START[:2]) > LIMITS.vantage_m for p in r.stood[:-1]), (got, places))
r = Robot(lambda pose, n: [("ball", *THING)] if math.dist(pose[:2], START[:2]) <= LIMITS.vantage_m else [("teddy", *THING)])
got = search(r)
check("... and one that is a ball from the first place alone is not it", got[0] == "not_found" and set(outcomes(r)) == {"not_it"}, (got, outcomes(r)))
START = (0.0, 0.0, 0.0)

# ---- no room at 1.1 m ----
r = Robot(ball, free=lambda x, y: away((x, y)) < 0.5 or away((x, y)) > 1.6)
got = search(r)
check("with no room at 1.1 m it is decided from farther off, where it is still whole and has a depth", got[0] == "reached" and 1.6 < away(r.stood[0]) < DECIDE.far_m, (got, [round(away(p), 2) for p in r.stood]))
r = Robot(ball, free=lambda x, y: away((x, y)) < 0.9)
got = search(r)
check("with room only where the camera has no depth it could not be checked: said so, not reached and not `not_found`", got[0] == "failed" and "could not be checked" in (got[1] or "") and set(outcomes(r)) == {"unchecked"}, (got, outcomes(r)))

# ---- the model is away ----
r = Robot(lambda pose, n: ball(pose, n) if away(pose) > FAR else None)
got = search(r)
check("no answer at the place to look from decides nothing: could not be checked", got[0] == "failed" and "could not be checked" in (got[1] or "") and set(outcomes(r)) == {"unchecked"}, (got, outcomes(r)))

r = Robot(lambda pose, n: [])
got = search(r)
check("nothing seen at all is `not_found`, with nothing decided", got[0] == "not_found" and not outcomes(r), (got, outcomes(r)))

# ---- a place decided against, seen again ----
for beside, what in ((0.0, "the same place"), (0.2, "a second record beside it")):
    r = Robot(lambda pose, n: [("ball", *THING)] if away(pose) > FAR else [("teddy", *THING)])
    s = Seeker(r, r, "ball", "ball", 30.0)
    s.costs = lambda: None
    for _ in range(8):
        if s.known():
            s.visit(s.known())
        r.pose = START
        r.says = lambda pose, n, b=beside: [("ball", THING[0], THING[1] + b)] if away(pose) > FAR else [("teddy", *THING)]
        for _ in range(3):
            r.keep_lease()
    check(f"a place decided against that the far view keeps reporting, as {what}, is gone to once more and then not again", len(outcomes(r)) == 2, (outcomes(r), [o.summary()["id"] for o in r.semantic.objects]))

# ---- the distance, from the profile ----
OWN = {"unlisted": {"radius_m": 0.08, "z0": 0.0, "z1": 0.3}, "standing_pitch_deg": -1.24, "standing_z_m": 0.0013}
CAMERA = {"hfov_deg": 69.0, "width_px": 640, "height_px": 480, "range_min_m": 0.8, "range_m": 4.0, "mount": {"x_m": 0.08, "z_m": 0.145, "pitch_deg": 15.0}}
band = deciding({**OWN, "decide_m": 1.1}, CAMERA)
check("the band begins where the camera has a depth of the near face and ends where it has none", abs(band.near_m - 0.96) < 1e-6 and abs(band.far_m - 4.16) < 1e-6 and band.at_m == 1.1, band)
tall = deciding({**OWN, "unlisted": {**OWN["unlisted"], "z1": 0.45}, "decide_m": 1.6}, CAMERA)
check("... and farther off for a thing too high to be whole there", 1.3 < tall.near_m < 1.6, tall)
for d, what in ((0.9, "nearer than the depth begins"), (4.5, "out of the depth's reach")):
    try:
        deciding({**OWN, "decide_m": d}, CAMERA)
        said = None
    except ValueError as exc:
        said = str(exc)
    check(f"must fail: a distance {what}", said is not None and "decide_m" in said, said)
check("a profile with no such distance decides nothing", deciding(OWN, CAMERA) is None)

# ---- what the profile lists keeps its path ----
r = Robot(ball, named=False)
got = search(r)
check("a listed thing is driven straight up to, as before", got[0] == "reached" and not outcomes(r) and len(r.stood) == 1, (got, outcomes(r), len(r.stood)))

finish("DECIDE NEAR")
