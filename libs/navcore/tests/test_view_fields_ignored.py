"""map_fix@1 answers the same on the same views with and without the fields `range.view` carries for a mapper (RFC-0069 step 4, libs/runner/src/outpost_runner/image_face.py ViewServer). The navigator hands the localisation `captured_at_ns` and
`points` of an answer and nothing else (navcore.navigator `_ask_views`); this feeds one map_fix@1 a view as the server now answers it, with `free`, `low`, `low_clear`, `origin`, `sensor`, `sigma_m` and `field`, and another the same view as it
answered before, and compares what each takes, where each puts the belief, and what each records. The view is a wall 1.55 m ahead seen by 60 columns, the robot believed 0.1 m behind where it is, so the fix moves the belief. (That the server
gives the same `points` as before is libs/runner/tests/test_view_fields.py; the runner may not import navcore.)
Run: cd libs/navcore && uv run --frozen python tests/test_view_fields_ignored.py"""

from navcore.plugins.map_fix import MapFix

from support import check, finish

RES, W, H, TICK = 0.05, 60, 40, 50_000_000
GRID = {"res_m": RES, "origin": (0.0, 0.0), "width": W, "height": H, "cells": "".join("#" if (x == 51 or y in (0, H - 1)) else "." for y in range(H) for x in range(W))}
POINTS = [[1.55, -0.9 + 1.8 * i / 59] for i in range(60)]
OLD = {"status": "answer", "captured_at_ns": 6 * TICK, "points": POINTS}
NEW = {**OLD, "free": [[3.4, y / 10] for y in range(-8, 9)], "low": [[1.2, 0.0]], "low_clear": [[1.5, 0.9]], "origin": [0.08, 0.0, 0.145], "sensor": "oak", "sigma_m": 0.02,
       "field": {"fov_rad": 1.204, "near_m": 0.8, "far_m": 4.0}}


def fix_with(answer):
    """map_fix@1 as the navigator feeds it: the answer's `captured_at_ns` and its `points` as tuples."""
    p, events = MapFix(), []
    p.know(GRID)
    p.on_odom(0, (0.0, 0.0, 0.0))
    p.place((0.9, 1.0, 0.0))
    for i in range(1, 13):
        p.on_odom(i * TICK, (0.0, 0.0, 0.0))
    p.sight(answer["captured_at_ns"], [tuple(q) for q in answer["points"]])
    taken = p.fix(lambda **e: events.append(e))
    return taken, p.pose(), events, p.counts


old, new = fix_with(OLD), fix_with(NEW)
check("the view is taken, and moved the belief (the test is not of two do-nothings)", old[0] is True and abs(old[1][0] - 0.9) > 0.03, old[1])
check("the same view with the added fields and without them: taken alike, the belief put in the same place, the same events and counts", old == new, (old, new))
finish("VIEW FIELDS IGNORED")
