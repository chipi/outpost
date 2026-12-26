"""The free geometry rehearsal (the slow loop's step c; RFC-0058 section 10.4): the pixel oracle -> the real perception process code -> detections -> the real perception_check -> a score, at no cost.

No simulator, no lock, no GL, no key, no paid call: the face is a stand-in whose frames are their poses as bytes and whose depth is cast by the oracle's own ray tracer; the model is the oracle behind the
gateway library's fake provider on 127.0.0.1. What it asks: does the shipped code put a cube where the scene has it, for the pose the frame was captured at, with the colour the model said?
For each run the score is compared with what the oracle's geometry says it should be (expect.py), so a gap is an error in the code under test, not a number to eyeball.
Run: cd apps/perception && uv run python tests/rehearsal/test_rehearsal.py        (see FINDINGS below for what it records and does not enforce)

FINDINGS recorded here, not enforced as a pass bound (the lab decides): F1, a depth-ranged point is the cube's NEAR FACE, 0.050 to 0.071 m short of its centre, so a perfect model's error is never
under the cube's half-size (0.05 m) where depth ranges it. The test asserts that the error IS that distance (the prediction), and prints how many detections the brief's bound of 0.05 m would fail.
"""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judge  # noqa: E402
import oracle as O  # noqa: E402
import pipeline as P  # noqa: E402
import world  # noqa: E402
from outpost_perception import convert  # noqa: E402
from pipeline import Track  # noqa: E402
from rig import Checks  # noqa: E402

check = Checks("REHEARSAL")
T0 = P.T0
STEP = 3_000_000_000
H = math.pi / 2

# name, pose (x, y, yaw): the robot's own start, turned either way, off-centre, in the corridor, past the cubes, near and far ones, in the living room facing the yellow cube
POSES = [
    ("start, facing -y", (0.0, 2.3, -H)),
    ("start, turned 29 deg left", (0.0, 2.3, -H + 0.5)),
    ("start, turned 29 deg right", (0.0, 2.3, -H - 0.5)),
    ("off-centre, x -0.5", (-0.5, 1.9, -H)),
    ("yawed 1.2, x 0.3", (0.3, 1.2, -1.2)),
    ("past the red cube", (0.2, 0.9, -H)),
    ("green cube 0.53 m", (0.1, 0.6, -H)),
    ("green cube 0.25 m, turned", (0.0, 0.3, -H + 0.3)),
    ("green behind, blue ahead", (0.0, -0.3, -H)),
    ("blue cube 0.91 m", (0.0, -1.0, -H)),
    ("turned the other way, near green", (0.3, 0.5, -1.87)),
    ("facing +y from the south", (0.1, -1.6, H)),
    ("red far, turned", (0.0, -0.5, 1.97)),
    ("living room, yellow 1.2 m", (-3.2, -0.5, 0.0)),
    ("living room, yellow 1.29 m, turned", (-3.2, 0.0, -0.3)),
    ("living room, yellow 0.53 m", (-2.5, -0.5, 0.0)),
]


def goal(poses, jitter_ns=0):
    caps = [T0 + i * STEP + i * jitter_ns for i in range(len(poses))]
    return Track(list(zip(caps, [p for _, p in poses]))), caps


def table(title, result):
    print(f"-- {title}")
    rows = result["check"]["per_answer"]
    for (name, _), row, (_, ans) in zip(POSES, rows, [(0, a) for a in result["answers"]]):
        by = {d["kind"]: d["evidence"]["ranged_by"][0] for d in ans["detections"]}
        ms = ", ".join(f"{m['object'].split('-')[0]} {m['error_m']:.3f}{by.get(m['kind'], '?')}" if "error_m" in m else f"{m['kind']} FALSE" for m in row.get("matches", []))
        print(f"   {name:36s} {ms or 'nothing named'}" + (f"   missed {row['missed']}" if row.get("missed") else ""))


track, caps = goal(POSES)

# ---- the kinds: one per colour, and no plain `cube` -------------------------------------------------------------------------------------------------------------------------
data = world.profile_data()
vocab = data["sensors"]["perception"]["vocabulary"]
check("the vocabulary is one kind per colour and has no plain `cube`", tuple(vocab) == world.KINDS and "cube" not in vocab and all("aliases" not in r for r in vocab.values()), list(vocab))
check("'red cube' is red_cube with no alias; 'cube' is no kind", convert.kind_of("red cube", vocab) == "red_cube" and convert.kind_of("Green  Cube", vocab) == "green_cube" and convert.kind_of("cube", vocab) is None)
check("the scene's objects carry the same kinds", [o["kind"] for o in world.objects()] == list(world.KINDS), [o["kind"] for o in world.objects()])

# ---- the perfect model, vision.point ----------------------------------------------------------------------------------------------------------------------------------------
perfect = P.run(track, caps)
s = P.score(perfect)
table("the perfect model, vision.point, the truth log exact at each capture", perfect)
d = judge.diffs(perfect)
check("every answer is placed and no detection is false", s["placed"] == s["answers"] == len(POSES) and s["false"] == 0, s)
check("the shipped code scores what the oracle's geometry says it should: pairing, error to 6 mm, missed set", d == [], d[:5])
by = {(r["seq"], x["kind"]): x["evidence"]["ranged_by"] for r in perfect["answers"] for x in r["detections"]}
check("both rangings were exercised: depth, and the ground plane for a cube nearer than 0.8 m or farther than 4.0 m", {"depth", "ground_plane"} <= set(by.values()), sorted(set(by.values())))
errs = {(sq, ob): e for sq, ob, e in P.errors_of(perfect)}
ground = [e for (sq, ob), e in errs.items() if by[(sq, ob.replace("-cube", "_cube"))] == "ground_plane"]
depth = [e for (sq, ob), e in errs.items() if by[(sq, ob.replace("-cube", "_cube"))] == "depth"]
rng = {(r["seq"], x["kind"]): x["range_m"] for r in perfect["answers"] for x in r["detections"]}
near = [e for (sq, ob), e in errs.items() if by[(sq, ob.replace("-cube", "_cube"))] == "ground_plane" and rng[(sq, ob.replace("-cube", "_cube"))] < 0.9]
check("ground-plane ranged cubes: the near ones (under 0.8 m) are at their middle to the pixel rounding (under 1 cm); the far one (beyond 4.0 m) is off by the rounding of one yx1000 unit, as predicted", ground and max(near or [0]) < 0.01,
      (len(ground), round(max(near or [0]), 4)))
print(f"   ground-plane errors: {sorted(round(g, 3) for g in ground)}")
over = [e for e in depth if e >= world.CUBE_HALF_M]
print(f"KNOWN F1: {len(over)} of {len(depth)} depth-ranged detections are at or over the cube's half-size (0.05 m); min {min(depth):.3f} m, median {sorted(depth)[len(depth) // 2]:.3f} m, max {max(depth):.3f} m: a depth point is the near face, not the centre")
check("F1 is that and nothing else: the depth-ranged error is the centre-to-face distance of the oracle's ray cast (0.046 to 0.071 m: the near face), never lower", min(depth) >= 0.04 and max(depth) <= 0.075, (min(depth), max(depth)))

# ---- the imperfect models, each with its expected score ---------------------------------------------------------------------------------------------------------------------
empty = P.run(track, caps, O.Variant("empty one in five", empty_one_in=5))
se = P.score(empty)
check("empty one time in five: the 5th, 10th and 15th answers name nothing; the rest score as the perfect model; none false", [r["detections"] for r in empty["check"]["per_answer"]][4::5] == [0, 0, 0]
      and se["false"] == 0 and judge.diffs(empty) == [] and se["detections"] == s["detections"] - sum(len(perfect["oracle"].log[i][1]) for i in (4, 9, 14)), se)
check("... and what they hide is counted as missed (an upper bound: occlusion is not modelled)", se["missed"] >= 1, se["missed"])

off = P.run(track, caps, O.Variant("offset", offset_px=(12.0, 0.0)))
so = P.score(off)
lateral = [abs(e - p) for e, p in zip(so["errors"], s["errors"])]
check("a fixed 12 px offset: the pairing is unchanged, no detection is false, and the geometry predicts every error to 6 mm", so["false"] == 0 and so["matched"] == s["matched"] and judge.diffs(off, tol=0.012) == [], judge.diffs(off, tol=0.012)[:3])
check("... the shift shows in the score: the largest error is above the perfect model's (a 12 px shift is range x 12 / 465.6 m: 5 cm at 2 m)", so["max"] > s["max"] + 0.01, (so["max"], s["max"]))

wrong = P.run(track, caps, O.Variant("wrong colour", relabel={"blue-cube": "green cube"}))
sw = P.score(wrong)
check("a wrong colour on the blue cube (called green): green is named twice, so one is false; the blue one is never matched; the geometry agrees", sw["false"] >= 1 and judge.diffs(wrong) == [] and sw["detections"] == s["detections"], (sw["false"], judge.diffs(wrong)[:3]))

extra = P.run(track, caps, O.Variant("extra box", extra_box="cor_console"))
sx = P.score(extra)
check("an extra box (the console) called a red cube: false where the red cube is also named or the nearest red is far; the geometry agrees", judge.diffs(extra) == [] and sx["detections"] > s["detections"] and (sx["false"] >= 1 or (sx["max"] or 0) > 0.3), (sx["false"], sx["max"]))

late = P.run(track, caps, O.Variant("late", delay_s=0.15), latency_s=6.0)
sl = P.score(late)
check("a late answer (6 s after the capture while the robot turns): scored at the capture's pose, so the same as the perfect model", sl["errors"] == s["errors"] and sl["false"] == 0 and judge.diffs(late) == [], sl["median"])

cube = P.run(track, caps, O.Variant("extra box called a cube", extra_box="cor_console", extra_label="cube"))
sc = P.score(cube)
check("an extra box called a plain `cube`: outside the vocabulary, so dropped and counted, never a detection; the score is the perfect model's", sc["errors"] == s["errors"] and sc["false"] == 0 and judge.diffs(cube) == []
      and sum(n["n"] for a in cube["answers"] for n in a["dropped"]) >= 1, (sc["false"], [a["dropped"] for a in cube["answers"]][:2]))

# ---- vision.detect: the box form --------------------------------------------------------------------------------------------------------------------------------------------
box = P.run(track, caps, segment="vision.detect")
sb = P.score(box)
db = judge.diffs(box, segment="vision.detect")
print(f"-- vision.detect (a box, placed by its bottom centre): matched {sb['matched']}, false {sb['false']}, median {sb['median']}, max {sb['max']}")
check("the box form gives detections, scored as the geometry says (the box's bottom centre, ranged where the face gives a depth)", sb["matched"] >= 1 and db == [], db[:3])

# ---- timing: the truth log is 20 Hz, the capture is between two samples, the robot is turning ---------------------------------------------------------------------------------
turn = [("turning in place at 1 rad/s, a frame at 17 ms past each 50 ms sample", (0.0, 2.3, -H - 0.9 + 1.0 * i * 3.0 / 4)) for i in range(5)]
tt, tc = goal([(n, p) for n, p in turn], jitter_ns=17_000_000)
# the robot turns steadily: pose_at interpolates between keyframes 3 s apart, i.e. 0.75 rad / 3 s = 0.25 rad/s
exact = P.run(tt, tc)
sampled = P.run(tt, tc, truth_hz=20.0)
ex, sm = P.score(exact), P.score(sampled)
omega = 0.75 / 3.0
bound = 4.4 * omega * 0.025
check("timing: with a 20 Hz truth log the check's pose is the nearest sample, at most 25 ms off: the error stays within the perfect one plus range x rate x 0.025 s", all(abs(a - b) <= bound + 0.006 for a, b in zip(sm["errors"], ex["errors"])) and sm["false"] == 0,
      (ex["median"], sm["median"], round(bound, 3)))
print(f"   at {omega:.2f} rad/s a 25 ms sample gap moves a cube at 4.4 m by up to {bound:.3f} m; at the robot's 4.2 rad/s pivot it is {4.4 * 4.2 * 0.025:.2f} m: a pivot's frames are not scored well by a 20 Hz log")

check.done()
