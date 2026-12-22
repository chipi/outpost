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


def _input_entry(name, r, page, constants) -> dict:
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
            "href": href, "inputs": []}


def _working(expr, entries) -> str:
    """The expression with each name replaced by the number it stood for: `2 * range_max / c` as `2 * 250 cm / 343 m/s`."""
    def sub(m):
        e = entries.get(m.group(0))
        if e is None:
            return m.group(0)
        return f"({e['text']})" if e["value"] < 0 else e["text"]

    return re.sub(r"[A-Za-z_]\w*", sub, expr)


def _values(lid, lesson, page, constants) -> dict:
    """{name: entry} of every input and formula, nominal: the sensor page's facts, the constants and the lesson's assumed values."""
    given, entries = {}, {}
    for name, spec in lesson["inputs"].items():
        if spec["from"] in NEEDS_A_UNIT:
            raise _unresolved(lid, f"the input {name!r} comes from a unit's {spec['from']}, which a lesson shown without a unit cannot give")
        r = L.resolve_input(name, spec, page=page, constants=constants)
        given[name] = r["value"]
        entries[name] = _input_entry(name, r, page, constants)
    computed = L.compute(lesson, given, constants)
    for name, f in lesson["formulas"].items():
        used = [n for n in dict.fromkeys(re.findall(r"[A-Za-z_]\w*", f["expr"])) if n in L.names_of(f["expr"])]
        entries[name] = {"name": name, "kind": "formula", "value": computed[name], "unit": f["unit"], "text": text(computed[name], f["unit"]), "label": "derived",
                         "evidence": {"kind": "derived", "expr": f["expr"], "from": used}, "href": None, "inputs": [{"name": n} for n in used]}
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


def render(folder, lesson, page, constants, pages) -> dict:
    """The lesson with every slot filled from `page`'s facts (RFC-0049 section 3.4): `{lesson, sensor, levels, values, sources, checks}`. LessonError when a
    fact, a constant or a slot is missing."""
    lid = lesson["id"]
    entries = _values(lid, lesson, page, constants)
    srcs = _sources(lesson, entries)
    slots = {n: e["text"] for n, e in entries.items()}
    slots["sources"] = "\n".join(_source_line(s) for s in srcs)
    levels = []
    for lv in lesson["levels"]:
        md, parts = _fill((Path(folder) / lv["file"]).read_text(), slots, lid, lv["id"])
        levels.append({"id": lv["id"], "title": lv["title"], "markdown": md, "parts": parts})
    return {"lesson": {"id": lid, "title": lesson["title"], "sensors": [sensor_ref(s, pages) for s in lesson["sensors"]]}, "sensor": page["id"], "levels": levels,
            "values": entries, "sources": srcs, "checks": checks(lesson, page, constants)}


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
