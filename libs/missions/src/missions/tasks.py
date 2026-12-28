"""A task: one sentence, worked through step by step (RFC-0061). A planner names the next tool, the caller runs it as one ordinary goal, the
result goes back, and the plan is updated until the task is answered. Pure rules: no robot, no thread, no clock of its own.

- **The planner** is a function `(view) -> {plan, next, why}`. It sees the sentence, the tools, the steps with their results and what is left of the
  budget. It says what comes next; what happened is this module's to say, so it cannot rewrite a step that ended.
- **`next`** is `{tool, inputs}` of TOOLS, or `{report: outcome, answer}`, which ends the task. An unknown tool or a bad input is that step's result,
  `refused`, and the planner may do better: REFUSALS in a row end the task.
- **A step a STOP ended ends the task**, whatever the planner would say, and nothing starts it again.
- **Every version of the plan is kept** with its reason."""

import re

from . import goals
from .errors import PlanError, invalid
from .planner import CONTACT_WORDS, match

OPEN = ("proposed", "running", "waiting", "asking")     # waiting: the next step wants the operator's yes; asking: the planner wants an answer
ENDS = ("done", "not_found", "impossible", "stopped", "failed")
STEP_STATES = ("done", "now", "next", "dropped", "failed")
COME_BACK = "come back to where I started"
BUDGET = {"steps": 12, "minutes": 30.0, "thoughts": 20}      # thoughts: how often the planner is asked, a language model's cost
REFUSALS = 3
ASKS = 3                # questions to the operator in one task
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


class Task:
    """One sentence's work. The caller: `propose()`, then `start()`, then `goal()` when `ready()`, `launched(run)`, `finished(result)`, until `state` is in ENDS."""

    def __init__(self, text: str, planner, tools: list, *, now: float, confirm_each: bool = False, budget: dict | None = None, seen_kinds=(), must_not=(),
                 later: bool = False, by: str = "phrases", kinds=None, areas=None, labels=None):
        """`later`: the planner is slow (a language model). It is then never asked from inside a call: while `wants`, the caller runs `think()` where nothing waits for it and gives
        what it returned to `take()`. `kinds`, `areas`, `labels`: the only object kinds, area ids and names of known objects a step may name (None: not checked); a robot must not search for what it cannot recognise."""
        if not isinstance(text, str) or not text.strip():
            raise invalid("text is the task in words")
        self.text, self.planner, self.tools = text.strip(), planner, list(tools)
        self.confirm_each, self.seen_kinds, self.must_not = confirm_each, frozenset(seen_kinds), list(must_not)
        self.budget = {**BUDGET, **(budget or {})}
        self.created, self.began, self.ended = now, None, None
        self.state, self.answer = "proposed", None
        self.steps: list = []           # {id, tool, inputs, say, state, why?, run?, result?}
        self.versions: list = []        # {n, at, why, steps: [{id, say, state}]}
        self.refusals = 0
        self.kinds, self.areas, self.labels = (None if q is None else frozenset(q) for q in (kinds, areas, labels))
        self.by = by            # who plans: "phrases", or the language model's name
        self.later, self.wants, self.thoughts = later, False, 0
        self.asked, self.questions, self._before = None, [], None      # the open question {question, options}; the answered ones {question, answer}

    # ---- what others read ------------------------------------------------------------------------------------------------
    def current(self) -> dict | None:
        return next((s for s in self.steps if s["state"] == "now"), None)

    def ready(self) -> bool:
        """Whether a step waits to be started."""
        step = self.current()
        return self.state == "running" and step is not None and "run" not in step

    def left(self, now: float) -> dict:
        used = sum(1 for s in self.steps if "result" in s)
        spent = (now - self.began) / 60.0 if self.began is not None else 0.0
        return {"steps": self.budget["steps"] - used, "minutes": round(max(self.budget["minutes"] - spent, 0.0), 1)}

    def view(self, now: float) -> dict:
        """What the planner sees."""
        return {"text": self.text, "tools": self.tools, "steps": [dict(s) for s in self.steps], "left": self.left(now),
                **({"questions": [dict(q) for q in self.questions]} if self.questions else {})}

    def to_json(self) -> dict:
        return {"text": self.text, "state": self.state, "answer": self.answer, "confirm_each": self.confirm_each, "budget": self.budget, "tools": self.tools,
                "steps": [dict(s) for s in self.steps], "versions": list(self.versions), "created_at": self.created, "started_at": self.began, "ended_at": self.ended,
                "planner": self.by, "thinking": self.wants and self.state in OPEN, "thoughts": self.thoughts, "asked": self.asked, "questions": [dict(q) for q in self.questions]}

    # ---- the loop ----------------------------------------------------------------------------------------------------------
    def propose(self, now: float) -> None:
        self._round(now)

    def start(self, now: float) -> None:
        """The operator's Start, and with `confirm_each` their yes to the step that waits."""
        if self.state not in ("proposed", "waiting"):
            raise PlanError("not_waiting", f"the task is {self.state}: there is nothing to start")
        if self.wants or self.current() is None:
            raise PlanError("not_waiting", "the plan is not made yet")
        self.state, self.began = "running", self.began if self.began is not None else now

    def goal(self) -> dict:
        step = self.current()
        return goal_of(step["tool"], step["inputs"], self.tools, seen_kinds=self.seen_kinds, must_not=self.must_not, name=step["say"])

    def launched(self, run: int) -> None:
        self.current()["run"] = run

    def finished(self, result: dict, now: float) -> None:
        """`result`: {state, reason?, ...facts}: how the step's goal ended, in the navigator contract's words."""
        if self.state not in OPEN:
            return
        step = self.current()
        step["result"] = result
        step["state"] = "done" if result["state"] in ("reached", "done", "not_found") else "failed"      # looked and did not find: the step did its work
        if result["state"] == "cancelled":
            self.stop("the robot was stopped: " + (result.get("reason") or "the step was cancelled"), now)
            return
        left = self.left(now)
        if left["steps"] <= 0 or left["minutes"] <= 0 or self.thoughts >= self.budget["thoughts"]:
            self._end("failed", f"I ran out of {'time' if left['minutes'] <= 0 else 'steps'} before I could finish. {say_all([s for s in self.steps if 'result' in s])}".strip(), now)
            return
        self._round(now)

    def reply(self, answer, now: float) -> None:
        """The operator's answer to the open question. The robot stands still until it comes."""
        if self.state != "asking":
            raise PlanError("not_waiting", f"the task is {self.state}: it asked nothing")
        if not isinstance(answer, str) or not answer.strip():
            raise invalid("the answer is text")
        self.questions.append({"question": self.asked["question"], "answer": answer.strip()[:500]})
        self.asked, self.state = None, self._before
        self._round(now)

    def busy(self) -> bool:
        """Whether the task has the robot: from its Start to its end, a wait for a yes, an answer or a thought included."""
        return self.began is not None and self.ended is None

    def overdue(self, now: float) -> bool:
        """End a started task whose time ran out while it waited for an answer or for the planner: a robot is not held for ever by a question nobody reads."""
        if not self.busy() or not (self.wants or self.state in ("asking", "waiting")) or self.left(now)["minutes"] > 0:
            return False
        self._end("failed", f"I ran out of time {'waiting for an answer' if self.state == 'asking' else 'waiting for a yes' if self.state == 'waiting' else 'planning the next step'}. "
                  + say_all([s for s in self.steps if "result" in s]), now)
        self.answer = self.answer.strip()
        return True

    def stop(self, why: str, now: float) -> None:
        """A STOP latches: the task is over, and nothing resumes it."""
        if self.state in OPEN:
            step = self.current()
            if step is not None:
                step["state"] = "failed" if "run" in step else "dropped"
                step.setdefault("why", why)
            self._end("stopped", f"Stopped: {why}.", now)

    # ---- inside ------------------------------------------------------------------------------------------------------------
    def _round(self, now: float) -> None:
        self.wants = True
        while not self.later and self.wants and self.state in OPEN:
            self.take(self.think(self.view(now)), now)

    def think(self, view: dict):
        """What the planner says of a `view`: its answer, or the PlanError it ended in. Changes nothing, so it may be asked with no lock held."""
        try:
            return self.planner(view)
        except PlanError as exc:
            return exc
        except Exception as exc:        # noqa: BLE001 - whatever the planner did, the task must end and say so, not wait for ever
            return PlanError("planner_failed", f"{type(exc).__name__}: {exc}")

    def take(self, out, now: float) -> None:
        """The planner's answer, checked: a step, a question, or the end. An answer that comes after a STOP changes nothing."""
        if self.state not in OPEN or not self.wants:
            return
        self.thoughts += 1
        if isinstance(out, PlanError):
            self._end("failed", f"I could not plan the next step: {out}.", now)
            return
        nxt = out.get("next") if isinstance(out, dict) else None
        if not isinstance(nxt, dict):
            self._refuse("the planner named no next step", None, [], "", now)
            return
        plan, why = out.get("plan") if isinstance(out.get("plan"), list) else [], str(out.get("why") or "")
        if "report" in nxt:
            ended = nxt["report"] if nxt["report"] in ("done", "not_found", "impossible", "failed") else "failed"
            self._merge(plan, None, why, now)
            self._end(ended, str(nxt.get("answer") or ""), now)
            return
        if "ask" in nxt:
            question = str(nxt["ask"] or "").strip()
            if not question or len(self.questions) >= ASKS:
                self._refuse("no question was asked" if not question else f"{ASKS} questions were asked already", None, plan, why, now)
                return
            options = [str(q) for q in nxt["options"]][:6] if isinstance(nxt.get("options"), list) else []
            self._merge(plan, None, why, now)
            self.wants, self.asked, self._before, self.state = False, {"question": question[:500], "options": options}, "running" if self.began is not None else "proposed", "asking"
            return
        step = {"id": len(self.steps) + 1, "tool": nxt.get("tool"), "inputs": nxt.get("inputs"), "say": str(nxt.get("say") or nxt.get("tool")), "state": "now",
                **({"why": why} if why else {})}
        try:
            goal_of(step["tool"], step["inputs"], self.tools, seen_kinds=self.seen_kinds, must_not=self.must_not, name=step["say"])
            self._known(step)
        except (PlanError, TypeError, ValueError, KeyError, AttributeError) as exc:      # a model may give any JSON for a tool or its inputs
            self._refuse(str(exc) if isinstance(exc, PlanError) else "the step's tool or inputs are not of the right kind", step, plan, why, now)
            return
        self.refusals, self.wants = 0, False
        self._merge(plan, step, why, now)
        if self.began is not None and self.confirm_each:
            self.state = "waiting"

    def _known(self, step: dict) -> None:
        i = step["inputs"]
        if self.kinds is not None and step["tool"] == "find" and i["what"] not in self.kinds:
            raise PlanError("bad_inputs", f"this robot cannot recognise {i['what']!r}; it knows {', '.join(sorted(self.kinds)) or 'nothing by sight'}")
        if self.labels is not None and step["tool"] == "go_to_object" and i["label"] not in self.labels:
            raise PlanError("bad_inputs", f"there is no object called {i['label']!r}; there are {', '.join(sorted(self.labels)) or 'none'}")
        named = [i["area"]] if i.get("area") is not None else list(i.get("areas") or [])
        if self.areas is not None and set(named) - self.areas:
            raise PlanError("bad_inputs", f"there is no place {sorted(set(named) - self.areas)[0]!r}; there are {', '.join(sorted(self.areas)) or 'none'}")

    def _refuse(self, reason: str, step: dict | None, plan: list, why: str, now: float) -> None:
        """An answer that cannot be done is that step's result, so the planner may do better; too many in a row end the task."""
        self.refusals += 1
        step = step or {"id": len(self.steps) + 1, "tool": None, "inputs": None, "say": "plan the next step"}
        step.update(state="failed", result={"state": "refused", "reason": reason})
        self._merge(plan, step, why, now)
        if self.refusals >= REFUSALS:
            self._end("failed", f"I could not find a step this robot can do: {reason}.", now)
        elif self.thoughts >= self.budget["thoughts"]:
            self._end("failed", "I thought about it too often without getting further.", now)

    def _merge(self, plan: list, step: dict | None, why: str, now: float) -> None:
        """The steps that ended stay as they are, then the new one, then what the planner expects after it."""
        kept = [s for s in self.steps if s["state"] in ("done", "failed")]
        ahead = [p for p in plan if isinstance(p, dict) and p.get("state", "next") in ("next", "dropped") and p.get("say")]
        steps = kept + ([step] if step else [])
        if step:
            step["id"] = len(kept) + 1
        for p in ahead:
            steps.append({"id": len(steps) + 1, "tool": p.get("tool"), "inputs": p.get("inputs"), "say": str(p["say"]), "state": p.get("state", "next"),
                          **({"why": str(p["why"])} if p.get("why") else {})})
        self.steps = steps
        self.versions.append({"n": len(self.versions) + 1, "at": now, "why": why, "steps": [{k: s[k] for k in ("id", "say", "state")} for s in steps]})

    def _end(self, state: str, answer: str, now: float) -> None:
        self.state, self.answer, self.ended, self.wants, self.asked = state, answer, now, False, None
        for s in self.steps:
            if s["state"] in ("next", "now"):
                s["state"] = "dropped"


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
