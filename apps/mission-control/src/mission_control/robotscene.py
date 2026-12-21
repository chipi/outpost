"""The scene a robot's chosen environment names, for the home map's Scene layer, read through the Observatory's API (`GET /api/v1/scenes/<id>`,
never a scene file: AGENTS.md rule 3). The entry names its scene by path (`scenes/<id>/scene.json`); the Observatory keeps one scene per id, in
a folder of that name, and answers 404 for an id it does not have. A robot with no entries, an entry that names no scene, no Observatory named,
or none answering: `scene` is None and `why` says which, never an error the page must catch."""

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .errors import ApiError
from .mapsave import OBSERVATORY_TIMEOUT_S, _observatory

SCENE_KEYS = ("id", "name", "kind", "frame", "bounds", "rooms", "boxes", "hazards")


def scene_id(path: str) -> str:
    """`.../scenes/apartment/scene.json` -> `apartment`: the folder names the scene, as in the Observatory's data folder."""
    return Path(path).parent.name


def of_robot(mc, rid: str) -> dict:
    """`{environment, scene_id, spawn, scene, why?}`: the scene in the world frame (`frame` as the Observatory gives it) and the entry's spawn
    `[x, y, yaw]`, where the robot stands in that frame when it is brought up."""
    mc.robot(rid)
    envs = mc.environments
    env = envs.chosen(rid) if envs is not None and envs.has(rid) else None
    row = next((r for r in mc.robot_environments(rid) if r.get("environment") == env), None) if env else None
    out = {"environment": env, "scene_id": None, "spawn": (row or {}).get("spawn"), "scene": None}
    if row is None:
        return {**out, "why": f"{rid} has no environment entry: its robot file binds it, and names no scene"}
    if not row.get("scene"):
        return {**out, "why": f"{rid}'s {env} entry names no scene"}
    sid = scene_id(row["scene"])
    out["scene_id"] = sid
    try:
        base = _observatory(mc, rid)
    except ApiError:
        return {**out, "why": "No Observatory is named on this machine: say where it is in the installation file's `observatory`."}
    try:
        with urllib.request.urlopen(f"{base}/api/v1/scenes/{urllib.parse.quote(sid)}", timeout=OBSERVATORY_TIMEOUT_S) as resp:
            sc = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        why = f"the Observatory has no scene {sid!r}" if exc.code == 404 else f"the Observatory answered {exc.code} for the scene {sid!r}"
        return {**out, "why": why}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {**out, "why": f"the Observatory at {base} did not answer: {exc}"}
    return {**out, "scene": {k: sc.get(k) for k in SCENE_KEYS}}
