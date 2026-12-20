"""A robot's newest runs for the page's runs pane, read through the Observatory's API, never its files or index (AGENTS.md rule 3): its
`GET /api/v1/runs?robot=<robot>&limit=<n>`, each run with its readable `title`. The Observatory is the one mapsave reads maps from (the
robot's adapter names it, else the installation file's `observatory`); with none named, or none answering, the pane says why instead."""

import json
import urllib.error
import urllib.parse
import urllib.request

from .errors import ApiError
from .mapsave import OBSERVATORY_TIMEOUT_S, _observatory

LIMIT = 5
FIELDS = ("key", "title", "kind", "scene", "status", "started_at_ns", "length_s", "verdict", "outcome")


def recent(mc, rid: str, limit: int = LIMIT) -> dict:
    """`{observatory, robot, runs, why?}`: the robot's newest `limit` runs, newest first; `observatory` is where the page links each run
    (`<observatory>/watch/<key>`) and the whole list (`<observatory>/web/three/?robot=<robot>`)."""
    rt = mc.robot(rid)
    robot = rt.cfg.robot or rt.cfg.id
    try:
        base = _observatory(mc, rid)
    except ApiError:
        return {"observatory": None, "robot": robot, "runs": [],
                "why": "No Observatory is named on this machine: say where it is in the installation file's `observatory`."}
    url = f"{base}/api/v1/runs?" + urllib.parse.urlencode({"robot": robot, "limit": limit})
    try:
        with urllib.request.urlopen(url, timeout=OBSERVATORY_TIMEOUT_S) as resp:
            rows = json.loads(resp.read())
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"observatory": base, "robot": robot, "runs": [], "why": f"the Observatory at {base} did not answer: {exc}"}
    rows = sorted((r for r in rows if isinstance(r, dict)), key=lambda r: r.get("started_at_ns") or 0, reverse=True)[:limit]
    return {"observatory": base, "robot": robot, "runs": [{k: r.get(k) for k in FIELDS} for r in rows]}
