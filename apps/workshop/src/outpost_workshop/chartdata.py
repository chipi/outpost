"""A lesson's charts as data (RFC-0049, amendment of 2026-12-23): the `charts` of `lesson.json`, evaluated with the lesson's own evaluator for one sensor's numbers, then drawn by
`charts.py`. Every number in a chart is computed here, by the server, from the lesson's inputs and formulas (ADR-0005); the page inlines the SVG and computes nothing.

A chart spec is `{"alt", "layout"?, "equal"?, "x", "panels", "params"?, "calc"?}` (`equal`: the same pixels per unit on both axes, so an angle or a shape is drawn true; every axis
of such a chart must be in the same unit):

- `x` is an axis `{"label", "unit", "from", "to", "n"?, "ticks"?, "invert"?}`; `from` and `to` are a number in the unit or an expression of the lesson's names;
- `params` are numbers of the chart's own, `{name: {"value", "unit", "why"}}`, and `calc` named values worked out from the lesson's and the params', `{name: {"expr", "unit"}}`, both
  usable in every expression and in a mark's text as `{name}`;
- a panel is `{"y": axis, "x"?: axis, "title"?, "legend"?, "series": [...], "marks": [...], "marks_at"?}`; a series `{"label"?, "expr", "style"?, "tone"?}` (a curve of `x`) or
  `{"label"?, "points": [[x expr, y expr], ...], ...}` (a polyline); a mark `{"x", "y", "text", "guides"?, "tone"?, "dx"?, "dy"?}`; `marks_at` is
  `{"series": i, "at": [x values], "text": "{y}", "guides"?}`, a mark on the series at each of those x.
- a 3D chart is `{"kind": "3d", "alt", "x", "y", "z", "lines": [{"points": [[x, y, z] expr, ...]}], "dots": [{"points": ...}], "marks"?}` with axes `{"label", "unit", "from", "to"}`.
"""
from . import charts
from . import lesson as L
from .lessonview import text

N_DEFAULT = 80


def _env(entries, spec) -> dict:
    env = {n: L.Q(float(e["value"]), *L.unit(e["unit"])) for n, e in entries.items() if isinstance(e["value"], (int, float))}
    for n, p in spec.get("params", {}).items():
        env[n] = L.Q(float(p["value"]), *L.unit(p["unit"]))
    for n, c in spec.get("calc", {}).items():
        env[n] = L.Q(_val(c["expr"], env, c["unit"]), *L.unit(c["unit"]))
    return env


def _val(expr, env, unit) -> float:
    """An expression, or a number already in `unit`, as a number in `unit`."""
    if isinstance(expr, (int, float)):
        return float(expr)
    q = L.evaluate(expr, env)
    dim, scale = L.unit(unit)
    if q.dim != dim:
        raise L.LessonError(f"{expr!r} is {L.show_dim(q.dim)}, the axis says {unit!r} ({L.show_dim(dim)})")
    return q.value * q.scale / scale


def _axis(a, env, lo=None, hi=None, target=5) -> dict:
    lo = _val(a["from"], env, a["unit"]) if lo is None else lo
    hi = _val(a["to"], env, a["unit"]) if hi is None else hi
    return {"label": a["label"], "unit": a["unit"], "lo": lo, "hi": hi, "ticks": a.get("ticks") or charts.tick_values(lo, hi, target), "invert": a.get("invert", False)}


def _templated(tpl, env, names, xy) -> str:
    out = tpl
    for k, v in xy.items():
        out = out.replace("{" + k + "}", v)
    for n in names:
        out = out.replace("{" + n + "}", names[n])
    return out


def build(spec, entries) -> dict:
    """The chart's data (as `charts.render` takes it) for one sensor's `entries` (`lessonview._values`). A name the sensor's lesson lacks is a LessonError."""
    env = _env(entries, spec)
    names = {n: e["text"] for n, e in entries.items()}
    for n, c in spec.get("calc", {}).items():
        names[n] = text(_val(c["expr"], env, c["unit"]), c["unit"])
    if spec.get("kind") == "3d":
        return _build_3d(spec, env, names)
    xa = spec["x"]
    out = {"alt": spec["alt"], "layout": spec.get("layout", "column"), "x": _axis(xa, env), "panels": []}
    if spec.get("equal"):
        bad = [p["y"]["unit"] for p in spec["panels"] if p["y"]["unit"] != (p.get("x") or xa)["unit"]]
        if bad:
            raise L.LessonError(f"an equal-aspect chart needs the same unit on both axes, not {bad[0]!r} against {xa['unit']!r}")
        out["equal"] = True
    if spec.get("panel_height"):
        out["panel_height"] = spec["panel_height"]
    xunit = xa["unit"]
    for ps in spec["panels"]:
        pxa = _axis(ps["x"], env) if ps.get("x") else out["x"]
        pxu = ps["x"]["unit"] if ps.get("x") else xunit
        series, ys = [], []
        for s in ps["series"]:
            if "expr" in s:
                n = xa.get("n", N_DEFAULT)
                pts = []
                for i in range(n + 1):
                    x = pxa["lo"] + (pxa["hi"] - pxa["lo"]) * i / n
                    pts.append((x, _val(s["expr"], {**env, "x": L.Q(x, *L.unit(pxu))}, ps["y"]["unit"])))
            else:
                pts = [(_val(px, env, pxu), _val(py, env, ps["y"]["unit"])) for px, py in s["points"]]
            ys += [y for _, y in pts]
            series.append({"label": _templated(s["label"], env, names, {}) if s.get("label") else None, "points": pts, "style": s.get("style", "solid"), "tone": s.get("tone", len(series)), "legend": s.get("legend", True)})
        ya = ps["y"]
        lo = ya["from"] if "from" in ya else (0 if ya.get("zero") else min(ys) - 0.05 * (max(ys) - min(ys)))
        hi = ya["to"] if "to" in ya else max(ys) + 0.16 * (max(ys) - min(ys))  # room above the last point for its label
        lo, hi = (_val(lo, env, ya["unit"]) if isinstance(lo, str) else lo), (_val(hi, env, ya["unit"]) if isinstance(hi, str) else hi)
        floor = lo if lo == 0 and min(ys) >= 0 else None  # a zero baseline keeps its tick, with a little room under it for a label
        if floor is not None:
            lo = -0.08 * (hi - lo)
        marks = []
        for m in ps.get("marks", []):
            x, y = _val(m["x"], env, pxu), _val(m["y"], env, ya["unit"])
            marks.append({"x": x, "y": y, "dot": m.get("dot", True), "tone": m.get("tone", 0), "guides": m.get("guides", False), "dx": m.get("dx"), "dy": m.get("dy", -7), "anchor": m.get("anchor"),
                          "text": _templated(m.get("text", ""), env, names, {"x": text(x, pxu), "y": text(y, ya["unit"])})})
        ma = ps.get("marks_at")
        if ma:
            s = series[ma.get("series", 0)]
            sexpr = ps["series"][ma.get("series", 0)]["expr"]
            for at in ma["at"]:
                at = _val(at, env, pxu)
                y = _val(sexpr, {**env, "x": L.Q(at, *L.unit(pxu))}, ya["unit"])
                marks.append({"x": at, "y": y, "tone": s["tone"], "guides": ma.get("guides", False), "dx": ma.get("dx"), "dy": ma.get("dy", -7), "anchor": ma.get("anchor"),
                              "text": _templated(ma.get("text", "{y}"), env, names, {"x": text(at, pxu), "y": text(y, ya["unit"])})})
        yax = _axis(ya, env, lo, hi)
        if floor is not None:
            yax["ticks"] = [t for t in yax["ticks"] if t >= floor]
        panel = {"y": yax, "series": series, "marks": marks}
        for k in ("title", "legend"):
            if k in ps:
                panel[k] = ps[k]
        if ps.get("x"):
            panel["x"] = pxa
        out["panels"].append(panel)
    return out


def _build_3d(spec, env, names) -> dict:
    ax = {k: _axis(spec[k], env, target=3 if k == "z" else 4) for k in "xyz"}
    pt = lambda p: tuple(_val(e, env, spec[k]["unit"]) for e, k in zip(p, "xyz"))  # noqa: E731
    out = {"kind": "3d", "alt": spec["alt"], **ax, "lines": [], "dots": [], "marks": []}
    for ln in spec.get("lines", []):
        out["lines"].append({"points": [pt(p) for p in ln["points"]], "style": ln.get("style", "solid"), "tone": ln.get("tone", 0)})
    for d in spec.get("dots", []):
        if "grid" in d:  # a synthetic cloud: a plane of points between two corners, n by m, with an optional hole
            g = d["grid"]
            lo, hi = pt(g["from"]), pt(g["to"])
            n, m = g["n"], g["m"]
            pts = []
            for i in range(n + 1):
                for j in range(m + 1):
                    t, u = i / n, j / m
                    p = tuple(lo[k] + (hi[k] - lo[k]) * (t if k == g["axes"][0] else u if k == g["axes"][1] else 0) for k in range(3))
                    if g.get("hole") and all(_hole(p, g["hole"], env, spec)):
                        continue
                    pts.append(p)
            out["dots"].append({"points": pts, "tone": d.get("tone", 0), "r": d.get("r", 1.6)})
        else:
            out["dots"].append({"points": [pt(p) for p in d["points"]], "tone": d.get("tone", 0), "r": d.get("r", 3)})
    for m in spec.get("marks", []):
        out["marks"].append({"at": pt(m["at"]), "text": _templated(m["text"], env, names, {}), "dx": m.get("dx", 6), "dy": m.get("dy", -6), "anchor": m.get("anchor", "start")})
    return out


def _hole(p, hole, env, spec):
    lo, hi = tuple(_val(e, env, spec[k]["unit"]) for e, k in zip(hole["from"], "xyz")), tuple(_val(e, env, spec[k]["unit"]) for e, k in zip(hole["to"], "xyz"))
    return [lo[k] <= p[k] <= hi[k] for k in (0, 1, 2)]


def svg(spec, entries, cid="c") -> tuple:
    """(data, svg text) of a chart for one sensor."""
    data = build(spec, entries)
    data["id"] = cid
    return data, charts.render(data)
