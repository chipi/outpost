"""What a model sent, made to stand (RFC-0063 section 18). The builder refuses the first step that cannot be; a model's twenty right steps are not worth less for one wrong one. So here each step
is tried in turn: what is clearly meant is put right, a thing that would stand inside another is moved to the nearest free place, and what still cannot be is left out.

Nothing is repaired in silence: every repair and everything left out is a sentence in what comes back. The description that comes out builds as it is, by the strict builder. Steps that were right
come out as they went in."""

import copy
import math
import re

from . import build as B
from .catalogue import COLOURS, THINGS

# how far a thing is moved at most, in what steps, and what it keeps free when it is moved
NEAR_M, STEP_M, DOOR_M, START_M = 4.0, 0.15, 0.6, 0.5
START_FREE_M, START_FAR_M = 0.35, 6.0          # what the robot has free on each side where it starts, and how far its start is moved at most


ODD = (TypeError, ValueError, KeyError, IndexError, AttributeError, OverflowError)      # a model may give any JSON for any field
WRONG = "a field of it is not of the right kind"


class _Out(Exception):
    pass


def fit(description: dict | None, name: str, steps: list, text: str = "", again: int = 3) -> tuple:
    """(description, fixed, left_out). `description` is the world the steps edit, or None for a new one. ValueError when no world can be made of them: no site, or nothing that stands."""
    if not isinstance(steps, list) or not steps:
        raise ValueError("steps is a list of building steps")
    fixed, left = [], []
    before = B.named(copy.deepcopy(description["steps"])) if description else []
    todo, old = list(before), {s.get("name", "site"): s for s in before}
    for n, s in enumerate(steps, 1):
        if not isinstance(s, dict) or s.get("do") not in B.EDITS:
            todo = B.named([*todo, copy.deepcopy(s)])
            continue
        i = next((i for i, q in enumerate(todo) if isinstance(q, dict) and q.get("name", "site") == s.get("name")), None)
        if i is None or (s["do"] == "remove" and i == 0):
            left.append(f"step {n} ({s['do']}): " + ("the site cannot be removed" if i == 0 else f"nothing here is called {s.get('name')!r}; there are {', '.join(str(q.get('name', 'site')) for q in todo[:40] if isinstance(q, dict))}"))
        elif s["do"] == "remove":
            todo.pop(i)
        elif not isinstance(s.get("set"), dict) or not s["set"] or {"do", "name"} & set(s["set"]):
            left.append(f"step {n} (change): set is the fields to change, but not do or name")
        else:
            todo[i] = {**todo[i], **copy.deepcopy(s["set"])}
            for a, b in (("at", ("in", "against", "along", "beside", "side")), ("against", ("at", "beside", "side")), ("beside", ("at", "in", "against", "along"))):
                if a in s["set"]:           # a new place takes the place of the old one
                    todo[i] = {k: v for k, v in todo[i].items() if k not in b or k in s["set"]}
    if not isinstance(todo[0], dict) or todo[0].get("do") != "site":
        raise ValueError("the first step of a new world is the site: its size, and where the robot starts")
    if description and todo == before:
        raise ValueError("nothing would change: " + ("; ".join(left[:3]) or "the steps are what stands already"))
    title = name if isinstance(name, str) and name.strip() else (description or {}).get("name") or text[:60].strip() or "World"
    w, out, stood = B._World(), [], len(before)
    for n, s in enumerate(todo, 1):
        what = f"{s.get('name') or s.get('do')}" if isinstance(s, dict) else f"step {n}"
        said: list = []
        try:
            made = _one(w, s, n, said)
        except _Out as exc:
            was = old.get(what)
            if n == 1:
                raise ValueError(str(exc)) from None
            if was is not None and was != s:            # a change that cannot be leaves what was there
                try:
                    made, said = _one(w, was, n, said), []
                    left.append(f"{what} stays as it was: {exc}")
                except _Out:
                    left.append(f"{what}: {exc}")
                    continue
            else:
                left.append(f"{what}: {exc}")
                continue
        out += made
        fixed += [f"{what}: {q}" for q in said]
    if len(out) < 2 and len(todo) > 1 and not stood:
        raise ValueError("nothing of it can stand: " + "; ".join(left[:3]))
    if description and out == before:
        raise ValueError("nothing of it can be made: " + "; ".join(left[:3]))
    done = {**({k: v for k, v in description.items() if k not in ("name", "steps")} if description else {"world": B.VERSION}), "name": title, "steps": out}
    start = _start(w) if again else None
    if start:           # what is scattered keeps clear of the start, so all of it is made once more round the new one
        x, y = w.start[:2]
        site = {**out[0], "start": [*start, round(math.degrees(w.start[2])) % 360]}
        done, more, gone = fit(None, title, [site, *out[1:]], text, again - 1)
        done = {**{k: v for k, v in (description or {}).items() if k not in ("name", "steps")}, **done}
        return done, [*fixed, f"the robot starts at ({start[0]:g}, {start[1]:g}), not ({x:g}, {y:g}): something stands there", *more], [*left, *gone]
    B.build(done)                       # the strict builder has the last word
    return done, fixed, left


def _start(w) -> list | None:
    """The nearest free place for the robot to start, or None when it stands free already or there is none."""
    solids = [q for q in [*w.boxes, *w.solids_of_objects()] if q["z0"] < 1.0]
    b, (x, y) = w.bounds, w.start[:2]

    def free(px, py):
        me = {"cx": px, "cy": py, "z0": 0.0, "z1": 1.0, "hx": START_FREE_M, "hy": START_FREE_M, "yaw": 0.0}
        return b[0] + START_M < px < b[1] - START_M and b[2] + START_M < py < b[3] - START_M and not any(B.overlap(me, q) for q in solids)

    if free(x, y):
        return None
    k = int(START_FAR_M / STEP_M)
    for _, i, j in sorted((i * i + j * j, i, j) for i in range(-k, k + 1) for j in range(-k, k + 1)):
        if free(x + i * STEP_M, y + j * STEP_M):
            return [round(x + i * STEP_M, 3), round(y + j * STEP_M, 3)]
    return None


def _try(w, s) -> str | None:
    """The step made in the world, or why not, and then the world is as it was."""
    lists = ("boxes", "objects", "markings", "rooms", "doors")
    kept, names, placed, ground = {k: len(getattr(w, k)) for k in lists}, set(w.names), dict(w.placed), w.terrain
    try:
        B.step(w, s)
        return None
    except (B._No, *ODD) as exc:
        for k in lists:
            del getattr(w, k)[kept[k]:]
        w.names, w.placed, w.terrain = names, placed, ground
        return str(exc) if isinstance(exc, B._No) else WRONG


def _one(w, s, n: int, said: list) -> list:
    """The steps this one became (most often itself), made in the world."""
    try:
        return _made(w, s, n, said)
    except ODD:
        raise _Out(WRONG) from None


def _made(w, s, n: int, said: list) -> list:
    if not isinstance(s, dict) or s.get("do") not in B.STEPS:
        raise _Out(f"there is no such step; there are {', '.join(B.STEPS)}")
    if (s["do"] == "site") != (n == 1):
        raise _Out("a world has one site, and it is the first step")
    if _try(w, s) is None:
        return [s]
    s = _tidy(w, dict(s), said)
    many = [s]
    if s["do"] == "paint" and isinstance(s.get("line"), list) and len(s["line"]) > 4 and len(s["line"]) % 2 == 0:
        p = [s["line"][i:i + 2] for i in range(0, len(s["line"]), 2)]
        many = [{**s, "name": s["name"] if not i else f"{s['name']} part {i + 1}", "line": [*a, *b]} for i, (a, b) in enumerate(zip(p, p[1:]))]
        said.append(f"a line through {len(p)} points is {len(many)} lines")
    out = []
    for q in many:
        why = _try(w, q)
        if why is not None:
            q = {"put": _put, "grid": _grid, "scatter": _scatter, "room": _room, "site": _site}.get(q["do"], _no)(w, q, why, said)
        out.append(q)
    return out


def _no(w, s, why, said):
    raise _Out(why)


def _tidy(w, s: dict, said: list) -> dict:
    """What can be put right by reading the step alone."""
    need, may = B.STEPS[s["do"]]
    for k in sorted(set(s) - {"do"} - need - may):
        said.append(f"{k} is not a field of {s['do']}, left out")
        s.pop(k)
    if s["do"] != "site":
        name, i = re.sub(r"[/\n]", "-", str(s.get("name") or s["do"])).strip()[:50] or s["do"], 2
        name = f"the {name}" if name == "floor" or name.startswith("floor_") else name
        base = name
        while name in w.names:
            name, i = f"{base} {i}", i + 1
        s["name"] = name
    for k in ("colour", "colours"):
        if k in s:
            some = [_colour(c) for c in (s[k] if k == "colours" and isinstance(s[k], list) else [s[k]])]
            if some != (s[k] if k == "colours" else [s[k]]):
                said.append(f"the colour {s[k]!r} is not in the catalogue, taken as {', '.join(map(str, some))}")
            s[k] = some if k == "colours" else some[0]
    if "known" in s and not isinstance(s["known"], bool):
        s.pop("known")
    if isinstance(s.get("line"), list) and s["line"] and all(isinstance(p, (list, tuple)) for p in s["line"]):
        s["line"] = [v for p in s["line"] for v in p]
    for k in ("rect", "in"):
        r = s.get(k)
        if isinstance(r, list) and len(r) == 4 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in r) and not (r[0] < r[1] and r[2] < r[3]) and r[0] < r[2] and r[1] < r[3]:
            s[k] = [r[0], r[2], r[1], r[3]]
            said.append(f"{k} {r} was read as two corners: [left, right, bottom, top] is {s[k]}")
    if s["do"] == "scatter" and isinstance(s.get("in"), str):
        q = next((r for r in w.rooms if r["name"] == s["in"]), None)
        if q:
            s["in"] = [q["x0"] + 0.2, q["x1"] - 0.2, q["y0"] + 0.2, q["y1"] - 0.2]
    if s["do"] == "scatter" and "seed" not in s:
        s["seed"] = 1
    return s


def _colour(c):
    if isinstance(c, list) and len(c) == 3 and all(isinstance(q, (int, float)) and not isinstance(q, bool) and 0 <= q <= 1 for q in c):
        return c
    words = re.findall(r"[a-z]+", str(c).lower())
    known = {"gray": "grey", "brown": "walnut", "beige": "cream", "silver": "steel", "wooden": "wood", "oak": "wood", "navy": "blue", "gold": "yellow", "turquoise": "teal", "concrete": "stone", "marble": "tile"}
    return next((q for q in (known.get(v, v) for v in reversed(words)) if q in COLOURS), "white")


def _site(w, s, why, said):
    if s.get("ground") not in (None, *B.GROUNDS):
        said.append(f"there is no ground {s['ground']!r}, taken as floor")
        s = {**s, "ground": "floor"}
    try:
        x, y, turn = B._nums(s["start"], 3, "start")
        s = {**s, "start": [x, y, round(turn / 90) * 90 % 360]}
        said.append("the robot starts at a quarter turn")
    except (B._No, KeyError):
        pass
    why = _try(w, s)
    if why and "start" in s:
        s = {k: v for k, v in s.items() if k != "start"}
        said.append("the robot starts in the middle: where it was to start is not in the world")
        why = _try(w, s)
    if why:
        raise _Out(why)
    return s


def _room(w, s, why, said):
    s = copy.deepcopy(s)
    try:
        x0, x1, y0, y1 = B._rect(s.get("rect"), "rect")
    except B._No as exc:
        raise _Out(str(exc)) from None
    b = w.bounds
    rect = [max(x0, b[0]), min(x1, b[1]), max(y0, b[2]), min(y1, b[3])]
    if rect != [x0, x1, y0, y1]:
        if rect[0] >= rect[1] or rect[2] >= rect[3]:
            raise _Out(why)
        s["rect"] = rect
        said.append("made smaller, to stay in the world")
    s["open"] = [q for q in s["open"] if q in B.SIDES] if isinstance(s.get("open"), list) else []
    doors = s.get("doors") if isinstance(s.get("doors"), dict) else {}
    keep = {}
    for side, some in doors.items():
        if side not in B.SIDES or side in s["open"]:
            said.append(f"a doorway in the {side} side left out: that side is open" if side in s["open"] else f"{side!r} is no side of a room")
            continue
        long = rect[1] - rect[0] if side in ("south", "north") else rect[3] - rect[2]
        keep[side] = []
        for d in some if isinstance(some, list) else []:
            try:
                at, wide = B._nums(d, 2, "a doorway", 0)
            except B._No:
                said.append(f"a doorway in the {side} side left out: {d!r} is not [along, width]")
                continue
            at2 = min(max(at, wide / 2), long - wide / 2)
            if wide < 0.2 or wide > long or any(abs(at2 - p) < (wide + q) / 2 for p, q in keep[side]):
                said.append(f"a doorway in the {side} side left out: it does not fit")
                continue
            if at2 != at:
                said.append(f"a doorway in the {side} side moved to {at2:g} m, to fit in the wall")
            keep[side].append([at2, wide])
    s["doors"] = keep
    s = {k: v for k, v in s.items() if k not in ("doors", "open") or v}
    why = _try(w, s)
    if why:
        raise _Out(why)
    return s


def _put(w, s, why, said):
    if s.get("thing") not in THINGS:
        raise _Out(why)
    s, room = dict(s), next((r for r in w.rooms if r["name"] == s.get("in")), None)
    if "at" in s and {"in", "against", "along", "beside", "side"} & set(s):       # where it stands was said twice: the numbers are the exact one
        s = {k: v for k, v in s.items() if k not in ("in", "against", "along", "beside", "side")}
    elif "beside" in s:
        s = {k: v for k, v in s.items() if k not in ("in", "against", "along")}
        s.setdefault("side", "south")
        if s["beside"] not in w.placed:
            near = [n for n, p in w.placed.items() if n.startswith(str(s["beside"])) or p[0] == s["beside"]]
            if not near:
                raise _Out(f"there is no thing {s['beside']!r} to stand beside; there are {', '.join(list(w.placed)[:20]) or 'none'}")
            said.append(f"there is no {s['beside']!r}, put beside {near[-1]}")
            s["beside"] = near[-1]
    elif "in" in s and "against" not in s:
        if room is None:
            raise _Out(why)
        s = {**{k: v for k, v in s.items() if k not in ("in", "along")}, "at": [round((room["x0"] + room["x1"]) / 2, 3), round((room["y0"] + room["y1"]) / 2, 3)]}
    if ("against" in s or "beside" in s) and isinstance(s.get("turn"), (int, float)) and s["turn"] % 90:
        s.pop("turn")
    again = _try(w, s)
    if again is None:
        return s
    try:
        x, y, turn = (*B._nums(s["at"], 2, "at"), 0.0) if "at" in s else B._against(w, s) if "against" in s else B._beside(w, s) if "beside" in s else B._nums(None, 3, "where it stands")
        turn = B._num(s.get("turn", turn), "turn")
        if s.get("known") is False:
            w.parts("x", s["thing"], x, y, 0.0)
    except B._No as exc:
        raise _Out(str(exc)) from None
    if "stand" not in again:
        raise _Out(again)
    spot = _free(w, s, x, y, turn, room or next((r for r in w.rooms if r["x0"] < x < r["x1"] and r["y0"] < y < r["y1"]), None))
    if spot is None:
        raise _Out(f"no free place within {NEAR_M:g} m: {again}")
    q = {**{k: v for k, v in s.items() if k not in ("in", "against", "along", "beside", "side", "turn")}, "at": [spot[0], spot[1]], "turn": spot[2]}
    why = _try(w, q)
    if why:
        raise _Out(why)
    said.append(f"moved {math.dist((x, y), spot[:2]):.2f} m to ({spot[0]:g}, {spot[1]:g}): {again}")
    return q


def _free(w, s, x, y, turn, room):
    """The nearest place it can stand: along the same wall first, then the room's other walls, then round about."""
    b, thing = w.bounds, s["thing"]
    x, y = min(max(x, b[0]), b[1]), min(max(y, b[2]), b[3])
    solids = [q for q in [*w.boxes, *w.solids_of_objects()] if math.dist((q["cx"], q["cy"]), (x, y)) < NEAR_M + 12 + math.hypot(q["hx"], q["hy"])]
    size = max(math.hypot(abs(p[0]) + p[2] / 2, abs(p[1]) + p[3] / 2) for p in THINGS[thing]["parts"])

    def ok(px, py, t):
        if math.dist((px, py), w.start[:2]) < START_M + size or any(math.dist((px, py), d["at"]) < DOOR_M + size * 0.7 for d in w.doors):
            return False
        parts = w.parts("x", thing, px, py, math.radians(t))
        try:
            for p in parts:
                w.inside(p, B.TOUCH)
        except B._No:
            return False
        return not any(B.overlap(p, q, B.TOUCH) for p in parts for q in solids)

    if "against" in s and room is not None:
        for side in [s["against"], *(q for q in B.SIDES if q != s["against"])]:
            spots = []
            for i in range(int(max(room["x1"] - room["x0"], room["y1"] - room["y0"]) / STEP_M) + 1):
                try:
                    spots.append(B._against(w, {"thing": thing, "in": room["name"], "against": side, "along": i * STEP_M}))
                except B._No:
                    break
            for px, py, t in sorted(spots, key=lambda q: math.dist(q[:2], (x, y))):
                if math.dist((px, py), (x, y)) > NEAR_M:
                    break
                if ok(px, py, t):
                    return round(px, 3), round(py, 3), t
    k = int(NEAR_M / STEP_M)
    for d, i, j in sorted((i * i + j * j, i, j) for i in range(-k, k + 1) for j in range(-k, k + 1) if i * i + j * j <= k * k):
        px, py = round(x + i * STEP_M, 3), round(y + j * STEP_M, 3)
        if (room is None or (room["x0"] < px < room["x1"] and room["y0"] < py < room["y1"])) and ok(px, py, turn):
            return px, py, turn
    return None


def _grid(w, s, why, said):
    """Rows with the places left free where one cannot stand; first set apart, when they were closer than they are wide."""
    if s.get("thing") not in THINGS or "stand" not in why:
        raise _Out(why)
    s = copy.deepcopy(s)
    try:
        far = B._reach(s["thing"], round(B._num(s.get("turn", 0), "turn") / 90) * 90)
        step, (nx, ny) = B._nums(s["step"], 2, "step"), s["count"]
    except B._No as exc:
        raise _Out(str(exc)) from None
    wide = [far["west"] + far["east"], far["south"] + far["north"]]
    for i, n in enumerate((nx, ny)):
        if n > 1 and abs(step[i]) < wide[i]:
            step[i] = math.copysign(round(wide[i] + 0.02, 3), step[i] or 1)
    if step != list(s["step"]):
        said.append(f"set {abs(step[0]):g} by {abs(step[1]):g} m apart: a {s['thing']} is {wide[0]:.2f} by {wide[1]:.2f} m")
        s["step"] = step
    out: set = set(s.get("without", []))
    while len(out) < nx * ny:
        why = _try(w, {**s, **({"without": sorted(out)} if out else {})})
        if why is None:
            break
        bad = _which(w, s, out)
        if not bad:
            raise _Out(why)
        out |= bad
    if len(out) >= nx * ny:
        raise _Out(why)
    if out:
        s["without"] = sorted(out)
        said.append(f"{len(out)} of the {nx * ny} left out: no room where they would stand")
    return s


def _which(w, s, out) -> set:
    """The numbers of the grid that cannot stand, seen one by one."""
    nx, ny = s["count"]
    bad = set()
    for n in range(1, nx * ny + 1):
        if n not in out:
            i, j = divmod(n - 1, ny)
            one = {"do": "put", "name": "one of a grid", "thing": s["thing"], "at": [s["from"][0] + i * s["step"][0], s["from"][1] + j * s["step"][1]], "turn": s.get("turn", 0), **({"known": s["known"]} if "known" in s else {})}
            lists = {k: len(getattr(w, k)) for k in ("boxes", "objects")}
            if _try(w, one) is not None:
                bad.add(n)
                continue
            for k, v in lists.items():
                del getattr(w, k)[v:]
            w.names.discard(one["name"])
            w.placed.pop(one["name"], None)
    return bad


def _scatter(w, s, why, said):
    room = re.search(r"room for only (\d+)", why)
    if not room or not int(room[1]):
        some = [t for t in s["things"] if t in THINGS] if isinstance(s.get("things"), list) else []
        if some and some != s["things"]:
            said.append(f"not in the catalogue: {', '.join(str(t) for t in s['things'] if t not in THINGS)}")
            s = {**s, "things": some}
            why = _try(w, s)
            if why is None:
                return s
            return _scatter(w, s, why, said)
        raise _Out(why)
    while why:                      # fewer are tried fewer times, so fewer still may find a place
        room = re.search(r"room for only (\d+)", why)
        if not room or not int(room[1]):
            raise _Out(why)
        s = {**s, "count": int(room[1])}
        why = _try(w, s)
    said.append(f"{s['count']} of them: there is no room for more")
    return s
