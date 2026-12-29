"""The duck's world file for a lab scene (RFC-0028 step 2, moved from outpost_runner.scene.mjcf): MuJoCo XML made from Pollen's
`scene_backlash.xml`. It lives here, beside the duck's reset and not in simulator.py (which is processes), because it is the one
place that knows Pollen's scene file and MuJoCo's geom syntax; the runner asks `outpost_host.world(host, scene)` and takes the path.

The scene is read by shape, not by type (the runner's `Scene` is not importable here), so a scene is anything with `id`, `boxes` and
`floors`, each piece a `outpost_runner.scene.Box`'s name, cx, cy, hx, hy, z0, z1 and yaw. A piece may have a `colour` and a `shape`, and
a scene `objects`, `markings` and `ground` (runfile.scenefile): one with none is written as it was before they existed, to the letter."""

from __future__ import annotations

import math
import os
from pathlib import Path
from xml.sax.saxutils import escape

from runfile.scenefile import mark_top, object_shapes

from outpost_host.host import Host

WALL_RGBA = "0.75 0.75 0.78 1"
FLOOR_RGBA = "0.45 0.5 0.55 1"
LOW_RGBA = "0.35 0.25 0.35 1"       # a floor whose top is below 0: beyond a drop


def _name(text: str) -> str:
    return escape(text, {'"': "&quot;"})        # a person or a model names things: a name is text, never a part of the file


def _rgba(colour) -> str:
    return " ".join(f"{v:g}" for v in colour)


def _loose(o: dict) -> str:
    """A thing to be found (`objects`), as the LEGO robots' world has it: `obj/<id>`, standing on the floor, with its parts when it has some."""
    out = []
    for q in object_shapes(o):
        (hx, hy, hz), (x, y, z), yaw = q["half"], q["pos"], q["yaw"]
        kind, size = {"box": ("box", (hx, hy, hz)), "cylinder": ("cylinder", (hx, hz)), "ball": ("sphere", (hx,))}[q["shape"]]
        out.append(f'<geom name="{_name(q["name"])}" type="{kind}" size="{" ".join(f"{v:.4f}" for v in size)}" pos="{x:.4f} {y:.4f} {z:.4f}" '
                   f'quat="{math.cos(yaw / 2):.6f} 0 0 {math.sin(yaw / 2):.6f}" rgba="{_rgba(q["colour"])}"/>')
    return "\n        ".join(out)


def _mark(i: int, n: int, k: dict) -> str:
    """Paint: drawn, and touched by nothing."""
    hz, yaw = mark_top(i, n) / 2, k["yaw"]
    return (f'<geom name="mark/{i}" type="box" size="{k["hx"]:.4f} {k["hy"]:.4f} {hz:.6f}" pos="{k["cx"]:.4f} {k["cy"]:.4f} {hz:.6f}" '
            f'quat="{math.cos(yaw / 2):.6f} 0 0 {math.sin(yaw / 2):.6f}" rgba="{_rgba(k["colour"])}" contype="0" conaffinity="0"/>')


def _geom(b, rgba: str) -> str:
    hz = (b.z1 - b.z0) / 2
    rgba = _rgba(b.colour) if getattr(b, "colour", None) else rgba
    if getattr(b, "shape", "box") == "cylinder":
        return f'<geom name="{_name(b.name)}" type="cylinder" size="{b.hx:.4f} {hz:.4f}" pos="{b.cx:.4f} {b.cy:.4f} {b.z0 + hz:.4f}" rgba="{rgba}"/>'
    qw, qz = math.cos(b.yaw / 2), math.sin(b.yaw / 2)       # a quaternion: the angle unit is the robot file's compiler's
    return (f'<geom name="{_name(b.name)}" type="box" size="{b.hx:.4f} {b.hy:.4f} {hz:.4f}" pos="{b.cx:.4f} {b.cy:.4f} {b.z0 + hz:.4f}" '
            f'quat="{qw:.6f} 0 0 {qz:.6f}" rgba="{rgba}"/>')


def world_file(host: Host, scene_id: str, out: Path | None = None) -> Path:
    """Where `world` writes the scene file of the scene named `scene_id` (default under the host's scenarios): what a probe resets to
    again, a world an earlier run wrote."""
    return (host.scenarios if out is None else Path(out)) / scene_id / "scene.xml"


def world(host: Host, scene, out: Path | None = None) -> Path:
    """The simulator's scene file, in the scenario's own folder under `out` (default: the host's scenarios), never upstream's
    (Pollen's scene folder, Host.scene_dir): upstream's scene_backlash.xml (its keyframes), the full-collision backlash robot by
    absolute path, `assets` linked (the robot's meshdir is relative to the scene file), and the floor plane replaced by the
    scene's slabs and boxes."""
    upstream = host.scene_dir
    p = world_file(host, scene.id, out)
    folder = p.parent
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / "assets").exists():
        os.symlink(upstream / "assets", folder / "assets")
    source = (upstream / "scene_backlash.xml").read_text()
    include = '<include file="robot_groundcontact_backlash.xml" />'
    floor = '<geom name="floor" size="0 0 0.05" pos="0 0 0" type="plane" material="groundplane" />'
    if source.count(include) != 1 or source.count(floor) != 1:
        raise RuntimeError("upstream scene_backlash.xml changed shape; update outpost_host.duckworld")
    ground, marks = getattr(scene, "ground", None), getattr(scene, "markings", None) or []
    floor_rgba = _rgba(ground["colour"]) if ground else FLOOR_RGBA
    geoms = ([_geom(f, LOW_RGBA if f.z1 < -1e-6 else floor_rgba) for f in scene.floors] + [_geom(b, WALL_RGBA) for b in scene.boxes]
             + [_loose(o) for o in getattr(scene, "objects", None) or []] + [_mark(i, len(marks), k) for i, k in enumerate(marks)])
    text = source.replace(include, f'<include file="{upstream / "robot_allcollisions_backlash.xml"}" />')
    text = text.replace(floor, "\n        ".join(geoms))
    p.write_text(f"<!-- Generated by robotics-lab simhost ({scene.id}); do not edit. -->\n" + text)
    return p
