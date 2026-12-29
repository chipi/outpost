"""scene.json's floor and boxes as static MuJoCo geoms (RFC-0037): the scene the MuJoCo world stands in.

    spec = mj_scene.scene_spec(boxes, bounds)        # or add_scene(spec, boxes, bounds) into the robot's spec
    text = mj_scene.scene_mjcf(boxes, bounds)        # the same as MJCF

`boxes` are world.Box (name, cx, cy, z0, z1, hx, hy, yaw), as World takes them. A box is a box geom of half-sizes (hx, hy, (z1 - z0) / 2)
about (cx, cy, (z0 + z1) / 2), turned by yaw about z. Boxes below the floor (the stairwell's steps) are kept: they are in the scene,
and the floor plane hides them as it does in the 2D world."""

import math

import mujoco

from runfile.scenefile import mark_top, object_shapes

GREY = [0.55, 0.55, 0.6, 1.0]


def add_scene(spec: "mujoco.MjSpec", boxes: list, bounds: list | None = None, objects: list | tuple = (), markings: list | tuple = (), ground: dict | None = None) -> None:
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
    spec.worldbody.add_geom(name="floor", type=mujoco.mjtGeom.mjGEOM_PLANE, pos=centre, size=half, rgba=list(ground["colour"]) if ground else [0.85, 0.85, 0.82, 1.0])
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


def scene_spec(boxes: list, bounds: list | None = None, objects: list | tuple = (), markings: list | tuple = (), ground: dict | None = None) -> "mujoco.MjSpec":
    spec = mujoco.MjSpec()
    add_scene(spec, boxes, bounds, objects, markings, ground)
    return spec


def scene_mjcf(boxes: list, bounds: list | None = None, objects: list | tuple = (), markings: list | tuple = (), ground: dict | None = None) -> str:
    return scene_spec(boxes, bounds, objects, markings, ground).to_xml()
