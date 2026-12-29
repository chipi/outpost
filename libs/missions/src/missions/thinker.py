"""A language model as the planner of a task (RFC-0061 S3): asked once a round, it sees the sentence, the tools, the rooms, what was done and what came of it, and names the next step,
asks the operator, or reports. The tools it may name, the budgets, the STOP and what really happened are `missions.tasks`'s.

It never has the last word on facts: a report that says an object is where no step found it, or that something was done when no step was, is replaced by what the steps say."""

import re

from . import tasks
from .planner import json_in

SYSTEM = """You plan for a robot in a home, one step at a time. Answer with one JSON object and nothing else:
{"why": "one short sentence", "next": NEXT, "plan": [{"tool": ..., "inputs": {...}, "say": "..."}, ...]}
NEXT is exactly one of:
  {"tool": T, "inputs": {...}, "say": "the step in a few plain words"}    the next step, using only the tools given
  {"ask": "one short question", "options": ["...", "..."]}                only when the request can mean different things and the answer changes what you do
  {"report": "done" | "not_found" | "impossible" | "failed", "answer": "the answer to the request, in plain words"}
"plan" is the steps you expect after the next one; it may be empty.
Rules:
- "steps" is what has happened, with each result. It is the only truth: never say more than it holds.
- Use only the rooms and kinds given. If the robot has no tool for what is asked (it cannot carry, open or press anything), report impossible at once.
- "find" searches the whole home, or one room when "area" is given, drives up to the object and says where it is. "what" is one kind, or a list of kinds.
- When "any_name" is true the robot can also look for a thing that is not in "kinds": give "what" as its plain name of one to four words ("red ball"). Use a kind from the list when it means the same.
- To find several kinds, give them all as one list in one find: it is one tour of the home, where a find for each would be a tour for each. "found" and "missing" in its result say which were found.
- "home" is where the robot started: to come back, use go_to with its x and y.
- When a step failed, choose another way or report; do not repeat it unchanged.
- When a find ends not_found, say how much of the floor was seen, with the number from its result.
- Do not report while a kind that was asked for has not been looked for and there are steps left.
- Report as soon as the request is answered.
- "Find all" of something is answered when one find has looked for every kind it can mean: report "done" with what was found and where, and say which kinds are not there. A kind that is missing after that is an answer, not a question.
- Never ask about something the steps have already answered, or whether the request meant something other than what it says."""

INPUTS = {name: {f: "required" if needed else "optional" for f, needed in fields.items()} for name, (fields, _) in tasks.TOOLS.items()}


def planner(llm, ctx, home: dict | None, kinds=()):
    """The planner function `missions.tasks.Task` takes, over `llm.chat`."""

    def think(view: dict) -> dict:
        steps = [{"say": s["say"], "tool": s["tool"], "inputs": s["inputs"], "result": {**s["result"], **means(s)}} for s in view["steps"] if "result" in s]
        said, call = llm.chat(SYSTEM, {"request": view["text"], "tools": {t: INPUTS[t] for t in view["tools"]}, "rooms": [{"id": a["id"], "name": a["name"]} for a in ctx.areas],
                                    "kinds": sorted(set(ctx.kinds) | set(kinds)), **({"any_name": True} if ctx.any_name else {}), "names": [o["label"] for o in ctx.objects if o.get("label")],
                                    "home": {k: round(home[k], 2) for k in ("x", "y")} if home else None, "steps": steps, "left": view["left"],
                                    "questions": view.get("questions", [])})
        try:
            said, broken = json_in(said), "the planner's answer was not a JSON object"
        except ValueError as exc:
            said, broken = None, f"the planner's answer was not whole JSON ({exc})"
        if not isinstance(said, dict):
            return {"broken": broken, "call": call}               # refused by the task, which asks again a few times; a model that does not answer at all is an error, and ends it
        nxt = said.get("next")
        if isinstance(nxt, dict) and nxt.get("tool") == "report":        # a small model's way to write a report (gemma4 12B, 2026-12-29): what it says is checked like any other
            given = nxt["inputs"] if isinstance(nxt.get("inputs"), dict) else {}
            nxt = {"report": given.get("report") or "done", "answer": given.get("answer") or nxt.get("answer") or nxt.get("say")}
        if isinstance(nxt, dict) and "report" in nxt:
            return {**said, "next": checked(nxt, view["steps"], ctx), "call": call}
        return {**said, "call": call}

    return think


def means(step: dict) -> dict:
    """What a search that ended `not_found` comes to, in words, for the model: the navigator says `not_found` only when its tour is complete, and a small model asked back or searched again for the kind that is
    not there (`free-navfix-2-after` and `-3-after`, 2026-12-29). Said only of what the result holds; nothing for any other end."""
    result, inputs = step["result"], step["inputs"]
    if step["tool"] != "find" or result["state"] != "not_found" or not isinstance(inputs, dict):
        return {}
    found = [o["kind"] for o in tasks.found_in(result)]
    gone = result.get("missing") or [k for k in tasks.kinds_of(inputs) if k not in found]
    place = f"the area {inputs['area']}" if inputs.get("area") else "the whole home"
    return {"means": f"The search is complete: {place} was looked through once for all of these kinds. Found: {', '.join(found) or 'none'}. Looked for and seen nowhere there: {', '.join(gone)}."}


def checked(report: dict, steps: list, ctx) -> dict:
    """The report, or what the steps say in its place when it says more than they do. Replacing a true answer costs only its wording, so a doubt goes that way."""
    ended = [s for s in steps if "result" in s and s["result"]["state"] != "refused"]
    states = [s["result"]["state"] for s in ended]
    answer, says = str(report.get("answer") or "").strip(), report.get("report")
    came = "done" if ended and all(q in REACHED for q in states) else "not_found" if "not_found" in states else "failed"
    wrong = None if answer else "it gave no answer"
    if says == "done" and not any(q in REACHED for q in states):
        says = came             # a search that found nothing did its work, but the task is not done
        wrong = wrong or ("not every kind was found" if any(s["result"].get("missing") for s in ended) else None if came == "not_found" else "nothing was done")
    elif says == "not_found" and "not_found" not in states:
        says, wrong = came, "no search ended without finding"
    wrong = wrong or _more_than(answer, ended, ctx)
    if wrong is None:
        return {**report, "report": says}
    return {"report": says if says in ("impossible", "failed") else came, "answer": tasks.say_all(ended) or "I did nothing.", "replaced": wrong}


REACHED = ("reached", "done")
CLAIM = r"\b(?:found|spotted|located|see|saw|seen|standing|sitting|(?:is|are|was|were|'s)\s+(?:right\s+)?(?:in|inside|at|on|by|near|next|here|there|behind|under))\b"
DENIED = r"\b(?:not|no|never|none|nothing|nor|neither|without|cannot|unable)\b|n't\b"
CLAUSES = r"[.!?;:,\n]+|\s(?:and|but|so|then|because|while|although|yet)\s"


def _more_than(answer: str, ended: list, ctx) -> str | None:
    """What an answer claims that no step found: an object, its room, or a share of the floor. Clause by clause; a clause that denies claims nothing."""
    found = {o["kind"]: (o.get("area") or "").lower() for s in ended for o in tasks.found_in(s["result"])}
    low = answer.lower().replace("\u2019", "'")
    measured = set(re.findall(r"(\d+)\s*%", " ".join(str(s["result"].get("reason") or "") for s in ended)))
    for share in re.findall(r"(\d+)(?:\.\d+)?\s*(?:%|per\s?cent)", low):
        if share not in measured:
            return f"no step measured {share} %"
    about = None
    known = {*ctx.kinds, *found, *(str(k) for s in ended if s["tool"] == "find" and isinstance(s["inputs"], dict) and "what" in s["inputs"] for k in tasks.kinds_of(s["inputs"]))}
    for clause in re.split(CLAUSES, low):
        clause = re.sub(r"\b(?:see|saw|seen)\s+(?:\w+\s+)?\d+\s*(?:%|per\s?cent).*", " ", clause)       # the share is checked above
        kinds = [k for k in known if re.search(rf"\b{re.escape(k.replace('_', ' '))}\b", clause)]
        about = kinds or about          # "it" is what the last clause that named something was about
        if re.search(DENIED, clause) or not re.search(CLAIM, clause):
            continue
        rooms = [a["name"].lower() for a in ctx.areas if re.search(rf"\b{re.escape(a['name'].lower())}\b", clause)]
        if not found:
            return "no step found anything"
        for kind in about or []:
            if kind not in found:
                return f"no step found the {kind.replace('_', ' ')}"
            if rooms and found[kind] not in rooms:
                return f"no step found the {kind.replace('_', ' ')} in the {rooms[0]}"
        if rooms and not about and not set(rooms) & set(found.values()):
            return f"no step found anything in the {rooms[0]}"
    return None
