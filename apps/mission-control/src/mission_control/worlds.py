"""The worlds a simulated robot can be brought up in, and the site each one has (RFC-0048 points 1 and 4), read through the Observatory's API (AGENTS.md
rule 3: Mission Control never opens a scene file). A world is a scene of the repository that is not a challenge's seed, an evaluation's copy or a scene
sent by content; the host service brings a robot up in it by its id. A simulated robot's site is derived, never chosen: one per world, made the first
time a robot is brought up in it, with the scene's rooms as its areas and its dock where the scene starts the robot."""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .errors import ApiError
from .mapsave import OBSERVATORY_TIMEOUT_S, _observatory

WORLD_ID = re.compile(r"[a-z0-9][a-z0-9_-]*")
NOT_WORLDS = ("challenge", "go-to evaluation", "no layout")      # a course's seed, an evaluation's copy, an imported run's "unmapped": never a world to bring a robot up in
SITE_KIND = "world {}"                              # the kind of a world's site, which finds it again


def scene_id(path: str) -> str:
    """`.../scenes/apartment/scene.json` -> `apartment`: the folder names the scene, as in the Observatory's data folder."""
    return Path(path).parent.name


def _get(base: str, path: str) -> dict:
    with urllib.request.urlopen(f"{base}{path}", timeout=OBSERVATORY_TIMEOUT_S) as resp:
        return json.loads(resp.read())


def is_world(scene: dict) -> bool:
    sid = scene.get("id") or ""
    return bool(WORLD_ID.fullmatch(sid)) and not sid.startswith("scene-") and scene.get("kind") not in NOT_WORLDS and bool(scene.get("name"))


def listing(mc, rid: str) -> dict:
    """`{worlds: [{id, name, kind}], default, why?}`: the Observatory's scenes that are worlds; `default` is the world the robot is up in, if it is (the
    card offers it first). No Observatory named, or none answering: no worlds and `why` says which."""
    mc.robot(rid)
    envs = mc.environments
    env = envs.chosen(rid) if envs is not None and envs.has(rid) else None
    row = next((r for r in mc.robot_environments(rid) if r.get("environment") == env), None) if env else None
    out = {"worlds": [], "default": (row or {}).get("world")}
    try:
        base = _observatory(mc, rid)
    except ApiError:
        return {**out, "why": "No Observatory is named on this machine: say where it is in the installation file's `observatory`."}
    try:
        scenes = _get(base, "/api/v1/scenes").get("scenes") or []
    except (urllib.error.URLError, OSError, ValueError, AttributeError) as exc:
        return {**out, "why": f"the Observatory at {base} did not answer: {exc}"}
    worlds = sorted(({"id": s["id"], "name": s["name"], "kind": s.get("kind")} for s in scenes if isinstance(s, dict) and is_world(s)), key=lambda w: w["name"])
    return {**out, "worlds": worlds}


def start_for(scene: dict, robot: str):
    """Where `robot` starts in a scene as the Observatory gives it: `starts[robot]`, else `starts["default"]`, else None."""
    starts = scene.get("starts")
    if not isinstance(starts, dict):
        return None
    v = starts.get(robot, starts.get("default"))
    return list(v) if isinstance(v, list) and len(v) == 3 else None


def site_of(mc, rid: str, world: str) -> dict:
    """The world's site, made the first time: `{site, made}` or `{site: None, why}`. Made with the scene's rooms as its areas, and its dock where the
    scene starts this robot (set once, as a run's first placed start would set it: `Sites.set_dock_if_unset`). Nothing here fails a bring-up: the
    robot is up whether or not its world's site could be made."""
    sites = mc.sites
    kind = SITE_KIND.format(world)
    have = next((s for s in sites.list() if s.get("kind") == kind), None)
    if have is not None:
        return {"site": have["id"], "made": False}
    try:
        scene = _get(_observatory(mc, rid), f"/api/v1/scenes/{urllib.parse.quote(world)}")
    except (ApiError, urllib.error.URLError, OSError, ValueError) as exc:
        return {"site": None, "why": f"the world's site was not made: its scene could not be read from the Observatory ({exc})"}
    name = scene.get("name") or world
    if any(s.get("name") == name for s in sites.list()):
        name = f"{name} ({world})"
    site = sites.create(name, kind)
    for room in scene.get("rooms") or []:
        try:
            x0, x1, y0, y1 = (float(room[k]) for k in ("x0", "x1", "y0", "y1"))
            sites.create_area(site["id"], room["name"], "room", [[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
        except (KeyError, TypeError, ValueError, ApiError):
            continue        # a room the site cannot hold (a duplicate name, a bad outline) is left out, not a failed bring-up
    start = start_for(scene, rid)
    if start is not None:
        sites.set_dock_if_unset(site["id"], {"x": start[0], "y": start[1], "yaw": start[2], "frame": "site", "set_from": "world_start", "robot": rid})
    return {"site": site["id"], "made": True}
