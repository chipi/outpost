"""Which sensor pages and which units stood behind a run (RFC-0043 section 3.4 "Provenance, not identity", integration step e): the run record's additive `provenance`.

    {"sensors": [{"id", "revision", "blob"} | {"id", "error"}, ...],
     "units":   [{"label", "sensor", "serial", "hardware_revision", "firmware", "sha256"} | {"error"}, ...]}

`sensors`: each page a sensor of the robot's merged profile names (`sensors.<id>.sensor`), once, in id order: the page's `revision` and the git blob id of the page file as it is on disk (what
`git hash-object` says, so a page edited and not yet committed is told apart from the committed one). `units`: for each such sensor with a `port`, the unit of that page whose `where` is
`{robot, port}` for this robot and port (the units file's own lookup, as `sensorreaders` does): its label, serial, hardware revision and firmware as the record says, and the sha256 of the record
as stored (canonical JSON: sorted keys, compact, UTF-8; the file's own bytes for one unit are not recoverable from a parsed file). No unit on a port gives no entry; two units on one give an `error`.

No sensor names a page: no block (`block` returns None), so a run of a robot with inline sensors is as it was. Something that cannot be read is an entry with an `error` sentence, never a raised
error: the page that is in no catalog or two, a units file that is not there or not JSON or not named. The run starts either way; provenance says what could not be known.

The writer is the runner's referee (outpost_runner.navapi.GoalWatch) and a Workshop recording's writer (outpost_sensor.runwriter), never the navigator: it may not read the installation or the units
(ADR-0022, AGENTS.md rule 2). Standard library and runfile only."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from runfile import sensorreaders, validate
from runfile.sensorreaders import ID, catalog_roots


PATH = re.compile(r"(?<![\w.])/(?:[^\s'\":,;()]+/)+([^\s'\":,;()/]+)")


def scrub(text) -> str:
    """An error sentence with each absolute path cut to its last part: a run's record is read on other machines and says nothing of where this one keeps its files."""
    return PATH.sub(lambda m: m.group(1), str(text))


def blob_id(path: Path) -> str:
    """The git blob id of a file: the sha1 of `blob <size>`, a NUL and its bytes."""
    data = Path(path).read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def record_sha256(record) -> str:
    """The sha256 of a unit's record as stored: its canonical JSON."""
    return hashlib.sha256(json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def page_entry(sid: str, roots) -> dict:
    """`{id, revision, blob}` of page `sid` in the one catalog that has it, or `{id, error}`."""
    if not ID.match(sid):
        return {"id": sid, "error": f"{sid!r} is not a sensor page's id"}
    found = [r / sid / "sensor.json" for r in roots if (r / sid / "sensor.json").is_file()]
    if not found:
        return {"id": sid, "error": f"no catalog has a page for sensor {sid!r} (looked in {len(roots)} catalogs)"}
    if len(found) > 1:
        return {"id": sid, "error": f"sensor {sid!r} is in more than one catalog ({len(found)} of {len(roots)} catalogs): which one is meant is not guessed"}
    try:
        raw = json.loads(found[0].read_text())
        if not isinstance(raw, dict):
            raise ValueError("not a JSON object")
        return {"id": sid, "revision": raw.get("revision"), "blob": blob_id(found[0])}
    except (OSError, ValueError) as exc:
        return {"id": sid, "error": scrub(f"{found[0].name} cannot be read: {exc}")}


def _units_table(units) -> tuple:
    """(the units file's table, None) or (None, why not)."""
    if units is None:
        return None, "no units file is named (the installation's `units`, or its `data`): no unit could be found"
    try:
        raw = json.loads(Path(units).read_text())
    except FileNotFoundError:
        return None, f"the units file {Path(units).name} is not there: no unit could be found"
    except (OSError, ValueError) as exc:
        return None, scrub(f"the units file {Path(units).name} cannot be read: {exc}")
    if not isinstance(raw, dict):
        return None, f"the units file {Path(units).name} is not a JSON object: no unit could be found"
    return raw, None


def _unit(robot: str, page: str, port: str, table: dict) -> dict | None:
    """The one unit of `page` on `robot`'s `port`, as an entry; an `error` entry for two; None for none."""
    here = [(label, u) for label, u in table.items()
            if isinstance(u, dict) and u.get("sensor") == page and isinstance(u.get("where"), dict) and set(u["where"]) == {"robot", "port"}
            and u["where"]["robot"] == robot and str(u["where"]["port"]) == port]
    if not here:
        return None
    if len(here) > 1:
        return {"error": f"{len(here)} units of {page!r} are on {robot}'s port {port!r}: {', '.join(sorted(label for label, _ in here))}; which one ran is not guessed"}
    return unit_entry(*here[0])


def unit_entry(label: str, record: dict) -> dict:
    """A unit's entry: its label, page, serial, hardware revision and firmware as the record says, and the sha256 of the record as stored."""
    return {"label": label, "sensor": record.get("sensor"), "serial": record.get("serial"), "hardware_revision": record.get("hardware_revision"), "firmware": record.get("firmware"),
            "sha256": record_sha256(record)}


def for_unit(label: str, record, roots) -> dict:
    """The block of a recording of one unit with no robot (a Workshop desk run, RFC-0042's amendment A1): the unit's page and the unit. `record` is the unit as the units file stores it."""
    if not isinstance(record, dict):
        return {"sensors": [], "units": [{"error": f"unit {label!r} is not an object in the units file"}]}
    page = record.get("sensor")
    return {"sensors": [_valid("sensors", page_entry(page, roots))] if isinstance(page, str) else [], "units": [_valid("units", unit_entry(label, record))]}


def _valid(key: str, entry: dict) -> dict:
    """`entry` if the run format would accept it in `key`, else an `error` entry that says why: the record the writers write always passes `validate`."""
    why = validate.provenance_error({key: [entry]})
    return entry if why is None else {"error": scrub(f"an entry of {key} the run format refuses ({why}): {json.dumps(entry, default=str)[:120]}")}


def block(robot: str, sensors, roots, units) -> dict | None:
    """The run record's `provenance` for `robot`, whose merged profile's `sensors` block is `sensors`; None when no sensor names a page. `roots`: the catalogs' sensor folders
    (`sensorreaders.catalog_roots`); `units`: the units file's path, or None when none is named."""
    named = {}                       # page id -> [(sensor id's port or None)]: each page once, the ports its sensors name
    for s in (sensors or {}).values():
        page = s.get("sensor") if isinstance(s, dict) else None
        if isinstance(page, str):
            port = s.get("port")
            named.setdefault(page, [])
            if isinstance(port, str) and port:
                named[page].append(port)
    if not named:
        return None
    out = {"sensors": [_valid("sensors", page_entry(sid, roots)) for sid in sorted(named)], "units": []}
    if any(named.values()):
        table, why = _units_table(units)
        if why:
            out["units"].append({"error": why})
        else:
            seen = set()
            for page in sorted(named):
                for port in sorted(set(named[page])):
                    entry = _unit(robot, page, port, table)
                    entry = _valid("units", entry) if entry is not None else None
                    if entry is not None and json.dumps(entry, sort_keys=True) not in seen:
                        seen.add(json.dumps(entry, sort_keys=True))
                        out["units"].append(entry)
    return out


def for_robot(inst, robot: str, merged, shared: Path) -> dict | None:
    """`block` for a robot of the installation: `merged` is the robot's merged profile (a Profile's `data`, or the dict), `shared` the repository's `sensors/` folder."""
    from runfile.installation import NotNamed
    try:
        units = sensorreaders.units_path(inst)
    except NotNamed:
        units = None
    data = getattr(merged, "data", merged)
    return block(robot, data.get("sensors") if isinstance(data, dict) else None, catalog_roots(inst, shared), units)
