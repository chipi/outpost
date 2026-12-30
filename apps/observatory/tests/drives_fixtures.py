"""Played drives as `outpost-runner playback --set --as` leaves them (RFC-0067), written by hand: the Observatory may not import the runner."""

import json
from pathlib import Path


def kept(data: Path, name: str, side: str, run: str, off: float, *, worst=None, code="abc123", n=50, **over) -> Path:
    """One side of one drive along x, believed `off` metres to its left; returns the file."""
    p = Path(data) / "playbacks" / name / side / f"{run.replace('/', '~')}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    truth = [[0.2 * k, 0.02 * k - 0.5, 0.0, 0.0] for k in range(n)]
    doc = {"playback": 1, "run": run, "code": code, "error_m": {"median": off, "worst": worst if worst is not None else off, "of": n}, "drove_m": None,
           "points": [[t, x, y + off, yaw, off] for t, x, y, yaw in truth], "truth": truth, **over}
    p.write_text(json.dumps(doc))
    return p
