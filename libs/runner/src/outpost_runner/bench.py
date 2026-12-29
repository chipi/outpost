"""A bench file and its session as a run (RFC-0042 section 3.5, W1b, and its amendment of 2026-12-22, "Bench sessions"). Pure: nothing here starts a simulator or reads the robot's gate; the command that does
(`outpost-runner bench run`) gives this module the readings.

A bench file is `sensors/benches/<kind>/<id>.json`:

    {"bench_version": 1, "id", "kind": "range", "sensor": <a sensor page's id>, "robot": <the robot that carries the sensor>, "target": <a box of the scene>,
     "scene": {"id", "bounds", "boxes"}, "steps": [{"distance_m", "n_readings"}], "truth": {"source", "error_mm"}, "rules": {"range_error_mm"},
     "score": {"penalty_mm"}, "needs_motion", "needs_render", "rate_hz_min"}

The robot is a field, never a constant: the mount of the sensor comes from that robot's profile (AGENTS.md rule 1), and the session's key is `<robot>/<scene id>/<run>`, because the run format wants a
bench run's robot to be its key's first part. The scene is inline static boxes sent to the host service by content; the target is a wall square to the robot's heading (yaw 0), its face the box's
`cx - hx`. A step puts the sensor `distance_m` from that face; the truth is the beam's length to the face's plane from the pose the simulator says the robot has.

The score is one number, lower is better: the mean over the measured steps of each step's mean absolute error in mm, plus `score.penalty_mm` for every step outside `rules.range_error_mm` (a step with
no return at all is outside it, and leaves the mean to the others). A rule tighter than the truth's own error is refused when the file is read (section 3.5).

The session is a run of kind `bench`: the header carries the session (role, bench, units, mode, the input identities, the truth, the rules, each step's result and the score) and the provenance block
(runfile.provenance); each step is an `event`; `end` carries the score. `report.json` is written beside the run's file, a place runs have (the reader's `settings-dump/` folder is one); nothing reads it today. `notes` are what the writer says about the session's limits (the simulated sensor's rounding, say), in both."""

from __future__ import annotations

import hashlib
import json
import math
import shutil
from pathlib import Path

from runfile import keys, mcapio, provenance, scenefile

BENCH_VERSION = 1
WIDTH_VERSION = 2                 # adds `measures`: "distance" (version 1's bench) or "width" (where a target moved sideways is lost)
MEASURES = ("distance", "width")
KEYS = {"bench_version", "id", "kind", "sensor", "robot", "target", "scene", "steps", "truth", "rules", "score", "needs_motion", "needs_render", "rate_hz_min"}
DISTANCE_ONLY = {"rules", "score"}
WIDTH_ONLY = {"background", "target_is"}
APART_M = 0.1                     # the target's range must be this much under the background's at every step, or a reading cannot be told as one or the other
RULES = {"range": {"range_error_mm"}}       # the gap rules each kind has been built with; the others (`lost_returns`, `angle_error_deg`, `rate_hz`) come with their kinds
TRUTH_SOURCES = ("sim", "tape", "iphone", "marker", "calibration")
ROLES = ("sweep", "baseline", "fit", "held_out")
MODES = ("sim",)
BOX = ("cx", "cy", "z0", "z1", "hx", "hy")
PROGRAM = "outpost-runner"
EVENT = "bench-step"


class BenchError(ValueError):
    """A bench file, a placement or a session that is not one: the sentence names what."""


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _part(name, what: str) -> None:
    try:
        keys.check_part(name, what)
    except ValueError as exc:
        raise BenchError(str(exc)) from None


def check(raw, where: str = "the bench file") -> dict:
    """The bench file's content, checked; BenchError naming `where` and the field otherwise."""
    def bad(why: str) -> BenchError:
        return BenchError(f"{where}: {why}")

    if not isinstance(raw, dict):
        raise bad("not a JSON object")
    version = raw.get("bench_version")
    if isinstance(version, bool) or version not in (BENCH_VERSION, WIDTH_VERSION):
        raise bad(f"bench_version {version!r}, expected {BENCH_VERSION} or {WIDTH_VERSION}")
    if version == WIDTH_VERSION and raw.get("measures") not in MEASURES:
        raise bad(f"measures is one of {list(MEASURES)}, not {raw.get('measures')!r}")
    width = measures(raw) == "width"
    known = KEYS if version == BENCH_VERSION else KEYS | {"measures"}
    if width:
        known = (known - DISTANCE_ONLY) | WIDTH_ONLY
    missing = sorted(known - set(raw))
    if missing:
        raise bad(f"no {', '.join(missing)}")
    if set(raw) - known:
        raise bad(f"unknown keys {sorted(set(raw) - known)} (known: {sorted(known)})")
    for k in ("id", "robot"):
        _part(raw[k], k)
    if raw["kind"] not in RULES:
        raise bad(f"kind {raw['kind']!r} is not built (built: {sorted(RULES)})")
    if not isinstance(raw["sensor"], str) or not raw["sensor"]:
        raise bad("sensor is a sensor page's id")
    for k in ("needs_motion", "needs_render"):
        if not isinstance(raw[k], bool):
            raise bad(f"{k} is not true or false")
    if raw["rate_hz_min"] is not None and not (_num(raw["rate_hz_min"]) and raw["rate_hz_min"] > 0):
        raise bad("rate_hz_min is null or a number above 0")
    scene = raw["scene"]
    if not isinstance(scene, dict) or set(scene) != {"id", "bounds", "boxes"}:
        raise bad("scene is {id, bounds, boxes}")
    _part(scene["id"], "scene id")
    b = scene["bounds"]
    if not (isinstance(b, list) and len(b) == 4 and all(_num(v) for v in b) and b[0] < b[1] and b[2] < b[3]):
        raise bad(f"scene.bounds are [x0, x1, y0, y1] with x0 < x1 and y0 < y1, not {b}")
    boxes = scene["boxes"]
    if not (isinstance(boxes, list) and boxes and all(isinstance(x, dict) and isinstance(x.get("name"), str) and all(_num(x.get(k)) for k in BOX) and _num(x.get("yaw", 0.0)) for x in boxes)):
        raise bad("scene.boxes is a list of boxes {name, cx, cy, z0, z1, hx, hy, yaw}")
    names = [x["name"] for x in boxes]
    if len(set(names)) != len(names):
        raise bad("scene.boxes name a box twice")
    if raw["target"] not in names:
        raise bad(f"target {raw['target']!r} is not a box of the scene ({names})")
    if next(x for x in boxes if x["name"] == raw["target"]).get("yaw", 0.0) != 0.0:
        raise bad("the target is turned: the distance is along the heading to a wall square to it")
    steps = raw["steps"]
    if not (isinstance(steps, list) and steps):
        raise bad("steps is a list of at least one step")
    if width:
        _check_width(raw, bad)
    for s in steps if not width else ():
        if not (isinstance(s, dict) and set(s) == {"distance_m", "n_readings"} and _num(s["distance_m"]) and s["distance_m"] > 0
                and isinstance(s["n_readings"], int) and not isinstance(s["n_readings"], bool) and s["n_readings"] >= 1):
            raise bad(f"a step is {{distance_m above 0, n_readings of at least 1}}, not {s!r}")
    truth = raw["truth"]
    if not (isinstance(truth, dict) and set(truth) == {"source", "error_mm"} and truth["source"] in TRUTH_SOURCES and _num(truth["error_mm"]) and truth["error_mm"] >= 0):
        raise bad(f"truth is {{source: one of {list(TRUTH_SOURCES)}, error_mm: 0 or more}}")
    if width:
        return raw
    rules = raw["rules"]
    if not (isinstance(rules, dict) and rules and set(rules) <= RULES[raw["kind"]]):
        raise bad(f"rules are the kind's gap rules, {sorted(RULES[raw['kind']])}, at least one (got {rules!r})")
    for name, limit in rules.items():
        if not (_num(limit) and limit > 0):
            raise bad(f"rules.{name} is a number above 0")
        if limit < truth["error_mm"]:
            raise bad(f"rules.{name} {limit:g} is tighter than the error of the truth, {truth['error_mm']:g} mm ({truth['source']}): a rule cannot be judged finer than its truth")
    score = raw["score"]
    if not (isinstance(score, dict) and set(score) == {"penalty_mm"} and _num(score["penalty_mm"]) and score["penalty_mm"] >= 0):
        raise bad("score is {penalty_mm: 0 or more}")
    return raw


def measures(raw: dict) -> str:
    """What the bench measures: "distance", or "width"."""
    return raw.get("measures", "distance")


def _check_width(raw: dict, bad) -> None:
    """The parts only a width bench has: the wall behind the target, what the target is, and steps with a sideways offset at two distances or more."""
    boxes = {x["name"]: x for x in raw["scene"]["boxes"]}
    target, wall = boxes[raw["target"]], boxes.get(raw["background"]) if isinstance(raw["background"], str) else None
    if wall is None or wall is target:
        raise bad(f"background {raw['background']!r} is not another box of the scene ({sorted(boxes)})")
    if wall.get("yaw", 0.0) != 0.0:
        raise bad("the background is turned: it stands square to the sensor's axis")
    if wall["cx"] - wall["hx"] < target["cx"] + target["hx"]:
        raise bad("the background is not behind the target")
    what = raw["target_is"]
    if not (isinstance(what, dict) and set(what) == {"width_m", "material"} and _num(what["width_m"]) and (what["material"] is None or (isinstance(what["material"], str) and what["material"]))):
        raise bad("target_is is {width_m, material: its name, or null in the simulator}")
    if abs(what["width_m"] - 2 * target["hy"]) > 1e-6:
        raise bad(f"target_is.width_m {what['width_m']:g} is not the target box's width, {2 * target['hy']:g} m")
    b, seen = raw["scene"]["bounds"], set()
    for s in raw["steps"]:
        if not (isinstance(s, dict) and set(s) == {"distance_m", "offset_m", "n_readings"} and _num(s["distance_m"]) and s["distance_m"] > 0 and _num(s["offset_m"])
                and isinstance(s["n_readings"], int) and not isinstance(s["n_readings"], bool) and s["n_readings"] >= 1):
            raise bad(f"a width step is {{distance_m above 0, offset_m (positive: the target is to the left), n_readings of at least 1}}, not {s!r}")
        at = (s["distance_m"], s["offset_m"])
        if at in seen:
            raise bad(f"the step at {at[0]:g} m, offset {at[1]:g} m is there twice")
        seen.add(at)
        x, y, _ = place_pose(raw, s["distance_m"], (0.0, 0.0), s["offset_m"])
        if not (b[0] < x < b[1] and b[2] < y < b[3]):
            raise bad(f"the step at {at[0]:g} m, offset {at[1]:g} m puts the sensor outside the scene's bounds")
        near, far = seen_from(target, (x, y, 0.0), (0.0, 0.0))["range_m"], seen_from(wall, (x, y, 0.0), (0.0, 0.0))["range_m"]
        if far - near < APART_M:
            raise bad(f"the step at {at[0]:g} m, offset {at[1]:g} m: the target is {near:.2f} m away and the background {far:.2f} m, under {APART_M:g} m apart: a reading could be either")
    if len({s["distance_m"] for s in raw["steps"]}) < 2:
        raise bad("a width bench has two distances or more: one cannot tell an angle from a fixed width")


def load(path) -> dict:
    """The bench file at `path`, checked; its `id` is its file's name."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text())
    except FileNotFoundError:
        raise BenchError(f"no bench file {path}") from None
    except (OSError, ValueError) as exc:
        raise BenchError(f"{path.name} cannot be read: {exc}") from None
    check(raw, path.name)
    if raw["id"] != path.stem:
        raise BenchError(f"{path.name}: its id {raw['id']!r} is not its file's name")
    return raw


def sha256_of(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def scene_checksum(content: dict) -> str:
    """`sha256:<hex>` of the scene's content (runfile.scenefile.checksum): the same content is the same scene wherever it is sent from."""
    return scenefile.checksum(content)


def _target(raw: dict) -> dict:
    return next(x for x in raw["scene"]["boxes"] if x["name"] == raw["target"])


def wall_x(raw: dict) -> float:
    """The target's face the robot looks at: its centre less its half thickness."""
    t = _target(raw)
    return t["cx"] - t["hx"]


def mount_of(profile_data: dict, kind: str) -> tuple:
    """`(x_m, y_m)` of the profile's first sensor of `kind` in the body's frame (an entry with no `kind` is of the kind its id names): the only source of the mount (AGENTS.md rule 1)."""
    for sid, s in (profile_data.get("sensors") or {}).items():
        if isinstance(s, dict) and s.get("kind", sid) == kind:
            m = s.get("mount")
            if not (isinstance(m, dict) and _num(m.get("x_m")) and _num(m.get("y_m", 0.0))):
                raise BenchError(f"the profile's {kind} sensor {sid!r} has no mount {{x_m, y_m}}: the bench places the robot by it")
            return float(m["x_m"]), float(m.get("y_m", 0.0))
    raise BenchError(f"the profile has no sensor of kind {kind!r}")


def place_pose(raw: dict, distance_m: float, mount: tuple, offset_m: float = 0.0) -> tuple:
    """`(x, y, yaw)` of the robot that puts its sensor `distance_m` from the target's face, facing it (yaw 0), with the target's centre `offset_m` to the left of the sensor's axis."""
    return (wall_x(raw) - distance_m - mount[0], _target(raw)["cy"] - offset_m - mount[1], 0.0)


def seen_from(box: dict, pose, mount: tuple) -> dict:
    """An unturned box from the sensor at `mount` on a robot at `pose`: `range_m` to its nearest point, and the bearings of its two sides from the sensor's axis in degrees, `right_deg` and `left_deg`
    (left is positive)."""
    x, y, yaw = pose
    c, s = math.cos(yaw), math.sin(yaw)
    sx, sy = x + mount[0] * c - mount[1] * s, y + mount[0] * s + mount[1] * c
    dx, dy = max(abs(sx - box["cx"]) - box["hx"], 0.0), max(abs(sy - box["cy"]) - box["hy"], 0.0)
    bearings = []
    for ex in (-box["hx"], box["hx"]):
        for ey in (-box["hy"], box["hy"]):
            wx, wy = box["cx"] + ex - sx, box["cy"] + ey - sy
            bearings.append(math.degrees(math.atan2(wy * c - wx * s, wx * c + wy * s)))
    return {"range_m": math.hypot(dx, dy), "right_deg": min(bearings), "left_deg": max(bearings)}


def check_cone(raw: dict, half_cone_deg: float) -> None:
    """BenchError unless the background fills the sensor's cone at every step: past its end nothing would answer, and that is not the target being lost."""
    wall = next(x for x in raw["scene"]["boxes"] if x["name"] == raw["background"])
    for i, s in enumerate(raw["steps"]):
        v = seen_from(wall, place_pose(raw, s["distance_m"], (0.0, 0.0), s["offset_m"]), (0.0, 0.0))
        if v["right_deg"] > -half_cone_deg or v["left_deg"] < half_cone_deg:
            raise BenchError(f"step {i} ({s['distance_m']:g} m, offset {s['offset_m']:g} m): the background spans {v['right_deg']:.1f} to {v['left_deg']:.1f} degrees, not the whole cone of {half_cone_deg:g} a side")


def truth_range_m(raw: dict, pose, mount: tuple) -> float | None:
    """The beam's length from the sensor, at `mount` on a robot at `pose`, along the robot's heading to the wall's face; None where it misses the wall (facing away, or past its ends)."""
    x, y, yaw = pose
    c, s = math.cos(yaw), math.sin(yaw)
    sx, sy = x + mount[0] * c - mount[1] * s, y + mount[0] * s + mount[1] * c
    if c <= 1e-9:
        return None
    t = (wall_x(raw) - sx) / c
    target = _target(raw)
    if t <= 0 or abs(sy + t * s - target["cy"]) > target["hy"]:
        return None
    return t


def scene_content(raw: dict, start) -> dict:
    """The bench's scene as the host service takes it by content (`up`'s `scene`): its boxes, the robot's start for every robot, and no rooms or hazards. No file of `scenes/` stands behind it."""
    s = raw["scene"]
    return {"id": s["id"], "name": s["id"], "kind": "bench", "frame": "world", "bounds": s["bounds"], "boxes": s["boxes"], "rooms": [], "hazards": [], "starts": {"default": [float(v) for v in start]}}


def measure_step(raw: dict, index: int, step: dict, pose, mount: tuple, readings, t_s: float) -> dict:
    """One step's result from `readings` (metres, None for no return) taken with the robot at `pose` (the simulator's, not the placement's): the truth, the readings, the mean absolute error in mm
    over those with a return, the signed bias, and whether the mean error is within the rule."""
    if len(readings) != step["n_readings"]:
        raise BenchError(f"step {index} ({step['distance_m']:g} m) asks for {step['n_readings']} readings, got {len(readings)}")
    truth = truth_range_m(raw, pose, mount)
    if truth is None:
        raise BenchError(f"step {index}: the sensor at {tuple(round(v, 4) for v in pose)} does not face the wall: no truth")
    got = [r for r in readings if r is not None]
    errors = [(r - truth) * 1000.0 for r in got]
    error = round(sum(abs(e) for e in errors) / len(errors), 3) if errors else None
    return {"step": index, "distance_m": step["distance_m"], "pose": [round(float(v), 5) for v in pose], "truth_m": round(truth, 5), "readings_m": list(readings), "lost": len(readings) - len(got),
            "mean_m": round(sum(got) / len(got), 5) if got else None, "error_mm": error, "bias_mm": round(sum(errors) / len(errors), 3) if errors else None,
            "within_rule": error is not None and error <= raw["rules"]["range_error_mm"], "t_s": t_s}


def measure_width_step(raw: dict, index: int, step: dict, pose, mount: tuple, readings, t_s: float) -> dict:
    """One sideways step's result: the bearings of the target's edges at the true pose, and which of the two true ranges each reading is nearer to. `near_edge_deg` is the edge nearest the axis, measured
    towards the target's own side, so it is negative where the target covers the axis; both edges are over the whole box, so off the axis the near edge is its back corner."""
    if len(readings) != step["n_readings"]:
        raise BenchError(f"step {index} ({step['distance_m']:g} m, offset {step['offset_m']:g} m) asks for {step['n_readings']} readings, got {len(readings)}")
    boxes = {x["name"]: x for x in raw["scene"]["boxes"]}
    target, wall = seen_from(boxes[raw["target"]], pose, mount), seen_from(boxes[raw["background"]], pose, mount)
    near, far = (target["right_deg"], target["left_deg"]) if step["offset_m"] >= 0 else (-target["left_deg"], -target["right_deg"])
    of = ["nothing" if r is None else "target" if abs(r - target["range_m"]) < abs(r - wall["range_m"]) else "background" for r in readings]
    return {"step": index, "distance_m": step["distance_m"], "offset_m": step["offset_m"], "pose": [round(float(v), 5) for v in pose], "near_edge_deg": round(near, 2) + 0.0, "far_edge_deg": round(far, 2) + 0.0,
            "target_m": round(target["range_m"], 5), "background_m": round(wall["range_m"], 5), "readings_m": list(readings), "on_target": of.count("target"),
            "seen": of[0] if len(set(of)) == 1 else "mixed", "t_s": t_s}


def summarise_width(raw: dict, results: list) -> list:
    """Per distance and side, where the target is lost. A step reads the target when any of its readings does. `last_seen_deg` is the near edge at the outermost step that reads it, `first_lost_deg` at
    the next step out (null: the sweep ended with the target still read), and `gaps` the near edges of the steps inside `last_seen_deg` that do not read it. A step with no offset belongs to both sides."""
    if not results:
        raise BenchError("no steps measured: no width")
    out = []
    for d in sorted({r["distance_m"] for r in results}):
        for side, sign in (("left", 1), ("right", -1)):
            row = sorted((r for r in results if r["distance_m"] == d and r["offset_m"] * sign >= 0), key=lambda r: abs(r["offset_m"]))
            if not any(r["offset_m"] for r in row):
                continue
            read = [i for i, r in enumerate(row) if r["on_target"]]
            last = read[-1] if read else -1
            out.append({"distance_m": d, "side": side, "last_seen_deg": row[last]["near_edge_deg"] if read else None, "first_lost_deg": row[last + 1]["near_edge_deg"] if last + 1 < len(row) else None,
                        "gaps": [r["near_edge_deg"] for r in row[:max(last, 0)] if not r["on_target"]]})
    return out


def summarise(raw: dict, results: list) -> dict:
    """The score and what it is made of."""
    if not results:
        raise BenchError("no steps measured: no score")
    errors = [r["error_mm"] for r in results if r["error_mm"] is not None]
    out = sum(1 for r in results if not r["within_rule"])
    mean = sum(errors) / len(errors) if errors else None
    penalty = raw["score"]["penalty_mm"]
    return {"value": round((mean or 0.0) + penalty * out, 6), "unit": "mm", "lower_is_better": True, "mean_error_mm": None if mean is None else round(mean, 6), "penalty_mm": penalty,
            "steps": len(results), "steps_out": out, "steps_lost": len(results) - len(errors), "within_rules": out == 0}


def provenance_of(raw: dict, profile_data: dict, roots, units) -> dict | None:
    """The run's `provenance` block: the sensor page the bench names, and the unit on the robot's port for it. The robot's profile may name no page for its sensor (the EV3's does not yet), so the bench's
    page is laid over the profile's first sensor of the bench's kind: its port is where the unit is looked for."""
    sensors = profile_data.get("sensors") or {}
    sid = next((i for i, s in sensors.items() if isinstance(s, dict) and s.get("kind", i) == raw["kind"]), raw["kind"])
    entry = dict(sensors.get(sid) or {"kind": raw["kind"]})
    return provenance.block(raw["robot"], {sid: {**entry, "sensor": raw["sensor"]}}, roots, units)


def robot_entry(raw: dict, profile_data: dict) -> dict:
    """The run header's `robot`: the bench's robot, its radius and height from its profile's footprint."""
    f = profile_data.get("footprint") or {}
    if not (_num(f.get("radius_m")) and _num(f.get("height_m"))):
        raise BenchError(f"the profile of {raw['robot']} has no footprint radius_m and height_m: the run header needs them")
    return {"name": raw["robot"], "radius": f["radius_m"], "height": f["height_m"]}


def versions() -> dict:
    """What produced the session, for its input identities: this program's version and the checkout's commit and whether its tree is dirty."""
    from importlib import metadata
    from runfile import build
    try:
        v = metadata.version("outpost-runner")
    except metadata.PackageNotFoundError:
        v = "unknown"
    repo = Path(__file__).resolve().parents[4]
    return {"outpost_runner": v, "commit": build.commit(repo, 12), "dirty": build.dirty(repo)}


def _text(raw: dict, r: dict) -> str:
    n = raw["steps"][r["step"]]["n_readings"]
    if measures(raw) == "width":
        return f"{r['distance_m']:g} m, {abs(r['offset_m']):g} m to the {'left' if r['offset_m'] >= 0 else 'right'}: near edge at {r['near_edge_deg']:.1f} degrees, {r['on_target']} of {n} readings on the target"
    rule = raw["rules"]["range_error_mm"]
    if r["error_mm"] is None:
        return f"{r['distance_m']:g} m: no return in {n} readings, outside the rule of {rule:g} mm"
    return f"{r['distance_m']:g} m: mean error {r['error_mm']:.1f} mm over {n - r['lost']} of {n} readings, {'within' if r['within_rule'] else 'outside'} the rule of {rule:g} mm"


def write_run(data, raw: dict, *, run: str, results: list, inputs: dict, robot: dict, started_at_ns: int, provenance: dict | None = None, mode: str = "sim", role: str = "baseline", notes: list | None = None) -> Path:
    """The session as a finished run under `data`: the key is `<robot>/<scene id>/<run>`; returns the run's `run.mcap`. Nothing is written when the session is refused. A run that is there is never
    rewritten (mcapio.WriterBusy)."""
    if robot.get("name") != raw["robot"]:
        raise BenchError(f"the run's robot {robot.get('name')!r} is not the bench's, {raw['robot']!r}: a bench run's robot is its key's first part")
    _part(run, "run")
    if role not in ROLES or mode not in MODES:
        raise BenchError(f"role {role!r} or mode {mode!r} unknown (roles {list(ROLES)}, modes {list(MODES)})")
    if [r.get("step") for r in results] != list(range(len(raw["steps"]))):
        raise BenchError(f"the results are not the file's {len(raw['steps'])} steps in order")
    key = keys.make_key(raw["robot"], raw["scene"]["id"], run)
    if measures(raw) == "width":
        made = {"measures": "width", "target_is": raw["target_is"], "steps": results, "width": summarise_width(raw, results)}
        ended = {}
    else:
        score = summarise(raw, results)
        made = {**({"measures": "distance"} if "measures" in raw else {}), "rules": raw["rules"], "steps": results, "score": score}
        ended = {"score": score["value"]}
    session = {"role": role, "bench": raw["id"], "kind": raw["kind"], "note": "", "units": [{"label": f"{raw['sensor']}-sim", "sensor": raw["sensor"]}], "preset": None, "mode": mode,
               "inputs": inputs, "truth": raw["truth"], **made, **({"notes": notes} if notes else {})}
    version = (inputs.get("versions") or {}).get("outpost_runner") or "unknown"
    rec = mcapio.new_run(key, robot, raw["scene"]["id"], "bench", started_at_ns, writer={"program": PROGRAM, "version": version}, session=session, provenance=provenance)
    run_dir = keys.run_dir(data, key)
    recorder = mcapio.Recorder(run_dir, rec)
    try:
        for r in results:
            recorder.add(r["t_s"], "event", {"kind": EVENT, "text": _text(raw, r), "raw": r})
        recorder.add(max(r["t_s"] for r in results), "end", {"verdict": "ended", **ended, "bench": raw["id"]})
        path = recorder.close()
        report = {"bench": raw["id"], "kind": raw["kind"], "sensor": raw["sensor"], "robot": raw["robot"], "mode": mode, "inputs": inputs, "truth": raw["truth"],
                  **made, **({"notes": notes} if notes else {})}
        tmp = run_dir / "report.json.tmp"
        tmp.write_text(json.dumps(report, indent=1) + "\n")
        tmp.replace(run_dir / "report.json")
    except BaseException:
        shutil.rmtree(run_dir, True)         # this call made the folder (a run that was there refused above, before the recorder): half a run is none
        raise
    return path
