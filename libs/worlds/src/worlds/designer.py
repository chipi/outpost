"""A world from words (RFC-0063 sections 2 and 5): the harness's second user. A planner answers with building steps; the builder takes all of them or refuses the first that cannot be, the
program measures what stands there, and both go back to the planner, which goes on, asks, or reports.

The planner never has the last word on what was built. What a finished task says ends with the program's own measure, and a report with a number that is not in the world is replaced by it."""

import json
import math
import re

from harness.errors import PlanError
from harness.loop import Loop
from harness.model import Model, json_in, load as _load

from . import build, check, fit
from .catalogue import COLOURS, THINGS

EXAMPLE = json.dumps({"why": "two rooms with one wall between them, furnished along the walls", "next": {"tool": "build", "say": "a workshop and a store room", "inputs": {"name": "Workshop", "steps": [
    {"do": "site", "size": [9, 5], "start": [2, 1, 90]},
    {"do": "room", "name": "Outside walls", "rect": [0, 9, 0, 5], "doors": {"south": [[2, 1.0]]}, "colour": "cream"},
    {"do": "wall", "name": "store wall", "from": [6, 0], "to": [6, 5], "doors": [[2.5, 0.9]], "colour": "cream"},
    {"do": "room", "name": "Workshop", "rect": [0, 6, 0, 5], "open": ["south", "north", "west", "east"]},
    {"do": "room", "name": "Store room", "rect": [6, 9, 0, 5], "open": ["south", "north", "west", "east"]},
    {"do": "paint", "colour": "stone", "in": "Workshop"},
    {"do": "paint", "colour": "grey", "in": "Store room"},
    {"do": "paint", "colour": "brick", "rect": [2.2, 4.2, 1.6, 3.4]},
    {"do": "put", "name": "left bench", "thing": "desk", "in": "Workshop", "against": "north", "along": 1.2},
    {"do": "put", "name": "right bench", "thing": "desk", "in": "Workshop", "against": "north", "along": 3.2, "colour": "walnut"},
    {"do": "put", "thing": "chair", "beside": "left bench", "side": "south"},
    {"do": "put", "thing": "chair", "beside": "right bench", "side": "south", "colour": "red"},
    {"do": "put", "thing": "floor lamp", "in": "Workshop", "against": "north", "along": 4.6},
    {"do": "put", "thing": "whiteboard", "in": "Workshop", "against": "west", "along": 2.6},
    {"do": "put", "thing": "bin", "in": "Workshop", "against": "north", "along": 5.6},
    {"do": "put", "thing": "shelf", "in": "Store room", "against": "east", "along": 1.2},
    {"do": "put", "thing": "shelf", "in": "Store room", "against": "east", "along": 2.3, "colour": "steel"},
    {"do": "put", "thing": "pallet", "in": "Store room", "against": "north", "along": 2.2},
    {"do": "scatter", "things": ["box", "shoe"], "count": 4, "in": [1, 5, 1.5, 3.2], "seed": 1}]}}})

DETAIL = {"plain": "Only what was asked for, and nothing else.",
          "furnished": "As such a place usually is: every room or area has the things people would expect in it, each where it is used.",
          "rich": "As a real place somebody uses: every room or area has the things people would expect in it, and what gives it character: floors and rugs in their own colours, lamps, plants, a second chair, "
                  "different colours for things that would differ."}

BRIEF = """You are the designer of a world for a robot simulator. A person says in a few words what they want. Before anything is built you decide what the place is like, so that it looks like a real one and not like boxes in a hall.
Answer with one JSON object and nothing else:
{"style": "one sentence: what kind of place, its mood and its two or three main colours", "size": [wide, deep],
 "places": [{"name": "...", "size": [wide, deep], "things": {THING: how many, ...}, "look": "one short sentence: the floor's colour, what stands where, what is special"}, ...]}
- places are the rooms, or the areas of a place without rooms. Sizes are metres, as such places really are; together they fit in "size".
- THING is a name from "catalogue": nothing else can be built. Its three numbers are how wide, deep and high it is. Colours are the catalogue's too.
- What the person said comes first, with their own numbers and words. If they want something empty or bare, it stays so.
- "detail" says how much to add to it.
- Toys, books, balls, shoes, boxes, cubes, cats and shut doors are things the robot meets without having them on its map: plan them only when the person asked for them, or for a mess.
- A "cube" is a small block of one colour, made for a robot to look for: boxes, blocks or markers that somebody is to find by their colour are cubes. Say in "look" which colour lies in which place.
- The things of a place take up at most a third of its floor, and a way of at least 0.8 m stays free from every door to every other."""

SYSTEM = """You design worlds for a robot simulator from what a person asks for. You never write files or code: you give building steps, a program builds them and tells you what stands there.
Answer with one JSON object and nothing else:
{"why": "one short sentence", "next": NEXT}
NEXT is exactly one of:
  {"tool": "build", "inputs": {"name": "...", "steps": [STEP, ...]}, "say": "what you build, in a few plain words"}   "name" is the world's name: needed for a new world, left out for one that is there
  {"ask": "one short question", "options": ["...", "..."]}     only when you cannot go on without the answer, such as a drawing with no sizes
  {"report": "done" | "impossible" | "failed", "answer": "what you made, in plain words"}
Lengths are metres, turns are degrees anticlockwise. x grows to the east, y to the north. A rect is [x from, x to, y from, y to].
STEP is one of (a field with ? may be left out):
  {"do": "site", "size": [wide, deep], "ground"?: GROUND, "start"?: [x, y, turn]}      always the first step of a new world, once. The world runs from (0, 0) to its size. start is where the robot stands: free floor, turn 0, 90, 180 or 270
  {"do": "room", "name": "...", "rect": RECT, "doors"?: {"south": [[along, wide], ...], ...}, "open"?: ["south", ...], "high"?: h, "colour"?: COLOUR}     four walls. A side is south, north, west or east; "open" sides have no wall
  {"do": "wall", "from": [x, y], "to": [x, y], "doors"?: [[along, wide], ...], "high"?: h, "colour"?: COLOUR}
      "along" is from the wall's start to the MIDDLE of the doorway. A room's south and north walls start in the west, its west and east walls in the south
  {"do": "put", "thing": THING, WHERE, "turn"?: t, "colour"?: COLOUR, "known"?: true | false}      WHERE is exactly one of:
      "in": "room's name", "against": SIDE, "along"?: metres     its back to that wall. "along" is from the wall's west or south end to the thing's middle; left out, it stands halfway. The position is worked out for you: use this for all furniture that belongs at a wall
      "beside": "name of a thing", "side": SIDE     next to a thing that stands already, facing it: chairs at a table or a desk
      "at": [x, y]     its middle. At turn 0 its width lies along x and its back is to the north. For what stands free
  {"do": "grid", "thing": THING, "from": [x, y], "step": [dx, dy], "count": [across, up], "turn"?: t, "colour"?: COLOUR}
  {"do": "scatter", "things": [THING, ...], "count": n, "in": RECT, "seed": n, "apart"?: metres}
  {"do": "paint", "colour": COLOUR, "rect": RECT} or, instead of "rect", "in": "room's name" for its whole floor, "circle": [x, y, radius] ("full": true fills it: a pond, a round rug) or "line": [x, y, x, y, ...] with "wide": metres (a path is 1 to 2 m wide)     flat on the floor, never in the way: floors, rugs, paths, water, markings
  {"do": "maze", "cells": [across, up], "cell": metres, "seed": n}
  {"do": "ring", "centre": [x, y], "radius": [rx, ry], "rows": n, "blocks": n, "gangway_every"?: n, "colours"?: [COLOUR, ...]}     rising terraces round a pitch
  {"do": "stairs", "from": [x, y], "count": n, "turn"?: t}   {"do": "slab", "rect": RECT, "top": h}   {"do": "hills", "high": h, "wide": w, "seed": n}
  {"do": "change", "name": "...", "set": {"field": value}}   {"do": "remove", "name": "..."}      edit a step that is there, by its name
Rules:
- Two rooms that share a wall: draw the outside as one room, the inner walls as walls with doorways, and name each inner room with a "room" whose four sides are all open.
- Nothing may stand inside a wall or another thing. Keep doorways free, and leave the robot room to pass: "robot" says how wide a doorway it needs at least.
- "known": false is for what the robot should meet without having it on its map. Toys, books, balls, shoes, boxes, cubes, cats and a shut door are that already.
- A "cube" is a small block for a robot to look for by its colour: boxes, blocks or markers to be found are cubes. Give each its own "put" with "at", a "colour" and a name such as "red cube", on open floor where the robot can drive up to it: 0.5 m or more from walls and furniture, and out of doorways.
- After a build, "world" is what stands. "result" says what was put right for you ("fixed": moved to a free place, for one) and what was left out and why ("left_out"). Add what was left out again only in another way, and send only the new steps, not all of them.
- "look_at" in "result" is what looks wrong in it, such as a sofa in a doorway or a large empty floor: put it right, unless the person wants it so.
- "result" also says what the program measured. If the robot reaches too little of the floor and nobody asked for that, repair it.
- Change only what was asked. What the person did not mention stays.
- What cannot be made of these steps, or is too large (400 m a side at most), is impossible: say so, and offer something near it.
- What the person left open (a size, a colour, where a thing stands) you choose yourself, as such places usually are. Do not ask about it, and never ask again what is in "questions".
- Many things alike are one step: "grid" for rows, "scatter" for things lying about. Never write one step for each of more than ten.
- "plan", when it is there, is the design: build all of it, in its style and colours. "missing" is what of it does not stand yet. Leave something out only when there is no room for it.
- Things stay off paths, off water and away from the robot's start. Paint floors before rugs. Name what other things stand beside.
- "done" in "steps" is what you have already done for this request, and it stands in "world". Do not do it again or turn it back: when the request's change is among it, report.
- Report when the world is what was asked for and the plan stands. It need not be perfect: after two repairs, report what stands.
An example. For "a small workshop with a store room" the first answer is:
""" + EXAMPLE + """
and, when "steps" shows that it was built:
{"why": "it stands as asked", "next": {"report": "done", "answer": "A workshop with a store room beside it."}}"""


def _things() -> dict:
    out = {}
    for name, t in THINGS.items():
        side = lambda i, j, parts=t["parts"]: round(max(p[i] + p[j] / 2 for p in parts) - min(p[i] - p[j] / 2 for p in parts), 2)
        out[name] = [side(0, 2), side(1, 3), round(max(p[4] + p[5] for p in t["parts"]), 2)]
    return out


CATALOGUE = {"things": _things(), "colours": sorted(COLOURS), "grounds": sorted(build.GROUNDS)}


def measure(description: dict, robot: dict | None) -> dict:
    """What stands there, by the program: `{name, size_m, rooms, things, loose, doors, ...the check's}`. `things` counts what was put or set out in a grid, `loose` what the robot has not on its map."""
    scene = build.build(description)
    things: dict = {}
    for s in description["steps"]:
        if s["do"] in ("put", "grid"):
            things[s["thing"]] = things.get(s["thing"], 0) + build.count(s)
    out = {"name": scene["name"], "size_m": build.size(description), "rooms": [r["name"] for r in scene["rooms"]], "things": things, "loose": len(scene.get("objects", [])),
           "doors": [d["width"] for d in build.doors(description)]}
    if robot is not None:
        facts = check.check(description, robot)
        out.update({k: facts[k] for k in ("reach", "reach_with_surprises", "notes", "missions")})
    return out


def odd(description: dict, floor: bool = True) -> list:
    """What a person would see at once and the reach does not say: a thing across a doorway, and (`floor`) a large piece of a room with nothing on it. In the description's own numbers."""
    w = build._World()
    for s in build.named(description["steps"]):
        build.step(w, s)
    things = [b for b in w.boxes if b["name"].split("/")[0] in w.placed]
    out = []
    for d in w.doors:
        way = {"cx": d["at"][0], "cy": d["at"][1], "z0": 0.0, "z1": 1.0, "hx": 0.4 * d["width"], "hy": 0.4 * d["width"], "yaw": 0.0}
        hit = next((b for b in things if build.overlap(way, b)), None)
        if hit:
            out.append(f"{hit['name'].split('/')[0]} stands in the doorway at ({d['at'][0]:g}, {d['at'][1]:g})")
    if floor and w.rooms:
        x0, x1, y0, y1 = w.bounds
        nx, ny = int((x1 - x0) / 0.5), int((y1 - y0) / 0.5)
        if nx * ny <= 20000:
            inside = lambda x, y: any(r["x0"] < x < r["x1"] and r["y0"] < y < r["y1"] for r in w.rooms)
            taken = {(int((x - x0) / 0.5), int((y - y0) / 0.5)) for b in w.boxes for x, y in _cells(b)}
            best, side = (0, 0, 0), {}
            for i in range(nx):
                for j in range(ny):
                    if (i, j) not in taken and inside(x0 + (i + 0.5) * 0.5, y0 + (j + 0.5) * 0.5):
                        side[i, j] = 1 + min(side.get((i - 1, j), 0), side.get((i, j - 1), 0), side.get((i - 1, j - 1), 0))
                        best = max(best, (side[i, j], i, j))
            n, i, j = best
            if n >= 8:
                out.append(f"{n / 2:g} by {n / 2:g} m of floor round ({x0 + (i + 1 - n / 2) * 0.5:g}, {y0 + (j + 1 - n / 2) * 0.5:g}) has nothing on it")
    return out


def _cells(b: dict):
    """Points of a box's footprint, close enough together to touch every half metre of it."""
    c, s = math.cos(b["yaw"]), math.sin(b["yaw"])
    nx, ny = (max(1, math.ceil(2 * b[k] / 0.25)) for k in ("hx", "hy"))
    for i in range(nx + 1):
        for j in range(ny + 1):
            u, v = (2 * i / nx - 1) * b["hx"], (2 * j / ny - 1) * b["hy"]
            yield b["cx"] + c * u - s * v, b["cy"] + s * u + c * v


def in_words(m: dict) -> str:
    n = sum(m["things"].values())
    parts = [f"{len(m['rooms'])} room{'s' if len(m['rooms']) != 1 else ''}"] if m["rooms"] else []
    parts += [f"{n} thing{'s' if n != 1 else ''}"] if n else []
    parts += [f"{m['loose']} the robot has not on its map"] if m["loose"] else []
    said = f"{m['name']}: {m['size_m'][0]:g} by {m['size_m'][1]:g} m" + (", " + ", ".join(parts) if parts else "") + "."
    if m.get("reach") is not None:
        said += f" The robot can reach {m['reach']:.0%} of the free floor."
    if m.get("left_out"):
        said += f" {len(m['left_out'])} thing{'s' if len(m['left_out']) != 1 else ''} asked for could not be built."
    return " ".join([said, *(q for q in m.get("notes", []) if "of the free floor" not in q)])


class Designer(Loop):
    """One request about a world: a new one (`description` None), or a change of the one given. When `ready()`, `work()` builds the step; `description` is then the world as it stands."""

    STOPPED, NO_STEP = "the making was stopped", "building steps that fit together"

    def __init__(self, text: str, planner, *, description: dict | None = None, robot: dict | None = None, detail: str | None = None, style: str = "", **loop):
        """`detail`: one of DETAIL, and then a new world is designed before it is built (`plan`); `style`: the person's own words for how it should look. None builds from the words alone."""
        if detail is not None and detail not in DETAIL:
            raise PlanError("bad_inputs", f"detail is {', '.join(DETAIL)}, not {detail!r}")
        self.detail, self.style = detail, style
        self.plan, self.no_plan, self._held = None, None, False      # the design; why there is none; a report was held back once
        self._gave_up = False
        self.unfinished = False         # a new world that stands, though the planner never said it was finished
        self._last = None       # the last build tried: (what was asked, what came of it)
        self.description, self.robot, self.built = description, robot, 0
        super().__init__(text, planner, ["build"], **loop)
        self.first = measure(description, robot) if description is not None else None

    def view(self, now: float) -> dict:
        design = self.detail is not None and self.first is None and self.plan is None and self.no_plan is None
        return {**super().view(now), "world": self.description, "now": self.first if not self.built else None, "design": {"detail": DETAIL[self.detail], "style": self.style} if design else None,
                "plan": self.plan, "missing": self.missing() if self.built and self.built < 3 else {},           # asked for twice; after that there is no room for it
                "robot": {"height_m": self.robot["height_m"], "narrowest_doorway_m": round(2 * self.robot["lethal_m"], 3)} if self.robot else None}

    def to_json(self) -> dict:
        return {**super().to_json(), "detail": self.detail, "style": self.style, "plan": self.plan, "no_plan": self.no_plan, "missing": self.missing() if self.built else {}, "unfinished": self.unfinished}

    def missing(self) -> dict:
        """What the plan has and the world has not: {thing: how many}."""
        if self.plan is None or self.description is None:
            return {}
        want, there = {}, {}
        for p in self.plan["places"]:
            for t, n in p["things"].items():
                want[t] = want.get(t, 0) + n
        for s in build.named(self.description["steps"]):
            if s["do"] in ("put", "grid"):
                there[s["thing"]] = there.get(s["thing"], 0) + build.count(s)
            elif s["do"] == "scatter":
                for t in s["things"]:
                    there[t] = there.get(t, 0) + s["count"]           # which of them fell is the seed's: any of them may be all of it
        return {t: n - there.get(t, 0) for t, n in want.items() if n > there.get(t, 0)}

    def _end(self, state: str, answer: str, now: float) -> None:
        """A new world that stands is not thrown away because the tries ran out: it is given as far as it got, and says so. A change that was not finished leaves the world as it was."""
        if state == "failed" and self.first is None and self.built and not self._gave_up:
            short = ", ".join(f"{n} x {t}" for t, n in self.missing().items())
            self.unfinished, state = True, "done"
            answer = f"This is as far as I got{f'; not in it: {short}' if short else ''}. {self.say_all([s for s in self.steps if 'result' in s])}"
        super()._end(state, answer, now)

    def _seen(self) -> list:
        """The blocked doorways of the last build. An empty floor is only told: a person may want one."""
        return [q for q in next((s["result"]["world"].get("look_at", []) for s in reversed(self.steps) if "world" in (s.get("result") or {})), []) if "doorway" in q]

    def take(self, out, now: float) -> None:
        if self.wants and isinstance(out, dict) and "plan_of" in out:
            self.thoughts += 1
            self.plan, self.no_plan = out["plan_of"], out.get("why_not")
            return                                                  # it still wants: the next thought builds it
        said = out.get("next") if isinstance(out, dict) else None
        self._gave_up = isinstance(said, dict) and said.get("report") in ("failed", "impossible", "not_found")
        if isinstance(said, dict) and said.get("report") == "done" and self.wants and not self._held and (self.missing() or self._seen()) and self.thoughts + 2 <= self.budget["thoughts"]:
            self._held = True
            short = ", ".join(f"{n} x {t}" for t, n in self.missing().items())
            out = {"broken": " ".join([*([f"not all of the plan stands yet: {short}. Add what there is room for."] if short else []), *([f"Look at this: {'; '.join(self._seen())}. Move or add what that needs."] if self._seen() else []), "Then report"])}
        elif isinstance(said, dict) and said.get("report") == "done" and self.wants and not self._held and self.first is not None and not self.built:
            self._held = True
            out = {"broken": "nothing was changed. If the world is not yet as asked, build the change: the names of its steps are in \"world\", and scattered things are changed by their count. If it is, say so again"}
        super().take(out, now)

    def _made(self, inputs: dict) -> dict:
        if not isinstance(inputs, dict) or not isinstance(inputs.get("steps"), list) or not inputs["steps"]:
            raise PlanError("bad_inputs", "build takes {name?, steps}: steps is a list of building steps, and a new world has a name")
        key = (json.dumps(inputs, sort_keys=True), json.dumps(self.description, sort_keys=True))
        if self._last is None or self._last[0] != key:
            whole = self.first is None and isinstance(inputs["steps"][0], dict) and inputs["steps"][0].get("do") == "site"      # a new world sent again from its start takes the place of the first try
            try:
                made = fit.fit(None if whole else self.description, inputs.get("name") or (self.description or {}).get("name"), inputs["steps"], self.text)
            except ValueError as exc:
                raise PlanError("bad_inputs", str(exc)) from None
            self._last = (key, made)
        return self._last[1]

    def check(self, step: dict) -> None:
        if step["tool"] not in self.tools:
            raise PlanError("bad_tool", f"there is no tool {step['tool']!r}; there is build")
        self._made(step["inputs"])

    def work(self, now: float) -> dict:
        """Build the step that waits; the measure of the world as it stands then."""
        step = self.current()
        self.launched(self.built + 1)
        (self.description, fixed, left), self.built = self._made(step["inputs"]), self.built + 1
        seen = odd(self.description, floor=self.plan is not None)
        got = {**measure(self.description, self.robot), **({"look_at": seen} if seen else {}), **({"fixed": fixed[:20]} if fixed else {}), **({"left_out": left[:20]} if left else {})}
        self.finished({"state": "done", "world": got}, now)
        return got

    def say_all(self, ended: list) -> str:
        last = next((s["result"]["world"] for s in reversed(ended) if "world" in s["result"]), None)
        return in_words(last) if last else "Nothing was built."


class JsonModel(Model):
    JSON_ONLY = True


def load(path):
    """The model a planner.json names, or None when there is no such file."""
    return _load(path, make=JsonModel)


def planner(model):
    """The planner function `Designer` takes, over `model.chat(system, user)`."""

    def think(view: dict) -> dict:
        if view.get("design"):
            said, _ = model.chat(BRIEF, {"request": view["text"], **view["design"], "robot": view["robot"], "catalogue": CATALOGUE})
            try:
                return {"plan_of": plan_in(json_in(said))}
            except ValueError as exc:
                return {"plan_of": None, "why_not": str(exc)}           # it is built from the words alone, and the record says so
        steps = [{"say": s["say"], "result": s["result"], **_did(s, view)} for s in view["steps"] if "result" in s]
        said, _ = model.chat(SYSTEM, {"request": view["text"], "world": view["world"], "measured": view["now"], "robot": view["robot"], "steps": steps, "questions": view.get("questions", []), "left": view["left"],
                                      **({"plan": view["plan"], "missing": view["missing"]} if view.get("plan") else {}),
                                      "catalogue": CATALOGUE})
        try:
            said = json_in(said)
        except ValueError as exc:
            return {"broken": f"the answer is not valid JSON ({exc}): send one whole object, every bracket closed"}
        if isinstance(said, dict) and "next" not in said and len({"tool", "ask", "report"} & set(said)) == 1:
            said = {"why": said.get("why") or "", "next": {k: v for k, v in said.items() if k != "why"}}        # the wrapping was left out; what is meant is not in doubt
        if not isinstance(said, dict) or not isinstance(said.get("next"), dict):
            return {"broken": 'the answer has no "next": send {"why": "...", "next": {...}}'}
        nxt = said["next"]
        return {**said, "next": checked(nxt, view)} if "report" in nxt else said

    return think


def _did(step: dict, view: dict) -> dict:
    """What a step was: all of it when it was refused; when it was a change of the world, what was done, so that it is not done again. A whole new world is in "world" already."""
    inputs = step["inputs"]
    if step["result"]["state"] == "refused":
        return {"asked": inputs}
    some = inputs.get("steps") if isinstance(inputs, dict) else None
    if not isinstance(some, list) or (some and isinstance(some[0], dict) and some[0].get("do") == "site"):
        return {}
    return {"done": some[:12], **({"and": f"{len(some) - 12} more"} if len(some) > 12 else {})}


def plan_in(said) -> dict:
    """The design a model gave, with only what can be built in it. What was left out is named. ValueError when it is none."""
    if not isinstance(said, dict) or not isinstance(said.get("places"), list) or not said["places"]:
        raise ValueError("the design has no places")
    size = lambda v: [round(float(q), 2) for q in v] if isinstance(v, list) and len(v) == 2 and all(isinstance(q, (int, float)) and not isinstance(q, bool) and 0 < q <= 400 for q in v) else None
    places, unknown = [], []
    for p in said["places"][:40]:
        if not isinstance(p, dict):
            continue
        things = p.get("things") if isinstance(p.get("things"), dict) else {}
        unknown += [str(t)[:40] for t in things if t not in THINGS]
        places.append({"name": str(p.get("name") or "")[:60], "size": size(p.get("size")), "look": str(p.get("look") or "")[:300],
                       "things": {t: n for t, n in things.items() if t in THINGS and isinstance(n, int) and not isinstance(n, bool) and 0 < n <= 1000}})
    if not places:
        raise ValueError("the design has no places")
    return {"style": str(said.get("style") or "")[:300], "size": size(said.get("size")), "places": places, **({"left_out": sorted(set(unknown))[:20]} if unknown else {})}


def checked(report: dict, view: dict) -> dict:
    """The report with the program's measure behind it, or the measure in its place when the report says more than stands there."""
    if report.get("report") != "done":
        return report
    built = [s["result"]["world"] for s in view["steps"] if "world" in (s.get("result") or {})]
    if not built and not view.get("now"):
        return {"report": "failed", "answer": "Nothing was built.", "replaced": "it reported a world, and nothing was built"}
    m, answer = built[-1] if built else view["now"], str(report.get("answer") or "").strip()
    there = {f"{v:g}" for v in [*m["size_m"], len(m["rooms"]), sum(m["things"].values()), *m["things"].values(), m["loose"], *m["doors"], len(m["doors"]),
                                *(round(100 * m[k]) for k in ("reach", "reach_with_surprises") if m.get(k) is not None)]}
    asked = set(re.findall(r"\d+(?:\.\d+)?", view["text"]))         # a number the person gave may be said back; whether it was kept to is in the measure beside it
    odd = [n for n in re.findall(r"\d+(?:\.\d+)?", answer) if f"{float(n):g}" not in there and n not in asked]
    if odd or not answer:
        return {**report, "answer": in_words(m), "replaced": f"nothing there measures {odd[0]}" if odd else "it gave no answer"}
    return {**report, "answer": f"{answer} {in_words(m)}"}


class Script:
    """A stand-in for the model that costs nothing: a list of answers, given in turn. It keeps what it was asked."""

    model = "script"

    def __init__(self, answers: list):
        self.answers, self.asked = list(answers), []

    def chat(self, system: str, user: dict) -> tuple:
        self.asked.append(json.loads(json.dumps(user)))
        if not self.answers:
            raise PlanError("planner_failed", "the script has no more answers")
        a = self.answers.pop(0)
        return (a if isinstance(a, str) else json.dumps(a)), {"model": self.model}
