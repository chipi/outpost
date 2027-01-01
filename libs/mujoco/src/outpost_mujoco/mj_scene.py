"""scene.json's floor and boxes as static MuJoCo geoms (RFC-0037): the scene the MuJoCo world stands in.

    spec = mj_scene.scene_spec(boxes, bounds)        # or add_scene(spec, boxes, bounds) into the robot's spec
    text = mj_scene.scene_mjcf(boxes, bounds)        # the same as MJCF

`boxes` are world.Box (name, cx, cy, z0, z1, hx, hy, yaw), as World takes them. A box is a box geom of half-sizes (hx, hy, (z1 - z0) / 2)
about (cx, cy, (z0 + z1) / 2), turned by yaw about z. Boxes below the floor (the stairwell's steps) are kept, and
are seen through the scene's `drops` (its `hazards` of kind drop, x0, x1, y0, y1 each), where the floor has a hole; a scene that names none has one whole floor."""

import math

import mujoco

from runfile.scenefile import mark_top, object_shapes

GREY = [0.55, 0.55, 0.6, 1.0]
HIDDEN = 3          # a geom group MuJoCo does not draw unless asked
SLAB_M = 1.0        # how deep a hole's sides go: a stairwell has walls, and without them a camera would look under the floor into nothing


def floor_round(drops: list | tuple, area: tuple) -> list:
    """The floor `area` (x0, x1, y0, y1) without its `drops`, as rectangles that do not overlap: strips between the drops' y edges, each cut at the drops in it."""
    ax0, ax1, ay0, ay1 = area
    ys = sorted({ay0, ay1, *(min(max(y, ay0), ay1) for d in drops for y in d[2:])})
    out = []
    for y0, y1 in zip(ys, ys[1:]):
        x = ax0
        for dx0, dx1 in sorted((d[0], d[1]) for d in drops if d[2] < y1 and d[3] > y0):
            if min(dx0, ax1) > x:
                out.append((x, min(dx0, ax1), y0, y1))
            x = max(x, dx1)
        if x < ax1:
            out.append((x, ax1, y0, y1))
    return out


def add_scene(spec: "mujoco.MjSpec", boxes: list, bounds: list | None = None, objects: list | tuple = (), markings: list | tuple = (), ground: dict | None = None, drops: list | tuple = ()) -> None:
    """The floor and every box as static geoms of the spec's world body. Default contact bits (1 and 1): the robot's geoms (contype 2)
    collide with these and not with each other. `objects` are the scene file's (runfile.scenefile.objects_of): each a coloured box geom named `obj/<id>`, `size_m` its x, y and z,
    standing on the floor at its pose (its yaw about z), in its own `colour`, or its `parts` when it has some (object_shapes); nothing reads an object's identity from the name (the scene's own list is the truth).
    `markings` are paint, `mark/<i>`: drawn, and touched by nothing. `ground` gives the floor its colour."""
    if bounds is not None:
        x0, x1, y0, y1 = bounds
        centre, half = [(x0 + x1) / 2, (y0 + y1) / 2, 0.0], [(x1 - x0) / 2, (y1 - y0) / 2, 0.1]
    else:
        centre, half = [0.0, 0.0, 0.0], [5.0, 5.0, 0.1]
    # a room's light: an overhead directional light and an even ambient fill. MuJoCo's headlight sits at its default free camera, not at the
    # camera a frame is rendered from, so its diffuse part is off; without this a cube's sides rendered near black (the c9 frames, 2026-12-26)
    spec.visual.headlight.ambient = [0.55, 0.55, 0.55]
    spec.visual.headlight.diffuse = [0.0, 0.0, 0.0]
    spec.visual.headlight.specular = [0.0, 0.0, 0.0]
    spec.worldbody.add_light(name="room", type=mujoco.mjtLightType.mjLIGHT_DIRECTIONAL, pos=[centre[0], centre[1], 3.0], dir=[0.3, 0.2, -1.0],
                             diffuse=[0.45, 0.45, 0.45], specular=[0.0, 0.0, 0.0], castshadow=False)
    # a plane collides everywhere; its size is only what a renderer draws
    look = list(ground["colour"]) if ground else [0.85, 0.85, 0.82, 1.0]
    floor = spec.worldbody.add_geom(name="floor", type=mujoco.mjtGeom.mjGEOM_PLANE, pos=centre, size=half, rgba=look)
    if drops:
        # the plane still carries the robot and answers the distance rays, so a drive that stays off the hole is the drive it was; what a camera sees is the floor in pieces round it
        floor.group = HIDDEN
        for i, (fx0, fx1, fy0, fy1) in enumerate(floor_round(drops, (centre[0] - half[0], centre[0] + half[0], centre[1] - half[1], centre[1] + half[1]))):
            spec.worldbody.add_geom(name=f"floor_seen/{i}", type=mujoco.mjtGeom.mjGEOM_BOX, pos=[(fx0 + fx1) / 2, (fy0 + fy1) / 2, -SLAB_M / 2],
                                    size=[(fx1 - fx0) / 2, (fy1 - fy0) / 2, SLAB_M / 2], rgba=look, contype=0, conaffinity=0)
    for b in boxes:
        round_, half_z = b.shape == "cylinder", (b.z1 - b.z0) / 2
        spec.worldbody.add_geom(name=b.name, type=mujoco.mjtGeom.mjGEOM_CYLINDER if round_ else mujoco.mjtGeom.mjGEOM_BOX, pos=[b.cx, b.cy, (b.z0 + b.z1) / 2],
                                size=[b.hx, half_z, 0.0] if round_ else [b.hx, b.hy, half_z], quat=[math.cos(b.yaw / 2), 0.0, 0.0, math.sin(b.yaw / 2)],
                                rgba=list(b.colour or GREY))
    for o in objects:
        for q in object_shapes(o):
            hx, hy, hz = q["half"]
            kind, size = {"box": (mujoco.mjtGeom.mjGEOM_BOX, [hx, hy, hz]), "cylinder": (mujoco.mjtGeom.mjGEOM_CYLINDER, [hx, hz, 0.0]), "ball": (mujoco.mjtGeom.mjGEOM_SPHERE, [hx, 0.0, 0.0])}[q["shape"]]
            spec.worldbody.add_geom(name=q["name"], type=kind, pos=q["pos"], size=size, quat=[math.cos(q["yaw"] / 2), 0.0, 0.0, math.sin(q["yaw"] / 2)], rgba=list(q["colour"]))
    for i, k in enumerate(markings):
        top = mark_top(i, len(markings))
        spec.worldbody.add_geom(name=f"mark/{i}", type=mujoco.mjtGeom.mjGEOM_BOX, pos=[k["cx"], k["cy"], top / 2], size=[k["hx"], k["hy"], top / 2],
                                quat=[math.cos(k["yaw"] / 2), 0.0, 0.0, math.sin(k["yaw"] / 2)], rgba=list(k["colour"]), contype=0, conaffinity=0)


def scene_spec(boxes: list, bounds: list | None = None, objects: list | tuple = (), markings: list | tuple = (), ground: dict | None = None, drops: list | tuple = ()) -> "mujoco.MjSpec":
    spec = mujoco.MjSpec()
    add_scene(spec, boxes, bounds, objects, markings, ground, drops)
    return spec


def scene_mjcf(boxes: list, bounds: list | None = None, objects: list | tuple = (), markings: list | tuple = (), ground: dict | None = None, drops: list | tuple = ()) -> str:
    return scene_spec(boxes, bounds, objects, markings, ground, drops).to_xml()
