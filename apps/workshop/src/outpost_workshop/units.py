"""The units file (RFC-0043 section 3.3): the Workshop's, per machine, in the installation's state folder; the label is the key."""
import json
import re
from pathlib import Path

from . import _check as c

REQUIRED = ("sensor", "serial", "hardware_revision", "firmware", "where", "since", "acquired", "status", "history", "calibration", "notes")
OPTIONAL = ("factory_calibration", "camera")
STATUSES = ("ok", "unsure", "broken")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
# `where` is a robot and port, a shelf, a desk, or `on_order` (RFC-0043 section 3.3; `desk` is the cameras' place off the robot)
WHERE_FORMS = ({"robot", "port"}, {"shelf"}, {"desk"})


def _where_value(v, where: str) -> None:
    if v == "on_order":
        return
    if isinstance(v, dict) and set(v) in WHERE_FORMS:
        for k, x in v.items():
            c.text(x, f"{where}.{k}")
        return
    raise ValueError(f"{where} must be \"on_order\" or an object of {{robot, port}}, {{shelf}} or {{desk}}, not {v!r}")


def _opt_text(v, where: str) -> None:
    if v is not None:
        c.text(v, where)


def validate_units(raw, where: str = "units", sensor_ids=None) -> None:
    """Raise ValueError naming the path of the first thing wrong. With `sensor_ids` (the catalog's ids), a unit that names another
    sensor is refused, naming the unit and the sensor."""
    if not isinstance(raw, dict):
        raise ValueError(f"{where} must be an object of label: unit")
    for label, u in raw.items():
        w = f"{where}.{label}"
        if not (isinstance(label, str) and label.strip()):
            raise ValueError(f"{where}: a label must be a non-empty string, not {label!r}")
        c.obj(u, w, REQUIRED, OPTIONAL)
        c.text(u["sensor"], f"{w}.sensor")
        if sensor_ids is not None and u["sensor"] not in sensor_ids:
            raise ValueError(f"{w}.sensor: unit {label!r} names sensor {u['sensor']!r}, which has no page (the pages are {sorted(sensor_ids)})")
        for k in ("serial", "hardware_revision", "firmware"):
            _opt_text(u[k], f"{w}.{k}")
        _where_value(u["where"], f"{w}.where")
        c.date(u["since"], f"{w}.since")
        c.date(u["acquired"], f"{w}.acquired", nullable=True)
        if u["status"] not in STATUSES:
            raise ValueError(f"{w}.status must be one of {list(STATUSES)}, not {u['status']!r}")
        c.array(u["history"], f"{w}.history")
        for i, h in enumerate(u["history"]):
            hw = f"{w}.history[{i}]"
            c.obj(h, hw, ("at", "where", "by"))
            c.date(h["at"], f"{hw}.at")
            _where_value(h["where"], f"{hw}.where")
            c.text(h["by"], f"{hw}.by")
        _calibration(u["calibration"], f"{w}.calibration")
        if not isinstance(u["notes"], str):
            raise ValueError(f"{w}.notes must be a string")
        _factory(u.get("factory_calibration"), f"{w}.factory_calibration")
        _camera(u.get("camera"), f"{w}.camera")


def _calibration(v, where: str) -> None:
    if not isinstance(v, dict):
        raise ValueError(f"{where} must be an object")
    for name, e in v.items():
        c.obj(e, f"{where}.{name}", ("value", "evidence"))
        c.array(e["evidence"], f"{where}.{name}.evidence")


MOUNT_SOURCES = ("measured", "assumed")


def _camera(v, where: str) -> None:
    """The camera beside a unit and how it is mounted against it (the operator's answer 8 of 2026-12-23: the zone grid of a time-of-flight unit laid over a camera image): the camera's unit label, its
    offset from this unit's sensor in millimetres (x to the right, y down, z forward, both looking the same way) and its yaw and pitch in degrees, whether the mount was `measured` or is `assumed`,
    and the day it was recorded."""
    if v is None:
        return
    c.obj(v, where, ("unit", "mount", "source", "recorded"), ("note",))
    c.text(v["unit"], f"{where}.unit")
    c.obj(v["mount"], f"{where}.mount", ("offset_mm", "yaw_deg", "pitch_deg"))
    off = v["mount"]["offset_mm"]
    if not (isinstance(off, list) and len(off) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in off)):
        raise ValueError(f"{where}.mount.offset_mm must be three numbers [x, y, z] in millimetres, not {off!r}")
    for k in ("yaw_deg", "pitch_deg"):
        x = v["mount"][k]
        if not (isinstance(x, (int, float)) and not isinstance(x, bool) and -180 <= x <= 180):
            raise ValueError(f"{where}.mount.{k} must be a number of degrees from -180 to 180, not {x!r}")
    if v["source"] not in MOUNT_SOURCES:
        raise ValueError(f"{where}.source must be one of {list(MOUNT_SOURCES)}, not {v['source']!r}")
    c.date(v["recorded"], f"{where}.recorded")
    if "note" in v:
        c.text(v["note"], f"{where}.note")


def _factory(v, where: str) -> None:
    """The factory calibration read at first confirmation (RFC-0042 section 3.4): the file, its hash (the reader's, or null with the reason it is not yet read) and when it was read."""
    if v is None:
        return
    c.obj(v, where, ("file", "sha256", "read_at"), ("sha256_reason",))
    c.text(v["file"], f"{where}.file")
    if v["sha256"] is None:
        # the hash is the reader's (canonical JSON of what `calibration.read` returns); a saved text dump cannot reproduce it, so null says so
        c.text(v.get("sha256_reason"), f"{where}.sha256_reason (required when sha256 is null)")
    elif "sha256_reason" in v:
        raise ValueError(f"{where}.sha256_reason is only for a null sha256")
    elif not (isinstance(v["sha256"], str) and SHA256.match(v["sha256"])):
        raise ValueError(f"{where}.sha256 must be 64 lowercase hex digits, or null with a sha256_reason, not {v['sha256']!r}")
    c.date(v["read_at"], f"{where}.read_at")


def load_units(path, sensor_ids=None) -> dict:
    """Read and check the units file; the error names the file."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        raise ValueError(f"{path}: not JSON: {e}") from None
    validate_units(raw, str(path), sensor_ids)
    return raw
