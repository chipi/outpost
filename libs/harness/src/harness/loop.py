"""A request, worked through step by step (RFC-0061, RFC-0064). A planner names the next tool, the caller runs it, the result goes back, and the plan is updated until the request is answered.
Pure rules: no robot, no thread, no clock of its own, and no tool: which there are and what they may be given is the user's (`Loop.check`).

- **The planner** is a function `(view) -> {plan, next, why}`. It sees the sentence, the tools, the steps with their results and what is left of the
  budget. It says what comes next; what happened is this module's to say, so it cannot rewrite a step that ended.
- **`next`** is `{tool, inputs}`, or `{ask: question, options}`, or `{report: outcome, answer}`, which ends the task. An unknown tool or a bad input is that
  step's result, `refused`, and the planner may do better: REFUSALS in a row end the task.
- **Money** (`budget["usd"]`, none unless given): the planner's calls and what the steps say they spent count towards one limit. It is asked before a thought, so the last one does not go over.
- **A step a STOP ended ends the task**, whatever the planner would say, and nothing starts it again.
- **Every version of the plan is kept** with its reason."""

from .errors import PlanError, invalid

OPEN = ("proposed", "running", "waiting", "asking")     # waiting: the next step wants the operator's yes; asking: the planner wants an answer
ENDS = ("done", "not_found", "impossible", "stopped", "failed")
STEP_STATES = ("done", "now", "next", "dropped", "failed")
BUDGET = {"steps": 12, "minutes": 30.0, "thoughts": 20}      # thoughts: how often the planner is asked, a language model's cost
REFUSALS = 3
PRICE_ASSUMED_USD = 0.01        # what a thought is taken to cost before a reply has named a price, and one whose reply names none: chosen
ASKS = 3                # questions to the operator in one task


class Loop:
    """One sentence's work. The caller: `propose()`, then `start()`, then runs `current()` when `ready()`, `launched(run)`, `finished(result)`, until `state` is in ENDS.

    A user of the harness is a subclass: `check` says which steps may be taken, `say_all` puts what the steps found in words."""

    WORKED = ("done", "not_found")       # how a step may end and have done its work: one that looked and did not find did
    STOPPED = "it was stopped"
    NO_STEP = "a step that can be done"

    def __init__(self, text: str, planner, tools: list, *, now: float, confirm_each: bool = False, budget: dict | None = None, later: bool = False, by: str = "phrases"):
        """`later`: the planner is slow (a language model). It is then never asked from inside a call: while `wants`, the caller runs `think()` where nothing waits for it and gives
        what it returned to `take()`."""
        if not isinstance(text, str) or not text.strip():
            raise invalid("text is the task in words")
        self.text, self.planner, self.tools = text.strip(), planner, list(tools)
        self.confirm_each = confirm_each
        self.budget = {**BUDGET, **(budget or {})}
        self.created, self.began, self.ended = now, None, None
        self.state, self.answer = "proposed", None
        self.steps: list = []           # {id, tool, inputs, say, state, why?, run?, result?}
        self.versions: list = []        # {n, at, why, steps: [{id, say, state}]}
        self.refusals = 0
        self.spent, self._dearest = {"usd": 0.0, "unpriced": 0, "unknown": False}, None        # `unpriced`: thoughts counted at the assumed price; `unknown`: a step did not say what it spent
        self.by = by            # who plans: "phrases", or the language model's name
        self.later, self.wants, self.thoughts = later, False, 0
        self.asked, self.questions, self._before = None, [], None      # the open question {question, options}; the answered ones {question, answer}

    # ---- the user's own ----------------------------------------------------------------------------------------------------
    def check(self, step: dict) -> None:
        """PlanError when the step `{tool, inputs, say, ...}` may not be taken: its tool is not offered, or an input is not what it says."""
        raise NotImplementedError

    def say_all(self, ended: list) -> str:
        """What the steps that ended found, in words, from their results alone."""
        raise NotImplementedError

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

    def money_left(self) -> float | None:
        """What may still be spent, in dollars; None with no limit. After a step that could have spent and did not say, nothing: the limit is never passed by not knowing."""
        limit = self.budget.get("usd")
        return None if limit is None else 0.0 if self.spent["unknown"] else round(max(limit - self.spent["usd"], 0.0), 6)

    def view(self, now: float) -> dict:
        """What the planner sees."""
        return {"text": self.text, "tools": self.tools, "steps": [dict(s) for s in self.steps], "left": self.left(now),
                **({"questions": [dict(q) for q in self.questions]} if self.questions else {})}

    def to_json(self) -> dict:
        return {"text": self.text, "state": self.state, "answer": self.answer, "confirm_each": self.confirm_each, "budget": self.budget, "tools": self.tools,
                "steps": [dict(s) for s in self.steps], "versions": list(self.versions), "created_at": self.created, "started_at": self.began, "ended_at": self.ended,
                "planner": self.by, "thinking": self.wants and self.state in OPEN, "thoughts": self.thoughts, "spent": dict(self.spent), "asked": self.asked, "questions": [dict(q) for q in self.questions]}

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

    def launched(self, run: int) -> None:
        self.current()["run"] = run

    def finished(self, result: dict, now: float, spend: dict | None = None) -> None:
        """`result`: {state, reason?, ...facts}: how the step's goal ended, in the navigator contract's words. `spend`: {usd, unpriced} it cost, {} when it does not say; None for a step that
        costs nothing."""
        if self.state not in OPEN:
            return
        if spend is not None:
            self.spent["usd"] = round(self.spent["usd"] + spend.get("usd", 0.0), 6)
            self.spent["unpriced"] += spend.get("unpriced", 0)
            self.spent["unknown"] |= "usd" not in spend
        step = self.current()
        step["result"] = result
        step["state"] = "done" if result["state"] in self.WORKED else "failed"
        if result["state"] == "cancelled":
            self.stop(f"{self.STOPPED}: " + (result.get("reason") or "the step was cancelled"), now)
            return
        left = self.left(now)
        if left["steps"] <= 0 or left["minutes"] <= 0 or self.thoughts >= self.budget["thoughts"]:
            self._end("failed", f"I ran out of {'time' if left['minutes'] <= 0 else 'steps'} before I could finish. {self.say_all([s for s in self.steps if 'result' in s])}".strip(), now)
            return
        self._round(now)

    def reply(self, answer, now: float) -> None:
        """The operator's answer to the open question. Nothing is done until it comes."""
        if self.state != "asking":
            raise PlanError("not_waiting", f"the task is {self.state}: it asked nothing")
        if not isinstance(answer, str) or not answer.strip():
            raise invalid("the answer is text")
        self.questions.append({"question": self.asked["question"], "answer": answer.strip()[:500]})
        self.asked, self.state = None, self._before
        self._round(now)

    def busy(self) -> bool:
        """Whether the task holds what it works on: from its Start to its end, a wait for a yes, an answer or a thought included."""
        return self.began is not None and self.ended is None

    def overdue(self, now: float) -> bool:
        """End a started task whose time ran out while it waited for an answer or for the planner: what it works on (a robot) is not held for ever by a question nobody reads."""
        if not self.busy() or not (self.wants or self.state in ("asking", "waiting")) or self.left(now)["minutes"] > 0:
            return False
        self._end("failed", f"I ran out of time {'waiting for an answer' if self.state == 'asking' else 'waiting for a yes' if self.state == 'waiting' else 'planning the next step'}. "
                  + self.say_all([s for s in self.steps if "result" in s]), now)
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
        if self._too_dear(now):
            return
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
        if isinstance(out, dict) and "call" in out:
            self._pay((out["call"] or {}).get("cost_usd"))
        if isinstance(out, PlanError):
            if out.code == "planner_failed" and self.by != "phrases":      # a call that brought no answer (a timeout) may still be billed
                self._pay(None)
            self._end("failed", f"I could not plan the next step: {out}.", now)
            return
        nxt = out.get("next") if isinstance(out, dict) else None
        if not isinstance(nxt, dict):
            self._refuse(str(isinstance(out, dict) and out.get("broken") or "the planner named no next step"), None, [], "", now)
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
            self.check(step)
        except (PlanError, TypeError, ValueError, KeyError, AttributeError) as exc:      # a model may give any JSON for a tool or its inputs
            self._refuse(str(exc) if isinstance(exc, PlanError) else "the step's tool or inputs are not of the right kind", step, plan, why, now)
            return
        self.refusals, self.wants = 0, False
        self._merge(plan, step, why, now)
        if self.began is not None and self.confirm_each:
            self.state = "waiting"

    def _price(self) -> float:
        return PRICE_ASSUMED_USD if self._dearest is None else self._dearest

    def _pay(self, cost: float | None) -> None:
        self.spent["usd"] = round(self.spent["usd"] + (self._price() if cost is None else cost), 6)
        self.spent["unpriced"] += cost is None
        self._dearest = self._dearest if cost is None else max(cost, self._dearest or 0.0)

    def _too_dear(self, now: float) -> bool:
        """End a task whose next thought would go over its money. The phrases cost nothing, so a task they plan goes on."""
        left = self.money_left()
        if self.by == "phrases" or left is None or self._price() <= left:
            return False
        self._end("failed", f"This request's spending limit of ${self.budget['usd']:.2f} is reached, so I stopped. {self.say_all([s for s in self.steps if 'result' in s])}".strip(), now)
        return True

    def _refuse(self, reason: str, step: dict | None, plan: list, why: str, now: float) -> None:
        """An answer that cannot be done is that step's result, so the planner may do better; too many in a row end the task."""
        self.refusals += 1
        step = step or {"id": len(self.steps) + 1, "tool": None, "inputs": None, "say": "plan the next step"}
        step.update(state="failed", result={"state": "refused", "reason": reason})
        self._merge(plan, step, why, now)
        if self.refusals >= REFUSALS:
            self._end("failed", f"I could not find {self.NO_STEP}: {reason}.", now)
        elif self.thoughts >= self.budget["thoughts"]:
            self._end("failed", "I thought about it too often without getting further.", now)
        else:
            self._too_dear(now)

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
