"""Building steps to a world file (RFC-0063 section 3). A description is `{"world": 1, "name", "kind"?, "steps": [...]}`; each step is `{"do": STEP, ...}`, the first a `site`. Lengths are metres,
turns degrees. The same description gives the same world, byte for byte: what is scattered comes from a seed.

A step that cannot be is refused with a sentence a person or a model can act on (`StepError`), never repaired in silence. `apply` takes several steps, all of them or none."""

import copy
import json
import math
import random
import re

from .catalogue import COLOURS, NAMED_BY_COLOUR, THINGS

VERSION = 1
SHAPE_LIMIT = 20000
WALL_T, WALL_H, DOOR_H = 0.12, 1.0, 2.05
TOUCH = 0.02        # two things may share this much: furniture stands against a wall
GROUNDS = {"floor": "soft", "grass": "grass", "concrete": "stone", "sand": "sand"}
SIDES = ("south", "north", "west", "east")
# step -> (needed fields, optional fields)
STEPS = {
    "site": ({"size"}, {"from", "ground", "start"}),
    "room": ({"rect"}, {"name", "doors", "open", "high", "colour"}),
    "wall": ({"from", "to"}, {"name", "doors", "high", "thick", "colour"}),
    "put": ({"thing"}, {"at", "in", "against", "along", "beside", "side", "name", "turn", "known", "colour"}),
    "grid": ({"thing", "from", "step", "count"}, {"name", "turn", "known", "colour", "without"}),
    "ring": ({"radius", "rows", "blocks"}, {"name", "centre", "deep", "first", "rise", "gangway_every", "colours"}),
    "scatter": ({"things", "count", "in", "seed"}, {"name", "apart", "known"}),
    "paint": ({"colour"}, {"name", "rect", "circle", "line", "in", "wide", "full"}),
    "maze": ({"cells", "cell", "seed"}, {"name", "from", "high"}),
    "stairs": ({"from", "count"}, {"name", "turn", "rise", "run", "wide"}),
    "slab": ({"rect", "top"}, {"name", "thick"}),
    "hills": ({"high", "wide", "seed"}, {"name", "rough"}),
}
EDITS = {"change": ({"name", "set"}, set()), "remove": ({"name"}, set())}


class StepError(ValueError):
    """A step that cannot be: `n` counts from 1, `step` is what was asked."""

    def __init__(self, n: int, step, why: str):
        super().__init__(f"step {n} ({(step.get('do') if isinstance(step, dict) else step)}): {why}")
        self.n, self.step, self.why = n, step, why


class _No(ValueError):
    pass


def _num(v, what, low=None, high=None):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise _No(f"{what} is a number, not {v!r}")
    if (low is not None and v < low) or (high is not None and v > high):
        raise _No(f"{what} is {v:g}; it can be from {low if low is not None else 'any'} to {high if high is not None else 'any'}")
    return float(v)


def _nums(v, n, what, low=None, high=None):
    if not isinstance(v, (list, tuple)) or len(v) != n:
        raise _No(f"{what} is a list of {n} numbers, not {v!r}")
    return [_num(q, what, low, high) for q in v]


def _whole(v, what, low, high):
    if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= high:
        raise _No(f"{what} is a whole number from {low} to {high}, not {v!r}")
    return v


def _rect(v, what):
    x0, x1, y0, y1 = _nums(v, 4, what)
    if not (x0 < x1 and y0 < y1):
        raise _No(f"{what} is [left, right, bottom, top] with left < right and bottom < top, not {v}")
    return x0, x1, y0, y1


def _colour(v):
    if isinstance(v, str) and v in COLOURS:
        return [*COLOURS[v], 1.0]
    if isinstance(v, (list, tuple)):
        return [*_nums(v, 3, "a colour", 0, 1), 1.0]
    raise _No(f"there is no colour {v!r}; there are {', '.join(COLOURS)}")


def _things(names):
    for t in names:
        if not isinstance(t, str) or t not in THINGS:
            raise _No(f"there is no {t!r} in the catalogue; there are {', '.join(sorted(THINGS))}")
    return names


def overlap(a: dict, b: dict, slack: float = 0.0) -> bool:
    """Whether two boxes share more than `slack` of room, in all three directions."""
    if min(a["z1"], b["z1"]) - max(a["z0"], b["z0"]) <= slack:
        return False
    dx, dy = b["cx"] - a["cx"], b["cy"] - a["cy"]
    if math.hypot(dx, dy) > math.hypot(a["hx"], a["hy"]) + math.hypot(b["hx"], b["hy"]):
        return False
    for yaw in (a["yaw"], a["yaw"] + math.pi / 2, b["yaw"], b["yaw"] + math.pi / 2):
        ux, uy = math.cos(yaw), math.sin(yaw)
        reach = sum(q["hx"] * abs(math.cos(q["yaw"]) * ux + math.sin(q["yaw"]) * uy) + q["hy"] * abs(math.cos(q["yaw"]) * uy - math.sin(q["yaw"]) * ux) for q in (a, b))
        if reach - abs(dx * ux + dy * uy) <= slack:
            return False
    return True


class _World:
    def __init__(self):
        self.boxes, self.objects, self.markings, self.rooms, self.doors = [], [], [], [], []
        self.bounds = self.start = self.terrain = self.ground = None
        self.names, self.kinds, self.placed = set(), {}, {}        # placed: a thing's name -> (thing, x, y, yaw)

    def box(self, name, cx, cy, w, d, h, z=0.0, yaw=0.0, colour="wall", shape=None):
        r = lambda v: round(v, 4)
        return {"name": name, "cx": r(cx), "cy": r(cy), "z0": r(z), "z1": r(z + h), "hx": r(w / 2), "hy": r(d / 2), "yaw": round(yaw, 6), "colour": _colour(colour),
                **({"shape": "cylinder"} if shape in ("round", "ball") else {})}

    def solid(self, boxes):
        if len(self.boxes) + len(boxes) > SHAPE_LIMIT:
            raise _No(f"that is more than {SHAPE_LIMIT} shapes in one world")
        for b in boxes:
            self.inside(b)
        self.boxes += boxes

    def inside(self, b, slack=0.5):
        """A shape stands in the world. A wall on its edge reaches half its own thickness outside."""
        c, s = abs(math.cos(b["yaw"])), abs(math.sin(b["yaw"]))
        ex, ey = c * b["hx"] + s * b["hy"], s * b["hx"] + c * b["hy"]
        x0, x1, y0, y1 = self.bounds
        if b["cx"] - ex < x0 - slack or b["cx"] + ex > x1 + slack or b["cy"] - ey < y0 - slack or b["cy"] + ey > y1 + slack:
            raise _No(f"it would stand outside the world, which runs from ({x0:g}, {y0:g}) to ({x1:g}, {y1:g})")

    def wall(self, name, a, b, doors, high, thick, colour):
        length, yaw = math.dist(a, b), math.atan2(b[1] - a[1], b[0] - a[0])
        if length < 0.1:
            raise _No("a wall is at least 10 cm long")
        if not isinstance(doors, list):
            raise _No(f"doors is a list of [along the wall to its middle, width], not {doors!r}")
        gaps = []
        for d in doors:
            at, wide = _nums(d, 2, "a doorway [along the wall to its middle, width]", 0)
            if wide < 0.2 or at - wide / 2 < 0 or at + wide / 2 > length + 1e-6:
                raise _No(f"a doorway {wide:g} m wide at {at:g} m does not fit in a wall of {length:.2f} m")
            gaps.append((at - wide / 2, at + wide / 2))
            self.doors.append({"wall": name, "width": wide, "at": [round(a[0] + math.cos(yaw) * at, 3), round(a[1] + math.sin(yaw) * at, 3)]})
        gaps.sort()
        if any(p[1] > q[0] for p, q in zip(gaps, gaps[1:])):
            raise _No("two doorways in this wall overlap")
        out, at = [], -thick / 2
        for lo, hi in [*gaps, (length + thick / 2, None)]:
            if lo - at > 0.001:
                m = (at + lo) / 2
                out.append(self.box(f"{name}/{len(out)}", a[0] + math.cos(yaw) * m, a[1] + math.sin(yaw) * m, lo - at, thick, high, 0.0, yaw, colour))
            if hi is not None and high > DOOR_H:
                m = (lo + hi) / 2
                out.append(self.box(f"{name}/over{len(out)}", a[0] + math.cos(yaw) * m, a[1] + math.sin(yaw) * m, hi - lo, thick, high - DOOR_H, DOOR_H, yaw, colour))
            at = hi
        return out

    def parts(self, name, thing, x, y, yaw, colour=None):
        c, s = math.cos(yaw), math.sin(yaw)
        most = max(THINGS[thing]["parts"], key=lambda p: p[2] * p[3] * p[4])[6]      # a thing's colour is its largest part's, wherever it has it
        return [self.box(f"{name}/{i}", x + c * p[0] - s * p[1], y + s * p[0] + c * p[1], *p[2:6], yaw, colour if colour and p[6] == most else p[6], p[7] if len(p) > 7 else None) for i, p in enumerate(THINGS[thing]["parts"])]

    def stand(self, name, thing, x, y, yaw, known, colour=None):
        """One thing on the floor: on the robot's map, or a surprise (`objects`)."""
        parts = self.parts(name, thing, x, y, yaw, colour)
        for p in parts:
            self.inside(p, TOUCH)
            hit = next((b for b in self.boxes if overlap(p, b, TOUCH)), None) or next((b for b in self.solids_of_objects() if overlap(p, b, TOUCH)), None)
            if hit:
                raise _No(f"{name} at ({x:g}, {y:g}) would stand inside {hit['name'].split('/')[0]}")
        self.keep(name, thing, x, y, yaw, known, parts, colour)
        self.placed[name] = (thing, x, y, yaw)

    def room(self, name):
        r = next((r for r in self.rooms if r["name"] == name), None)
        if r is None:
            raise _No(f"there is no room {name!r} yet; there are {', '.join(q['name'] for q in self.rooms) or 'none'}")
        return r

    def keep(self, name, thing, x, y, yaw, known, parts, colour=None):
        if known if known is not None else not THINGS[thing]["surprise"]:
            self.solid(parts)
            return
        own = THINGS[thing]["parts"]
        if not THINGS[thing]["surprise"] and any(p[0] or p[1] for p in own):
            raise _No(f"a {thing} is made of parts that stand apart, so it cannot be a surprise yet: leave `known` out")
        size = [round(max(2 * abs(p[k]) + p[k + 2] for p in own), 4) for k in (0, 1)] + [round(max(p["z1"] for p in parts), 4)]
        shaped = len(own) > 1 or len(own[0]) > 7
        self.objects.append({"id": name.replace(" ", "-"), "kind": f"{colour}_{thing}" if thing in NAMED_BY_COLOUR and isinstance(colour, str) else THINGS[thing]["kind"] or thing.replace(" ", "_"), "label": name, "colour": parts[0]["colour"],
                             "pose": {"x": round(x, 4), "y": round(y, 4), "yaw": round(yaw, 6)}, "size_m": size,
                             **({"parts": [{"shape": {"round": "cylinder", "ball": "ball"}.get(p[7] if len(p) > 7 else None, "box"), "at": [p[0], p[1], round(p[5] + p[4] / 2, 4)], "size": list(p[2:5]),
                                            "colour": b["colour"]} for p, b in zip(own, parts)]} if shaped else {})})

    def solids_of_objects(self):
        return [as_box(o) for o in self.objects]


def _to_start(w) -> None:
    """The world moved so that the robot starts at the origin, facing along x. A robot that its simulator can only stand at the origin (the duck, in Pollen's) can then start in any world, and
    the map, the truth and the replay share one frame. A quarter turn at a time: a box keeps its own turn and swaps its sides, so rooms and bounds stay along the axes."""
    sx, sy, yaw = w.start
    quarter = round(yaw / (math.pi / 2)) % 4
    r = lambda v: round(v, 4) + 0.0         # + 0.0: no -0.0 in the file

    def at(x, y):
        x, y = x - sx, y - sy
        for _ in range(quarter):
            x, y = y, -x
        return r(x), r(y)

    def rect(x0, x1, y0, y1):
        (ax, ay), (bx, by) = at(x0, y0), at(x1, y1)
        return min(ax, bx), max(ax, bx), min(ay, by), max(ay, by)

    for b in (*w.boxes, *w.markings):
        b["cx"], b["cy"] = at(b["cx"], b["cy"])
        if quarter % 2:
            b["hx"], b["hy"] = b["hy"], b["hx"]
    for o in w.objects:
        o["pose"]["x"], o["pose"]["y"] = at(o["pose"]["x"], o["pose"]["y"])
        o["pose"]["yaw"] = round(math.remainder(o["pose"]["yaw"] - quarter * math.pi / 2, 2 * math.pi), 6)
    for q in w.rooms:
        q["x0"], q["x1"], q["y0"], q["y1"] = rect(q["x0"], q["x1"], q["y0"], q["y1"])
    w.bounds, w.start = list(rect(*w.bounds)), [0.0, 0.0, 0.0]


def as_box(o: dict) -> dict:
    """A surprise as the box it is in the simulator."""
    return {"name": o["label"], "cx": o["pose"]["x"], "cy": o["pose"]["y"], "z0": 0.0, "z1": o["size_m"][2], "hx": o["size_m"][0] / 2, "hy": o["size_m"][1] / 2, "yaw": o["pose"]["yaw"],
            "colour": o["colour"]}


# ---- the steps -----------------------------------------------------------------------------------------------------------

def _site(w, name, s):
    wide, deep = _nums(s["size"], 2, "the size [width, depth]", 1, 400)
    x0, y0 = _nums(s.get("from", [0, 0]), 2, "from")
    w.bounds = [x0, x0 + wide, y0, y0 + deep]
    w.ground = s.get("ground", "floor")
    if w.ground not in GROUNDS:
        raise _No(f"there is no ground {w.ground!r}; there are {', '.join(GROUNDS)}")
    x, y, turn = _nums(s.get("start", [x0 + wide / 2, y0 + deep / 2, 0]), 3, "start [x, y, turn]")
    if not (x0 < x < x0 + wide and y0 < y < y0 + deep):
        raise _No(f"the robot would start outside the world, at ({x:g}, {y:g})")
    if turn % 90:
        raise _No(f"the robot starts facing 0, 90, 180 or 270 degrees, not {turn:g}: the world is turned so that it starts at 0, and its rooms stay straight")
    w.start = [x, y, round(math.radians(turn), 6)]


def _room(w, name, s):
    x0, x1, y0, y1 = _rect(s["rect"], "rect")
    b = w.bounds
    if x0 < b[0] - 1e-6 or x1 > b[1] + 1e-6 or y0 < b[2] - 1e-6 or y1 > b[3] + 1e-6:
        raise _No(f"the room reaches outside the world, which runs from ({b[0]:g}, {b[2]:g}) to ({b[1]:g}, {b[3]:g})")
    doors, open_ = s.get("doors", {}), s.get("open", [])
    if not isinstance(doors, dict) or set(doors) - set(SIDES) or not isinstance(open_, list) or set(map(str, open_)) - set(SIDES):
        raise _No(f"doors is a map from a side to its doorways, and open a list of sides; the sides are {', '.join(SIDES)}")
    if set(doors) & set(open_):
        raise _No(f"the {sorted(set(doors) & set(open_))[0]} side is open, so it has no doorway")
    ends = {"south": ((x0, y0), (x1, y0)), "north": ((x0, y1), (x1, y1)), "west": ((x0, y0), (x0, y1)), "east": ((x1, y0), (x1, y1))}
    high, colour = _num(s.get("high", WALL_H), "high", 0.05, 30), s.get("colour", "wall")
    for side in SIDES:
        if side not in open_:
            w.solid(w.wall(f"{name} {side} wall", *ends[side], doors.get(side, []), high, WALL_T, colour))
    w.rooms.append({"name": name, "x0": x0, "x1": x1, "y0": y0, "y1": y1})


def _wall(w, name, s):
    w.solid(w.wall(name, _nums(s["from"], 2, "from"), _nums(s["to"], 2, "to"), s.get("doors", []), _num(s.get("high", WALL_H), "high", 0.05, 30),
                   _num(s.get("thick", WALL_T), "thick", 0.02, 2), s.get("colour", "wall")))


def _put(w, name, s):
    _things([s["thing"]])
    if sum(k in s for k in ("at", "against", "beside")) != 1 or ("in" in s) != ("against" in s) or ("along" in s and "against" not in s) or ("side" in s) != ("beside" in s):
        raise _No("where it stands is one of: at [x, y]; in a room, against a side (and along); beside a thing, on a side")
    if "colour" in s:
        _colour(s["colour"])
    x, y, turn = (*_nums(s["at"], 2, "at"), 0.0) if "at" in s else _against(w, s) if "against" in s else _beside(w, s)
    w.stand(name, s["thing"], x, y, math.radians(_num(s.get("turn", turn), "turn")), s.get("known"), s.get("colour"))


BACK = {"north": 0.0, "south": 180.0, "west": 90.0, "east": -90.0}       # the turn that puts a thing's back to that side


def _reach(thing, turn):
    """How far a thing reaches from its middle: {side: metres}, at a quarter turn."""
    c, s = round(math.cos(math.radians(turn))), round(math.sin(math.radians(turn)))
    if turn % 90:
        raise _No("beside a wall or a thing, turn is 0, 90, 180 or -90")
    xs, ys = [], []
    for p in THINGS[thing]["parts"]:
        x, y, hx, hy = c * p[0] - s * p[1], s * p[0] + c * p[1], (p[2] if c else p[3]) / 2, (p[3] if c else p[2]) / 2
        xs += [x - hx, x + hx]
        ys += [y - hy, y + hy]
    return {"west": -min(xs), "east": max(xs), "south": -min(ys), "north": max(ys)}


def _side(v):
    if v not in SIDES:
        raise _No(f"a side is {', '.join(SIDES)}, not {v!r}")
    return v


def _against(w, s):
    """Its back to a side of a room, `along` metres from that side's west or south end to its middle (left out: halfway)."""
    room, side = w.room(s["in"]), _side(s["against"])
    turn = _num(s.get("turn", BACK[side]), "turn")
    far, gap = _reach(s["thing"], turn), WALL_T / 2 + 0.01
    flat = side in ("south", "north")
    lo, hi = (room["x0"], room["x1"]) if flat else (room["y0"], room["y1"])
    before, after = (far["west"], far["east"]) if flat else (far["south"], far["north"])
    along = _num(s.get("along", (hi - lo) / 2), "along", 0)
    if before + after + 2 * gap > hi - lo:
        raise _No(f"a {s['thing']} is {before + after:.2f} m along that wall, and the room is only {hi - lo:.2f} m there")
    m = min(max(lo + along, lo + gap + before), hi - gap - after)          # in a corner it stands in the corner, not in the other wall
    return {"north": (m, room["y1"] - gap - far["north"], turn), "south": (m, room["y0"] + gap + far["south"], turn),
            "west": (room["x0"] + gap + far["west"], m, turn), "east": (room["x1"] - gap - far["east"], m, turn)}[side]


def _beside(w, s):
    """Next to a thing that stands already, facing it."""
    side = _side(s["side"])
    if s["beside"] not in w.placed:
        raise _No(f"there is no thing {s['beside']!r} yet; there are {', '.join(list(w.placed)[:20]) or 'none'}")
    thing, x, y, yaw = w.placed[s["beside"]]
    turn = _num(s.get("turn", BACK[side]), "turn")
    a, b = _reach(thing, math.degrees(yaw)), _reach(s["thing"], turn)
    back = {"north": "south", "south": "north", "west": "east", "east": "west"}[side]
    d = a[side] + b[back] + 0.05
    return {"north": (x, y + d, turn), "south": (x, y - d, turn), "west": (x - d, y, turn), "east": (x + d, y, turn)}[side]


def _grid(w, name, s):
    _things([s["thing"]])
    (x, y), (dx, dy) = _nums(s["from"], 2, "from"), _nums(s["step"], 2, "step")
    if not isinstance(s["count"], list) or len(s["count"]) != 2:
        raise _No("count is [across, up]")
    nx, ny = (_whole(c, "count", 1, 200) for c in s["count"])
    if nx * ny > 1000:
        raise _No(f"that is {nx * ny} things in one grid; it can be 1000")
    without = s.get("without", [])
    if not isinstance(without, list) or any(isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= nx * ny for n in without) or len(set(without)) >= nx * ny:
        raise _No(f"without is a list of places to leave free, by their numbers from 1 to {nx * ny}, counted up first, and not all of them")
    for i in range(nx):
        for j in range(ny):
            if i * ny + j + 1 in without:
                continue
            w.stand(f"{name} {i * ny + j + 1}", s["thing"], x + i * dx, y + j * dy, math.radians(_num(s.get("turn", 0), "turn")), s.get("known"), s.get("colour"))


def _scatter(w, name, s):
    if not isinstance(s["things"], list) or not s["things"]:
        raise _No("things is a list of names from the catalogue")
    things, count, apart = _things(s["things"]), _whole(s["count"], "count", 1, 500), _num(s.get("apart", 0.2), "apart", 0, 100)
    x0, x1, y0, y1 = _rect(s["in"], "in")
    rng, put = random.Random(_whole(s["seed"], "seed", 0, 2**31)), []
    for _ in range(count * 60):
        if len(put) == count:
            break
        x, y, yaw, thing = rng.uniform(x0, x1), rng.uniform(y0, y1), rng.uniform(0, 2 * math.pi), rng.choice(things)
        if math.dist((x, y), w.start[:2]) < 0.6 or any(math.dist((x, y), p) < apart for p in put):
            continue
        try:
            w.stand(f"{name} {len(put) + 1}", thing, x, y, yaw, s.get("known"))
        except _No as exc:
            if "stand" not in str(exc):
                raise
            continue
        put.append((x, y))
    if len(put) < count:
        raise _No(f"there is room for only {len(put)} of the {count}, {apart:g} m apart: ask for fewer, or put them closer together")


def _ring(w, name, s):
    """Terraces round a centre: rows of blocks on a rounded rectangle, with gangways."""
    cx, cy = _nums(s.get("centre", [0, 0]), 2, "centre")
    rx, ry = _nums(s["radius"], 2, "radius", 1)
    rows, blocks, every = _whole(s["rows"], "rows", 1, 100), _whole(s["blocks"], "blocks", 8, 360), _whole(s.get("gangway_every", 0), "gangway_every", 0, 360)
    deep, first, rise = _num(s.get("deep", 0.85), "deep", 0.1, 10), _num(s.get("first", 0.5), "first", 0.05, 10), _num(s.get("rise", 0.42), "rise", 0, 5)
    colours, boxes = s.get("colours", ["blue"]), []
    if not isinstance(colours, list) or not colours:
        raise _No("colours is a list of colours")
    f = lambda t: (abs(math.cos(t)) ** 3.2 + abs(math.sin(t)) ** 3.2) ** (-1 / 3.2)
    for row in range(rows):
        at = lambda t, a=rx + row * deep, b=ry + row * deep: (cx + a * f(t) * math.cos(t), cy + b * f(t) * math.sin(t))
        for j in range(blocks):
            if every and j % every == 0:
                continue
            t, d = (j + 0.5) / blocks * 2 * math.pi, math.pi / blocks
            a, b, m = at(t - d), at(t + d), at(t)
            boxes.append(w.box(f"{name}/{row}-{j}", *m, math.dist(a, b) * 1.02, deep, first + row * rise, 0.0, math.atan2(b[1] - a[1], b[0] - a[0]),
                               colours[(j // every if every else 0) % len(colours)]))
    w.solid(boxes)


def _paint(w, name, s):
    """A flat marking: never an obstacle, so it is in a list of its own that no map reads."""
    if sum(k in s for k in ("rect", "circle", "line", "in")) != 1:
        raise _No("paint takes one of rect, circle [x, y, radius], line [x, y, x, y] or in (a room: its whole floor)")
    colour, wide = _colour(s["colour"]), _num(s.get("wide", 0.12), "wide", 0.01, 50)
    r = lambda v: round(v, 4)
    mark = lambda cx, cy, hx, hy, yaw=0.0: w.markings.append({"name": name, "cx": r(cx), "cy": r(cy), "hx": r(hx), "hy": r(hy), "yaw": round(yaw, 6), "colour": colour})
    if "in" in s:
        q = w.room(s["in"])
        mark((q["x0"] + q["x1"]) / 2, (q["y0"] + q["y1"]) / 2, (q["x1"] - q["x0"]) / 2, (q["y1"] - q["y0"]) / 2)
    elif "rect" in s:
        x0, x1, y0, y1 = _rect(s["rect"], "rect")
        mark((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2)
    elif "line" in s:
        ax, ay, bx, by = _nums(s["line"], 4, "line")
        mark((ax + bx) / 2, (ay + by) / 2, math.dist((ax, ay), (bx, by)) / 2, wide / 2, math.atan2(by - ay, bx - ax))
    else:
        cx, cy, rad = _nums(s["circle"], 3, "circle")
        if not isinstance(s.get("full", False), bool) or rad <= 0:
            raise _No("a circle has a radius over 0, and full is true or false")
        if s.get("full"):               # strips across it: a pond, a round rug
            n = 60
            for i in range(n):
                y = rad * ((2 * i + 1) / n - 1)
                mark(cx, cy + y, math.sqrt(rad * rad - y * y), rad / n)
            return
        for i in range(48):
            a = i / 48 * 2 * math.pi
            mark(cx + rad * math.cos(a), cy + rad * math.sin(a), wide / 2, rad * math.tan(math.pi / 48), a)


def _maze(w, name, s):
    """Every cell can be reached from every other: a random tree over the cells, by its seed."""
    if not isinstance(s["cells"], list) or len(s["cells"]) != 2:
        raise _No("cells is [across, up]")
    nx, ny = (_whole(c, "cells", 2, 60) for c in s["cells"])
    size, high = _num(s["cell"], "cell", 0.2, 20), _num(s.get("high", 0.5), "high", 0.05, 5)
    ox, oy = _nums(s.get("from", w.bounds[::2]), 2, "from")
    rng, seen, stack, opened = random.Random(_whole(s["seed"], "seed", 0, 2**31)), {(0, 0)}, [(0, 0)], set()
    while stack:
        x, y = stack[-1]
        near = [q for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if 0 <= q[0] < nx and 0 <= q[1] < ny and q not in seen]
        if not near:
            stack.pop()
            continue
        q = rng.choice(near)
        opened.add(frozenset(((x, y), q)))
        seen.add(q)
        stack.append(q)
    for x in range(nx):
        for y in range(ny):
            for q, a, b in (((x + 1, y), (x + 1, y), (x + 1, y + 1)), ((x, y + 1), (x, y + 1), (x + 1, y + 1))):
                if q[0] < nx and q[1] < ny and frozenset(((x, y), q)) not in opened:
                    w.solid(w.wall(f"{name}/{x}-{y}-{'e' if q[0] > x else 'n'}", (ox + a[0] * size, oy + a[1] * size), (ox + b[0] * size, oy + b[1] * size), [], high, 0.05, "wall"))


def _stairs(w, name, s):
    x, y = _nums(s["from"], 2, "from")
    yaw, rise, run, wide = math.radians(_num(s.get("turn", 0), "turn")), _num(s.get("rise", 0.18), "rise", 0.01, 0.5), _num(s.get("run", 0.25), "run", 0.05, 2), _num(s.get("wide", 0.9), "wide", 0.2, 50)
    w.solid([w.box(f"{name}/{i}", x + math.cos(yaw) * (i + 0.5) * run, y + math.sin(yaw) * (i + 0.5) * run, run, wide, (i + 1) * rise, 0.0, yaw, "wood")
             for i in range(_whole(s["count"], "count", 1, 100))])


def _slab(w, name, s):
    x0, x1, y0, y1 = _rect(s["rect"], "rect")
    top, thick = _num(s["top"], "top", 0.02, 50), _num(s.get("thick", 0.12), "thick", 0.01, 2)
    if thick > top:
        raise _No("a slab thicker than it is high would reach under the floor")
    w.solid([w.box(name, (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0, thick, top - thick, 0.0, "soft")])


def _hills(w, name, s):
    if w.terrain:
        raise _No("a world has one ground of hills")
    w.terrain = {"kind": "hills", "high": _num(s["high"], "high", 0.01, 20), "wide": _num(s["wide"], "wide", 0.2, 200), "rough": _num(s.get("rough", 0), "rough", 0, 0.5),
                 "seed": _whole(s["seed"], "seed", 0, 2**31)}


MAKE = {"site": _site, "room": _room, "wall": _wall, "put": _put, "grid": _grid, "ring": _ring, "scatter": _scatter, "paint": _paint, "maze": _maze, "stairs": _stairs, "slab": _slab, "hills": _hills}


# ---- a description --------------------------------------------------------------------------------------------------------

def _fields(n, s, table):
    if not isinstance(s, dict) or not isinstance(s.get("do"), str) or s["do"] not in table:
        raise StepError(n, s, f"there is no such step; there are {', '.join(table)}")
    need, may = table[s["do"]]
    given = set(s) - {"do"}
    if need - given or given - need - may:
        raise StepError(n, s, f"it takes {', '.join(sorted(need))}" + (f" and may take {', '.join(sorted(may))}" if may else "")
                        + (f"; missing: {', '.join(sorted(need - given))}" if need - given else f"; not known: {', '.join(sorted(given - need - may))}"))


def named(steps: list) -> list:
    """The steps with a name for each: its own, else what it is and a number, so that `change` and `remove` can say which."""
    taken, out = {s["name"] for s in steps if isinstance(s, dict) and isinstance(s.get("name"), str)}, []
    for s in steps:
        if isinstance(s, dict) and "name" not in s and s.get("do") in STEPS and s["do"] != "site":
            base, i = str(s.get("thing") or s["do"]), 1
            while f"{base} {i}" in taken:
                i += 1
            s = {**s, "name": f"{base} {i}"}
            taken.add(s["name"])
        out.append(s)
    return out


def step(w: _World, s: dict) -> None:
    """One step, with a name, made in the world. _No when it cannot be; the world may then hold a part of it."""
    try:
        _fields(0, s, STEPS)
    except StepError as exc:
        raise _No(exc.why) from None
    name = s.get("name", "site")
    if not isinstance(name, str) or not re.fullmatch(r"[^/\n]{1,60}", name) or name in w.names:
        raise _No(f"the name {name!r} is used already" if name in w.names else "a name is a short text with no slash")
    if name == "floor" or name.startswith("floor_"):
        raise _No("the world's own ground is called floor: give this another name")
    if "known" in s and not isinstance(s["known"], bool):
        raise _No("known is true or false")
    w.names.add(name)
    MAKE[s["do"]](w, name, s)


def count(s: dict) -> int:
    """How many things a put or a grid sets out."""
    return s["count"][0] * s["count"][1] - len(set(s.get("without", []))) if s["do"] == "grid" else 1


def build(description: dict) -> dict:
    """The world file (`scene.json`, RFC-0063 section 9) of a description. StepError for the first step that cannot be."""
    if not isinstance(description, dict) or description.get("world") != VERSION:
        raise ValueError(f"a description has world: {VERSION}")
    title, steps = description.get("name"), description.get("steps")
    if not isinstance(title, str) or not title.strip() or not isinstance(steps, list) or not steps:
        raise ValueError("a description has a name and steps")
    w = _World()
    for n, s in enumerate(named(steps), 1):
        _fields(n, s, STEPS)
        if (s["do"] == "site") != (n == 1):
            raise StepError(n, s, "the first step is the site, and there is one")
        try:
            step(w, s)
        except _No as exc:
            raise StepError(n, s, str(exc)) from None
    _to_start(w)
    return {"id": re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "world", "name": title.strip(), "kind": str(description.get("kind") or "made"), "frame": "world",
            "bounds": w.bounds, "starts": {"default": w.start}, "ground": {"kind": w.ground, "colour": _colour(GROUNDS[w.ground])}, "boxes": w.boxes, "hazards": [], "rooms": w.rooms,
            **({"objects": w.objects} if w.objects else {}), **({"markings": w.markings} if w.markings else {}),
            # today's readers know flat ground only, and must refuse this one: version 2
            **({"scene_version": 2, "terrain": w.terrain} if w.terrain else {})}


def size(description: dict) -> list:
    """[wide, deep] as the person gave them. The world file's bounds are turned with the robot's start, so 8 by 6 can be 6 by 8 there."""
    return [round(float(v), 3) for v in description["steps"][0]["size"]]


def doors(description: dict) -> list:
    """The doorways of a description that builds: {wall, width, at}."""
    w = _World()
    for s in named(description["steps"]):
        if s["do"] in ("site", "room", "wall"):
            MAKE[s["do"]](w, s.get("name", "site"), s)
    return w.doors


def apply(description: dict, steps: list) -> dict:
    """The description with more steps, all of them or none. `change` and `remove` edit the step they name, so a description stays the list of what the world is, not its history."""
    out = copy.deepcopy(description)
    out["steps"] = named(out["steps"])
    base = len(out["steps"])
    if not isinstance(steps, list) or not steps:
        raise ValueError("steps is a list of building steps")
    asked = {}
    for n, s in enumerate(steps, 1):
        _fields(n, s, {**STEPS, **EDITS})
        if s["do"] not in EDITS:
            out["steps"] = named([*out["steps"], copy.deepcopy(s)])
            asked[out["steps"][-1].get("name")] = (n, s)
            continue
        i = next((i for i, q in enumerate(out["steps"]) if q.get("name", "site") == s["name"]), None)
        if i is None:
            raise StepError(n, s, f"nothing here is called {s['name']!r}; there are {', '.join(q.get('name', 'site') for q in out['steps'])}")
        if s["do"] == "remove":
            if i == 0:
                raise StepError(n, s, "the site cannot be removed")
            out["steps"].pop(i)
        else:
            if not isinstance(s["set"], dict) or not s["set"] or {"do", "name"} & set(s["set"]):
                raise StepError(n, s, "set is the fields to change, but not do or name")
            out["steps"][i] = {**out["steps"][i], **copy.deepcopy(s["set"])}
            asked[s["name"]] = (n, s)
    try:
        build(out)
    except StepError as exc:        # told in the numbers of the steps that were asked for, not of the whole description
        n, s = asked.get(exc.step.get("name", "site") if isinstance(exc.step, dict) else None, (exc.n - base if exc.n > base else exc.n, exc.step))
        raise StepError(n, s, exc.why) from None
    return out


def canonical(scene: dict) -> str:
    return json.dumps(scene, separators=(",", ":"), ensure_ascii=False)
