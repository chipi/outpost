"""What the robot remembers stays where it was put on a map that is known: a correction there moves the robot, not the things (2026-12-29: 337 small corrections in one search carried a box
that was seen within 0.1 m a quarter of a metre and more away). With no known map the memory still moves with the belief's frame. No robot, no socket.
Run: make test-navcore, or `uv run python tests/test_memory_on_a_map.py` in libs/navcore."""

import types

from navcore.frames import compose, inverse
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

finish("the memory on a known map")
