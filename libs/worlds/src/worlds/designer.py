"""A world from words (RFC-0063 sections 2 and 5): the harness's second user. A planner answers with building steps; the builder takes all of them or refuses the first that cannot be, the
program measures what stands there, and both go back to the planner, which goes on, asks, or reports.

The planner never has the last word on what was built. What a finished task says ends with the program's own measure, and a report with a number that is not in the world is replaced by it."""

import json
import re

from harness.errors import PlanError
from harness.loop import Loop
from harness.model import Model, json_in, load as _load

from . import build, check
from .catalogue import COLOURS, THINGS

EXAMPLE = json.dumps({"why": "two rooms with one wall between them", "next": {"tool": "build", "say": "a workshop and a store room", "inputs": {"name": "Workshop", "steps": [
    {"do": "site", "size": [9, 5], "start": [2, 1, 0]},
    {"do": "room", "name": "Outside walls", "rect": [0, 9, 0, 5], "doors": {"south": [[2, 1.0]]}},
    {"do": "wall", "name": "store wall", "from": [6, 0], "to": [6, 5], "doors": [[2.5, 0.9]]},
    {"do": "room", "name": "Workshop", "rect": [0, 6, 0, 5], "open": ["south", "north", "west", "east"]},
    {"do": "room", "name": "Store room", "rect": [6, 9, 0, 5], "open": ["south", "north", "west", "east"]},
    {"do": "grid", "thing": "desk", "from": [1.2, 4.6], "step": [1.8, 0], "count": [2, 1]},
    {"do": "put", "thing": "shelf", "at": [8.8, 4], "turn": -90},
    {"do": "scatter", "things": ["box", "shoe"], "count": 4, "in": [1, 5, 1.5, 3.5], "seed": 1}]}}})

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
  {"do": "room", "name": "...", "rect": RECT, "doors"?: {"south": [[along, wide], ...], ...}, "open"?: ["south", ...], "high"?: h}     four walls. A side is south, north, west or east; "open" sides have no wall
  {"do": "wall", "from": [x, y], "to": [x, y], "doors"?: [[along, wide], ...], "high"?: h}
      "along" is from the wall's start to the MIDDLE of the doorway. A room's south and north walls start in the west, its west and east walls in the south
  {"do": "put", "thing": THING, "at": [x, y], "turn"?: t, "known"?: true | false}      "at" is its middle. At turn 0 its width lies along x and its back is to the north
  {"do": "grid", "thing": THING, "from": [x, y], "step": [dx, dy], "count": [across, up], "turn"?: t}
  {"do": "scatter", "things": [THING, ...], "count": n, "in": RECT, "seed": n, "apart"?: metres}
  {"do": "paint", "colour": COLOUR, "rect": RECT} or "circle": [x, y, radius] or "line": [x, y, x, y] instead of "rect"     flat on the floor, never in the way
  {"do": "maze", "cells": [across, up], "cell": metres, "seed": n}
  {"do": "ring", "centre": [x, y], "radius": [rx, ry], "rows": n, "blocks": n, "gangway_every"?: n}     rising terraces round a pitch
  {"do": "stairs", "from": [x, y], "count": n, "turn"?: t}   {"do": "slab", "rect": RECT, "top": h}   {"do": "hills", "high": h, "wide": w, "seed": n}
  {"do": "change", "name": "...", "set": {"field": value}}   {"do": "remove", "name": "..."}      edit a step that is there, by its name
Rules:
- Two rooms that share a wall: draw the outside as one room, the inner walls as walls with doorways, and name each inner room with a "room" whose four sides are all open.
- Nothing may stand inside a wall or another thing. Keep doorways free, and leave the robot room to pass: "robot" says how wide a doorway it needs at least.
- "known": false is for what the robot should meet without having it on its map. Toys, books, balls, shoes, boxes, cats and a shut door are that already.
- All the steps of one build are taken, or none. When one is refused, its number and the reason are in "steps": send them all again, corrected.
- After a build, "result" says what the program measured. If the robot reaches too little of the floor and nobody asked for that, repair it.
- Change only what was asked. What the person did not mention stays.
- What cannot be made of these steps, or is too large (400 m a side at most), is impossible: say so, and offer something near it.
- What the person left open (a size, a colour, where a thing stands) you choose yourself, as such places usually are. Do not ask about it, and never ask again what is in "questions".
- Many things alike are one step: "grid" for rows, "scatter" for things lying about. Never write one step for each of more than ten.
- Report as soon as the world is what was asked for.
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
            things[s["thing"]] = things.get(s["thing"], 0) + (s["count"][0] * s["count"][1] if s["do"] == "grid" else 1)
    out = {"name": scene["name"], "size_m": build.size(description), "rooms": [r["name"] for r in scene["rooms"]], "things": things, "loose": len(scene.get("objects", [])),
           "doors": [d["width"] for d in build.doors(description)]}
    if robot is not None:
        facts = check.check(description, robot)
        out.update({k: facts[k] for k in ("reach", "reach_with_surprises", "notes", "missions")})
    return out


def in_words(m: dict) -> str:
    n = sum(m["things"].values())
    parts = [f"{len(m['rooms'])} room{'s' if len(m['rooms']) != 1 else ''}"] if m["rooms"] else []
    parts += [f"{n} thing{'s' if n != 1 else ''}"] if n else []
    parts += [f"{m['loose']} the robot has not on its map"] if m["loose"] else []
    said = f"{m['name']}: {m['size_m'][0]:g} by {m['size_m'][1]:g} m" + (", " + ", ".join(parts) if parts else "") + "."
    if m.get("reach") is not None:
        said += f" The robot can reach {m['reach']:.0%} of the free floor."
    return " ".join([said, *(q for q in m.get("notes", []) if "of the free floor" not in q)])


class Designer(Loop):
    """One request about a world: a new one (`description` None), or a change of the one given. When `ready()`, `work()` builds the step; `description` is then the world as it stands."""

    STOPPED, NO_STEP = "the making was stopped", "building steps that fit together"

    def __init__(self, text: str, planner, *, description: dict | None = None, robot: dict | None = None, **loop):
        super().__init__(text, planner, ["build"], **loop)
        self.description, self.robot, self.built = description, robot, 0
        self.first = measure(description, robot) if description is not None else None

    def view(self, now: float) -> dict:
        return {**super().view(now), "world": self.description, "now": self.first if not self.built else None,
                "robot": {"height_m": self.robot["height_m"], "narrowest_doorway_m": round(2 * self.robot["lethal_m"], 3)} if self.robot else None}

    def _made(self, inputs: dict) -> dict:
        if not isinstance(inputs, dict) or set(inputs) - {"name", "steps"} or not isinstance(inputs.get("steps"), list) or not inputs["steps"]:
            raise PlanError("bad_inputs", "build takes {name?, steps}: steps is a list of building steps, and a new world has a name")
        try:
            if self.description is not None:
                return build.apply(self.description, inputs["steps"])
            d = {"world": build.VERSION, "name": inputs.get("name"), "steps": build.named(inputs["steps"])}
            build.build(d)
            return d
        except ValueError as exc:
            raise PlanError("bad_inputs", str(exc)) from None

    def check(self, step: dict) -> None:
        if step["tool"] not in self.tools:
            raise PlanError("bad_tool", f"there is no tool {step['tool']!r}; there is build")
        self._made(step["inputs"])

    def work(self, now: float) -> dict:
        """Build the step that waits; the measure of the world as it stands then."""
        step = self.current()
        self.launched(self.built + 1)
        self.description, self.built = self._made(step["inputs"]), self.built + 1
        got = measure(self.description, self.robot)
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
        steps = [{"say": s["say"], "result": s["result"], **({"asked": s["inputs"]} if s["result"]["state"] == "refused" else {})} for s in view["steps"] if "result" in s]
        said, _ = model.chat(SYSTEM, {"request": view["text"], "world": view["world"], "measured": view["now"], "robot": view["robot"], "steps": steps, "questions": view.get("questions", []), "left": view["left"],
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


def checked(report: dict, view: dict) -> dict:
    """The report with the program's measure behind it, or the measure in its place when the report says more than stands there."""
    if report.get("report") != "done":
        return report
    built = [s["result"]["world"] for s in view["steps"] if "world" in (s.get("result") or {})]
    if not built:
        return {"report": "failed", "answer": "Nothing was built.", "replaced": "it reported a world, and nothing was built"}
    m, answer = built[-1], str(report.get("answer") or "").strip()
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
