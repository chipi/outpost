"""Promote (RFC-0046 amendment A4, A5 step 3, A8 CAT-4): a draft sensor page compared with what a real unit reported, and the one edit that makes it verified.

The device's report is the file `outpost-sensor check --report` wrote (serial removed). Nothing here talks to a device: the reader's side is that command, and the
person's is the confirmation. A fact is never changed by this module; one the device reports differently is listed, with both values."""
import json
import re
from pathlib import Path

from . import sensorpage

# The relative tolerance of a number that agrees, a chosen default (2 %): a datasheet's figure is rounded and a device reports what it measured or was told. A fact
# that needs another says so with `tolerance`, an absolute value in its own unit.
RELATIVE_TOLERANCE = 0.02
MAX_REPORT_BYTES = 4 << 20
REPORT_VERSION = 1
AGREE, DIFFER, NOT_REPORTED, NOT_CHECKABLE = "agree", "differ", "not_reported", "not_checkable"
STATUS_LINE = re.compile(r'^  "status": "draft",\n', re.M)


class PromoteError(ValueError):
    """Why a page cannot be promoted with this report; `code` is the API's error code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def read_report(path) -> dict:
    """The report at `path`, checked for the parts the comparison reads; PromoteError names what is wrong. The path is the Workshop's machine's own."""
    p = Path(str(path)).expanduser()
    if not p.is_absolute():
        raise PromoteError("bad_report", f"the report's path must be absolute (a path on the Workshop's machine), not {str(path)!r}")
    try:
        if not p.is_file():
            raise PromoteError("bad_report", f"{p} is not a file")
        if p.stat().st_size > MAX_REPORT_BYTES:
            raise PromoteError("bad_report", f"{p} is larger than {MAX_REPORT_BYTES} bytes: a check's report is not")
        raw = p.read_bytes()
        doc = json.loads(raw)
    except PromoteError:
        raise
    except OSError as e:
        raise PromoteError("bad_report", f"{p} cannot be read: {e}") from None
    except ValueError as e:
        raise PromoteError("bad_report", f"{p} is not JSON: {e}") from None
    if not isinstance(doc, dict) or doc.get("report_version") != REPORT_VERSION:
        raise PromoteError("bad_report", f"{p} is not a report of `outpost-sensor check --report` (report_version {REPORT_VERSION})")
    for key, kind in (("date", str), ("pass", bool), ("capabilities", dict), ("device", dict), ("driver", dict), ("checks", list)):
        if not isinstance(doc.get(key), kind):
            raise PromoteError("bad_report", f"{p}: {key} is missing or not a {kind.__name__}")
    if doc.get("serial") != "serial removed":
        raise PromoteError("bad_report", f"{p}: a report that keeps the unit's serial is not one a shared page can hold (its `serial` must be 'serial removed')")
    return {"doc": doc, "bytes": raw, "path": str(p)}


def _agrees(fact: dict, device) -> bool:
    want = fact["value"]
    if isinstance(want, bool) or isinstance(device, bool):
        return isinstance(want, bool) and isinstance(device, bool) and want == device
    if sensorpage._is_number(want) and isinstance(device, list) and device and all(sensorpage._is_number(d) for d in device):
        return all(_agrees(fact, d) for d in device)  # a number against a per-mode list: every mode must agree, so a device whose modes differ is a difference
    if sensorpage._is_number(want) and sensorpage._is_number(device):
        allowed = fact.get("tolerance", abs(want) * RELATIVE_TOLERANCE)
        return abs(want - device) <= allowed * (1 + 1e-9)  # the edge itself agrees: 1.02 is 2 % of 1.0, though the subtraction gives 0.020000000000000018
    return type(want) is type(device) and want == device


def compare(page: dict, doc: dict) -> list:
    """One row per fact of the page: `agree`, `differ` (with both values), `not_reported` (the fact names a term the device did not report) or `not_checkable`
    (no term: the device cannot say). Booleans, strings and lists compare exactly, numbers within the fact's `tolerance` or 2 % of the fact's value."""
    caps = doc["capabilities"]
    rows = []
    for name, fact in page["facts"].items():
        row = {"fact": name, "term": fact.get("term"), "unit": fact["unit"], "page": fact["value"], "device": None}
        if "term" not in fact:
            row["status"] = NOT_CHECKABLE
        elif fact["term"] not in caps:
            row["status"] = NOT_REPORTED
        else:
            device = caps[fact["term"]]
            device = device.get("value") if isinstance(device, dict) else device
            row["device"] = device
            row["status"] = AGREE if _agrees(fact, device) else DIFFER
            if sensorpage._is_number(fact["value"]):
                row["tolerance"] = fact.get("tolerance", abs(fact["value"]) * RELATIVE_TOLERANCE)
        rows.append(row)
    return rows


def refuse_unless_promotable(page: dict, label: str, report: dict) -> list:
    """The rows of the comparison, once the page and the report are fit for it: the page a draft in a catalog that may be written, the report a pass, the report's
    device the one the page names. PromoteError otherwise."""
    if label.startswith("other:"):
        raise PromoteError("read_only_catalog", f"the page {page['id']!r} is in {label}, someone else's catalog, which the Workshop only reads: take a copy into your own catalog (RFC-0046 A2) and promote that")
    if page["status"] != "draft":
        raise PromoteError("not_a_draft", f"the page {page['id']!r} is {page['status']}, not a draft: only a draft is promoted")
    doc = report["doc"]
    if not doc["pass"]:
        failed = [c["name"] for c in doc["checks"] if not c.get("ok")]
        raise PromoteError("report_failed", f"the report did not pass ({len(failed)} failed: {', '.join(failed[:5])}{' ...' if len(failed) > 5 else ''}): a unit that fails outpost-sensor check is not verified")
    if page.get("driver") and doc["driver"].get("name") != page["driver"]:
        raise PromoteError("wrong_device", f"the page names the driver {page['driver']!r}, the report is of {doc['driver'].get('name')!r}")
    if page.get("match"):
        from .desk import model_matches

        if not model_matches(page, doc["device"]):
            raise PromoteError("wrong_device", f"the report's device {doc['device'].get('model')!r} is not what the page matches ({page['match']['model']!r})")
    return compare(page, doc)


def differences(rows: list) -> list:
    return [{"fact": r["fact"], "term": r["term"], "page": r["page"], "device": r["device"]} for r in rows if r["status"] == DIFFER]


def check_file_name(report: dict) -> str:
    return f"check-{report['doc']['date']}.json"


def promoted_text(text: str, verified: dict) -> str:
    """The page's own text with the one `status` line replaced by `verified` and the `verified` block after it: every other byte stays. A page whose layout has no
    such line (a different indent, a one-line file) is refused, never rewritten whole."""
    if len(STATUS_LINE.findall(text)) != 1:
        raise PromoteError("layout", "the page's text has no single line `  \"status\": \"draft\",` at the top level (two spaces of indent): it is not edited by the Workshop; set status and verified by hand")
    block = json.dumps(verified, ensure_ascii=False)
    new = STATUS_LINE.sub(lambda m: f'  "status": "verified",\n  "verified": {block},\n', text, count=1)
    before, after = json.loads(text), json.loads(new)
    if after != {**before, "status": "verified", "verified": verified}:
        raise PromoteError("layout", "the edit would change more than status and verified: not written")
    return new
