"""The numbers of a stereo unit's depth view (`GET /units/{label}/depth-error`): the lesson's per-pixel error model for the unit, the maker's useful range and the
bench rows against the maker's line. Standard library only, over `lesson.py` and `lessonview.py`.

Every number comes from the stereo lesson's own formulas, computed here (ADR-0005). The nominal model takes `B` and the field of view from the sensor page's facts and the
stream's width from the request; the calibrated one takes the focal length and the baseline from the unit's saved factory calibration, at the places the lesson's `depth_view`
names, and only when the file is the one the record hashed. The page gets the error at 1 m of each model, `error_at_1m_mm`: the error at a distance Z m is that times Z squared
(the formula is `Z * Z * dd / (f * B)`), which is the one multiply a page does for each pixel.
"""
import hashlib
import json
from pathlib import Path

from . import lesson as L, lessonview

LESSON = "stereo-depth"
TAPE_M = (1, 2, 4)  # the distances of the bench against the maker: the handbook's error table, and the maker's "below 4 m"
BENCH_ROLE = "bench"
DD_DEFAULT_NAME, WIDTH_NAME, Z_NAME, ERROR = "dd", "W", "Z", "dZ"


def _shown(e) -> dict:
    return {k: e[k] for k in ("name", "value", "unit", "text", "label", "evidence", "href")}


def _limit(page, spec) -> dict | None:
    """The maker's limit a `depth_view` entry names, in metres, with the fact it is read from; None for an end the maker gives none of."""
    if spec is None:
        return None
    fact = page["facts"].get(spec["key"])
    if fact is None:
        raise L.LessonError(f"sensor {page['id']!r} has no fact {spec['key']!r}")
    v = fact["value"]
    if "index" in spec:
        if not isinstance(v, list) or spec["index"] >= len(v):
            raise L.LessonError(f"sensor {page['id']!r} fact {spec['key']!r} has no entry {spec['index']}")
        v = v[spec["index"]]
    if not L._is_num(v):
        raise L.LessonError(f"sensor {page['id']!r} fact {spec['key']!r} has no number ({v!r})")
    return {"value": L.convert(v, fact["unit"], spec["unit"]), "unit": spec["unit"], "key": spec["key"], "quote": fact["quote"], "source": fact["source"],
            "read_at": fact["read_at"], **({"locator": fact["locator"]} if "locator" in fact else {}), "page": f"sensors/{page['id']}"}


def _saved_calibration(record, folder) -> tuple:
    """(calibration, sha256, state, why): the unit's saved factory calibration when it can be used. The file is named by the record, one plain name in the units file's folder,
    and its bytes must hash to the sha256 the record carries (a file that is not the one that was read is not used)."""
    fc = record.get("factory_calibration") if isinstance(record, dict) else None
    if not isinstance(fc, dict) or not fc.get("file"):
        return None, None, "not_read", "the unit's factory calibration has not been read and saved: the model uses the page's facts"
    name, sha = fc["file"], fc.get("sha256")
    if Path(name).name != name or name in (".", ".."):
        return None, sha, "not_usable", f"the record names a calibration file {name!r} that is not a plain file name in the units file's folder"
    if not sha:
        return None, None, "not_usable", f"the record's calibration file {name} has no hash to check it against ({fc.get('sha256_reason') or 'no reason given'}): the model uses the page's facts"
    try:
        data = (folder / name).read_bytes()
    except OSError:
        return None, sha, "not_usable", f"the calibration file {name} is not beside the units file: the model uses the page's facts"
    if hashlib.sha256(data).hexdigest() != sha:
        return None, sha, "not_usable", f"the calibration file {name} does not match the hash the record carries: the model uses the page's facts"
    try:
        return json.loads(data), sha, "read", None
    except ValueError:
        return None, sha, "not_usable", f"the calibration file {name} is not JSON: the model uses the page's facts"


def _calibrated(spec, calibration, width) -> tuple:
    """(f in px at `width`, B in m) from the saved calibration at the paths the lesson names; LessonError when they are not there."""
    f = L._walk_path(calibration, spec["focal_px"]) * width / L._walk_path(calibration, spec["width_px"])
    b = L._from_calibration(spec["baseline"], calibration)
    if not (f > 0 and b > 0):
        raise L.LessonError("the calibration's focal length and baseline must be above 0")
    return f, b


def _error_mm(lesson, f_px, b_m, z_mm, dd) -> float:
    """The lesson's own error formula for this `f` and `B`: nothing else is typed here."""
    env = {"f": L.Q(float(f_px), *L.unit("px")), "B": L.Q(float(b_m), *L.unit("m")), "Z": L.Q(float(z_mm), *L.unit("mm")), "dd": L.Q(float(dd), *L.unit("px"))}
    return L._formula(ERROR, lesson["formulas"][ERROR], env).value


def _model(lesson, label, f_entry, b_entry, dd, evidence=None) -> dict:
    f, b = f_entry["value"], b_entry["value"]
    return {"label": label, "f_px": _shown(f_entry), "B_m": _shown(b_entry), "error_at_1m_mm": _error_mm(lesson, f, b, 1000, dd),
            "examples": [{"z_m": z, "error_mm": _error_mm(lesson, f, b, z * 1000, dd)} for z in TAPE_M],
            **({"evidence": evidence} if evidence else {})}


def build(lesson, page, constants, record, units_folder, label, width, dd) -> dict:
    """The answer for one unit: `{available, unit, sensor, lesson, width_px, formula, dd, models, calibration, range, bench}`, or `{available: false, why}` for a sensor the lesson has
    no depth view for. LessonError when the page lacks a fact the model needs."""
    sid = page["id"]
    view = lesson.get("depth_view", {}).get(sid)
    if view is None:
        return {"available": False, "unit": label, "sensor": sid, "why": f"the stereo lesson has no depth view for the sensor {sid!r}: only a stereo camera's unit has an error model"}
    mine = L.for_sensor(lesson, sid)
    entries = lessonview._values(lesson["id"], mine, page, constants, {WIDTH_NAME: width, DD_DEFAULT_NAME: dd, Z_NAME: 1000})
    dd_entry = entries[DD_DEFAULT_NAME]
    models = [_model(lesson, "nominal", entries["f"], entries["B"], dd)]
    calibration, sha, state, why = _saved_calibration(record, units_folder)
    if calibration is not None:
        if "calibration" not in view:
            state, why = "not_usable", f"the lesson does not say where the sensor {sid!r}'s calibration holds its focal length and baseline"
        else:
            try:
                f, b = _calibrated(view["calibration"], calibration, width)
                ev = {"kind": "calibration", "unit": label, "sha256": sha, "file": record["factory_calibration"]["file"],
                      "focal_path": view["calibration"]["focal_px"], "baseline_path": view["calibration"]["baseline"]["path"]}
                models.append(_model(lesson, "calibrated",
                                     {"name": "f", "value": f, "unit": "px", "text": lessonview.text(f, "px"), "label": "this unit", "evidence": ev, "href": None},
                                     {"name": "B", "value": b, "unit": "m", "text": lessonview.text(b, "m"), "label": "this unit", "evidence": ev, "href": None}, dd, ev))
            except L.LessonError as e:
                state, why = "not_usable", f"the calibration file does not hold what the lesson looks for ({e}): the model uses the page's facts"
    near, far = _limit(page, view["near"]), _limit(page, view.get("far"))
    maker = None
    if "maker_pct" in entries:
        pct, below = entries["maker_pct"], entries["Z_limit"]
        maker = {"pct": pct["value"], "below_m": L.convert(below["value"], below["unit"], "m"), "text": f"below {lessonview.text(below['value'] / 1000, 'm')}: below {pct['text']} absolute depth error",
                 "implied_dd_px": entries["dd_maker"]["value"], "evidence": pct["evidence"], "assumed": _shown(below), "note": lessonview.NOT_A_TEST}
    rows = []
    for z in TAPE_M:
        row = {"z_m": z, "models": {m["label"]: next(e["error_mm"] for e in m["examples"] if e["z_m"] == z) for m in models}, "maker_mm": None, "measured_mm": None}
        if maker and z <= maker["below_m"]:
            row["maker_mm"] = maker["pct"] / 100 * z * 1000
        rows.append(row)
    return {"available": True, "unit": label, "sensor": sid, "lesson": lesson["id"], "width_px": width, "formula": lesson["formulas"][ERROR]["expr"],
            "dd": {"value": dd_entry["value"], "unit": dd_entry["unit"], "label": "assumed", "why": lesson["inputs"][DD_DEFAULT_NAME]["why"]},
            "models": models, "calibration": {"state": state, "why": why, "sha256": sha},
            "range": {"near_m": near["value"], "far_m": far["value"] if far else None, "near": near, "far": far},
            "bench": {"role": BENCH_ROLE, "rows": rows, "maker": maker, "distances_m": list(TAPE_M)}}
