"""The Workshop's MCP server: an outside agent's read-only way into the inventory, the units, the sensor pages, the lessons and the training projects (RFC-0042 seam 21, RFC-0059, the operator's
decision of 2026-12-23: no write tools). It is a client of the HTTP API (CONTRACT.md, /api/v1), like the pages, and has no path of its own; it speaks MCP over
stdio (`outpost-workshop mcp --url U`).

Read only is enforced where it cannot be forgotten: every call goes through `Api`, whose allow-list is GET routes and nothing else. There is no way to accept a
unit, save a preset, promote a draft, re-record a unit, or send a JSON-RPC call to a reader, whatever a tool asks, and a tool added carelessly cannot reach them
either.

Not covered, because each is a write, an ask of a reader or a draw of the page, not a read of the files: a unit's live state (`/units/{label}/live` asks the readers),
its runs (the Observatory's), discovery, the drivers, the presets, the kinds and the catalogs. The pages read those; an agent that needs one asks the page's route."""

import json
import os
import re
import urllib.error
import urllib.request
from urllib.parse import quote

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

ENV_URL = "OUTPOST_WORKSHOP_URL"
TIMEOUT_S = 15.0

_ID = r"[a-z0-9][a-z0-9-]*"                       # a sensor or lesson id (sensorpage.ID, lesson.ID): no slash, no dot, so no way to another route
_LABEL = r"(?!\.{1,2}$)[A-Za-z0-9_.~%-]+"        # a unit label as `q` writes it: one percent-encoded segment (a label is any non-empty string), never `.` or `..`
# (method, path under /api/v1) of every call this server may make. Nothing else is called, whatever a tool asks.
ALLOWED = [(m, re.compile("^" + p + "$")) for m, p in [
    ("GET", "/units"), ("GET", f"/units/{_LABEL}"), ("GET", "/sensors"), ("GET", f"/sensors/{_ID}"), ("GET", "/lessons"), ("GET", f"/lessons/{_ID}"),
    ("GET", "/projects"), ("GET", f"/projects/{_ID}"),
]]


class Refused(ToolError):
    """This server does not do that, whatever the agent asks."""


def q(value) -> str:
    """A value as one path segment: a slash in an id cannot make another route."""
    return quote(str(value), safe="")


class Api:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/") + "/api/v1"

    def call(self, method: str, path: str, query: dict | None = None):
        if not any(m == method and rx.match(path) for m, rx in ALLOWED):
            raise Refused(f"refused: this server may not call {method} {path}")
        url = self.base + path + ("?" + "&".join(f"{k}={quote(str(v))}" for k, v in query.items() if v is not None) if query else "")
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=TIMEOUT_S) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            try:
                err = json.loads(exc.read()).get("error")
            except ValueError:
                err = None
            raise ToolError(f"{exc.code}: {err.get('message') if isinstance(err, dict) else err or exc.reason}") from None
        except urllib.error.URLError as exc:
            raise ToolError(f"unreachable: the Workshop at {self.base} did not answer ({exc.reason})") from None


def build_server(base_url: str | None = None) -> MCPServer:
    url = base_url or os.environ.get(ENV_URL)
    if not url:
        raise ValueError(f"the Workshop's address is required: --url or {ENV_URL} (there is no default)")
    api = Api(url)
    mcp = MCPServer("workshop", instructions=(
        "The Workshop: the lab's sensor inventory, read only, as its pages show it. get_inventory lists the units (one physical sensor each, by label) with "
        "their sensor model, place, status and problems; get_unit gives one unit's record, history and calibration. list_sensors lists the sensor models "
        "(the catalog's pages) and get_sensor one model's page: its facts with their sources, its settings, the lessons that cover it. list_lessons and "
        "get_lesson give the lessons (how a sensor works), rendered with the sensor page's nominal values, each number with its evidence. Lists take the "
        "filters, sort and paging the pages use. You cannot accept a unit, save a preset, promote a page, re-record a unit or control a reader."))

    @mcp.tool()
    def get_inventory(q: str | None = None, kind: str | None = None, maker: str | None = None, where: str | None = None, status: str | None = None,
                      live: str | None = None, sensor: str | None = None, sort: str | None = None, dir: str | None = None,
                      limit: int | None = None, offset: int | None = None) -> dict:
        """The units (the inventory), as the My devices page lists them: label, sensor and its name, maker, kinds, where, since, status, serial, firmware, problems,
        live. Filters: q (words that must all appear), kind, maker, where (the unit's place kind), status (ok, unsure, broken, problem), live (live, stale,
        no_reader, offline) and sensor (a sensor page's id). `sort` is label, sensor, maker, kind, where, since, status or live; `dir` asc or desc; with
        `limit` (20, 50 or 100) or `offset` the answer is one page. The answer also counts the facets."""
        return api.call("GET", "/units", {"q": q, "kind": kind, "maker": maker, "where": where, "status": status, "live": live, "sensor": sensor,
                                          "sort": sort, "dir": dir, "limit": limit, "offset": offset})

    @mcp.tool()
    def get_unit(label: str) -> dict:
        """One unit: its row, its record as the units file holds it, its history (where it has been) and its calibration entries with their evidence counts."""
        return api.call("GET", f"/units/{q(label)}")

    @mcp.tool()
    def list_sensors(q: str | None = None, kind: str | None = None, status: str | None = None, catalog: str | None = None, maker: str | None = None,
                     sort: str | None = None, dir: str | None = None, limit: int | None = None, offset: int | None = None) -> dict:
        """The sensor models (the catalog's pages) as the Sensors page lists them: id, name, maker, kinds, driver, stage, status, pictures and the units of the
        model. Filters: q, kind, status (verified, draft, retired), catalog (shared, private, other:<folder>), maker. `sort` is name, maker, kind, status,
        catalog, units, driver or stage; `dir` asc or desc; `limit` (20, 50, 100) and `offset` page it. A page that is not valid is in `problems`."""
        return api.call("GET", "/sensors", {"q": q, "kind": kind, "status": status, "catalog": catalog, "maker": maker, "sort": sort, "dir": dir,
                                            "limit": limit, "offset": offset})

    @mcp.tool()
    def get_sensor(id: str) -> dict:
        """One sensor model: its page as validated (facts with source, quote and date; settings; documents), its kinds, status, the labels of its units, the
        lessons that cover it and the physics checks of its facts."""
        return api.call("GET", f"/sensors/{q(id)}")

    @mcp.tool()
    def list_lessons() -> dict:
        """The lessons, in their order: id, title, levels, and the sensors each covers with the page's name; a lesson that cannot be read is in `problems`."""
        return api.call("GET", "/lessons")

    @mcp.tool()
    def get_lesson(id: str, sensor: str | None = None) -> dict:
        """One lesson rendered with the nominal values of a sensor it covers (default: its first): the levels' text, every input and formula with its value,
        unit, label (nominal, constant, assumed, derived) and evidence, the sources, and the physics checks."""
        return api.call("GET", f"/lessons/{q(id)}", {"sensor": sensor})

    @mcp.tool()
    def list_projects() -> dict:
        """The training projects (RFC-0059): id, title, kind, robot, environment, status (open or concluded), how it ended, its attempts, whether its goal is locked and the state of its history. Read only."""
        return api.call("GET", "/projects")

    @mcp.tool()
    def get_project(id: str) -> dict:
        """One training project as its events add up: the problem, the goal and its lock, the baseline and its commit, the test sets with their roles, every attempt with its parent, change, outcome, references and counts (a count at another commit than the baseline's is marked not comparable), the draft and the conclusion. Read only: no verdict is computed."""
        return api.call("GET", f"/projects/{q(id)}")

    return mcp
