"""The numbers of an OAK unit's detections view (`GET` and `POST /units/{label}/detections-view`, the operator's answer 10 of 2026-12-23): each box's expected width for a class of known
width at the depth it was found, the two readings of its distance with their errors, its margin over the camera's threshold, how often boxes appear and vanish over a window of messages,
and the model's picture scale. Standard library only, over `lesson.py`, `lessonview.py` and `scanview.py`'s helpers.

Every number is the detections lesson's own formula over the sensor page's facts, computed here (ADR-0005): `f`, `w1` (the expected width, `f * S / Z`), `Z_box` and `dzb2` (the distance
from a width and its error), `err2` (the maker's claim), `cross` (where the two errors are equal), `ma1` (the margin) and `scale` and `wm4` (the model's picture). A page draws what comes
back and computes nothing. The page's own inputs are named in the request and stay what they are: the colour image's width and the model's input size are the stream's (measured); the
focal length is the device's when the request carries it (measured), else the lesson's from the field of view (derived, nominal); an object's width is the operator's (assumed: typed, not
measured); the box edge's error, the distance within which a margin is "near" and the lesson's examples are assumed.

Flicker is counted from the classes alone: between two messages a class that has more boxes than before has appeared, one that has fewer has vanished. The camera gives a box no identity, so
two boxes of one class swapping places is no event; this is the count a page can state.
"""
from . import lesson as L, lessonview
from .scanview import _fact, _q

LESSON = "detections"
NEAR_MARGIN = 0.1   # a box whose confidence is less than this above the threshold is "near" it: assumed, a flag and no more
CURVE_Z = [0.5 + 0.25 * i for i in range(23)]   # 0.5 m to 6 m
MAX_BOXES, MAX_FRAMES, MAX_FRAME_BOXES, MAX_CLASSES = 200, 3000, 200, 40
KEYS = {"width", "height", "fx", "threshold", "object_m", "boxes", "history", "model_px", "dw_px"}


def _num(v, where, lo, hi, *, open_low=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not ((lo < v if open_low else lo <= v) and v <= hi):
        raise ValueError(f"{where} is a number {'above' if open_low else 'from'} {lo} to {hi}, not {v!r}")
    return float(v)


def _whole(v, where, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v) or not lo <= v <= hi:
        raise ValueError(f"{where} is a whole number from {lo} to {hi}, not {v!r}")
    return int(v)


def parse_request(body) -> dict:
    """The request as the view takes it, checked; ValueError names what is wrong."""
    if body is None:
        body = {}
    if not isinstance(body, dict):
        raise ValueError("the body is an object of width, height, fx, threshold, object_m, boxes, history, model_px and dw_px")
    for k in body:
        if k not in KEYS:
            raise ValueError(f"the request has no {k!r}: it takes {', '.join(sorted(KEYS))}")
    out = {"width": None, "height": None, "fx": None, "threshold": None, "object_m": {}, "boxes": [], "history": [], "model_px": None, "dw_px": None}
    if body.get("width") is not None:
        out["width"] = _whole(body["width"], "width (the colour image's width in pixels)", 1, 16384)
    if body.get("height") is not None:
        out["height"] = _whole(body["height"], "height (the colour image's height in pixels)", 1, 16384)
    if body.get("fx") is not None:
        out["fx"] = _num(body["fx"], "fx (the device's focal length in pixels at that width)", 0, 100000, open_low=True)
    if body.get("threshold") is not None:
        out["threshold"] = _num(body["threshold"], "threshold (the camera's confidence threshold)", 0, 1)
    if body.get("dw_px") is not None:
        out["dw_px"] = _num(body["dw_px"], "dw_px (the box edge's error in pixels)", 0, 64, open_low=True)
    if body.get("model_px") is not None:
        mp = body["model_px"]
        if not (isinstance(mp, list) and len(mp) == 2):
            raise ValueError("model_px is [width, height] of the model's input in pixels")
        out["model_px"] = [_whole(mp[0], "model_px[0]", 1, 16384), _whole(mp[1], "model_px[1]", 1, 16384)]
    om = body.get("object_m", {})
    if not isinstance(om, dict) or len(om) > MAX_CLASSES:
        raise ValueError(f"object_m is an object of class: width in metres, at most {MAX_CLASSES} classes")
    for k, v in om.items():
        if not (isinstance(k, str) and 0 < len(k) <= 80):
            raise ValueError("object_m: a class is a name of 1 to 80 characters")
        out["object_m"][k] = _num(v, f"object_m[{k!r}] (the object's width in metres)", 0, 100, open_low=True)
    boxes = body.get("boxes", [])
    if not isinstance(boxes, list) or len(boxes) > MAX_BOXES:
        raise ValueError(f"boxes is a list of at most {MAX_BOXES} boxes {{label, confidence, distance_m, x0, y0, x1, y1}}")
    for i, b in enumerate(boxes):
        w = f"boxes[{i}]"
        if not isinstance(b, dict) or not {"label", "confidence", "x0", "y0", "x1", "y1"} <= set(b) or set(b) - {"label", "confidence", "distance_m", "x0", "y0", "x1", "y1"}:
            raise ValueError(f"{w} is {{label, confidence, distance_m (or null), x0, y0, x1, y1}}")
        if not (isinstance(b["label"], str) and 0 < len(b["label"]) <= 80):
            raise ValueError(f"{w}.label is a class name of 1 to 80 characters")
        box = {"label": b["label"], "confidence": _num(b["confidence"], f"{w}.confidence", 0, 1), "distance_m": None,
               **{k: _num(b[k], f"{w}.{k}", -100000, 100000) for k in ("x0", "y0", "x1", "y1")}}
        if b.get("distance_m") is not None:
            box["distance_m"] = _num(b["distance_m"], f"{w}.distance_m", 0, 1000, open_low=True)
        if not (box["x1"] > box["x0"] and box["y1"] > box["y0"]):
            raise ValueError(f"{w}: x1 and y1 are the box's far corner, above x0 and y0")
        out["boxes"].append(box)
    hist = body.get("history", [])
    if not isinstance(hist, list) or len(hist) > MAX_FRAMES:
        raise ValueError(f"history is a list of at most {MAX_FRAMES} messages [time in seconds, [{{label, confidence}}, ...]], oldest first")
    last = None
    for i, fr in enumerate(hist):
        w = f"history[{i}]"
        if not (isinstance(fr, list) and len(fr) == 2 and isinstance(fr[1], list) and len(fr[1]) <= MAX_FRAME_BOXES):
            raise ValueError(f"{w} is [time in seconds, a list of at most {MAX_FRAME_BOXES} boxes {{label, confidence}}]")
        t = _num(fr[0], f"{w}[0] (the time in seconds)", -1e9, 1e9)
        if last is not None and t < last:
            raise ValueError(f"history is oldest first: {w} is earlier than the one before it")
        last = t
        labels = []
        for j, b in enumerate(fr[1]):
            if not (isinstance(b, dict) and isinstance(b.get("label"), str) and 0 < len(b["label"]) <= 80):
                raise ValueError(f"{w}[1][{j}] is {{label, confidence}} with a class name of 1 to 80 characters")
            labels.append(b["label"])
        out["history"].append((t, labels))
    return out


def _flicker(history) -> dict:
    if len(history) < 2:
        return {"state": "not_measured", "label": "not measured", "frames": len(history), "why": "needs two or more detections messages: switch the detections stream on and wait"}
    classes = {}
    for t, labels in history:
        for k in dict.fromkeys(labels):
            classes.setdefault(k, {"appeared": 0, "vanished": 0, "frames_with": 0})
    prev = {k: 0 for k in classes}
    for i, (t, labels) in enumerate(history):
        now = {k: labels.count(k) for k in classes}
        for k, n in now.items():
            c = classes[k]
            c["frames_with"] += n > 0
            if i:
                c["appeared"] += max(0, n - prev[k])
                c["vanished"] += max(0, prev[k] - n)
        prev = now
    total = {k: sum(c[k] for c in classes.values()) for k in ("appeared", "vanished")}
    return {"state": "measured", "label": "derived", "frames": len(history), "window_s": history[-1][0] - history[0][0], "classes": classes, "total": total,
            "why": "between two messages a class with more boxes than before has appeared and one with fewer has vanished; a box has no identity, so two of one class swapping places is no event"}


def build(lesson, page, constants, label, req) -> dict:
    """The answer for one unit. LessonError when the page lacks a fact the lesson needs."""
    sid, f_ = page["id"], lesson["formulas"]
    entries = lessonview._values(lesson["id"], L.for_sensor(lesson, sid), page, constants)
    width = req["width"]
    image = {"width_px": width if width is not None else entries["W"]["value"], "label": "measured" if width is not None else "assumed",
             "why": "the width of the colour stream the page is showing" if width is not None else entries["W"]["evidence"]["why"]}
    hfov = entries["hfov"]
    if req["fx"] is not None:
        f_px = {"px": req["fx"], "label": "measured", "why": "the focal length the device's own calibration gives for the colour stream, at this width"}
    else:
        f_px = {"px": L._formula("f", f_["f"], {"W": _q(image["width_px"], "px"), "hfov": _q(hfov["value"], "deg")}).value, "label": "derived",
                "why": f"nominal: the lesson's formula from the maker's field of view of {hfov['value']:g} degrees and the image's width; it holds for a full-field 4:3 colour image only, a cropped or stretched one has another focal length; the unit's own focal length is not read", "hfov": _fact(hfov, "deg")}
    f = f_px["px"]
    dw = req["dw_px"] if req["dw_px"] is not None else entries["dw"]["value"]
    maker = _fact(entries["maker_pct"], "pct")
    z4 = entries["Z4"]["value"]
    q = lambda v, u: _q(v, u)   # noqa: E731
    if req["model_px"] is not None:
        wm, wm_label, wm_why = req["model_px"][0], "measured", "the model's input width the reader declares (model.input_px)"
    else:
        wm, wm_label, wm_why = entries["Wm"]["value"], "assumed", entries["Wm"]["evidence"]["why"]
    hm = req["model_px"][1] if req["model_px"] is not None else entries["Hm"]["value"]
    scale = L._formula("scale", f_["scale"], {"Wm": q(wm, "px"), "W": q(image["width_px"], "px")}).value
    four_three = abs(wm / hm - 4 / 3) <= 0.01
    if req["height"] is None:
        basis = "the colour stream's height is not known to this view, so that rests on the model's aspect alone: it is not checked that the colour image is 4:3"
    elif abs(image["width_px"] / req["height"] - 4 / 3) <= 0.01:
        basis = f"the colour stream is {image['width_px']} by {req['height']}, a 4:3 shape (that it is the camera's full field is not checked)"
    else:
        basis = f"but the colour stream is {image['width_px']} by {req['height']}, not 4:3, so the colour image is itself cropped or stretched and the scale below does not describe it"
    shape = ({"state": "4_3", "model_px": [wm, hm], "why": f"the model reads a 4:3 picture like the colour stream the lab asks for, so the view is neither cropped nor stretched, if the colour stream is the camera's full 4:3 field and the model's variant is the one declared; {basis}: not run on a camera"}
             if four_three else
             {"state": "not_4_3", "model_px": [wm, hm], "why": f"the model reads a {wm} by {hm} picture, not a 4:3 one: the camera must crop the view (keeping a narrower field than the maker's) or stretch it (scaling the two axes differently), so the one scale below and the focal length above do not describe that picture"})
    s_default = entries["S"]["value"]

    def expected(z, s):
        return L._formula("w1", f_["w1"], {"f": q(f, "px"), "S": q(s, "m"), "Z1": q(z, "m")}).value

    boxes = []
    for i, b in enumerate(req["boxes"]):
        w_px = b["x1"] - b["x0"]
        s = req["object_m"].get(b["label"])
        z = b["distance_m"]
        out = {"index": i, "label": b["label"], "confidence": b["confidence"], "distance_m": z, "width_px": w_px,
               "model_width_px": L._formula("wm4", f_["wm4"], {"w4": q(w_px, "px"), "scale": q(scale, "1")}).value}
        if s is None:
            out["expected"] = {"state": "no_width", "why": f"no width is entered for the class {b['label']!r}: type the object's width to see the width a box of it should have"}
            out["by_size"] = {"state": "no_width", "why": out["expected"]["why"]}
        else:
            if z is None:
                out["expected"] = {"state": "no_depth", "why": "this box has no distance (the depth had no reading in it), so no width can be expected of it"}
            else:
                e = expected(z, s)
                out["expected"] = {"state": "ok", "width_px": e, "ratio": w_px / e, "object_m": s, "object_label": "assumed", "label": "derived",
                                   "why": "f times the object's width over the box's distance; the width is the one you typed, not measured"}
            zs = L._formula("Z_box", f_["Z_box"], {"f": q(f, "px"), "S": q(s, "m"), "w_read": q(w_px, "px")}).value
            err = L._formula("dzb2", f_["dzb2"], {"Z2": q(zs, "m"), "dw": q(dw, "px"), "f": q(f, "px"), "S": q(s, "m")}).value
            out["by_size"] = {"state": "ok", "z_m": zs, "error_mm": err, "label": "derived", "object_m": s, "object_label": "assumed",
                              "why": "the distance from the box's width and the object's, with the error a box edge off by the assumed number of pixels gives"}
        if z is None:
            out["by_depth"] = {"state": "no_depth", "why": "this box has no distance"}
        elif z > z4:
            out["by_depth"] = {"state": "beyond_claim", "z_m": z, "why": f"the maker's claim is for objects nearer than {z4:g} m: none is stated beyond it"}
        else:
            out["by_depth"] = {"state": "ok", "z_m": z, "error_mm": L._formula("err2", f_["err2"], {"maker_pct": q(maker["pct"], "%"), "Z2": q(z, "m")}).value, "label": "source",
                               "why": "the maker's claim, a percentage of the distance, for the depth image's reading of the box"}
        if req["threshold"] is None:
            out["margin"] = {"state": "not_given", "why": "the camera's threshold is not known to the page: the reader's detections.threshold setting"}
        else:
            m = L._formula("ma1", f_["ma1"], {"c_a": q(b["confidence"], "1"), "t1": q(req["threshold"], "1")}).value
            out["margin"] = {"state": "given", "value": m, "near": m < NEAR_MARGIN, "label": "derived"}
        boxes.append(out)
    widths = sorted(set(req["object_m"].values()))
    classes_of = {s: sorted(k for k, v in req["object_m"].items() if v == s) for s in widths}
    crossing = [{"object_m": s, "object_label": "assumed", "classes": classes_of.get(s, []), "label": "derived",
                 "z_m": L._formula("cross", f_["cross"], {"maker_pct": q(maker["pct"], "%"), "f": q(f, "px"), "S": q(s, "m"), "dw": q(dw, "px")}).value}
                for s in (widths or [s_default])]
    return {"available": True, "unit": label, "sensor": sid, "lesson": lesson["id"], "image": image, "f": f_px, "maker": maker,
            "dw": {"px": dw, "label": "assumed", "why": entries["dw"]["evidence"]["why"]},
            "model": {"scale": scale, "label": wm_label, "model_width_px": wm, "why": wm_why, "shape": shape},
            "threshold": ({"state": "given", "value": req["threshold"], "label": "measured", "why": "the reader's detections.threshold setting"} if req["threshold"] is not None
                          else {"state": "not_given", "why": "the camera's threshold is not known to the page: the reader's detections.threshold setting"}),
            "near_margin": {"value": NEAR_MARGIN, "label": "assumed", "why": "a box with less than this over the threshold is flagged near it; a choice made here, no maker's figure"},
            "examples": [{"z_m": z, "width_px": expected(z, s_default), "object_m": s_default, "label": "derived"} for z in (entries["Z1"]["value"], entries["Z2"]["value"], z4)],
            "boxes": boxes,
            "curves": [{"object_m": s, "object_label": "assumed", "classes": classes_of[s], "label": "derived", "points": [[z, expected(z, s)] for z in CURVE_Z]} for s in widths],
            "crossing": crossing, "flicker": _flicker(req["history"])}
