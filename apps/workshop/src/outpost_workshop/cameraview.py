"""The numbers of a colour camera's image view (`GET /units/{label}/camera-view`, the operator's answer 11 of 2026-12-23): the patch of scene one pixel covers and the motion blur an assumed
speed makes in a frame of a measured exposure time. The OAK's and the D435f's colour cameras and the iPhone's main camera. Standard library only, over `lesson.py`, `lessonview.py` and
`scanview.py`'s helpers. The comparison of two cameras is not built (a sensor's views are about that sensor only).

Every number is the camera-image lesson's own formula over the sensor page's facts, computed here (ADR-0005): `f` (or `f_p` for the phone), `foot1` (the footprint, `d * one / f`) and
`blur1` (`speed * exposure * one / foot`). The page gets the footprint at 1 m, `mm_per_m`: the footprint at a depth Z m is that times Z (the pinhole's own linear growth), the one multiply a
page does for each pixel under the pointer, the way the stereo view's `error_at_1m_mm` is. The stream's width is the request's (measured); `f` is the device's when the request carries `fx`
(measured), else the lesson's from the maker's field of view (derived, nominal) or, for the phone, from the two assumptions the lesson names (assumed).
"""
from . import lesson as L, lessonview
from .scanview import _fact, _q

LESSON = "camera-image"
MAX_EXPOSURE_US = 1_000_000


def _number(query, name, lo, hi, what):
    raw = query.get(name)
    if raw is None:
        return None
    try:
        v = float(raw)
    except ValueError:
        v = float("nan")
    if not (v == v and lo < v <= hi):
        raise ValueError(f"{name} is {what} (above {lo:g}, at most {hi:g}), not {raw!r}")
    return v


def parse_query(query: dict) -> dict:
    """The request as the view takes it, checked; ValueError names what is wrong."""
    try:
        width = float(query.get("width", ""))
    except ValueError:
        width = float("nan")
    if not (width == width and 1 <= width <= 16384 and width == int(width)):
        raise ValueError(f"width is the colour stream's width in pixels (a whole number from 1 to 16384), not {query.get('width')!r}")
    return {"width": int(width), "fx": _number(query, "fx", 0, 100000, "the device's focal length in pixels at that width"),
            "exposure_us": _number(query, "exposure_us", 0, MAX_EXPOSURE_US, "the frame's exposure time in microseconds"),
            "speed_mps": _number(query, "speed_mps", 0, 100, "the assumed speed across the view in metres a second"),
            "distance_m": _number(query, "distance_m", 0, 1000, "a distance in metres")}


def _nominal(lesson, entries, req) -> dict:
    """The focal length the lesson gives without the device's own: from the maker's field of view (derived) or, for the phone, from the two assumptions the lesson names (assumed)."""
    f_ = lesson["formulas"]
    if "hfov" in entries:
        hfov = entries["hfov"]
        px = L._formula("f", f_["f"], {"W": _q(req["width"], "px"), "hfov": _q(hfov["value"], "deg")}).value
        return {"px": px, "label": "derived", "hfov_deg": _fact(hfov, "value"),
                "why": f"nominal: the lesson's formula from the maker's field of view of {hfov['value']:g} degrees and the stream's width; the unit's own focal length is not read"}
    px = L._formula("f_p", f_["f_p"], {"W_p": _q(req["width"], "px"), "focal": _q(entries["focal"]["value"], "mm"), "frame": _q(entries["frame"]["value"], "mm")}).value
    return {"px": px, "label": "assumed", "focal_mm": _fact(entries["focal"], "value"),
            "why": f"the lesson's chain, which rests on an assumption: Apple's {entries['focal']['value']:g} mm is read as a 35 mm equivalent focal length ({entries['diag']['evidence']['why']}; a 4:3 frame of that diagonal is {entries['frame']['value']:.2f} mm wide); "
                   "the phone's own intrinsics, when it gives them, replace it"}


def _focal(lesson, entries, req) -> dict:
    nominal = _nominal(lesson, entries, req)
    if req["fx"] is None:
        return nominal
    return {"px": req["fx"], "label": "measured", "why": "the focal length the device's own calibration gives for the colour stream, at this width", "nominal": nominal,
            **{k: nominal[k] for k in ("hfov_deg", "focal_mm") if k in nominal}}


def _foot_mm(lesson, f_px, z_m) -> float:
    return L._formula("foot1", lesson["formulas"]["foot1"], {"d1": _q(z_m, "m"), "one": _q(1, "px"), "f": _q(f_px, "px")}).value


def build(lesson, page, constants, label, req) -> dict:
    """The answer for one unit. LessonError when the page lacks a fact the lesson needs."""
    sid = page["id"]
    entries = lessonview._values(lesson["id"], L.for_sensor(lesson, sid), page, constants)
    f = _focal(lesson, entries, req)
    fallback = entries["d2"]
    z = req["distance_m"]
    speed = req["speed_mps"] if req["speed_mps"] is not None else entries["speed"]["value"]
    out = {"available": True, "unit": label, "sensor": sid, "lesson": lesson["id"], "width_px": req["width"], "f": f,
           "footprint": {"mm_per_m": _foot_mm(lesson, f["px"], 1.0), "label": "derived", "formula": lesson["formulas"]["foot1"]["expr"],
                         "examples": [{"z_m": entries[n]["value"], "mm": _foot_mm(lesson, f["px"], entries[n]["value"])} for n in ("d1", "d2", "d4")],
                         "at": None if z is None else {"z_m": z, "mm": _foot_mm(lesson, f["px"], z), "label": "derived", "why": "from the distance you set"}},
           "fallback": {"z_m": fallback["value"], "label": "assumed", "why": fallback["evidence"]["why"]},
           "speed": {"mps": speed, "label": "assumed", "why": entries["speed"]["evidence"]["why"] if req["speed_mps"] is None else "set by you"}}
    if req["exposure_us"] is None:
        out["exposure"] = {"state": "not_given", "why": "this reader gives no exposure time for the frame: its driver does not read one (the fake's, the OAK's and the D435f's do; the phone's does not)"}
        out["blur"] = {"state": "not_given", "why": "the blur needs the frame's exposure time, and the reader gave none"}
        return out
    zb = z if z is not None else fallback["value"]
    blur = L._formula("blur1", lesson["formulas"]["blur1"], {"speed": _q(speed, "m/s"), "exposure": _q(req["exposure_us"] / 1000, "ms"), "one": _q(1, "px"),
                                                           "foot1": _q(_foot_mm(lesson, f["px"], zb), "mm")}).value
    out["exposure"] = {"state": "given", "us": req["exposure_us"], "label": "measured", "why": "the exposure time of the latest colour frame, from the reader's stats"}
    out["blur"] = {"state": "ok", "px": blur, "label": "derived", "z_m": zb, "z_label": "assumed", "formula": lesson["formulas"]["blur1"]["expr"],
                   "why": "speed times exposure over what a pixel covers at that distance: the speed and the distance are assumed, the exposure is the frame's"}
    return out
