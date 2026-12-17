"""The fixed vocabularies of device capabilities (RFC-0046 section 3.4a): a common block for every
sensor and one block per kind. A driver declares terms from here and never invents one; adding a term
is a change to the kind, reviewed like code. Everything downstream (the control seam, the Workshop, a
bench that needs a capability) reads the declaration and has no branch for a maker or a model.

A term has a name, a value type and a one-sentence meaning. The types: `bool`; `enum` (one of its
allowed values); `number` (its unit is in the term: a name ending `_m` is metres, `_hz` hertz, and
`unit` says it); `text` (a non-empty string); `list` (a JSON list; the term says what it holds).
A term a device does not know is left out, never given a guessed value. A term with "per mode" in its
meaning is a list with one entry for each mode.

`touch` and `detections` become profile kinds at integration, when `runfile` holds the kinds (RFC-0046
section 3.2). `detections` is also in `device.KINDS` (V7: the reader publishes and records it); `touch`
is in this vocabulary only. `tof8x8` is the range grid's kind today.

The vocabulary is data, in `vocabulary.json` beside this file (`vocabulary.schema.json` describes it), so a driver written as a separate
program in another language reads the same file instead of copying Python (RFC-0046, "Out-of-process drivers"). This module only loads it and
keeps the functions that check a declaration against it."""

import json
import math
from dataclasses import dataclass
from pathlib import Path

VOCABULARY_FILE = Path(__file__).with_name("vocabulary.json")
VOCABULARY_VERSION = 1
TYPES = ("bool", "enum", "number", "text", "list")


@dataclass(frozen=True)
class Term:
    name: str
    type: str
    meaning: str  # one sentence
    values: tuple[str, ...] = ()  # an enum's allowed values
    unit: str | None = None  # a number's unit


def _table(terms: list) -> dict[str, Term]:
    out = {t["name"]: Term(t["name"], t["type"], t["meaning"], values=tuple(t.get("values", ())), unit=t.get("unit")) for t in terms}
    assert len(out) == len(terms), "a term is defined twice in one block"
    return out


def load(path: Path = VOCABULARY_FILE) -> tuple[dict[str, Term], dict[str, dict[str, Term]]]:
    """The common block and each kind's block, read from the file."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("vocabulary_version") != VOCABULARY_VERSION:
        raise ValueError(f"{path.name}: vocabulary_version is {doc.get('vocabulary_version')!r}, this reader knows {VOCABULARY_VERSION}")
    return _table(doc["common"]), {kind: _table(terms) for kind, terms in doc["kinds"].items()}


COMMON, KIND_TERMS = load()
DEPTH_IMAGE, IMAGE, SCAN2D, TOF8X8 = (KIND_TERMS[k] for k in ("depth_image", "image", "scan2d", "tof8x8"))
RANGE, IMU, GYRO, COLOUR = (KIND_TERMS[k] for k in ("range", "imu", "gyro", "colour"))
TOUCH, DETECTIONS, ODOMETRY = (KIND_TERMS[k] for k in ("touch", "detections", "odometry"))


class VocabularyError(ValueError):
    """A declaration the vocabulary refuses: an unknown term, a wrong type, a kind not declared."""


def terms_for(kinds) -> dict[str, list[Term]]:
    """The terms a driver of these kinds may declare: the common block and its kinds', by name. A name two kinds both define
    (`exposure.auto`, `range.max_m`) lists each definition."""
    unknown = [k for k in kinds if k not in KIND_TERMS]
    if unknown:
        raise VocabularyError(f"no vocabulary for kind {unknown[0]!r} (the kinds are {sorted(KIND_TERMS)})")
    out: dict[str, list[Term]] = {name: [t] for name, t in COMMON.items()}
    for kind in kinds:
        for name, t in KIND_TERMS[kind].items():
            out.setdefault(name, []).append(t)
    return out


def check_value(term: Term, value, where: str | None = None) -> None:
    """Raise VocabularyError unless `value` is a value of the term's type."""
    where = where or term.name
    if term.type == "bool":
        ok = isinstance(value, bool)
    elif term.type == "number":
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    elif term.type == "enum":
        ok = value in term.values if isinstance(value, str) else False
    elif term.type == "text":
        ok = isinstance(value, str) and bool(value.strip())
    elif term.type == "list":
        ok = isinstance(value, (list, tuple))
    else:
        raise AssertionError(f"term {term.name} has the unknown type {term.type!r}")
    if not ok:
        want = f"one of {list(term.values)}" if term.type == "enum" else f"a {term.type}"
        raise VocabularyError(f"{where}: {value!r} is not {want}")


def validate_capabilities(capabilities, kinds) -> None:
    """Raise VocabularyError naming the first term that is unknown, of a kind the driver does not declare, or of the wrong type."""
    if not isinstance(capabilities, dict):
        raise VocabularyError(f"capabilities must be a dict of term to value, not {type(capabilities).__name__}")
    allowed = terms_for(kinds)
    for name, value in capabilities.items():
        if name not in allowed:
            owners = sorted(k for k, block in KIND_TERMS.items() if name in block)
            if owners:
                raise VocabularyError(
                    f"capability {name!r} belongs to the kind(s) {owners}, which the driver does not declare (it declares {sorted(kinds)})"
                )
            raise VocabularyError(f"capability {name!r} is not in the vocabulary: a driver never invents a term")
        errors = []
        for term in allowed[name]:
            try:
                check_value(term, value, name)
                break
            except VocabularyError as exc:
                errors.append(str(exc))
        else:
            raise VocabularyError(errors[0])
