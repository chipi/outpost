"""The width bench (bench_version 2, measures "width"): a target moved sideways, where the sensor loses it, and what is refused.

    cd libs/runner && uv run --frozen python tests/test_bench_width.py
"""

import copy
import json
import math
import shutil
import tempfile
from pathlib import Path

from outpost_runner import bench, bench_run
from runfile import mcapio
from runfile.scratch import scratch_root

REPO = Path(__file__).resolve().parents[3]
FILE = REPO / "sensors" / "benches" / "range" / "ev3-us-width.json"
OLD = REPO / "sensors" / "benches" / "range" / "ev3-us-distance.json"
MOUNT = (0.08, 0.01)
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail != "" and not cond else ""))
    if not cond:
        failures.append(name)


def refused(change=None, base=None):
    raw = copy.deepcopy(base or RAW)
    (change or (lambda r: None))(raw)
    try:
        bench.check(raw)
    except bench.BenchError as exc:
        return str(exc)
    return None


def sensor(raw, step, half_deg=15.0, rays=9, blind=()):
    """The readings a sensor of `rays` rays across `half_deg` a side takes at a step: the nearest hit, in whole centimetres; `blind` offsets read the wall."""
    boxes = {b["name"]: b for b in raw["scene"]["boxes"]}
    x, y, _ = bench.place_pose(raw, step["distance_m"], MOUNT, step["offset_m"])
    sx, sy, best = x + MOUNT[0], y + MOUNT[1], None
    for k in range(rays):
        a = math.radians(-half_deg + k * 2 * half_deg / (rays - 1))
        for name in ("board", "wall"):
            b = boxes[name]
            t = (b["cx"] - b["hx"] - sx) / math.cos(a)
            if abs(sy + t * math.sin(a) - b["cy"]) <= b["hy"] and not (name == "board" and step["offset_m"] in blind) and (best is None or t < best):
                best = t
    return [round(best, 2)] * step["n_readings"]


def results_of(raw, **kw):
    return [bench.measure_width_step(raw, i, s, bench.place_pose(raw, s["distance_m"], MOUNT, s["offset_m"]), MOUNT, sensor(raw, s, **kw), float(i)) for i, s in enumerate(raw["steps"])]


RAW = bench.load(FILE)
check("the width bench loads, and says what it measures", bench.measures(RAW) == "width")
check("a version 1 file still loads and measures distance", bench.measures(bench.load(OLD)) == "distance")
as_v2 = {**json.loads(OLD.read_text()), "bench_version": 2, "measures": "distance"}
check("a distance bench can be written in version 2, with its rules and score", refused(base=as_v2) is None, refused(base=as_v2))

for what, change, word in (
        ("a version 2 file that does not say what it measures", lambda r: r.pop("measures"), "measures"),
        ("a width bench with a score", lambda r: r.update(score={"penalty_mm": 1}), "score"),
        ("a width bench with rules", lambda r: r.update(rules={"range_error_mm": 10}), "rules"),
        ("a width bench with no background", lambda r: r.pop("background"), "background"),
        ("a background that is no box", lambda r: r.update(background="sky"), "sky"),
        ("a background that is the target", lambda r: r.update(background="board"), "another box"),
        ("a background in front of the target", lambda r: r["scene"]["boxes"][1].update(cx=1.0), "behind"),
        ("a width that is not the box's", lambda r: r["target_is"].update(width_m=0.3), "width"),
        ("a step with no offset", lambda r: r["steps"][0].pop("offset_m"), "offset_m"),
        ("the same step twice", lambda r: r["steps"].append(dict(r["steps"][0])), "twice"),
        ("one distance only", lambda r: r.update(steps=[s for s in r["steps"] if s["distance_m"] == 1.0]), "two distances"),
        ("a step outside the scene", lambda r: r["steps"].append({"distance_m": 1.0, "offset_m": 3.0, "n_readings": 1}), "bounds"),
        ("a target as far as the wall behind it", lambda r: r["steps"].append({"distance_m": 1.0, "offset_m": 0.95, "n_readings": 1}), "either")):
    why = refused(change)
    check(f"{what} is refused, saying so", why is not None and word in why, why)

x, y, yaw = bench.place_pose(RAW, 1.0, MOUNT, 0.3)
v = bench.seen_from(RAW["scene"]["boxes"][0], (x, y, yaw), MOUNT)
check("an offset of 0.3 m puts the target to the sensor's left, its sides at the bearings of 0.2 and 0.4 m", v["right_deg"] > 0 and abs(v["left_deg"] - math.degrees(math.atan2(0.4, 1.0))) < 1e-6
      and abs(v["right_deg"] - math.degrees(math.atan2(0.2, 1.01))) < 1e-6, v)
check("and its range is to its nearest corner, whatever the mount", abs(v["range_m"] - math.hypot(1.0, 0.2)) < 1e-9, v)
turned = bench.seen_from(RAW["scene"]["boxes"][0], (x + MOUNT[0], y + MOUNT[1], math.radians(5)), (0.0, 0.0))
check("a robot turned 5 degrees to the left sees the same target 5 degrees further right", abs(turned["left_deg"] - (v["left_deg"] - 5)) < 1e-6, turned)

results = results_of(RAW)
by = {(r["distance_m"], r["offset_m"]): r for r in results}
check("on the axis every reading is the target's, and the near edge is on the other side of the axis", by[1.0, 0]["seen"] == "target" and by[1.0, 0]["near_edge_deg"] < 0, by[1.0, 0])
check("left and right mirror each other", all(by[d, o]["near_edge_deg"] == by[d, -o]["near_edge_deg"] for d, o in by if o > 0))
width = bench.summarise_width(RAW, results)
check("a row for each distance and side", [(w["distance_m"], w["side"]) for w in width] == [(1.0, "left"), (1.0, "right"), (2.0, "left"), (2.0, "right")], width)
check("a sensor 15 degrees a side loses the target's near edge at 15 degrees, at both distances and on both sides, with no gap",
      all(w["last_seen_deg"] <= 15.0 <= w["first_lost_deg"] and w["first_lost_deg"] - w["last_seen_deg"] < 1.3 and w["gaps"] == [] for w in width), width)
narrow = bench.summarise_width(RAW, results_of(RAW, half_deg=10.0))
check("a sensor 10 degrees a side loses it at 10: the bench measures the sensor and not itself", all(w["last_seen_deg"] <= 10.0 <= w["first_lost_deg"] for w in narrow), narrow)
hole = bench.summarise_width(RAW, results_of(RAW, blind=(0.2,)))
check("a step inside the edge that reads the wall is a gap, and the edge stays where it was", hole[0]["gaps"] == [by[1.0, 0.2]["near_edge_deg"]] and hole[0]["last_seen_deg"] == width[0]["last_seen_deg"] and hole[1]["gaps"] == [], hole)
wide = bench.summarise_width(RAW, results_of(RAW, half_deg=30.0))
check("a target still read at the end of the sweep has no first lost bearing", all(w["first_lost_deg"] is None and w["last_seen_deg"] is not None for w in wide), wide)
never = bench.summarise_width(RAW, results_of(RAW, blind=tuple(s["offset_m"] for s in RAW["steps"])))
check("a target never read has no last seen bearing, and is lost at the first step", all(w["last_seen_deg"] is None and w["first_lost_deg"] < 0 and w["gaps"] == [] for w in never), never)

s = {"distance_m": 1.0, "offset_m": 0.3, "n_readings": 3}
pose = bench.place_pose(RAW, 1.0, MOUNT, 0.3)
m = bench.measure_width_step(RAW, 0, s, pose, MOUNT, [1.02, 1.3, None], 0.0)
check("target, wall and no echo in one step is mixed, one reading on the target", m["seen"] == "mixed" and m["on_target"] == 1, m)
m = bench.measure_width_step(RAW, 0, s, pose, MOUNT, [1.3, None, 1.3], 0.0)
check("wall and no echo is mixed too, but not on the target", m["seen"] == "mixed" and m["on_target"] == 0, m)
check("no echo at all is nothing", bench.measure_width_step(RAW, 0, s, pose, MOUNT, [None] * 3, 0.0)["seen"] == "nothing")

bench.check_cone(RAW, 15.0)
try:
    bench.check_cone(RAW, 45.0)
    check("a cone the background does not fill is refused", False)
except bench.BenchError as exc:
    check("a cone the background does not fill is refused", "whole cone" in str(exc), exc)
note = bench_run.ray_note(RAW, 30.0)
check("the note: nine rays over 30 degrees are 3.75 degrees and 13 cm apart at 2 m, and the 20 cm target is wider", note["apart_deg"] == 3.75 and abs(note["gap_m"] - 0.1311) < 1e-3 and not note["target_thinner"], note)
post = copy.deepcopy(RAW)
post["target_is"]["width_m"] = 0.03
check("a 3 cm post is thinner, and the note says its gaps are the simulator's", bench_run.ray_note(post, 30.0)["target_thinner"] and "simulator's" in bench_run.ray_note(post, 30.0)["text"])

tmp = Path(tempfile.mkdtemp(prefix="bw-", dir=scratch_root()))
try:
    path = bench.write_run(tmp, RAW, run="w1", results=results, inputs={}, robot={"name": "bench-rig", "radius": 0.05, "height": 0.12}, started_at_ns=1_800_000_000_000_000_000, notes=[note])
    report = json.loads((path.parent / "report.json").read_text())
    head = next(r for _, k, r, *_ in mcapio.read(path.parent) if k == "run")
    check("the report and the run's session hold the width and no score", all(x["width"] == width and x["measures"] == "width" and "score" not in x and "rules" not in x for x in (report, head["session"])), report.keys())
finally:
    shutil.rmtree(tmp, True)

print("test_bench_width FAIL" if failures else "test_bench_width PASS")
raise SystemExit(1 if failures else 0)
