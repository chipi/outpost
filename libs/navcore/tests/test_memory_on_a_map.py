"""What the robot remembers stays where it was put on a map that is known: a correction there moves the robot, not the things (2026-12-29: 337 small corrections in one search carried a box
that was seen within 0.1 m a quarter of a metre and more away). With no known map the memory still moves with the belief's frame. No robot, no socket.
Run: make test-navcore, or `uv run python tests/test_memory_on_a_map.py` in libs/navcore."""

import math
import types

from navcore.frames import compose, inverse
from navcore.hung import Hung
from navcore.minder import Minder
from navcore.navigator import Navigator
from support import check, finish


class Told:
    """The part of a navigator that keeps its memory in step with the belief's frame."""
    sync_memory, _map_stands, frames_on = Navigator.sync_memory, Navigator._map_stands, True

    def __init__(self, walls):
        self.localisation = types.SimpleNamespace(walls=walls)
        self.frame, self.kept, self.moved = (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), []
        self.loc = self

    def memory_delta(self):
        d, self.kept = compose(self.frame, inverse(self.kept)), self.frame
        return d if d != (0.0, 0.0, 0.0) else None

    def move_memory(self, d):
        self.moved.append(d)


for walls, name, want in ((None, "no known map: the memory moves with each change of the frame", 3), (object(), "a known map: nothing remembered moves", 0)):
    nav = Told(walls)
    for k in range(3):
        nav.frame = (0.06 * (k + 1), 0.0, 0.0)
        nav.sync_memory()
    check(name, len(nav.moved) == want, nav.moved)

nav = Told(None)
nav.localisation.walls = object()
nav.frame = (0.2, 0.0, 0.0)
nav.sync_memory()
nav.localisation.walls = None
nav.sync_memory()
check("a correction passed over is not owed later", nav.moved == [], nav.moved)

# 2027-01-01, five recorded drives without a map: turned together 12 to 65 times, a third of what the longest remembered ended over 0.15 m from anything real, across open floor it then would not drive
nav = Told(None)
nav.localisation.draws_own = True
for k in range(3):
    nav.frame = (0.0, 0.0, 0.03 * (k + 1))
    nav.sync_memory()
check("a map it draws itself: what is on it stays, a correction there moves the robot", nav.moved == [], nav.moved)

# ---- its obstacle points go with the places the map is drawn from, as the floor does (2027-01-01) ----
near = lambda a, b: math.dist(a, b) < 1e-9        # noqa: E731
h = Hung()
wall, other = (1.0, 0.5), (5.0, 0.5)
check("the first places move nothing", h.lie([], [[1, 0.0, 0.0, 0.0], [2, 4.0, 0.0, 0.0]]) == {})
check("places that did not move move nothing", h.lie([wall, other], [[1, 0.0, 0.0, 0.0], [2, 4.0, 0.0, 0.0], [3, 9.0, 0.0, 0.0]]) == {})
goes = h.lie([wall, other], [[1, 0.0, 0.0, 0.0], [2, 4.0, 0.2, 0.1], [3, 9.0, 0.0, 0.0]])
want = compose((4.0, 0.2, 0.1), (1.0, 0.5, 0.0))[:2]
check("only what hangs on the place that moved goes with it, turned as it turned", set(goes) == {other} and near(goes[other], want), goes)
goes = h.lie([wall, goes[other]], [[1, 0.0, 0.0, 0.0], [2, 4.0, 0.0, 0.0], [3, 9.0, 0.0, 0.0]])
check("there and back it is where it was: corrections do not add up", near(goes[want], other), goes)
goes = h.lie([wall, goes[want]], [[1, 0.0, 0.0, 0.0], [3, 9.0, 0.5, 0.0]])
check("its place dropped from the map: it goes with the nearest left", set(goes) == {other} and near(goes[other], (5.0, 1.0)), goes)
h.begin_again()
check("a map begun again has none of the old places", h.lie([wall], [[1, 3.0, 0.0, 0.0]]) == {})

nav = types.SimpleNamespace(blocked=[], fp=types.SimpleNamespace(radius_m=0.11), _seen=set(), record=lambda **k: None,
                            localisation=types.SimpleNamespace(begun_again=False, stands=[[1, 0.0, 0.0, 0.0]], pose=lambda: (0.0, 0.0, 0.0)))
nav._own = Minder(nav)
nav._keep_blocked = types.MethodType(Navigator._keep_blocked, nav)
nav._own.placed()
new, _ = nav._own.near.take((0.0, 0.0, 0.0), [(1.0, 0.0)], [], [], [])
nav.blocked.extend([*new, (2.0, 0.0)])            # one the camera saw, and an echo of the ultrasonic
nav.localisation.stands = [[1, 0.0, 0.3, 0.0]]
nav._own.placed()
check("the camera's point and the echo both lie as the map lies now", len(nav.blocked) == 2 and near(nav.blocked[0], (1.0, 0.3)) and near(nav.blocked[1], (2.0, 0.3)), nav.blocked)
check("and the camera's memory still holds its own, so that a look at the place clears it", nav._own.near.points() == nav.blocked[:1] and len(nav._seen) == 2, (nav._own.near.points(), nav._seen))

finish("the memory on a known map")
