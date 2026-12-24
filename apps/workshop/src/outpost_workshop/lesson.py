"""Lessons (RFC-0049 section 3): `lessons/<id>/lesson.json`, its level files, `lessons/constants.json`; the evaluator of their formulas and the lint of section 3.3.

Standard library only. An expression is parsed with `ast` and walked by the code below, never passed to `eval`: only numbers, names of inputs and formulas,
`+ - * / **` and the calls in FUNCS exist. Every number carries a dimension and a scale (the base units per one of its own unit), so the unit of a formula is
derived from its inputs and checked against the one it declares, and its value is converted to that unit.
"""
import ast
import math
import re
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from typing import NamedTuple

from . import _check as c

LESSON_VERSION = 1
CONSTANTS_VERSION = 1
LEVELS = ("basics", "geometry", "uncertainty", "3d")
AGREE = ("fact_precision", "implication")  # section 3.4: a check agrees or disagrees by the fact's figures, or only states what a fact implies
COMPARE_INPUTS = ("distance", "disparity_error", "reading")  # the assumed inputs a comparison sets, the same for every sensor
COMPARE_FORMULAS = ("focal", "disparity", "error", "depth")  # the formulas it reads
RESERVED_SLOTS = ("sources",)  # a slot the page fills with the lesson's sources list (check 8), never an input or a formula
SOURCES = ("fact", "calibration", "stream", "live", "constant", "assumed")
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
LEVEL_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.md$")
SLOT = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")

BASE = ("m", "s", "px", "rad")
ZERO = (Fraction(0),) * len(BASE)
RAD = (Fraction(0), Fraction(0), Fraction(0), Fraction(1))


def _dim(**exp) -> tuple:
    return tuple(Fraction(exp.get(b, 0)) for b in BASE)


# unit -> (dimension over BASE, base units per one of it). A unit the table lacks refuses the lesson.
_UNITS = {
    "1": (ZERO, 1.0), "%": (ZERO, 0.01),
    "m": (_dim(m=1), 1.0), "cm": (_dim(m=1), 1e-2), "mm": (_dim(m=1), 1e-3), "um": (_dim(m=1), 1e-6), "nm": (_dim(m=1), 1e-9), "km": (_dim(m=1), 1e3),
    "s": (_dim(s=1), 1.0), "ms": (_dim(s=1), 1e-3), "us": (_dim(s=1), 1e-6), "ns": (_dim(s=1), 1e-9), "ps": (_dim(s=1), 1e-12),
    "Hz": (_dim(s=-1), 1.0), "kHz": (_dim(s=-1), 1e3), "MHz": (_dim(s=-1), 1e6),
    "TOPS": (_dim(s=-1), 1e12),  # tera operations per second, the maker's rating of a neural engine; a rate like Hz
    "px": (_dim(px=1), 1.0),
    "rad": (RAD, 1.0), "deg": (RAD, math.pi / 180),
    "m/s": (_dim(m=1, s=-1), 1.0), "cm/s": (_dim(m=1, s=-1), 1e-2), "mm/s": (_dim(m=1, s=-1), 1e-3),
    "rad/s": (_dim(rad=1, s=-1), 1.0), "deg/s": (_dim(rad=1, s=-1), math.pi / 180), "deg/min": (_dim(rad=1, s=-1), math.pi / 180 / 60),
    "m/s2": (_dim(m=1, s=-2), 1.0), "g": (_dim(m=1, s=-2), 9.80665),  # g: the standard acceleration of gravity, exact by definition (constants.json holds its source)
}
UNIT_TOKENS = tuple(u for u in _UNITS if u != "1")


# ---- maths and figures (RFC-0049 amendment of 2026-12-23) ----

FIGURE = re.compile(r"^:::figure[ \t]+(\S+)[ \t]*\n(.*?)^:::[ \t]*$", re.M | re.S)
FIGURE_OPEN = re.compile(r"^:::figure\b", re.M)
CHART = re.compile(r"^:::chart[ \t]+([a-z0-9-]+)[ \t]*\n(.*?)^:::[ \t]*$", re.M | re.S)
CHART_OPEN = re.compile(r"^:::chart\b", re.M)
PLAIN_COLOUR = re.compile(r"^(?:none|currentColor|inherit|transparent|context-fill|context-stroke|url\(#[\w-]+\)|var\(--[\w-]+(?:\s*,\s*[^()]*)?\))$")
COLOUR_PROPS = ("fill", "stroke", "color", "stop-color", "flood-color", "lighting-color", "background", "background-color")


def figure_blocks(md) -> list:
    """[(path, body)] of the `:::figure PATH` ... `:::` blocks of a level's Markdown: the SVG's path in the lesson's folder and the caption text."""
    return [(m.group(1), m.group(2)) for m in FIGURE.finditer(md)]


CHART_ID = re.compile(r"^[a-z0-9-]+$")
ANCHORS = ("start", "middle", "end")


def _chart_attribute_problems(spec) -> list:
    """What a chart's data may put into an SVG attribute: an `anchor` is `start`, `middle` or `end`; an `r` is a number (the builder quotes both, so this is for the author to be told)."""
    out = []

    def walk(node, path):
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "anchor" and v not in ANCHORS:
                    out.append(f"{path}.anchor is {v!r}: it must be one of {', '.join(ANCHORS)}")
                elif k == "r" and not (isinstance(v, (int, float)) and not isinstance(v, bool)):
                    out.append(f"{path}.r (a dot's radius) is {v!r}: it must be a number")
                walk(v, f"{path}.{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{path}[{i}]")

    walk(spec, "")
    return out


def chart_blocks(md) -> list:
    """[(name, body)] of the `:::chart NAME` ... `:::` blocks of a level's Markdown: a chart of the lesson's `charts`, and its caption."""
    return [(m.group(1), m.group(2)) for m in CHART.finditer(md)]


def math_spans(text) -> tuple:
    """([(kind, tex, position)], [(position, problem)]) of a level's maths: `$...$` inline (one paragraph at most) and `$$...$$` display (it may span lines); `\\$` is a dollar sign.
    A delimiter that is never closed is a problem."""
    spans, bad, i, n = [], [], 0, len(text)

    def close(start, delim, paragraph):
        j = start
        while j < n:
            if text[j] == "\\":
                j += 2
                continue
            if text.startswith(delim, j):
                return j
            if paragraph and text[j] == "\n" and re.match(r"[ \t]*\n", text[j + 1:]):
                return -1
            j += 1
        return -1

    while i < n:
        if text[i] == "\\":
            i += 2
        elif text.startswith("$$", i):
            j = close(i + 2, "$$", False)
            if j < 0:
                bad.append((i, "a `$$` that opens a display formula is never closed"))
                i += 2
            else:
                spans.append(("display", text[i + 2:j], i))
                i = j + 2
        elif text[i] == "$":
            j = close(i + 1, "$", True)
            if j < 0:
                bad.append((i, "a `$` that opens an inline formula is not closed in its paragraph"))
                i += 1
            else:
                spans.append(("inline", text[i + 1:j], i))
                i = j + 1
        else:
            i += 1
    return spans, bad


def _svg_problems(svg, known) -> list:
    """What is wrong with a figure's SVG: it must parse, have a `viewBox`, hold no script, handler, outside address or colour of its own (the page's colours and
    `currentColor` only), and each `data-value` must name an input or a formula. A number with a unit typed into its text is refused: `data-value` fills it."""
    try:
        root = ET.fromstring(svg)
    except ET.ParseError as e:
        return [f"is not well-formed XML ({e})"]
    out = []
    local = lambda t: t.rsplit("}", 1)[-1]  # noqa: E731
    if local(root.tag) != "svg":
        return ["is not an <svg> document"]
    if not root.get("viewBox"):
        out.append("has no viewBox (a figure scales with its column)")
    for el in root.iter():
        tag = local(el.tag)
        if tag in ("script", "foreignObject", "iframe", "object", "embed"):
            out.append(f"holds <{tag}>")
        if tag == "style" and (re.search(r"@import|url\(\s*[\"']?(?!#)", el.text or "") or _style_colour(el.text or "")):
            out.append("a <style> imports an address or sets a colour of its own")
        for k, v in el.attrib.items():
            k = local(k)
            if k.lower().startswith("on"):
                out.append(f"<{tag}> has the handler {k}")
            elif k == "href" and not v.startswith("#"):
                out.append(f"<{tag}> links to {v!r}: only an address inside the figure is allowed")
            elif k in COLOUR_PROPS and not PLAIN_COLOUR.match(v.strip()):
                out.append(f"<{tag}> {k}={v!r} is a colour of its own: use currentColor or a var(--token)")
            elif k == "style" and _style_colour(v):
                out.append(f"<{tag}> style sets a colour of its own: use currentColor or a var(--token)")
            elif k == "data-value" and v not in known:
                out.append(f"data-value={v!r} names no input or formula")
        if tag in ("text", "tspan") and not el.get("data-value"):
            for m in _unit_number().finditer(el.text or ""):
                out.append(f"the text {m.group(0)!r} types a number with a unit: put the value in with data-value")
    return list(dict.fromkeys(out))


def _unit_number():
    return re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)[  ]?(?:" + "|".join(re.escape(u) for u in sorted((*UNIT_TOKENS, "°C"), key=len, reverse=True)) + r")(?![\w])")


def _style_colour(css) -> bool:
    for prop, val in re.findall(r"([\w-]+)\s*:\s*([^;}]+)", css):
        if prop.strip() in COLOUR_PROPS and not PLAIN_COLOUR.match(val.strip()):
            return True
    return False


class LessonError(ValueError):
    pass


def unit(name) -> tuple:
    """(dimension, scale) of a unit in the table."""
    try:
        return _UNITS[name]
    except (KeyError, TypeError):
        raise LessonError(f"unit {name!r} is not in the unit table ({', '.join(sorted(_UNITS))})") from None


def convert(value, from_unit, to_unit):
    (d1, s1), (d2, s2) = unit(from_unit), unit(to_unit)
    if d1 != d2:
        raise LessonError(f"{from_unit!r} cannot be converted to {to_unit!r}: they measure different things")
    return value * s1 / s2


def show_dim(dim) -> str:
    parts = [f"{b}^{e}" if e != 1 else b for b, e in zip(BASE, dim) if e != 0]
    return " ".join(parts) or "dimensionless"


class Q(NamedTuple):
    """A number with its dimension and scale; `value` None when only the units are being derived."""
    value: float | None
    dim: tuple
    scale: float


def _v(fn, *qs):
    return None if any(q.value is None for q in qs) else fn(*(q.value for q in qs))


# ---- the evaluator ----

def _parse(expr):
    if not isinstance(expr, str) or not expr.strip():
        raise LessonError(f"an expression must be a non-empty string, not {expr!r}")
    try:
        return ast.parse(expr.strip(), mode="eval").body
    except SyntaxError as e:
        raise LessonError(f"expression {expr!r} is not valid: {e.msg}") from None


def names_of(expr) -> set:
    """The names an expression uses (not the functions it calls); raises LessonError for syntax the evaluator refuses."""
    names = set()

    def walk(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            walk(node.operand)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
            walk(node.left)
            walk(node.right)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCS and not node.keywords:
            for a in node.args:
                walk(a)
        else:
            raise LessonError(f"{type(node).__name__} is not allowed in an expression (numbers, names, + - * / ** and {', '.join(FUNCS)} only)")

    walk(_parse(expr))
    return names


def evaluate(expr, env) -> Q:
    """The value of `expr` over `env` ({name: Q}); LessonError for any syntax or unit the evaluator does not allow."""
    try:
        return _walk(_parse(expr), env)
    except (ZeroDivisionError, OverflowError, ValueError) as e:
        if isinstance(e, LessonError):
            raise
        raise LessonError(f"expression {expr!r} cannot be computed: {e}") from None


def _literal(node):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _literal(node.operand)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    raise LessonError("an exponent must be a number, written out")


def _same_dim(a, b, verb):
    if a.dim != b.dim:
        raise LessonError(f"cannot {verb} {show_dim(a.dim)} and {show_dim(b.dim)}")


def _need_angle(q, fn):
    if q.dim != RAD:
        raise LessonError(f"{fn} takes an angle (rad or deg), not {show_dim(q.dim)}")


def _call(name, args):
    n = len(args)
    if name in ("min", "max"):
        if n < 2:
            raise LessonError(f"{name} takes two or more arguments")
        for q in args[1:]:
            _same_dim(args[0], q, "compare")
        pick = min if name == "min" else max
        s0 = args[0].scale
        return Q(_v(lambda *vs: pick(vs), *[Q(None if q.value is None else q.value * q.scale / s0, q.dim, s0) for q in args]), args[0].dim, s0)
    if n != 1:
        raise LessonError(f"{name} takes one argument")
    q = args[0]
    if name == "abs":
        return Q(_v(abs, q), q.dim, q.scale)
    if name == "sqrt":
        return Q(_v(math.sqrt, q), tuple(e / 2 for e in q.dim), math.sqrt(q.scale))
    if name == "tan":
        _need_angle(q, name)
        return Q(_v(lambda v: math.tan(v * q.scale), q), ZERO, 1.0)
    if name == "atan":
        if q.dim != ZERO:
            raise LessonError(f"atan takes a number without a unit, not {show_dim(q.dim)}")
        return Q(_v(lambda v: math.atan(v * q.scale), q), RAD, 1.0)
    if name == "radians":
        _need_angle(q, name)
        return Q(_v(lambda v: v * q.scale, q), RAD, 1.0)
    _need_angle(q, name)  # degrees
    return Q(_v(lambda v: math.degrees(v * q.scale), q), RAD, math.pi / 180)


FUNCS = ("sqrt", "tan", "atan", "radians", "degrees", "abs", "min", "max")


def _walk(node, env) -> Q:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Q(float(node.value), ZERO, 1.0)
    if isinstance(node, ast.Name):
        if node.id not in env:
            raise LessonError(f"{node.id!r} is not an input or a formula of the lesson")
        return env[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        q = _walk(node.operand, env)
        return Q(_v((lambda v: -v) if isinstance(node.op, ast.USub) else (lambda v: v), q), q.dim, q.scale)
    if isinstance(node, ast.BinOp):
        op = node.op
        if isinstance(op, ast.Pow):
            e = Fraction(str(_literal(node.right)))
            a = _walk(node.left, env)
            return Q(_v(lambda v: _real(v ** float(e)), a), tuple(x * e for x in a.dim), a.scale ** float(e))
        if isinstance(op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            a, b = _walk(node.left, env), _walk(node.right, env)
            if isinstance(op, (ast.Add, ast.Sub)):
                _same_dim(a, b, "add" if isinstance(op, ast.Add) else "subtract")
                k = b.scale / a.scale
                f = (lambda x, y: x + y * k) if isinstance(op, ast.Add) else (lambda x, y: x - y * k)
                return Q(_v(f, a, b), a.dim, a.scale)
            if isinstance(op, ast.Mult):
                return Q(_v(lambda x, y: x * y, a, b), tuple(x + y for x, y in zip(a.dim, b.dim)), a.scale * b.scale)
            return Q(_v(lambda x, y: x / y, a, b), tuple(x - y for x, y in zip(a.dim, b.dim)), a.scale / b.scale)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCS and not node.keywords:
        return _call(node.func.id, [_walk(a, env) for a in node.args])
    raise LessonError(f"{type(node).__name__} is not allowed in an expression (numbers, names, + - * / ** and {', '.join(FUNCS)} only)")


def _real(v):
    if isinstance(v, complex):
        raise ValueError("the result is not a real number")
    return v


# ---- the files ----

def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _number(v, where):
    if not _is_num(v):
        raise LessonError(f"{where} must be a number, not {v!r}")


def _wrap(fn, *a):
    try:
        return fn(*a)
    except LessonError:
        raise
    except ValueError as e:
        raise LessonError(str(e)) from None


def load_constants(path) -> dict:
    """{key: constant}, each with `value`, `unit`, `source` (https), `quote` and `read_at` (RFC-0049 section 3.2)."""
    import json
    path = Path(path)
    try:
        raw = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as e:
        raise LessonError(f"{path}: {e}") from None
    _wrap(c.obj, raw, str(path), ("constants_version", "constants"))
    if raw["constants_version"] != CONSTANTS_VERSION or isinstance(raw["constants_version"], bool):
        raise LessonError(f"{path}: constants_version is {raw['constants_version']!r}; this reader reads {CONSTANTS_VERSION}")
    out = raw["constants"]
    if not isinstance(out, dict) or not out:
        raise LessonError(f"{path}: constants must be an object of at least one constant")
    for key, k in out.items():
        where = f"{path}: constants.{key}"
        if not NAME.match(key):
            raise LessonError(f"{where}: the key must be a name of letters, digits and underscores")
        _wrap(c.obj, k, where, ("value", "unit", "source", "quote", "read_at"), ("conditions", "locator"))
        _number(k["value"], f"{where}.value")
        unit(k["unit"])
        for f in ("quote", "source"):
            _wrap(c.text, k[f], f"{where}.{f}")
        if not k["source"].startswith("https://"):
            raise LessonError(f"{where}.source must be an https link")
        _wrap(c.date, k["read_at"], f"{where}.read_at")
    return out


def load_order(path) -> list:
    """The lesson ids of `lessons/order.json` (`{"order": [id, ...]}`), the order the Learn list follows (RFC-0049 section 3.4); LessonError if it cannot be read."""
    import json
    path = Path(path)
    try:
        raw = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as e:
        raise LessonError(f"{path}: {e}") from None
    _wrap(c.obj, raw, str(path), ("order",))
    ids = raw["order"]
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        raise LessonError(f"{path}: order must be a list of lesson ids")
    for i in sorted({i for i in ids if ids.count(i) > 1}):
        raise LessonError(f"{path}: the lesson {i!r} is named twice")
    return ids


def _spec(name, s, where):
    _wrap(c.obj, s, where, ("from",), ("unit", "key", "term", "path", "scale", "abs", "name", "value", "why", "unit_source", "keys", "sensors", "tex"))
    src = s["from"]
    if src not in SOURCES:
        raise LessonError(f"{where}.from is {src!r}; it is one of {', '.join(SOURCES)}")
    need = {"fact": ("unit",), "calibration": ("path", "unit"), "stream": ("name", "unit"), "live": ("name", "unit"), "constant": ("key",),
            "assumed": ("value", "unit", "why")}[src]
    allowed = {"fact": ("key", "term", "unit_source", "keys"), "calibration": ("scale", "abs"), "stream": (), "live": (), "constant": (), "assumed": ()}[src]
    for k in need:
        if k not in s:
            raise LessonError(f"{where}: {k} is required for from {src!r}")
    for k in s:
        if k != "from" and k not in need and k not in allowed and k not in ("unit", "sensors", "tex"):
            raise LessonError(f"{where}: {k} does not belong to from {src!r}")
    if src == "fact" and (("key" in s) == ("term" in s)):
        raise LessonError(f"{where}: a fact input names its fact by `key` or by `term`, one of them")
    for k in ("key", "term", "path", "name", "why", "unit", "tex"):
        if k in s:
            _wrap(c.text, s[k], f"{where}.{k}")
    if "keys" in s:  # the fact this input is for a sensor whose page names it otherwise (RFC-0049 L-6: the D435f's field of view is not the OAK's)
        if not isinstance(s["keys"], dict) or not s["keys"]:
            raise LessonError(f"{where}.keys must be an object of sensor ids and fact names")
        for sid, key in s["keys"].items():
            if not ID.match(sid):
                raise LessonError(f"{where}.keys: {sid!r} is not a sensor id")
            _wrap(c.text, key, f"{where}.keys.{sid}")
    if "sensors" in s:
        if not isinstance(s["sensors"], list) or not s["sensors"] or not all(isinstance(i, str) and ID.match(i) for i in s["sensors"]):
            raise LessonError(f"{where}.sensors must list one or more sensor ids")
    for k in ("scale", "value"):
        if k in s:
            _number(s[k], f"{where}.{k}")
    if "abs" in s:
        _wrap(c.flag, s["abs"], f"{where}.abs")
    if "unit_source" in s:
        u = s["unit_source"]
        _wrap(c.obj, u, f"{where}.unit_source", ("from", "path"), ("scale", "abs"))
        if u["from"] != "calibration":
            raise LessonError(f"{where}.unit_source.from must be 'calibration'")
        _wrap(c.text, u["path"], f"{where}.unit_source.path")
        if "scale" in u:
            _number(u["scale"], f"{where}.unit_source.scale")
        if "abs" in u:
            _wrap(c.flag, u["abs"], f"{where}.unit_source.abs")


def _depth_view(dv, sensors, where):
    """`depth_view` (the unit page's depth view): by sensor id, where a stereo sensor's page names the maker's near and far limits of its useful range (`key` of a fact, `index` into
    a fact that is a list) and, when the unit's saved calibration can give them, where in it the focal length, its image width and the baseline are."""
    if not isinstance(dv, dict) or not dv:
        raise LessonError(f"{where} must be an object of sensor ids")
    for sid, v in dv.items():
        sw = f"{where}.{sid}"
        if sid not in sensors:
            raise LessonError(f"{sw}: {sid!r} is not a sensor the lesson covers")
        _wrap(c.obj, v, sw, ("near",), ("far", "calibration"))
        for end in ("near", "far"):
            if end in v:
                _wrap(c.obj, v[end], f"{sw}.{end}", ("key", "unit"), ("index",))
                _wrap(c.text, v[end]["key"], f"{sw}.{end}.key")
                unit(v[end]["unit"])
                if "index" in v[end] and not (isinstance(v[end]["index"], int) and not isinstance(v[end]["index"], bool) and v[end]["index"] >= 0):
                    raise LessonError(f"{sw}.{end}.index must be a whole number from 0")
        if "calibration" in v:
            cw = f"{sw}.calibration"
            _wrap(c.obj, v["calibration"], cw, ("focal_px", "width_px", "baseline"))
            _wrap(c.text, v["calibration"]["focal_px"], f"{cw}.focal_px")
            _wrap(c.text, v["calibration"]["width_px"], f"{cw}.width_px")
            _wrap(c.obj, v["calibration"]["baseline"], f"{cw}.baseline", ("path",), ("scale", "abs"))
            _wrap(c.text, v["calibration"]["baseline"]["path"], f"{cw}.baseline.path")
            if "scale" in v["calibration"]["baseline"]:
                _number(v["calibration"]["baseline"]["scale"], f"{cw}.baseline.scale")
            if "abs" in v["calibration"]["baseline"]:
                _wrap(c.flag, v["calibration"]["baseline"]["abs"], f"{cw}.baseline.abs")


def load_lesson(folder) -> dict:
    """`lesson.json` of a lesson folder, its shape checked (LessonError naming the path of what is wrong). Whether its facts, units, slots and examples
    hold is `lint`."""
    import json
    folder = Path(folder)
    path = folder / "lesson.json"
    try:
        raw = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as e:
        raise LessonError(f"{path}: {e}") from None
    w = str(path)
    _wrap(c.obj, raw, w, ("lesson_version", "id", "title", "sensors", "levels", "inputs", "formulas", "examples", "checks"), ("sources", "compare", "charts", "further_reading", "depth_view"))
    if raw["lesson_version"] != LESSON_VERSION or isinstance(raw["lesson_version"], bool):
        raise LessonError(f"{w}.lesson_version is {raw['lesson_version']!r}; this reader reads version {LESSON_VERSION} only")
    if not (isinstance(raw["id"], str) and ID.match(raw["id"])):
        raise LessonError(f"{w}.id must be lower-case letters, digits and hyphens, not {raw['id']!r}")
    if raw["id"] != folder.name:
        raise LessonError(f"{w}.id is {raw['id']!r}, the folder is {folder.name!r}")
    _wrap(c.text, raw["title"], f"{w}.title")
    _wrap(c.array, raw["sensors"], f"{w}.sensors")
    if not raw["sensors"] or not all(isinstance(s, str) and ID.match(s) for s in raw["sensors"]):
        raise LessonError(f"{w}.sensors must list one or more sensor ids")
    _wrap(c.array, raw["levels"], f"{w}.levels")
    seen = set()
    for i, lv in enumerate(raw["levels"]):
        lw = f"{w}.levels[{i}]"
        _wrap(c.obj, lv, lw, ("id", "title", "file"))
        if lv["id"] not in LEVELS:
            raise LessonError(f"{lw}.id is {lv['id']!r}; a level is one of {', '.join(LEVELS)}")
        if lv["id"] in seen:
            raise LessonError(f"{lw}.id {lv['id']!r} is given twice")
        seen.add(lv["id"])
        _wrap(c.text, lv["title"], f"{lw}.title")
        if not (isinstance(lv["file"], str) and LEVEL_FILE.match(lv["file"])):
            raise LessonError(f"{lw}.file must be the name of a Markdown file in the lesson's folder, not {lv['file']!r}")
        if not (folder / lv["file"]).is_file():
            raise LessonError(f"{lw}.file: {folder / lv['file']} is not a file")
    if not raw["levels"]:
        raise LessonError(f"{w}.levels must name at least one level")
    inputs, formulas = raw["inputs"], raw["formulas"]
    if not isinstance(inputs, dict) or not isinstance(formulas, dict):
        raise LessonError(f"{w}: inputs and formulas must be objects")
    for name in (*inputs, *formulas):
        if not NAME.match(name) or name in FUNCS or name in RESERVED_SLOTS:
            raise LessonError(f"{w}: {name!r} cannot name an input or a formula (a name of letters, digits and underscores, not a function or a reserved slot)")
    if set(inputs) & set(formulas):
        raise LessonError(f"{w}: {sorted(set(inputs) & set(formulas))} names an input and a formula")
    for name, s in inputs.items():
        _spec(name, s, f"{w}.inputs.{name}")
    for name, f in formulas.items():
        _wrap(c.obj, f, f"{w}.formulas.{name}", ("expr", "unit"), ("tex",))
        if "tex" in f:
            _wrap(c.text, f["tex"], f"{w}.formulas.{name}.tex")
        _wrap(c.text, f["expr"], f"{w}.formulas.{name}.expr")
        _wrap(c.text, f["unit"], f"{w}.formulas.{name}.unit")
    _wrap(c.array, raw["examples"], f"{w}.examples")
    for i, ex in enumerate(raw["examples"]):
        ew = f"{w}.examples[{i}]"
        _wrap(c.obj, ex, ew, ("given", "expect", "tolerance"))
        for part in ("given", "expect"):
            if not isinstance(ex[part], dict) or (part == "expect" and not ex[part]):
                raise LessonError(f"{ew}.{part} must be an object of names and numbers")
            for k, v in ex[part].items():
                _number(v, f"{ew}.{part}.{k}")
        _number(ex["tolerance"], f"{ew}.tolerance")
        if ex["tolerance"] <= 0:
            raise LessonError(f"{ew}.tolerance must be above 0")
    if "sources" in raw:
        _wrap(c.array, raw["sources"], f"{w}.sources")
        for i, src in enumerate(raw["sources"]):
            sw = f"{w}.sources[{i}]"
            if not isinstance(src, dict) or len(src) != 1 or next(iter(src)) not in ("input", "text"):
                raise LessonError(f"{sw} must be an object with one field, `input` (the name of an input) or `text` (the credit of the lesson's text)")
            _wrap(c.text, next(iter(src.values())), f"{sw}.{next(iter(src))}")
    if "compare" in raw:  # section 3.4: which inputs and formulas the comparison of sensors varies and reads
        _wrap(c.obj, raw["compare"], f"{w}.compare", COMPARE_INPUTS + COMPARE_FORMULAS)
        for k in COMPARE_INPUTS + COMPARE_FORMULAS:
            _wrap(c.text, raw["compare"][k], f"{w}.compare.{k}")
        for k in COMPARE_INPUTS:
            if raw["compare"][k] not in inputs or inputs[raw["compare"][k]]["from"] != "assumed":
                raise LessonError(f"{w}.compare.{k}: {raw['compare'][k]!r} is not an assumed input of the lesson")
        for k in COMPARE_FORMULAS:
            if raw["compare"][k] not in formulas:
                raise LessonError(f"{w}.compare.{k}: {raw['compare'][k]!r} is not a formula of the lesson")
    if "depth_view" in raw:
        _depth_view(raw["depth_view"], raw["sensors"], f"{w}.depth_view")
    _wrap(c.array, raw["checks"], f"{w}.checks")
    for i, ch in enumerate(raw["checks"]):
        cw = f"{w}.checks[{i}]"
        _wrap(c.obj, ch, cw, ("sensor", "fact", "inputs", "expr", "unit", "agree"))
        for k in ("sensor", "fact", "expr", "unit"):
            _wrap(c.text, ch[k], f"{cw}.{k}")
        if ch["agree"] not in AGREE:
            raise LessonError(f"{cw}.agree is {ch['agree']!r}; it is one of {', '.join(AGREE)}")
        if not isinstance(ch["inputs"], dict):
            raise LessonError(f"{cw}.inputs must be an object")
        for name, s in ch["inputs"].items():
            if not NAME.match(name) or name in FUNCS:
                raise LessonError(f"{cw}.inputs: {name!r} cannot name an input")
            _spec(name, s, f"{cw}.inputs.{name}")
    return raw


# ---- the inputs ----

def sensor_pages(sensors_dir) -> dict:
    """{id: page} of a sensors folder; a folder that is not a valid page is left out (the Workshop reports it)."""
    from . import api
    return api.load_pages(Path(sensors_dir))[0]


def find_fact(page, spec):
    """(key, fact) of the page's fact a `fact` input names, by key or by vocabulary term."""
    facts = page["facts"]
    named = spec.get("keys", {}).get(page["id"], spec.get("key"))
    if named is not None:
        if named not in facts:
            raise LessonError(f"sensor {page['id']!r} has no fact {named!r}")
        key = named
    else:
        keys = [k for k, f in facts.items() if f.get("term") == spec["term"]]
        if not keys:
            raise LessonError(f"sensor {page['id']!r} has no fact with the term {spec['term']!r}")
        key = keys[0]
    if not _is_num(facts[key]["value"]):
        raise LessonError(f"sensor {page['id']!r} fact {key!r} has no number ({facts[key]['value']!r})")
    return key, facts[key]


def applies(spec, sid) -> bool:
    """Whether an input is for this sensor: one with no `sensors` list is for every sensor the lesson covers."""
    return "sensors" not in spec or sid in spec["sensors"]


def for_sensor(lesson, sid) -> dict:
    """The lesson as one sensor sees it: the inputs not for it dropped, and every formula that builds on one (or on a dropped formula), and their entries in
    `sources`. A copy; the lesson is not changed."""
    inputs = {n: s for n, s in lesson["inputs"].items() if applies(s, sid)}
    gone = set(lesson["inputs"]) - set(inputs)
    formulas = dict(lesson["formulas"])
    while True:
        more = {n for n, f in formulas.items() if names_of(f["expr"]) & gone}
        if not more:
            break
        gone |= more
        formulas = {n: f for n, f in formulas.items() if n not in more}
    out = {**lesson, "inputs": inputs, "formulas": formulas}
    if "sources" in lesson:
        out["sources"] = [x for x in lesson["sources"] if x.get("input") not in gone]
    return out


BLOCK = re.compile(r"^[ \t]*<!--\s*(only:\s*([A-Za-z0-9, -]+?)|end)\s*-->[ \t]*\n?", re.M)


def select_blocks(md, sid) -> str:
    """A level's Markdown for one sensor: a block between `<!-- only: a, b -->` and `<!-- end -->` stays, its markers removed, when the sensor is one it names, and
    goes otherwise. A marker with no partner is refused."""
    out, pos, keep = [], 0, None
    for m in BLOCK.finditer(md):
        if keep is None or keep:
            out.append(md[pos:m.start()])
        pos = m.end()
        if m.group(2) is not None:
            if keep is not None:
                raise LessonError("a block `only:` opens inside another block")
            keep = sid in [x.strip() for x in m.group(2).split(",")]
        else:
            if keep is None:
                raise LessonError("`<!-- end -->` closes no block")
            if not keep and md[pos:pos + 1] == "\n":
                pos += 1  # the blank line that followed the block goes with it
            keep = None
    if keep is not None:
        raise LessonError("a block `only:` is never closed with `<!-- end -->`")
    out.append(md[pos:])
    return "".join(out)


def _walk_path(doc, path):
    cur = doc
    for seg in path.split("."):
        if isinstance(cur, dict) and seg in cur:
            cur = cur[seg]
        elif isinstance(cur, list) and cur and all(isinstance(i, (list, tuple)) and len(i) == 2 and not isinstance(i[0], (list, dict)) for i in cur):
            hit = [i[1] for i in cur if str(i[0]) == seg]  # depthai's cameraData: [socket, record] pairs, addressed by socket
            if not hit:
                raise LessonError(f"path {path!r}: no entry {seg!r}")
            cur = hit[0]
        elif isinstance(cur, list) and seg.isdigit() and int(seg) < len(cur):
            cur = cur[int(seg)]
        else:
            raise LessonError(f"path {path!r}: nothing at {seg!r}")
    if not _is_num(cur):
        raise LessonError(f"path {path!r} is not a number ({cur!r})")
    return cur


def _from_calibration(src, calibration):
    v = _walk_path(calibration, src["path"]) * src.get("scale", 1)
    return abs(v) if src.get("abs") else v


def resolve_input(name, spec, *, page=None, constants=None, calibration=None, stale=False, stream=None, live=None, unit_label=None, sha256=None) -> dict:
    """One input's value, in its own unit, with its label and evidence handle (RFC-0049 section 3.2):
    `{name, value, unit, label, evidence}`, and `nominal` when a unit's own value replaced a fact. A stale calibration is never used."""
    src = spec["from"]
    if src == "fact":
        if page is None:
            raise LessonError(f"input {name!r} needs a sensor page")
        key, f = find_fact(page, spec)
        nominal = {"kind": "fact", "sensor": page["id"], "key": key, "value": f["value"], "unit": f["unit"], "quote": f["quote"], "source": f["source"],
                   "read_at": f["read_at"]}
        if "locator" in f:
            nominal["locator"] = f["locator"]
        out = {"name": name, "value": convert(f["value"], f["unit"], spec["unit"]), "unit": spec["unit"], "label": "nominal", "evidence": nominal}
        if "unit_source" in spec and calibration is not None and not stale:
            out["nominal"] = {"value": out["value"], "unit": spec["unit"], "evidence": nominal}
            out.update(value=_from_calibration(spec["unit_source"], calibration), label="this unit",
                       evidence={"kind": "calibration", "unit": unit_label, "sha256": sha256, "path": spec["unit_source"]["path"]})
        return out
    if src == "constant":
        k = (constants or {}).get(spec["key"])
        if k is None:
            raise LessonError(f"input {name!r}: no constant {spec['key']!r} in constants.json")
        to = spec.get("unit", k["unit"])
        return {"name": name, "value": convert(k["value"], k["unit"], to), "unit": to, "label": "constant",
                "evidence": {"kind": "constant", "key": spec["key"], "source": k["source"], "quote": k["quote"], "read_at": k["read_at"]}}
    if src == "calibration":
        if calibration is None:
            raise LessonError(f"input {name!r} needs a unit's calibration file")
        return {"name": name, "value": _from_calibration(spec, calibration), "unit": spec["unit"], "label": "this unit",
                "evidence": {"kind": "calibration", "unit": unit_label, "sha256": sha256, "path": spec["path"]}}
    if src in ("stream", "live"):
        given = stream if src == "stream" else live
        if not given or spec["name"] not in given:
            raise LessonError(f"input {name!r}: the {src} gives no {spec['name']!r}")
        return {"name": name, "value": given[spec["name"]], "unit": spec["unit"], "label": "this unit" if src == "stream" else "measured",
                "evidence": {"kind": src, "name": spec["name"]}}
    return {"name": name, "value": spec["value"], "unit": spec["unit"], "label": "assumed", "evidence": {"kind": "assumed", "why": spec["why"]}}


# ---- the formulas ----

def input_unit(spec, constants=None) -> str:
    if "unit" in spec:
        return spec["unit"]
    k = (constants or {}).get(spec.get("key"))
    if k is None:
        raise LessonError(f"constant {spec.get('key')!r} is not in constants.json")
    return k["unit"]


def _order(formulas) -> list:
    """The formulas, each after the ones it uses; LessonError for a circle."""
    deps = {n: names_of(f["expr"]) & set(formulas) for n, f in formulas.items()}
    done, visiting, out = set(), [], []

    def visit(n):
        if n in done:
            return
        if n in visiting:
            raise LessonError(f"formulas use each other in a circle: {' -> '.join([*visiting[visiting.index(n):], n])}")
        visiting.append(n)
        for d in sorted(deps[n]):
            visit(d)
        visiting.pop()
        done.add(n)
        out.append(n)

    for n in formulas:
        visit(n)
    return out


def _formula(name, f, env):
    q = evaluate(f["expr"], env)
    dim, scale = unit(f["unit"])
    if q.dim != dim:
        raise LessonError(f"formula {name!r} derives {show_dim(q.dim)} from its inputs but declares {f['unit']!r} ({show_dim(dim)})")
    return Q(None if q.value is None else q.value * q.scale / scale, dim, scale)


def compute(lesson, given, constants=None) -> dict:
    """Every input and formula of the lesson, each in its declared unit. `given` is {input: value in its unit}; an input it lacks takes its constant or
    assumed value."""
    env = {}
    for name, spec in lesson["inputs"].items():
        if name in given:
            v = given[name]
        elif spec["from"] == "constant":
            v = convert(constants[spec["key"]]["value"], constants[spec["key"]]["unit"], input_unit(spec, constants)) if constants and spec["key"] in constants else None
        elif spec["from"] == "assumed":
            v = spec["value"]
        else:
            v = None
        if v is None:
            raise LessonError(f"input {name!r} is not given")
        env[name] = Q(float(v), *unit(input_unit(spec, constants)))
    out = {n: q.value for n, q in env.items()}
    for name in _order(lesson["formulas"]):
        env[name] = _formula(name, lesson["formulas"][name], env)
        out[name] = env[name].value
    return out


# ---- the lint of section 3.3 ----

class Problem(NamedTuple):
    lesson: str
    check: int  # 1 to 8 of RFC-0049 section 3.3, 9 (the maths), 10 (the figures), 11 (the charts) and 12 (the further reading) of its amendment of 2026-12-23; 0 is a lesson or constants file that cannot be read at all
    message: str

    def __str__(self):
        return f"{self.lesson}: check {self.check}: {self.message}"


def _static_env(inputs, constants, problems, lesson, where=""):
    env = {}
    for name, spec in inputs.items():
        try:
            env[name] = Q(None, *unit(input_unit(spec, constants)))
        except LessonError as e:
            if spec["from"] != "constant" or spec.get("key") in (constants or {}):
                problems.append(Problem(lesson, 2, f"{where}input {name!r}: {e}"))
    return env


def lint(lessons_dir, sensors_dir, robots_dir=None) -> list:
    """Every problem of every lesson under `lessons_dir`, as the eight checks of RFC-0049 section 3.3 find them; an empty list is a clean folder.
    The pages come from `sensors_dir`, the robots' names from `robots_dir` (default `<lessons_dir>/../robots`)."""
    lessons_dir = Path(lessons_dir)
    robots_dir = Path(robots_dir) if robots_dir is not None else lessons_dir.parent / "robots"
    pages = sensor_pages(sensors_dir) if Path(sensors_dir).is_dir() else {}
    robots = sorted(p.name for p in robots_dir.iterdir() if (p / "profile.json").is_file()) if robots_dir.is_dir() else []
    problems = []
    try:
        constants = load_constants(lessons_dir / "constants.json")
    except LessonError as e:
        constants = {}
        problems.append(Problem("constants.json", 0, str(e)))
    folders = sorted(p for p in lessons_dir.iterdir() if p.is_dir() and not p.name.startswith((".", "_")))
    for folder in folders:
        try:
            lesson = load_lesson(folder)
        except LessonError as e:
            problems.append(Problem(folder.name, 0, str(e)))
            lesson = None
        if lesson is not None:
            problems += _lint_lesson(folder, lesson, pages, constants)
        problems += _robots(folder.name, [p for p in sorted(folder.rglob("*")) if p.is_file()], robots)
    try:  # the Learn list's order is data; a lesson folder it forgets, or a name it has no folder for, is refused so a later step cannot forget it silently
        order = load_order(lessons_dir / "order.json")
        names = {f.name for f in folders}
        problems += [Problem("order.json", 0, f"names the lesson {i!r}, which has no folder in lessons/") for i in order if i not in names]
        problems += [Problem("order.json", 0, f"does not name the lesson folder {n!r}") for n in sorted(names - set(order))]
    except LessonError as e:
        problems.append(Problem("order.json", 0, str(e)))
    problems += _robots("constants.json", [lessons_dir / "constants.json"], robots)
    return problems


def _robots(label, files, robots) -> list:
    """Check 7: no lesson file mentions a robot, `profile.json` or a path under `robots/`."""
    names = [re.compile(rf"(?<![A-Za-z0-9-]){re.escape(r)}(?![A-Za-z0-9-])", re.I) for r in robots]
    out = []
    for f in files:
        try:
            text = f.read_text()
        except (OSError, UnicodeDecodeError):
            continue
        for what, hit in [("profile.json", "profile.json" in text), ("a path under robots/", "robots/" in text),
                          *[(f"the robot {r!r}", rx.search(text) is not None) for r, rx in zip(robots, names)]]:
            if hit:
                out.append(Problem(label, 7, f"{f.name} mentions {what}: a lesson holds no robot value (AGENTS.md rule 1)"))
    return out


def _lint_lesson(folder, lesson, pages, constants) -> list:
    lid = lesson["id"]
    out = []
    p = lambda n, m: out.append(Problem(lid, n, m))  # noqa: E731
    inputs, formulas = lesson["inputs"], lesson["formulas"]

    def sources(specs, sensors, where):
        """Check 1 for a set of inputs: each fact is on every named sensor's page, each constant in the file."""
        for name, spec in specs.items():
            if spec["from"] == "fact":
                for sid in sensors:
                    if sid in pages and applies(spec, sid):
                        try:
                            find_fact(pages[sid], spec)
                        except LessonError as e:
                            p(1, f"{where}input {name!r}: {e}")
            elif spec["from"] == "constant" and spec["key"] not in constants:
                p(1, f"{where}input {name!r}: no constant {spec['key']!r} in constants.json")

    # 1
    for sid in lesson["sensors"]:
        if sid not in pages:
            p(1, f"sensors: {sid!r} has no page in the sensors folder")
    sources(inputs, lesson["sensors"], "")

    # 2
    for name, spec in inputs.items():
        if spec["from"] == "fact":
            for sid in lesson["sensors"]:
                if sid in pages and applies(spec, sid):
                    try:
                        _, f = find_fact(pages[sid], spec)
                        convert(1, f["unit"], spec["unit"])
                    except LessonError as e:
                        if "table" in str(e) or "cannot be converted" in str(e):
                            p(2, f"input {name!r} on {sid!r}: {e}")
    env = _static_env(inputs, constants, out, lid)
    unknown = set(inputs) - set(env)  # an input whose unit is not known has been reported; what builds on it is not reported again
    try:
        for name in _order(formulas):
            try:
                if names_of(formulas[name]["expr"]) & unknown:
                    unknown.add(name)
                    continue
                env[name] = _formula(name, formulas[name], env)
            except LessonError as e:
                p(2, f"formula {name!r}: {e}")
    except LessonError as e:
        p(2, str(e))
    check_ok = []
    for i, ch in enumerate(lesson["checks"]):
        cenv = _static_env(ch["inputs"], constants, out, lid, f"checks[{i}] ")
        try:
            _formula(f"checks[{i}]", {"expr": ch["expr"], "unit": ch["unit"]}, cenv)
        except LessonError as e:
            p(2, f"checks[{i}]: {e}")
        sources(ch["inputs"], [ch["sensor"]], f"checks[{i}] ")
        check_ok.append(None)

    # 3
    texts = {lv["id"]: (folder / lv["file"]).read_text() for lv in lesson["levels"]}
    for lv, text in texts.items():
        for sid in lesson["sensors"]:
            try:
                select_blocks(text, sid)
            except LessonError as e:
                p(3, f"level {lv!r}: {e}")
                break
    known = set(inputs) | set(formulas)
    slotted = set()
    for lv, text in texts.items():
        for slot in SLOT.findall(text):
            if slot in known:
                slotted.add(slot)
            elif slot not in RESERVED_SLOTS:
                p(3, f"level {lv!r}: the slot {{{{{slot}}}}} names no input or formula")
    used, todo = set(), list(slotted)
    while todo:
        n = todo.pop()
        if n not in used:
            used.add(n)
            if n in formulas:
                todo += [d for d in re.findall(r"[A-Za-z_]\w*", formulas[n]["expr"]) if d in known]
    for n in sorted(known - used):
        p(3, f"{'input' if n in inputs else 'formula'} {n!r} is used by no level (no slot names it, nor a formula a slot names)")

    # 4
    allowed = [v for ex in lesson["examples"] for part in ("given", "expect") for v in ex[part].values()]
    rx = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)[  ]?(?:" + "|".join(re.escape(u) for u in sorted((*UNIT_TOKENS, "°C"), key=len, reverse=True)) + r")(?![\w])")
    for lv, text in texts.items():
        for m in rx.finditer(SLOT.sub(" ", text)):
            if not any(math.isclose(float(m.group(1)), a, rel_tol=1e-9, abs_tol=1e-12) for a in allowed):
                p(4, f"level {lv!r}: {m.group(0)!r} is a number with a unit typed into prose; make it a slot or a declared example")

    # 9
    for lv, text in texts.items():
        spans, bad = math_spans(text)
        for pos, msg in bad:
            p(9, f"level {lv!r}: {msg} (line {text.count(chr(10), 0, pos) + 1})")
        for kind, tex, pos in spans:
            if SLOT.search(tex):
                p(9, f"level {lv!r}: a {{{{slot}}}} inside the formula ${tex.strip()[:30]}...$ (line {text.count(chr(10), 0, pos) + 1}): the number goes in the prose beside it, the API's text and not the formula's")

    # 10
    named = set()
    for lv, text in texts.items():
        if len(FIGURE_OPEN.findall(text)) != len(FIGURE.findall(text)):
            p(10, f"level {lv!r}: a `:::figure` block is never closed with `:::`")
        for path, body in figure_blocks(text):
            named.add(path)
            f = (folder / path).resolve()
            if not f.is_relative_to((folder / "figures").resolve()) or f.suffix != ".svg":
                p(10, f"level {lv!r}: the figure {path!r} is not an .svg under the lesson's figures/ folder")
            elif not f.is_file():
                p(10, f"level {lv!r}: the figure {path!r} has no file")
            else:
                for msg in _svg_problems(f.read_text(), known):
                    p(10, f"figure {path!r}: {msg}")
            if not body.strip():
                p(10, f"level {lv!r}: the figure {path!r} has no caption: say what it draws and where its numbers come from")
    if (folder / "figures").is_dir():
        for f in sorted((folder / "figures").iterdir()):
            if f"figures/{f.name}" not in named:
                p(10, f"figures/{f.name} is named by no level")

    # 11
    charts_ = lesson.get("charts", {})
    used = set()
    for lv, text in texts.items():
        if len(CHART_OPEN.findall(text)) != len(CHART.findall(text)):
            p(11, f"level {lv!r}: a `:::chart` block is never closed with `:::`")
        for name, body in chart_blocks(text):
            used.add(name)
            if name not in charts_:
                p(11, f"level {lv!r}: the chart {name!r} is not in the lesson's `charts`")
            if not body.strip():
                p(11, f"level {lv!r}: the chart {name!r} has no caption: say what it draws and where its numbers come from")
    for name in sorted(set(charts_) - used):
        p(11, f"the chart {name!r} is named by no level")
    for name, spec in charts_.items():
        if not CHART_ID.match(str(name)):
            p(11, f"the chart name {name!r} must be lower-case letters, digits and hyphens ([a-z0-9-]+): it is part of an SVG id")
        for what in _chart_attribute_problems(spec):
            p(11, f"chart {name!r}: {what}")
    if not any(x.check in (1, 2) for x in out):
        from . import chartdata, lessonview
        for name in sorted(used & set(charts_)):
            for sid in lesson["sensors"]:
                mine = for_sensor(lesson, sid)
                if sid not in pages or not any(name in {n for n, _ in chart_blocks(select_blocks(t, sid))} for t in texts.values()):
                    continue
                try:
                    chartdata.svg(charts_[name], lessonview._values(lid, mine, pages[sid], constants))
                except (LessonError, KeyError, ValueError, ZeroDivisionError, TypeError) as e:
                    p(11, f"chart {name!r} for {sid!r}: {e}")

    # 12
    fr = lesson.get("further_reading")
    if not isinstance(fr, list) or not 2 <= len(fr) <= 5:
        p(12, "the lesson needs a `further_reading` list of 2 to 5 sources (RFC-0049, amendment of 2026-12-23)")
    else:
        for i, e in enumerate(fr):
            miss = [k for k in ("authors", "title", "year", "venue", "url", "covers") if not (isinstance(e.get(k), str) and e[k].strip() if k != "year" else isinstance(e.get(k), int) and 1900 <= e[k] <= 2100)]
            if miss:
                p(12, f"further_reading[{i}] lacks {', '.join(miss)} (authors, title, year, venue, url and a line on what it covers)")
            elif not re.match(r"^https://[^\s/?#]+", e["url"]):
                p(12, f"further_reading[{i}].url is not an https address")
        urls = [e.get("url") for e in fr if isinstance(e, dict)]
        for u in sorted({u for u in urls if urls.count(u) > 1}):
            p(12, f"further_reading names {u} twice")

    # 5: an example is run only over a lesson whose sources and units hold
    if not any(x.check in (1, 2) for x in out):
        for i, ex in enumerate(lesson["examples"]):
            w = f"examples[{i}]"
            extra = sorted(set(ex["given"]) - set(inputs))
            if extra:
                p(5, f"{w}: given names {extra}, which are no inputs")
                continue
            try:
                got = compute(lesson, ex["given"], constants)
            except LessonError as e:
                p(5, f"{w}: {e}")
                continue
            for k, want in ex["expect"].items():
                if k not in got:
                    p(5, f"{w}: expects {k!r}, which is no input or formula")
                    continue
                err = abs(got[k] - want) / abs(want) if want else abs(got[k])
                if not err <= ex["tolerance"]:
                    p(5, f"{w}: {k} recomputes to {got[k]:.6g}, the example says {want} (off by {err:.3g}, tolerance {ex['tolerance']})")

    # 8
    srcs = lesson.get("sources")
    if not srcs:
        p(8, "the lesson has no sources list: it must credit its text and every input it uses")
    else:
        named = [s["input"] for s in srcs if "input" in s]
        if not any("text" in s for s in srcs):
            p(8, "sources credit no text: add an entry {\"text\": ...} naming where the lesson's wording comes from")
        for n in sorted(set(named) - set(inputs)):
            p(8, f"sources names the input {n!r}, which the lesson does not have")
        for n in sorted({n for n in named if named.count(n) > 1}):
            p(8, f"sources names the input {n!r} twice")
        for n in sorted(set(inputs) - set(named)):
            p(8, f"input {n!r} has no entry in sources")

    # 6
    for i, ch in enumerate(lesson["checks"]):
        page = pages.get(ch["sensor"])
        if page is None:
            p(6, f"checks[{i}]: the sensor {ch['sensor']!r} has no page")
        elif ch["fact"] not in page["facts"]:
            p(6, f"checks[{i}]: the page of {ch['sensor']!r} has no fact {ch['fact']!r}")
        elif not _is_num(page["facts"][ch["fact"]]["value"]):
            p(6, f"checks[{i}]: the fact {ch['fact']!r} of {ch['sensor']!r} has no number to check ({page['facts'][ch['fact']]['value']!r})")
    return out
