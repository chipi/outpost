"""The sensor page, `sensors/<id>/sensor.json` (RFC-0043 section 3.2), read and checked by hand like `runfile.profile`.

The catalog of sensors is the folder: one subfolder per sensor model, added or removed by a reviewed change. Nothing here lists ids.
"""
import json
import re
from pathlib import Path

from . import _check as c

SENSOR_VERSION = 1
ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")

# The one kind table (RFC-0046 section 3.2): a copy of libs/sensor/src/outpost_sensor/kinds.json, which libs/sensor/tests/test_kinds.py keeps byte-equal (this app
# imports nothing of the repository's). It lists what each kind carries: its meaning, its message shape and channels, its viewer panel, its simulator adapter, its
# standard benches, its conformance test and its maturity. The kinds a sensor can provide are its keys: the ten of `runfile.profile.SENSOR_KINDS` and `touch` and
# `detections`, which RFC-0046 section 3.2 lets this copy hold before runfile does (a page of those two is accepted here and runfile would refuse it).
KIND_TABLE = json.loads(Path(__file__).with_name("kinds.json").read_text())["kinds"]
SENSOR_KINDS = frozenset(KIND_TABLE)

# The capability vocabulary (RFC-0046 section 3.4a): a copy of libs/sensor/src/outpost_sensor/vocabulary.json, which libs/sensor/tests/test_kinds.py keeps byte-equal.
# A fact may name the term the device reports it as (`term`), so Promote can compare the two; a term is one of the common block's or of a kind the page provides.
_VOCABULARY = json.loads(Path(__file__).with_name("vocabulary.json").read_text())
COMMON_TERMS = {t["name"]: t for t in _VOCABULARY["common"]}
KIND_TERMS = {kind: {t["name"]: t for t in terms} for kind, terms in _VOCABULARY["kinds"].items()}

REQUIRED = ("sensor_version", "revision", "id", "name", "maker", "status", "provides", "documents", "facts", "pictures", "sim", "settings")
OPTIONAL = ("driver", "match", "verified")  # RFC-0046 section 3.4: the driver that reads the model and how a plugged-in device is recognised as it; section A4: `verified`
# RFC-0046 amendment A4: a draft is written from the maker's documents and no unit of it has been run; verified is a unit passed `outpost-sensor check` and a first
# session (the page then carries `verified`); retired is no longer made or used, kept so old runs still resolve
STATUSES = ("draft", "verified", "retired")
CHECK_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")  # a bare file name: the check's output is kept in the page's own folder, never named by a path
HTTPS = re.compile(r"https://[^\s/?#]+\S*")  # a page shows these as links: only https, so a link can never be javascript: or data:
USB_ID = re.compile(r"^[0-9A-Fa-f]{4}$")


def _where(path) -> str:
    return str(path)


def validate_sensor(raw, where: str = "sensor") -> None:
    """Raise ValueError naming the path of the first thing wrong; return None."""
    c.obj(raw, where, REQUIRED, OPTIONAL)
    if raw["sensor_version"] != SENSOR_VERSION or isinstance(raw["sensor_version"], bool):
        raise ValueError(f"{where}.sensor_version is {raw['sensor_version']!r}; this reader reads version {SENSOR_VERSION} only")
    c.integer(raw["revision"], f"{where}.revision", 1)
    if not (isinstance(raw["id"], str) and ID.match(raw["id"])):
        raise ValueError(f"{where}.id must be lower-case letters, digits and hyphens, not {raw['id']!r}")
    c.text(raw["name"], f"{where}.name")
    c.text(raw["maker"], f"{where}.maker")
    if raw["status"] not in STATUSES:
        raise ValueError(f"{where}.status must be one of {', '.join(STATUSES)}, not {raw['status']!r}")
    if (raw["status"] == "verified") != ("verified" in raw):
        raise ValueError(f"{where}.verified is the record of the check that made a page verified: it belongs to a page with status 'verified' and to no other "
                         f"(status is {raw['status']!r}, verified is {'given' if 'verified' in raw else 'missing'})")
    if "verified" in raw:
        _verified(raw["verified"], f"{where}.verified")
    _provides(raw["provides"], f"{where}.provides")
    _documents(raw["documents"], f"{where}.documents")
    _facts(raw["facts"], f"{where}.facts", {p["kind"] for p in raw["provides"]})
    _pictures(raw["pictures"], f"{where}.pictures")
    if not isinstance(raw["sim"], dict):
        raise ValueError(f"{where}.sim must be an object")
    _settings(raw["settings"], f"{where}.settings")
    if "driver" in raw:
        if not (isinstance(raw["driver"], str) and ID.match(raw["driver"])):
            raise ValueError(f"{where}.driver must be a driver id (lower-case letters, digits and hyphens), not {raw['driver']!r}")
    if "match" in raw:
        if "driver" not in raw:
            raise ValueError(f"{where}.match is how the driver recognises the device: a page with a match names its driver")
        _match(raw["match"], f"{where}.match")


def _verified(v, where: str) -> None:
    """`at` the date it passed, `by` who ran it, `check` the file in the page's folder holding `outpost-sensor check`'s output with the unit's serial removed
    (a shared page names no one's unit; `load_sensor` checks the file is there, and what it holds is the reviewer's to read), and `differences` the facts the
    device reported differently when it was promoted, if any."""
    c.obj(v, where, ("at", "by", "check"), ("differences",))
    c.date(v["at"], f"{where}.at")
    c.text(v["by"], f"{where}.by")
    c.text(v["check"], f"{where}.check")
    if not CHECK_FILE.match(v["check"]) or v["check"] in (".", ".."):
        raise ValueError(f"{where}.check must be a file name in the page's folder, not {v['check']!r}")
    if "differences" in v:
        # the facts whose value the device reported differently when the page was promoted, left as the maker's and shown beside the verified mark (Promote never edits a fact)
        c.array(v["differences"], f"{where}.differences")
        for i, d in enumerate(v["differences"]):
            c.obj(d, f"{where}.differences[{i}]", ("fact", "term", "page", "device"))
            c.text(d["fact"], f"{where}.differences[{i}].fact")
            c.text(d["term"], f"{where}.differences[{i}].term")


def _match(v, where: str) -> None:
    """`model` (the device's own product string: an exact string or a pattern) and optionally `usb`, its vendor and product ids as four hex digits."""
    c.obj(v, where, ("model",), ("usb",))
    c.text(v["model"], f"{where}.model")
    if "usb" in v:
        u = v["usb"]
        c.obj(u, f"{where}.usb", (), ("vid", "pid"))
        if not u:
            raise ValueError(f"{where}.usb must give a vid or a pid")
        for k, x in u.items():
            if not (isinstance(x, str) and USB_ID.match(x)):
                raise ValueError(f"{where}.usb.{k} must be four hexadecimal digits, not {x!r}")


def _provides(v, where: str) -> None:
    c.array(v, where)
    if not v:
        raise ValueError(f"{where} must name at least one stream")
    seen = set()
    for i, p in enumerate(v):
        w = f"{where}[{i}]"
        c.obj(p, w, ("kind", "id"))
        if p["kind"] not in SENSOR_KINDS:
            raise ValueError(f"{w}.kind: {p['kind']!r} is not a sensor kind (the kinds are {sorted(SENSOR_KINDS)})")
        c.text(p["id"], f"{w}.id")
        if p["id"] in seen:
            raise ValueError(f"{w}.id: {p['id']!r} is named twice")
        seen.add(p["id"])


def _https(v: str, where: str) -> None:
    if not HTTPS.fullmatch(v):
        raise ValueError(f"{where} must be an https:// link, not {v!r}")


def _documents(v, where: str) -> None:
    c.array(v, where)
    for i, d in enumerate(v):
        w = f"{where}[{i}]"
        c.obj(d, w, ("title", "kind", "url", "read_at", "archive"))
        for k in ("title", "kind", "url"):
            c.text(d[k], f"{w}.{k}")
        _https(d["url"], f"{w}.url")
        c.date(d["read_at"], f"{w}.read_at")
        c.flag(d["archive"], f"{w}.archive")


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def term_of(name: str, kinds) -> dict | None:
    """The vocabulary term of this name for a page that provides these kinds: the common block's, else the first kind's block that has it."""
    if name in COMMON_TERMS:
        return COMMON_TERMS[name]
    return next((KIND_TERMS[k][name] for k in kinds if k in KIND_TERMS and name in KIND_TERMS[k]), None)


def _term(f: dict, w: str, kinds) -> None:
    """`term` names what the device calls this fact, so that a value it reports can be compared with it. The value must be of the term's type, and a number
    must be in the term's unit: the comparison never converts."""
    c.text(f["term"], f"{w}.term")
    t = term_of(f["term"], kinds)
    if t is None:
        raise ValueError(f"{w}.term: {f['term']!r} is not a term of the vocabulary's common block or of the kinds this page provides ({sorted(kinds)})")
    v = f["value"]
    ok = {"bool": isinstance(v, bool), "number": _is_number(v), "text": isinstance(v, str), "list": isinstance(v, list),
          "enum": isinstance(v, str) and v in t.get("values", ())}[t["type"]]
    if not ok:
        raise ValueError(f"{w}.value {v!r} is not a {t['type']}, the type of the term {t['name']}")
    if t.get("unit") and f["unit"] != t["unit"]:
        raise ValueError(f"{w}.unit is {f['unit']!r}, the term {t['name']} is in {t['unit']!r}: the fact is given in the term's unit or has no term")


def _facts(v, where: str, kinds=()) -> None:
    """A fact is never without its source: the maker's number, the page it was read on, the words, the date and whether it is official."""
    if not isinstance(v, dict):
        raise ValueError(f"{where} must be an object")
    for name, f in v.items():
        w = f"{where}.{name}"
        c.obj(f, w, ("value", "unit", "source", "quote", "read_at", "official"), ("locator", "term", "tolerance"))
        if f["value"] is None:
            raise ValueError(f"{w}.value must not be null (a fact the maker does not give is left out)")
        if f["unit"] is not None:
            c.text(f["unit"], f"{w}.unit")
        c.text(f["source"], f"{w}.source")
        _https(f["source"], f"{w}.source")
        c.text(f["quote"], f"{w}.quote")
        if "locator" in f:
            c.text(f["locator"], f"{w}.locator")
        c.date(f["read_at"], f"{w}.read_at")
        c.flag(f["official"], f"{w}.official")
        if "term" in f:
            _term(f, w, kinds)
        if "tolerance" in f:
            if "term" not in f:
                raise ValueError(f"{w}.tolerance is how far the device's value may be from this one and still agree: a fact with a tolerance names its term")
            if not (_is_number(f["tolerance"]) and f["tolerance"] > 0 and _is_number(f["value"])):
                raise ValueError(f"{w}.tolerance must be a number above 0, in the fact's unit, on a fact whose value is a number, not {f['tolerance']!r}")


def _pictures(v, where: str) -> None:
    c.array(v, where)
    for i, p in enumerate(v):
        w = f"{where}[{i}]"
        c.obj(p, w, ("view", "file", "from", "dims_mm"))
        for k in ("view", "file", "from"):
            c.text(p[k], f"{w}.{k}")


def _settings(v, where: str) -> None:
    """The three kinds (RFC-0042 section 3.7): `navigator`, `sim.<simulator>`, `driver`; a value null is "not set"."""
    if not isinstance(v, dict):
        raise ValueError(f"{where} must be an object")
    for kind in ("navigator", "driver"):
        if kind not in v:
            raise ValueError(f"{where}: {kind} is required")
    for kind, block in v.items():
        if not (kind in ("navigator", "driver") or (kind.startswith("sim.") and len(kind) > 4)):
            raise ValueError(f"{where}.{kind}: the kinds are navigator, driver and sim.<simulator>")
        if not isinstance(block, dict):
            raise ValueError(f"{where}.{kind} must be an object")
        for name, s in block.items():
            w = f"{where}.{kind}.{name}"
            c.obj(s, w, ("value", "evidence", "why"))
            c.array(s["evidence"], f"{w}.evidence")
            c.text(s["why"], f"{w}.why")


def load_sensor(path) -> dict:
    """Read and check one sensor page; the error names the file."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        raise ValueError(f"{path}: not JSON: {e}") from None
    validate_sensor(raw, _where(path))
    if "verified" in raw and not (path.parent / raw["verified"]["check"]).is_file():
        raise ValueError(f"{path}: verified.check names {raw['verified']['check']!r}, which is not a file in the page's folder")
    return raw


def catalog(root) -> dict:
    """The sensors the folder holds, by id: every `<root>/<folder>/sensor.json`, each checked. A folder named other than its page's id,
    or a folder without a page, or two pages with one id, is refused: the folder is the only list."""
    root = Path(root)
    pages = {}
    for folder in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))):
        page = folder / "sensor.json"
        if not page.is_file():
            raise ValueError(f"{folder}: no sensor.json (a folder under {root} is one sensor model)")
        raw = load_sensor(page)
        if raw["id"] != folder.name:
            raise ValueError(f"{page}: id {raw['id']!r} differs from the folder name {folder.name!r}")
        if raw["id"] in pages:
            raise ValueError(f"{page}: id {raw['id']!r} is already the id of another page")
        pages[raw["id"]] = raw
    return pages
