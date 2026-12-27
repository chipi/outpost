"""What the score should be, worked out from the scene and the camera's stated mount with the oracle's own maths (never `convert`): the world point a model's pixel names, and what the check does with it.

`predict` takes the answers the process recorded (the pixel the model named: `evidence.px`) and the pose of each capture, and gives, per answer, the detections it should have made and the check's
pairing of them. The test compares that with what the shipped code did: any gap is a mount, axis, colour or timing error in one of the two, and the pin test says the oracle's side is right.
"""

import math

import oracle as O
import world

WINDOW = 2          # the depth at a pixel is the median of the non-zero values in the 5 x 5 square round it (what `convert.depth_at` does; written again here from its stated rule)
MATCH_M = 0.25      # the check's limit, written again here from its stated rule (the operator, 2026-12-27): further from every object of its kind is a false detection
ASSOC_M = 0.15      # a second detection of a kind within this of the first is the same sighting


def depth_at(camera: O.Camera, pose, solids, u: float, v: float):
    """The median of the non-zero depths in the window round pixel (u, v), the depths cast by the oracle's ray tracer and zeroed outside the camera's band; None for none."""
    vals = []
    for j in range(int(v) - WINDOW, int(v) + WINDOW + 1):
        for i in range(int(u) - WINDOW, int(u) + WINDOW + 1):
            if 0 <= i < camera.width and 0 <= j < camera.height:
                o, d = camera.ray(pose, i + 0.5, j + 0.5)
                t, _ = O.first_hit(o, d, solids)
                if t is not None and camera.range_min_m <= t <= camera.range_m:
                    vals.append(int(t * 1000.0 + 0.5))
    vals.sort()
    if not vals:
        return None
    n = len(vals)
    return (vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2.0) / 1000.0


def world_point(camera: O.Camera, pose, solids, u: float, v: float, plane_z: float, with_depth: bool = True):
    """(x, y, ranged_by) of the world point a pixel names: at the depth the face gives there, else where the pixel's ray meets the horizontal plane at `plane_z`; None when it meets neither."""
    o, d = camera.ray(pose, u, v)
    z = depth_at(camera, pose, solids, u, v) if with_depth else None
    if z is not None:       # the face's point, then the cube's centre: half its width farther from the camera, level (the centre is 0.050 to 0.071 m behind the face of a turned cube)
        fx, fy = o[0] + z * d[0], o[1] + z * d[1]
        run = math.hypot(fx - o[0], fy - o[1])
        return (fx + world.CUBE_HALF_M * (fx - o[0]) / run, fy + world.CUBE_HALF_M * (fy - o[1]) / run, "depth")
    if d[2] > -1e-9:
        return None
    t = (plane_z - o[2]) / d[2]
    return (o[0] + t * d[0], o[1] + t * d[1], "ground_plane") if t > 0 else None


def predict(camera: O.Camera, log: list, solids: list, objects: list, segment: str = "vision.point", with_depth: bool = True) -> list:
    """Per request of the oracle's log (`(pose, [{id, label, px}])`): {"dets": [(kind, x, y, ranged_by)], "pairs": [(kind, object id or None, error)], "false": n}. The kind is what the model said
    ("red cube" is red_cube), the point is where its pixel falls in the world, the pairing is the check's rule (nearest unmatched object of the kind, in order)."""
    out = []
    for pose, named in log:
        dets = []
        for n in named:
            kind = "_".join(n["label"].lower().split())
            if kind not in world.KINDS:
                continue                                              # outside the vocabulary: the process drops it and counts it
            px = n["px"]
            if segment == "vision.point":
                u, v, plane = px[0], px[1], 0.05                          # a point is the object's middle: the vocabulary's z0 0 and z1 0.1
            else:
                u, v, plane = (px[0] + px[2]) / 2.0, px[3], 0.0           # a box is placed by its bottom centre, on the floor
            got = world_point(camera, pose, solids, u, v, plane, with_depth)
            if got is not None and not any(k == kind and math.hypot(x - got[0], y - got[1]) <= ASSOC_M for k, x, y, _ in dets):
                dets.append((kind, got[0], got[1], got[2]))
        pairs, taken, false = [], set(), 0
        for kind, x, y, by in dets:
            far = by == "ground_plane" and math.hypot(x - pose[0], y - pose[1]) >= 3.5
            near = sorted((math.hypot(o["pose"]["x"] - x, o["pose"]["y"] - y), i) for i, o in enumerate(objects) if o["kind"] == kind and i not in taken)
            if not near or near[0][0] > MATCH_M:
                false += 1
                pairs.append((kind, None, None, False))
                continue
            err, i = near[0]
            taken.add(i)
            pairs.append((kind, objects[i]["id"], err, far))
        out.append({"dets": dets, "pairs": pairs, "false": false})
    return out


def in_field(camera: O.Camera, hfov_half_rad: float, pose, obj) -> bool:
    """The check's own notion of a cube in view, restated: within the camera's band and the horizontal field (occlusion not modelled)."""
    pos, fwd, _, _ = camera.frame(pose)
    dx, dy = obj["pose"]["x"] - pos[0], obj["pose"]["y"] - pos[1]
    r = math.hypot(dx, dy)
    if not camera.range_min_m <= r <= camera.range_m:
        return False
    return abs(math.atan2(dx * fwd[1] - dy * fwd[0], dx * fwd[0] + dy * fwd[1])) <= hfov_half_rad
