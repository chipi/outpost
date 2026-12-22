"""The header of a run a Workshop recording opens (RFC-0042's amendment of 2026-12-22, A1 and A5): the key, the stand, the kind and the Workshop's part of
`session`. The reader is the run's one writer and adds its own part; this is only data it is given, built from `runfile.keys` and `runfile.sensors.STAND`."""
import re
from datetime import datetime, timezone

from runfile import keys
from runfile.sensors import STAND

SCENE = "unmapped"   # ADR-0013: the scene of a run with no layout


def part(label: str) -> str:
    """The unit's label as a part of a key: lower case letters, digits, - and _ (`keys.PART`); anything else becomes one hyphen. The label as the operator wrote it
    is kept in `session.units`."""
    safe = re.sub(r"[^a-z0-9_-]+", "-", label.lower()).strip("-")
    return safe or "unit"


def build(label: str, sensor: str, role: str, note: str, preset: dict | None, now: datetime | None = None, provenance: dict | None = None) -> dict:
    """{key, robot, scene, kind, session} for a recording (`role` explore) or a snapshot (`role` snapshot, key ending `-snap`), and `provenance` (runfile.provenance.for_unit: the unit's
    page and the unit as stored, RFC-0043 section 3.4) when given."""
    utc = (now or datetime.now(timezone.utc)).strftime("%Y%m%dt%H%M%Sz")
    run = f"{part(label)}-{utc}" + ("-snap" if role == "snapshot" else "")
    return {"key": keys.make_key(STAND, SCENE, run), "robot": {"name": STAND}, "scene": SCENE, "kind": "bench",
            "session": {"role": role, "bench": None, "note": note, "units": [{"label": label, "sensor": sensor}], "preset": preset},
            **({"provenance": provenance} if provenance else {})}
