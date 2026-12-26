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
SCORE_FIELDS = ("state", "line", "reason")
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
    runs = [{k: r.get(k) for k in FIELDS} for r in rows]
    if _has_camera_ai(rt):
        for run in runs:
            run["camera_ai"] = _score(base, run["key"])
    return {"observatory": base, "robot": robot, "runs": runs}


def _has_camera_ai(rt) -> bool:
    """Whether the robot's profile (the variant it runs in) has a perception sensor: only such a robot's runs are asked for a score."""
    sensors = (rt.cfg.profile.data.get("sensors") if getattr(rt.cfg, "profile", None) is not None else None) or {}
    return any(isinstance(e, dict) and e.get("kind", i) == "perception" for i, e in sensors.items())


def _score(base: str, key) -> dict:
    """The run's camera AI score through the Observatory's `GET /api/v1/runs/<key>/perception`: `{state, line?, reason?}`, its words as it gives them; one that does not answer says so."""
    try:
        url = f"{base}/api/v1/runs/{urllib.parse.quote(str(key), safe='/')}/perception"
        with urllib.request.urlopen(url, timeout=OBSERVATORY_TIMEOUT_S) as resp:
            doc = json.loads(resp.read())
        if not isinstance(doc, dict) or not isinstance(doc.get("state"), str):
            raise ValueError("not a camera AI reading")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"state": "unreadable", "line": f"No score: the Observatory did not give one ({exc})"}
    out = {k: doc.get(k) for k in SCORE_FIELDS}
    if out["line"] is None:
        out["line"] = f"{'Score not ready' if out['state'] == 'pending' else 'No score'}: {doc.get('reason') or 'none recorded'}"        # pending: the referee writes it a moment after the run ends
    return out
