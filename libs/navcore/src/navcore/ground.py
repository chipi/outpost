"""Which floor the camera of a robot that draws its own map has seen, and where it saw that there is none (`own_map@1`, RFC-0069 step 4). Its map says what stands on the floor, never that
there is a floor: a stairwell is as empty as a corridor on it (2026-12-31, the first tours of a home drove across one).

    take(pose, floor, missing, near_m, doubt)   one view, in the robot's frame: `floor` the places where it saw the floor, `missing` where it saw something lower through it, `doubt` the strip
                 behind that up to the floor beyond, of which a low camera cannot tell (runfile.depthslice.ground)
    points()                     what the planner keeps the robot's ring away from: every missing place, and every one in doubt
    closed(robot, ring_m)        what it keeps the robot's body off, and no more than its body: the unseen places it came up to. Nobody saw a hole there, and a wider ring shuts a doorway whose middle was seen
    unseen(way, near_m)          the first place under the body on a way, a few decimetres ahead, whose floor nobody saw

A place is missing after LOOKS views in a row and floor again after LOOKS in a row, so one bad picture neither closes a way nor opens one. Where the robot has stood is floor, the places its
middle was over and none beside them: with its body or a margin round each, every step along unseen floor made more of it known. So is what lies round
the place it was put down at: that is nearer than its camera measures, and whoever put it there saw it.

A place in doubt is a hole until views see floor there that have no doubt or hole of their own within NEXT_M of it: from the same side a nearer view has nearly the same strip, and the floor just
past it lands on it when the robot is a few centimetres off. From the other side the edge is the near one, and sharp. Seen in doubt once, a place is no longer floor it has seen.

A robot with nothing that sees the floor (a lidar alone) is not held to any of this, and nothing here keeps it from a stairwell."""

import math

CELL_M = 0.05
LOOKS = 3
NEXT_M = 0.10               # a place counts as seen when the floor was seen this near it: a view's rays leave small gaps
STEP_M = 0.05
BESIDE = [(dx, dy) for dx in range(-2, 3) for dy in range(-2, 3) if math.hypot(dx, dy) * CELL_M <= NEXT_M]


class Ground:
    def __init__(self, body_m: float):
        self.body_m = body_m
        self.given_m = 0.0              # how far round its first place the floor is taken as given: the camera's nearest, once a view says it
        self._at = (0.0, 0.0, 0.0)      # where this memory's own frame lies on the map: a moved frame moves this and no cell
        self._began: tuple | None = None
        self._floor: set = set()        # seen by the camera
        self._stood: set = set()        # under the robot's middle
        self._missing: dict = {}        # cell -> [looks in a row that say missing, looks in a row that say floor, whether it counts as missing]
        self._doubt: dict = {}          # cell -> the same three, for the places in doubt
        self._shut: set = set()         # unseen places the robot came up to; seen as floor, they open again

    def move(self, d: tuple) -> None:
        """The map's frame changed by d (x, y, yaw)."""
        x, y, a = self._at
        c, s = math.cos(d[2]), math.sin(d[2])
        self._at = (d[0] + c * x - s * y, d[1] + s * x + c * y, a + d[2])

    def take(self, pose: tuple, floor: list, missing: list, near_m: float = 0.0, doubt: list = ()) -> bool:
        """True when a place became missing or in doubt, or stopped being it."""
        self._stand(pose)
        self.given_m = max(self.given_m, near_m)
        c, s = math.cos(pose[2]), math.sin(pose[2])

        def cells(points):
            return {self._cell((pose[0] + c * x - s * y, pose[1] + s * x + c * y)) for x, y in points}
        gone = cells(missing)
        dim = cells(doubt) - gone
        seen = cells(floor) - gone - dim
        self._floor |= seen
        self._shut -= seen
        past = {q for q in seen & self._doubt.keys() if not any((q[0] + dx, q[1] + dy) in gone or (q[0] + dx, q[1] + dy) in dim for dx, dy in BESIDE)}
        changed = self._count(self._missing, gone, seen)
        return self._count(self._doubt, dim, past) or changed

    @staticmethod
    def _count(held: dict, said: set, seen: set) -> bool:
        changed = False
        for q in said:
            e = held.setdefault(q, [0, 0, False])
            e[0], e[1] = e[0] + 1, 0
            if e[0] >= LOOKS and not e[2]:
                e[2] = changed = True
        for q in seen & held.keys():
            e = held[q]
            e[0], e[1] = 0, e[1] + 1
            if e[1] >= LOOKS:
                changed = changed or e[2]
                del held[q]
        return changed

    def points(self) -> list:
        return [self._place(q) for q in self._holes()]

    def closed(self, robot: tuple | None = None, ring_m: float = 0.0) -> list:
        """An unseen place within `ring_m` of the robot is left out: it holds the robot (`unseen`), and as a thing to stay away from it would shut the robot in where it stands."""
        return [p for p in map(self._place, self._shut) if robot is None or math.dist(p, robot[:2]) > ring_m]

    def is_missing(self, p: tuple) -> bool:
        q = self._cell(p)
        return any(held.get(q, (0, 0, False))[2] for held in (self._missing, self._doubt))

    def missing(self) -> int:
        return len(self._holes())

    def _holes(self) -> set:
        return {q for held in (self._missing, self._doubt) for q, e in held.items() if e[2]}

    def unseen(self, way: list, near_m: float = 0.0) -> tuple | None:
        """Looked at along the way's middle and along both edges of the body. An edge's place within `near_m` of where the way begins is passed over: what the robot turned onto the spot beside is
        too near for its camera and for a plan round it."""
        for a, b in zip(way, way[1:]):
            n = max(1, math.ceil(math.dist(a[:2], b[:2]) / STEP_M))
            for i in range(1, n + 1):
                p = (a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n)
                if not self._known(p):
                    return p
                a_, b_ = (a[1] - b[1], b[0] - a[0])
                k = self.body_m / (math.hypot(a_, b_) or 1.0)
                for q in ((p[0] + k * a_, p[1] + k * b_), (p[0] - k * a_, p[1] - k * b_)):
                    if math.dist(q, way[0][:2]) > near_m and not self._known(q):
                        return q
        return None

    def over(self, way: list) -> tuple | None:
        """The first known hole the body would come over on this way, nearer than it is now: a way that leads off one it already stands beside is free."""
        if not way:
            return None
        start, keep = way[0][:2], self.body_m + CELL_M / math.sqrt(2.0)      # the hole may reach to the corner of its cell
        reach = keep + sum(math.dist(a[:2], b[:2]) for a, b in zip(way, way[1:]))
        for q in (q for q in self.points() if math.dist(q, start) <= reach):
            if min(math.dist(q, p[:2]) for p in way) < min(keep, math.dist(q, start) - 0.005):
                return q
        return None

    def shut(self, p: tuple, ring_m: float = 0.0) -> bool:
        """An unseen place on the way, and the unseen ones within `ring_m` of it, are to stay away from until their floor is seen: one place alone is a fence with gaps. False: it was one already."""
        q, r = self._cell(p), math.ceil(ring_m / CELL_M)
        had = q in self._shut
        self._shut |= {q} | {c for dx in range(-r, r + 1) for dy in range(-r, r + 1) if math.hypot(dx, dy) * CELL_M <= ring_m and not self._known(self._place(c := (q[0] + dx, q[1] + dy)))}
        return not had

    def _known(self, p: tuple) -> bool:
        local = self._local(p)
        if self._began is not None and math.dist(local, self._began) <= self.given_m + self.body_m:
            return True
        cx, cy = self._cell(p)
        if self.is_missing(p) or (cx, cy) in self._doubt:       # floor seen beside a hole does not make the hole floor
            return False
        r = round(NEXT_M / CELL_M)
        return (cx, cy) in self._stood or any((cx + dx, cy + dy) in self._floor for dx in range(-r, r + 1) for dy in range(-r, r + 1) if math.hypot(dx, dy) * CELL_M <= NEXT_M)

    def _stand(self, pose: tuple) -> None:
        if self._began is None:
            self._began = self._local(pose)
        self._stood.add(self._cell(pose))

    def _local(self, p: tuple) -> tuple:
        c, s = math.cos(self._at[2]), math.sin(self._at[2])
        x, y = p[0] - self._at[0], p[1] - self._at[1]
        return (c * x + s * y, c * y - s * x)

    def _cell(self, p: tuple) -> tuple:
        x, y = self._local(p)
        return (math.floor(x / CELL_M), math.floor(y / CELL_M))

    def _place(self, q: tuple) -> tuple:
        x, y = (q[0] + 0.5) * CELL_M, (q[1] + 0.5) * CELL_M
        c, s = math.cos(self._at[2]), math.sin(self._at[2])
        return (self._at[0] + c * x - s * y, self._at[1] + s * x + c * y)
