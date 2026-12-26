"""The maths of RFC-0039 R7's tipping lines (outpost_mujoco.posture): the hull of the floor contacts and the tilt at which the centre of mass passes over a line. Pure Python.
Run: cd libs/mujoco && uv run python tests/test_posture.py"""

import math
import sys

from outpost_mujoco.posture import convex_hull, tipping_margins

failures = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail is not None else ""))
    if not cond:
        failures.append(name)


check("a square's hull is its four corners, counter-clockwise, with the middle point and the collinear ones left out",
      convex_hull([(0, 0), (1, 0), (1, 1), (0, 1), (0.5, 0.5), (0.5, 0)]) == [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])
check("fewer than three points are themselves", convex_hull([(0, 0), (1, 1)]) == [(0.0, 0.0), (1.0, 1.0)])
sq = [(1, 1), (1, -1), (-1, -1), (-1, 1)]
m = tipping_margins(sq, (0.0, 0.0), 1.0)
check("a centre of mass in the middle of a 2 m square at 1 m height tips at 45 degrees over each of the four lines", all(abs(m[k]["tilt_deg"] - 45.0) < 1e-6 and abs(m[k]["distance_m"] - 1.0) < 1e-9 for k in ("front", "rear", "left", "right")), m)
m = tipping_margins(sq, (0.5, 0.0), 2.0)
check("moved 0.5 m forward and 2 m high: the front line is 0.5 m away (14.04 degrees), the rear 1.5 m (36.87), the sides 1 m (26.57)",
      abs(m["front"]["tilt_deg"] - math.degrees(math.atan2(0.5, 2.0))) < 1e-2 and abs(m["rear"]["tilt_deg"] - math.degrees(math.atan2(1.5, 2.0))) < 1e-2 and abs(m["left"]["tilt_deg"] - 26.565) < 1e-2, m)
m = tipping_margins([(2, 2), (2, -2), (-2, -2), (-2, 2)], (3.0, 0.0), 1.0)
check("a centre of mass outside the front line has a negative distance and tilt (already over it)", m["front"]["distance_m"] < 0 and m["front"]["tilt_deg"] < 0, m)
ev3 = [(0.009, 0.049), (0.009, -0.049), (-0.07, 0.0)]            # two wheels and a caster, as the EV3 base stands
m = tipping_margins(ev3, (-0.01, 0.0), 0.08)
check("the EV3's two wheels and its caster: a front line between the wheels, two slanted sides and no rear line", set(m) == {"front", "left", "right"} and abs(m["front"]["distance_m"] - 0.019) < 1e-6
      and abs(m["left"]["tilt_deg"] - m["right"]["tilt_deg"]) < 1e-6 and m["front"]["tilt_deg"] < m["left"]["tilt_deg"], m)
check("a line of contacts encloses no area: no margins", tipping_margins([(0, 0), (1, 0), (2, 0)], (1.0, 0.0), 1.0) is None and tipping_margins([(0, 0)], (0, 0), 1.0) is None)
check("a centre of mass at no height has none", tipping_margins(sq, (0, 0), 0.0) is None)
print("POSTURE", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
