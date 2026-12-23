"""The numbers of a unit's inertial view (`GET` and `POST /units/{label}/imu-view`): the inertial lesson's own formulas over the sensor page's facts and, from the samples a page sends (a window of
the unit's imu stream that the operator marked as still), the integrated angle of each axis against the assumed bias, the bias and the noise of the window, the gravity check, the saturation
against the range, and the unit's orientation beside the raw integration of its gyro. Standard library only, over `lesson.py`, `lessonview.py` and `scanview.py`'s fact helper.

A sample is `[t, wx, wy, wz, ax, ay, az]` in seconds, rad/s and m/s2 (the stream's own units), with `[qx, qy, qz, qw]` after it when the unit sent an orientation. The Workshop cannot tell that
a unit was still: the window is the operator's mark and the answer says so. A panel with nothing to compute from says what it needs, and no number is made up for it.
"""
import math

from . import lesson as L, lessonview
from .scanview import _fact

LESSON = "inertial"
SAMPLE_LIMIT = 6000   # at most a minute at the phone's 100 Hz, and a body under the server's 1 MiB with the orientation
MAX_POINTS = 200
TURN_LIMIT_DPS = 1.0   # a window whose mean rate (the length of the three axes' means) is above this is a unit that turned, not one held still: a round number, assumed
SHAKE_LIMIT_DPS = 1.0   # and so is one whose spread on any axis is above this: a unit being moved or shaken
NO_NOISE = "noise not measurable: zero spread (a simulated source?)"
GRAVITY_TOLERANCE_PCT = 5.0   # a window whose mean |acceleration| is further than this from standard gravity is flagged: a round number, assumed
SENSORS = {"imu": "a BNO085 driver in libs/sensor: none exists, so no stream of this unit reaches the reader",
           "ev3-gyro": "the gyro's rate through the LEGO connector into the reader: the reader has no gyro driver",
           "iphone15pro": None}
PANELS = ("drift", "bias", "gravity", "noise_bias", "fusion", "saturation")
NEEDS = {"drift": "a still window of this unit's imu stream: mark one on the page", "bias": "a still window of this unit's imu stream: mark one on the page",
         "gravity": "a window of this unit's imu stream with the unit at rest", "noise_bias": "a still window: the noise and the bias come from its spread and its mean",
         "fusion": "the unit's orientation in its stream (the phone sends one when it can) beside its gyro's rate",
         "saturation": "the gyro's rate, and for the range the page's own fact (Apple states none for the phone's gyroscope)"}
DPS = 180 / math.pi


def parse_samples(raw) -> list:
    """The samples a page sent, checked: from 2 to SAMPLE_LIMIT rows of 7 numbers, or 11 with an orientation, time rising. ValueError names what is wrong."""
    if not isinstance(raw, list) or len(raw) < 2:
        raise ValueError("samples is a list of at least 2 samples [t, wx, wy, wz, ax, ay, az] (and [qx, qy, qz, qw] when the unit sent an orientation)")
    if len(raw) > SAMPLE_LIMIT:
        raise ValueError(f"samples holds {len(raw)} samples, more than the {SAMPLE_LIMIT} a window may have")
    width = len(raw[0]) if isinstance(raw[0], list) else 0
    if width not in (7, 11):
        raise ValueError(f"a sample is 7 numbers [t, wx, wy, wz, ax, ay, az], or 11 with the orientation [qx, qy, qz, qw] after them, not {raw[0]!r}")
    last = -math.inf
    for i, s in enumerate(raw):
        if not (isinstance(s, list) and len(s) == width and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in s)):
            raise ValueError(f"sample {i} is not {width} finite numbers like the first")
        if s[0] <= last:
            raise ValueError(f"sample {i}: time must rise ({s[0]} after {last})")
        last = s[0]
    return raw


def _thin(points, n=MAX_POINTS) -> list:
    if len(points) <= n:
        return points
    step = (len(points) - 1) / (n - 1)
    return [points[round(i * step)] for i in range(n)]


def _integrate(samples, col) -> list:
    """The angle in degrees from the start, the rate (rad/s) added up by the trapezoid rule, as [t from the start, deg]."""
    t0, out, acc = samples[0][0], [[0, 0]], 0.0
    for a, b in zip(samples, samples[1:]):
        acc += (a[col] + b[col]) / 2 * (b[0] - a[0]) * DPS
        out.append([b[0] - t0, acc])
    return out


def _mean_std(v):
    m = sum(v) / len(v)
    return m, math.sqrt(sum((x - m) ** 2 for x in v) / len(v))


def _quat_step(q1, q2) -> float:
    """The angle in degrees of the rotation from unit quaternion q1 to q2, (x, y, z, w) each: twice the angle of the vector part of q1 conjugate times q2."""
    x1, y1, z1, w1 = q1
    x2, y2, z2, w2 = q2
    w = w1 * w2 + x1 * x2 + y1 * y2 + z1 * z2
    vx, vy, vz = w1 * x2 - x1 * w2 - y1 * z2 + z1 * y2, w1 * y2 - y1 * w2 - z1 * x2 + x1 * z2, w1 * z2 - z1 * w2 - x1 * y2 + y1 * x2
    return 2 * math.atan2(math.sqrt(vx * vx + vy * vy + vz * vz), abs(w)) * DPS


def _label(label, why=None, **more) -> dict:
    return {"label": label, **({"why": why} if why else {}), **more}


def _assumed(entries, bias) -> dict:
    e = entries
    why = e["bias"]["evidence"]["why"]
    return {"bias_dps": {"value": e["bias"]["value"], "label": "assumed", "why": why}, "sigma_dps": {"value": e["sigma"]["value"], "label": "assumed", "why": e["sigma"]["evidence"]["why"]} if "sigma" in e else None,
            "errors": [{"t_s": e[t]["value"], "deg": e[x]["value"], "label": "derived"} for t, x in (("t1", "err1"), ("t2", "err2"), ("t3", "err3"))], "formula": "bias * t"}


def _maker_fusion(entries):
    e = entries
    if "rot_dyn" not in e:
        return None
    return {"rot_dyn_deg": _fact(e["rot_dyn"], "value"), "rot_typ_deg": _fact(e["rot_typ"], "value"), "drift_fused_dpm": _fact(e["drift_fused"], "value"),
            "t_cross_s": e["t_cross"]["value"], "t_cross_typ_s": e["t_cross_typ"]["value"], "t_game_s": e["t_game"]["value"], "label": "derived",
            "why": "when the raw integration of a gyro with the assumed bias reaches the rotation vector's error (dynamic, typical), and the time a straight-line extrapolation of the game rotation vector's drift rate takes to reach it (an extrapolation made here: that rate is the maker's figure for a fused estimator, not a raw gyro's bias, and the maker states no error at those times); the maker's figures are its own simulation"}


def _ev3(entries, sid):
    if sid != "ev3-gyro":
        return None
    e = entries
    return {"accuracy_deg": _fact(e["acc_deg"], "value"), "span_deg": _fact(e["acc_span"], "value"), "budget_s": e["t_budget"]["value"], "label": "derived",
            "time_since_reset": {"state": "no_data", "needs": SENSORS[sid]},
            "why": "LEGO states an angle accuracy of 3 degrees within 90 and no drift rate, in one sentence that reads two ways (the most the angle is off for a turn within 90 degrees, or an error that grows with the turn): on the first reading, the time the assumed bias takes to use the 3 degrees up. A reset clears the error; the reader sees no gyro, so the time since a reset is not known."}


def _window(samples):
    secs = samples[-1][0] - samples[0][0]
    return {"n": len(samples), "seconds": secs, "rate_hz": (len(samples) - 1) / secs, "label": "measured", "why": "the window of the unit's imu stream the page sent: the operator marked it as still, and the Workshop cannot tell"}


def _judge(axes) -> dict:
    """Whether the window is one of a unit held still: the length of the three axes' means (how fast it turned) and the largest spread on an axis, against two stated thresholds."""
    turned = math.sqrt(sum(a["mean_dps"] ** 2 for a in axes.values()))
    spread = max(a["std_dps"] for a in axes.values())
    still = turned <= TURN_LIMIT_DPS and spread <= SHAKE_LIMIT_DPS
    why = []
    if turned > TURN_LIMIT_DPS:
        why.append(f"the unit turned at {turned:.1f} deg/s during the window")
    if spread > SHAKE_LIMIT_DPS:
        why.append(f"the rate's spread was {spread:.1f} deg/s on an axis during the window")
    return {"is_still": still, "turned_dps": turned, "spread_dps": spread, "label": "measured",
            "mean_limit_dps": {"value": TURN_LIMIT_DPS, "label": "assumed", "why": "a round number: a gyro at rest reads its bias, well under a degree a second"},
            "spread_limit_dps": {"value": SHAKE_LIMIT_DPS, "label": "assumed", "why": "a round number: more than this is a unit being moved or shaken, not noise"},
            "verdict": "still: the mean rate and the spread are under the limits" if still else "not still: " + "; ".join(why)}


def _measured(entries, samples, assumed, sid, period_s) -> dict:
    out = {}
    w = _window(samples)
    cols = {"x": 1, "y": 2, "z": 3}
    axes = {}
    for ax, c in cols.items():
        m, sd = _mean_std([s[c] * DPS for s in samples])
        axes[ax] = {"mean_dps": m, "std_dps": sd}
    out["still"] = judge = _judge(axes)
    if not judge["is_still"]:   # a bias, a drift or a noise of a unit that was turning would be a number that means nothing: none is given
        for k in ("bias", "drift", "noise_bias", "gravity"):
            out[k] = {"state": "not_still", "label": "measured", "why": judge["verdict"]}
        return out
    head = max(axes, key=lambda a: abs(axes[a]["mean_dps"]))
    h = axes[head]
    bias_abs, sd = abs(h["mean_dps"]), h["std_dps"]
    tt = {k: entries[k]["value"] for k in ("t2", "t3")}
    noisy = sd > 1e-9
    headline = {"axis": head, "mean_dps": h["mean_dps"], "std_dps": sd if noisy else 0, "error_1min_deg": bias_abs * tt["t2"], "error_10min_deg": bias_abs * tt["t3"], "noise_measurable": noisy,
                "walk_1min_deg": sd * math.sqrt(period_s * tt["t2"]) if noisy else None, "walk_10min_deg": sd * math.sqrt(period_s * tt["t3"]) if noisy else None, "noise_why": None if noisy else NO_NOISE,
                "labels": {"mean_dps": "measured", "std_dps": "measured", "error_1min_deg": "derived", "error_10min_deg": "derived", "walk_1min_deg": "derived", "walk_10min_deg": "derived"},
                "whys": {"error_1min_deg": "from the window's bias times 60 s", "error_10min_deg": "from the window's bias times 600 s",
                         "walk_1min_deg": "from the window's spread: spread * sqrt(period * 60 s)", "walk_10min_deg": "from the window's spread: spread * sqrt(period * 600 s)"}}
    out["bias"] = {"axes": axes, "headline": headline, "label": "measured", "why": "the mean of each axis's rate over the window is its bias and the spread around it its noise, if the unit was still; the largest bias is the headline"}
    drift = {name: {"points": _thin(_integrate(samples, c)), "end_deg": _integrate(samples, c)[-1][1]} for name, c in cols.items()}
    out["drift"] = {"axes": drift, "assumed_line": [[0, 0], [w["seconds"], assumed["bias_dps"]["value"] * w["seconds"]]], "label": "measured",
                    "why": "each axis's rate added up from the start of the window: a straight line when the unit was still and its bias is steady"}
    g = [math.sqrt(s[4] ** 2 + s[5] ** 2 + s[6] ** 2) for s in samples]
    mean_g = sum(g) / len(g)
    g_std = entries["g"]["value"]
    dev = (mean_g - g_std) / g_std * 100
    ok = abs(dev) <= GRAVITY_TOLERANCE_PCT
    out["gravity"] = {"mean_ms2": mean_g, "expected_ms2": {"value": g_std, "label": "source", "key": entries["g"]["evidence"]["key"], "quote": entries["g"]["evidence"]["quote"], "source": entries["g"]["evidence"]["source"]}, "deviation_pct": dev, "level": "ok" if ok else "warning",
                      "tolerance_pct": {"value": GRAVITY_TOLERANCE_PCT, "label": "assumed", "why": "a round number: further off than this is more than a sensor's scale error and is flagged"},
                      "note": "the length of the acceleration vector at rest is gravity whatever the tilt" if ok else "far from standard gravity: a wrong unit or a scale error, or the unit was not at rest",
                      "label": "measured"}
    out["noise_bias"] = {"bias_dps": bias_abs, "sigma_dps": sd, "period_s": period_s, "label": "derived",
                         "bias_dominates_after_s": (sd * sd * period_s / (bias_abs * bias_abs)) if noisy and bias_abs > 0 else None,
                         "why": "from the window's bias and the window's spread: the time after which the bias does more harm than the noise (bias * t against sigma * sqrt(period * t)); from one window, not a fit over many" if noisy else NO_NOISE}
    return out


def _saturation(entries, samples) -> dict:
    rng = None
    key = next((k for k in ("gyro_range",) if k in entries), None)
    if key:
        rng = {**_fact(entries[key], "value"), "value": round(entries[key]["value"], 9)}
    out = {"range_dps": rng, "why": None if rng else "Apple states no range for the phone's gyroscope, so the panel shows the largest rate seen and cannot say when it is reached", "reached": None, "samples_at_range": None, "max_abs_dps": None}
    if samples:
        out["max_abs_dps"] = max(math.sqrt(s[1] ** 2 + s[2] ** 2 + s[3] ** 2) * DPS for s in samples)
        out["label"] = "measured"
        if rng:
            n = sum(1 for s in samples if max(abs(s[1]), abs(s[2]), abs(s[3])) * DPS >= rng["value"])
            out.update(samples_at_range=n, reached=n > 0)
    return out


def _fusion(samples) -> dict:
    if len(samples[0]) < 11:
        return {"state": "no_data", "needs": "the unit's orientation: the stream gave none in this window"}
    raw, fused, acc_f, acc_r = [[0, 0]], [[0, 0]], 0.0, 0.0
    t0 = samples[0][0]
    for a, b in zip(samples, samples[1:]):
        dt = b[0] - a[0]
        acc_r += (math.sqrt(a[1] ** 2 + a[2] ** 2 + a[3] ** 2) + math.sqrt(b[1] ** 2 + b[2] ** 2 + b[3] ** 2)) / 2 * dt * DPS
        acc_f += _quat_step(a[7:11], b[7:11])
        raw.append([b[0] - t0, acc_r])
        fused.append([b[0] - t0, acc_f])
    return {"state": "data", "raw": _thin(raw), "orientation": _thin(fused), "separation_deg": abs(acc_r - acc_f), "label": "measured",
            "what": "the angle turned: the unit's own orientation, step by step, and the size of its gyro's rate added up; they come apart as the gyro's bias and noise do. What produced the orientation is not stated by the maker"}


def build(lesson, page, constants, label, samples, bias_dps) -> dict:
    """The answer for one unit. `samples` is the checked window or None, `bias_dps` the assumed bias a request sets or None."""
    sid = page["id"]
    set_assumed = {"bias": bias_dps} if bias_dps is not None else None
    entries = lessonview._values(lesson["id"], L.for_sensor(lesson, sid), page, constants, set_assumed)
    assumed = _assumed(entries, bias_dps)
    missing = SENSORS.get(sid)   # a unit whose stream cannot reach the reader yet: every panel needs that first
    period_s = 1 / entries["gyro_rate"]["value"] if "gyro_rate" in entries else None
    panels = {p: {"state": "no_data", "needs": missing or NEEDS[p]} for p in PANELS}
    out = {"available": True, "unit": label, "sensor": sid, "lesson": lesson["id"], "assumed": assumed, "panels": panels, "window": None, "drift": None, "bias": None, "gravity": None,
           "noise_bias": None, "fusion": None, "saturation": _saturation(entries, None), "maker_fusion": _maker_fusion(entries), "ev3": _ev3(entries, sid)}
    if samples is None:
        return out
    w = _window(samples)
    period_s = 1 / w["rate_hz"] if period_s is None else period_s
    out["window"] = w
    out.update(_measured(entries, samples, assumed, sid, period_s))
    out["fusion"] = _fusion(samples)
    out["saturation"] = _saturation(entries, samples)
    for p in ("drift", "bias", "gravity", "noise_bias"):
        panels[p] = {"state": "data"} if out[p].get("state") != "not_still" else {"state": "not_still", "why": out[p]["why"]}
    panels["saturation"] = {"state": "data"}
    panels["fusion"] = {"state": out["fusion"]["state"], **({"needs": out["fusion"]["needs"]} if out["fusion"]["state"] != "data" else {})}
    return out
