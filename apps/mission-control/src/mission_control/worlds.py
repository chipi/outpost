"""The worlds a simulated robot can be brought up in, and the site each one has (RFC-0048 points 1 and 4), read through the Observatory's API (AGENTS.md
rule 3: Mission Control never opens a scene file). A world is a scene of the repository that is not a challenge's seed, an evaluation's copy or a scene
sent by content; the host service brings a robot up in it by its id. A world a person made (RFC-0063) is the Workshop's: it is read through the
Observatory's `/workshop/`, listed in its newest version, and sent to the host service by content, which gives it the same id (`scenefile.content_id`).
A simulated robot's site is derived, never chosen: one per world, made the first
time a robot is brought up in it, with the scene's rooms as its areas and its dock where the scene starts the robot."""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from runfile import scenefile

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


MADE = re.compile(r"world-[0-9a-f]{16}")                # a made world's file, named by what is in it
ROBOT_NUMBERS = ("footprint.height_m", "footprint.lethal_m", "footprint.inflate_m", "localisation.grid_res_m")     # what the Workshop's check of a world asks of a robot


def is_world(scene: dict) -> bool:
    sid = scene.get("id") or ""
    return bool(WORLD_ID.fullmatch(sid)) and not sid.startswith("scene-") and not MADE.fullmatch(sid) and scene.get("kind") not in NOT_WORLDS and bool(scene.get("name"))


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
    made, why = _made(mc, rid, base)
    worlds = sorted(({"id": s["id"], "name": s["name"], "kind": s.get("kind")} for s in scenes if isinstance(s, dict) and is_world(s)), key=lambda w: w["name"])
    return {**out, "worlds": made + worlds, **({"made_why": why} if why else {})}


def _fit(w: dict) -> dict:
    """Whether the robot can be sent on missions in this world, as far as the Workshop's check says. One still being checked is not offered yet: `checking` tells the page to ask again."""
    if w.get("checking"):
        return {"missions": False, "notes": ["Being checked for this robot"], "checking": True}
    return {"missions": w["facts"]["missions"], "notes": w["facts"]["notes"]} if "facts" in w else {"missions": True, "notes": []}


def _made(mc, rid: str, base: str) -> tuple:
    """(the worlds people made, newest first, why there are none): each `{id, name, kind: "made", world, version, missions, notes}`; `missions` false when something in it speaks against sending
    this robot there, `notes` saying what. The Workshop being away takes nothing from the other worlds."""
    profile = getattr(mc.robot(rid).cfg, "profile", None)
    numbers = [profile.get(k) if profile is not None else None for k in ROBOT_NUMBERS]
    ask = "" if None in numbers else "?" + urllib.parse.urlencode({"robot": ",".join(f"{float(v):g}" for v in numbers)})
    try:
        rows = _get(base, f"/workshop/api/v1/worlds{ask}")["worlds"]
        return [{"id": w["scene"], "name": w["name"], "kind": "made", "world": w["id"], "version": w["version"],
                 **_fit(w)} for w in rows if not w.get("away")], None
    except urllib.error.HTTPError as exc:
        return [], None if exc.code == 404 else f"the Workshop answered {exc.code} for the worlds people made"       # 404: no Workshop here, or one from before it kept worlds
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return [], f"the worlds people made could not be read: {exc}"


def made_world(mc, rid: str, world: str) -> dict:
    """The made world whose file is `world`, as the Workshop gives it: `{world, version, name, site, scene}`. The file is checked against its id, so what a robot is brought up in is
    what the person chose."""
    try:
        got = _get(_observatory(mc, rid), f"/workshop/api/v1/worlds/scenes/{world}")
        if scenefile.content_id(got["scene"]) != world:
            raise ValueError("its file is not the one its id names")
        return got
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ApiError(404, "no_such_world", "that world is not in the Workshop: choose one again", robot=rid) from None
        raise ApiError(502, "world_unreadable", f"the Workshop answered {exc.code} for the world", robot=rid) from None
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as exc:
        raise ApiError(502, "world_unreadable", f"the world could not be read from the Workshop: {exc}", robot=rid) from None


def scene_file(mc, rid: str, world: str) -> dict:
    """One listed world's file, for the picture a person chooses it by: a made world from the Workshop, any other from the Observatory's scenes."""
    if MADE.fullmatch(world):
        return made_world(mc, rid, world)["scene"]
    if not WORLD_ID.fullmatch(world):
        raise ApiError(404, "no_such_world", "there is no world of that name", robot=rid)
    try:
        return _get(_observatory(mc, rid), f"/api/v1/scenes/{world}")
    except urllib.error.HTTPError as exc:
        raise ApiError(404 if exc.code == 404 else 502, "no_such_world" if exc.code == 404 else "world_unreadable", f"the Observatory answered {exc.code} for the world", robot=rid) from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise ApiError(502, "world_unreadable", f"the world could not be read from the Observatory: {exc}", robot=rid) from None


def start_for(scene: dict, robot: str):
    """Where `robot` starts in a scene as the Observatory gives it: `starts[robot]`, else `starts["default"]`, else None."""
    starts = scene.get("starts")
    if not isinstance(starts, dict):
        return None
    v = starts.get(robot, starts.get("default"))
    return list(v) if isinstance(v, list) and len(v) == 3 else None


def _outline(room: dict) -> list:
    x0, x1, y0, y1 = (float(room[k]) for k in ("x0", "x1", "y0", "y1"))
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _rooms_follow(sites, sid: str, rooms: list) -> None:
    """A made world's rooms in its places, as this version has them. What was written for each room is remembered (`world_rooms`), and an area is touched only while it still is just that: one a person
    renamed, reshaped, merged or took away is theirs from then on, and is neither set back nor made again."""
    store, now = sites.store, {r["name"].lower(): r for r in rooms}
    areas = {a["id"]: a for a in sites.areas(sid)}
    wrote = {r["room"]: r for r in store.all("SELECT room, area_id, name, outline FROM world_rooms WHERE site_id = ?", (sid,))}
    ours = lambda w: w["area_id"] in areas and areas[w["area_id"]]["name"] == w["name"] and areas[w["area_id"]]["outline"] == json.loads(w["outline"])
    for key, w in wrote.items():            # before anything is added: a name a room had is free for the next one
        if key not in now:
            try:
                if ours(w):
                    sites.delete_area(sid, w["area_id"])
            except ApiError:
                continue        # a keep-out names it: that is the person's, and it stays until they take it away
            store.execute("DELETE FROM world_rooms WHERE site_id = ? AND room = ?", (sid, key))
    for key, room in now.items():
        try:
            w = wrote.get(key)
            if w is None:
                area = sites.create_area(sid, room["name"], "room", _outline(room))
            elif ours(w) and (w["name"], json.loads(w["outline"])) != (room["name"], _outline(room)):
                area = sites.update_area(sid, w["area_id"], {"name": room["name"], "outline": _outline(room)})
            else:
                continue
            store.execute("INSERT OR REPLACE INTO world_rooms (site_id, room, area_id, name, outline) VALUES (?,?,?,?,?)", (sid, key, area["id"], area["name"], json.dumps(area["outline"])))
        except (KeyError, TypeError, ValueError, ApiError):
            continue        # a room the site cannot hold (a name a person's area has, a bad outline) is left out, not a failed bring-up


def shared_by(mc, rid: str, made: dict, world: str) -> str | None:
    """A robot that is up now in another version of this world: its rooms would move under it."""
    site = next((s["id"] for s in mc.sites.list() if s.get("kind") == SITE_KIND.format(made["site"])), None)
    for other in (mc.robots if site is not None else ()):
        if other != rid and mc.sites.robot_site(other) == site and any(r["up"] and r.get("world") not in (None, world) for r in mc.environments.listing(other)):
            return other
    return None


def site_of(mc, rid: str, world: str, made: dict | None = None) -> dict:
    """The world's site, made the first time: `{site, made}` or `{site: None, why}`. Made with the scene's rooms as its areas, and its dock where the
    scene starts this robot (set once, as a run's first placed start would set it: `Sites.set_dock_if_unset`). Nothing here fails a bring-up: the
    robot is up whether or not its world's site could be made. A world a person made (`made`, `made_world`) has one site for all its versions."""
    sites = mc.sites
    kind = SITE_KIND.format(made["site"] if made else world)
    have = next((s for s in sites.list() if s.get("kind") == kind), None)
    if have is not None:
        if made:
            _rooms_follow(sites, have["id"], made["scene"]["rooms"])
        return {"site": have["id"], "made": False}
    try:
        scene = made["scene"] if made else _get(_observatory(mc, rid), f"/api/v1/scenes/{urllib.parse.quote(world)}")
    except (ApiError, urllib.error.URLError, OSError, ValueError) as exc:
        return {"site": None, "why": f"the world's site was not made: its scene could not be read from the Observatory ({exc})"}
    name = (made["name"] if made else scene.get("name")) or world
    if any(s.get("name") == name for s in sites.list()):
        name = f"{name} ({world})"
    site = sites.create(name, kind)
    if made:
        _rooms_follow(sites, site["id"], scene["rooms"])
    for room in [] if made else scene.get("rooms") or []:
        try:
            sites.create_area(site["id"], room["name"], "room", _outline(room))
        except (KeyError, TypeError, ValueError, ApiError):
            continue        # a room the site cannot hold (a duplicate name, a bad outline) is left out, not a failed bring-up
    start = start_for(scene, rid)
    if start is not None:
        sites.set_dock_if_unset(site["id"], {"x": start[0], "y": start[1], "yaw": start[2], "frame": "site", "set_from": "world_start", "robot": rid})
    return {"site": site["id"], "made": True}
