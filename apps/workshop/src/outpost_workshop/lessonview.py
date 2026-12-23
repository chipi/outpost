"""What the lesson routes answer (RFC-0049 section 3.4): the list of lessons, one lesson rendered with nominal values, and the physics checks of a sensor's facts.

Standard library only, over `lesson.py`. Every number is computed here, in the Workshop's server, and a page draws it (ADR-0005). A value carries its label
(nominal, constant, assumed or derived) and its evidence handle, so a page can link it to where it came from.
"""
import re
from decimal import ROUND_HALF_UP, Decimal
from math import floor, isclose, log10
from pathlib import Path

from . import lesson as L

NOT_A_TEST = "This is what the figure implies in the lesson's formulas, not a test of the maker's claim."
NEEDS_A_UNIT = ("calibration", "stream", "live")  # no unit is chosen when a lesson is shown in context: step L-3 gives these a value


def read(folder) -> tuple:
    """({id: lesson}, [{lesson, reason}], constants) of a lessons folder, in `order.json`'s order (a lesson it does not name follows, by id). A lesson or an order that cannot be read is a problem and hides no other."""
    folder = Path(folder)
    problems, found = [], {}
    try:
        constants = L.load_constants(folder / "constants.json")
    except L.LessonError as e:
        constants = {}
        problems.append({"lesson": "constants.json", "reason": str(e)})
    for d in sorted(p for p in folder.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))):
        try:
            found[d.name] = L.load_lesson(d)
        except L.LessonError as e:
            problems.append({"lesson": d.name, "reason": str(e)})
    try:
        order = L.load_order(folder / "order.json")
    except L.LessonError as e:
        order = []
        problems.append({"lesson": "order.json", "reason": str(e)})
    ids = sorted(found, key=lambda i: (order.index(i) if i in order else len(order), i))
    return {i: found[i] for i in ids}, problems, constants


def sensor_ref(sid, pages) -> dict:
    """A sensor of a lesson as a page links back to it: its id, its name and the page's route relative to the Workshop's root; none of the last two without a page."""
    page = pages.get(sid)
    return {"id": sid, "name": page["name"] if page else None, "href": f"sensors/{sid}" if page else None}


def listing(lessons, pages) -> list:
    return [{"id": lid, "title": x["title"], "levels": [{"id": lv["id"], "title": lv["title"]} for lv in x["levels"]],
             "sensors": [sensor_ref(s, pages) for s in x["sensors"]]} for lid, x in lessons.items()]


# ---- numbers as text ----

def text(value, unit) -> str:
    """A number as the page shows it, in four significant figures, and its unit (none for `1`)."""
    s = f"{value:.4g}"
    if "e" in s:
        s = format(Decimal(s), "f")
    return s if unit == "1" else f"{s} {unit}"


def sig_figs(value) -> int:
    """The significant figures a fact states: 15 has two, 250 has two (trailing zeros of a whole number are not counted), 14.6 has three."""
    return max(1, len(Decimal(repr(abs(value))).normalize().as_tuple().digits))


def round_sig(x, n):
    """x to n significant figures, halves up."""
    if x == 0:
        return 0
    exp = floor(log10(abs(x))) - n + 1
    q = Decimal(repr(x)).quantize(Decimal(1).scaleb(exp), ROUND_HALF_UP)
    return int(q) if q == q.to_integral_value() and exp >= 0 else float(q)


# ---- the values of a lesson ----

def _unresolved(lid, msg):
    return L.LessonError(f"lesson {lid!r}: {msg}")


def symbol(name, spec) -> str:
    """The TeX a name is shown as in the numbers table (RFC-0049 amendment of 2026-12-23): the lesson's own `tex` when it gives one, else `uL` as u_L, `Z2` as Z_2, `Z_back` as
    Z_back and a word (`hfov`, `range_max`) upright. Notation only; no number is computed here."""
    if spec.get("tex"):
        return spec["tex"]
    head, *tail = name.split("_")
    m = re.fullmatch(r"([A-Za-z])(\d+|[A-Z])", head)
    if m:
        out = f"{m.group(1)}_{{{m.group(2)}}}"
    else:
        out = head if len(head) == 1 else f"\\mathrm{{{head}}}"
    if tail:
        out += "_{" + ",".join(f"\\mathrm{{{t}}}" for t in tail) + "}"  # one subscript: TeX refuses two in a row
    return out


def _input_entry(name, r, page, constants, spec=None) -> dict:
    ev = dict(r["evidence"])
    href = None
    if ev["kind"] == "fact":
        ev["page"] = href = f"sensors/{ev['sensor']}"
        ev["document"] = next((d["title"] for d in page["documents"] if d["url"] == ev["source"]), None)
    elif ev["kind"] == "constant":
        k = constants[ev["key"]]
        ev.update({f: k[f] for f in ("locator", "conditions") if f in k})
        href = ev["source"]
    return {"name": name, "kind": "input", "value": r["value"], "unit": r["unit"], "text": text(r["value"], r["unit"]), "label": r["label"], "evidence": ev,
            "href": href, "inputs": [], "tex": symbol(name, spec or {})}


def _working(expr, entries) -> str:
    """The expression with each name replaced by the number it stood for: `2 * range_max / c` as `2 * 250 cm / 343 m/s`."""
    def sub(m):
        e = entries.get(m.group(0))
        if e is None:
            return m.group(0)
        return f"({e['text']})" if e["value"] < 0 else e["text"]

    return re.sub(r"[A-Za-z_]\w*", sub, expr)


def _values(lid, lesson, page, constants, set_assumed=None) -> dict:
    """{name: entry} of every input and formula, nominal: the sensor page's facts, the constants and the lesson's assumed values. `set_assumed` is {input: value
    in its unit} for an assumed input a request sets (the comparison's distance); it stays `assumed`, and says it was set."""
    given, entries = {}, {}
    for name, spec in lesson["inputs"].items():
        if spec["from"] in NEEDS_A_UNIT:
            raise _unresolved(lid, f"the input {name!r} comes from a unit's {spec['from']}, which a lesson shown without a unit cannot give")
        r = L.resolve_input(name, spec, page=page, constants=constants)
        if set_assumed and name in set_assumed:
            r = {**r, "value": set_assumed[name], "evidence": {"kind": "assumed", "why": f"set by the request; the lesson's own: {r['evidence']['why']}"}}
        given[name] = r["value"]
        entries[name] = _input_entry(name, r, page, constants, spec)
    computed = L.compute(lesson, given, constants)
    for name, f in lesson["formulas"].items():
        used = [n for n in dict.fromkeys(re.findall(r"[A-Za-z_]\w*", f["expr"])) if n in L.names_of(f["expr"])]
        entries[name] = {"name": name, "kind": "formula", "value": computed[name], "unit": f["unit"], "text": text(computed[name], f["unit"]), "label": "derived",
                         "evidence": {"kind": "derived", "expr": f["expr"], "from": used}, "href": None, "inputs": [{"name": n} for n in used], "tex": symbol(name, f)}
    for e in entries.values():
        for i in e["inputs"]:
            i["label"] = entries[i["name"]]["label"]
    return entries


def _source_line(s) -> str:
    if s["kind"] == "text":
        return f"- Text: {s['text']}"
    ev = s["evidence"]
    head = f"- `{s['name']}` ({s['label']}): {s['text']}."
    if ev["kind"] == "fact":
        doc = f" {ev['document']}," if ev["document"] else ""
        loc = f" {ev['locator']}." if ev.get("locator") else ""
        return f"{head} The fact `{ev['key']}` of the sensor page `{ev['sensor']}`, read {ev['read_at']}.{loc} Source:{doc} {ev['source']}. Quote: \"{ev['quote']}\""
    if ev["kind"] == "constant":
        return f"{head} The constant `{ev['key']}` of constants.json, read {ev['read_at']}. Source: {ev['source']}. Quote: \"{ev['quote']}\""
    return f"{head} Assumed: {ev['why']}."


def _sources(lesson, entries) -> list:
    out = []
    for s in lesson.get("sources", []):
        out.append({"kind": "text", "text": s["text"]} if "text" in s else {"kind": "input", **entries[s["input"]]})
    return out


def _fill(md, slots, lid, level) -> tuple:
    """(filled Markdown, parts): the level's text cut at its slots, each slot part named so the page can link its number."""
    parts, pos = [], 0
    for m in L.SLOT.finditer(md):
        if m.group(1) not in slots:
            raise _unresolved(lid, f"level {level!r}: the slot {{{{{m.group(1)}}}}} names no input or formula")
        if m.start() > pos:
            parts.append({"text": md[pos:m.start()]})
        parts.append({"slot": m.group(1), "text": slots[m.group(1)]})
        pos = m.end()
    if pos < len(md):
        parts.append({"text": md[pos:]})
    return "".join(p["text"] for p in parts), parts


def _figures(folder, lid, levels) -> dict:
    """{path: SVG text} of every figure the levels name (RFC-0049 amendment of 2026-12-23): the lesson's own files, read here, so the page can draw them inline and take
    its colours from the page; a value in one is filled by the page from `values` (`data-value`). A path outside the lesson's figures/ folder is refused."""
    root, out = (Path(folder) / "figures").resolve(), {}
    for lv in levels:
        for path, _ in L.figure_blocks(lv["markdown"]):
            f = (Path(folder) / path).resolve()
            if not f.is_relative_to(root) or f.suffix != ".svg" or not f.is_file():
                raise _unresolved(lid, f"level {lv['id']!r}: the figure {path!r} is not a file under figures/")
            out[path] = f.read_text()
    return out


def _charts(lid, lesson, levels, entries) -> dict:
    """{name: {svg, data}} of every chart the levels name (`:::chart NAME`), drawn for this sensor's numbers by `chartdata`: the SVG for the page to inline, and the data it was drawn
    from. A chart the lesson lacks, or one this sensor's numbers cannot draw, is a LessonError."""
    from . import chartdata
    out = {}
    for lv in levels:
        for name, _ in L.chart_blocks(lv["markdown"]):
            if name in out:
                continue
            if name not in lesson.get("charts", {}):
                raise _unresolved(lid, f"level {lv['id']!r}: the chart {name!r} is not in the lesson's charts")
            try:
                data, svg = chartdata.svg(lesson["charts"][name], entries, f"{lid}-{name}")
            except (KeyError, ValueError, ZeroDivisionError, TypeError) as e:
                raise _unresolved(lid, f"chart {name!r}: {e}") from None
            out[name] = {"svg": svg, "data": data}
    return out


def render(folder, lesson, page, constants, pages) -> dict:
    """The lesson with every slot filled from `page`'s facts (RFC-0049 section 3.4): `{lesson, sensor, levels, values, sources, checks}`. LessonError when a
    fact, a constant or a slot is missing."""
    lid = lesson["id"]
    mine = L.for_sensor(lesson, page["id"])
    entries = _values(lid, mine, page, constants)
    srcs = _sources(mine, entries)
    slots = {n: e["text"] for n, e in entries.items()}
    slots["sources"] = "\n".join(_source_line(s) for s in srcs)
    levels = []
    for lv in lesson["levels"]:
        md, parts = _fill(L.select_blocks((Path(folder) / lv["file"]).read_text(), page["id"]), slots, lid, lv["id"])
        levels.append({"id": lv["id"], "title": lv["title"], "markdown": md, "parts": parts})
    return {"lesson": {"id": lid, "title": lesson["title"], "sensors": [sensor_ref(s, pages) for s in lesson["sensors"]]}, "sensor": page["id"], "levels": levels,
            "figures": _figures(folder, lid, levels), "charts": _charts(lid, mine, levels, entries), "further_reading": lesson.get("further_reading", []), "values": entries, "sources": srcs, "checks": checks(lesson, page, constants)}


# ---- the comparison of sensors ----

def _positive(v) -> bool:
    return isinstance(v, float) and v > 0 and v < float("inf")


def _missing(lesson, page) -> list:
    """What a sensor's page lacks of the facts the lesson needs: the term or key of each fact input that does not resolve."""
    out = []
    for spec in lesson["inputs"].values():
        if spec["from"] == "fact" and L.applies(spec, page["id"]):
            try:
                L.find_fact(page, spec)
            except L.LessonError:
                out.append(spec.get("term") or spec.get("keys", {}).get(page["id"]) or spec["key"])
    return out


def _shown(entries, names) -> list:
    return [{k: entries[n][k] for k in ("name", "value", "unit", "text", "label", "evidence", "href")} for n in names]


def _needs(lesson, formulas) -> set:
    """The inputs the named formulas build on, through the formulas they use."""
    need, todo = set(), list(formulas)
    while todo:
        n = todo.pop()
        for m in L.names_of(lesson["formulas"][n]["expr"]):
            if m in lesson["formulas"]:
                todo.append(m)
            else:
                need.add(m)
    return need


def compare(lesson, pages, constants, sensors, z_m, dd, d) -> dict:
    """The lesson's formulas for several sensors side by side (RFC-0049 section 3.4), with the distances, the disparity error and the disparity the same for all:
    each sensor's focal length, its error at each distance and the depth of one disparity, every number computed by the lesson's own formulas. A sensor whose
    page lacks an input is `{id, name, href, sensor, missing}` and is not drawn."""
    lid, cmp = lesson["id"], lesson["compare"]
    out = []
    for sid in sensors:
        ref = {**sensor_ref(sid, pages), "sensor": sid}
        page = pages.get(sid)
        if page is None:
            out.append({**ref, "missing": ["the sensor's page"]})
            continue
        mine = L.for_sensor(lesson, sid)
        missing = _missing(mine, page)
        if missing:
            out.append({**ref, "missing": missing})
            continue
        fixed = {cmp["disparity_error"]: dd, cmp["reading"]: d}
        try:
            base = _values(lid, mine, page, constants, fixed)
            rows = []
            for z in z_m:
                e = _values(lid, mine, page, constants, {**fixed, cmp["distance"]: z * 1000})
                zq, err = e[cmp["distance"]], e[cmp["error"]]
                rows.append({"z": _shown(e, [cmp["distance"]])[0], "disparity": _shown(e, [cmp["disparity"]])[0], "error": _shown(e, [cmp["error"]])[0],
                             "error_pct": 100 * err["value"] / zq["value"]})
        except L.LessonError as e:
            raise _unresolved(lid, f"sensor {sid!r}: {e}") from None
        need = _needs(mine, [cmp[k] for k in L.COMPARE_FORMULAS])
        out.append({**ref, "focal_px": _shown(base, [cmp["focal"]])[0], "rows": rows,
                    "depth_at_disparity": {"disparity": _shown(base, [cmp["reading"]])[0], "depth": _shown(base, [cmp["depth"]])[0]},
                    "facts": _shown(base, [n for n, s in mine["inputs"].items() if s["from"] == "fact" and n in need]),
                    "assumed": _shown(base, [n for n, s in mine["inputs"].items() if s["from"] == "assumed" and n in need and n != cmp["distance"]])})
    drawn = [s for s in out if "rows" in s]
    shared = {}
    for n in dict.fromkeys(a["name"] for s in drawn for a in s["assumed"]):
        got = [a for s in drawn for a in s["assumed"] if a["name"] == n]
        if len(got) == len(drawn) and len({(a["value"], a["unit"]) for a in got}) == 1:
            shared[n] = {"value": got[0]["value"], "unit": got[0]["unit"], "text": got[0]["text"], "why": got[0]["evidence"]["why"]}
    return {"lesson": lid, "z": [{"value": z * 1000, "unit": "mm"} for z in z_m], "assumed": shared, "sensors": out,
            "note": "The sensors share every assumed number named in `assumed`, so the difference in their errors comes from what each page's facts give. A fact is the maker's "
                    "nominal figure with its quote; the lesson does not measure a unit."}


# ---- the physics checks ----

def _check(lid, ch, page, constants) -> dict:
    fact = page["facts"][ch["fact"]]
    entries, env = {}, {}
    for name, spec in ch["inputs"].items():
        if spec["from"] in NEEDS_A_UNIT:
            raise L.LessonError(f"the input {name!r} comes from a unit's {spec['from']}, which a check of a page's fact cannot use")
        r = L.resolve_input(name, spec, page=page, constants=constants)
        entries[name] = _input_entry(name, r, page, constants)
        env[name] = L.Q(float(r["value"]), *L.unit(r["unit"]))
    q = L._formula("check", {"expr": ch["expr"], "unit": ch["unit"]}, env)
    out = {"lesson": lid, "fact": ch["fact"], "fact_value": fact["value"], "fact_unit": fact["unit"], "computed": q.value, "unit": ch["unit"],
           "working": f"{ch['expr']} = {_working(ch['expr'], entries)} = {text(q.value, ch['unit'])}", "rule": ch["agree"],
           "inputs": [{k: e[k] for k in ("name", "value", "unit", "text", "label", "evidence", "href")} for e in entries.values()]}
    if ch["agree"] == "implication":
        return {**out, "verdict": "implies", "note": NOT_A_TEST}
    got = L.convert(q.value, ch["unit"], fact["unit"])
    compared = round_sig(got, sig_figs(fact["value"]))
    return {**out, "compared": compared, "verdict": "agrees" if isclose(compared, fact["value"], rel_tol=1e-9) else "disagrees"}


def checks(lesson, page, constants) -> list:
    """The lesson's checks of this page's facts: `{lesson, fact, computed, unit, working, verdict, ...}`, the verdict `agrees` or `disagrees` for a fact (rounded to the
    fact's own figures) and `implies` for an implication. A check that cannot be computed is `not_computed` with its `error`, never dropped."""
    out = []
    for ch in lesson["checks"]:
        if ch["sensor"] != page["id"]:
            continue
        try:
            out.append(_check(lesson["id"], ch, page, constants))
        except L.LessonError as e:
            out.append({"lesson": lesson["id"], "fact": ch["fact"], "verdict": "not_computed", "error": str(e)})
    return out
