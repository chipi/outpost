"""A model's answer into detections (RFC-0053 3.8.1, 3.8.5): the pixel, the intrinsics and the mount place a point in the robot's frame; the depth when the frame has one and the ground plane when not
(Q37); the nominal size is the profile's, never the scene's; a label outside the vocabulary is dropped and counted; an unscored model carries the profile's confidence; one detection per kind within
`assoc_m`. Pure numbers: no socket, no model.
Run: cd apps/perception && uv run python tests/test_convert.py"""

import copy
import math

from outpost_perception import config, convert
from runfile import profile
from rig import INTRINSICS, PROFILE, WIDTH, HEIGHT, Checks

check = Checks("PERCEPTION CONVERT")
cfg = config.load(PROFILE)
M, V = cfg.mount, cfg.vocabulary
EVIDENCE = {"frame_id": "oak-000001", "answer_seq": 1, "captured_at_ns": 1, "request_sha256": "a" * 64}


def close(a, b, tol=1e-3):
    return abs(a - b) <= tol


check("the config is the profile's: the camera's mount, size and field, the vocabulary, the labels", cfg.segment == "vision.point" and cfg.camera == "oak" and (cfg.width_px, cfg.height_px) == (640, 480)
      and M["pitch_deg"] == 15.0 and M["z_m"] == 0.12 and cfg.labels == ["red cube", "blue ball"] and cfg.period_s == 3.0, cfg)

# the optical centre sees the floor at h / sin(pitch) along the axis, h / tan(pitch) ahead of the camera: a worked number
h, p = M["z_m"], math.radians(M["pitch_deg"])
axis = h / math.sin(p)
x, y, z = convert.at_depth(M, INTRINSICS, 320.0, 240.0, axis)
check("the centre pixel at the floor's depth is on the floor, ahead by the camera's x plus h / tan(pitch)", close(x, M["x_m"] + h / math.tan(p)) and close(y, 0.0) and close(z, 0.0), (x, y, z))
hit = convert.on_plane(M, INTRINSICS, 320.0, 240.0, 0.0)
check("the ground plane puts the same point there, and the distance along the axis is the depth", hit is not None and close(hit[0][0], x) and close(hit[0][1], 0.0) and close(hit[1], axis), hit)
check("a pixel above the horizon has no ground range", convert.on_plane(M, INTRINSICS, 320.0, 5.0, 0.0) is None)
xr, yr, _ = convert.at_depth(M, INTRINSICS, 420.0, 240.0, axis)
check("a pixel to the right of the centre is to the robot's right (y negative: y is left)", yr < -0.05 and xr > M["x_m"], (xr, yr))
xl, yl, _ = convert.at_depth(M, INTRINSICS, 220.0, 240.0, axis)
check("... and to the left of the centre to the left", yl > 0.05 and close(yl, -yr), (xl, yl))
x2, _, z2 = convert.at_depth(M, INTRINSICS, 320.0, 340.0, axis)
check("a pixel below the centre is nearer the robot (a steeper look down)", x2 < x, (x2, x))
yawed = {**M, "yaw_deg": 90.0, "pitch_deg": 0.0}
xy, yy, _ = convert.at_depth(yawed, INTRINSICS, 320.0, 240.0, 1.0)
check("a camera yawed 90 degrees left looks along the robot's y", close(xy, M["x_m"]) and close(yy, M["y_m"] + 1.0), (xy, yy))
check("a positive pitch looks down: the optical axis's point is below the camera", convert.at_depth(M, INTRINSICS, 320.0, 240.0, 1.0)[2] < M["z_m"])

# a robot whose body rests tipped: the profile's two standing values correct the mount the conversion uses, and nothing else reads them
RAW_SIM = profile.load_profile(PROFILE, "sim").data
tipped = copy.deepcopy(RAW_SIM)
next(e for i, e in tipped["sensors"].items() if e.get("kind", i) == "perception").update(standing_pitch_deg=-1.24, standing_z_m=0.0013)
stood = config.from_profile(tipped).mount
check("a standing pitch and height are added to the camera's mount, every other key as the mount has it", close(stood["pitch_deg"], M["pitch_deg"] - 1.24) and close(stood["z_m"], M["z_m"] + 0.0013)
      and all(stood[k] == M[k] for k in ("x_m", "y_m", "roll_deg", "yaw_deg")), (stood, M))
check("a profile that names neither has the mount as it is", config.from_profile(RAW_SIM).mount == M)

# the depth at a pixel: the median of the valid values in a window, 0 is no return
flat = [500] * (WIDTH * HEIGHT)
check("a flat 500 mm frame has 0.5 m at every pixel", convert.depth_at(flat, WIDTH, HEIGHT, 100, 100) == 0.5)
holes = list(flat)
for dy in range(-2, 3):
    for dx in range(-2, 3):
        holes[(100 + dy) * WIDTH + 100 + dx] = 0
check("a window with no return has none", convert.depth_at(holes, WIDTH, HEIGHT, 100, 100) is None)
holes[100 * WIDTH + 100] = 800
check("a window with one return takes it", convert.depth_at(holes, WIDTH, HEIGHT, 100, 100) == 0.8)
check("a pixel at the corner reads its clipped window", convert.depth_at(flat, WIDTH, HEIGHT, 0, 0) == 0.5 and convert.depth_at(flat, WIDTH, HEIGHT, WIDTH + 5, HEIGHT + 5) == 0.5)

# kinds
check("a label is lower case with spaces as underscores; an alias is the kind's", convert.kind_of("Red Cube", V) == "red_cube" and convert.kind_of(" cube ", V) == "red_cube"
      and convert.kind_of("RED BLOCK", V) == "red_cube" and convert.kind_of("blue ball", V) == "blue_ball")
check("a label outside the vocabulary is none", convert.kind_of("lamp", V) is None)


def run(items, depth=flat, segment="vision.point", vocab=V, assoc=0.15):
    return convert.detections(items, segment, vocab, INTRINSICS, M, depth, cfg.unscored_confidence, assoc, "robot-er2", EVIDENCE)


found, dropped, unranged = run([{"label": "red cube", "x": 320.0, "y": 240.0, "confidence": None}])
d = found[0]
check("a point with a depth is a detection of seam 7's nine keys and an evidence", set(d) == {"kind", "x", "y", "radius", "z0", "z1", "range_m", "confidence", "source", "evidence"} and d["kind"] == "red_cube"
      and d["source"] == "perception:robot-er2", d)
ex, ey, _ = convert.at_depth(M, INTRINSICS, 320.0, 240.0, 0.5)
ex += V["red_cube"]["radius_m"]       # straight ahead: the centre is the face's point and the nominal half width behind it
check("its place is the pixel at the depth and the kind's radius_m behind it, since a depth is the near face's; its range is the planar distance to that centre", close(d["x"], ex, 1e-4) and close(d["y"], ey, 1e-4) and close(d["range_m"], math.hypot(ex, ey), 1e-4), d)
check("the radius and the band are the vocabulary's nominal; the model gave no score, so the profile's confidence, and the evidence says so", d["radius"] == 0.025 and (d["z0"], d["z1"]) == (0.0, 0.05)
      and d["confidence"] == 0.5 and d["evidence"]["scored"] is False and d["evidence"]["ranged_by"] == "depth" and d["evidence"]["px"] == [320.0, 240.0]
      and d["evidence"]["request_sha256"] == "a" * 64 and d["evidence"]["answer_seq"] == 1, d["evidence"])
check("the evidence carries no image data", not any("data" in k for k in d["evidence"]))
scored = run([{"label": "red cube", "x": 320.0, "y": 240.0, "confidence": 0.9}])[0][0]
check("a model's own score is used, and is scored", scored["confidence"] == 0.9 and scored["evidence"]["scored"] is True)
bigger = run([{"label": "red cube", "x": 320.0, "y": 240.0, "confidence": None}], depth=[300] * (WIDTH * HEIGHT))[0][0]
check("a cube that looks bigger or nearer does not change a point's radius: it is the profile's nominal, never read from the scene (3.8.5 rule 2)", bigger["radius"] == d["radius"] == V["red_cube"]["radius_m"])

aside = run([{"label": "red cube", "x": 520.0, "y": 240.0, "confidence": None}])[0][0]
fx, fy, _ = convert.at_depth(M, INTRINSICS, 520.0, 240.0, 0.5)
step = (aside["x"] - fx, aside["y"] - fy)
ray = (fx - M["x_m"], fy - M["y_m"])
check("... to the side of the picture too: the step is radius_m long, level, and away from the camera, not from the robot's middle", close(math.hypot(*step), V["red_cube"]["radius_m"], 2e-4)
      and close(step[0] * ray[1] - step[1] * ray[0], 0.0, 2e-4) and step[0] * ray[0] + step[1] * ray[1] > 0, (step, ray))
# a thing cut by the picture's side: only its direction is known (free-merged-3, 2026-12-30: slivers of a blue bed at pixels 3.2 and 638.72 became two blue cubes)
half_px = V["red_cube"]["radius_m"] / 0.5 * INTRINSICS["fx"]
cut_at = lambda u, **k: run([{"label": "red cube", "x": u, "y": 240.0, "confidence": None}], **k)[0][0]["evidence"].get("cut", False)
check("a point so near the picture's side that a thing of that width, there, would reach past it is marked cut, on both sides", cut_at(3.2) and cut_at(638.72) and cut_at(half_px - 1) and cut_at(WIDTH - half_px + 1))
check("... and one that fits in the picture is not", not cut_at(half_px + 1) and not cut_at(WIDTH - half_px - 1) and not cut_at(320.0))
check("... the farther it is the narrower it looks: the same pixel can be cut near by and whole far off", cut_at(half_px - 5) and not cut_at(half_px - 5, depth=[2000] * (WIDTH * HEIGHT)))
box_at = lambda x0, x1: run([{"label": "red cube", "box": {"x0": x0, "y0": 200.0, "x1": x1, "y1": 260.0}, "confidence": None}], segment="vision.detect")[0][0]["evidence"].get("cut", False)
check("a box that touches the picture's side is cut; one that does not is whole", box_at(0.0, 30.0) and box_at(600.0, float(WIDTH)) and not box_at(4.0, 34.0))
pair = run([{"label": "red cube", "x": half_px - 1, "y": 240.0, "confidence": None}, {"label": "red cube", "x": half_px + 1, "y": 240.0, "confidence": None}])[0]
check("two answers for one thing, one of them cut: the whole one is kept", len(pair) == 1 and not pair[0]["evidence"].get("cut"), pair)

nodepth, _, _ = run([{"label": "red cube", "x": 320.0, "y": 300.0, "confidence": None}], depth=None)
n = nodepth[0]
mid = (V["red_cube"]["z0"] + V["red_cube"]["z1"]) / 2
gp = convert.on_plane(M, INTRINSICS, 320.0, 300.0, mid)
check("with no depth a point is ranged by the ground plane at the object's middle height, and says so", n["evidence"]["ranged_by"] == "ground_plane" and close(n["x"], gp[0][0], 1e-4), n)
holes_all = [0] * (WIDTH * HEIGHT)
fall, _, _ = run([{"label": "red cube", "x": 320.0, "y": 300.0, "confidence": None}], depth=holes_all)
check("with a depth of no return (Q37 C) the ground plane is the fallback", fall[0]["evidence"]["ranged_by"] == "ground_plane")
none, _, unr = run([{"label": "red cube", "x": 320.0, "y": 5.0, "confidence": None}], depth=None)
check("a pixel above the horizon with no depth is not a detection, and is counted", none == [] and unr == 1)

found, dropped, _ = run([{"label": "lamp", "x": 10.0, "y": 10.0, "confidence": None}, {"label": "Lamp", "x": 20.0, "y": 20.0, "confidence": None},
                         {"label": "blue ball", "x": 400.0, "y": 300.0, "confidence": None}])
check("a label outside the vocabulary is dropped and counted by label, never a kind", [d["kind"] for d in found] == ["blue_ball"] and dropped == [{"label": "lamp", "n": 1}, {"label": "Lamp", "n": 1}], dropped)
near = run([{"label": "red cube", "x": 320.0, "y": 240.0, "confidence": None}, {"label": "cube", "x": 322.0, "y": 240.0, "confidence": None}])[0]
check("two detections of a kind within assoc_m in one answer are one (the semantic map counts one sighting per detection)", len(near) == 1, near)
apart = run([{"label": "red cube", "x": 200.0, "y": 240.0, "confidence": None}, {"label": "cube", "x": 440.0, "y": 240.0, "confidence": None}])[0]
check("two a metre apart are two", len(apart) == 2)
other = run([{"label": "red cube", "x": 320.0, "y": 240.0, "confidence": None}, {"label": "blue ball", "x": 320.0, "y": 240.0, "confidence": None}])[0]
check("two kinds at one place are two", {d["kind"] for d in other} == {"red_cube", "blue_ball"})

# detect: a box, placed by its bottom centre, its size from the width at the range, clamped
box = {"label": "red cube", "box": {"x0": 300.0, "y0": 200.0, "x1": 340.0, "y1": 260.0}, "confidence": None}
bd = run([box], segment="vision.detect")[0][0]
bx, by, _ = convert.at_depth(M, INTRINSICS, 320.0, 260.0, 0.5)
check("a box is placed by its bottom centre, the kind's radius_m behind the face the depth is of", close(bd["x"], bx + V["red_cube"]["radius_m"], 1e-4) and bd["evidence"]["px"] == [300.0, 200.0, 340.0, 260.0], bd)
check("its radius is half its width at the range, 20 px at 0.5 m of fx 465.6", close(bd["radius"], 20 * 0.5 / INTRINSICS["fx"], 1e-4), bd["radius"])
vocab = {**V, "red_cube": {**V["red_cube"], "radius_min_m": 0.03, "radius_max_m": 0.04}}
check("a measured radius is clamped to the vocabulary's range", run([box], segment="vision.detect", vocab=vocab)[0][0]["radius"] == 0.03)
from outpost_perception import imageclient
from runfile.cameracontract import CAMERA_CONTRACT
check("the image socket's contract this process reads is the camera contract's (RFC-0053 4.6: 2 since camera.image)", imageclient.IMAGE_CONTRACT == CAMERA_CONTRACT == 2, (imageclient.IMAGE_CONTRACT, CAMERA_CONTRACT))

# ---- a thing the goal names, too near for the depth camera (decide-near's ball, 2026-12-30: named four times from 0.33 m, and the navigator never heard of it) ----
blind = [0] * (WIDTH * HEIGHT)
named = {**V, "ball": {"radius_m": 0.08, "z0": 0.0, "z1": 0.3, "depth_only": True}}


def near_of(v, u=320.0, depth=blind, label="ball", near_m=0.8, far_m=4.0):
    got = []
    found = convert.detections([{"label": label, "x": u, "y": v, "confidence": None}], "vision.point", named, INTRINSICS, M, depth, cfg.unscored_confidence, 0.15, "m", EVIDENCE, near_m=near_m, far_m=far_m, too_near=got)
    return found, got


(found, _, unranged), got = near_of(258.0)
floor = convert.on_plane(M, INTRINSICS, 320.0, 258.0, 0.0)
check("a named thing with no depth, over floor nearer than the camera measures, is too near: a direction, and never a detection", found == [] and unranged == 1 and [n["kind"] for n in got] == ["ball"], (found, got))
check("... with the floor it hides as the farthest it can be", bool(got) and floor[1] < 0.8 and close(got[0]["x"], floor[0][0], 1e-3) and close(got[0]["y"], floor[0][1], 1e-3), (got, floor))
# the ball of 2026-12-30 at 0.6 m: the model points at its middle, over floor the camera could measure, and there is no depth there
hole = [0 if 100 <= i // WIDTH <= 300 else 2000 for i in range(WIDTH * HEIGHT)]
mid = convert.on_plane(M, INTRINSICS, 320.0, 180.0, 0.0)
_, got = near_of(180.0, depth=hole)
check("one with no depth over floor the camera measures is too near as well: something hides that floor", 0.8 < mid[1] < 3.6 and [n["kind"] for n in got] == ["ball"], (mid, got))
edge = (M["x_m"] + (mid[0][0] - M["x_m"]) * 0.8 / mid[1], M["y_m"] + (mid[0][1] - M["y_m"]) * 0.8 / mid[1])
check("... and is at most the camera's least depth away, not as far as that floor", bool(got) and close(got[0]["x"], edge[0], 1e-3) and close(got[0]["y"], edge[1], 1e-3), (got, edge))
check("... not over floor beyond the camera's reach: no depth is right there", near_of(180.0, depth=hole, far_m=mid[1])[1] == [])
check("... nor from a depth picture with no reading at all: that camera measured nothing", near_of(180.0)[1] == [])
check("... nor one above the horizon, a thing on a shelf", near_of(20.0)[1] == [])
check("... nor one with a depth: it is a detection", near_of(258.0, depth=flat)[1] == [] and len(near_of(258.0, depth=flat)[0][0]) == 1)
check("a listed kind keeps its place by the floor", near_of(258.0, label="red cube")[1] == [] and len(near_of(258.0, label="red cube")[0][0]) == 1)

check.done()
