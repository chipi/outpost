"""What a model sent, made to stand (worlds.fit): right steps untouched, wrong ones put right or left out, and every one of them told."""
import json
import sys
from pathlib import Path

LIBS = Path(__file__).resolve().parents[2]
for lib in ("worlds", "runfile", "navcore", "harness", "worldmodel", "gate"):
    sys.path.insert(0, str(LIBS / lib / "src"))
from worlds import build, cli, designer, fit  # noqa: E402

failures = []


def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))
    if not cond:
        failures.append(name)


SITE = {"do": "site", "size": [8, 6], "start": [4, 1, 90]}
ROOM = {"do": "room", "name": "Cafe", "rect": [0, 8, 0, 6], "doors": {"south": [[4, 1.0]]}}


def one(*steps, on=None):
    d, fixed, left = fit.fit(on, "Cafe", list(steps))
    build.build(d)
    return d, fixed, left


def last(*steps):
    d, fixed, left = one(SITE, ROOM, *steps)
    return d["steps"][-1], fixed, left


for name in cli.examples() if hasattr(cli, "examples") else ("family-flat",):
    w = cli.read(name)
    d, fixed, left = fit.fit(None, w["name"], w["steps"])
    ok(f"the example {name} comes out as it went in", d["steps"] == build.named(w["steps"]) and not fixed and not left, (fixed[:3], left[:3]))
w = json.loads(designer.EXAMPLE)["next"]["inputs"]
d, fixed, left = fit.fit(None, w["name"], w["steps"])
ok("so does the example the model is shown", d["steps"] == build.named(w["steps"]) and not fixed and not left, (fixed, left))

s, fixed, left = last({"do": "put", "thing": "sofa", "at": [2, 3], "in": "Cafe"})
ok("a place given twice: the numbers are taken", s["at"] == [2, 3] and "in" not in s and not left, s)
s, fixed, left = last({"do": "put", "thing": "sofa", "at": [2, 3]}, {"do": "put", "thing": "table", "at": [2, 3]})
ok("a thing inside another is moved to a free place near it, and told", s["thing"] == "table" and "moved" in fixed[0] and "sofa 1" in fixed[0] and not left, (s, fixed))
s, fixed, left = last(*[{"do": "put", "thing": "wardrobe", "in": "Cafe", "against": "north", "along": 2}] * 2)
ok("one against a taken place moves along its wall", s["at"][1] > 5 and "moved" in fixed[0], (s, fixed))
s, fixed, left = last({"do": "put", "thing": "dragon", "at": [2, 3]})
ok("what is not in the catalogue is left out, and the rest stands", s["name"] == "Cafe" and "dragon" in left[0], left)
s, fixed, left = last({"do": "put", "thing": "sofa", "at": [2, 3], "colour": "soft blue"})
ok("a colour is taken as the nearest there is, and told", s["colour"] == "blue" and "soft blue" in fixed[0], (s, fixed))
s, fixed, left = last({"do": "put", "thing": "table", "at": [2, 3]}, {"do": "put", "thing": "chair", "beside": "table", "side": "south"})
ok("beside a thing named by its kind", s["beside"] == "table 1" and not left, (s, left))
d, fixed, left = one(SITE, ROOM, {"do": "paint", "colour": "sand", "line": [1, 1, 5, 4, 7, 5], "wide": 1})
ok("a line through three points is two lines", [q["line"] for q in d["steps"][2:]] == [[1, 1, 5, 4], [5, 4, 7, 5]], d["steps"])
s, fixed, left = last({"do": "put", "thing": "sofa", "at": [2, 3]}, {"do": "grid", "thing": "chair", "from": [1, 3], "step": [1, 1], "count": [6, 1]})
ok("a grid leaves free the places where one cannot stand", s["without"] and build.count(s) == 6 - len(s["without"]) >= 3 and "left out" in fixed[-1], (s, fixed))
s, fixed, left = last({"do": "grid", "thing": "table", "from": [1.5, 2.5], "step": [0.3, 0], "count": [3, 1]})
ok("a grid closer than its things are wide is set apart", build.count(s) == 3 and s["step"][0] > 0.3, (s, fixed))
s, fixed, left = last({"do": "scatter", "things": ["toy"], "count": 400, "in": "Cafe", "seed": 1, "apart": 1})
ok("more scattered than there is room for: as many as there is", 5 < s["count"] < 400 and "no room for more" in fixed[-1], (s, fixed))
d, fixed, left = one(SITE, {**ROOM, "rect": [0, 9, 0, 6], "doors": {"south": [[8.9, 1.0]], "up": [[1, 1]]}})
ok("a room stays in the world, and its doorway in its wall", d["steps"][1]["rect"] == [0, 8, 0, 6] and d["steps"][1]["doors"] == {"south": [[7.5, 1.0]]}, (d["steps"][1], fixed))
d, fixed, left = one({**SITE, "ground": "lava", "start": [4, 1, 80]}, ROOM)
ok("a ground and a start that cannot be", d["steps"][0]["ground"] == "floor" and d["steps"][0]["start"] == [4, 1, 90] and len(fixed) == 2, (d["steps"][0], fixed))
d, fixed, left = one(SITE, ROOM, {"do": "put", "thing": "sofa", "at": [4, 1]})
ok("the robot does not start inside a thing", d["steps"][0]["start"] != SITE["start"] and any("the robot starts at" in q for q in fixed), (d["steps"][0], fixed))

d, fixed, left = one(SITE, ROOM, {"do": "paint", "colour": "blue", "rect": [3, 2, 5, 4]}, {"do": "scatter", "things": ["toy"], "count": 3, "in": [1, 1, 7, 5], "seed": 1})
ok("a rect given as two corners is put in our order, and told", d["steps"][2]["rect"] == [3, 5, 2, 4] and d["steps"][3]["in"] == [1, 7, 1, 5] and len(fixed) == 2, (d["steps"][2:], fixed))
d, fixed, left = fit.fit(None, "Hall", [{"do": "site", "size": [30, 30]}, {"do": "room", "name": "Hall", "rect": [0, 30, 0, 30]}, *[{"do": "put", "thing": "wardrobe", "in": "Hall", "against": "north", "along": 15}] * 12])
ok("a thing is never moved further than said", len(fixed) > 5 and all(float(q.split("moved ")[1].split(" m")[0]) <= fit.NEAR_M + 0.01 for q in fixed), (fixed, left))

base = one(SITE, ROOM, {"do": "put", "name": "bed", "thing": "bed", "at": [2, 3]}, {"do": "put", "name": "desk", "thing": "desk", "at": [6, 3]})[0]
kept = json.dumps(base)
d, fixed, left = one({"do": "change", "name": "bed", "set": {"thing": "dragon"}}, {"do": "remove", "name": "desk"}, on=base)
ok("a change that cannot be leaves what was there, and the others are made", [q.get("name") for q in d["steps"]] == [None, "Cafe", "bed"] and d["steps"][2]["thing"] == "bed" and "stays as it was" in left[0], (d["steps"], left))
ok("the world it was given is not written on", json.dumps(base) == kept)
for bad in ({"do": "put", "thing": "piano", "at": [4, 4]}, {"do": "remove", "name": "piano"}, {"do": "change", "name": "bed", "set": {"thing": "dragon"}}, {"do": "change", "name": "bed", "set": {"at": [2, 3]}}):
    try:
        one(bad, on=base)
        ok(f"a change of which nothing can be made is refused: {bad}", False)
    except ValueError as exc:
        ok(f"a change of which nothing can be made is refused: {bad}", "nothing" in str(exc), exc)
d, fixed, left = one({"do": "change", "name": "bed", "set": {"in": "Cafe", "against": "north"}}, on=base)
ok("a new place takes the place of the old one", "at" not in d["steps"][2] and d["steps"][2]["against"] == "north" and not left, d["steps"][2])
a, b = (json.dumps(fit.fit(None, "x", [SITE, ROOM, *[{"do": "put", "thing": "table", "at": [4, 3]}] * 5])) for _ in range(2))
ok("the same steps give the same world", a == b)
for bad in ([], "x", [5], [ROOM], [{**SITE, "size": [0, 1]}], [None]):
    try:
        fit.fit(None, "x", bad)
        ok(f"no world can be made of {bad}", False)
    except ValueError:
        ok(f"no world can be made of {bad}", True)
odd = [None, 5, {}, {"do": "fly"}, {"do": "put"}, {"do": "put", "thing": 5, "at": "x"}, {"do": "put", "thing": "sofa", "at": [float("inf"), 1]}, {"do": "put", "thing": "sofa", "in": "Nowhere", "against": "north"},
       {"do": "grid", "thing": "sofa", "from": 1, "step": 2, "count": 3}, {"do": "grid", "thing": "sofa", "from": [1, 1], "step": [0, 0], "count": ["a", 1]}, {"do": "scatter", "things": 5, "count": 1, "in": [0, 1, 0, 1], "seed": 1},
       {"do": "paint", "colour": 7}, {"do": "paint", "colour": "red", "line": ["a"] * 6}, {"do": "room", "rect": "x"}, {"do": "room", "name": "R", "rect": [1, 2, 1, 2], "doors": {"south": 5}}, {"do": "hills", "high": 0, "wide": 1, "seed": 1},
       {"do": "stairs", "from": [1, 1], "count": 10**9}, {"do": "put", "thing": "sofa", "beside": ["x"], "side": 4}, {"do": "put", "name": 5, "thing": "chair", "at": [2, 4]}, SITE]
d, fixed, left = one(SITE, ROOM, *odd)
ok("nothing a model can send breaks it", len(left) >= 14, left)

print(f"{'FAIL' if failures else 'PASS'} test_fit: {len(failures)} failed" + (f": {failures}" if failures else ""))
sys.exit(1 if failures else 0)
