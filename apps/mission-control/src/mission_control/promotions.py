"""The record that the operator put a trained model on a simulated robot, and that they went back (RFC-0059 step P4; PRD-005 FR6; RFC-0031 section 7.1).

A promotion is a row in an append-only table (store.py, `promotions`): the model's sha256, the robot, the profile version made current, the version that was current before, who
asked, why, the project and attempt that produced the model and the comparison shown, kept whole. The model itself reaches the robot as a saved profile version made current
(FR6.5), so what is current is the profile store's, never this table's: the rows say who put a model there and which version is the way back, nothing runs from them.

This module holds the ledger and what is read from a profile. Making a version current, with the refusals around it, is profiles.py's."""

import json
import math
import re

from runfile.profile import LEARNED, FormatError, merge_variant

from .errors import invalid

LAYER = "local_controller"
ATTEMPT = re.compile(r"a[1-9][0-9]{0,3}")      # a project's name for an attempt (the Workshop's projects.py)
REASON_MAX, NAME_MAX, SOURCE_MAX = 2000, 200, 500
COMPARISON = ("set", "passes", "scenes", "runs_per_scene", "contacts", "baseline_passes", "baseline_contacts", "p_value", "interval", "source")
COLUMNS = ("id", "at", "robot", "kind", "version", "from_version", "model_sha256", "client", "reason", "project", "attempt", "comparison")


def _sim(raw) -> dict:
    """The profile as the simulator reads it; one with no simulator variant is read as its base (a learned controller is the simulator's)."""
    try:
        return merge_variant(raw, "sim")
    except FormatError:
        return {k: v for k, v in raw.items() if k != "variants"}


def sim_controller(raw):
    """The name of the local controller a profile names in the simulator: `rules@1`, `learned@<8 hex>`."""
    return (_sim(raw).get("plugins") or {}).get(LAYER)


def sim_model(raw) -> str | None:
    """The sha256 of the learned local controller a profile names in the simulator, else None (the rules)."""
    named = sim_controller(raw)
    if not (isinstance(named, str) and LEARNED.match(named)):
        return None
    return ((_sim(raw).get("models") or {}).get(LAYER) or {}).get("sha256")


def _text(value, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise invalid(f"{name} is text of 1 to {limit} characters")
    return value.strip()


def _whole(value, name: str, low: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < low:
        raise invalid(f"{name} is a whole number from {low}")
    return value


def _number(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise invalid(f"{name} is a number")
    return value


def reason_of(body) -> str:
    return _text(body.get("reason"), "reason", REASON_MAX)


def comparison_of(value) -> dict:
    """The comparison shown at the promotion (FR6.6), exactly the numbers a reader needs and a link to where they are from, not a sentence."""
    if not isinstance(value, dict) or set(value) != set(COMPARISON):
        raise invalid(f"comparison is an object of exactly {', '.join(COMPARISON)}")
    interval = value["interval"]
    if interval is not None:
        if not (isinstance(interval, list) and len(interval) == 2):
            raise invalid("comparison.interval is null or a list of two numbers")
        interval = [_number(x, "comparison.interval") for x in interval]
    p = _number(value["p_value"], "comparison.p_value")
    if not 0 <= p <= 1:
        raise invalid("comparison.p_value is a number from 0 to 1")
    n = {k: _whole(value[k], f"comparison.{k}", 1 if k in ("scenes", "runs_per_scene") else 0) for k in ("passes", "scenes", "runs_per_scene", "contacts", "baseline_passes", "baseline_contacts")}
    if max(n["passes"], n["baseline_passes"]) > n["scenes"] * n["runs_per_scene"]:
        raise invalid("comparison: more passes than runs (scenes times runs_per_scene)")
    if interval is not None and interval[0] > interval[1]:
        raise invalid("comparison.interval is the lower number, then the higher")
    return {"set": _text(value["set"], "comparison.set", NAME_MAX), **n, "p_value": p, "interval": interval, "source": _text(value["source"], "comparison.source", SOURCE_MAX)}


def project_of(body) -> tuple:
    attempt = body.get("attempt")
    if not (isinstance(attempt, str) and ATTEMPT.fullmatch(attempt)):
        raise invalid("attempt is the attempt's name in its project: a1, a2, ...")
    return _text(body.get("project"), "project", NAME_MAX), attempt


class Promotions:
    def __init__(self, store, wall):
        self.store, self.wall = store, wall

    def record(self, robot, kind, version, from_version, model, client, reason, project=None, attempt=None, comparison=None) -> dict:
        rid = self.store.execute(
            "INSERT INTO promotions (at, robot, kind, version, from_version, model_sha256, client, reason, project, attempt, comparison) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (self.wall(), robot, kind, version, from_version, model, client, reason, project, attempt, json.dumps(comparison) if comparison is not None else None))
        return self.row(rid)

    def row(self, rid) -> dict:
        r = self.store.one(f"SELECT {', '.join(COLUMNS)} FROM promotions WHERE id = ?", (rid,))
        return {**r, "comparison": json.loads(r["comparison"]) if r["comparison"] is not None else None}

    def list(self, robot) -> list:
        """Newest first."""
        return [self.row(r["id"]) for r in self.store.all("SELECT id FROM promotions WHERE robot = ? ORDER BY id DESC", (robot,))]

    def on(self, robot, model, version) -> dict | None:
        """The promotion that put `model` on the robot: the newest that made `version` current, else (a version saved since, with the same model) the newest of that sha256; None
        when no model is on the robot or none was promoted. The version comes first because one model may be promoted twice with other options, and each has its own way back."""
        if model is None:
            return None
        r = self.store.one("SELECT id FROM promotions WHERE robot = ? AND kind = 'promote' AND model_sha256 = ? ORDER BY version = ? DESC, id DESC LIMIT 1", (robot, model, version))
        return self.row(r["id"]) if r else None
