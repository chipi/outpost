"""The referee's after-the-goal check of a `go_to_object` through perception (RFC-0058 section 9; outpost_runner.goalcheck): a hand-made truth log and scene whose distances are KNOWN. It says which
object the robot really stands at, how far and facing what, and how wrong the navigator's own idea of the object's place was; it sets no threshold and changes no verdict.
Run: cd libs/runner && uv run python tests/test_goal_check.py"""

import json
import math
import sys

from outpost_runner import goalcheck, hostsession
from runfile.truthcopy import TruthLog

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


T0 = 1_798_200_000 * 10**9
PROFILE = {"sensors": {"perception": {"vocabulary": {"red_cube": {"aliases": ["crimson cube"]}, "green_cube": {}}},
                       "oak": {"kind": "depth_image", "source": "image", "hfov_deg": 69, "range_m": 4.0, "range_min_m": 0.8, "mount": {"x_m": 0.0, "y_m": 0.0, "yaw_deg": 0.0}}}}


def obj(i, kind, x, y):
    return {"id": i, "kind": kind, "label": kind, "colour": [1, 0, 0, 1], "pose": {"x": x, "y": y, "yaw": 0.0}, "size_m": [0.1, 0.1, 0.1]}


OBJECTS = [obj("red-1", "red_cube", 2.0, 0.0), obj("red-2", "red_cube", -2.0, 0.0), obj("green-1", "green_cube", 2.0, 1.0)]
GOAL = {"kind": "go_to_object", "params": {"kind": "Red cube", "via": "perception"}, "conditions": {"done_when": {"within_m": 0.35, "facing_deg": 45.0}}}


def truth(*poses):
    log = TruthLog()
    for k, p in enumerate(poses):
        log.add(T0 + k * 10**9, p)
    return log


def result(x, y, stand=(1.6, 0.0, 0.0)):
    return {"object": {"id": "red_cube_1", "kind": "red_cube", "x": x, "y": y, "frame": "site"}, "stand": dict(zip(("x", "y", "yaw"), stand)), "candidates": [], "seen_on_arrival": True}


def run(log, res, objects=OBJECTS, goal=GOAL, state="reached", profile=PROFILE):
    return goalcheck.check(goal, state, res, log, objects, profile)


# it faces away for two samples, turns to the cube, walks, stands 0.40 m from its centre
walk = truth([0, 0, math.pi / 2], [0, 0, math.pi / 2], [0, 0, 0.0], [1.0, 0, 0.0], [1.6, 0, 0.0])
out = run(walk, result(2.03, 0.04))
check("the right cube: which, how far from its centre and its side, and that it faces it", out["state"] == "checked" and out["target"]["id"] == "red-1" and out["target"]["centre_m"] == 0.4 and out["target"]["side_m"] == 0.35
      and out["target"]["bearing_deg"] == 0.0, out)
check("... the goal's own numbers beside them, and that it is the object nearest to the robot of all", out["done_when"] == {"within_m": 0.35, "facing_deg": 45.0} and out["nearest"] == {"id": "red-1", "kind": "red_cube", "centre_m": 0.4}, out)
check("... how wrong the navigator had the cube's place, and its own place", out["object_error_m"] == 0.05 and out["object_is"] == "red-1" and out["stand_error_m"] == 0.0, out)
check("... when the cube was first in the camera's field and range, from the first sample", out["in_view_after_s"] == 2.0, out)
check("no threshold, no verdict: the note says so and nothing says pass or fail", "no threshold" in out["note"] and not {"pass", "ok", "verdict", "as_expected"} & set(out), sorted(out))

out = run(truth([0, 0, 0], [1.6, 1.0, 0.0]), result(2.0, 1.0, (1.6, 1.0, 0.0)))
check("it stands at the green cube and calls it red: the nearest object is the green one, the claimed place is a green cube's", out["nearest"]["id"] == "green-1" and out["claimed_nearest"]["id"] == "green-1" and out["target"]["id"] == "red-1"
      and out["object_error_m"] == 1.0, out)
out = run(truth([0, 0, 0], [-1.6, 0, 0.0]), result(-2.0, 0.0, (-1.6, 0, 0)))
check("two of the kind: the target is the one it stands nearest to; facing away is 180 degrees", out["target"]["id"] == "red-2" and abs(out["target"]["bearing_deg"]) == 180.0 and out["of_kind"] == 2, out)
out = run(walk, None, state="not_found")
check("a goal that found nothing is checked too: how near it was, and that the cube had been in view", out["state"] == "checked" and out["goal_state"] == "not_found" and out["object_error_m"] is None and out["in_view_after_s"] == 2.0, out)
out = run(truth([1.3, 0, 0.0]), None, state="failed")
check("nearer than the depth's shortest range is in view all the same: the colour image has no such limit", out["in_view_after_s"] == 0.0, out)
out = run(truth([0, 0, math.pi / 2]), None, objects=[obj("red-1", "red_cube", 2.0, 0.0)], state="not_found")
check("... or that it never was", out["in_view_after_s"] is None, out)
check("an alias of the vocabulary is its kind", run(walk, None, goal={**GOAL, "params": {"kind": "crimson cube", "via": "perception"}})["kind"] == "red_cube")
out = run(walk, None, objects=[obj("green-1", "green_cube", 2.0, 1.0)], state="not_found")
check("the scene has none of the kind: said, with nothing measured", out["state"] == "none_of_kind" and "target" not in out, out)
ROOMS = [{"id": "a1", "name": "Office", "outline": [[1.0, -1.0], [3.0, -1.0], [3.0, 2.0], [1.0, 2.0]]}, {"id": "a2", "name": "Bath", "outline": [[-1.0, 1.0], [0.0, 1.0], [0.0, 2.0], [-1.0, 2.0]]}]


def in_room(area, **kw):
    return run(walk, None, goal={**GOAL, "params": {**GOAL["params"], "area": area}, "seed": {"areas": ROOMS}}, **kw)


out = in_room("a1")
check("a goal for one room says which, and how many of the kind stand in it", out["area"] == {"id": "a1", "name": "Office", "of_kind": 1} and out["of_kind"] == 2, out)
check("... none there, though the scene has two", in_room("a2", state="not_found")["area"] == {"id": "a2", "name": "Bath", "of_kind": 0})
check("... also when the scene has none at all", in_room("a1", objects=[obj("green-1", "green_cube", 2.0, 1.0)])["area"]["of_kind"] == 0)
check("a room the site does not have: said, not counted", in_room("a9")["area"] == {"id": "a9", "name": None, "of_kind": None})
check("a goal for no room has no `area`", "area" not in run(walk, None))
check("a scene with no objects, and a run with no truth, are said", run(walk, None, objects=None)["state"] == "no_objects" and run(TruthLog(), None)["state"] == "no_truth" and run(None, None)["state"] == "no_truth")
check("another goal has no such check", goalcheck.check({"kind": "point"}, "reached", None, walk, OBJECTS, PROFILE) is None and goalcheck.check({**GOAL, "params": {"kind": "red cube"}}, "reached", None, walk, OBJECTS, PROFILE) is None)
BOTH = {**GOAL, "params": {"kinds": ["red cube", "green cube"], "via": "perception", "search": True}}
out = run(truth([0, 0, 0], [1.6, 0, 0.0], [1.6, 1.0, 0.0]), {"found": [{**result(2.05, 0.0, (1.6, 0, 0))}, {**result(2.0, 1.0, (1.6, 1.0, 0)), "object": {**result(2.0, 1.0)["object"], "kind": "green_cube"}}], "missing": []}, goal=BOTH)
red, green = out["each"]
check("a search for several kinds is checked kind by kind: each one's own place, and how near the robot ever came to it", out["asked"] == ["red cube", "green cube"] and (red["kind"], green["kind"]) == ("red_cube", "green_cube")
      and red["object_error_m"] == 0.05 and green["object_error_m"] == 0.0 and red["closest_m"] == green["closest_m"] == 0.4, out)
out = run(walk, {"found": [], "missing": ["red_cube", "green_cube"]}, state="not_found", goal=BOTH)
check("... and one it did not find says how near it was all the same", out["each"][0]["goal_state"] == "not_found" and out["each"][0]["closest_m"] > 0 and out["each"][0]["object_error_m"] is None, out)
half = {"found": [{**result(2.05, 0.0, (1.6, 0, 0))}], "missing": ["green_cube"]}
out = run(walk, half, state="failed", goal=BOTH)
check("a tour cut short says so of the kind it missed, never that it was not found: only a whole tour says that", [e["goal_state"] for e in out["each"]] == ["reached", "failed"], [e["goal_state"] for e in out["each"]])
out = run(walk, None, state="stopped", goal=BOTH)
check("... and one stopped with no result says neither kind was not found", [e["goal_state"] for e in out["each"]] == ["stopped", "stopped"], [e["goal_state"] for e in out["each"]])
check("it is plain JSON", json.loads(json.dumps(run(walk, result(2.0, 0.0))))["state"] == "checked")

check("a goal by perception needs the perception process, and no other goal does", hostsession.needs_perception(GOAL) and not hostsession.needs_perception({"kind": "point"})
      and not hostsession.needs_perception({**GOAL, "params": {"kind": "red cube"}}))
print("GOAL CHECK", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
