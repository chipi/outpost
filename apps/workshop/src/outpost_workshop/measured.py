"""What a unit measured, kept apart from what its maker says (the operator's answer 7 of 2026-12-23): the facts a person or the page's own numbers found, in the Workshop's state folder, never
in a sensor page. `state/measured/<sensor id>.json` is `{measured_version, sensor, facts: [...]}`, newest last; each fact says its unit (the label and the device's serial and firmware), its date, the
conditions and how it was found (`stream`, `ruler` or `bench`). A page's own facts are never read or written here. Also the camera ruler's arithmetic (a pinhole camera, the camera-image
lesson's `scene = 2 * d * tan(hfov / 2)` turned round) and the plan of the LiDAR bench. Standard library only.
"""
import json
import math
from datetime import datetime, timezone

VERSION = 1
FACTS_MAX = 1000   # a model's file takes no more than this many facts: a file that grows without end is a file nobody reads
FACT_FIELDS = ("key", "value", "unit", "unit_label", "date")

# what is worth measuring on a model whose page states nothing of it: `how` is where a value comes from (`stream`: the reader's own numbers, kept from the page; `ruler`: the camera ruler; `bench`: a
# session of the LiDAR bench, which is not built, so nothing fills these two yet); `says` is what to tell where the page states nothing. A model not here has nothing to measure.
WANTED = {
    "iphone15pro": [
        {"key": "lidar_range_m", "title": "LiDAR range", "unit": "m", "how": "bench", "maker": None, "says": "the page states no range for the LiDAR; the only distance Apple gives is for another device"},
        {"key": "lidar_error_mm", "title": "LiDAR error against a tape", "unit": "mm", "how": "bench", "maker": None, "says": "the page states no accuracy for the LiDAR"},
        {"key": "lidar_depth_size_px", "title": "Depth image size", "unit": "px", "how": "stream", "maker": None, "says": "the page states no resolution for the LiDAR; the stream states its own"},
        {"key": "lidar_depth_rate_hz", "title": "Depth stream rate", "unit": "Hz", "how": "stream", "maker": None, "says": "the page states no rate for the LiDAR"},
        {"key": "lidar_depth_valid_pct", "title": "Valid depth pixels", "unit": "%", "how": "stream", "maker": None, "says": "the page states none; this depends on the scene in view"},
        {"key": "main_camera_hfov_deg", "title": "Main camera horizontal field of view", "unit": "deg", "how": "ruler", "maker": None, "says": "the page states a field of view for the ultra wide camera only"},
        {"key": "main_camera_pixel_angle_mrad", "title": "Main camera angle of one pixel", "unit": "mrad", "how": "ruler", "maker": None, "says": "the page states none"},
    ],
}
# a number the reader counts is the reader's: the rate of the frames it received and the share of valid pixels in them, not what the sensor does on its own
BASIS = {"lidar_depth_rate_hz": ("as delivered by the reader", "the rate of the frames the reader received, counted at the reader: not the sensor's own rate, which the reader cannot see"),
         "lidar_depth_valid_pct": ("as delivered by the reader", "the share of valid pixels in the frames the reader received, in the scene in view: not the sensor's own figure")}
BENCH_DISTANCES_M = [0.5, 1, 2, 3, 4]
BENCH_TARGETS = [("matte", "Matte, light target"), ("dark", "Matte, dark target")]
BENCH_LIGHTS = [("indoors", "Indoors"), ("daylight", "Daylight")]
OBJECTS_MM = [100, 50, 25]


def wanted(sid) -> list:
    return WANTED.get(sid, [])


def label_of(key: str) -> str:
    """How a kept fact is labelled: a stream's declared size is what the device reports of itself (`device`); every other kept fact was taken here (`measured`)."""
    return "device" if key.endswith("_size_px") else "measured"


def path(state, sid):
    return state / "measured" / f"{sid}.json"


def load(state, sid) -> list:
    """Every entry of a model's file as it is, oldest first, bad ones too (a keep writes them back as they were); none when there is no state folder or no file. A file that is not this reader's is
    refused, never skipped."""
    if state is None or not path(state, sid).is_file():
        return []
    doc = json.loads(path(state, sid).read_text())
    if not isinstance(doc, dict) or doc.get("measured_version") != VERSION or doc.get("sensor") != sid or not isinstance(doc.get("facts"), list):
        raise ValueError(f"{path(state, sid)} is not a measured-facts file of version {VERSION} for {sid!r}")
    return doc["facts"]


def problem(fact) -> str | None:
    """Why an entry of the file is not a fact (an object with a key, a value, a unit, the unit's label and a date), or None."""
    if not isinstance(fact, dict):
        return "not an object"
    missing = [k for k in FACT_FIELDS if k not in fact]
    if missing:
        return f"it has no {', '.join(missing)}"
    if not all(isinstance(fact[k], str) for k in ("key", "unit", "unit_label", "date")):
        return "its key, unit, unit_label and date are not all text"
    return None


def read(state, sid) -> list:
    """The facts kept for a model that are facts, oldest first (`skipped` says which entries are not)."""
    return [f for f in load(state, sid) if problem(f) is None]


def skipped(state, sid) -> list:
    return [{"index": i, "why": why} for i, f in enumerate(load(state, sid)) if (why := problem(f))]


def listing(state, sid, page, unit=None) -> dict:
    """`{sensor, wanted, facts, skipped}`: each wanted fact with the newest measured one (of `unit` when given) or `not measured`; every fact kept, newest last; and the entries of the file that were
    skipped because they are not facts, each with the reason."""
    facts = [f for f in read(state, sid) if unit is None or f["unit_label"] == unit]
    out = []
    for w in wanted(sid):
        mine = [f for f in facts if f["key"] == w["key"]]
        out.append({**w, **_basis(w["key"]), "maker_says": w["says"], "measured": mine[-1] if mine else None, "label": label_of(w["key"]) if mine else "not measured", "count": len(mine)})
    for w in out:
        w.pop("says")
    return {"sensor": sid, "wanted": out, "facts": [{**f, "label": label_of(f["key"]), **_basis(f["key"])} for f in facts], "skipped": skipped(state, sid)}


def _basis(key) -> dict:
    b = BASIS.get(key)
    return {"basis": b[0], "basis_why": b[1]} if b else {}


def _num(v, name, lo, hi, whole=False, open_lo=False):
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and (lo < v if open_lo else lo <= v) and v <= hi and (not whole or float(v).is_integer())
    if not ok:
        raise ValueError(f"{name} is {'a whole ' if whole else 'a '}number {'above' if open_lo else 'from'} {lo}, at most {hi}, not {v!r}")
    return v


def ruler(q) -> dict:
    """The camera ruler's numbers from `ruler_mm` (the ruler's width at the target), `distance_mm` (the tape's), the two points `x1 y1 x2 y2` the person marked on the image in its own pixels and the image's
    `width` and `height`. A flat target square to the camera, a pinhole: one pixel covers `ruler / span` of the target, the whole image `width` of those, and the field of view is the angle that width
    subtends at the tape's distance. ValueError names what is wrong."""
    ruler_mm = _num(q.get("ruler_mm"), "ruler_mm", 0, 100000, open_lo=True)
    dist = _num(q.get("distance_mm"), "distance_mm", 0, 1000000, open_lo=True)
    w, h = _num(q.get("width"), "width", 1, 16384, whole=True), _num(q.get("height"), "height", 1, 16384, whole=True)
    x1, x2 = _num(q.get("x1"), "x1", 0, w), _num(q.get("x2"), "x2", 0, w)
    y1, y2 = _num(q.get("y1"), "y1", 0, h), _num(q.get("y2"), "y2", 0, h)
    span = math.hypot(x2 - x1, y2 - y1)
    if span <= 0:
        raise ValueError("the two points are the same point: the ruler's two ends are two points on the image")
    per_px = ruler_mm / span
    sw, sh = per_px * w, per_px * h
    return {"span_px": span, "scene_mm": {"width": sw, "height": sh}, "footprint_mm": per_px, "pixel_angle_mrad": per_px / dist * 1000, "focal_px": dist * span / ruler_mm,
            "hfov_deg": 2 * math.degrees(math.atan(sw / 2 / dist)), "vfov_deg": 2 * math.degrees(math.atan(sh / 2 / dist)), "image_px": {"width": w, "height": h}, "label": "measured",
            "inputs": {"ruler_mm": {"value": ruler_mm, "label": "measured", "why": "the ruler's width at the target, as typed"}, "distance_mm": {"value": dist, "label": "measured", "why": "the taped distance, as typed"},
                       "span_px": {"value": span, "label": "measured", "why": "the distance between the two points marked on the image"}}}


def plan() -> dict:
    """The LiDAR bench and the smallest-object plan: every result is `not measured` (the bench that makes a session and its result format are not built)."""
    conds = [{"id": f"{t}-{l}", "target": tl, "light": ll} for t, tl in BENCH_TARGETS for l, ll in BENCH_LIGHTS]
    return {"bench": {"role": "bench", "distances_m": BENCH_DISTANCES_M, "conditions": conds, "label": "not measured",
                      "rows": [{"distance_m": d, "cells": {c["id"]: None for c in conds}} for d in BENCH_DISTANCES_M]},
            "smallest": {"label": "assumed", "why": "object widths chosen to try, not facts of the phone",
                         "rows": [{"object_mm": o, "at_1m_px": None, "at_2m_px": None, "gone_at_m": None} for o in OBJECTS_MM]}}


def keep(body, sid, unit_label, record) -> list:
    """The facts a POST keeps, as dicts with no date yet: from the stream's own numbers (`from: stream`) or the camera ruler (`from: ruler`). ValueError names what is wrong."""
    if not isinstance(body, dict):
        raise ValueError(f"the body is an object ({{from: stream, ...}} or {{from: ruler, ...}}), not {type(body).__name__}")
    how = body.get("from")
    cond = body.get("conditions", "")
    if not isinstance(cond, str) or len(cond) > 200:
        raise ValueError("conditions is text of at most 200 characters")
    keys = {w["key"] for w in wanted(sid)}
    if how == "stream":
        w, h = _num(body.get("width"), "width", 1, 16384, whole=True), _num(body.get("height"), "height", 1, 16384, whole=True)
        rate, valid = _num(body.get("rate_hz"), "rate_hz", 0, 1000, open_lo=True), _num(body.get("valid_pct"), "valid_pct", 0, 100)
        got = {"lidar_depth_size_px": [int(w), int(h)], "lidar_depth_rate_hz": rate, "lidar_depth_valid_pct": valid}
    elif how == "ruler":
        r = ruler(body)
        got = {"main_camera_hfov_deg": r["hfov_deg"], "main_camera_pixel_angle_mrad": r["pixel_angle_mrad"]}
    else:
        raise ValueError(f"from is stream or ruler, not {how!r}")
    out = []
    for k, v in got.items():
        if k not in keys:
            raise KeyError(k)
        w = next(x for x in wanted(sid) if x["key"] == k)
        out.append({"key": k, "value": v, "unit": w["unit"], "unit_label": unit_label, "device": {"serial": record.get("serial"), "firmware": record.get("firmware")}, "conditions": cond, "how": how})
    return out


def stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
