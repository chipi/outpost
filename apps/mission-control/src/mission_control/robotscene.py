"""The world a robot runs in, for the home map (RFC-0048: the world chosen at bring-up), read through the Observatory's API (`GET /api/v1/scenes/<id>`,
never a scene file: AGENTS.md rule 3). The world is the one the host service brought the robot up in (its `/environments` row's `world`), else, until
step W5 takes them away, the scene its chosen entry names; where the robot starts is the host service's `start`, else the scene's `starts`, else the
entry's `spawn`. A robot with no entries, no world, no Observatory named, or none answering: `scene` is None and `why` says which, never an error the
page must catch."""

import json
import urllib.error
import urllib.parse
import urllib.request

from .errors import ApiError
from .mapsave import OBSERVATORY_TIMEOUT_S, _observatory
from .worlds import MADE, made_world, start_for

SCENE_KEYS = ("id", "name", "kind", "frame", "bounds", "rooms", "boxes", "hazards", "starts", "objects", "markings", "ground", "terrain")


def of_robot(mc, rid: str) -> dict:
    """`{environment, scene_id, spawn, running, scene, why?}`: the world the robot is up in (`running`), in the world frame (`frame` as the
    Observatory gives it), and where it started in it `[x, y, yaw]`. A robot that is not up is in no world (RFC-0048: an entry names none)."""
    mc.robot(rid)
    envs = mc.environments
    env = envs.chosen(rid) if envs is not None and envs.has(rid) else None
    row = next((r for r in mc.robot_environments(rid) if r.get("environment") == env), None) if env else None
    out = {"environment": env, "scene_id": None, "spawn": None, "running": False, "scene": None}
    if row is None:
        return {**out, "why": f"{rid} has no environment entry: its robot file binds it, and names no world"}
    if not row.get("world"):
        return {**out, "why": f"{rid} is not up in a world in {env}: the world is chosen when it is brought up"}
    sid, out["running"] = row["world"], True
    out["scene_id"] = sid
    out["spawn"] = row.get("start")
    try:
        base = _observatory(mc, rid)
    except ApiError:
        return {**out, "why": "No Observatory is named on this machine: say where it is in the installation file's `observatory`."}
    try:
        with urllib.request.urlopen(f"{base}/api/v1/scenes/{urllib.parse.quote(sid)}", timeout=OBSERVATORY_TIMEOUT_S) as resp:
            sc = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        if exc.code == 404 and MADE.fullmatch(sid):         # a made world nobody has run in yet: a run is what leaves the Observatory its copy
            try:
                sc = made_world(mc, rid, sid)["scene"]
                return {**out, "spawn": out["spawn"] or start_for(sc, rid), "scene": {k: sc.get(k) for k in SCENE_KEYS}}
            except ApiError as said:
                return {**out, "why": said.message}
        why = f"the Observatory has no scene {sid!r}" if exc.code == 404 else f"the Observatory answered {exc.code} for the scene {sid!r}"
        return {**out, "why": why}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {**out, "why": f"the Observatory at {base} did not answer: {exc}"}
    if out["spawn"] is None:
        out["spawn"] = start_for(sc, rid)
    return {**out, "scene": {k: sc.get(k) for k in SCENE_KEYS}}
