"""The numbers of a time-of-flight unit's zone view (`GET /units/{label}/tof-view`): each zone's footprint at its measured distance, the range now against the maker's three figures, and the
zone grid laid over the image of the camera recorded on the unit. Standard library only, over `lesson.py`, `lessonview.py` and `scanview.py`'s fact helper.

The maker publishes no mapping of the zones to angle, so the footprint of a zone is bounded by two assumptions: rectilinear (every zone the average, `foot1`: `2 * d * tan(fov / 2) / per_side`) and
equal in angle (the innermost zone's patch `foot1_inner`, `tan(step)`, to the outermost zone's `foot1_edge`), each for 1 m; the patch at d metres is that times d. Each zone of the row drawn gets its width here under the
equal-angle assumption, from the angles of its two edges (`width_mm`), and under the rectilinear one (`width_rect_mm`), and both are labelled assumed. The maker's 45 and 65 degree fields are not
consistent with a rectilinear pyramid (the 65 degree diagonal implies a wider side, `fov_implied`, a rectilinear figure, as is `foot_wide`: the footprints are good to about that at most, if the view is
rectilinear); the 65 degrees is nearer the equal-angle diagonal (`diag_equal`) than the rectilinear one (`diag_rect`). The answer carries that, from the lesson. The row drawn and each zone's centre across
the axis (the mid-point of its two edges' tangents, so neighbouring zones abut) are computed here from the zones the page sends.

The camera is geometry beyond the lesson: a pinhole camera looking the same way as the sensor, offset by the mount recorded on the unit (`camera`, units.py), its field of view the camera page's
`colour_hfov_deg` and square pixels. The answer says whether the mount is measured or assumed, and that zone 0 is taken as the top left as seen from the sensor (the page states the order, not the
orientation of the board).
"""
import math

from . import lesson as L, lessonview
from .scanview import _fact, _q

LESSON = "tof-zones"
ZONES = 64
CAMERA_FOV_KEY = "colour_hfov_deg"
MAKER_RANGES = (("white_dark", "range_white_dark", "white 88 %", "dark"), ("gray17_dark", "range_gray_dark", "grey 17 %", "dark"),
                ("white_5klux", "range_white_amb", "white 88 %", "5 klux"))
ORIENTATION = "Assumed: zone 0 is the top left as seen from the sensor; the page numbers the zones along a row and does not say which way the board faces"


def _fov_tan(fov_deg: float) -> float:
    return math.tan(math.radians(fov_deg) / 2)


def parse_zones(raw: str) -> list:
    """The 64 distances in mm, row by row, as the page sent them (0 is a zone with no distance). ValueError names what is wrong."""
    parts = raw.split(",")
    if len(parts) != ZONES:
        raise ValueError(f"zones is {ZONES} distances in mm separated by commas (row by row), not {len(parts)}")
    out = []
    for p in parts:
        try:
            v = float(p)
        except ValueError:
            raise ValueError(f"zones holds {p!r}, which is not a number") from None
        if not (v == v and 0 <= v <= 100000):
            raise ValueError(f"a zone's distance is from 0 to 100000 mm (0 for none), not {p!r}")
        out.append(v)
    return out


def _now(z) -> dict:
    valid = [v for v in z if v > 0]
    return {"nearest_mm": min(valid) if valid else None, "farthest_mm": max(valid) if valid else None, "valid": len(valid), "zones": len(z), "label": "measured",
            "why": "the zones of the latest frame the page drew; a distance of 0 is a zone the sensor gave none for"}


def _row(z, index, step, side, fov) -> dict:
    asked = index is not None
    if not asked:
        valid = [(v, i) for i, v in enumerate(z) if v > 0]
        index = (min(valid)[1] // side) if valid else side // 2 - 1
    out = []
    for c in range(side):
        d = z[index * side + c]
        ok = d > 0
        lo, hi = math.radians((c - side / 2) * step), math.radians((c + 1 - side / 2) * step)   # the zone's two edges, from the axis
        out.append({"i": c, "zone": index * side + c, "valid": ok, "d_mm": d if ok else None,
                    "centre_mm": d * (math.tan(hi) + math.tan(lo)) / 2 if ok else None, "width_mm": d * (math.tan(hi) - math.tan(lo)) if ok else None,
                    "width_rect_mm": d * 2 * _fov_tan(fov) / side if ok else None})
    return {"index": index, "chosen": "asked" if asked else "nearest", "label": "assumed", "d_label": "measured", "width_label": "assumed", "mapping": "equal_angle", "zones": out,
            "why": "a top view of one row: each zone at its measured distance (measured); its width is assumed, because the maker's mapping of the zones to angle is not given: drawn here as equal in angle, so "
                   "the outer zones are wider than the inner ones (`width_mm`), where equal in width on the wall every zone would be the average (`width_rect_mm`)"}


def _camera(record, pages, rows, zones, aspect, step, side) -> dict:
    cam = record.get("camera")
    if not cam:
        return {"state": "not_recorded", "why": "no camera is recorded on this unit: name the camera beside the sensor and how it is mounted in the unit's `camera` field of the units file"}
    other = next((r for r in rows if r["label"] == cam["unit"]), None)
    base = {"unit": cam["unit"], "mount": {**cam["mount"], "source": cam["source"], "label": cam["source"], "recorded": cam["recorded"],
                                          "why": "The mount was measured" if cam["source"] == "measured" else "The mount is assumed: the camera is taken as aligned with the sensor, offset as recorded"},
            "orientation": ORIENTATION}
    if other is None:
        return {**base, "state": "unknown_unit", "why": f"the unit {cam['unit']!r} named as the camera is not in the units file"}
    page = pages.get(other["sensor"])
    fact = (page or {}).get("facts", {}).get(CAMERA_FOV_KEY)
    if fact is None:
        return {**base, "state": "no_field_of_view", "why": f"the page of {other['sensor_name'] or other['sensor']} has no {CAMERA_FOV_KEY}: the zone grid cannot be placed in its image without a field of view"}
    fov = {"value": fact["value"], "unit": fact["unit"], "label": "source", "key": CAMERA_FOV_KEY, "quote": fact["quote"], "source": fact["source"]}
    out = {**base, "state": "ok", "fov_deg": fov, "aspect": aspect, "quads": [], "note": "The camera is taken as looking the way the sensor does, with square pixels; the mount is as recorded"}
    if zones is None:
        return out
    off, yaw, pitch = cam["mount"]["offset_mm"], math.radians(cam["mount"]["yaw_deg"]), math.radians(cam["mount"]["pitch_deg"])
    w = 2 * _fov_tan(fov["value"])
    cy_, sy_, cp_, sp_ = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
    for i, d in enumerate(zones):
        if d <= 0:
            continue
        r, c = divmod(i, side)
        pts = []
        for ar, ac in ((r, c), (r, c + 1), (r + 1, c + 1), (r + 1, c)):   # top left, top right, bottom right, bottom left
            ta, te = math.tan(math.radians((ac - side / 2) * step)), math.tan(math.radians((ar - side / 2) * step))
            x, y, zz = d * ta - off[0], d * te - off[1], d - off[2]
            x, zz = x * cy_ - zz * sy_, x * sy_ + zz * cy_   # the camera's yaw about its vertical axis
            y, zz = y * cp_ + zz * sp_, -y * sp_ + zz * cp_   # and its pitch about its horizontal one
            pts.append([0.5 + (x / zz) / w, 0.5 + (y / zz) / w * aspect] if zz > 0 else None)
        behind = any(p is None for p in pts)
        outside = behind or all(not (0 <= p[0] <= 1 and 0 <= p[1] <= 1) for p in pts)
        out["quads"].append({"zone": i, "d_mm": d, "pts": None if behind else pts, "outside": outside})
    return out


def build(lesson, page, constants, record, pages, rows, label, zones, row_index, aspect) -> dict:
    """The answer for one unit. `zones` is the 64 distances in mm or None, `row_index` the row to draw or None (the row of the nearest zone), `aspect` the camera image's width over its height."""
    sid = page["id"]
    entries = lessonview._values(lesson["id"], L.for_sensor(lesson, sid), page, constants)
    side, step = int(entries["per_side"]["value"]), entries["step"]["value"]
    given = {"fov": _q(entries["fov"]["value"], "deg"), "per_side": _q(side, "1"), "step": _q(step, "deg")}

    def foot(name, d_m):
        return L._formula(name, lesson["formulas"][name], {"d1": _q(d_m, "m"), **given}).value

    per_m = foot("foot1", 1)
    maker = [{"id": i, "mm": entries[n]["value"], "label": "source", "target": target, "light": light, "key": entries[n]["evidence"]["key"], "quote": entries[n]["evidence"]["quote"],
              "source": entries[n]["evidence"]["source"]} for i, n, target, light in MAKER_RANGES]
    obj = entries["obj"]["value"]
    return {"available": True, "unit": label, "sensor": sid, "lesson": lesson["id"],
            "grid": {"per_side": side, "zones": int(entries["zones"]["value"]), "step_deg": step, "fov_deg": _fact(entries["fov"], "value"), "orientation": ORIENTATION},
            "footprint": {"per_m_mm": per_m, "average": True, "inner_per_m_mm": foot("foot1_inner", 1), "edge_per_m_mm": foot("foot1_edge", 1), "label": "derived",
                          "formula": lesson["formulas"]["foot1"]["expr"],
                          "why": "per_m_mm is the average over the zones along a side; if the zones are equal in angle the innermost zone's patch is narrower and the outermost one's wider; the maker does not give the mapping",
                          "mapping": {"given": False, "label": "assumed", "why": "the maker does not publish how the zones map to angle: the patch of a zone is between these two assumptions",
                                      "rectilinear": {"per_m_mm": per_m, "why": "every zone is the average patch"},
                                      "equal_angle": {"inner_per_m_mm": foot("foot1_inner", 1), "edge_per_m_mm": foot("foot1_edge", 1), "why": "the zones are one step of angle each: the innermost narrowest, the outermost widest"}},
                          "examples": [{"d_m": d, "mm": foot("foot1", d), "inner_mm": foot("foot1_inner", d), "edge_mm": foot("foot1_edge", d)} for d in (1, 3, entries["range_max"]["value"] / 100)],
                          "fov_check": {"implied_deg": entries["fov_implied"]["value"], "gap_deg": entries["fov_gap"]["value"], "wider_pct": entries["foot_wide"]["value"], "label": "derived", "assumes": "rectilinear",
                                        "diag_rectilinear_deg": entries["diag_rect"]["value"], "diag_equal_angle_deg": entries["diag_equal"]["value"],
                                        "nearer_to_makers_diagonal": "equal_angle" if abs(entries["fov_diag"]["value"] - entries["diag_equal"]["value"]) < abs(entries["fov_diag"]["value"] - entries["diag_rect"]["value"]) else "rectilinear",
                                        "why": "the maker's 45 degree detection volume and its 65 degree diagonal do not agree for a rectilinear square view: the diagonal implies a wider side (implied_deg and wider_pct assume the rectilinear mapping), so the footprints are good to about this much if the view is rectilinear; the diagonal is nearer the equal-angle one"}},
            "object": {"width_mm": obj, "label": "assumed", "why": entries["obj"]["evidence"]["why"], "fill_at_1m": entries["fill"]["value"]},
            "range_now": {"maker": maker, "keep_ambient": entries["keep_amb"]["value"], "keep_gray": entries["keep_dark"]["value"],
                          "zone_status": {"state": "not_given", "why": "the reader gives each zone a distance and no per-zone status (target status, ambient), so a zone that sees a dark or a sunlit target cannot be told from one that sees a near wall"}},
            "now": _now(zones) if zones else None,
            "row": _row(zones, row_index, step, side, entries["fov"]["value"]) if zones else None,
            "camera": _camera(record, pages, rows, zones, aspect, step, side)}
