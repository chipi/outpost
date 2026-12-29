"""Is this record what its kind says? (ADR-0008) One function per kind; each returns an error text or None.
A bad record is skipped and counted by the run, never applied half way."""

import math

from runfile import keys, sensors, signals


class BrokenRun(Exception):
    """A run that cannot be read at all (ADR-0008): not MCAP, no valid run record, a key that is not its folder's."""


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _nums(v, n: int | None = None) -> bool:
    return isinstance(v, (list, tuple)) and (n is None or len(v) == n) and all(_num(x) for x in v)


def _run(p):
    if p.get("format") != 2:
        return f"format {p.get('format')!r}, expected 2"
    try:
        keys.split_key(p.get("key"))
    except ValueError as e:
        return str(e)
    for k in ("uuid", "scene", "kind", "started_at_source"):
        if not isinstance(p.get(k), str) or not p[k]:
            return f"{k} missing or not text"
    if not isinstance(p.get("robot"), dict) or not isinstance(p["robot"].get("name"), str):
        return "robot missing or without a name"
    if not isinstance(p.get("started_at_ns"), int) or isinstance(p["started_at_ns"], bool) or not 0 < p["started_at_ns"] < 2**63:
        return "started_at_ns missing, or not an integer from 1 to 2**63 - 1"
    if not isinstance(p.get("writer"), dict):
        return "writer missing"
    if p.get("signals") is not None:
        err = signals.check_decl(p["signals"])
        if err:
            return err
    if p.get("official") is not None and not isinstance(p["official"], bool):
        return "official is not true or false"
    if p.get("no_pose") is not None and not isinstance(p["no_pose"], str):
        return "no_pose is not text"
    if p.get("odometry") is not None and not isinstance(p["odometry"], dict):
        return "odometry is not an object"
    g = p.get("goal_run")
    if g is not None and not (isinstance(g, dict) and isinstance(g.get("id"), int) and not isinstance(g["id"], bool)
                              and isinstance(g.get("name"), str)):
        return "goal_run is not an object with an integer id and a name"
    if p.get("parts") is not None:
        err = _parts(p["parts"])
        if err:
            return err
    if p.get("session") is not None:
        if p["kind"] != "bench":
            return f"session is for kind bench only, not {p['kind']!r}"
        if not isinstance(p["session"], dict):
            return "session is not an object"
        if p["session"].get("role") is not None and not isinstance(p["session"]["role"], str):
            return "session.role is not text"
        units = p["session"].get("units")
        if units is not None and not (isinstance(units, list) and all(isinstance(u, dict) for u in units)):
            return "session.units is not a list of objects"
        if p["session"].get("device") is not None and not isinstance(p["session"]["device"], dict):
            return "session.device is not an object"
    if p.get("provenance") is not None:
        err = provenance_error(p["provenance"])
        if err:
            return err
    if p["kind"] == "bench" and p["robot"]["name"] != p["key"].split("/")[0]:       # a bench run's robot is its key's first part (RFC-0042's amendment, A1)
        return f"a bench run's robot name {p['robot']['name']!r} is not its key's first part {p['key'].split('/')[0]!r}"
    return None


def provenance_error(p):
    """The run record's `provenance` (RFC-0043 section 3.4): the pages and units behind the run, each an entry or an `error` entry, and an `error` of its own."""
    def text(v):
        return isinstance(v, str) and bool(v)

    if not isinstance(p, dict):
        return "provenance is not an object"
    if set(p) - {"sensors", "units", "error"}:
        return f"provenance has keys it may not: {sorted(set(p) - {'sensors', 'units', 'error'})}"
    if "error" in p and not text(p["error"]):
        return "provenance.error is not text"
    for key, need in (("sensors", ("id", "blob")), ("units", ("label", "sha256"))):
        rows = p.get(key, [])
        if not (isinstance(rows, list) and all(isinstance(r, dict) for r in rows)):
            return f"provenance.{key} is not a list of objects"
        for r in rows:
            if "error" in r:
                if not text(r["error"]):
                    return f"provenance.{key}: an error is not text"
            elif not all(text(r.get(k)) for k in need) or (key == "sensors" and "revision" not in r):
                return f"provenance.{key}: an entry has neither an error nor {', '.join(need)}" + (" and revision" if key == "sensors" else "")
    return None


def _parts(parts):
    """The run record's `parts` (ADR-0042 decision 9): the source programs a run merged, each with its program and version."""
    if not isinstance(parts, list):
        return "parts is not a list"
    for part in parts:
        if not isinstance(part, dict):
            return "a part is not an object"
        for k in ("program", "version"):
            if not isinstance(part.get(k), str) or not part[k]:
                return f"a part has no {k}"
        for k in ("host", "link", "calibration_sha256", "settings_sha256"):
            if part.get(k) is not None and not isinstance(part[k], str):
                return f"a part's {k} is not text"
        if part.get("device") is not None and not isinstance(part["device"], dict):
            return "a part's device is not an object"
        if part.get("rate_hz") is not None and not _num(part["rate_hz"]):
            return "a part's rate_hz is not a finite number"
    return None


def _epoch(p):
    return None if _nums(p.get("map_to_world"), 3) else "map_to_world is not three finite numbers"


def _tick(p):
    if not _nums(p.get("belief"), 3):
        return "belief is not three finite numbers"
    if p.get("truth") is not None and not _nums(p["truth"], 3):
        return "truth is not null or three finite numbers"
    if p.get("cmd") is not None and not _nums(p["cmd"], 2):
        return "cmd is not null or two finite numbers"
    if p.get("tilt") is not None and not _nums(p["tilt"]):
        return "tilt is not null or finite numbers"
    d = p.get("depth")
    if d is not None and not (isinstance(d, list) and all(isinstance(x, (list, tuple)) and len(x) == 4 and _nums(x[:3])
                                                          and isinstance(x[3], str) and len(x[3]) == 1 for x in d)):
        return "depth is not null or points [x, y, z, kind]"
    return None


def _signals(p):
    v = p.get("values")
    if not isinstance(v, dict) or not v:
        return "values is not a non-empty object"
    for name, x in v.items():
        if not isinstance(name, str):
            return "a signal name is not text"
        if not isinstance(x, str) and not _num(x):
            return f"signal {name!r} is neither text nor a finite number"
    return None


def _plan(p):
    path = p.get("path")
    return None if isinstance(path, list) and all(_nums(x, 2) for x in path) else "path is not a list of [x, y]"


def _world(p):
    g = p.get("grid")
    if not isinstance(g, dict):
        return "grid missing"
    if not (_num(g.get("res")) and g["res"] > 0 and _nums(g.get("origin"), 2)):
        return "grid res or origin invalid"
    w, h = g.get("w"), g.get("h")
    if not (isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0):
        return "grid size invalid"
    if not isinstance(g.get("cells"), str) or len(g["cells"]) != w * h:
        return f"grid cells: {len(g.get('cells') or '')} for {w} x {h}"
    for k in ("obstacles", "drops"):
        if not isinstance(p.get(k), list) or not all(_nums(x) for x in p[k]):
            return f"{k} is not a list of coordinates"
    return None


def _event(p):
    if not (isinstance(p.get("kind"), str) and isinstance(p.get("text"), str)):
        return "kind or text missing"
    d = p.get("decision")
    if d is not None and not (isinstance(d, dict) and isinstance(d.get("rule"), str) and isinstance(d.get("reason"), str)
                              and isinstance(d.get("values"), dict)):
        return "decision is not {rule, reason, values}"
    return None


def _depth_frame(p):
    rows, cols = p.get("rows"), p.get("cols")
    if not (isinstance(rows, int) and isinstance(cols, int) and not isinstance(rows, bool) and 0 < rows <= 64 and 0 < cols <= 64):
        return "rows or cols invalid"
    n = rows * cols
    d, s = p.get("distance_mm"), p.get("status")
    if not (isinstance(d, list) and len(d) == n and all(isinstance(x, int) and not isinstance(x, bool) for x in d)):
        return f"distance_mm is not {n} whole numbers"
    if not (isinstance(s, list) and len(s) == n and all(isinstance(x, int) and 0 <= x < 256 for x in s)):
        return f"status is not {n} bytes"
    if not isinstance(p.get("frame_t_ns"), int):
        return "frame_t_ns missing"
    for k in ("state_t_ns", "pair_dt_ms"):
        if p.get(k) is not None and not _num(p[k]):
            return f"{k} is not a finite number"
    cap = p.get("capture")
    if cap is not None:
        if not (isinstance(cap, dict) and isinstance(cap.get("ns"), int) and isinstance(cap.get("placed"), bool)):
            return "capture is not {ns, placed, ...}"
        for st in cap.get("states") or []:
            if not (isinstance(st, dict) and isinstance(st.get("t_ns"), int) and _nums(st.get("odom"), 3)):
                return "capture.states is not a list of {t_ns, odom: three numbers}"
    return None


def _range_frame(p):
    if p.get("range_m") is not None and not (_num(p["range_m"]) and p["range_m"] >= 0):
        return "range_m is not null or a finite number from 0"
    if not (isinstance(p.get("frame_t_ns"), int) and not isinstance(p["frame_t_ns"], bool)):
        return "frame_t_ns missing"
    if p.get("seq") is not None and not (isinstance(p["seq"], int) and not isinstance(p["seq"], bool)):
        return "seq is not a whole number"
    for k in ("state_t_ns", "pair_dt_ms"):
        if p.get(k) is not None and not _num(p[k]):
            return f"{k} is not a finite number"
    if p.get("pose") is not None and not _nums(p["pose"], 3):
        return "pose is not three finite numbers"
    cap = p.get("capture")
    if cap is not None:
        if not (isinstance(cap, dict) and isinstance(cap.get("ns"), int) and isinstance(cap.get("placed"), bool)):
            return "capture is not {ns, placed, ...}"
        for st in cap.get("states") or []:
            if not (isinstance(st, dict) and isinstance(st.get("t_ns"), int) and _nums(st.get("odom"), 3)):
                return "capture.states is not a list of {t_ns, odom: three numbers}"
    return None


ECHO_BY = ("memory", "reflex")
ECHO_OUTCOMES = ("stored", "already_known", "known_wall", "same_look", "too_far", "no_pose")


def _echo(p):
    if not (isinstance(p.get("seq"), int) and not isinstance(p["seq"], bool)):
        return "seq is not a whole number"
    if not (isinstance(p.get("sensor"), str) and p["sensor"]):
        return "sensor missing"
    if not (_num(p.get("range_m")) and p["range_m"] >= 0):
        return "range_m is not a finite number from 0"
    if p.get("by") not in ECHO_BY:
        return f"by is not one of {', '.join(ECHO_BY)}"
    out = p.get("outcome")
    if out not in ECHO_OUTCOMES:
        return f"outcome is not one of {', '.join(ECHO_OUTCOMES)}"
    for k, n in (("pose", 3), ("stored", 2), ("wall", 2)):
        if k not in p or (p[k] is not None and not _nums(p[k], n)):
            return f"{k} is not null or {n} finite numbers"
    if (p["pose"] is None) != (out == "no_pose"):
        return "pose is null for no_pose, and only for it"
    if (p["stored"] is not None) != (out in ("stored", "already_known")):
        return "stored is the point of a stored or already known echo, and of no other"
    if (p["wall"] is not None) != (out == "known_wall"):
        return "wall is the cell of a known wall, and of no other outcome"
    return None


def _object(o):
    if not isinstance(o, dict) or not (isinstance(o.get("id"), str) and isinstance(o.get("kind"), str)):
        return "an object has no id or kind"
    if not (_num(o.get("x")) and _num(o.get("y"))):
        return f"object {o['id']!r}: x or y is not a finite number"
    parts = o.get("parts")
    if not (isinstance(parts, list) and all(_nums(q, 7) for q in parts)):
        return f"object {o['id']!r}: parts are not [x, y, hx, hy, yaw, z0, z1]"
    return None


def _objects(p):
    objs, ch = p.get("objects"), p.get("changes")
    if not isinstance(objs, list):
        return "objects is not a list"
    for o in objs:
        err = _object(o)
        if err:
            return err
    if not (isinstance(ch, list) and all(isinstance(c, (list, tuple)) and len(c) == 2 and all(isinstance(x, str) for x in c) for c in ch)):
        return "changes is not a list of [change, id]"
    return None


def _sighting(p):
    if not _nums(p.get("pose"), 3):
        return "pose is not three finite numbers"
    if not (_num(p.get("hfov_deg")) and _num(p.get("range_m"))):
        return "hfov_deg or range_m is not a finite number"
    seen = p.get("seen")
    if not isinstance(seen, list):
        return "seen is not a list"
    for s in seen:
        if not (isinstance(s, dict) and isinstance(s.get("kind"), str) and _num(s.get("x")) and _num(s.get("y"))):
            return "a detection has no kind, or its x and y are not finite numbers"
        if any(s.get(k) is not None and not _num(s[k]) for k in ("radius", "z0", "z1", "range_m", "confidence")):
            return "a detection's radius, z0, z1, range_m or confidence is not a finite number"
    return None


def _segment(p):
    if not (isinstance(p.get("index"), int) and _num(p.get("t_start")) and _num(p.get("t_end"))):
        return "index, t_start or t_end invalid"
    if p.get("goal") is not None and not _nums(p["goal"]):
        return "goal is not finite numbers"
    return None


def _end(p):
    return None if isinstance(p.get("verdict"), str) else "verdict missing"


def _sensor(p):
    """A sensor's message as a record (runfile.sensors): its topic is a sensor channel's, `ns` its log time, `bytes` its size, and, in a copy's
    view, the schema it carries is the stream's and `data` is as long as `bytes` says."""
    sc = sensors.channel(p.get("topic"))
    if sc is None:
        return f"{p.get('topic')!r} is not a sensor channel"
    if not (isinstance(p.get("ns"), int) and not isinstance(p["ns"], bool) and p["ns"] >= 0):
        return "ns is not a non-negative integer"
    if not (isinstance(p.get("bytes"), int) and not isinstance(p["bytes"], bool) and p["bytes"] >= 0):
        return "bytes is not a non-negative integer"
    s = p.get("schema")
    if s is not None and (s.get("name") if isinstance(s, dict) else s) != sc.schema:
        return f"{p['topic']} carries {sc.schema}, not {s.get('name') if isinstance(s, dict) else s!r}"
    if p.get("data") is not None and (not isinstance(p["data"], (bytes, bytearray)) or len(p["data"]) != p["bytes"]):
        return "data is not as many bytes as bytes says"
    return None


CHECKS = {"run": _run, "epoch": _epoch, "tick": _tick, "signals": _signals, "plan": _plan, "world": _world, "event": _event,
          "depth_frame": _depth_frame, "range_frame": _range_frame, "echo": _echo, "objects": _objects, "sighting": _sighting, "segment": _segment, "end": _end,
          "sensor": _sensor, "alive": lambda p: None}


def check(t, kind: str, p, last_t: float) -> str | None:
    """None when the record is good, else why not. `last_t` is the latest time applied so far."""
    fn = CHECKS.get(kind)
    if fn is None:
        return f"unknown kind {kind!r}"
    if not isinstance(p, dict):
        return "payload is not an object"
    if not _num(t):
        return f"time {t!r} is not a finite number"
    if t < last_t - 1e-9:
        return f"time goes back: {t} after {last_t}"
    try:
        return fn(p)
    except Exception as e:   # a record can be any shape: whatever it breaks, it is only bad
        return f"{type(e).__name__}: {e}"
