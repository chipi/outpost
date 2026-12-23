"""The LEGO sensors' views (ADR-0042's amendment of 2026-12-23; the operator's decisions of the same day on docs/wip/WORKSHOP-FROM-THE-LESSONS.md, answers 12 and 13): what the
echo-ranging, infrared, light-and-colour and touch lessons found, drawn on the unit page of the sensor that has a reader, from the readings the `lego` driver gives through the robot's
gate. Pure functions of a sensor page and what the browser sends; no reader, no file.

Every number carries its mark (answer 13): `source` (a fact of the sensor's page, with its name), `assumed` (a value the lessons assume), `example` (an illustrative value), `measured`
(read from this unit's stream now, as delivered through the gate: the driver's poll, not the sensor's own rate), `derived` (worked out here from marked numbers) or `not_measured`
(nothing measured it yet). A value is never shown unmarked, and a fact the page does not give is `not_measured` with the reason, not a guess.

The four views and what each says it needs (nothing is invented where the gate gives too little):
- echo (an ultrasonic sensor): the receiver's sensitivity width (a cone drawn from the maker's receive angle: not a sharp edge, and wider than the usable cone), the reading shown to the accuracy, the dead zone, the temperature entry. The EV3's page gives the beam angle and the dead zone; the NXT's gives neither.
- proximity (the EV3 infrared sensor): the level read as "far or absent" at its undetected value, the interval between readings against the maker's, the distance moved between two.
- light (a colour sensor): the same surface at two heights, lights on and lights off, and a calibration panel with the stale check, from the reflected level the gate gives. The gate reads
  one mode, reflected light; the ambient level is not read, so a calibration is judged stale only by re-reading the black reference.
- touch: the edge log of the presses as polled, Pressed and Bumped against the edges, and a debounce window. The gate gives the state, polled: the raw voltage and its timing are not in it.
"""

import math
import statistics

KINDS = {"range": "echo", "proximity": "proximity", "colour": "light", "touch": "touch"}      # the page's provided stream id (and kind) -> the view
SPEED_OF_SOUND_AT_0C = 331.3     # m/s, the lesson's formula c = 331.3 * sqrt(1 + T / 273.15)
WORD = {"echo": "ultrasonic", "proximity": "infrared", "light": "colour", "touch": "touch"}      # the view -> the `lego` driver's word for the sensor on a port (`telemetry.ports`)
C0_M_S = SPEED_OF_SOUND_AT_0C * math.sqrt(1 + 20 / 273.15)      # the speed the sensor is assumed to compute with: right at 20 C (343.2 m/s); whether it corrects for temperature is not published (the echo lesson)
LESSON_HEIGHTS_MM = (4.0, 12.0)  # the light lesson's assumed heights
LESSON_REFLECTANCE = {"light": 0.8, "dark": 0.1}   # the infrared lesson's assumed reflectances
LESSON_CAL = {"black": 8.0, "white": 72.0, "surface": 40.0, "room_light_shift": 10.0}   # the light lesson's calibration example
LESSON_LOOP_MS = 500.0
LESSON_TAP_MS = 80.0
LESSON_SPEED_M_S = 0.3
LESSON_DEBOUNCE_MS = 10.0
POLL_NOTE = "as delivered through the gate: the driver's poll of the robot's gate, not the sensor's own rate"


def mark(value, kind: str, unit: str | None = None, why: str | None = None, **extra) -> dict:
    return {"value": value, "mark": kind, **({"unit": unit} if unit else {}), **({"why": why} if why else {}), **extra}


def fact(page: dict, name: str, unit: str | None = None) -> dict:
    """The page's fact `name` as a `source` number, or `not_measured` saying the page gives none."""
    f = (page.get("facts") or {}).get(name)
    if not isinstance(f, dict) or "value" not in f:
        return mark(None, "not_measured", unit, f"the page of {page.get('name') or page.get('id')} gives no `{name}`")
    return mark(f["value"], "source", f.get("unit") or unit, f"page fact {name}", fact=name, url=f.get("source"))


def view_of(page: dict) -> str | None:
    """`echo`, `proximity`, `light` or `touch` for a page whose driver is `lego`, else None: from the stream ids and kinds the page provides."""
    if page.get("driver") != "lego":
        return None
    for p in page.get("provides") or []:
        for key in (p.get("id"), p.get("kind")):
            if key in KINDS:
                return KINDS[key]
    return None


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _series(window, key) -> list:
    """[(t seconds, value)] of the window's readings that are valid and carry `key`: a malformed row is skipped, never guessed at."""
    out = []
    for row in window if isinstance(window, list) else []:
        if isinstance(row, dict) and row.get("valid") and _num(row.get("t")) and _num(row.get(key)):
            out.append((float(row["t"]), float(row[key])))
    return out


def _interval_ms(window) -> dict:
    """The median gap between readings in the window, in ms, as delivered through the gate; `not_measured` with fewer than three."""
    ts = [float(r["t"]) for r in (window if isinstance(window, list) else []) if isinstance(r, dict) and _num(r.get("t"))]
    gaps = [(b - a) * 1000.0 for a, b in zip(ts, ts[1:]) if b > a]
    if len(gaps) < 2:
        return mark(None, "not_measured", "ms", "fewer than three readings in the window")
    return mark(round(statistics.median(gaps), 1), "measured", "ms", POLL_NOTE)


def _spread(values) -> float | None:
    return round(max(values) - min(values), 3) if values else None


# ---- the static part of each view -----------------------------------------------------------------------------------------------------------------------------------------------

def spec(page: dict) -> dict:
    """What the page knows, for the view: `{view, title, facts, ...}` or None for a page with no view."""
    kind = view_of(page)
    if kind is None:
        return None
    return {"view": kind, "sensor": page.get("id"), "title": TITLES[kind], "facts": FACTS[kind](page), "marks": MARKS, "poll": POLL_NOTE}


MARKS = {"source": "a fact of the sensor's page", "assumed": "a value the lesson assumes", "example": "an illustrative value", "measured": "read from this unit now",
         "derived": "worked out from marked numbers", "not_measured": "nothing measured it yet"}
TITLES = {"echo": "Distance", "proximity": "Proximity", "light": "Reflected light", "touch": "Touch"}


def _echo_facts(page):
    accuracy = fact(page, "accuracy_cm", "cm")
    if accuracy["value"] is None:
        accuracy = fact(page, "precision_cm", "cm")      # the NXT's page says precision, not accuracy
    angle, dead = fact(page, "receive_beam_angle_deg", "deg"), fact(page, "min_range_cm", "cm")
    return {"beam_angle_deg": angle, "dead_zone_cm": dead, "accuracy_cm": accuracy, "resolution_cm": fact(page, "resolution_cm", "cm"), "range_max_cm": fact(page, "range_max_cm", "cm"),
            "speed_of_sound_m_s": mark(round(C0_M_S, 1), "assumed", "m/s", "the speed at 20 C the sensor is assumed to use; whether it corrects for temperature is not published", at_c=20),
            "cone_why": "the receiver's sensitivity width at a level the maker does not state, not a sharp edge; the usable cone is narrower: the sent sound's pattern, which is not published, multiplies the receiver's",
            "cone": [{"distance_m": d, "width_m": None if angle["value"] is None else round(2 * d * math.tan(math.radians(angle["value"] / 2)), 3)} for d in (1.0, 2.5)]}


def _proximity_facts(page):
    return {"interval_ms": fact(page, "proximity_update_interval_ms", "ms"), "undetected_value": fact(page, "proximity_undetected_value", "1"), "scale": fact(page, "block_proximity_scale"),
            "blind_range_cm": fact(page, "blind_range_cm", "cm"), "speed_m_s": mark(LESSON_SPEED_M_S, "assumed", "m/s", "the lesson's approach speed; the operator may enter another"),
            "bench": {"model": "level = reflectance / distance squared (the lesson's)", "targets": [mark(v, "assumed", None, "the lesson's assumed reflectance", name=k) for k, v in LESSON_REFLECTANCE.items()],
                      "same_reading_distance_ratio": round(math.sqrt(LESSON_REFLECTANCE["dark"] / LESSON_REFLECTANCE["light"]), 3),
                      "measured": mark(None, "not_measured", None, "needs a light and a dark target at marked distances and their readings: no bench is built")}}


KIT_SENTENCE = "The sensor automatically cancels out any backlight."


def _kit_says(page) -> dict:
    """The kit's sentence about the backlight: it is quoted in the locator of the page's fact `backlight_cancel_rate_hz`; a page without it says it is not measured."""
    f = (page.get("facts") or {}).get("backlight_cancel_rate_hz")
    if isinstance(f, dict) and KIT_SENTENCE in str(f.get("locator")):
        return mark(KIT_SENTENCE, "source", None, "the EV3 Hardware Developer Kit's sentence, quoted in the locator of page fact backlight_cancel_rate_hz", fact="backlight_cancel_rate_hz", url=f.get("source"))
    return mark(None, "not_measured", None, "the page quotes no LEGO sentence about the backlight")


def _help_says(page) -> dict:
    f = (page.get("facts") or {}).get("reflected_includes_room_light")
    if isinstance(f, dict) and isinstance(f.get("quote"), str):
        return mark(f["quote"], "source", None, "the EV3 help page, page fact reflected_includes_room_light", fact="reflected_includes_room_light", url=f.get("source"))
    return mark(None, "not_measured", None, "the page quotes no LEGO sentence about the room's light")


def _light_facts(page):
    return {"reflected_range": fact(page, "reflected_light_range"), "ambient_range": fact(page, "ambient_light_range"), "includes_room_light": fact(page, "reflected_includes_room_light"),
            "heights_mm": [mark(h, "assumed", "mm", "the lesson's assumed height") for h in LESSON_HEIGHTS_MM],
            "kit_says": _kit_says(page), "help_says": _help_says(page),
            "calibration_example": {k: mark(v, "example", "%" if k == "surface" else None, "the lesson's example") for k, v in LESSON_CAL.items()},
            "ambient": mark(None, "not_measured", None, "the gate reads one mode, reflected light; the ambient level is not read")}


def _touch_facts(page):
    return {"block_states": fact(page, "block_states"), "bumped_remembers": fact(page, "bumped_remembers"), "pressed_missed_between_tests": fact(page, "pressed_missed_between_tests"),
            "loop_ms": mark(LESSON_LOOP_MS, "assumed", "ms", "the lesson's program loop"), "tap_ms": mark(LESSON_TAP_MS, "assumed", "ms", "the lesson's tap"),
            "debounce_ms": mark(LESSON_DEBOUNCE_MS, "assumed", "ms", "the lesson's debounce window"),
            "bounce": mark(None, "not_measured", "ms", "LEGO gives no bounce time and the gate gives the polled state, not the raw voltage: no bounce is seen at the poll's rate"),
            "example_press": [{"t_ms": t, "to": s} for t, s in ((0, "closed"), (1, "open"), (2, "closed"), (3, "open"), (4, "closed"), (5, "closed"), (90, "open"))]}


FACTS = {"echo": _echo_facts, "proximity": _proximity_facts, "light": _light_facts, "touch": _touch_facts}


# ---- what the browser's window gives --------------------------------------------------------------------------------------------------------------------------------------------

def compute(page: dict, body) -> dict:
    """The view's numbers from the browser's body: `{window: [{t, valid, <value>...}], ...options}`. ValueError says what is wrong with the body."""
    kind = view_of(page)
    if kind is None:
        raise ValueError("this sensor has no LEGO view")
    if not isinstance(body, dict):
        raise ValueError("the body is a JSON object")
    window = body.get("window", [])
    if not isinstance(window, list) or len(window) > 5000:
        raise ValueError("window is a list of at most 5000 readings")
    return {"view": kind, **COMPUTE[kind](page, window, body), "interval": _interval_ms(window)}


def _option(body, name, default, low, high):
    v = body.get(name)
    if v is None:
        return None
    if not (_num(v) and low <= v <= high):
        raise ValueError(f"{name} is a number from {low} to {high}")
    return float(v)


def _echo(page, window, body):
    f = _echo_facts(page)
    series = _series(window, "distance")
    latest = series[-1][1] if series else None
    temp = _option(body, "temperature_c", 20.0, -40, 85)
    temp = 20.0 if temp is None else temp
    acc, res, dead, angle = f["accuracy_cm"]["value"], f["resolution_cm"]["value"], f["dead_zone_cm"]["value"], f["beam_angle_deg"]["value"]
    out = {"reading": None, "cone_now": None, "temperature": None}
    if latest is not None:
        decimals = 0 if not _num(res) or res >= 1 else max(0, round(-math.log10(res)))
        text = f"{latest:.{decimals}f}"
        lead, _, grey = text.partition(".")
        out["reading"] = {"cm": mark(latest, "measured", "cm", POLL_NOTE), "lead": lead + ("." if grey else ""), "grey": grey, "to_accuracy_cm": None if not _num(acc) else acc,
                          "inside_dead_zone": bool(_num(dead) and latest < dead)}
        if _num(angle):
            out["cone_now"] = {"distance_m": round(latest / 100.0, 3), "width_m": mark(round(2 * latest / 100.0 * math.tan(math.radians(angle / 2)), 3), "derived", "m", "2 · d · tan(angle / 2)")}
        c = SPEED_OF_SOUND_AT_0C * math.sqrt(1 + temp / 273.15)
        error = latest * (c / C0_M_S - 1)
        out["temperature"] = {"celsius": temp, "speed_m_s": mark(round(c, 1), "derived", "m/s", "331.3 · sqrt(1 + T / 273.15)"),
                              "true_cm": mark(round(latest + error, 1), "derived", "cm", "the reading times c(T) / c(20 C), if the sensor does not correct"),
                              "error_cm": mark(round(error, 1), "derived", "cm", "short when positive: warm air is faster"), "corrects": mark(None, "not_measured", None, "whether the sensor corrects for temperature is not published")}
    out["seen"] = {"valid": len(series), "of": len(window), "spread_cm": mark(_spread([v for _, v in series]), "measured", "cm", "max - min of the valid readings in the window") if series else None}
    return out


def _proximity(page, window, body):
    f = _proximity_facts(page)
    series = _series(window, "proximity")
    speed = _option(body, "speed_m_s", LESSON_SPEED_M_S, 0, 10)
    speed = LESSON_SPEED_M_S if speed is None else speed
    undetected = f["undetected_value"]["value"]
    interval = _interval_ms(window)
    out = {"level": None, "speed_m_s": mark(speed, "assumed" if body.get("speed_m_s") is None else "example", "m/s", "the lesson's speed" if body.get("speed_m_s") is None else "entered by the operator")}
    if series:
        level = series[-1][1]
        out["level"] = {"value": mark(level, "measured", "level", POLL_NOTE), "far_or_absent": bool(_num(undetected) and level >= undetected),
                        "says": "far or absent" if _num(undetected) and level >= undetected else "a level, not a distance"}
    maker = f["interval_ms"]["value"]
    out["moved_mm"] = {"maker": mark(round(speed * maker, 1), "derived", "mm", "speed · the maker's interval") if _num(maker) else mark(None, "not_measured", "mm", "the page gives no interval"),
                       "delivered": mark(round(speed * interval["value"], 1), "derived", "mm", "speed · the interval seen through the gate") if interval["value"] is not None else mark(None, "not_measured", "mm", interval["why"])}
    return out


def _kept(body, name):
    """A kept reading: `{value, spread}` numbers, else None."""
    k = body.get(name)
    return {"value": float(k["value"]), "spread": float(k.get("spread") or 0.0)} if isinstance(k, dict) and _num(k.get("value")) else None


def _light(page, window, body):
    f = _light_facts(page)
    series = _series(window, "reflected")
    out = {"reflected": None, "heights": None, "lights": None, "calibration": None}
    if series:
        out["reflected"] = {"value": mark(series[-1][1], "measured", "%", POLL_NOTE), "spread": mark(_spread([v for _, v in series]), "measured", "%", "max - min of the valid readings in the window")}
    a, b = _kept(body, "height_a"), _kept(body, "height_b")
    ha, hb = _option(body, "height_a_mm", LESSON_HEIGHTS_MM[0], 0.1, 500), _option(body, "height_b_mm", LESSON_HEIGHTS_MM[1], 0.1, 500)
    ha, hb = ha or LESSON_HEIGHTS_MM[0], hb or LESSON_HEIGHTS_MM[1]
    entered = body.get("height_a_mm") is not None or body.get("height_b_mm") is not None
    ideal = (ha / hb) ** 2
    out["heights"] = {"a_mm": mark(ha, "example" if entered else "assumed", "mm"), "b_mm": mark(hb, "example" if entered else "assumed", "mm"),
                      "ideal_share": mark(round(ideal * 100, 1), "derived", "%", "(a / b) squared: the idealised fall of the lesson's own model, not a measurement"),
                      "curve": [{"mm": round(ha + (hb * 1.5 - ha) * i / 24, 2), "share": round((ha / (ha + (hb * 1.5 - ha) * i / 24)) ** 2 * 100, 2)} for i in range(25)]}
    if a and b and a["value"] > 0:
        out["heights"]["measured_share"] = mark(round(b["value"] / a["value"] * 100, 1), "measured", "%", "the kept reading at b over the one at a")
    on, off = _kept(body, "lights_on"), _kept(body, "lights_off")
    if on and off:
        diff = on["value"] - off["value"]
        noise = max(on["spread"], off["spread"])
        out["lights"] = {"on": mark(on["value"], "measured", "%"), "off": mark(off["value"], "measured", "%"), "difference": mark(round(diff, 3), "derived", "%", "on - off"),
                         "noise": mark(noise, "measured", "%", "the larger spread of the two windows kept"),
                         "agrees_with": ("the help page: the room's light is in the reading" if abs(diff) > noise else "the kit: no difference beyond the windows' spread, as if the backlight is cancelled"),
                         "note": "one pair of readings on one surface; it separates the two statements only when the difference is larger than the spread"}
    black, white, surface, shift = _kept(body, "black"), _kept(body, "white"), _kept(body, "surface"), _option(body, "room_light_shift", LESSON_CAL["room_light_shift"], -100, 100)
    shift = LESSON_CAL["room_light_shift"] if shift is None else shift
    own = bool(black and white and surface)
    bv, wv, sv = (black["value"], white["value"], surface["value"]) if own else (LESSON_CAL["black"], LESSON_CAL["white"], LESSON_CAL["surface"])
    kind = "measured" if own else "example"
    if wv != bv:
        now = (sv - bv) / (wv - bv) * 100
        moved = (sv + shift - bv) / (wv - bv) * 100
        out["calibration"] = {"black": mark(bv, kind, "%"), "white": mark(wv, kind, "%"), "surface": mark(sv, kind, "%"), "calibrated": mark(round(now, 1), "derived", "%", "(surface - black) / (white - black)"),
                              "room_light_shift": mark(shift, "example", "%", "the lesson's example change of the room's light"), "after_shift": mark(round(moved, 1), "derived", "%", "the same surface read with the old references"),
                              "stale": bool(abs(moved - now) > 0.05)}
        check = _kept(body, "black_again")
        if check and black:
            moved_by = check["value"] - black["value"]
            out["calibration"]["black_again"] = {"value": mark(check["value"], "measured", "%"), "moved": mark(round(moved_by, 3), "derived", "%", "the black reference read again - the kept one"),
                                                 "stale": bool(abs(moved_by) > max(black["spread"], check["spread"]))}
    return out


def _touch(page, window, body):
    f = _touch_facts(page)
    rows = [(float(r["t"]), bool(r["pressed"])) for r in window if isinstance(r, dict) and r.get("valid") and _num(r.get("t")) and _num(r.get("pressed"))]
    loop = _option(body, "loop_ms", LESSON_LOOP_MS, 1, 10000)
    debounce = _option(body, "debounce_ms", LESSON_DEBOUNCE_MS, 0, 1000)
    loop = LESSON_LOOP_MS if loop is None else loop
    debounce = LESSON_DEBOUNCE_MS if debounce is None else debounce
    edges, last = [], None
    for t, p in rows:
        if last is not None and p != last:
            edges.append({"t": t, "to": "closed" if p else "open"})
        last = p
    t0 = edges[0]["t"] if edges else 0.0
    log = [{"t_ms": round((e["t"] - t0) * 1000.0), "to": e["to"]} for e in edges][-40:]
    presses = []      # the closed spans seen
    for a, b in zip(edges, edges[1:]):
        if a["to"] == "closed" and b["to"] == "open":
            presses.append({"start_ms": round((a["t"] - t0) * 1000.0), "length_ms": round((b["t"] - a["t"]) * 1000.0)})
    tap = presses[-1]["length_ms"] if presses else None
    seen = None if tap is None else round(min(1.0, tap / loop) * 100.0, 1)
    merged, last_edge = 0, None      # presses left after a debounce window merges closings nearer than it
    for e in edges:
        if e["to"] == "closed" and (last_edge is None or (e["t"] - last_edge) * 1000.0 >= debounce):
            merged += 1
        last_edge = e["t"]
    return {"edges": log, "edge_count": len(edges), "presses": presses[-10:], "poll": _interval_ms(window),
            "pressed_bumped": {"tap_ms": mark(tap, "measured", "ms", "the last press as polled: no shorter than the poll's interval") if tap is not None else mark(LESSON_TAP_MS, "assumed", "ms", "the lesson's tap; no press in the window"),
                               "loop_ms": mark(loop, "assumed" if body.get("loop_ms") is None else "example", "ms"),
                               "pressed_seen_pct": mark(seen if seen is not None else round(min(1.0, LESSON_TAP_MS / loop) * 100.0, 1), "derived", "%", "tap / loop, at most 100: the lesson's model"),
                               "bumped_kept_pct": mark(100.0, "derived", "%", "Bumped remembers a press until it is read; the EV3 software's memory is not read here"),
                               "edges_in_log": len(edges)},
            "debounce": {"window_ms": mark(debounce, "assumed" if body.get("debounce_ms") is None else "example", "ms"),
                         "presses_counted": merged, "most_cycles_per_s": mark(round(1000.0 / (2 * debounce), 1) if debounce > 0 else None, "derived", "1/s", "1000 / (2 · window)")}}


COMPUTE = {"echo": _echo, "proximity": _proximity, "light": _light, "touch": _touch}
