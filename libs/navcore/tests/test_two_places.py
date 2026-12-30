"""A thing a remote model saw is sure only when it was seen from two places where the robot stood: three answers to the same view repeat the same mistake (docs/rfc/RFC-0065-a-memory-of-things.md).
The search still drives to a thing seen from one place, which is how the second look is made. No model, no simulator.
Run: `uv run python tests/test_two_places.py` in libs/navcore."""

import math
import threading
import types

from navcore.navigator import Navigator
from navcore.seen import Seeker
from worldmodel.objects import Limits
from worldmodel.semantic_map import Detection, SemanticMap

from support import check, finish

LIMITS = Limits(walk_over_m=0.01, overhead_m=0.3, stand_m=0.25, assoc_m=0.15, unique_m=1.5, vantage_m=0.25, vantage_rad=0.26)
CUBE = (3.0, 0.0)


def known_map(places=2):
    m = SemanticMap({"blue_cube": {}}, limits=LIMITS)
    m.places_needed = places
    return m


def see(m, pose, at=CUBE, times=1):
    c, s = math.cos(pose[2]), math.sin(pose[2])
    dx, dy = at[0] - pose[0], at[1] - pose[1]
    for _ in range(times):
        changes = m.integrate([Detection(kind="blue_cube", x=c * dx + s * dy, y=-s * dx + c * dy, radius=0.05, z0=0.0, z1=0.1, range_m=math.hypot(dx, dy), confidence=0.5, source="t")], pose)
    return [c for c, _ in changes]


m = known_map(1)
see(m, (0.0, 0.0, 0.0), times=3)
check("a map that does not ask for two places is as before: three answers make it sure", len(m.confirmed()) == 1 and "places" not in m.objects[0].summary())

m = known_map()
see(m, (0.0, 0.0, 0.0), times=9)
o = m.objects[0]
check("nine answers from one place do not make it sure", not m.confirmed() and o.summary()["confirmed"] is False and o.summary()["places"] == 1, o.summary())
check("... but it is a place worth driving to", m.answered() == [o])
see(m, (0.0, 0.0, 0.2))
see(m, (0.2, 0.0, 0.0))
check("turning on the spot, or creeping, is no second place", not m.confirmed(), o.summary())
check("... and one answer from a second place makes it sure, and says so", see(m, (0.4, 0.0, 0.0)) == ["confirmed"] and m.confirmed() == [o] and o.summary()["places"] == 2, o.summary())

m = known_map()
see(m, (0.0, 0.0, 0.0))
see(m, (0.5, 0.0, 0.0))
check("two answers from two places are still one too few", not m.confirmed() and not m.answered())

m = known_map()
see(m, (0.0, 0.0, 0.0), times=3)
m.move((5.0, 1.0, math.pi / 2))
see(m, (5.0, 1.0, math.pi / 2), at=(m.objects[0].x, m.objects[0].y))
check("a corrected position moves the places it was seen from too", not m.confirmed(), m.objects[0].summary())

m = known_map()
see(m, (0.0, 0.0, 0.0), times=4)
for pose in ((0.5, 0.0, 0.0), (1.0, 0.0, 0.0), (1.5, 0.0, 0.0)):
    m.integrate([], pose)
    m.forget(pose, 69.0, 4.0, {"res_m": 0.1, "origin": [-1.0, -1.0], "width": 60, "height": 20, "cells": "." * 1200}, sighted=True)
check("a thing on the way to being looked at is not dropped by a few missed answers", m.answered() and m.sighted() == m.objects, m.objects[0].summary())

m = known_map()
see(m, (0.0, 0.0, 0.0), times=3)
back = SemanticMap.from_json({"objects": [{**m.objects[0].summary(), "places": 2}]}, m.kinds, limits=LIMITS)
check("a site's own thing given at the start of a run stays sure", len(back.confirmed()) == 1)


# ---- the search ----------------------------------------------------------------------------------------------------------
def seeker(m, still, walks=True):
    nav = types.SimpleNamespace(perception_info={"period_s": 3.0, "max_answer_age_s": 8.0}, perception_hfov_deg=69.0, semantic=m, _sem_lock=threading.Lock(), abort=None,
                                loc=types.SimpleNamespace(pose=lambda: (0.0, 0.0, 0.0)), intake=types.SimpleNamespace(moving=False), limits=LIMITS)
    s = Seeker(nav, types.SimpleNamespace(note=lambda **e: None), "blue_cube", "blue cube", 60.0)
    s.go = lambda obj: {"status": "reached", "stand": (2.7, 0.0, 0.0)} if walks else {"status": "refused", "why": "no way"}
    s.still_there = lambda obj: still
    s.beside = lambda kind: None
    return s


m = known_map()
see(m, (0.0, 0.0, 0.0), times=3)
s = seeker(m, None)
stood, _ = s.visit(s.known())
check("the search drives to a thing seen from one place, and the look on arrival makes it sure", stood is not None and len(m.confirmed()) == 1, m.objects[0].summary())

m = known_map()
see(m, (0.0, 0.0, 0.0), times=3)
s = seeker(m, "target_not_where_it_was: not there")
stood, why = s.visit(s.known())
check("a far guess that is not there on arrival is dropped", stood is None and m.objects[0].gone and not s.known() and "target_not_where_it_was" in why, m.objects[0].summary())
see(m, (2.0, 0.0, 0.0), times=2)
check("... two more answers do not bring it back as a target, nor make it sure", not s.known() and not m.confirmed(), m.objects[0].summary())
see(m, (2.0, 0.0, 0.0))
check("... three do", len(s.known()) == 1, m.objects[0].summary())

m = known_map()
see(m, (0.0, 0.0, 0.0), times=3)
see(m, (0.5, 0.0, 0.0))
s = seeker(m, "target_not_where_it_was: not there")
s.visit(s.known())
check("one that was sure is not dropped by the arrival alone", len(m.confirmed()) == 1 and not s.known(), m.objects[0].summary())

for still, walks in (("target_not_checked: no answer", True), (None, False)):
    m = known_map()
    see(m, (0.0, 0.0, 0.0), times=3)
    s = seeker(m, still, walks)
    s.visit(s.known())
    check("a nearer look that could not be made leaves it listed, not sure, and the search goes on without it", not m.objects[0].gone and not m.confirmed() and not s.known(), m.objects[0].summary())

# ---- a thing placed a little wrong from far off: seen again beside its place on arrival ----
def arrival(answers):
    """A robot standing where a cube was tracked at CUBE, given these answers one poll apart: each a list of where cubes are seen."""
    m = known_map()
    see(m, (0.0, 0.0, 0.0), times=3)
    here, left, placed, notes, clock = (2.7, 0.0, 0.0), list(answers), [], [], [0]

    def turn_of_the_poll():
        clock[0] += 1
        if left:
            cubes = left.pop(0)
            for c in cubes:
                see(m, here, at=c)
            placed.append({"captured_ns": clock[0], "at": [("blue_cube", *c) for c in cubes], "toward": []})

    nav = types.SimpleNamespace(perception_info={"period_s": 0.05, "max_answer_age_s": 0.15}, perception_hfov_deg=69.0, semantic=m, _sem_lock=threading.Lock(), abort=None, limits=LIMITS,
                                loc=types.SimpleNamespace(pose=lambda: here), intake=types.SimpleNamespace(moving=False, final=None, placed=placed), keep_lease=turn_of_the_poll,
                                state=types.SimpleNamespace(latest={"t_ns": 0}))
    s = Seeker(nav, types.SimpleNamespace(note=lambda **e: notes.append(e)), "blue_cube", "blue cube", 60.0)
    s.go = lambda obj: {"status": "reached", "stand": here}
    return m, s, notes


REAL = (3.1, 0.17)      # 0.20 m from where it was tracked: over assoc_m
m, s, notes = arrival([[], [REAL], [REAL], [], [REAL], [REAL]])
stood, why = s.visit(s.known())
check("a cube seen beside its place on arrival is waited for, not driven away from", stood is None and [round(v, 2) for v in (s.known()[0].x, s.known()[0].y)] == list(REAL), (why, [o.summary() for o in m.objects]))
stood, why = s.visit(s.known())
check("... and it is found there, and is the only one left", stood is not None and stood["object"]["x"] == REAL[0] and len(m.confirmed()) == 1 and len([o for o in m.objects if not o.gone]) == 1, (why, stood))
m, s, notes = arrival([[], [], []])
stood, why = s.visit(s.known())
check("with nothing of the kind in the arrival's answers the search goes on at once", stood is None and not s.known() and "seen_beside" not in [e["event"] for e in notes], notes)
m, s, notes = arrival([[], [REAL]] + [[]] * 20)
stood, why = s.visit(s.known())
check("... and one stray answer holds it for a few more only", stood is None and not s.known() and notes[-1]["event"] == "seen_beside" and notes[-1]["found"] is False and notes[-1]["answers"] <= 8, notes[-1])

# ---- a mistake the model repeats from the same view ----
m, s, notes = arrival([])
s.beside = lambda kind: None
visits, s.go = [], lambda obj: visits.append(obj.oid) or {"status": "reached", "stand": (2.7, 0.0, 0.0)}
s.still_there = lambda obj: "target_not_where_it_was: not there"
for _ in range(12):
    if s.known():
        s.visit(s.known())
    see(m, (0.0, 0.0, 0.0), times=3)        # and the far view says it again
check("a thing that is not there, and that the same far view keeps reporting, is driven to twice and no more", visits == ["blue_cube_1"] * 2 and len(m.objects) == 1, (visits, len(m.objects)))
check("... and it is not sure either", not m.confirmed(), m.objects[0].summary())

nav = Navigator.__new__(Navigator)
nav.limits, nav.profile, nav._closing = LIMITS, None, threading.Event()
import navcore.navigator as N  # noqa: E402

N.perception_sensor = types.SimpleNamespace(of=lambda p: types.SimpleNamespace(hfov_deg=69.0, latency_ms=0, lost_after_s=9.0, decide=None))
N.thread = lambda *a: types.SimpleNamespace(start=lambda: None)
nav.enable_perception(types.SimpleNamespace(info={"max_answer_age_s": 8.0, "period_s": 3.0, "range_m": 4.0, "segment": "vision.point", "budget": None}), {"blue_cube": {}})
check("a navigator that reads a remote model's answers asks for two places", nav.semantic.places_needed == 2)

finish("TWO PLACES")
