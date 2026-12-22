"""The one kind table (RFC-0046 section 3.2): what each kind carries in its definition, as data in `kinds.json` beside this file.

For each kind: its meaning in one line, its `short` word and `icon` (the words and glyph a list shows for it, additive since 2026-12-22), whether `runfile` has it yet, and its message shape and channel names (ADR-0042 decision 8), its viewer panel, its simulator
adapter, its standard benches, its conformance test, and its maturity (viewable live, recorded, simulated, benchable). A part is `built` (with where, and what the
file there must contain: `needs`) or `not built` (with why). The maturity columns are a table of their own, which `tests/test_kinds.py` checks against what exists,
so a kind cannot claim what is not there (RFC-0046 section 3.7).

The Workshop imports nothing of the reader's (it may import runfile only), so `apps/workshop/src/outpost_workshop/kinds.json` is a copy of this file that the same test keeps byte-equal."""

import json
import re
from pathlib import Path

KINDS_FILE = Path(__file__).with_name("kinds.json")
PARTS = ("message", "viewer_panel", "simulator_adapter", "benches", "conformance_test")
COLUMNS = ("live", "recorded", "simulated", "benched")
NOT_BUILT = "not built"
SHORT = re.compile(r"[a-z][a-z0-9]*")
ICON = re.compile(r"M[MmLlHhVvAaCcZz0-9. -]+")  # `d` of one <path>, stroked in currentColor; the Workshop draws it at 16 px


def validate_table(doc) -> None:
    """Raise ValueError naming the first thing wrong with a kind table."""
    if not (isinstance(doc, dict) and doc.get("kinds_version") == 1 and isinstance(doc.get("kinds"), dict) and doc["kinds"]):
        raise ValueError("the kind table is {kinds_version: 1, kinds: {kind: {...}}}")
    for kind, k in doc["kinds"].items():
        where = f"kinds.{kind}"
        if not (isinstance(k, dict) and set(k) == {"meaning", "short", "icon", "in_runfile", *PARTS, "maturity"}):
            raise ValueError(f"{where}: wants meaning, short, icon, in_runfile, {', '.join(PARTS)} and maturity, got {sorted(k) if isinstance(k, dict) else k!r}")
        if not (isinstance(k["meaning"], str) and k["meaning"].strip() and "\n" not in k["meaning"]):
            raise ValueError(f"{where}.meaning must be one line of text")
        if not (isinstance(k["short"], str) and SHORT.fullmatch(k["short"])):
            raise ValueError(f"{where}.short must be one lower-case word, the one a list shows in place of the kind's id")
        if not (isinstance(k["icon"], str) and ICON.fullmatch(k["icon"])):
            raise ValueError(f"{where}.icon must be SVG path data (a `d`), drawn in a 16 px box")
        if not isinstance(k["in_runfile"], bool):
            raise ValueError(f"{where}.in_runfile must be true or false")
        for part in PARTS:
            p = k[part]
            if not (isinstance(p, dict) and p.get("state") in ("built", NOT_BUILT)):
                raise ValueError(f"{where}.{part}.state must be 'built' or {NOT_BUILT!r}")
            if p["state"] == "built":
                if not (set(p) == {"state", "what", "where", "needs"} and isinstance(p["what"], str) and p["what"] and isinstance(p["where"], str) and p["where"]
                        and isinstance(p["needs"], list) and p["needs"] and all(isinstance(n, str) and n for n in p["needs"])):
                    raise ValueError(f"{where}.{part}: a built part is {{state, what, where, needs: [text it must contain]}}")
            elif not (set(p) == {"state", "what", "why"} and isinstance(p["what"], str) and p["what"] and isinstance(p["why"], str) and p["why"]):
                raise ValueError(f"{where}.{part}: a part that is {NOT_BUILT} is {{state, what, why}}")
        m = k["maturity"]
        if not (isinstance(m, dict) and set(m) == set(COLUMNS)):
            raise ValueError(f"{where}.maturity must have {', '.join(COLUMNS)}")
        for col, e in m.items():
            if not (isinstance(e, dict) and set(e) == {"value", "why"} and isinstance(e["value"], bool) and isinstance(e["why"], str) and e["why"].strip()):
                raise ValueError(f"{where}.maturity.{col} is {{value: true or false, why: text}}")


def load(path: Path = KINDS_FILE) -> dict:
    """The kind table, checked: {kind: {...}}."""
    doc = json.loads(Path(path).read_text())
    validate_table(doc)
    return doc["kinds"]
