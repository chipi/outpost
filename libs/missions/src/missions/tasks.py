"""A robot's task: one sentence, worked through as ordinary goals (RFC-0061). The loop, its budget and its STOP are the harness's (`harness.loop`); here are the robot's tools, what each may be
given, the planner that needs no model, and the words for what the steps found."""

import re

from harness.loop import ASKS, BUDGET, ENDS, OPEN, REFUSALS, Loop  # noqa: F401 - the task's own names, read here by its users

from . import goals
from .errors import PlanError
from .planner import CONTACT_WORDS, match

COME_BACK = "come back to where I started"
DRIVE_S = 300.0         # a step crosses rooms: longer than a hand-made point goal's 60 s

FIND = r"(?:find|look for|search for|locate|where(?:'s| is| are)|which room is|is there|do you see|can you find)"

CARRY = r"(?:please\s+)?(?:(?:bring|fetch|get|hand|give|take)\s+(?:(?:me|us)\s+(?!to\b)|(?:it|the|my|a)\b)|(?:fetch|carry|grab|pick\s+up|pick)\b)"


def _words(kind: str) -> str:
    return kind.replace("_", " ")


def _find(i: dict, seen: bool) -> dict:
    p = {"kind": i["what"], **({"via": "perception", "search": True} if seen else {}), **({"area": i["area"]} if i.get("area") else {})}
    return {"kind": "go_to_object", "params": p, "budget": {"minutes": 8.0}, "done_when": {"within_s": 480.0}}


# tool -> (its inputs: name -> required, the goal it is)
TOOLS = {
    "find": ({"what": True, "area": False}, None),
    "go_to_area": ({"area": True}, lambda i: {"kind": "go_to_area", "params": {"area": i["area"]}}),
    "go_to": ({"x": True, "y": True}, lambda i: {"kind": "point", "params": {"x": i["x"], "y": i["y"]}, "done_when": {"within_s": DRIVE_S}}),
    "go_to_object": ({"label": True}, lambda i: {"kind": "go_to_object", "params": {"label": i["label"]}}),
    "explore": ({"area": False}, lambda i: {"kind": "explore", "params": {"area": i["area"]} if i.get("area") else {"site": True}}),
    "inventory": ({"areas": False}, lambda i: {"kind": "inventory", "params": {"areas": i.get("areas") or []}}),
}


def tools_of(goal_kinds) -> list:
    """The tools a robot has, from the goal kinds its navigator takes: one that cannot be run is never offered."""
    need = {"find": "go_to_object", "go_to_object": "go_to_object", "go_to_area": "go_to_area", "go_to": "point", "explore": "explore", "inventory": "inventory"}
    return [t for t in TOOLS if need[t] in set(goal_kinds)]


def goal_of(tool, inputs, tools, *, seen_kinds=(), must_not=(), name: str | None = None) -> dict:
    """The validated goal a tool call is. PlanError when the tool is not this robot's or an input is not what it says."""
    if tool not in tools:
        raise PlanError("bad_tool", f"this robot has no tool {tool!r}; it has {', '.join(tools) or 'none'}")
    fields, make = TOOLS[tool]
    if not isinstance(inputs, dict) or set(inputs) - set(fields) or [f for f, needed in fields.items() if needed and f not in inputs]:
        raise PlanError("bad_inputs", f"{tool} takes {{{', '.join(f if n else f + '?' for f, n in fields.items())}}}, not {inputs!r}")
    spec = _find(inputs, inputs["what"] in seen_kinds) if tool == "find" else make(inputs)
    return goals.validate({**spec, "name": name or tool, "must_not": list(must_not)})


def outside(step: dict, within) -> str | None:
    """Why a go_to of a point beyond `within` = (name, [x0, x1, y0, y1]) cannot be done, in words; None when it can or `within` is None."""
    if within is None or step["tool"] != "go_to":
        return None
    name, (x0, x1, y0, y1) = within
    x, y = step["inputs"]["x"], step["inputs"]["y"]
    if x0 <= x <= x1 and y0 <= y <= y1:
        return None
    return f"{x:g}, {y:g} is outside {name}: x goes from {x0:g} to {x1:g} and y from {y0:g} to {y1:g}"


class Task(Loop):
    """One sentence's work for a robot. When `ready()`, `goal()` is the goal to run."""

    WORKED = ("reached", *Loop.WORKED)
    STOPPED, NO_STEP = "the robot was stopped", "a step this robot can do"

    def __init__(self, text: str, planner, tools: list, *, seen_kinds=(), must_not=(), kinds=None, areas=None, labels=None, within=None, **loop):
        """`within`: the world's name and bounds, which a point must be inside (None: not checked). `kinds`, `areas`, `labels`: the only object kinds, area ids and names of known objects a step may name (None: not checked); a robot must not search for what it cannot recognise.
        The rest is the loop's."""
        super().__init__(text, planner, tools, **loop)
        self.seen_kinds, self.must_not = frozenset(seen_kinds), list(must_not)
        self.within = within
        self.kinds, self.areas, self.labels = (None if q is None else frozenset(q) for q in (kinds, areas, labels))

    def _goal(self, step: dict) -> dict:
        return goal_of(step["tool"], step["inputs"], self.tools, seen_kinds=self.seen_kinds, must_not=self.must_not, name=step["say"])

    def goal(self) -> dict:
        return self._goal(self.current())

    def say_all(self, ended: list) -> str:
        return say_all(ended)

    def check(self, step: dict) -> None:
        self._goal(step)
        i = step["inputs"]
        if self.kinds is not None and step["tool"] == "find" and i["what"] not in self.kinds:
            raise PlanError("bad_inputs", f"this robot cannot recognise {i['what']!r}; it knows {', '.join(sorted(self.kinds)) or 'nothing by sight'}")
        if self.labels is not None and step["tool"] == "go_to_object" and i["label"] not in self.labels:
            raise PlanError("bad_inputs", f"there is no object called {i['label']!r}; there are {', '.join(sorted(self.labels)) or 'none'}")
        why = outside(step, self.within)
        if why:
            raise PlanError("bad_inputs", why)
        named = [i["area"]] if i.get("area") is not None else list(i.get("areas") or [])
        if self.areas is not None and set(named) - self.areas:
            raise PlanError("bad_inputs", f"there is no place {sorted(set(named) - self.areas)[0]!r}; there are {', '.join(sorted(self.areas)) or 'none'}")


# --- the planner that needs no model -----------------------------------------------------------------------------------------

def parse(text: str, ctx, *, home: dict | None = None) -> tuple:
    """(steps, guardrails, why not) of a sentence the phrases cover: its parts, split at "then", "and" and commas, each one tool call. All of it or
    nothing: a part that is not understood is said, never left out."""
    low = text.strip().lower().rstrip("?!. ")
    must_not = ["contact"] if re.search(CONTACT_WORDS, low) else []
    low = re.sub(CONTACT_WORDS, " ", low).strip(" ,.;")
    steps = []
    for part in [p.strip(" ,.;") for p in re.split(r"\s*(?:,(?!\s*-?\.?\d)\s*(?:and\s+)?(?:then\s+)?|\band then\b|\bthen\b|\band\b|;)\s*", low) if p and p.strip(" ,.;")]:
        step, why = _part(part, ctx, home, steps)
        if why:
            return [], must_not, why
        steps.append(step)
    return steps, must_not, None if steps else "there is nothing to do in it"


def _part(part: str, ctx, home, before: list) -> tuple:
    m = re.fullmatch(rf"(?:please\s+)?(?P<ask>{FIND})\s+(?P<what>.+?)(?:\s+in(?:side)?\s+(?P<area>.+))?", part)
    if m:
        what, area = re.sub(r"\s+(?:in|here|anywhere|somewhere)$", "", m["what"]), None
        if m["area"] and not re.fullmatch(r"(?:the\s+)?(?:apartment|flat|house|site|room)|here", m["area"]):
            area = ctx.area(m["area"])
            if area is None:
                return None, f"I don't know a place called {m['area']!r}"
        found = ctx.object(re.sub(r"^(?:any|some)\s+", "", what))
        name = re.sub(r"^(?:the|a|an|any|some|my)\s+", "", what)
        several = [_words(k) for k in ctx.kinds if name and _words(k).split()[-1] == name.rstrip("s")]
        if found is None and len(several) > 1:
            return None, f"I don't understand which {name} you mean: I know the {', the '.join(several[:-1])} and the {several[-1]}"
        if found is None:
            return None, f"this robot cannot recognise {name!r}; it knows {', '.join(sorted(_words(k) for k in ctx.kinds)) or 'nothing by sight'}"
        if "label" in found:
            return {"tool": "go_to_object", "inputs": {"label": found["label"]}, "say": f"go to {found['label']}"}, None
        return {"tool": "find", "inputs": {"what": found["kind"], **({"area": area["id"]} if area else {})},
                "say": f"find the {_words(found['kind'])}" + (f" in the {area['name']}" if area else "")}, None
    if re.fullmatch(r"(?:please\s+)?(?:come|go|drive|return|get)\s+(?:back|home)(?:\s+(?:here|to\s+(?:me|here|where you (?:are|were|started)|the start)))?", part):
        if home is None:
            return None, "I don't know where the robot stands, so I can't come back to it"
        return {"tool": "go_to", "inputs": {"x": home["x"], "y": home["y"]}, "say": COME_BACK}, None
    if re.fullmatch(r"(?:go|drive|walk)\s+(?:up\s+)?to\s+it|say where it is|tell me where it is", part) and before and before[-1]["tool"] == "find":
        return {**before.pop()}, None       # a find already ends in front of the object, and says where it is
    if re.match(CARRY, part):
        return None, "I can't pick up or carry things: I can find one and go up to it"
    goal = next(iter(match(part, ctx)), None)
    if goal is None:
        return None, f"I don't understand {part!r}"
    p, say = goal["params"], goal["name"]
    if goal["kind"] == "go_to_object":
        return ({"tool": "go_to_object", "inputs": {"label": p["label"]}, "say": say} if "label" in p else {"tool": "find", "inputs": {"what": p["kind"]}, "say": say}), None
    return {"tool": {"point": "go_to"}.get(goal["kind"], goal["kind"]), "inputs": {k: v for k, v in p.items() if k != "site"}, "say": say}, None


def beyond(why_not: str | None) -> bool:
    """Whether a sentence was not understood, which a language model may do better; one that was, and cannot be done, is not asked again."""
    return why_not is not None and why_not.startswith("I don't understand")


def _pictures_ran_out(step: dict) -> bool:
    return str(step["result"].get("reason") or "").startswith("perception_over_budget")


def rules(steps: list, why_not: str | None = None):
    """The planner made of a parsed sentence: its steps in order. One not found goes on to the next; one that failed ends the task and drops the rest, but for one case: a search whose pictures
    ran out still comes back when that is all that is left, because nothing was wrong with the driving. The task has failed all the same."""

    def planner(view: dict) -> dict:
        if why_not:
            return {"plan": [], "next": {"report": "impossible", "answer": why_not[0].upper() + why_not[1:] + "."}, "why": why_not}
        ended = [s for s in view["steps"] if s["state"] in ("done", "failed")]
        rest = steps[len(ended):]
        last = ended[-1] if ended else None
        home = len(rest) == 1 and rest[0]["say"] == COME_BACK
        if last and last["state"] == "failed" and not (home and _pictures_ran_out(last)):
            why = last["result"].get("reason") or last["result"]["state"]
            said = say_all(ended)
            return {"plan": [{**s, "state": "dropped"} for s in rest], "next": {"report": "failed", "answer": said}, "why": f"'{last['say']}' failed: {why}"}
        if rest:
            why = "the plan as it was read from your words" if last is None else f"'{last['say']}': {short(last)}"
            return {"plan": [{**s, "state": "next"} for s in rest[1:]], "next": rest[0], "why": why}
        missed = any(s["result"]["state"] == "not_found" for s in ended)
        failed = any(s["state"] == "failed" for s in ended)
        return {"plan": [], "next": {"report": "failed" if failed else "not_found" if missed else "done", "answer": say_all(ended)}, "why": "every step has ended"}

    return planner


def short(step: dict) -> str:
    """How a step ended, in a few words."""
    r = step["result"]
    if r["state"] == "not_found":
        return r.get("reason") or "not found"
    if step["state"] == "failed":
        return "failed" + (f": {r['reason']}" if r.get("reason") else f" ({r['state']})")
    obj = r.get("object")
    return f"found {where(r)}" if obj else "done"


def where(result: dict) -> str:
    obj = result["object"]
    return (f"in the {result['area']}, " if result.get("area") else "") + f"at ({obj['x']:.1f}, {obj['y']:.1f})"


def say_all(ended: list) -> str:
    """The answer to the task: what each step found, in words, from its result alone."""
    out = []
    for s in ended:
        r = s["result"]
        if r["state"] == "not_found":
            out.append(f"I did not find it ({s['say']}): {r.get('reason') or 'no more is known'}.")
        elif s["state"] == "failed":
            out.append(f"I could not {s['say']}: {r.get('reason') or r['state']}.")
        elif r.get("object"):
            out.append(f"The {_words(r['object']['kind'])} is {where(r)}. I went up to it.")
        else:
            out.append(f"Done: {s['say']}.")
    return " ".join(out)
