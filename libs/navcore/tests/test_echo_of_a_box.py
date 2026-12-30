"""Whose echo it is when the robot turns beside a box it knows (2026-12-30, the box searches): the belief had the box past the cone's edge while the sensor still heard it, its echoes became points on
the axis where nothing stands, and the robot, 0.14 m from one of them, would not turn to face the box. No robot, no simulator.
Run: `uv run python tests/test_echo_of_a_box.py` in libs/navcore."""

import math
from types import SimpleNamespace

from navcore import plugins
from navcore.navigator import Navigator
from worldmodel.objects import Part

from support import check, finish, profile

prof = profile("ev3")
rng = plugins.load(prof)["range_sensing"]
MARGIN, CELL = prof.footprint.lethal_m, 0.05


def box(x: float, y: float) -> list:
    return [Part(x, y, 0.05, 0.05, 0.0, 0.0, 0.1)]


def placed(pose: tuple, range_m: float, parts: list) -> tuple | None:
    """Where an echo is put in the map, or None when it is no known object's."""
    at = rng.from_object({"range_m": range_m}, pose, parts, MARGIN, CELL)
    return None if at is None else (pose[0] + math.cos(pose[2]) * at[0] - math.sin(pose[2]) * at[1], pose[1] + math.sin(pose[2]) * at[0] + math.cos(pose[2]) * at[1])


YELLOW = box(2.98, 2.563)       # where the robot had it; it stood at (3.0, 2.55)
turning = (3.1268, 2.3082, 2.6428)     # drive 3 at 61.8 s: by its belief the box is a few centimetres outside the cone
got = placed(turning, 0.16, YELLOW)
check("an echo beside a known box, a little past the cone's edge by the belief, is the box's", got is not None and YELLOW[0].distance(got) < 0.08, got)
later = (2.89, 2.28)            # where the robot then stood and would not turn
check("... so that nothing is remembered nearer to where the robot stops than the box itself", got is not None and math.dist(got, later) > MARGIN, got and math.dist(got, later))
check("in the cone it is as it was", (lambda q: q is not None and YELLOW[0].distance(q) < 0.05)(placed((3.187, 2.234, math.radians(122)), 0.28, YELLOW)))
check("an echo far shorter than the box is not the box's", placed((3.187, 2.0, math.radians(110)), 0.12, YELLOW) is None)
check("an echo while the box is well to the side is not the box's", placed((2.98, 1.8, 0.0), 0.62, YELLOW) is None)
check("... nor one with the box behind", placed((2.98, 2.3, math.radians(-90)), 0.25, YELLOW) is None)
check("... nor one with the box 9 cm outside the cone: something may stand ahead", placed((1.0, 1.0, 0.0), 0.30, box(1.086 + 0.35 * math.cos(math.radians(40)), 1.0 + 0.35 * math.sin(math.radians(40)))) is None)
check("no echo is nobody's", rng.from_object({"range_m": None}, turning, YELLOW, MARGIN) is None)


def nearer(range_m: float) -> float:
    """What the navigator says of a box placed with its face 0.25 m ahead of the robot when the sensor reads `range_m`."""
    nav = Navigator.__new__(Navigator)
    nav.range, nav.fp, nav.loco, nav._map_raw = rng, prof.footprint, prof.locomotion, None
    nav.localisation = SimpleNamespace(pose=lambda: (1.0, 1.0, 0.0))
    view = SimpleNamespace(ok=True, frame={"range_m": range_m}, pose=(1.0, 1.0, 0.0))
    nav._newest_view, nav._is_placed = lambda: view, lambda gv: True
    return nav.nearer_than_placed(SimpleNamespace(parts=box(1.30, 1.0)))


mount = rng.from_object({"range_m": 0.2}, (1.0, 1.0, 0.0), box(1.30, 1.0), MARGIN)[0] - 0.2
check("a box read 6 cm nearer than it was placed: stand that much farther back", abs(nearer(0.19 - mount) - 0.06) < 0.02, nearer(0.19 - mount))
check("a box read 6 cm farther than it was placed: no farther back", nearer(0.31 - mount) == 0.0, nearer(0.31 - mount))

finish("ECHO OF A BOX")
