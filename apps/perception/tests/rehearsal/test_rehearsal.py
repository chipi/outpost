"""The free geometry rehearsal (the slow loop's step c; RFC-0058 section 10.4): the pixel oracle -> the real perception process code -> detections -> the real perception_check -> a score, at no cost.

No simulator, no lock, no GL, no key, no paid call: the face is a stand-in whose frames are their poses as bytes and whose depth is cast by the oracle's own ray tracer; the model is the oracle behind the
gateway library's fake provider on 127.0.0.1. What it asks: does the shipped code put a cube where the scene has it, for the pose the frame was captured at, with the colour the model said?
For each run the score is compared with what the oracle's geometry says it should be (expect.py), so a gap is an error in the code under test, not a number to eyeball.
Run: cd apps/perception && uv run python tests/rehearsal/test_rehearsal.py        (see FINDINGS below for what it records and does not enforce)

What it holds the code to: inside the camera's band (0.85 to 4.0 m) a perfect model is within 0.03 m of the cube's centre, a bound worked out from the cube's geometry (see BOUND_M); beyond it the
error is only reported (RFC-0058 D4). F1 (a depth point was the cube's near face) and F2 (the settled robot's camera is 1.24 degrees off the mount) were found by this rehearsal and are fixed in the code:
the camera's own settled pitch and height are measured here (world.SETTLED, pinned to MuJoCo by test_oracle_pins), and the profile's standing values must agree with them.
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
from test_rehearsal_poses import H, POSES  # noqa: E402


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
cam, objs = perfect["camera"], {o["id"]: o for o in world.objects()}
rows = []      # (seq, object, error, depth of the cube's centre along the axis, ranged_by)
for sq, ob, e in P.errors_of(perfect):
    o = objs[ob]
    _, _, z = cam.project(perfect["captures"][sq - 1][1], (o["pose"]["x"], o["pose"]["y"], o["size_m"][2] / 2))
    rows.append((sq, ob, e, z, by[(sq, ob.replace("-cube", "_cube"))]))
# The bound, from the geometry and not from what the code gives: inside the camera's band (a cube's centre 0.85 to 4.0 m along the axis, so that its face is inside 0.8 to 4.0) a depth point is the
# face, and the code moves it back by the cube's half-width (0.05 m); the centre of a turned cube is 0.050 (square on) to 0.0707 (corner on) behind its face, so the placement is off by at most
# 0.0707 - 0.05 = 0.0207 m, and 0.01 m is allowed for the pixel's rounding and the camera's 1.8 mm of x that the profile does not carry: 0.03 m.
BOUND_M = (math.sqrt(2) - 1) * world.CUBE_HALF_M + 0.01
inside = [r for r in rows if 0.85 <= r[3] <= 4.0]
outside = [r for r in rows if not 0.85 <= r[3] <= 4.0]
check(f"inside 0.85 to 4.0 m every detection of a perfect model is within {BOUND_M:.3f} m of the cube's centre (half the diagonal less the half-width, plus the rounding)", inside and all(r[2] <= BOUND_M for r in inside),
      (len(inside), max(r[2] for r in inside), [r for r in inside if r[2] > BOUND_M][:3]))
check("... and the median there is under the cube's half-size, 0.05 m", sorted(r[2] for r in inside)[len(inside) // 2] < world.CUBE_HALF_M)
check("inside the band the ranging is depth", all(r[4] == "depth" for r in inside), [r for r in inside if r[4] != "depth"][:3])
print(f"   inside the band: {len(inside)} detections, max error {max(r[2] for r in inside):.4f} m, median {sorted(r[2] for r in inside)[len(inside) // 2]:.4f} m")
print(f"   outside it (REPORTED, not judged: RFC-0058 D4 treats these as bearings): {[(r[1].split('-')[0], round(r[3], 2), r[4][0], round(r[2], 3)) for r in outside]}")

# ---- the settled camera, the profile's standing values and the label ------------------------------------------------------------------------------------------------------
mount = data["sensors"]["depth_camera"]["mount"]
per = data["sensors"]["perception"]
check("the profile's standing values and the measured settled camera agree, so that either moving fails here: pitch within 0.02 degree, height within 0.5 mm (x: the profile has no standing x, 3 mm allowed)",
      abs(mount["pitch_deg"] + per.get("standing_pitch_deg", 0.0) - world.SETTLED["pitch_deg"]) < 0.02 and abs(mount["z_m"] + per.get("standing_z_m", 0.0) - world.SETTLED["z_m"]) < 0.0005
      and abs(mount["x_m"] - world.SETTLED["x_m"]) < 0.003, (mount, {k: per.get(k) for k in ("standing_pitch_deg", "standing_z_m")}, world.SETTLED))
check("a run of the stand-in gateway is labelled `stand-in` by the check, and the run's build would not say live (remote_of is None)", perfect["check"]["remote"] == "stand-in" and perfect["remote_of"] is None,
      (perfect["check"]["remote"], perfect["remote_of"]))

# ---- the imperfect models, each with its expected score ---------------------------------------------------------------------------------------------------------------------
empty = P.run(track, caps, O.Variant("empty one in five", empty_one_in=5))
se = P.score(empty)
check("empty one time in five: the 5th, 10th and 15th answers name nothing; the rest score as the perfect model; none false", [r["detections"] for r in empty["check"]["per_answer"]][4::5] == [0, 0, 0]
      and se["false"] == 0 and judge.diffs(empty) == [] and se["detections"] == s["detections"] - sum(len(perfect["oracle"].log[i][1]) for i in (4, 9, 14)), se)
check("... and what they hide is counted as missed (an upper bound: occlusion is not modelled)", se["missed"] >= 1, se["missed"])

off = P.run(track, caps, O.Variant("offset", offset_px=(12.0, 0.0)))
so = P.score(off)
lateral = [abs(e - p) for e, p in zip(so["errors"], s["errors"])]
check("a fixed 12 px offset: one point falls beside its cube, on what stands 1 m behind, and is false; the other pairings are unchanged and the geometry predicts every error to 6 mm", so["false"] == 1 and so["matched"] == s["matched"] - 1 and judge.diffs(off, tol=0.012) == [], judge.diffs(off, tol=0.012)[:3])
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

# ---- named cases: a camera that is not where the code thinks (it was F2), and a 180 m match --------------------------------------------------------------------------------


def no_standing_pitch(d):
    d["sensors"]["perception"].pop("standing_pitch_deg", None)


stale = P.run(track, caps, profile_edit=no_standing_pitch)
ss = P.score(stale)
check("a profile without its standing pitch (the camera really 1.24 degrees less down) is seen: the score departs from the geometry's", judge.diffs(stale) != [] and ss["false"] >= 1, (ss["median"], ss["max"], ss["false"]))
# the other way round: the profile's standing pitch is applied but the robot does not tilt (the world's camera is the mount's own), so the code puts the horizon 1.24 degrees too high
level = P.run(track, caps, settled=False)
sv = P.score(level)
far = max(m["nearest_m"] for r in level["check"]["per_answer"] for m in r.get("matches", []) if "nearest_m" in m)
print(f"KNOWN G1 (far_180m): with the camera 1.24 degrees off the other way, a far cube is placed {far:.1f} m from where it is, and the check calls it false (matched {sv['matched']}, false {sv['false']}) since it has a limit of 0.25 m")
check("far_180m: that placement is false, with how far off it was, and no error of it is in the score", far > 100.0 and sv["false"] >= 1 and sv["max"] <= 0.25 and judge.diffs(level) != [], (far, sv["false"]))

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
