"""Building steps to a world, what is refused, and what a robot can do in it (RFC-0063 W2). No simulator, no model.
Run: cd libs/worlds && uv run python tests/test_worlds.py"""

import json
import math
import random
import sys
import tempfile
from pathlib import Path

from runfile import scenefile
from runfile.profile import load_profile
from worlds import build, catalogue, check, cli

REPO = Path(__file__).resolve().parents[3]
failures = []


def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:240]}]" if detail != "" else ""))
    if not cond:
        failures.append(name)


def refused(name, steps, words, base=None):
    try:
        build.apply(base or ROOM, steps)
    except build.StepError as exc:
        ok(name, words in str(exc), exc)
    else:
        ok(name, False, "it was built")


def world(*steps, name="Test"):
    return {"world": 1, "name": name, "steps": [{"do": "site", "size": [6, 5], "start": [1, 1, 0]}, *steps]}


ROBOT = check.robot_of(load_profile(REPO / "robots/nxt-shooterbot/profile.json", "sim"))
ROOM = world({"do": "room", "name": "Room", "rect": [0, 6, 0, 5]}, {"do": "put", "thing": "sofa", "at": [3, 3]})

# --- the examples -----------------------------------------------------------------------------------------------------
WANT = {"family-flat": (1.0, True), "childs-room": (1.0, True), "two-storey-house": (1.0, False), "office": (1.0, True), "warehouse": (1.0, True), "stadium": (None, False), "park": (1.0, True),
        "hilly-field": (None, False), "maze": (1.0, True), "shut-in-room": (0.54, False), "showroom-shapes": (1.0, True), "showroom-things": (1.0, True)}
got = {p.stem for p in cli.EXAMPLES.glob("*.json")}
ok("the twelve example worlds are there", got == set(WANT), got ^ set(WANT))
for name, (reach, missions) in WANT.items():
    d = cli.read(name)
    scene, facts = build.build(d), check.check(d, ROBOT)
    ok(f"{name}: builds the same twice", build.canonical(scene) == build.canonical(build.build(json.loads(json.dumps(d)))))
    ok(f"{name}: the robot's reach, and whether it is for missions", facts["missions"] is missions and (facts["reach"] is None if reach is None else abs(facts["reach"] - reach) < 0.02), facts)
    if name == "hilly-field":
        try:
            scenefile.from_dict(scene)
            ok("hills: a reader of flat worlds refuses it", False)
        except scenefile.SceneError as exc:
            ok("hills: a reader of flat worlds refuses it", "scene_version" in str(exc), exc)
    else:
        ok(f"{name}: today's reader takes the world file", scenefile.from_dict(scene).start_for("nxt-shooterbot") == tuple(scene["starts"]["default"]))
flat = build.build(cli.read("family-flat"))
ok("the flat's rooms can be asked for by name", scenefile.from_dict(flat).room_area("Kitchen") == 13.5 and {"Hall", "Bathroom"} <= {r["name"] for r in flat["rooms"]})
kid = check.check(cli.read("childs-room"), ROBOT)
ok("the messy room: free on the map, and much less with what is not on it", kid["reach_with_surprises"] < 0.5 < kid["reach"] and any("not on its map" in n for n in kid["notes"]), kid)
ok("no two solid things of the examples stand inside each other", not [
    (a["name"], b["name"]) for n in ("family-flat", "childs-room", "office", "warehouse", "park") for s in [build.build(cli.read(n))]
    for i, a in enumerate(s["boxes"]) for b in s["boxes"][i + 1:] if a["name"].split("/")[0] != b["name"].split("/")[0] and "wall" not in a["name"] + b["name"] and build.overlap(a, b, build.TOUCH)])

# --- overlap, against points thrown at random ------------------------------------------------------------------------------
rng = random.Random(3)


def holds(b, x, y, z):
    dx, dy, c, s = x - b["cx"], y - b["cy"], math.cos(b["yaw"]), math.sin(b["yaw"])
    return abs(dx * c + dy * s) < b["hx"] and abs(dy * c - dx * s) < b["hy"] and b["z0"] < z < b["z1"]


wrong, hits = [], 0
for _ in range(300):
    a, b = ({"cx": rng.uniform(-1, 1), "cy": rng.uniform(-1, 1), "hx": rng.uniform(.1, .8), "hy": rng.uniform(.1, .8), "z0": (z := rng.uniform(0, 1)), "z1": z + rng.uniform(.2, 1), "yaw": rng.uniform(0, 6)} for _ in range(2))
    seen = any(holds(a, *p) and holds(b, *p) for p in ((rng.uniform(-2, 2), rng.uniform(-2, 2), rng.uniform(0, 2)) for _ in range(3000)))
    hits += seen
    if seen and not build.overlap(a, b):
        wrong.append((a, b))
ok("a point inside both boxes means they overlap", not wrong and hits > 60, f"{hits} of 300 pairs shared a point")
b0 = {"cx": 0, "cy": 0, "hx": .5, "hy": .5, "z0": 0, "z1": 1, "yaw": 0}
ok("side by side, on top, and corner to corner do not", not any(build.overlap(b0, {**b0, **q}) for q in ({"cx": 1.0}, {"z0": 1, "z1": 2}, {"cx": 1.15, "cy": 1.15, "yaw": math.pi / 4})))

# --- what is refused, in words ----------------------------------------------------------------------------------------------
refused("a thing inside another", [{"do": "put", "thing": "table", "at": [3, 3]}], "would stand inside sofa 1")
refused("a thing inside a wall", [{"do": "put", "thing": "chair", "at": [0.2, 2]}], "would stand inside Room west wall")
refused("a grid of too many things", [{"do": "grid", "thing": "toy", "from": [1, 1], "step": [0.1, 0.1], "count": [100, 100]}], "it can be 1000")
refused("a thing outside", [{"do": "put", "thing": "table", "at": [9, 2]}], "outside the world")
refused("a thing nobody made", [{"do": "put", "thing": "piano", "at": [1, 4]}], "no 'piano' in the catalogue")
# --- where a thing stands, worked out from a wall or from another thing ---
from worlds.catalogue import THINGS  # noqa: E402
R8 = {"world": 1, "name": "Test", "steps": [{"do": "site", "size": [8, 6], "start": [4, 1, 90]}, {"do": "room", "name": "R", "rect": [0, 8, 0, 6]}]}
bad = []
for t in THINGS:
    if t in ("light mast", "goal"):
        continue            # as wide as the room or higher than its sky: they stand outside
    for side in build.SIDES:
        for along in ({}, {"along": 0}, {"along": 99}):
            try:
                build.apply(R8, [{"do": "put", "thing": t, "in": "R", "against": side, **along}])
            except build.StepError as exc:
                bad.append((t, side, along, str(exc)))
ok("everything stands against every side, in the middle and in both corners, clear of the walls", not bad, bad[:3])
four = build.apply(R8, [{"do": "put", "name": "T", "thing": "table", "at": [4, 3.5]}, *({"do": "put", "name": f"c-{q}", "thing": "chair", "beside": "T", "side": q} for q in build.SIDES)])
backs = {b["name"][2:-2]: b for b in build.build(four)["boxes"] if b["name"].startswith("c-") and b["name"].endswith("/5")}
table = [b for b in build.build(four)["boxes"] if b["name"].startswith("T/")][0]
ok("four chairs round a table face it: each back is farther out than the table's edge", len(backs) == 4 and all(math.hypot(b["cx"] - table["cx"], b["cy"] - table["cy"]) > 0.75 for b in backs.values()), backs)
red = build.build(build.apply(R8, [{"do": "put", "thing": "chair", "at": [4, 3], "colour": "red"}, {"do": "paint", "colour": "tile", "in": "R"}]))
ok("a colour goes on the thing, and paint on a room's whole floor", [b["colour"] for b in red["boxes"] if b["name"].startswith("chair")][0][0] == 0.8 and red["markings"][0]["hx"] * red["markings"][0]["hy"] == 12, red["markings"])
refused("nowhere to stand", [{"do": "put", "thing": "table"}], "where it stands is one of")
refused("two places at once", [{"do": "put", "thing": "table", "at": [1, 1], "in": "Room", "against": "north"}], "where it stands is one of")
refused("a wall of a room that is not there", [{"do": "put", "thing": "table", "in": "Attic", "against": "north"}], "no room 'Attic'")
refused("beside nothing", [{"do": "put", "thing": "chair", "beside": "table 9", "side": "north"}], "no thing 'table 9'")
refused("a side that is none", [{"do": "put", "thing": "table", "in": "Room", "against": "up"}], "a side is")
refused("against a wall, at an angle", [{"do": "put", "thing": "table", "in": "Room", "against": "north", "turn": 30}], "turn is 0, 90")
refused("a colour nobody has", [{"do": "put", "thing": "table", "at": [2, 2], "colour": "plaid"}], "plaid")
refused("a step nobody made", [{"do": "explode"}], "there is no such step")
refused("a field that is missing", [{"do": "wall", "from": [1, 4]}], "missing: to")
refused("a field nobody knows", [{"do": "put", "thing": "table", "at": [1, 4], "size": 3}], "not known: size")
refused("a doorway wider than its wall", [{"do": "wall", "from": [0, 1], "to": [1, 1], "doors": [[0.5, 2]]}], "does not fit")
refused("two doorways that overlap", [{"do": "wall", "from": [0, 1], "to": [5, 1], "doors": [[1, 1], [1.5, 1]]}], "overlap")
refused("more things than there is room for", [{"do": "scatter", "things": ["toy"], "count": 400, "in": [1, 2, 1, 2], "seed": 1}], "there is room for only")
refused("not a number", [{"do": "put", "thing": "table", "at": [1, float("nan")]}], "is a number")
refused("true is not a number", [{"do": "put", "thing": "table", "at": [1, True]}], "is a number")
refused("a name used twice", [{"do": "put", "thing": "table", "at": [1, 4], "name": "sofa 1"}], "used already")
refused("a thing of parts that stand apart cannot be a surprise", [{"do": "put", "thing": "table", "at": [1.5, 4], "known": False}], "cannot be a surprise yet")
refused("the second step that was asked for is the one named", [{"do": "put", "thing": "plant", "at": [5, 4]}, {"do": "put", "thing": "table", "at": [3, 3]}], "step 2 (put)")
for junk in (None, 3, [], {"do": 4}, {"do": ["put"]}, {"do": "put", "thing": ["sofa"], "at": [1, 4]}, {"do": "put", "thing": "sofa", "at": "here"}, {"do": "scatter", "things": "toy", "count": 2, "in": [1, 2, 1, 2], "seed": 0},
             {"do": "room", "rect": [0, 1, 0, 1], "doors": [1]}, {"do": "maze", "cells": 3, "cell": 1, "seed": 0}, {"do": "paint", "colour": {}, "rect": [0, 1, 0, 1]}, {"do": "change", "name": "Room", "set": 4},
             {"do": "wall", "from": [0, 1], "to": [4, 1], "doors": 5}, {"do": "wall", "from": [0, 1], "to": [4, 1], "name": 7}, {"do": "grid", "thing": "toy", "from": [1, 1], "step": [1, 1], "count": [2, "x"]}):
    try:
        build.apply(ROOM, [junk])
        ok(f"junk from a model is refused: {junk!r}", False)
    except build.StepError as exc:
        ok(f"junk from a model is refused: {junk!r}"[:90], True, exc)

# --- changing a world --------------------------------------------------------------------------------------------------------
before = json.dumps(ROOM)
two = build.apply(ROOM, [{"do": "change", "name": "sofa 1", "set": {"at": [4, 3]}}, {"do": "put", "thing": "table", "at": [1.5, 3.5]}])
ok("a change edits the step it names, and the description stays a list of what is there", [s.get("name") for s in two["steps"]] == [None, "Room", "sofa 1", "table 1"] and two["steps"][2]["at"] == [4, 3], two["steps"])
ok("the world before is not touched", json.dumps(ROOM) == before)
ok("remove takes it out", len(build.apply(two, [{"do": "remove", "name": "table 1"}])["steps"]) == 3)
refused("all or none: one bad step and nothing is built", [{"do": "remove", "name": "sofa 1"}, {"do": "put", "thing": "piano", "at": [1, 1]}], "step 2")
refused("a change that would put it in a wall, in the words of the change", [{"do": "change", "name": "sofa 1", "set": {"at": [0.3, 3]}}], "step 1 (change)")
refused("nothing of that name", [{"do": "remove", "name": "lamp"}], "there are site, Room, sofa 1")
refused("the site stays", [{"do": "remove", "name": "site"}], "cannot be removed")
wide = build.apply(cli.read("shut-in-room"), [{"do": "change", "name": "Left room", "set": {"doors": {"east": [[1, 1]]}}}])
ok("a door between the two rooms, and the robot reaches all of it", check.check(wide, ROBOT)["reach"] > 0.98, check.check(wide, ROBOT))
narrow = check.check(build.apply(cli.read("shut-in-room"), [{"do": "change", "name": "Left room", "set": {"doors": {"east": [[1, 0.25]]}}}]), ROBOT)
ok("a doorway the robot cannot take is said", any("too narrow" in n for n in narrow["notes"]) and narrow["reach"] < 0.6, narrow["notes"])

# --- a world is written around the robot's start --------------------------------------------------------------------------------
turned = {t: build.build({"world": 1, "name": "T", "steps": [{"do": "site", "size": [6, 5], "start": [1, 2, t]}, {"do": "room", "name": "Den", "rect": [0, 2.5, 0, 5]}, {"do": "put", "thing": "sofa", "at": [4, 2]},
                                                              {"do": "put", "thing": "toy", "at": [1, 4]}, {"do": "paint", "colour": "red", "rect": [4, 6, 3, 5]}]}) for t in (0, 90, 180, 270)}
front = {t: next((b["cx"], b["cy"]) for b in w["boxes"] if b["name"].startswith("sofa")) for t, w in turned.items()}
ok("the sofa 3 m to the east is ahead, right, behind, left as the robot starts facing 0, 90, 180, 270", all(
    math.dist(front[t], front[0]) == 0 if t == 0 else math.dist(front[t], (front[0][0] * math.cos(-math.radians(t)) - front[0][1] * math.sin(-math.radians(t)), front[0][0] * math.sin(-math.radians(t)) + front[0][1] * math.cos(-math.radians(t)))) < 1e-3
    for t in front), front)
for t, w in turned.items():
    s_ = scenefile.from_dict(w)
    b = w["bounds"]
    ok(f"facing {t}: rooms, bounds and things stay together", s_.room_area("Den") == 12.5 and round((b[1] - b[0]) * (b[3] - b[2]), 6) == 30 and s_.room_of((0, 0)) == "Den" and
       s_.room_of((w["objects"][0]["pose"]["x"], w["objects"][0]["pose"]["y"])) == "Den" and round(math.hypot(w["objects"][0]["pose"]["x"], w["objects"][0]["pose"]["y"]), 3) == 2.0)
ok("the reach is the same whichever way it starts", len({check.check({"world": 1, "name": "T", "steps": [{"do": "site", "size": [6, 5], "start": [1, 2, t]}, {"do": "room", "rect": [0, 6, 0, 5]}]}, ROBOT)["missions"] for t in (0, 90, 180, 270)}) == 1)
refused("a start at a slant would put every room at a slant", [{"do": "change", "name": "site", "set": {"start": [1, 1, 45]}}], "0, 90, 180 or 270")
refused("a step cannot be called what the ground is called", [{"do": "put", "thing": "plant", "at": [5, 4], "name": "floor"}], "another name")

# --- a showroom: things a camera can tell apart -------------------------------------------------------------------------------
for name in ("showroom-shapes", "showroom-things"):
    room = build.build(cli.read(name))
    kinds = [o["kind"] for o in room["objects"]]
    ok(f"{name}: ten things to find, each of its own kind, none nearer than a metre to another", len(kinds) == len(set(kinds)) == 10
       and min(math.dist((a["pose"]["x"], a["pose"]["y"]), (b["pose"]["x"], b["pose"]["y"])) for i, a in enumerate(room["objects"]) for b in room["objects"][:i]) > 1.0, kinds)
ok("a ball is round, and a mug has a handle", [p["shape"] for p in next(o for o in room["objects"] if o["kind"] == "red_ball")["parts"]] == ["ball"] and len(next(o for o in room["objects"] if o["kind"] == "red_mug")["parts"]) == 5)

# --- known, surprises, markings ---------------------------------------------------------------------------------------------
s = build.build(build.apply(ROOM, [{"do": "put", "thing": "toy", "at": [1, 4]}, {"do": "put", "thing": "toy", "at": [2, 4], "known": True}, {"do": "paint", "colour": "red", "rect": [0, 6, 0, 5]}]))
ok("a toy is a surprise unless the step says it is known", [o["label"] for o in s["objects"]] == ["toy 1"] and any(b["name"].startswith("toy 2/") for b in s["boxes"]))
cubes = build.build(build.apply(ROOM, [{"do": "put", "thing": "cube", "at": [1, 4], "colour": "red", "name": "red cube"}, {"do": "scatter", "things": ["cube"], "count": 2, "in": [2, 4, 3, 4], "seed": 1}]))
ok("a cube is named by its colour, as a robot's camera is asked for it, and one with no colour is only a cube", sorted(o["kind"] for o in cubes["objects"]) == ["cube", "cube", "red_cube"]
   and next(o for o in cubes["objects"] if o["kind"] == "red_cube")["size_m"] == [0.1, 0.1, 0.1], [(o["kind"], o["size_m"]) for o in cubes["objects"]])
ok("paint is no obstacle: it is in a list of its own", len(s["markings"]) == 1 and not any("paint" in b["name"] for b in s["boxes"]))
ok("a start inside something is said", "too close" in check.check(world({"do": "put", "thing": "pillar", "at": [1, 1]}), ROBOT)["notes"][0])
cells = build.build({"world": 1, "name": "M", "steps": [{"do": "site", "size": [16, 16], "start": [.4, .4, 0]}, {"do": "maze", "cells": [20, 20], "cell": .8, "seed": 5}]})
ok("another seed, another maze", cells["boxes"] != build.build({"world": 1, "name": "M", "steps": [{"do": "site", "size": [16, 16], "start": [.4, .4, 0]}, {"do": "maze", "cells": [20, 20], "cell": .8, "seed": 6}]})["boxes"])
for seed in range(5):
    m = {"world": 1, "name": "M", "steps": [{"do": "site", "size": [8, 8], "start": [.4, .4, 0]}, {"do": "maze", "cells": [10, 10], "cell": .8, "seed": seed}]}
    ok(f"maze {seed}: every corner can be reached", check.check(m, ROBOT)["reach"] > 0.999)
for name, t in catalogue.THINGS.items():
    big = {"world": 1, "name": "One", "steps": [{"do": "site", "size": [20, 20], "start": [1, 1, 0]}, {"do": "put", "thing": name, "at": [10, 10], "turn": 30}]}
    if not build.build(big):
        ok(f"{name} stands", False)
kinds = set(json.loads((REPO / "libs/worldmodel/src/worldmodel/kinds.json").read_text())["kinds"])
ok("a kind the catalogue names is one the robot's map knows", {t["kind"] for t in catalogue.THINGS.values()} - {None} <= kinds, {t["kind"] for t in catalogue.THINGS.values()} - {None} - kinds)

# --- the command ------------------------------------------------------------------------------------------------------------
out = Path(tempfile.mkdtemp(prefix="worlds-"))
ok("build writes the world, its steps and a plan", cli.main(["build", "maze", "--out", str(out)]) == 0 and {p.name for p in out.iterdir()} == {"scene.json", "world.json", "plan.svg"})
ok("a world that is not there is an error, not a trace", cli.main(["build", "nowhere"]) == 2)

print(f"{'FAIL' if failures else 'PASS'}: {len(failures)} failed" + (f": {failures}" if failures else ""))
sys.exit(1 if failures else 0)
