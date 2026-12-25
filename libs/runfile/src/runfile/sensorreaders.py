"""Which of a robot's sensors get a sensor reader, and with what (RFC-0043's amendment of 2026-12-22, integration step d3; ADR-0042 decision 3).

The host service starts a reader for a robot from its merged profile: a sensor whose `sensors.<id>.sensor` names a page of the catalogs, and whose page has a
`driver`, is read by that driver. The serial is the unit's: the units file's unit of that page whose `where` is `{robot, port}` for this robot and the sensor's
`port`. A sensor that names no page, or a page with no driver (the LEGO sensors, the duck's devices: ADR-0042 decision 2), gives nothing. Anything else that goes
wrong is a reason, in the sensor's own row (`{sensor, page, reason}`), so the host can say it and the robot still comes up (ADR-0042 decision 5): a page in no catalog or
in two, a port the profile does not name, no unit on it or two, a units file that is not there or not JSON. Nothing is guessed.

The units file is the Workshop's (apps/workshop/src/outpost_workshop/units.py validates it); this reads only what the lookup needs, because the host may not import an app
(AGENTS.md rule 3). Standard library and runfile only."""

from __future__ import annotations

import json
import re
from pathlib import Path

from runfile import layout

ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")        # a sensor page's id and a driver's: the Workshop's own rule (sensorpage.ID)
# Drivers whose device is the robot's own gate, not a unit found by its serial (ADR-0042's amendment of 2026-12-23): one reader reads every sensor of the robot that names such a page,
# the gate's address is its `--serial`, and the unit's serial plays no part, so a LEGO sensor with none (it has none) is no reason to refuse. Simulated robots get this reader too:
# a simulator's gate gives the robot's own readings, as a real brick's does.
GATE_DRIVERS = frozenset({"lego"})


def catalog_roots(inst, shared: Path) -> list:
    """The folders that hold sensor pages, one `<root>/<id>/sensor.json` each: the shared catalog's (`shared`, the repository's `sensors/`), the installation's `catalog`
    and each of its `catalogs`, whose pages are in `<folder>/sensors` (RFC-0046 A3)."""
    roots = [Path(shared)]
    if inst is not None:
        if inst.catalog is not None:
            roots.append(Path(inst.catalog) / "sensors")
        roots += [Path(c) / "sensors" for c in inst.catalogs]
    return roots


def units_path(inst) -> Path:
    """The installation's `units`, else <data>/state/workshop/units.json (runfile.layout); installation.NotNamed when neither is named."""
    return layout.units(inst)


def _read(path: Path):
    try:
        return json.loads(path.read_text()), None
    except FileNotFoundError:
        return None, f"{path} is not there"
    except (OSError, ValueError) as exc:
        return None, f"{path} cannot be read: {exc}"


def _page(sid: str, roots) -> tuple:
    """(driver or None, reason or None, name or None) of page `sid`: the one catalog that has it. None, None: the page has no driver. `name` is the page's own `name` (the unit's model
    for a person to read), None when the page has none."""
    if not ID.match(sid):
        return None, f"{sid!r} is not a sensor page's id", None
    found = [r / sid / "sensor.json" for r in roots if (r / sid / "sensor.json").is_file()]
    if not found:
        return None, f"no catalog has a page for sensor {sid!r} (looked in {', '.join(str(r) for r in roots)})", None
    if len(found) > 1:
        return None, f"sensor {sid!r} is in more than one catalog ({', '.join(str(p.parent) for p in found)}): which one is meant is not guessed", None
    raw, why = _read(found[0])
    if why:
        return None, why, None
    if not isinstance(raw, dict):
        return None, f"{found[0]} is not a JSON object", None
    name = raw.get("name") if isinstance(raw.get("name"), str) and raw["name"].strip() else None
    driver = raw.get("driver")
    if driver is None:
        return None, None, name
    if not (isinstance(driver, str) and ID.match(driver)):
        return None, f"{found[0]}: `driver` must be a driver id (lower-case letters, digits and hyphens), not {driver!r}", name
    return driver, None, name


def _serial(robot: str, port: str, page: str, units) -> tuple:
    """(serial, reason, label): the unit of `page` on `robot`'s `port`; serial None is a unit that reports none (the reader takes the first device)."""
    here = [(label, u) for label, u in units.items()
            if isinstance(u, dict) and u.get("sensor") == page and isinstance(u.get("where"), dict) and set(u["where"]) == {"robot", "port"}
            and u["where"]["robot"] == robot and str(u["where"]["port"]) == port]
    if not here:
        return None, f"no unit of {page!r} is on {robot}'s port {port!r} (the units file's `where`)", None
    if len(here) > 1:
        return None, f"{len(here)} units of {page!r} are on {robot}'s port {port!r}: {', '.join(sorted(label for label, _ in here))}", None
    serial = here[0][1].get("serial")
    if serial is not None and not (isinstance(serial, str) and serial):
        return None, f"unit {here[0][0]!r} has a serial that is not text: {serial!r}", None
    return serial, None, here[0][0]


def pages(sensors, roots) -> dict:
    """The page half of `readers`, for a robot that is not on its real hardware (a simulated one has no units): `{sensor id: {sensor, page, driver}}` for each sensor that names a page
    with a driver, or `{sensor, page, reason}` when the page cannot be read (in no catalog or two, a bad driver id, not JSON). A sensor that names no page, or a page with no driver, gives nothing."""
    out: dict = {}
    for sid, s in (sensors or {}).items():
        page = s.get("sensor") if isinstance(s, dict) else None
        if not isinstance(page, str):
            continue
        driver, why, _ = _page(page, roots)
        if why is None and driver is None:
            continue
        out[sid] = {"sensor": sid, "page": page, **({"reason": why} if why else {"driver": driver})}
    return out


def readers(robot: str, sensors, roots, units) -> dict:
    """`{sensor id: {sensor, page, driver, serial, port, unit}}` (`unit`: `{label, serial, model, page}`, the unit that was found and the page's name as its model, or None), or `{sensor, page, reason}` where the reader cannot be named, for each sensor of the merged profile's `sensors` that names a
    page with a driver. `roots`: the catalogs' sensor folders (`catalog_roots`); `units`: the units file's path, or None when none is named."""
    out: dict = {}
    table = None
    for sid, s in (sensors or {}).items():
        page = s.get("sensor") if isinstance(s, dict) else None
        if not isinstance(page, str):
            continue
        driver, why, name = _page(page, roots)
        if why is None and driver is None:
            continue
        row = {"sensor": sid, "page": page}
        label = None
        port = s.get("port")
        if why is None and driver in GATE_DRIVERS:
            out[sid] = {**row, "driver": driver, "serial": None, "port": port, "unit": None}
            continue
        if why is None and not (isinstance(port, str) and port):
            why = f"the profile's sensors.{sid} names no `port`, so no unit can be found for it"
        if why is None:
            if table is None:
                if units is None:
                    table = ("no units file is named (the installation's `units`, or its `data`)", None)
                else:
                    raw, bad = _read(Path(units))
                    table = (f"the units file {bad}" if bad else None if isinstance(raw, dict) else f"the units file {units} is not a JSON object", raw)
            if table[0]:
                why = table[0]
            else:
                serial, why, label = _serial(robot, port, page, table[1])
        out[sid] = {**row, "reason": why} if why else {**row, "driver": driver, "serial": serial, "port": port, "unit": {"label": label, "serial": serial, "model": name, "page": page}}
    return out


def for_robot(inst, robot: str, merged, shared: Path) -> dict:
    """`readers` for a robot of the installation: `merged` is the robot's merged profile (a Profile's `data`), `shared` the repository's `sensors/` folder."""
    from runfile.installation import NotNamed
    try:
        units = units_path(inst)
    except NotNamed:
        units = None
    data = getattr(merged, "data", merged)
    return readers(robot, data.get("sensors") if isinstance(data, dict) else None, catalog_roots(inst, shared), units)


def record_plan(sensors) -> dict:
    """What a robot's reader is started with and recorded at, from the merged profile's `sensors` (RFC-0053 Q1 and Q4): `{"streams": [...], "hz": float | None}`. `streams` are the
    `record_streams` of every sensor, in the order first named (the host service starts them with the reader, `--start`); `hz` is the one `record_hz` they name, None when none does
    (the recording then asks for no rate, and the reader's default applies). Sensors that name two rates for the one reader are a ValueError: nothing is guessed."""
    streams, rates = [], set()
    for entry in (sensors or {}).values():
        if not isinstance(entry, dict):
            continue
        streams += [n for n in entry.get("record_streams") or [] if n not in streams]
        if entry.get("record_hz") is not None:
            rates.add(float(entry["record_hz"]))
    if len(rates) > 1:
        raise ValueError(f"the profile's sensors name {len(rates)} recording rates ({', '.join(f'{r:g}' for r in sorted(rates))} Hz) for one reader: record_hz is one number")
    return {"streams": streams, "hz": next(iter(rates), None)}
