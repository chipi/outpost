"""A scene's `objects` (the slow loop's (c), agreed with the computer vision session, 2026-12-26): each {id, kind, label, colour [r, g, b, a], pose {x, y, yaw}, size_m [x, y, z]},
read and checked by runfile.scenefile.objects_of, the one reader of the shape. A scene without objects is as it was; scenes/apartment-objects is the apartment with four coloured cubes.
Run: cd libs/runfile && uv run python tests/test_scene_objects.py"""

import copy
from pathlib import Path

from helpers import Checks
from runfile import profile, scenefile

REPO = Path(__file__).resolve().parents[3]
check = Checks("SCENE OBJECTS")
CUBE = {"id": "red-cube", "kind": "cube", "label": "red cube", "colour": [0.9, 0.05, 0.05, 1.0], "pose": {"x": 0.5, "y": 0.5, "yaw": 0.3}, "size_m": [0.1, 0.1, 0.1]}
BASE = copy.deepcopy(scenefile.load("open-floor").raw)


def with_objects(objs):
    raw = copy.deepcopy(BASE)
    raw["objects"] = objs
    return raw


def refused(objs):
    try:
        scenefile.from_dict(with_objects(objs))
    except scenefile.SceneError as e:
        return str(e)
    return None


check("a scene with no `objects` has none, and loads as it did", scenefile.objects_of(BASE) == [] and scenefile.from_dict(BASE).id == "open-floor")
check("one with a red cube loads, and objects_of gives it back as written", scenefile.objects_of(with_objects([CUBE])) == [CUBE] and refused([CUBE]) is None)
check("an empty list is a scene with none", refused([]) is None)
check("objects must be a list", "list" in (refused({"a": 1}) or ""))
for what, bad in (("a field missing", {k: v for k, v in CUBE.items() if k != "label"}), ("a field of its own", {**CUBE, "mass": 1}), ("an empty id", {**CUBE, "id": ""}),
                  ("an id with a slash (the geom is obj/<id>)", {**CUBE, "id": "a/b"}), ("a colour of three", {**CUBE, "colour": [1, 0, 0]}), ("a colour above 1", {**CUBE, "colour": [2, 0, 0, 1]}),
                  ("a pose with no yaw", {**CUBE, "pose": {"x": 0, "y": 0}}), ("a pose with a text", {**CUBE, "pose": {"x": "0", "y": 0, "yaw": 0}}), ("a size of two", {**CUBE, "size_m": [0.1, 0.1]}),
                  ("a size of 0", {**CUBE, "size_m": [0.1, 0.0, 0.1]}), ("a boolean for a number", {**CUBE, "size_m": [True, 0.1, 0.1]}), ("a pose outside the bounds", {**CUBE, "pose": {"x": 99, "y": 0, "yaw": 0}})):
    check(f"refused, naming the object: {what}", refused([bad]) is not None and ("red-cube" in refused([bad]) or repr(bad["id"]) in refused([bad]) or "object ''" in refused([bad])), refused([bad]))
check("an id used twice is refused", "once" in (refused([CUBE, CUBE]) or ""))

apt = scenefile.load("apartment-objects")
objs = scenefile.objects_of(apt.raw)
check("scenes/apartment-objects is the apartment with four coloured cubes of four colours, 0.1 m each, on the floor inside the bounds",
      len(objs) == 4 and len({tuple(o["colour"]) for o in objs}) == 4 and all(o["kind"] == o["label"].replace(" ", "_") and o["size_m"] == [0.1, 0.1, 0.1] for o in objs), [o["id"] for o in objs])
sensors = profile.load_profile(REPO / "robots" / "ev3-base-oak" / "profile.json", "sim").data["sensors"]
vocabulary = next(e for i, e in sensors.items() if e.get("kind", i) == "perception")["vocabulary"]
check("ev3-base-oak is asked for exactly the scene's kinds, one per colour, and no kind or alias is the plain `cube` (RFC-0058 D3)",
      set(vocabulary) == {o["kind"] for o in objs} and not any("cube" in (k, *row.get("aliases", ())) for k, row in vocabulary.items()), vocabulary)
plain = scenefile.load("apartment")
check("... and its walls and furniture are the apartment's, box for box", apt.raw["boxes"] == plain.raw["boxes"] and apt.raw["rooms"] == plain.raw["rooms"] and apt.raw["starts"] == plain.raw["starts"]
      and apt.raw["hazards"] == plain.raw["hazards"] and apt.id == "apartment-objects")
free = lambda o, b: max(abs(o["pose"]["x"] - b["cx"]) - b["hx"], abs(o["pose"]["y"] - b["cy"]) - b["hy"]) > 0.1      # noqa: E731  clear of the box's footprint by more than the cube's half size
check("no cube stands in a wall or a piece of furniture (above the floor), nor over the stairwell",
      all(free(o, b) for o in objs for b in apt.raw["boxes"] if b["z1"] > 0)
      and not any(h["x0"] - 0.1 < o["pose"]["x"] < h["x1"] + 0.1 and h["y0"] - 0.1 < o["pose"]["y"] < h["y1"] + 0.1 for o in objs for h in apt.raw["hazards"]))
check("scenes/open-floor has no box and no object, for the payload check to drive in", scenefile.load("open-floor").raw["boxes"] == [] and scenefile.objects_of(scenefile.load("open-floor").raw) == [])
check.done()
