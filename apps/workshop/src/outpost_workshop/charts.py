"""A small chart builder for the lessons (RFC-0049, amendment of 2026-12-23): data in, an SVG string out. Standard library only.

The numbers are the lesson's: `lessonview.chart` evaluates a chart's expressions with the lesson's own evaluator and hands this module finished data (points, ranges, ticks,
labels as text). Nothing here computes a value of the lesson; it maps data to pixels. The SVG takes its colours from the page (`currentColor`, `var(--token)`), so it works in both
themes, and is drawn on a 360 unit wide canvas so it reads on a 390 px phone.

A chart is `{"alt", "layout": "column" | "row", "equal"?, "x": axis, "panels": [panel]}`; `equal` draws every panel with the same pixels per unit on both axes (the plot area
shrinks to fit), for a chart that claims a true angle or shape (`kind: "3d"`: `{"alt", "kind", "x", "y", "z", "lines", "dots"}`). An axis is
`{"label", "unit", "lo", "hi", "ticks", "invert"?}`; a panel `{"y": axis, "x"?: axis, "series", "marks", "legend"}`; a series `{"label", "points", "style", "tone"}`; a mark
`{"x", "y", "text", "tone", "guides", "dx", "dy", "anchor"}`.
"""
import math
from xml.sax.saxutils import escape

WIDTH = 360
TONES = ("var(--accent)", "var(--data-plan)", "var(--data-truth)", "var(--data-drop)")
DASH = {"solid": None, "dashed": "5 3", "dotted": "1.5 3"}


NEAR_PX = 24   # a label this near its dot (the box's nearest edge to the dot's centre) needs no leader


def tick_values(lo, hi, target=5) -> list:
    """Round tick values (1, 2, 5 times a power of ten) from lo to hi, about `target` of them."""
    if hi <= lo:
        return [lo]
    raw = (hi - lo) / max(1, target)
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    first = math.ceil(lo / step - 1e-9)
    return [round(i * step, 10) for i in range(first, math.floor(hi / step + 1e-9) + 1)]


def fmt(v) -> str:
    s = f"{v:.6g}"
    return "0" if s in ("-0", "0") else s


class Scale:
    """value -> pixel along [p0, p1]; `invert` runs the value axis the other way (an image's v grows downward)."""

    def __init__(self, lo, hi, p0, p1, invert=False):
        self.lo, self.hi, self.p0, self.p1, self.invert = lo, hi, p0, p1, invert

    def __call__(self, v) -> float:
        t = (v - self.lo) / (self.hi - self.lo) if self.hi != self.lo else 0.5
        return self.p0 + ((1 - t) if self.invert else t) * (self.p1 - self.p0)


def _n(v) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def _q(v) -> str:
    """A value for the inside of a double-quoted attribute: what a lesson's data gives (an anchor, an id, a radius) cannot close it."""
    return escape(str(v), {'"': "&quot;"})


def _text(x, y, s, anchor="start", tone=None, extra="") -> str:
    fill = f' fill="{_q(tone)}"' if tone else ""
    return f'<text x="{_n(x)}" y="{_n(y)}" text-anchor="{_q(anchor)}"{fill}{extra}>{escape(s)}</text>'


def _path(pts, scale_x, scale_y) -> str:
    return " ".join(("M" if i == 0 else "L") + f"{_n(scale_x(x))} {_n(scale_y(y))}" for i, (x, y) in enumerate(pts))


def _equal_rect(xa, ya, rect) -> tuple:
    """The rect shrunk (kept at its left and top) so that a unit is the same number of pixels along x and along y."""
    left, top, right, bottom = rect
    k = min((right - left) / (xa["hi"] - xa["lo"]), (bottom - top) / (ya["hi"] - ya["lo"]))
    return left, top, left + k * (xa["hi"] - xa["lo"]), top + k * (ya["hi"] - ya["lo"])


def _panel(p, x_axis, rect, axis_title_x, out, cid, equal=False) -> None:
    xa, ya = p.get("x") or x_axis, p["y"]
    left, top, right, bottom = _equal_rect(xa, ya, rect) if equal else rect
    sx, sy = Scale(xa["lo"], xa["hi"], left, right, xa.get("invert", False)), Scale(ya["lo"], ya["hi"], bottom, top, ya.get("invert", False))
    g = ['<g fill="none" stroke="var(--line-strong)" stroke-width="1">']
    for t in xa["ticks"]:
        g.append(f'<line x1="{_n(sx(t))}" y1="{_n(top)}" x2="{_n(sx(t))}" y2="{_n(bottom)}" stroke="var(--line)"/>')
    for t in ya["ticks"]:
        g.append(f'<line x1="{_n(left)}" y1="{_n(sy(t))}" x2="{_n(right)}" y2="{_n(sy(t))}" stroke="var(--line)"/>')
    g.append(f'<rect x="{_n(left)}" y="{_n(top)}" width="{_n(right - left)}" height="{_n(bottom - top)}" stroke="var(--text-3)"/></g>')
    out += g
    out.append('<g fill="var(--text-2)" stroke="none">')
    for t in xa["ticks"]:
        out.append(_text(sx(t), bottom + 13, fmt(t), "middle"))
    for t in ya["ticks"]:  # a label at the bottom or the top corner is moved in, off the x axis' first label
        yy = sy(t)
        out.append(_text(left - 4, bottom - 2 if abs(yy - bottom) < 6 else top + 10 if abs(yy - top) < 6 else yy + 4, fmt(t), "end"))
    if axis_title_x:
        out.append(_text((left + right) / 2, bottom + 28, f"{xa['label']} ({xa['unit']})" if xa.get("unit") not in (None, "", "1") else xa["label"], "middle", "currentColor"))
    ty = (top + bottom) / 2
    out.append(f'<g transform="translate({_n(left - 36)} {_n(ty)}) rotate(-90)">{_text(0, 0, ya["label"] + (" (" + ya["unit"] + ")" if ya.get("unit") not in (None, "", "1") else ""), "middle", "currentColor")}</g>')
    out.append("</g>")
    clip = _q(cid)
    out.append(f'<clipPath id="{clip}"><rect x="{_n(left)}" y="{_n(top)}" width="{_n(right - left)}" height="{_n(bottom - top)}"/></clipPath>')
    out.append(f'<g fill="none" stroke-width="1.8" stroke-linejoin="round" clip-path="url(#{clip})">')
    for s in p["series"]:
        d = DASH[s.get("style", "solid")]
        out.append(f'<path d="{_path(s["points"], sx, sy)}" stroke="{TONES[s.get("tone", 0) % 4]}"' + (f' stroke-dasharray="{d}"' if d else "") + "/>")
    out.append("</g>")
    placed = []
    curve = []  # the series as pixel points, a pixel or so apart: a label is kept off them
    for sr in p["series"]:
        pts = [(sx(x), sy(y)) for x, y in sr["points"]]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            n = max(1, int(max(abs(x1 - x0), abs(y1 - y0)) / 2))
            curve += [(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n) for i in range(n + 1)]
    for mi, m in enumerate(p.get("marks", [])):
        tone, mx, my = TONES[m.get("tone", 0) % 4], sx(m["x"]), sy(m["y"])
        if m.get("guides"):
            out.append(f'<path d="M{_n(mx)} {_n(bottom)} V{_n(my)} H{_n(left)}" fill="none" stroke="var(--text-3)" stroke-width="1" stroke-dasharray="3 3"/>')
        if m.get("dot", True):
            out.append(f'<circle cx="{_n(mx)}" cy="{_n(my)}" r="3.2" fill="{tone}" data-m="{_n(left)}-{_n(top)}-{mi}"/>')
        if m.get("text"):
            w = 7.0 * len(m["text"])
            pa = m.get("anchor") or ("end" if mx > right - 70 else "start")
            pdx = m.get("dx") if m.get("dx") is not None else (-6 if pa == "end" else 6)
            pdy = m.get("dy", -7)
            other = "start" if pa == "end" else "end"
            cands = [(pa, pdx, pdy), (other, -pdx, pdy), ("middle", 0, -12), ("middle", 0, 20), (pa, pdx, 17), (other, -pdx, 17), (pa, pdx, -19), (other, -pdx, -19),
                     (pa, pdx, -31), (other, -pdx, -31), (pa, pdx, 31), (other, -pdx, 31), ("middle", 0, -26), ("middle", 0, 34),
                     (pa, pdx, -43), (other, -pdx, -43), (pa, pdx, 43), (other, -pdx, 43), ("middle", 0, -42), ("middle", 0, 48)]
            chosen, best = cands[0], None
            for k, (a, dx, dy) in enumerate(cands):
                x0 = mx + dx if a == "start" else mx + dx - w if a == "end" else mx + dx - w / 2
                box = (x0, my + dy - 11, x0 + w, my + dy + 3)
                if box[0] >= left + 1 and box[2] <= right - 1 and box[1] >= top and box[3] <= bottom and not any(box[0] < o[2] + 3 and o[0] < box[2] + 3 and box[1] < o[3] and o[1] < box[3] for o in placed):
                    touches = sum(1 for cx, cy in curve if box[0] - 1 < cx < box[2] + 1 and box[1] - 1 < cy < box[3] + 1)
                    if best is None or touches < best:  # the first candidate that is clear of the curve, else the one that touches it least
                        best, chosen = touches, (a, dx, dy)
                    if touches == 0:
                        break
            a, dx, dy = chosen
            x0 = mx + dx if a == "start" else mx + dx - w if a == "end" else mx + dx - w / 2
            box = (x0, my + dy - 11, x0 + w, my + dy + 3)
            placed.append(box)
            gx, gy = max(box[0] - mx, 0, mx - box[2]), max(box[1] - my, 0, my - box[3])
            if m.get("dot", True) and (gx * gx + gy * gy) ** 0.5 > NEAR_PX:   # a label that had to go far from its dot is joined to it by a thin line
                qx, qy = min(max(mx, box[0]), box[2]), min(max(my, box[1]), box[3])
                out.append(f'<path class="leader" data-m="{_n(left)}-{_n(top)}-{mi}" d="M{_n(mx)} {_n(my)} L{_n(qx)} {_n(qy)}" fill="none" stroke="var(--text-3)" stroke-width="1"/>')
            out.append(f'<g fill="currentColor" stroke="none" data-label="{_n(left)}-{_n(top)}-{mi}">{_text(mx + dx, my + dy, m["text"], a)}</g>')
    legend = [s for s in p["series"] if s.get("legend", True) and s.get("label")]
    if len(legend) > 1 or (legend and p.get("legend")):
        lx = left + 8 if p.get("legend") == "tl" else right - 8
        for i, s in enumerate(legend):
            y = top + 13 + i * 15
            d = DASH[s.get("style", "solid")]
            x0, x1 = (lx, lx + 18) if p.get("legend") == "tl" else (lx - 18, lx)
            out.append(f'<path d="M{_n(x0)} {_n(y - 4)} H{_n(x1)}" fill="none" stroke="{TONES[s.get("tone", 0) % 4]}" stroke-width="1.8"' + (f' stroke-dasharray="{d}"' if d else "") + "/>")
            out.append(f'<g fill="currentColor" stroke="none">{_text(x1 + 4 if p.get("legend") == "tl" else x0 - 4, y, s["label"], "start" if p.get("legend") == "tl" else "end")}</g>')


def _wrap(alt, height, body) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {_n(height)}" fill="none" stroke="currentColor" stroke-width="1.5">'
            f'<title>{escape(alt)}</title>{"".join(body)}</svg>')


def render(chart) -> str:
    if chart.get("kind") == "3d":
        return render_3d(chart)
    panels, row = chart["panels"], chart.get("layout") == "row"
    out, left, right = [], 50, WIDTH - 12
    if row:
        n, gap = len(panels), 56
        w = (right - left - gap * (n - 1)) / n
        for i, p in enumerate(panels):
            x0 = left + i * (w + gap)
            _panel(p, chart["x"], (x0, 22 if p.get("title") else 10, x0 + w, 160), True, out, f"{chart.get('id', 'c')}-{i}", chart.get("equal", False))
            if p.get("title"):
                out.append(f'<g fill="currentColor" stroke="none">{_text(x0 + w / 2, 14, p["title"], "middle")}</g>')
        return _wrap(chart["alt"], 200, out)
    h, y = chart.get("panel_height", 130), 10
    for i, p in enumerate(panels):
        _panel(p, chart["x"], (left, y, right, y + h), i == len(panels) - 1, out, f"{chart.get('id', 'c')}-{i}", chart.get("equal", False))
        y += h + (22 if i < len(panels) - 1 else 0)
    return _wrap(chart["alt"], y + 36, out)


def render_3d(c) -> str:
    """An oblique projection (X right, Y up, Z away and to the right), three axes with their ticks, polylines and dots. Ranges are in the data's own units."""
    xr, yr, zr = c["x"], c["y"], c["z"]
    ox, oy, w, hgt, depth, ang = 58, 220, 165, 120, 100, math.radians(32)

    def proj(x, y, z):
        u, v, t = (x - xr["lo"]) / (xr["hi"] - xr["lo"]), (y - yr["lo"]) / (yr["hi"] - yr["lo"]), (z - zr["lo"]) / (zr["hi"] - zr["lo"])
        return ox + u * w + t * depth * math.cos(ang), oy - v * hgt - t * depth * math.sin(ang)

    out = ['<g stroke="var(--text-3)" stroke-width="1">']
    a, b = proj(xr["lo"], yr["lo"], zr["lo"]), proj(xr["hi"], yr["lo"], zr["lo"])
    cz = proj(xr["lo"], yr["lo"], zr["hi"])
    d = proj(xr["hi"], yr["lo"], zr["hi"])
    e = proj(xr["lo"], yr["hi"], zr["lo"])
    out.append(f'<path d="M{_n(a[0])} {_n(a[1])} L{_n(b[0])} {_n(b[1])} L{_n(d[0])} {_n(d[1])} L{_n(cz[0])} {_n(cz[1])} Z" fill="var(--surface-section)"/>')
    out.append(f'<path d="M{_n(a[0])} {_n(a[1])} L{_n(e[0])} {_n(e[1])}"/>')
    out.append("</g>")
    out.append('<g fill="var(--text-2)" stroke="none">')
    for t in xr["ticks"]:
        p = proj(t, yr["lo"], zr["lo"])
        out.append(_text(p[0], p[1] + 13, fmt(t), "middle"))
    for t in (t for t in zr["ticks"] if t != zr["lo"]):
        p = proj(xr["hi"], yr["lo"], t)
        out.append(_text(p[0] + 6, p[1] + 4, fmt(t)))
    for t in (t for t in yr["ticks"] if t != yr["lo"]):
        p = proj(xr["lo"], t, zr["lo"])
        out.append(_text(p[0] - 5, p[1] + 4, fmt(t), "end"))
    out.append("</g>")
    mx, mz = proj((xr["lo"] + xr["hi"]) / 2, yr["lo"], zr["lo"]), proj(xr["hi"], yr["lo"], (zr["lo"] + zr["hi"]) / 2)
    ya_ = proj(xr["lo"], yr["hi"], zr["lo"])
    out.append(f'<g fill="currentColor" stroke="none">{_text(mx[0], mx[1] + 28, f"{xr["label"]} ({xr["unit"]})", "middle")}{_text(d[0] + 28, d[1] - 10, f"{zr["label"]} ({zr["unit"]})", "end")}'
               f'{_text(ya_[0] - 4, ya_[1] - 6, f"{yr["label"]} ({yr["unit"]})", "start")}</g>')
    for ln in c.get("lines", []):
        dd = DASH[ln.get("style", "solid")]
        pts = [proj(*p) for p in ln["points"]]
        out.append(f'<path d="{" ".join(("M" if i == 0 else "L") + f"{_n(x)} {_n(y)}" for i, (x, y) in enumerate(pts))}" fill="none" stroke="{TONES[ln.get("tone", 0) % 4]}" stroke-width="1.8"'
                   + (f' stroke-dasharray="{dd}"' if dd else "") + "/>")
    for dset in c.get("dots", []):
        r = dset.get("r", 3)
        out.append(f'<g fill="{TONES[dset.get("tone", 0) % 4]}" stroke="none">' + "".join(f'<circle cx="{_n(x)}" cy="{_n(y)}" r="{_q(r)}"/>' for x, y in (proj(*p) for p in dset["points"])) + "</g>")
    for m in c.get("marks", []):
        p = proj(*m["at"])
        out.append(f'<g fill="currentColor" stroke="none">{_text(p[0] + m.get("dx", 6), p[1] + m.get("dy", -6), m["text"], m.get("anchor", "start"))}</g>')
    return _wrap(c["alt"], 262, out)
