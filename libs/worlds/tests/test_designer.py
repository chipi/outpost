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
ok("a step that cannot be is refused by its number and reason, and none of the build is kept", s.asked[1]["world"] is None and s.asked[1]["steps"][0]["result"]["reason"].startswith("step 3 (put):"), s.asked[1]["steps"])
ok("... the model sees what it had asked for, and corrects it", s.asked[1]["steps"][0]["asked"]["steps"][2] == bad and d.state == "done" and d.built == 1)
d, s = make("a cafe", *[steps(SITE, ROOM, bad, name="Cafe")] * 9)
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
ok("a name that is not there is refused with the names that are", "fridge 1" in s.asked[1]["steps"][0]["result"]["reason"] and d.state == "failed", s.asked[1]["steps"])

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
        ok(f"an answer such as {str(odd)[:60]} ends in words, never in a crash", d.state == "failed" or d.description["name"] == "../../etc", d.to_json())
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

# --- the prompt says what the builder does ------------------------------------------------------------------------------------
said = set(re.findall(r'"do": "(\w+)"', designer.SYSTEM))
ok("the prompt names every building step and no other", said == set(build.STEPS) | set(build.EDITS), said ^ (set(build.STEPS) | set(build.EDITS)))
for m in re.finditer(r'\{"do": "(\w+)"([^\n]*)', designer.SYSTEM.replace(designer.EXAMPLE, "")):
    known = set.union(*map(set, {**build.STEPS, **build.EDITS}[m[1]])) | {"do"}
    fields = set(re.findall(r'"(\w+)"\??:', m[0].split("}   {")[0]))
    ok(f"... and the fields of {m[1]} are the builder's", fields - known <= {"south", "field"}, fields - known)
ok("the catalogue it is given is the builder's", set(designer.CATALOGUE["things"]) == set(THINGS) and set(designer.CATALOGUE["colours"]) == set(COLOURS))

print(f"{'FAIL' if failures else 'PASS'} test_designer: {len(failures)} failed" + (f": {failures}" if failures else ""))
sys.exit(1 if failures else 0)
