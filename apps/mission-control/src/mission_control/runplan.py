"""An ended goal run on the floor plan of its world, for the answer on the page: the world's file, the route driven and the things found, read through the
Observatory's API (`GET /api/v1/scenes/<id>`, `GET /api/v1/runs/<key>/card`), never a run's file (AGENTS.md rule 3). What cannot be read is null and
`why` says so: the answer stands without its picture."""

import json
import urllib.error
import urllib.parse
import urllib.request

from .errors import ApiError
from .mapsave import OBSERVATORY_TIMEOUT_S, _observatory
from .robotscene import SCENE_KEYS
from .worlds import MADE, made_world


def _read(base: str, path: str):
    with urllib.request.urlopen(base + path, timeout=OBSERVATORY_TIMEOUT_S) as resp:
        return json.loads(resp.read())


def of_run(mc, run_id: int) -> dict:
    """`{run_key, watch, scene, route, found, why?}`: `route` and `found` as the Observatory's card has them, in the scene's own frame; `watch` is the run's page there."""
    row = mc.get_run(run_id)
    key, rid = row.get("run_key"), row["robot"]
    out = {"run_key": key, "watch": None, "scene": None, "route": None, "found": []}
    if not key or len(key.split("/")) != 3:
        return {**out, "why": "This run left no recording."}
    try:
        base = _observatory(mc, rid)
    except ApiError:
        return {**out, "why": "No Observatory is named on this machine: say where it is in the installation file's `observatory`."}
    quoted, world = urllib.parse.quote(key, safe="/"), key.split("/")[1]
    try:
        card = _read(base, f"/api/v1/runs/{quoted}/card")
        out.update(watch=f"watch/{quoted}", route=card.get("route"), found=card.get("found") or [])
        try:
            scene = _read(base, f"/api/v1/scenes/{urllib.parse.quote(world, safe='')}")
        except urllib.error.HTTPError:
            if not MADE.fullmatch(world):
                raise
            scene = made_world(mc, rid, world)["scene"]
        out["scene"] = {k: scene.get(k) for k in SCENE_KEYS}
    except ApiError as said:
        return {**out, "why": said.message}
    except urllib.error.HTTPError as exc:
        return {**out, "why": f"the Observatory answered {exc.code} for this run"}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {**out, "why": f"the Observatory at {base} did not answer: {exc}"}
    return out
