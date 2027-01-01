"""A view the robot's view socket gave (`range.view`) as the line's: the answer's points are (x, y), or (x, y, z), in the robot's frame, metres. What an answer may carry besides `captured_at_ns` and `points`: `free` (where rays met nothing),
`origin` (where the sensor stands), `sigma_m` and `sensor`. A view that lacks the sigma or the origin takes the profile's; where the profile has none either the view is refused, by the key's name."""

import math

from slam.line import View


class ViewRefused(ValueError):
    """The answer cannot be a view of the line; the sentence says what is missing or wrong."""


def _number(v, name: str) -> float:
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v):
        raise ViewRefused(f"{name} holds {v!r}, not a number")
    return float(v)


def _points(rows, z: float, name: str) -> list:
    out = []
    for p in rows or ():
        if not isinstance(p, (list, tuple)) or len(p) not in (2, 3) or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in p):
            raise ViewRefused(f"{name} holds {p!r}, not (x, y) or (x, y, z)")
        out.append((float(p[0]), float(p[1]), float(p[2]) if len(p) == 3 else z))
    return out


def to_view(got: dict, cfg) -> View:
    t = got.get("captured_at_ns")
    if not isinstance(t, int) or isinstance(t, bool) or t < 0:
        raise ViewRefused(f"captured_at_ns is {t!r}, not whole nanoseconds")
    sigma = got.get("sigma_m", cfg.sigma_m)
    if sigma is None:
        raise ViewRefused(f"the view carries no sigma_m and the profile has no {cfg.sigma_key or 'sensor named with --sensor'}")
    origin = got.get("origin")
    if origin is None:
        origin = cfg.origin
        if origin is None:
            raise ViewRefused("the view carries no origin and the profile has no " + (", ".join(cfg.origin_keys) or "sensor named with --sensor"))
    if not isinstance(origin, (list, tuple)) or len(origin) != 3:
        raise ViewRefused(f"origin is {origin!r}, not (x, y, z)")
    origin = tuple(_number(v, "origin") for v in origin)
    points = _points(got.get("points"), origin[2], "points")
    return View(t, str(got.get("sensor") or cfg.sensor or "view"), origin, _number(sigma, "sigma_m"), points, _points(got.get("free"), origin[2], "free"))


def sensor_gap(got: dict, cfg) -> list:
    """The profile keys a view like this one would need and the profile lacks (for the check at start)."""
    out = []
    if got.get("sigma_m") is None and cfg.sigma_m is None:
        out.append(cfg.sigma_key or "sigma_m (the view has none and --sensor names no profile sensor)")
    if got.get("origin") is None and cfg.origin is None:
        out += list(cfg.origin_keys) or ["origin (the view has none and --sensor names no profile sensor)"]
    return out
