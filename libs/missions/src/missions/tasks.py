"""A robot's task: one sentence, worked through as ordinary goals (RFC-0061). The loop, its budget and its STOP are the harness's (`harness.loop`); here are the robot's tools, what each may be
given, the planner that needs no model, and the words for what the steps found."""

import re

from harness.loop import ASKS, BUDGET, ENDS, OPEN, REFUSALS, Loop  # noqa: F401 - the task's own names, read here by its users

from . import goals
from .errors import PlanError
from .planner import CONTACT_WORDS, match, thing

COME_BACK = "come back to where I started"
SEVERAL_MIN = 15.0      # a search for several kinds is the whole tour, and a drive up to each
SPEND_USD = 0.50        # what one request may spend on models when nobody says otherwise (the operator, 2026-12-29)
DRIVE_S = 300.0         # a step crosses rooms: longer than a hand-made point goal's 60 s

FIND = r"(?:find|look for|search for|locate|where(?:'s| is| are)|which room is|is there|do you see|can you find)"

CARRY = r"(?:please\s+)?(?:(?:bring|fetch|get|hand|give|take)\s+(?:(?:me|us)\s+(?!to\b)|(?:it|the|my|a)\b)|(?:fetch|carry|grab|pick\s+up|pick)\b)"


def _words(kind: str) -> str:
    return kind.replace("_", " ")


def kinds_of(inputs: dict) -> list:
    """The kinds a find looks for: `what` is one, or a list of them."""
    what = inputs["what"]
    return what if isinstance(what, list) else [what]


def _named(i: dict, seen_kinds) -> tuple:
    """The find's inputs with each unlisted name as a kind, and the kinds perception then sees; PlanError for words that name no thing."""
    names = [k if k in seen_kinds else thing(k) for k in kinds_of(i)]
    if None in names:
        raise PlanError("bad_inputs", f"{kinds_of(i)[names.index(None)]!r} does not name one thing to look for")
    return {**i, "what": names if isinstance(i["what"], list) else names[0]}, {*seen_kinds, *names}


def _find(i: dict, seen_kinds) -> dict:
    kinds = kinds_of(i)
    if len(kinds) > 1:
        blind = [k for k in kinds if k not in seen_kinds]
        if blind:
            raise PlanError("bad_inputs", f"one find looks for several kinds only by the robot's camera AI, which does not know {blind[0]!r}: find it alone")
        return {"kind": "go_to_object", "params": {"kinds": kinds, "via": "perception", "search": True, **({"area": i["area"]} if i.get("area") else {})},
                "budget": {"minutes": SEVERAL_MIN}, "done_when": {"within_s": SEVERAL_MIN * 60.0}}
    if not kinds:
        raise PlanError("bad_inputs", "find needs the kind to look for")
    i, seen = {**i, "what": kinds[0]}, kinds[0] in seen_kinds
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


def goal_of(tool, inputs, tools, *, seen_kinds=(), must_not=(), name: str | None = None, any_name: bool = False) -> dict:
    """The validated goal a tool call is. `any_name`: a find may name a thing no recogniser lists, in plain words, and the robot looks for it through perception. PlanError when the tool is not this robot's or an input is not what it says."""
    if tool not in tools:
        raise PlanError("bad_tool", f"this robot has no tool {tool!r}; it has {', '.join(tools) or 'none'}")
    fields, make = TOOLS[tool]
    if not isinstance(inputs, dict) or set(inputs) - set(fields) or [f for f, needed in fields.items() if needed and f not in inputs]:
        raise PlanError("bad_inputs", f"{tool} takes {{{', '.join(f if n else f + '?' for f, n in fields.items())}}}, not {inputs!r}")
    if tool == "find" and any_name:
        inputs, seen_kinds = _named(inputs, seen_kinds)
    spec = _find(inputs, seen_kinds) if tool == "find" else make(inputs)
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

    def __init__(self, text: str, planner, tools: list, *, seen_kinds=(), must_not=(), kinds=None, areas=None, labels=None, within=None, any_name=False, **loop):
        """`within`: the world's name and bounds, which a point must be inside (None: not checked). `kinds`, `areas`, `labels`: the only object kinds, area ids and names of known objects a step may name (None: not checked); a robot must not search for what it cannot recognise.
        The rest is the loop's."""
        super().__init__(text, planner, tools, **loop)
        self.seen_kinds, self.must_not = frozenset(seen_kinds), list(must_not)
        self.within, self.any_name = within, any_name
        self.kinds, self.areas, self.labels = (None if q is None else frozenset(q) for q in (kinds, areas, labels))

    def _goal(self, step: dict) -> dict:
        return goal_of(step["tool"], step["inputs"], self.tools, seen_kinds=self.seen_kinds, must_not=self.must_not, name=step["say"], any_name=self.any_name)

    def goal(self) -> dict:
        return self._goal(self.current())

    def say_all(self, ended: list) -> str:
        return say_all(ended)

    def check(self, step: dict) -> None:
        self._goal(step)
        i = step["inputs"]
        blind = [k for k in kinds_of(i) if k not in self.kinds] if self.kinds is not None and not self.any_name and step["tool"] == "find" else []
        if blind:
            raise PlanError("bad_inputs", f"this robot cannot recognise {blind[0]!r}; it knows {', '.join(sorted(self.kinds)) or 'nothing by sight'}")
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
        if found is None and ctx.any_name:
            found = {"kind": thing(name)} if thing(name) else None
            if found is None:
                return None, f"I don't understand what {name!r} is"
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
    return str(step["result"].get("reason") or "").startswith(tuple(CODES))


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
    found = found_in(r)
    return "found " + ", ".join(f"the {_words(o['kind'])}" for o in found) if len(found) > 1 else f"found {where(found[0])}" if found else "done"


def found_in(result: dict) -> list:
    """The objects a step's result says it found and went up to, each {kind, x, y, area?}."""
    if "found" in result:
        return result["found"]
    return [{**result["object"], **({"area": result["area"]} if result.get("area") else {})}] if result.get("object") else []


def where(obj: dict) -> str:
    return (f"in the {obj['area']}, " if obj.get("area") else "") + f"at ({obj['x']:.1f}, {obj['y']:.1f})"


CODES = {"perception_over_budget": "it used up the pictures it may take in one search", "perception_mission_budget": "this request's spending limit is reached",
         "perception_key_budget": "the camera AI's account has reached its own spending limit"}


def plain(reason: str | None) -> str:
    """A navigator's reason for a person: its code and its raw counts left out, the kinds as words."""
    code, colon, rest = str(reason or "").partition(": ")
    if colon and re.fullmatch(r"[a-z]+(?:_[a-z]+)+", code):
        looked = re.search(r"looked from .*", rest)
        reason = CODES[code] + (f"; it {looked[0]}" if looked else "") if code in CODES else rest
    return _words(re.sub(r"\s*\(\{.*?\}\)", "", str(reason or ""))).strip()


def _and(words: list) -> str:
    return " and ".join(filter(None, (", ".join(words[:-1]), words[-1]))) if words else ""


def _sought(step: dict) -> str:
    """What a find still looked for when it ended."""
    kinds = step["result"].get("missing") or kinds_of(step["inputs"])
    return _and([f"the {_words(str(k))}" for k in kinds])


def say_all(ended: list) -> str:
    """The answer to the task: what each step found, in words, from its result alone."""
    out = []
    for s in ended:
        r, found = s["result"], found_in(s["result"])
        why, find = plain(r.get("reason")), s["tool"] == "find" and isinstance(s["inputs"], dict) and "what" in s["inputs"]
        out += [f"The {_words(o['kind'])} is {where(o)}. I went up to it." for o in found]
        if r["state"] == "not_found":
            out.append(f"I did not find {_sought(s) if find else 'it'}: {why or 'no more is known'}.")
        elif s["state"] == "failed" and find:
            out.append(f"I could not finish looking for {_sought(s)}: {why or _words(r['state'])}.")
        elif s["state"] == "failed":
            out.append(f"This did not work: {s['say'].rstrip('.')} ({why or _words(r['state'])}).")
        elif not found:
            out.append(f"Done: {s['say']}.")
    return " ".join(out)
