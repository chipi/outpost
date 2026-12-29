"""Which registered robots carry a sensor, and the angle each one's profile gives it. A profile says which page a sensor of the robot is by `sensors.<id>.sensor`; one that names none is not
guessed. Read at the request, so a changed profile shows at once; read only, the profile stays the one place of a robot's value (AGENTS.md rule 1)."""
from __future__ import annotations

from runfile import registry
from runfile.profile import load_profile

VARIANTS = ("sim", "real")
ANGLE = "fov_deg"


def _row(entry: dict) -> dict:
    said = entry.get("provenance") if isinstance(entry.get("provenance"), dict) else {}
    why = entry.get("page_why") if isinstance(entry.get("page_why"), dict) else {}
    return {"angle_deg": entry.get(ANGLE), "from": said.get(ANGLE), "why": why.get(ANGLE)}


def of(inst) -> dict:
    """{sensor page: [{robot, entry, sim, real}]}: `sim` and `real` are {angle_deg, from, why}, null where the variant has no such sensor. A robot whose profile cannot be read is
    left out: Mission Control is where that is said."""
    out: dict = {}
    for name in registry.names(inst):
        rows: dict = {}
        for variant in VARIANTS:
            try:
                sensors = load_profile(registry.profile_file(name, inst), variant).data.get("sensors") or {}
            except (LookupError, OSError, ValueError):
                continue
            for entry, s in sensors.items():
                if isinstance(s, dict) and isinstance(s.get("sensor"), str) and s.get("kind", entry) == "range":
                    rows.setdefault((s["sensor"], entry), dict.fromkeys(VARIANTS))[variant] = _row(s)
        for (page, entry), both in rows.items():
            out.setdefault(page, []).append({"robot": name, "entry": entry, **both})
    return out
