"""A world from words, with a stand-in for the model: no call, no cost (RFC-0063 W3). What is tested is what the program does with an answer, never how good a model's answers are.
Run: cd libs/worlds && uv run python tests/test_designer.py"""

import json
import re
import sys
from pathlib import Path

from worlds import build, cli, designer
from worlds.catalogue import COLOURS, THINGS
from worlds.designer import Designer, Script

failures = []
ROBOT = {"height_m": 0.3, "lethal_m": 0.12, "inflate_m": 0.25, "cell_m": 0.05}


def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail != "" and not cond else ""))
    if not cond:
        failures.append(name)


def make(text, *answers, on=None, **more):
    s = Script(answers)
    d = Designer(text, designer.planner(s), description=on, robot=ROBOT, now=0.0, **more)
    d.propose(0.0)
    if d.state == "proposed":
        d.start(0.0)
    while d.ready():
        d.work(1.0)
    return d, s


def steps(*q, name=None, say="build it"):
    return {"why": "as asked", "next": {"tool": "build", "inputs": {**({"name": name} if name else {}), "steps": list(q)}, "say": say}}


def done(answer):
    return {"why": "it is there", "next": {"report": "done", "answer": answer}}


SITE = {"do": "site", "size": [8, 6], "start": [4, 1, 90]}
ROOM = {"do": "room", "name": "Cafe", "rect": [0, 8, 0, 6], "doors": {"south": [[4, 1.0]]}}
TABLES = {"do": "grid", "thing": "round table", "from": [1.5, 2.5], "step": [2.5, 2], "count": [3, 2]}

d, s = make("a small cafe with six tables", steps(SITE, ROOM, TABLES, name="Small cafe"), done("A cafe with 6 tables."))
ok("a cafe from one answer", d.state == "done" and d.description["name"] == "Small cafe" and build.build(d.description)["rooms"][0]["name"] == "Cafe", d.to_json())
ok("the answer ends with the program's own measure", d.answer.startswith("A cafe with 6 tables. Small cafe: 8 by 6 m, 1 room, 6 things.") and "of the free floor" in d.answer, d.answer)
ok("the model is told what was measured, not left to guess", s.asked[1]["steps"][0]["result"]["world"]["things"] == {"round table": 6}, s.asked[1]["steps"])
ok("... and what there is to build with, with sizes", s.asked[0]["catalogue"]["things"]["sofa"] == [2.0, 0.85, 0.8], s.asked[0]["catalogue"]["things"]["sofa"])

bad = {"do": "put", "thing": "sofa", "at": [0.1, 3]}
d, s = make("a cafe with a sofa", steps(SITE, ROOM, bad, name="Cafe"), steps(SITE, ROOM, {**bad, "at": [2, 5.4]}, name="Cafe"), done("With a sofa."))
got = s.asked[1]["steps"][0]["result"]["world"]
ok("a thing that cannot stand where it was put is moved, the model is told, and the rest stands", got["things"] == {"sofa": 1} and got["fixed"][0].startswith("sofa 1: moved") and d.state == "done", got)
nowhere = [{**SITE, "size": [0, 3]}, ROOM]
d, s = make("a cafe", steps(*nowhere, name="Cafe"), steps(SITE, ROOM, name="Cafe"), done("Made."))
ok("a world with no ground to stand on is refused, and nothing is kept", s.asked[1]["world"] is None and s.asked[1]["steps"][0]["result"]["state"] == "refused", s.asked[1]["steps"])
ok("... the model sees what it had asked for, and corrects it", s.asked[1]["steps"][0]["asked"]["steps"] == nowhere and d.state == "done" and d.built == 1)
d, s = make("a cafe", *[steps(*nowhere, name="Cafe")] * 9)
ok("a model that cannot get it right is ended, and there is no half-built world", d.state == "failed" and d.description is None and "building steps that fit together" in d.answer, d.answer)

flat = cli.read("family-flat")
before = json.loads(json.dumps(flat))
d, s = make("make the hall's doors 1 m wide", steps({"do": "change", "name": "hall south", "set": {"doors": [[2.2, 1.0], [6.6, 1.0]]}}), done("The doors are 1 m wide."), on=flat)
now = {q.get("name"): q for q in build.named(d.description["steps"])}
was = {q.get("name"): q for q in build.named(before["steps"])}
ok("a change of a world that is there changes that, and nothing else moves", d.state == "done" and [k for k in was if was[k] != now[k]] == ["hall south"] and len(was) == len(now), d.answer)
ok("... the one it was given is not written on", flat == before)
ok("... the model was given the world and its measure", s.asked[0]["world"]["name"] == "Family flat" and s.asked[0]["measured"]["rooms"][1] == "Living room")
d, s = make("move the fridge", steps({"do": "change", "name": "the fridge", "set": {"at": [8, 1]}}), {"next": {"report": "failed", "answer": "I could not find it."}}, on=flat)
got = s.asked[1]["steps"][0]["result"]
ok("a name that is not there is refused with the names that are", "fridge 1" in got["reason"] and d.state == "failed" and d.built == 0, got)
d, s = make("put a plant in the hall", done("There is one already."), steps({"do": "put", "thing": "plant", "at": [4, 4]}), done("A plant."), on=flat)
ok("a change reported done with nothing changed is held back once", "nothing was changed" in json.dumps(s.asked[1]["steps"]) and d.state == "done" and d.built == 1, s.asked[1]["steps"])
d, s = make("is there a sofa?", done("There is."), done("There is."), on=flat)
ok("... and taken the second time", d.state == "done" and d.built == 0, d.answer)

d, s = make("a cafe with six tables", steps(SITE, ROOM, TABLES, name="Cafe"), done("A lovely cafe with 14 tables."))
ok("a number that nothing there measures is not repeated: the measure stands in its place", "14" not in d.answer and "6 things" in d.answer, d.answer)
d, s = make("a cafe", done("Your cafe is ready."))
ok("a world that was never built is not reported as made", d.state == "failed" and d.answer == "Nothing was built.", d.answer)
d, s = make("a city", {"next": {"report": "impossible", "answer": "A city is too large. I can make one street."}})
ok("no is an answer", d.state == "impossible" and d.answer.endswith("one street.") and d.description is None)
s = Script([{"next": {"ask": "How long is the longest wall?", "options": ["4 m", "6 m"]}}, steps(SITE, ROOM, name="Living room"), done("Made.")])
d = Designer("my living room, from this sketch", designer.planner(s), robot=ROBOT, now=0.0)
d.propose(0.0)
ok("what cannot be known is asked", d.state == "asking" and "longest wall" in d.asked["question"])
d.reply("6 m", 0.0)
ok("... and the answer goes to the model", s.asked[1]["questions"] == [{"question": "How long is the longest wall?", "answer": "6 m"}] and d.state == "proposed")
d.stop("you pressed STOP", 1.0)
ok("a STOP ends it", d.state == "stopped" and d.description is None)

for odd in ("no JSON here", "{broken", "[]", {"next": {"tool": "shell", "inputs": {"steps": ["rm"]}}}, steps(name="x"), {"next": {"tool": "build", "inputs": {"steps": [5, None], "name": "x"}}},
            {"next": {"tool": "build", "inputs": {"steps": [SITE], "name": "x", "file": "/etc/passwd"}}}, steps(SITE, name="../../etc"), steps({"do": "site", "size": [1e9, 5]}, name="x"),
            steps({"do": "site", "size": [float("inf"), 5]}, name="x"), steps({**SITE, "do": ["site"]}, name="x")):
    try:
        d, s = make("anything", *[odd] * 4)
        ok(f"an answer such as {str(odd)[:60]} ends in words, never in a crash", d.state == "failed" or d.description["name"] in ("../../etc", "x"), d.to_json())
    except Exception as exc:        # noqa: BLE001
        ok(f"an answer such as {str(odd)[:60]} ends in words, never in a crash", False, f"{type(exc).__name__}: {exc}")

cut = json.dumps(steps(SITE, ROOM, name="Cafe"))[:-1]
d, s = make("a cafe", cut, steps(SITE, ROOM, name="Cafe"), done("Made."))
ok("an answer that lost its last bracket is told so, and what to send", d.state == "done" and "not valid JSON" in s.asked[1]["steps"][0]["result"]["reason"] and "every bracket closed" in s.asked[1]["steps"][0]["result"]["reason"], s.asked[1]["steps"])

d, s = make("a cafe", {"why": "x", "tool": "build", "inputs": {"name": "Cafe", "steps": [SITE, ROOM]}, "say": "a cafe"}, {"report": "done", "answer": "Made."})
ok("an answer with the wrapping left out is understood", d.state == "done" and d.built == 1, d.to_json())
d, s = make("a small workshop with a store room", designer.EXAMPLE, done("A workshop with a store room beside it."))
ok("the example in the prompt is a world that can be built, all of it reached", d.state == "done" and d.steps[0]["result"]["world"]["reach"] > 0.95 and d.steps[0]["result"]["world"]["rooms"] == ["Outside walls", "Workshop", "Store room"], d.to_json())
said = [b["ask"] for b in json.loads((Path(__file__).resolve().parents[3] / "scripts/experiments/worlds_briefs.json").read_text())["briefs"]]
ok("... and none of the seventeen briefs", all("workshop" not in q.lower() for q in said))

shut = {"do": "room", "name": "Vault", "rect": [4.5, 7.5, 2.5, 5.5]}
d, s = make("a cafe with a back room", steps(SITE, ROOM, {**shut, "rect": [1, 7, 2, 5.5]}, name="Cafe"), steps({"do": "change", "name": "Vault", "set": {"doors": {"south": [[3, 0.9]]}}}), done("With a back room."))
r = [q["result"]["world"]["reach"] for q in d.steps if "world" in q["result"]]
ok("a room with no way in shows in the measure, so the model can repair it", len(r) == 2 and r[0] < 0.6 and r[1] > 0.95, r)

# --- a new world is designed before it is built -------------------------------------------------------------------------------
PLAN = {"style": "a warm cafe in cream and walnut", "size": [8, 6], "places": [{"name": "Cafe", "size": [8, 6], "things": {"table": 1, "chair": 2, "jukebox": 1}, "look": "two chairs at one table"}]}
def design(text, *answers, on=None, **more):
    s = Script(list(answers))
    d = Designer(text, designer.planner(s), description=on, robot=ROBOT, now=0.0, **{"detail": "rich", "style": "warm", "budget": {"thoughts": 8}, **more})
    while True:
        d.propose(1.0) if not s.asked else None
        if d.state == "proposed":
            d.start(1.0)
        if not d.ready():
            return d, s
        d.work(2.0)
T = {"do": "put", "name": "T", "thing": "table", "at": [2, 4]}
C = [{"do": "put", "thing": "chair", "beside": "T", "side": q} for q in ("west", "east")]
d, s = design("a cafe", PLAN, steps(SITE, ROOM, T, *C, name="Cafe"), done("Made."))
ok("the first question is what the place is like: the words, the style, how much", s.asked[0]["style"] == "warm" and s.asked[0]["detail"] == designer.DETAIL["rich"] and "world" not in s.asked[0], s.asked[0].keys())
ok("... the builder is given the plan, and what of it is missing", s.asked[1]["plan"]["style"] == PLAN["style"] and s.asked[2]["missing"] == {}, s.asked[1])
ok("... a thing that cannot be built is not planned, and is named", d.plan["places"][0]["things"] == {"table": 1, "chair": 2} and d.plan["left_out"] == ["jukebox"], d.plan)
ok("... and the record has it", d.state == "done" and d.to_json()["plan"] == d.plan and d.to_json()["detail"] == "rich" and d.to_json()["missing"] == {})
d, s = design("a cafe", PLAN, steps(SITE, ROOM, T, name="Cafe"), done("Made."), steps(*C), done("Made."))
ok("a report while the plan is not there is held back once, with what is missing", d.state == "done" and d.built == 2 and "2 x chair" in str(s.asked[3]["steps"]), d.to_json())
d, s = design("a cafe", PLAN, steps(SITE, ROOM, T, name="Cafe"), done("Made."), done("No room for chairs."))
ok("... and only once: what is missing is then in the record", d.state == "done" and d.to_json()["missing"] == {"chair": 2}, d.to_json())
d, s = design("a cafe", "no idea", steps(SITE, ROOM, name="Cafe"), done("Made."))
ok("no design: it is built from the words, and the record says why there is none", d.state == "done" and d.plan is None and d.no_plan and len(s.asked) == 3, d.to_json())
for bad in ([], {"places": []}, {"places": [5]}, {"places": "x"}, {"style": "x"}):
    d, s = design("a cafe", bad if isinstance(bad, dict) else json.dumps(bad), steps(SITE, ROOM, name="Cafe"), done("Made."))
    ok(f"... nor is this a design: {bad}", d.state == "done" and d.plan is None and d.no_plan)
d, s = design("a cafe", {**PLAN, "size": [1e9, "x"], "places": [{"name": 5, "things": {"table": -1, "chair": True, "sofa": 10**9}, "size": [float("inf"), 1]}]}, steps(SITE, ROOM, name="Cafe"), done("Made."))
ok("numbers that cannot be are not taken into it", d.plan["size"] is None and d.plan["places"][0] == {"name": "5", "size": None, "look": "", "things": {}}, d.plan)
d, s = design("add a table", steps(T), done("Added."), on={"world": 1, "name": "Cafe", "steps": [SITE, ROOM]})
ok("a change of a world that is there is not designed again", d.state == "done" and s.asked[0].get("world") and d.plan is None)
d, s = design("a cafe", steps(SITE, ROOM, name="Cafe"), done("Made."), detail=None)
ok("with no detail asked for, nothing is designed", d.state == "done" and len(s.asked) == 2 and "plan" not in s.asked[0])
d, s = make("a cafe", steps(SITE, ROOM, name="Cafe"), steps({**SITE, "size": [10, 7]}, ROOM, T), done("Made."))
ok("a new world sent again from its start takes the first one's place", d.state == "done" and build.size(d.description) == [10, 7] and d.description["name"] == "Cafe" and len(d.description["steps"]) == 3, d.description)

# --- what looks wrong ---------------------------------------------------------------------------------------------------------
block = {"world": 1, "name": "x", "steps": [SITE, ROOM, {"do": "put", "thing": "sofa", "at": [4, 0.6]}]}
ok("a sofa across the doorway is seen", designer.odd(block, floor=False) == ["sofa 1 stands in the doorway at (4, 0)"], designer.odd(block))
beside = {"world": 1, "name": "x", "steps": [SITE, ROOM, {"do": "put", "thing": "sofa", "at": [6.5, 0.6]}]}
ok("... and one beside it is not", designer.odd(beside, floor=False) == [], designer.odd(beside, floor=False))
ok("a large empty floor is seen", "has nothing on it" in designer.odd(beside)[0], designer.odd(beside))
w = json.loads(designer.EXAMPLE)["next"]["inputs"]
ok("nothing looks wrong in the example", designer.odd({"world": 1, **w}) == [], designer.odd({"world": 1, **w}))
d, s = make("a cafe with a sofa", steps(*block["steps"], name="Cafe"), done("Made."), steps({"do": "change", "name": "sofa 1", "set": {"at": [6.5, 0.6]}}), done("Made."))
ok("a report over a blocked doorway is held back once, and it is put right", d.state == "done" and d.built == 2 and "in the doorway" in json.dumps(s.asked[2]["steps"][-1]), s.asked[-1]["steps"])

# --- knowing when it is finished --------------------------------------------------------------------------------------------------
plant = {"do": "put", "name": "plant", "thing": "plant", "at": [6, 4]}
d, s = make("add a plant", steps(plant), done("Added."), on={"world": 1, "name": "Cafe", "steps": [SITE, ROOM]})
ok("the model is shown what it has already done for a change", s.asked[1]["steps"][0]["done"] == [plant] and d.state == "done", s.asked[1]["steps"])
d, s = make("a cafe", steps(SITE, ROOM, name="Cafe"), done("Made."))
ok("... and a whole new world is not told twice", "done" not in s.asked[1]["steps"][0], s.asked[1]["steps"][0].keys())
more = [steps({"do": "put", "thing": "plant", "at": [1 + i % 6, 2 + i // 6]}) for i in range(9)]
d, s = make("a cafe with plants", steps(SITE, ROOM, name="Cafe"), *more, budget={"thoughts": 4})
ok("a new world that stands when the tries run out is given, and says so", d.state == "done" and d.unfinished and d.answer.startswith("This is as far as I got") and d.description is not None, d.answer)
d, s = make("add plants", *more, on={"world": 1, "name": "Cafe", "steps": [SITE, ROOM]}, budget={"thoughts": 4})
ok("a change that was not finished is not", d.state == "failed" and not d.unfinished, d.answer)
d, s = make("a cafe", steps(SITE, ROOM, name="Cafe"), {"next": {"report": "failed", "answer": "I cannot."}})
ok("nor is a world the model itself gave up", d.state == "failed" and d.answer == "I cannot.", d.answer)

# --- the prompt says what the builder does ------------------------------------------------------------------------------------
said = set(re.findall(r'"do": "(\w+)"', designer.SYSTEM))
ok("the prompt names every building step and no other", said == set(build.STEPS) | set(build.EDITS), said ^ (set(build.STEPS) | set(build.EDITS)))
for m in re.finditer(r'\{"do": "(\w+)"([^\n]*)', designer.SYSTEM.replace(designer.EXAMPLE, "")):
    known = set.union(*map(set, {**build.STEPS, **build.EDITS}[m[1]])) | {"do"}
    fields = set(re.findall(r'"(\w+)"\??:', m[0].split("}   {")[0]))
    if m[1] == "put":
        fields |= {"in", "against", "along", "beside", "side", "at"}
    ok(f"... and the fields of {m[1]} are the builder's", fields - known <= {"south", "field"}, fields - known)
ok("the catalogue it is given is the builder's", set(designer.CATALOGUE["things"]) == set(THINGS) and set(designer.CATALOGUE["colours"]) == set(COLOURS))

print(f"{'FAIL' if failures else 'PASS'} test_designer: {len(failures)} failed" + (f": {failures}" if failures else ""))
sys.exit(1 if failures else 0)
