"""The numbers a page compares before and after a change (WORKSHOP-FROM-THE-VIEWERS R16, ADR-0042 decision 6): the reader measures them, keeps the
reading a controller held and answers the difference and the verdict, so a page only draws them (ADR-0005: nothing is recomputed in a page).

`NUMBERS` is the one table of what is compared and how much change is too small to call: a reading moves a little by itself, and a verdict for that would be
noise. It is the table in libs/sensor/CONTRACT.md ("Comparing a held reading").

Every `tol` below is CHOSEN, NOT MEASURED (the operator kept them for now, 2026-12-17: WORKSHOP-REVIEW-FINDINGS C6). They are set from the first real
camera run: record a still scene of about 60 s with nothing moving, measure how much each number varies on its own over that minute (the /stats channel
of the recording holds the series), and set each tolerance from that spread. Until then a verdict of better, worse or unchanged is a guess at noise."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Number:
    key: str
    label: str
    unit: str
    digits: int  # decimals a page shows
    better: int  # +1 when a higher number is better, -1 when a lower one is, 0 when neither (a wall's distance is not good or bad)
    tol: float  # a change of at most this is "unchanged"
    region: bool  # measured in the connection's region, not the whole frame


NUMBERS = (
    Number("rate", "Rate", "Hz", 1, +1, 1.0, False),
    Number("drops", "Drops, total", "frames", 0, -1, 0.0, False),
    Number("fill", "Fill, whole frame", "%", 1, +1, 0.5, False),
    Number("valid", "Valid share in the region", "%", 1, +1, 0.5, True),
    Number("mean", "Depth in the region, mean", "mm", 1, 0, 0.0, True),
    Number("spread", "Spread in the region", "mm", 2, -1, 0.1, True),
)


def _pct(v):
    return None if v is None else v * 100


def reading(stream: str, snapshot: dict, region: dict | None) -> dict:
    """What is compared now: `snapshot` is the depth stream's `StreamStats.snapshot()`, `region` the connection's region with its stats (or None)."""
    values = {"rate": snapshot.get("rate_hz"), "drops": snapshot.get("drops"), "fill": _pct(snapshot.get("fill")),
              "valid": _pct(region["fill"]) if region else None, "mean": region["mean_mm"] if region else None, "spread": region["std_mm"] if region else None}
    return {"stream": stream, "values": values, "region": {k: region[k] for k in ("x0", "y0", "x1", "y1")} if region else None}


def verdict(n: Number, was, now, was_region, now_region) -> tuple[float | None, dict]:
    """(difference, {status, word}): `status` is the shared status vocabulary (libs/web/status.js)."""
    if was is None or now is None:
        return None, {"status": "unknown", "word": "not comparable"}
    if n.region and was_region != now_region:
        return None, {"status": "unknown", "word": "different region"}
    d = now - was
    if abs(d) <= n.tol:
        return d, {"status": "neutral", "word": "unchanged"}
    if n.better == 0:
        return d, {"status": "info", "word": "changed"}
    return d, {"status": "ok", "word": "better"} if n.better * d > 0 else {"status": "warn", "word": "worse"}


def compare(now: dict | None, held: dict | None) -> list[dict]:
    """A row for each number: its definition, the live value, and, with a held reading, the held value, the difference and the verdict."""
    rows = []
    for n in NUMBERS:
        row = {"key": n.key, "label": n.label, "unit": n.unit, "digits": n.digits, "region": n.region,
               "live": now["values"][n.key] if now else None, "held": None, "difference": None, "verdict": None}
        if held is not None:
            row["held"] = held["values"][n.key]
            row["difference"], row["verdict"] = verdict(n, row["held"], row["live"], held["region"], now["region"] if now else None)
        rows.append(row)
    return rows
