"""A thing looked for in the person's own words (find-things run 1, 2026-12-30: 0 of 5). Close by the camera has no depth, so an answer there is a direction and no place, and the arrival has to take
it; and a wrong first guess must not end a search. No model, no simulator. Run: `uv run python tests/test_named_things.py` in libs/navcore."""

import math
import threading
import types

from navcore.perception import Intake, look
from navcore.plugins import perception_sensor
from navcore.seen import Seeker
from runfile.perceptioncontract import check_result
from worldmodel.objects import Limits
from worldmodel.semantic_map import Detection, SemanticMap

from support import check, finish

LIMITS = Limits(walk_over_m=0.01, overhead_m=0.3, stand_m=0.25, assoc_m=0.15, unique_m=1.5, vantage_m=0.25, vantage_rad=0.26)
INFO = {"period_s": 0.05, "range_m": 4.0, "max_answer_age_s": 0.3}
POSE = (1.0, 0.0, 0.0)


def known(*places, kind="teddy"):
    m = SemanticMap({}, limits=LIMITS)
    m.places_needed = 2
    for x, y in places:
        for _ in range(3):
            m.integrate([Detection(kind=kind, x=x, y=y, radius=0.08, z0=0.0, z1=0.3, range_m=math.hypot(x, y), confidence=0.9, source="t")], (0.0, 0.0, 0.0))
    return m


def rig(m, search=False):
    """A seeker whose navigator stands at POSE, and `answer(...)`, which serves one more result of the model through the navigator's own reading of it."""
    trail = types.SimpleNamespace(at=lambda t: (POSE, "interpolated"))
    nav = types.SimpleNamespace(perception_info=INFO, perception_hfov_deg=69.0, perception_near_m=0.8, semantic=m, _sem_lock=threading.RLock(), abort=None, limits=LIMITS, intake=Intake(INFO, trail), frames_on=False, _t0=0.0,
                                state=types.SimpleNamespace(latest={"t_ns": 0}), localisation=types.SimpleNamespace(pose=lambda: POSE, to_map=lambda odom: odom), record=lambda **kw: None, keep_lease=lambda: None)
    nav.loc = nav.localisation
    s = Seeker(nav, types.SimpleNamespace(note=lambda **kw: None), "teddy", "teddy", 5.0, search=search)
    count = [0]

    def answer(toward=(), detections=()):
        count[0] += 1
        got = {"wall_ns": 10 + count[0], "seq": count[0], "status": "answer", "final": False, "captured_at_ns": count[0], "answered_at_ns": 5 + count[0], "detections": list(detections), "dropped": [],
               **({"toward": list(toward)} if toward else {})}
        assert not check_result(got), check_result(got)
        look(nav, types.SimpleNamespace(detect=lambda: got), nav.intake, 69.0)

    return s, answer


def arrive(at, *rays):
    m = known(at)
    s, answer = rig(m)
    s.now_ns = lambda: 0
    for r in rays:
        answer(toward=[r])
    return s.still_there(m.objects[0])


def ray(deg, kind="teddy", x=0.08, y=0.0):
    return {"kind": kind, "x": x, "y": y, "bearing_deg": deg}


AT = (1.45, 0.0)
check("the model points at the teddy the robot drove to, too near for a depth: it is there", arrive(AT, ray(2.0), ray(2.0)) is None)
check("... one of the two answers is enough, as for a thing with a place", arrive(AT, ray(80.0), ray(-5.0)) is None)
check("a direction that passes beside its place is not it", (arrive(AT, ray(35.0), ray(35.0)) or "").startswith("target_not_where_it_was"))
check("nor is one of another kind", (arrive(AT, ray(0.0, "mug"), ray(0.0, "mug")) or "").startswith("target_not_where_it_was"))
check("nor one that points away from it", (arrive(AT, ray(180.0), ray(180.0)) or "").startswith("target_not_where_it_was"))

check("the same direction from 1.5 m, where the camera would have a depth of it: what it points at is not there", (arrive((2.58, 0.0), ray(0.0), ray(0.0)) or "").startswith("target_not_where_it_was"))
check("... just outside the camera's nearest depth too, and just inside it counts", (arrive((1.90, 0.0), ray(0.0), ray(0.0)) or "").startswith("target_not_where_it_was") and arrive((1.86, 0.0), ray(0.0)) is None)
camera = {"kind": "depth_image", "source": "image", "hfov_deg": 60.0, "range_min_m": 0.33}
check("the nearest depth is the profile's own", perception_sensor.of({"sensors": {"cam": camera, "perception": {"lost_after_s": 9.0}}}).near_m == 0.33)

m = known((3.0, 0.0))
s, answer = rig(m)
before = [o.summary() for o in m.objects]
answer(toward=[ray(0.0), ray(20.0)])
check("a direction places nothing, and counts for nothing in the memory", [o.summary() for o in m.objects] == before and not s.nav.intake.placed[-1]["at"], m.objects)

good = {"wall_ns": 9, "seq": 1, "status": "answer", "final": False, "captured_at_ns": 1, "answered_at_ns": 2, "detections": [], "dropped": []}
check("the contract takes a result without directions, as before", check_result(good) == [] and check_result({**good, "toward": [ray(1.0)]}) == [])
for what, bad in (("no kind", {"x": 0.0, "y": 0.0, "bearing_deg": 1.0}), ("a bearing that is text", ray("left")), ("a key it does not know", {**ray(1.0), "range_m": 2.0})):
    check(f"must fail: a direction with {what}", check_result({**good, "toward": [bad]}) != [])
check("must fail: an unavailable result with a direction", check_result({**good, "status": "unavailable", "reason": "timeout", "toward": [ray(1.0)]}) != [])


# ---- a wrong first guess ------------------------------------------------------------------------------------------------
def goal(search, visits, later=()):
    """find() of a seeker whose look round found one thing; `visits`: what each drive says, None for there; `later`: the things each further search turns up."""
    s, _ = rig(known((3.0, 0.0)), search)
    left, turns, tried = list(visits), list(later), []
    here = [types.SimpleNamespace(oid="one")]
    s.look_round = lambda: (True, None)
    s.known = lambda: list(here)

    def visit(found):
        tried.append(found[0].oid)
        here.clear()
        why = left.pop(0)
        return ({"object": found[0].oid}, None) if why is None else (None, why)

    def more(unanswered):
        if not turns:
            return False, ("not_found", "no teddy found; looked from 5 places")
        here.append(types.SimpleNamespace(oid=turns.pop(0)))
        return True, None

    s.visit, s.search = visit, more
    return s.find(), tried


WRONG, STUCK = "target_not_where_it_was: not there", "the teddy was found but the robot could not get to it: no way"
(state, why, _), tried = goal(True, [WRONG, WRONG, None], ["two", "three"])
check("a search goes on after wrong guesses, and reaches the real one", state == "reached" and tried == ["one", "two", "three"], (state, why, tried))
(state, why, _), tried = goal(True, [WRONG])
check("nothing else in the whole home: not found, and the wrong guess is said", state == "not_found" and "5 places" in why and WRONG in why, (state, why))
(state, why, _), tried = goal(True, [STUCK])
check("one it saw and could not get to is never not_found", state == "failed" and "could not get to it" in why, (state, why))
(state, why, _), tried = goal(False, [WRONG], ["two"])
check("a goal without a search ends at the wrong guess, as before", state == "failed" and why == WRONG and tried == ["one"], (state, why, tried))
finish("NAMED THINGS")
