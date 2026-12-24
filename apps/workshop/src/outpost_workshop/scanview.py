"""The numbers of a lidar unit's scan view (`GET /units/{label}/scan-view`): the point spacing the range rings carry, the blind range, the maker's range accuracy (along the beam) against half the spacing between
samples (across it: what a feature can hide, not an error; the maker gives no bearing error, so the across-beam position error is not given) with the distance where they are equal,
the three zoom distances, and the spin rate against the maker's. Standard library only, over `lesson.py` and `lessonview.py`.

Every number comes from the scanning-lidar lesson's own formulas over the sensor page's facts, computed here (ADR-0005). The page gets the gap between neighbouring points at 1 m,
`gap_at_1m_mm`: the gap at a ring of d metres is that times d (the formula is `2 * d * tan(step / 2)`, linear in d, on a wall facing the sensor), and half of it is how far a feature can lie from the nearer sample (a feature narrower than the gap can hide between two points). That one multiply by a ring's
own radius is what a page does for each ring: a display transform of a coefficient the API gave, the way the stereo view's `error_at_1m_mm` is.

The step is the maker's (the page's `angular_resolution_deg`) unless the reader gave a measured point count for a scan (`points`), then it is 360 degrees over that count; the answer says which.
The reader's scan is binned to 360 beams and its stats carry no point count, so today the step is the maker's; the route takes the count so a reader that gives one is used.
"""
from . import lesson as L, lessonview

LESSON = "scanning-lidar"
ALONG, CROSS, GAP = "acc", "cross", "gap1"
SAME_AS_TYPICAL_HZ = 0.05   # a spin rate that rounds to the typical one at 0.1 Hz is "the same": the reader's rate is a count over a window, not a reading to the hundredth


def _q(value, unit):
    return L.Q(float(value), *L.unit(unit))


def _fact(e, unit_key) -> dict:
    """An input entry as a limit the page shows: the number in its unit, labelled `source`, with the fact's key, quote and where it was read."""
    ev = e["evidence"]
    return {unit_key: e["value"], "label": "source", "key": ev["key"], "quote": ev["quote"], "source": ev["source"], "read_at": ev["read_at"],
            **({"locator": ev["locator"]} if "locator" in ev else {}), "page": ev["page"]}


def _step(lesson, entries, points) -> dict:
    """The angular step the rings use: from a measured point count when given, else the maker's own step fact."""
    if points is not None:
        deg = L._formula("step", lesson["formulas"]["step"], {"cover": _q(entries["cover"]["value"], "deg"), "points": _q(points, "1")}).value
        return {"deg": deg, "text": lessonview.text(deg, "deg"), "source": "measured", "label": "measured", "points": points,
                "why": f"360 degrees over the {points} points the reader gave for a scan"}
    e = entries["maker_step"]
    return {"deg": e["value"], "text": e["text"], "source": "maker", "label": "source", "fact": e["evidence"]["key"], "quote": e["evidence"]["quote"], "source_url": e["evidence"]["source"],
            "why": "the maker's angular resolution: the reader's scan is binned to 360 beams and gives no point count of its own"}


def _gap_mm(lesson, step_deg, d_m) -> float:
    return L._formula(GAP, lesson["formulas"][GAP], {"d1": _q(d_m, "m"), "step": _q(step_deg, "deg")}).value


def _cross_m(lesson, entries, step_deg) -> float:
    return L._formula(CROSS, lesson["formulas"][CROSS], {"acc": _q(entries["acc"]["value"], "mm"), "step": _q(step_deg, "deg")}).value


def _spin(lesson, entries, rate_hz) -> dict:
    f, ent = lesson["formulas"], entries
    maker = {"label": "source", "typical_hz": ent["freq"]["value"], "min_hz": ent["freq_min"]["value"], "max_hz": ent["freq_max"]["value"], "sample_rate_hz": ent["rate"]["value"],
             "points_typical": ent["points"]["value"], "points_slow": ent["points_slow"]["value"], "points_fast": ent["points_fast"]["value"],
             "step_typical_deg": ent["step"]["value"], "step_slow_deg": ent["step_slow"]["value"], "step_fast_deg": ent["step_fast"]["value"],
             "quote": ent["freq_min"]["evidence"]["quote"], "key": ent["freq"]["evidence"]["key"], "source": ent["freq"]["evidence"]["source"], "read_at": ent["freq"]["evidence"]["read_at"]}
    out = {"maker": maker, "measured": None, "points_per_turn": None, "step_at_rate": None, "gap_ratio": None, "level": "not_measured", "verdict": "not measured",
           "why": "the reader's stats give the scan stream's rate once it is running"}
    if rate_hz is None:
        return out
    points = L._formula("points", f["points"], {"rate": _q(ent["rate"]["value"], "Hz"), "freq": _q(rate_hz, "Hz")}).value
    step = L._formula("step", f["step"], {"cover": _q(ent["cover"]["value"], "deg"), "points": _q(points, "1")}).value
    why = "assumes the maker's sample rate of 5000 a second holds at this spin rate; the reader gives no point count of its own"
    out.update(measured={"rate_hz": rate_hz, "label": "measured", "text": lessonview.text(rate_hz, "Hz"), "why": "the scan stream's rate in the reader's stats"},
               points_per_turn={"value": points, "label": "assumed", "why": why}, step_at_rate={"deg": step, "label": "assumed", "why": why}, gap_ratio=step / ent["step"]["value"], why=None)
    typical, lo, hi = maker["typical_hz"], maker["min_hz"], maker["max_hz"]
    if abs(rate_hz - typical) < SAME_AS_TYPICAL_HZ:
        out.update(level="same", verdict=f"the maker's typical {lessonview.text(typical, 'Hz')}")
    elif lo <= rate_hz <= hi:   # inside the maker's range: a note, never a warning (the operator, 2026-12-23)
        out.update(level="note", verdict=f"differs from the typical {lessonview.text(typical, 'Hz')} and is inside the maker's {lo:g} to {hi:g} Hz")
    else:
        out.update(level="warning", verdict=f"outside the maker's {lo:g} to {hi:g} Hz")
    return out


def build(lesson, page, constants, label, rate_hz, points) -> dict:
    """The answer for one unit: `{available, unit, sensor, lesson, step, gap_at_1m_mm, blind, range_max, range_black, along, crossing, zoom, spin}`; `range_max` is the maker's range for a white target and `range_black` for a black one (each has `target`). LessonError when the page lacks a fact the lesson needs."""
    sid = page["id"]
    entries = lessonview._values(lesson["id"], L.for_sensor(lesson, sid), page, constants)
    step = _step(lesson, entries, points)
    along = _fact(entries[ALONG], "mm")
    cross_m = _cross_m(lesson, entries, step["deg"])
    zoom = []
    for zid, d in (("near", 1.0), ("crossing", cross_m), ("max", entries["range_max"]["value"])):
        gap = _gap_mm(lesson, step["deg"], d)
        half = gap / 2
        zoom.append({"id": zid, "d_m": d, "along_mm": along["mm"], "half_gap_mm": half, "gap_mm": gap,
                     "larger": "equal" if abs(half - along["mm"]) < 0.05 else ("accuracy" if along["mm"] > half else "spacing")})
    return {"available": True, "unit": label, "sensor": sid, "lesson": lesson["id"], "step": step, "gap_at_1m_mm": _gap_mm(lesson, step["deg"], 1.0),
            "blind": _fact(entries["blind"], "m"),
            "range_max": {**_fact(entries["range_max"], "m"), "target": f"white, {entries['refl_white']['value']:g} % reflectivity"},
            "range_black": {**_fact(entries["range_black"], "m"), "target": f"black, {entries['refl_black']['value']:g} % reflectivity"}, "along": along,
            "crossing": {"m": cross_m, "label": "derived", "why": f"where half the spacing between samples equals the maker's range accuracy, from {'the maker\'s step' if step['source'] == 'maker' else 'the measured step'}: a calculation, not a reading"}, "zoom": zoom,
            "spin": _spin(lesson, entries, rate_hz)}
