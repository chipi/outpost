"""A model's answer into detections (RFC-0053 3.8.1): the item's pixel, the camera's intrinsics and the profile's mount, with the depth at that pixel when the frame has one, else the ground plane.

The result is a robot-relative disc, x ahead and y left (the convention of `outpost_runner.sim_camera`), at the pose of the capture and never in the map frame. Pure functions on numbers: no clock,
no socket, no scene. A nominal size is a declared prior of the profile's vocabulary; nothing is read from the scene (a test changes the scene's cube and the radius does not move).

Frames. The camera's frame is OpenCV's (x right, y down, z forward, the optical axis); its depth is the z along that axis, not the ray's length (RFC-0053 4.3). The sensor's own frame is REP-103's
(x forward, y left, z up), so a camera point (X, Y, Z) is (Z, -X, -Y) there. The mount puts that frame in the robot's: a translation (x_m, y_m, z_m) and the rotation of roll, pitch and yaw about fixed
axes, R = Rz(yaw) Ry(pitch) Rx(roll), with REP-103's sign: a positive pitch tilts the camera DOWN. The robot's z is the height above the floor, which the profile's `z_m` of the mount and the
vocabulary's `z0` and `z1` share.
"""

import math
import statistics

DEPTH_HALF_WINDOW = 2       # chosen: the depth at a pixel is the median of the valid values in the (2 * 2 + 1) square round it (Q37, option A)
REACH = 0.9              # of the camera's range: floor this near should have a depth, with room for the mount's tilt being a little off


def _rotation(roll_deg: float, pitch_deg: float, yaw_deg: float) -> tuple:
    r, p, y = (math.radians(a) for a in (roll_deg, pitch_deg, yaw_deg))
    cr, sr, cp, sp, cy, sy = math.cos(r), math.sin(r), math.cos(p), math.sin(p), math.cos(y), math.sin(y)
    return ((cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr),
            (sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr),
            (-sp, cp * sr, cp * cr))


def _apply(rot: tuple, v: tuple) -> tuple:
    return tuple(sum(rot[i][j] * v[j] for j in range(3)) for i in range(3))


def to_robot(mount: dict, cam: tuple) -> tuple:
    """A camera-frame point (X right, Y down, Z forward), in metres, in the robot's frame (x ahead, y left, z up)."""
    x, y, z = _apply(_rotation(mount["roll_deg"], mount["pitch_deg"], mount["yaw_deg"]), (cam[2], -cam[0], -cam[1]))
    return (x + mount["x_m"], y + mount["y_m"], z + mount["z_m"])


def at_depth(mount: dict, intr: dict, u: float, v: float, z: float) -> tuple:
    """The pixel (u, v) at depth `z` along the optical axis, in the robot's frame."""
    return to_robot(mount, ((u - intr["cx"]) / intr["fx"] * z, (v - intr["cy"]) / intr["fy"] * z, z))


def on_plane(mount: dict, intr: dict, u: float, v: float, plane_z: float) -> tuple | None:
    """The pixel's ray from the camera met with the horizontal plane at height `plane_z` (the floor, or an object's middle): (robot-frame point, the distance along the optical axis), or None when the
    ray is level with the plane or points away from it (a pixel above the horizon has no ground range)."""
    rot = _rotation(mount["roll_deg"], mount["pitch_deg"], mount["yaw_deg"])
    d = _apply(rot, (1.0, -(u - intr["cx"]) / intr["fx"], -(v - intr["cy"]) / intr["fy"]))
    if d[2] > -1e-9:
        return None
    t = (plane_z - mount["z_m"]) / d[2]
    if t <= 0:
        return None
    return (mount["x_m"] + t * d[0], mount["y_m"] + t * d[1], plane_z), t     # d is unit length in the sensor's x: t is the optical axis's distance


def behind_face(mount: dict, point: tuple, by_m: float) -> tuple:
    """The centre of an object whose near face is at `point`: `by_m` farther from the camera, level. A depth is the face's, and a detection's place is the disc's centre."""
    dx, dy = point[0] - mount["x_m"], point[1] - mount["y_m"]
    d = math.hypot(dx, dy)
    return (point[0] + by_m * dx / d, point[1] + by_m * dy / d, point[2]) if d > 1e-9 else point


def depth_at(depth: list, width: int, height: int, u: float, v: float, half: int = DEPTH_HALF_WINDOW) -> float | None:
    """The depth, metres, at pixel (u, v): the median of the valid values (0 is no return) in the window round it; None when the window holds none. `depth` is the row-major uint16 millimetres."""
    cx, cy = min(max(int(u), 0), width - 1), min(max(int(v), 0), height - 1)
    found = [depth[y * width + x] for y in range(max(cy - half, 0), min(cy + half, height - 1) + 1) for x in range(max(cx - half, 0), min(cx + half, width - 1) + 1) if depth[y * width + x] > 0]
    return statistics.median(found) / 1000.0 if found else None


def normalise(label: str) -> str:
    """The rule of `SemanticMap.kind_of`: lower case, trimmed, spaces to underscores (`Red cube` is `red_cube`)."""
    return "_".join(str(label).strip().lower().split())


def kind_of(label: str, vocabulary: dict) -> str | None:
    """The vocabulary's kind a model's label names (its own name or an alias, after `normalise`), None for a label outside it."""
    name = normalise(label)
    if name in vocabulary:
        return name
    for kind, row in vocabulary.items():
        if name in (normalise(a) for a in row.get("aliases", ())):
            return kind
    return None


def is_cut(row: dict, box: dict | None, u: float, z: float, intr: dict) -> bool:
    """Whether the picture's side cuts the thing: a box that touches it, or a point so near it that a thing of the kind's width at that distance would reach past it. What is seen is then a part,
    whose middle is not the thing's and whose size says nothing (a sliver of a blue bed is a blue cube)."""
    if box is not None:
        return box["x0"] < 1.0 or box["x1"] > intr["width"] - 1.0
    half = row["radius_m"] / z * intr["fx"]
    return u < half or u > intr["width"] - half


def hides(mount: dict, hit: tuple | None, depth: list | None, near_m: float, far_m: float) -> tuple | None:
    """The farthest (x, y) a thing with no depth can be at, when it must be nearer than the camera measures (`near_m`), else None. `hit`: the floor behind its pixel. Floor nearer than that is the farthest
    itself. Floor the camera reaches (`far_m`) has a depth unless something nearer is in the way (or the depth has a hole), so the thing is then within `near_m` along the ray."""
    if hit is None:
        return None
    (x, y, _), t = hit
    if t < near_m:
        return x, y
    if t < REACH * far_m and depth is not None and any(depth):
        return mount["x_m"] + (x - mount["x_m"]) * near_m / t, mount["y_m"] + (y - mount["y_m"]) * near_m / t
    return None


def detections(items: list, segment: str, vocabulary: dict, intr: dict, mount: dict, depth: list | None, unscored: float, assoc_m: float, model: str, evidence: dict,
               near_m: float = 0.0, far_m: float = 0.0, too_near: list | None = None) -> tuple:
    """(the answer's detections, `dropped`, the count that could not be given a range). Seam 7's nine keys and an `evidence` object; one detection per kind within `assoc_m` of another, since the
    semantic map counts one sighting per detection. One cut by the picture's side is marked `cut` in its evidence: its direction is known, its place is not. A row with `depth_only` (a thing the goal named, whose height nobody declared: `ask.Asker.begin`) is placed by a depth or not at all.
    `too_near`: a list that gets {kind, x, y} for each such thing that must be nearer than `near_m`, the least depth the camera measures (`hides`); (x, y) is the farthest it can be.
    A label outside the vocabulary is dropped and counted; an item with neither a depth nor a ground range is not a detection (counted, said by the caller)."""
    found, dropped, unranged = [], {}, 0
    for item in items:
        kind = kind_of(item["label"], vocabulary)
        if kind is None:
            dropped[item["label"]] = dropped.get(item["label"], 0) + 1
            continue
        row = vocabulary[kind]
        if segment == "vision.point":
            u, v, box = item["x"], item["y"], None
        else:
            b = item["box"]
            u, v, box = (b["x0"] + b["x1"]) / 2.0, b["y1"], b       # a box is placed by its bottom centre
        z = depth_at(depth, intr["width"], intr["height"], u, v) if depth is not None else None
        if z is not None:
            ranged, point = "depth", behind_face(mount, at_depth(mount, intr, u, v, z), row["radius_m"])
        elif row.get("depth_only"):
            unranged += 1
            at = hides(mount, on_plane(mount, intr, u, v, 0.0), depth, near_m, far_m) if too_near is not None else None
            if at is not None:
                too_near.append({"kind": kind, "x": round(at[0], 4), "y": round(at[1], 4)})
            continue
        else:
            plane = (row["z0"] + row["z1"]) / 2.0 if box is None else 0.0        # a point is the object's middle, a box's bottom edge is on the floor
            hit = on_plane(mount, intr, u, v, plane)
            if hit is None:
                unranged += 1
                continue
            (ranged, (point, z)) = ("ground_plane", hit)
        radius = row["radius_m"]
        if box is not None:
            radius = (box["x1"] - box["x0"]) / 2.0 * z / intr["fx"]
            radius = min(max(radius, row.get("radius_min_m", 0.0)), row.get("radius_max_m", math.inf))
        scored = item.get("confidence") is not None
        det = {"kind": kind, "x": round(point[0], 4), "y": round(point[1], 4), "radius": round(radius, 4), "z0": row["z0"], "z1": row["z1"],
               "range_m": round(math.hypot(point[0], point[1]), 4), "confidence": float(item["confidence"] if scored else unscored), "source": f"perception:{model}",
               "evidence": {**evidence, "px": [u, v] if box is None else [box["x0"], box["y0"], box["x1"], box["y1"]], "scored": scored, "ranged_by": ranged,
                            **({"cut": True} if is_cut(row, box, u, z, intr) else {})}}
        twin = next((d for d in found if d["kind"] == kind and math.hypot(d["x"] - det["x"], d["y"] - det["y"]) <= assoc_m), None)
        if twin is None:
            found.append(det)
        elif twin["evidence"].get("cut") and not det["evidence"].get("cut"):
            found[found.index(twin)] = det
    return found, [{"label": k, "n": n} for k, n in dropped.items()], unranged
