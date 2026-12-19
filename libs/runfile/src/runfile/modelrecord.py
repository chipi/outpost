"""The model record (RFC-0044 section 4.3): what a learned model is, beside the file, as `<sha256>.onnx.json` next to `<sha256>.onnx` in the installation's
`models` folder. `outpost-runner model import` writes it, the robot's learned controller reads it, and the profile never holds a path.

    {"sha256": "...", "robot": "duck", "layer": "local_controller", "task": "Mjlab-Nav-MicroDuck", "obs_layout": "nav-1343-v1",
     "policy_step_s": 0.02, "lateral_limit": 0.12,
     "residual": {"limits": [0.35, 0.12, 0.75], "slew": [1.0, 1.0, 3.0], "max_age_s": 0.25, "lateral_ratio": 0.35},
     "floor_validity_m": 0.556, "default_pose": {"left_hip_yaw": 0.0, "...": 0.0},
     "trained_on": {"profile_checksum": null, "values": {}}}

A record missing a field, or holding one it does not know, is refused. `trained_on.values` maps a profile key to the value training read: when one differs from the
profile, `trained_on_report` says so. A model trained before this record existed has `trained_on` empty (it was not recorded) and the numbers the duck's
learned.py held when it was trained (`for_model`; robots/duck/tests/test_model_check.py keeps the two equal). Standard library only."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

LAYER = "local_controller"
OBS_LAYOUT = "nav-1343-v1"
FIELDS = ("sha256", "robot", "layer", "task", "obs_layout", "policy_step_s", "lateral_limit", "residual", "floor_validity_m", "default_pose", "trained_on")
RESIDUAL = ("limits", "slew", "max_age_s", "lateral_ratio")
ONLY_IN_A_RECORD = ("residual", "floor_validity_m", "default_pose", "trained_on")     # a sidecar `outpost-runner model declare` wrote has none of these

# the numbers the models trained so far were trained with (robots/duck/src/duck/plugins/learned.py's constants, which stay until step 6b)
LIMITS, SLEW, MAX_AGE_S, LATERAL_RATIO = (0.35, 0.12, 0.75), (1.0, 1.0, 3.0), 0.25, 0.35
FLOOR_VALIDITY_M = 0.556
DEFAULT_POSE = {"left_hip_yaw": 0.0, "left_hip_roll": -0.0873, "left_hip_pitch": -0.4579, "left_knee": -0.0049, "left_ankle": 0.4530,
                "neck_pitch": 0.3491, "head_pitch": 0.3491, "head_yaw": 0.0, "head_roll": 0.0,
                "right_hip_yaw": 0.0, "right_hip_roll": 0.0873, "right_hip_pitch": 0.4579, "right_knee": 0.0049, "right_ankle": -0.4530}


def record_path(folder: Path, sha256: str) -> Path:
    return Path(folder) / f"{sha256}.onnx.json"


def model_path(folder: Path, sha256: str) -> Path:
    return Path(folder) / f"{sha256}.onnx"


def is_record(raw) -> bool:
    """A record, as against the bare sidecar of `outpost-runner model declare`: it holds a field only a record has."""
    return isinstance(raw, dict) and any(k in raw for k in ONLY_IN_A_RECORD)


def for_model(sha256: str, robot: str, layer: str, task: str | None, policy_step_s: float, lateral_limit: float) -> dict:
    """The record of a model trained so far: its own rate and lateral limit, the numbers it was trained with, `trained_on` empty."""
    return {"sha256": sha256, "robot": robot, "layer": layer, "task": task, "obs_layout": OBS_LAYOUT, "policy_step_s": policy_step_s, "lateral_limit": lateral_limit,
            "residual": {"limits": [LIMITS[0], lateral_limit, LIMITS[2]], "slew": list(SLEW), "max_age_s": MAX_AGE_S, "lateral_ratio": LATERAL_RATIO},
            "floor_validity_m": FLOOR_VALIDITY_M, "default_pose": dict(DEFAULT_POSE), "trained_on": {"profile_checksum": None, "values": {}}}


def _number(v, where: str, minimum: float, strict: bool) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < minimum or (strict and v == minimum):
        raise ValueError(f"{where}: {v!r} is not a number {'above' if strict else 'at least'} {minimum}")
    return float(v)


def _triple(v, where: str, minimum: float, strict: bool) -> list:
    if not (isinstance(v, list) and len(v) == 3):
        raise ValueError(f"{where}: three numbers expected, not {v!r}")
    return [_number(x, f"{where}[{i}]", minimum, strict) for i, x in enumerate(v)]


def check(raw, where: str) -> dict:
    """The record, or a ValueError naming `where` and the field that is missing, unknown or out of range."""
    if not isinstance(raw, dict):
        raise ValueError(f"{where}: a JSON object expected")
    missing = [k for k in FIELDS if k not in raw]
    if missing:
        raise ValueError(f"{where}: the model record has no {', '.join(missing)} (RFC-0044 section 4.3: a record missing a field is refused)")
    extra = sorted(set(raw) - set(FIELDS))
    if extra:
        raise ValueError(f"{where}: the model record has fields it does not know: {', '.join(extra)}")
    if not (isinstance(raw["sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", raw["sha256"])):
        raise ValueError(f"{where}: sha256 {raw['sha256']!r} is not 64 lower-case hex digits")
    for k in ("robot", "layer", "obs_layout"):
        if not (isinstance(raw[k], str) and raw[k]):
            raise ValueError(f"{where}: {k} {raw[k]!r} is not a name")
    if raw["task"] is not None and not isinstance(raw["task"], str):
        raise ValueError(f"{where}: task {raw['task']!r} is not a name (or null)")
    _number(raw["policy_step_s"], f"{where}: policy_step_s", 0.0, True)
    lateral = _number(raw["lateral_limit"], f"{where}: lateral_limit", 0.0, False)
    res = raw["residual"]
    if not isinstance(res, dict):
        raise ValueError(f"{where}: residual must be an object of {', '.join(RESIDUAL)}")
    absent = [k for k in RESIDUAL if k not in res]
    if absent or set(res) - set(RESIDUAL):
        raise ValueError(f"{where}: residual must hold exactly {', '.join(RESIDUAL)}" + (f"; it has no {', '.join(absent)}" if absent else ""))
    limits = _triple(res["limits"], f"{where}: residual.limits", 0.0, False)
    _triple(res["slew"], f"{where}: residual.slew", 0.0, True)
    _number(res["max_age_s"], f"{where}: residual.max_age_s", 0.0, True)
    _number(res["lateral_ratio"], f"{where}: residual.lateral_ratio", 0.0, False)
    if limits[1] != lateral:
        raise ValueError(f"{where}: lateral_limit {lateral} is not residual.limits[1] {limits[1]}: one number, said twice, and they differ")
    _number(raw["floor_validity_m"], f"{where}: floor_validity_m", 0.0, True)
    pose = raw["default_pose"]
    if not (isinstance(pose, dict) and set(pose) == set(DEFAULT_POSE)):
        gone = sorted(set(DEFAULT_POSE) - set(pose)) if isinstance(pose, dict) else sorted(DEFAULT_POSE)
        raise ValueError(f"{where}: default_pose must give exactly the 14 joints the controller reads" + (f"; it has no {', '.join(gone)}" if gone else ""))
    for name, v in pose.items():
        _number(v, f"{where}: default_pose.{name}", -math.inf, False)
    trained = raw["trained_on"]
    if not (isinstance(trained, dict) and set(trained) == {"profile_checksum", "values"} and isinstance(trained["values"], dict)
            and (trained["profile_checksum"] is None or isinstance(trained["profile_checksum"], str))):
        raise ValueError(f"{where}: trained_on must be {{\"profile_checksum\": null or a checksum, \"values\": {{profile key: value}}}}")
    return raw


def read(path: Path) -> dict | None:
    """The record beside a model (`<model>.onnx.json`), checked; None when the file is absent or is a bare sidecar (no field only a record has)."""
    path = Path(path)
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text())
    except ValueError as exc:
        raise ValueError(f"sidecar {path}: not JSON ({exc})") from None
    return check(raw, str(path)) if is_record(raw) else None


def trained_on_report(record: dict, profile) -> list:
    """What the profile now says differently from what the model trained on: one line per key of `trained_on.values` whose value is not the profile's.
    `profile` is anything with `get(dotted.path)` (a runfile.profile.Profile)."""
    said = []
    for key, was in record["trained_on"]["values"].items():
        now = profile.get(key)
        if now != was:
            said.append(f"{key}: the model trained on {was!r}, the profile has {now!r}")
    return said
