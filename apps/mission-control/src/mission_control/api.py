"""The HTTP API (RFC-0014 §3.2): JSON over HTTP and one server-sent-events stream, standard library only.
Every client uses this and nothing else; `CONTRACT.md` beside the package is the written contract and
`tests/test_api.py` checks it. Replies are {"ok": true, ...} or {"ok": false, "error": {code, message}}."""

import json
import math
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import calibration, description, mapsave, profiles, robotruns, robotscene, runplan, worlds
from .auth import APPROVER, NO_REAL, SCOPES, approver_required, scope_forbids_approval, scope_forbids_real, scope_not_grantable, unauthorized
from .core import MissionControl
from .errors import ApiError, invalid, not_found

API = "/api/v1"
# What needs no token even when tokens are required: the health check, and STOP, which is open to everybody (RFC-0017 §3.4).
OPEN_ROUTES = ("health", "stop", "stop_all")
WEB = Path(__file__).resolve().parent / "web"
LIB = Path(__file__).resolve().parents[4] / "libs" / "web"       # the web library both apps serve (RFC-0024): tokens, three.js, the robot body
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".svg": "image/svg+xml", ".woff2": "font/woff2"}
MAX_BODY = 1_000_000
# A map's PGM is a picture: 1100 x 1100 cells (55 m a side at 5 cm) is a megabyte and a third in base64. The one call that takes a map has its own bound.
MAX_MAP_BODY = 16_000_000
BODY_LIMITS = {"maps_import": MAX_MAP_BODY, "sites_create": MAX_MAP_BODY, "floor_plan_preview": MAX_MAP_BODY}
KEEPALIVE_S = 15.0
REQUEST_TIMEOUT_S = 30.0      # a client that stalls mid-request is dropped (the Observatory's bound)
STREAM_TIMEOUT_S = 60.0       # the event stream's own: its keepalive comes every KEEPALIVE_S, so only a client that stops reading hits it
SSE_BATCH = 200


def _finite(value):
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    return [_finite(v) for v in value] if isinstance(value, (list, tuple)) else value


def to_json(value) -> str:
    """JSON a browser reads. It has no word for an infinite number (the nearest drop, when none is known), which Python would write as `Infinity`: null instead."""
    try:
        return json.dumps(value, allow_nan=False)
    except ValueError:
        return json.dumps(_finite(value), allow_nan=False)


def redact_token(path: str) -> str:
    """A path for a log line, with the value of any `token` query parameter hidden (a `?token=` is a credential)."""
    return re.sub(r"(?i)([?&;]token=)[^&#\s]*", r"\1***", path)


def _number(body: dict, key: str, default=None, *, required: bool = False) -> float:
    value = body.get(key, default)
    if value is None and not required and key not in body:     # absent is the default; a null that was sent is not a number
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise invalid(f"{key} must be a number")
    try:
        number = float(value)
    except OverflowError:
        number = math.inf
    if not math.isfinite(number):
        raise invalid(f"{key} must be a finite number")
    return number


def _site(body: dict):
    """The `site` a body names: a site's id, which is text, or nothing."""
    site = body.get("site")
    if site is not None and not isinstance(site, str):
        raise invalid("site is the id of a site: text")
    return site


def _int(text: str, what: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise not_found(what, text) from None


def _whole(text, name: str, low: int, high: int | None = None) -> int | None:
    """A query value as a whole number in [low, high]; absent is None. Out of range is refused, not clamped: the answer says what was asked."""
    if text is None:
        return None
    try:
        n = int(text)
    except ValueError:
        n = low - 1
    if n < low or (high is not None and n > high):
        raise invalid(f"{name} is a whole number from {low}" + (f" to {high}" if high is not None else ""))
    return n


def downsample_map(m: dict, max_cells: int) -> dict:
    """The grid as it is when it fits `max_cells`, else a coarser one by the smallest whole factor k that fits: each coarse cell is the
    maximum of its k x k block (occupied 100 over free 0 over unknown -1, so unknown only when the whole block is), the blocks at the
    right and top edges the cells that exist. `resolution_m`, `width` and `height` follow; the origin stays; `downsampled` is k."""
    w, h, data = m.get("width"), m.get("height"), m.get("data")
    if not (isinstance(w, int) and isinstance(h, int) and isinstance(data, list)) or len(data) != w * h or w * h <= max_cells:
        return m
    k = max(2, math.ceil(math.sqrt(w * h / max_cells)))
    while math.ceil(w / k) * math.ceil(h / k) > max_cells:      # the ragged edge can leave the first guess over
        k += 1
    cw, ch = math.ceil(w / k), math.ceil(h / k)
    out = []
    for j in range(ch):
        rows = [data[y * w:(y + 1) * w] for y in range(j * k, min(h, (j + 1) * k))]
        out.extend(max(max(r[i * k:(i + 1) * k]) for r in rows) for i in range(cw))
    return {**m, "resolution_m": round(m["resolution_m"] * k, 6), "width": cw, "height": ch, "data": out, "downsampled": k}


class Route:
    def __init__(self, method: str, pattern: str, fn):
        self.method, self.pattern, self.fn = method, pattern, fn
        self.regex = re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", API + pattern) + "$")


ROUTES: list = []


def route(method: str, pattern: str):
    def deco(fn):
        ROUTES.append(Route(method, pattern, fn))
        return fn
    return deco


class Ctx:
    """What a route function gets: the core, the path's parts, the query, the body."""

    def __init__(self, mc: MissionControl, args: dict, query: dict, body, headers, server, identity: str | None = None, scope: str | None = None):
        self.mc, self.args, self.query, self.body, self.headers, self.server = mc, args, query, body, headers, server
        self.identity = identity            # the client a valid token names, else None
        self.scope = scope                  # the limit that token carries (auth.SCOPES), else None: no limit

    def sim_only(self) -> bool:
        return self.scope == NO_REAL

    def refuse_real(self, rt, what: str) -> None:
        """A token that cannot move a real robot is refused a call that would, on a robot that runs real (STOP never asks this)."""
        if self.sim_only() and rt.cfg.runs_real:
            raise scope_forbids_real(what)

    def client(self) -> str:
        """Who is calling: what the token says, else (home-lab mode) what the caller says, else 'api'. A token's client cannot
        be overridden: it is how a client is held to the name it was given."""
        if self.identity:
            return self.identity
        name = self.body.get("client") if isinstance(self.body, dict) else None
        return str(name or self.headers.get("X-Client") or "api")

    def own(self) -> str:
        """The caller's own name, never the one a body asks for: the token's client, else X-Client, else 'api'."""
        return self.identity or str(self.headers.get("X-Client") or "api")

    def q(self, key: str, default=None):
        return self.query.get(key, [default])[0]


# --- robots ----------------------------------------------------------------------------------------

@route("GET", "/health")
def health(c: Ctx):
    return {"ok": True, "service": "mission-control", "robots": len(c.mc.robots)}


@route("GET", "/robots")
def robots(c: Ctx):
    return {"ok": True, "robots": c.mc.list_robots(), "observatory": mapsave.installation_observatory()}


@route("GET", "/robots/{id}")
def robot(c: Ctx):
    return {"ok": True, "robot": c.mc.get_robot(c.args["id"])}


@route("GET", "/robots/{id}/environments")
def robot_environments(c: Ctx):
    return {"ok": True, "environments": c.mc.robot_environments(c.args["id"])}


@route("GET", "/robots/{id}/readers")
def robot_readers(c: Ctx):
    return {"ok": True, **c.mc.robot_readers(c.args["id"])}


@route("GET", "/robots/{id}/seen")
def robot_seen(c: Ctx):
    return {"ok": True, **c.mc.robot_seen(c.args["id"])}


@route("POST", "/robots/{id}/seen/remember")
def robot_seen_remember(c: Ctx):
    return {"ok": True, "object": c.mc.robot_seen_remember(c.args["id"], c.body)}


@route("POST", "/robots/{id}/environment")
def robot_environment(c: Ctx):
    bring_up = c.body.get("up", True)
    if not isinstance(bring_up, bool):
        raise ApiError(422, "invalid", "up is true (the default: ask the host service to bring it up) or false (only choose it)")
    if c.sim_only() and c.body.get("environment") == "real":
        raise scope_forbids_real("choose a real environment")
    row = c.mc.choose_environment(c.args["id"], c.body.get("environment"), bring_up, c.body.get("world"))
    return (202 if bring_up and not row["up"] else 200), {"ok": True, "environment": row}


@route("GET", "/robots/{id}/worlds")
def robot_worlds(c: Ctx):
    """The worlds a simulated robot can be brought up in, through the Observatory's API (RFC-0048): `{worlds: [{id, name, kind}], default, why?}`."""
    return {"ok": True, **worlds.listing(c.mc, c.args["id"])}


@route("GET", "/robots/{id}/worlds/{world}/scene")
def robot_world_scene(c: Ctx):
    """A listed world's file, for its picture: `{scene}`."""
    c.mc.robot(c.args["id"])
    return {"ok": True, "scene": worlds.scene_file(c.mc, c.args["id"], c.args["world"])}


@route("GET", "/robots/{id}/tools")
def robot_tools(c: Ctx):
    """What a sentence can ask of this robot: `{tools, kinds, areas, model}` (`mc.tasks.tools`)."""
    return {"ok": True, **c.mc.tasks.tools(c.args["id"])}


@route("POST", "/robots/{id}/environment/down")
def robot_environment_down(c: Ctx):
    force = c.body.get("force", False)
    if not isinstance(force, bool):
        raise ApiError(422, "invalid", "force is true or false: take the environment down even while its referee reports a goal running")
    row = c.mc.take_down_environment(c.args["id"], force)
    return (202 if row["up"] else 200), {"ok": True, "environment": row}


@route("POST", "/robots/{id}/drive")
def drive(c: Ctx):
    rt = c.mc.robot(c.args["id"])
    c.refuse_real(rt, "drive a real robot")
    vx, vyaw = _number(c.body, "vx", required=True), _number(c.body, "vyaw", 0.0)
    if not rt.online():
        raise ApiError(503, "robot_offline", f"{rt.cfg.id} is offline: nothing was queued", robot=rt.cfg.id)
    return {"ok": True, "drive": rt.drive(c.body.get("session"), vx, vyaw)}


@route("POST", "/robots/{id}/lock")
def lock_acquire(c: Ctx):
    rt = c.mc.robot(c.args["id"])
    c.refuse_real(rt, "take the lock of a real robot")
    return {"ok": True, "lock": rt.acquire(c.identity or c.body.get("client"))}


@route("POST", "/robots/{id}/lock/renew")
def lock_renew(c: Ctx):
    return {"ok": True, "lock": c.mc.robot(c.args["id"]).renew(c.body.get("session"))}


@route("DELETE", "/robots/{id}/lock")
def lock_release(c: Ctx):
    c.mc.robot(c.args["id"]).release(c.body.get("session") or c.q("session"))
    return {"ok": True}


@route("POST", "/robots/{id}/lock/takeover")
def lock_takeover(c: Ctx):
    rt = c.mc.robot(c.args["id"])
    c.refuse_real(rt, "take over the lock of a real robot")
    return {"ok": True, "lock": rt.acquire(c.identity or c.body.get("client"), takeover=True)}


@route("POST", "/robots/{id}/stop")
def stop(c: Ctx):
    return {"ok": True, "stop": c.mc.stop(c.args["id"], c.client())}


@route("POST", "/stop")
def stop_all(c: Ctx):
    return {"ok": True, "stop": c.mc.stop_all(c.client())}


@route("GET", "/robots/{id}/map-choices")
def robot_map_choices(c: Ctx):
    return {"ok": True, **c.mc.map_choices(c.args["id"])}


@route("GET", "/robots/{id}/map")
def robot_map(c: Ctx):
    rt = c.mc.robot(c.args["id"])
    if not rt.cfg.capabilities.get("map"):
        raise ApiError(404, "no_map", f"{rt.cfg.id} has no map")
    budget = _whole(c.q("max_cells"), "max_cells", 1)
    try:
        grid = rt.adapter.map()
    except ConnectionError as exc:      # a robot that does not answer (its environment is not up, its host service is gone) is offline: the answer a drive gets
        raise ApiError(503, "robot_offline", f"{rt.cfg.id} is offline: {exc}", robot=rt.cfg.id) from None
    return {"ok": True, "map": grid if budget is None else downsample_map(grid, budget)}


@route("GET", "/robots/{id}/given-map")
def robot_given_map(c: Ctx):
    return {"ok": True, **c.mc.given_map(c.args["id"], c.q("choice"))}


@route("GET", "/robots/{id}/facts")
def robot_facts(c: Ctx):
    """What the robot is and runs (RFC-0032 section 3.1), as last read; `refresh=1` reads it again. Read only, no lease. `404 no_facts` for a robot
    whose adapter reads none, `503 facts_unavailable` when the read fails."""
    return {"ok": True, "facts": c.mc.robot(c.args["id"]).facts(refresh=c.q("refresh") in ("1", "true"))}


@route("GET", "/robots/{id}/actions")
def robot_actions(c: Ctx):
    """The action catalogue (RFC-0032 section 3.3): what the robot reports merged with its robot file. Read only: nothing here runs an action.
    `404 no_actions` for a robot that reports none and whose file names none."""
    return {"ok": True, **c.mc.robot(c.args["id"]).actions(refresh=c.q("refresh") in ("1", "true"))}


@route("GET", "/robots/{id}/sighting")
def robot_sighting(c: Ctx):
    rt = c.mc.robot(c.args["id"])
    if not rt.cfg.capabilities.get("recognisers"):
        raise ApiError(404, "no_recogniser", f"{rt.cfg.id} has no recogniser")
    return {"ok": True, "sighting": rt.adapter.sighting()}


# --- a robot's body (RFC-0024 step 2): its description and meshes, as the Observatory serves them ------------------------

def _registered_name(c: Ctx) -> tuple:
    """(the robot's id, the name of the registered robot its file points at, or None when its file holds the robot itself)."""
    rt = c.mc.robot(c.args["id"])
    return rt.cfg.id, rt.cfg.robot


@route("GET", "/robots/{id}/description")
def robot_description(c: Ctx):
    """`description` is null for a robot that has none (its file holds the robot itself, or its registration has no robot.urdf): no
    description is an answer, not a missing page."""
    rid, name = _registered_name(c)
    return {"ok": True, "description": description.describe(name, rid) if name else None}


@route("GET", "/robots/{id}/runs")
def robot_runs(c: Ctx):
    """The robot's newest runs, through the Observatory's API (robotruns): `{observatory, robot, runs, why?}`; `?limit=` 1 to 20, default 5."""
    try:
        limit = max(1, min(20, int(c.q("limit", robotruns.LIMIT))))
    except ValueError:
        raise invalid("limit is a whole number from 1 to 20") from None
    return {"ok": True, **robotruns.recent(c.mc, c.args["id"], limit)}


@route("GET", "/robots/{id}/scene")
def robot_scene(c: Ctx):
    """The scene the robot's chosen environment names, through the Observatory's API (robotscene): `{environment, scene_id, spawn, scene, why?}`."""
    return {"ok": True, **robotscene.of_robot(c.mc, c.args["id"])}


@route("GET", "/robots/{id}/image")
def robot_image(c: Ctx):
    """The robot's picture from its registration (`image`), for the robot list and the robot's page; 404 for a robot that has none."""
    _, name = _registered_name(c)
    p = description.image_file(name)
    if p is None:
        raise not_found("image", c.args["id"])
    return ("file", p, "image/png")


@route("GET", "/robots/{id}/meshes/{file}")
def robot_mesh(c: Ctx):
    _, name = _registered_name(c)
    p = description.mesh_file(name, unquote(c.args["file"]), c.q("detail", "display")) if name else None
    if p is None:
        raise not_found("mesh", c.args["file"])
    return ("file", p, "model/stl")


# --- a robot's profile versions (phase 5 step 1: profiles.py) ------------------------------------------

@route("GET", "/robots/{id}/profile")
def profile_view(c: Ctx):
    return {"ok": True, "profile": profiles.view(c.mc.robot(c.args["id"]))}


@route("POST", "/robots/{id}/profile")
def profile_save(c: Ctx):
    return 201, {"ok": True, "saved": profiles.save(c.mc.robot(c.args["id"]), c.body.get("profile"), c.mc.promotions, c.client())}


@route("PUT", "/robots/{id}/profile/current")
def profile_use(c: Ctx):
    return {"ok": True, "profile": profiles.use(c.mc.robot(c.args["id"]), c.body.get("version"), c.mc.promotions, c.client())}


@route("GET", "/robots/{id}/profile/export")
def profile_export(c: Ctx):
    n = c.q("version")
    return {"ok": True, "export": profiles.export(c.mc.robot(c.args["id"]), _int(n, "version") if n else None)}


@route("POST", "/robots/{id}/profile/import")
def profile_import(c: Ctx):
    return {"ok": True, "imported": profiles.import_(c.mc.robot(c.args["id"]), c.body.get("export"), c.mc.promotions, c.client())}


@route("GET", "/robots/{id}/promotions")
def promotion_view(c: Ctx):
    return {"ok": True, **profiles.promotion_list(c.mc.robot(c.args["id"]), c.mc.promotions)}


@route("POST", "/robots/{id}/promotions")
def promotion_make(c: Ctx):
    """`{version, reason, project, attempt, comparison}`: the operator's promotion of a trained model to a simulated robot (RFC-0059 step P4; PRD-005 FR6). The saved `version`
    that names the model is made current and a row records who, why and the comparison shown. It needs an approver token, as the go for a training job does, and no MCP tool may
    call it."""
    operator_only(c, *PROMOTION)
    return 201, {"ok": True, "promotion": profiles.promote(c.mc.robot(c.args["id"]), c.mc.promotions, c.identity, c.body)}


@route("POST", "/robots/{id}/promotions/back")
def promotion_back(c: Ctx):
    """`{reason}`: the version that was current before the model now on the robot was put there is current again, and the row says who asked. Open to every client: going back takes a
    model off. 409 when no promoted model is on the robot."""
    return 201, {"ok": True, "promotion": profiles.back(c.mc.robot(c.args["id"]), c.mc.promotions, c.client(), c.body)}


@route("GET", "/robots/{id}/profile/diff")
def profile_diff(c: Ctx):
    a, b = c.q("a"), c.q("b")
    if not a or not b:
        raise invalid("diff needs ?a=<version>&b=<version>")
    return {"ok": True, "diff": profiles.compare(c.mc.robot(c.args["id"]), _int(a, "version"), _int(b, "version"),
                                                 c.q("notes") in ("1", "true"))}


# --- a robot's calibration (phase 5 item 4a unit A3: calibration.py, the navigator contract 1.3) --------------------------------

@route("GET", "/robots/{id}/calibration")
def calibration_view(c: Ctx):
    return {"ok": True, "calibration": calibration.view(c.mc.robot(c.args["id"]))}


@route("POST", "/robots/{id}/calibration")
def calibration_start(c: Ctx):
    rt = c.mc.robot(c.args["id"])
    c.refuse_real(rt, "start a calibration on a real robot")
    return 201, {"ok": True, "run": calibration.start(rt, c.body)}


@route("POST", "/robots/{id}/calibration/cancel")
def calibration_cancel(c: Ctx):
    return {"ok": True, "run": calibration.cancel(c.mc.robot(c.args["id"]))}


@route("POST", "/robots/{id}/calibration/reference")
def calibration_reference(c: Ctx):
    return {"ok": True, "run": calibration.reference(c.mc.robot(c.args["id"]), c.body)}


@route("POST", "/robots/{id}/calibration/keep")
def calibration_keep(c: Ctx):
    return 201, {"ok": True, "run": calibration.keep(c.mc.robot(c.args["id"]), c.body)}


@route("DELETE", "/robots/{id}/calibration")
def calibration_discard(c: Ctx):
    return {"ok": True, **calibration.discard(c.mc.robot(c.args["id"]))}


@route("PUT", "/robots/{id}/site")
def robot_site(c: Ctx):
    return {"ok": True, "robot": c.mc.assign_site(c.args["id"], _site(c.body))}


# --- goals and goal runs -----------------------------------------------------------------------------

@route("GET", "/goals")
def goals_list(c: Ctx):
    return {"ok": True, "goals": c.mc.list_goals(c.q("folder"))}


@route("POST", "/goals")
def goals_create(c: Ctx):
    return 201, {"ok": True, "goal": c.mc.create_goal(c.body)}


@route("GET", "/goals/{id}")
def goal_get(c: Ctx):
    return {"ok": True, "goal": c.mc.get_goal(_int(c.args["id"], "goal"))}


@route("PUT", "/goals/{id}")
def goal_put(c: Ctx):
    return {"ok": True, "goal": c.mc.update_goal(_int(c.args["id"], "goal"), c.body)}


@route("DELETE", "/goals/{id}")
def goal_delete(c: Ctx):
    c.mc.retire_goal(_int(c.args["id"], "goal"))
    return {"ok": True}


@route("POST", "/goals/{id}/runs")
def goal_run(c: Ctx):
    _site(c.body)
    return 201, {"ok": True, "run": c.mc.run_goal(_int(c.args["id"], "goal"), c.body, c.client(), c.sim_only())}


@route("POST", "/goal-runs")
def adhoc_run(c: Ctx):
    _site(c.body)
    return 201, {"ok": True, "run": c.mc.run_adhoc(c.body, c.client(), c.sim_only())}


@route("GET", "/goal-runs")
def runs_list(c: Ctx):
    goal, parent = c.q("goal"), c.q("parent")
    runs, more = c.mc.runs_page(robot=c.q("robot"), state=c.q("state"), run_key=c.q("run"),
                                goal_id=_int(goal, "goal") if goal is not None else None,
                                parent=_int(parent, "goal run") if parent is not None else None,
                                limit=_whole(c.q("limit", "100"), "limit", 1, 500), before=_whole(c.q("before"), "before", 0))
    return {"ok": True, "runs": runs, "more": more}


@route("GET", "/goal-runs/{id}/plan")
def run_plan(c: Ctx):
    """The run on its world's floor plan, through the Observatory (runplan): `{run_key, watch, scene, route, found, why?}`."""
    return {"ok": True, **runplan.of_run(c.mc, _int(c.args["id"], "goal run"))}


@route("GET", "/goal-runs/{id}")
def run_get(c: Ctx):
    return {"ok": True, "run": c.mc.get_run(_int(c.args["id"], "goal run"), decisions_since=_whole(c.q("decisions_since"), "decisions_since", 0))}


@route("POST", "/goal-runs/{id}/cancel")
def run_cancel(c: Ctx):
    return {"ok": True, "run": c.mc.cancel_run(_int(c.args["id"], "goal run"))}


@route("POST", "/goal-runs/{id}/save")
def run_save(c: Ctx):
    return 201, {"ok": True, "goal": c.mc.save_run(_int(c.args["id"], "goal run"), c.body)}


@route("POST", "/plan")
def plan(c: Ctx):
    """Words in, goals out: proposals to confirm, nothing run (§3.4.5). The phrase matcher answers the simple ones with no model;
    an LLM is asked only when planner.json configured one."""
    return {"ok": True, "plan": c.mc.plan(c.body.get("text"), c.body.get("robot"), _site(c.body))}


# --- tasks: one sentence worked through (RFC-0061) ----------------------------------------------------

@route("POST", "/tasks")
def task_create(c: Ctx):
    _site(c.body)
    return 201, {"ok": True, "task": c.mc.tasks.create(c.body, c.client(), c.sim_only())}


@route("POST", "/tasks/read")
def task_read(c: Ctx):
    return {"ok": True, "read": c.mc.tasks.read(c.body)}


@route("GET", "/tasks")
def task_list(c: Ctx):
    return {"ok": True, "tasks": c.mc.tasks.list(c.q("robot"), _whole(c.q("limit", "20"), "limit", 1, 200))}


@route("GET", "/tasks/{id}")
def task_get(c: Ctx):
    return {"ok": True, "task": c.mc.tasks.get(_int(c.args["id"], "task"))}


@route("POST", "/tasks/{id}/start")
def task_start(c: Ctx):
    return {"ok": True, "task": c.mc.tasks.start(_int(c.args["id"], "task"), c.sim_only(), c.body)}


@route("POST", "/tasks/{id}/answer")
def task_answer(c: Ctx):
    return {"ok": True, "task": c.mc.tasks.answer(_int(c.args["id"], "task"), c.body)}


@route("POST", "/tasks/{id}/stop")
def task_stop(c: Ctx):
    return {"ok": True, **c.mc.tasks.stop(_int(c.args["id"], "task"), c.client())}


# --- sites, areas, objects ---------------------------------------------------------------------------

@route("GET", "/sites")
def sites_list(c: Ctx):
    return {"ok": True, "sites": c.mc.sites.list()}


@route("POST", "/sites")
def sites_create(c: Ctx):
    if c.body.get("map") is not None:
        site, m = c.mc.sites.create_with_map(c.body.get("name"), c.body.get("kind"), c.body["map"])
        return 201, {"ok": True, "site": c.mc.sites.get(site["id"]), "map": m}
    return 201, {"ok": True, "site": c.mc.sites.create(c.body.get("name"), c.body.get("kind"))}


@route("POST", "/floor-plans/preview")
def floor_plan_preview(c: Ctx):
    return {"ok": True, "preview": c.mc.sites.floor_plan_preview(c.body)}


@route("GET", "/sites/{s}")
def site_get(c: Ctx):
    return {"ok": True, "site": c.mc.sites.get(c.args["s"])}


@route("PUT", "/sites/{s}")
def site_put(c: Ctx):
    return {"ok": True, "site": c.mc.sites.update(c.args["s"], c.body.get("name"), c.body.get("kind"))}


@route("DELETE", "/sites/{s}")
def site_delete(c: Ctx):
    c.mc.sites.retire(c.args["s"])
    return {"ok": True}


@route("POST", "/sites/{s}/export")
def site_export(c: Ctx):
    return {"ok": True, "bundle": c.mc.sites.export_site(c.args["s"])}


@route("POST", "/sites/{s}/import")
def site_import(c: Ctx):
    bundle = c.body.get("bundle", c.body)
    return {"ok": True, "imported": c.mc.sites.import_site(c.args["s"], bundle)}


@route("GET", "/sites/{s}/maps")
def maps_list(c: Ctx):
    return {"ok": True, "site": c.args["s"], "frame": "site", "maps": c.mc.sites.maps(c.args["s"], bool(_whole(c.q("retired"), "retired", 0, 1)))}


@route("POST", "/sites/{s}/maps")
def maps_import(c: Ctx):
    return 201, {"ok": True, "map": c.mc.sites.import_map(c.args["s"], c.body)}


@route("POST", "/sites/{s}/maps/save")
def maps_save(c: Ctx):
    return 201, {"ok": True, "map": mapsave.save_run_map(c.mc, c.args["s"], c.body)}


@route("GET", "/sites/{s}/maps/{m}")
def map_get(c: Ctx):
    return {"ok": True, "map": c.mc.sites.get_map(c.args["s"], c.args["m"])}


@route("PUT", "/sites/{s}/maps/{m}")
def map_put(c: Ctx):
    return {"ok": True, "map": c.mc.sites.update_map(c.args["s"], c.args["m"], c.body)}


@route("DELETE", "/sites/{s}/maps/{m}")
def map_delete(c: Ctx):
    c.mc.sites.retire_map(c.args["s"], c.args["m"])
    return {"ok": True}


@route("GET", "/sites/{s}/maps/{m}/image")
def map_image(c: Ctx):
    return "bytes", c.mc.sites.map_image(c.args["s"], c.args["m"]), "image/png"


@route("GET", "/sites/{s}/maps/{m}/files/{which}")
def map_file(c: Ctx):
    if c.args["which"] not in ("yaml", "pgm", "original"):
        raise not_found("file", c.args["which"])
    path, ctype = c.mc.sites.map_file(c.args["s"], c.args["m"], c.args["which"])
    return "file", path, ctype


@route("GET", "/sites/{s}/areas")
def areas_list(c: Ctx):
    return {"ok": True, "frame": "site", "areas": c.mc.sites.areas(c.args["s"])}


@route("POST", "/sites/{s}/areas")
def areas_create(c: Ctx):
    return 201, {"ok": True, "area": c.mc.sites.create_area(c.args["s"], c.body.get("name"), c.body.get("type"), c.body.get("outline"))}


@route("GET", "/sites/{s}/areas/at")
def area_at(c: Ctx):
    try:
        x, y = float(c.q("x")), float(c.q("y"))
    except (TypeError, ValueError):
        raise invalid("x and y are numbers, in metres in the site frame") from None
    area = c.mc.sites.area_at(c.args["s"], x, y)
    return {"ok": True, "frame": "site", "x": x, "y": y, "area": area, **({} if area else {"message": "none defined"})}


@route("GET", "/sites/{s}/areas/{a}")
def area_get(c: Ctx):
    return {"ok": True, "area": c.mc.sites.area(c.args["s"], c.args["a"])}


@route("PUT", "/sites/{s}/areas/{a}")
def area_put(c: Ctx):
    return {"ok": True, "area": c.mc.sites.update_area(c.args["s"], c.args["a"], c.body)}


@route("DELETE", "/sites/{s}/areas/{a}")
def area_delete(c: Ctx):
    c.mc.sites.delete_area(c.args["s"], c.args["a"])
    return {"ok": True}


@route("POST", "/sites/{s}/areas/{a}/merge")
def area_merge(c: Ctx):
    body = dict(c.body)
    other = body.pop("other", None)
    if not isinstance(other, str):
        raise invalid("body is {other, name?, type?, outline?}")
    return {"ok": True, "area": c.mc.sites.merge_areas(c.args["s"], c.args["a"], other, body)}


@route("POST", "/sites/{s}/areas/{a}/split")
def area_split(c: Ctx):
    return {"ok": True, "areas": c.mc.sites.split_area(c.args["s"], c.args["a"], c.body.get("line"), c.body.get("name"),
                                                       c.body.get("name_kept"))}


@route("GET", "/sites/{s}/objects")
def objects_list(c: Ctx):
    return {"ok": True, "frame": "site", "objects": c.mc.sites.objects(c.args["s"]), "forgotten": c.mc.sites.forgotten(c.args["s"])}


@route("POST", "/sites/{s}/objects/{o}/label")
def object_label(c: Ctx):
    obj = c.mc.sites.label(c.args["s"], c.args["o"], c.body.get("label"))
    c.mc.bus.emit("object-named", site=c.args["s"], object=obj["id"], label=obj["label"])
    return {"ok": True, "object": obj}


@route("GET", "/sites/{s}/objects/{o}/picture")
def object_picture(c: Ctx):
    return "bytes", c.mc.sites.picture(c.args["s"], c.args["o"]), "image/png"


def _thing_changed(c: Ctx, change: str, *ids: str) -> None:
    c.mc.bus.emit("objects", site=c.args["s"], changes=[{"change": change, "id": i} for i in ids])


@route("POST", "/sites/{s}/objects/{o}/note")
def object_note(c: Ctx):
    obj = c.mc.sites.note(c.args["s"], c.args["o"], c.body)
    _thing_changed(c, "noted", obj["id"])
    return {"ok": True, "object": obj}


@route("POST", "/sites/{s}/objects/{o}/forget")
def object_forget(c: Ctx):
    obj = c.mc.sites.forget(c.args["s"], c.args["o"], c.body.get("forever") is True)
    _thing_changed(c, "forgotten", c.args["o"])
    return {"ok": True, "object": obj}


@route("POST", "/sites/{s}/objects/{o}/remember")
def object_remember(c: Ctx):
    obj = c.mc.sites.remember(c.args["s"], c.args["o"])
    _thing_changed(c, "remembered", obj["id"])
    return {"ok": True, "object": obj}


@route("POST", "/sites/{s}/objects/{o}/same")
def object_same(c: Ctx):
    things = c.mc.sites.same(c.args["s"], c.args["o"], str(c.body.get("as")), c.body.get("same"))
    _thing_changed(c, "joined" if len(things) == 1 else "apart", *[t["id"] for t in things])
    return {"ok": True, "objects": things}


@route("GET", "/sites/{s}/inventory")
def inventory(c: Ctx):
    return {"ok": True, "inventory": c.mc.sites.inventory(c.args["s"])}


@route("GET", "/sites/{s}/guardrails")
def guardrails_get(c: Ctx):
    return {"ok": True, "guardrails": c.mc.sites.guardrails(c.args["s"])}


@route("PUT", "/sites/{s}/guardrails")
def guardrails_put(c: Ctx):
    return {"ok": True, "guardrails": c.mc.sites.set_guardrails(c.args["s"], c.body.get("guardrails"))}


# --- training requests (RFC-0057 section 4, step 4) --------------------------------------------------------
# The ledger of what the operator asked a trainer to do and the state they gave it. The operator's own call is the go; an agent has no route here (mcp_server.ALLOWED
# lists none), and there is no STOP and no cancel route: a cancel is a state, refused for a kind that has none (FR1.5).

@route("GET", "/training-requests")
def training_list(c: Ctx):
    return {"ok": True, "requests": c.mc.training.list()}


@route("POST", "/training-requests")
def training_create(c: Ctx):
    """`{job: <job.json>, note?}`: the job held to learning.job and the installation's trainer entry, kept under its job id. 201 for a new request, 200 and the same
    request for a job already asked for. `unchecked` is what the lab could not check offline (an image, a lock): said, not refused."""
    req, created, unchecked = c.mc.training.create(c.body, c.client())
    return (201 if created else 200), {"ok": True, "request": req, "created": created, "unchecked": unchecked}


@route("POST", "/training-requests/{id}/state")
def training_state(c: Ctx):
    """`{state, from?, note?}`: the request in the state the operator gives it, when the state machine allows it from where it is."""
    req = c.mc.training.move(_int(c.args["id"], "training request"), c.body, c.client())
    return {"ok": True, "request": req}


@route("POST", "/training-requests/{id}/confirm-import")
def training_confirm_import(c: Ctx):
    """`{bundle_sha256, model_sha256}`: records that the operator ran `outpost-runner model import --bundle DIR --confirm`, when the Observatory reports the same bundle
    and model for the job. It imports nothing."""
    req = c.mc.training.confirm_import(_int(c.args["id"], "training request"), c.body, c.client())
    return {"ok": True, "request": req}


# What an operator-only call is for, in the words of each refusal: (the act, what needs the approver scope, the verb a `no-real` token may not do).
GO = ("the go", "the go for a training job", "give the go for a training job")
PROMOTION = ("a promotion", "a promotion", "make a promotion")


def operator_only(c: Ctx, act: str, what: str, verb: str) -> None:
    """The checks of a call only the operator makes: a Mission Control token whatever `--require-tokens` says, with the approver scope, a JSON body and the page's own origin."""
    if c.identity is None:      # whatever `--require-tokens` says: this call makes a credential or a record of who put a model on a robot, so it is never open
        raise unauthorized(f"{act} needs a Mission Control token: Authorization: Bearer mc_... (make one with `mission-control token create`)")
    if c.scope == NO_REAL:
        raise scope_forbids_approval(verb)
    if c.scope != APPROVER:       # a plain token, and any token a POST /tokens made, is refused: the scope is the host's to grant
        raise approver_required(what)
    if c.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
        raise ApiError(415, "unsupported_media_type", f"{act} is a JSON body: Content-Type: application/json")
    forwarded = c.headers.get_all("X-Forwarded-Host") or []
    if len(forwarded) > 1:
        raise ApiError(400, "bad_forwarded_host", "X-Forwarded-Host is given once: the Observatory's mount sets it, and a second one is not a mount's")
    origin = c.headers.get("Origin")      # the browser's own host is the mount's X-Forwarded-Host when the call came through the Observatory's /control/, else the Host
    if origin and urlsplit(origin).netloc != (forwarded[0].strip() if forwarded else c.headers.get("Host")):
        raise ApiError(403, "cross_site", f"{act} is given from this server's own page or by a client with no Origin, not from {origin}")
    if c.headers.get("Sec-Fetch-Site") == "cross-site":
        raise ApiError(403, "cross_site", f"{act} is not given from another site's page")


@route("POST", "/training-requests/{id}/approve")
def training_approve(c: Ctx):
    """`{action: submit|cancel|fetch, ttl_s?}`: the operator's go for a trainer that has an adapter (RFC-0057 step 5). Answers once with the approval token, for the trainer
    service; the ledger keeps an event that names the nonce and never the token. A `no-real` token cannot give it, and no MCP tool may call it."""
    operator_only(c, *GO)
    out = c.mc.training.approve(_int(c.args["id"], "training request"), c.body, c.client())
    return {"ok": True, **out}


# --- tokens (§3.9) -------------------------------------------------------------------------------------

@route("GET", "/tokens")
def tokens_list(c: Ctx):
    scope = c.server.require_tokens
    return {"ok": True, "tokens": c.mc.tokens.list(), "required": bool(scope), "scope": "actions" if scope == "actions" else "all" if scope else None}


@route("GET", "/tokens/self")
def tokens_self(c: Ctx):
    """Which client and scope the token the caller presents has (RFC-0059 section 6.5): the page asks before it stores a token, so that an approver one is never kept.
    Never the token or its hash; open to no one without a token, whatever `--require-tokens` says; no MCP tool."""
    if c.identity is None:
        raise unauthorized("this answers about the token it is given: Authorization: Bearer mc_...")
    return {"ok": True, "client": c.identity, "scope": c.scope}


def _forbidden_client(name: str, what: str) -> ApiError:
    return ApiError(403, "forbidden_client", f"over HTTP a client may {what} for its own name only, and never for a name on a robot's takeover list; "
                    f"on the host run: mission-control token create --client {name}", client=name)


@route("POST", "/tokens")
def tokens_create(c: Ctx):
    """A new token for the caller's own client, never for a name on any robot's takeover list (a token is the identity: a leaked or
    careless one must not mint another's, or a takeover's). The token is in this reply and nowhere else: only its hash is kept."""
    client = c.body.get("client")
    if isinstance(client, str) and client.strip():
        client = client.strip()
        takeover = {n for rt in c.mc.robots.values() for n in rt.cfg.takeover}
        if client != c.own() or client in takeover:
            raise _forbidden_client(client, "make a token")
    scope = c.body.get("scope")
    if scope == APPROVER:
        raise scope_not_grantable(scope)
    if scope is not None and scope not in SCOPES:
        raise invalid(f"scope is one of {', '.join(SCOPES)}, or absent for a token with no limit", "bad_scope")
    if c.scope is not None and scope != c.scope:
        raise ApiError(403, "scope_widening", f"this token's scope is {c.scope}: it can make a token of that scope only, never one with no limit or another's", scope=c.scope)
    tid, token = c.mc.tokens.create(client, scope)
    return 201, {"ok": True, "token": {"id": tid, "client": client, "scope": scope, "token": token}}


@route("DELETE", "/tokens/{id}")
def token_revoke(c: Ctx):
    """The caller revokes its own client's tokens (itself included), not another's: that is `mission-control token revoke` on the host."""
    tid = _int(c.args["id"], "token")
    owner = c.mc.tokens.client_of(tid)
    if owner is not None and owner != c.own():
        raise _forbidden_client(owner, "revoke a token")
    return {"ok": True, "token": c.mc.tokens.revoke(tid)}


# --- the live stream ---------------------------------------------------------------------------------

@route("GET", "/events")
def events(c: Ctx):
    return ("stream", c)


@route("GET", "/events/recent")
def events_recent(c: Ctx):
    """GET /events/recent?since=&kinds=a,b&robot=&limit=: the ring as one JSON answer, for a client that cannot hold the stream. Read only."""
    since, limit = _whole(c.q("since"), "since", 0), _whole(c.q("limit", "100"), "limit", 1, 1000)
    kinds = set(c.q("kinds").split(",")) if c.q("kinds") else None
    events, gap = c.mc.bus.recent(since, kinds, c.q("robot"), limit)
    return {"ok": True, "events": events, "seq": c.mc.bus.seq, "gap": gap}


def serve_events(h, c: Ctx) -> None:
    """GET /events?since=&state_hz=&robots=a,b&goal_run=: server-sent events, one per bus event, each with
    its sequence number as the SSE id. Without `since` the stream starts from now; `since=0` replays
    what the ring holds. `state_hz` lowers the state rate for this subscription, within what the
    robot's own rate allows (§3.2.2)."""
    mc, stopping = c.mc, c.server.stopping
    try:
        since = int(c.q("since", c.headers.get("Last-Event-ID") or mc.bus.seq))  # a browser's EventSource resumes with the header
        state_hz = float(c.q("state_hz")) if c.q("state_hz") is not None else None
        goal_run = int(c.q("goal_run")) if c.q("goal_run") is not None else None
        if state_hz is not None and state_hz <= 0:
            raise ValueError
    except ValueError:
        raise invalid("since and goal_run are whole numbers, state_hz a number above 0") from None
    wanted = set(c.q("robots").split(",")) if c.q("robots") else None
    h.send_response(200)
    h.send_header("Content-Type", "text/event-stream")
    h.send_header("Cache-Control", "no-cache")
    h.end_headers()
    h.connection.settimeout(STREAM_TIMEOUT_S)      # not the request timeout: a quiet stream is alive; a client that stops reading is dropped
    last_state: dict = {}
    idle = 0.0
    seq = since
    h.wfile.write(b": connected\n\n")
    h.wfile.flush()
    while not stopping.is_set():
        batch, gap = mc.bus.since(seq, SSE_BATCH)
        if gap:
            h.wfile.write(f"event: gap\ndata: {to_json({'after': seq})}\n\n".encode())
            if not batch:
                seq = 0                  # a Last-Event-ID from before a restart is ahead of the bus, which holds nothing yet: go on from its start
        for e in batch:
            seq = e["seq"]
            if wanted is not None and e.get("robot") not in wanted:
                continue
            if goal_run is not None and e.get("goal_run") != goal_run:
                continue
            if e["kind"] == "state" and state_hz is not None:
                if e["t"] - last_state.get(e["robot"], -1e18) < 1.0 / state_hz - 1e-6:
                    continue
                last_state[e["robot"]] = e["t"]
            h.wfile.write(f"id: {e['seq']}\nevent: {e['kind']}\ndata: {to_json(e)}\n\n".encode())
        h.wfile.flush()
        if not batch:
            if mc.bus.wait(seq, 1.0):
                continue
            idle += 1.0
            if idle >= KEEPALIVE_S:
                idle = 0.0
                h.wfile.write(b": keepalive\n\n")
                h.wfile.flush()
        else:
            idle = 0.0


# --- the server --------------------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "mission-control/0.1"
    timeout = REQUEST_TIMEOUT_S

    def log_message(self, fmt, *args):
        pass

    def _send(self, status: int, payload: dict) -> None:
        data = to_json(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _static(self, path: str) -> None:
        """The page: index.html at / and the files of web/ under /web/. A name is one plain file name."""
        name = "index.html" if path == "/" else path[len("/web/"):]
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", name) or not (WEB / name).is_file():
            raise ApiError(404, "no_route", f"no such file {path}")
        self._file(WEB / name, CONTENT_TYPES.get(Path(name).suffix, "application/octet-stream"))

    def _lib(self, path: str) -> None:
        """The shared web library (libs/web) under /lib/: a file in it, never a path outside it; the vendored three.js is cached for a day."""
        rel = unquote(path[len("/lib/"):])
        p = (LIB / rel).resolve()
        if not rel or LIB.resolve() not in p.parents or not p.is_file():
            raise ApiError(404, "no_route", f"no such file {path}")
        # a jsDelivr bundle the viewer imports is named `+esm`, with no extension (libs/web/vendor/npm/README.md)
        self._file(p, CONTENT_TYPES[".js"] if p.name == "+esm" else CONTENT_TYPES.get(p.suffix, "application/octet-stream"), "public, max-age=86400" if "vendor" in p.relative_to(LIB.resolve()).parts else "no-cache")

    def _file(self, p: Path, ctype: str, cache: str = "no-cache") -> None:
        """A file with an ETag (304 when the client has it)."""
        st = p.stat()
        etag = f'"{st.st_size:x}-{st.st_mtime_ns:x}"'
        self.send_response(304 if self.headers.get("If-None-Match") == etag else 200)
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", cache)
        if self.headers.get("If-None-Match") == etag:
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = p.read_bytes()
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _bytes(self, data: bytes, ctype: str) -> None:
        self.send_response(200)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _identity(self, query: dict) -> tuple:
        """(client, scope) of a valid token, else (None, None). The token is `Authorization: Bearer ...`, or `?token=` (an EventSource sets no header)."""
        auth = self.headers.get("Authorization", "")
        token = auth[len("Bearer "):] if auth.startswith("Bearer ") else (query.get("token") or [None])[0]
        return (self.server.mc.tokens.lookup(token) if token else None) or (None, None)

    def _body(self, limit: int = MAX_BODY):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0:
            raise ApiError(400, "bad_length", "Content-Length is a count of bytes")
        if length > limit:
            raise ApiError(413, "too_large", f"a body is at most {limit} bytes")
        if length == 0:
            return {}
        def not_json(name):
            raise ValueError(f"{name} is not JSON")

        try:
            body = json.loads(self.rfile.read(length), parse_constant=not_json)      # NaN and Infinity are not JSON; a number from them would move a robot
        except (ValueError, RecursionError) as exc:      # JSONDecodeError and a body that is not UTF-8 are ValueErrors
            raise ApiError(400, "bad_json", f"the body is not JSON: {exc}") from None
        if not isinstance(body, dict):
            raise ApiError(400, "bad_json", "the body is a JSON object")
        return body

    def _handle(self, method: str) -> None:
        url = urlsplit(self.path)
        try:
            if method == "GET" and (url.path == "/" or url.path.startswith("/web/")):
                self._static(url.path)
                return
            if method == "GET" and url.path.startswith("/lib/"):
                self._lib(url.path)
                return
            for r in ROUTES:
                m = r.regex.match(url.path.rstrip("/") or "/")
                if m and r.method == method:
                    break
            else:
                known = [r for r in ROUTES if r.regex.match(url.path.rstrip("/"))]
                if known:
                    raise ApiError(405, "method_not_allowed", f"{method} is not allowed here: {sorted({r.method for r in known})}")
                raise ApiError(404, "no_route", f"no such path {url.path}")
            query = parse_qs(url.query)
            identity, token_scope = self._identity(query)
            scope = self.server.require_tokens      # True: every call; "actions": only what is not a read (RFC-0024 question 4)
            if identity is None and r.fn.__name__ not in OPEN_ROUTES and (scope is True or (scope == "actions" and method != "GET")):
                raise unauthorized("this server wants a token: Authorization: Bearer mc_... (the event stream also takes ?token=)"
                                   if "Authorization" not in self.headers and "token" not in query else "that token is not valid (revoked or unknown)")
            body = {}
            if method in ("POST", "PUT", "DELETE"):
                try:
                    body = self._body(BODY_LIMITS.get(r.fn.__name__, MAX_BODY))
                except ApiError:
                    if r.fn.__name__ not in ("stop", "stop_all"):
                        raise                  # STOP is accepted whatever the body says (RFC-0017 §3.4): the client falls back to X-Client
            ctx = Ctx(self.server.mc, m.groupdict(), query, body, self.headers, self.server, identity, token_scope)
            result = r.fn(ctx)
            if isinstance(result, tuple) and result and result[0] == "stream":
                serve_events(self, result[1])
                return
            if isinstance(result, tuple) and result and result[0] == "file":
                self._file(result[1], result[2])
                return
            if isinstance(result, tuple) and result and result[0] == "bytes":
                self._bytes(result[1], result[2])
                return
            status, payload = result if isinstance(result, tuple) else (200, result)
            self._send(status, payload)
        except ApiError as exc:
            self._send(exc.status, exc.to_json())
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except Exception as exc:
            print(f"mission-control: {method} {redact_token(self.path)}: {type(exc).__name__}: {exc}", file=sys.stderr)
            try:
                self._send(500, {"ok": False, "error": {"code": "internal", "message": f"{type(exc).__name__}: {exc}"}})
            except OSError:
                pass

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_DELETE(self):
        self._handle("DELETE")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, mc: MissionControl, require_tokens: bool | str = False):
        super().__init__(address, Handler)
        self.mc = mc
        self.require_tokens = require_tokens
        self.stopping = threading.Event()

    def shutdown(self) -> None:
        self.stopping.set()
        self.mc.bus.wake()
        super().shutdown()


def serve(mc: MissionControl, host: str = "127.0.0.1", port: int = 8060, require_tokens: bool | str = False) -> Server:
    """Build the server; the caller runs `serve_forever` (in a thread, for a test)."""
    return Server((host, port), mc, require_tokens)
