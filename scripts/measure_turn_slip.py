#!/usr/bin/env python3
"""How far a wheeled robot is carried backwards for each radian it turns, that its wheel counts do not show: `localisation.odometry.turn_slip_m_per_rad`,
from recorded simulator runs. Read only; starts nothing.

    python3 scripts/measure_turn_slip.py RUN [RUN ...]       each RUN a folder of a goal run with ticks.jsonl (the belief) and truth.jsonl (the simulator's truth)

The belief must be dead reckoning alone, made with no slip in the profile. One number is fitted to the whole of every path (least squares on the position error, not on ticks, whose
timing noise is larger than the slip). It is judged with one group of runs left out at a time: runs with the same start pose are one group, since they repeat one another."""

import bisect
import json
import math
import statistics
import sys
from pathlib import Path


def turned(a: float, b: float) -> float:
    return math.remainder(b - a, math.tau)


def path_of(folder: Path):
    """[(belief x, y, truth x, y, ux, uy)]: ux, uy is where one metre a radian of slip would have put the belief by then. None for a run too short to say anything."""
    truth = [r for r in map(json.loads, (folder / "truth.jsonl").read_text().splitlines()) if r.get("pose")]
    ticks = [r for r in map(json.loads, (folder / "ticks.jsonl").read_text().splitlines()) if not r.get("event") and r.get("pose") and r.get("odom_raw_t_ns")]
    at = [r["wall_ns"] for r in truth]
    rows, last, ux, uy = [], None, 0.0, 0.0
    for r in ticks:
        t = r["odom_raw_t_ns"]
        i = bisect.bisect_right(at, t)
        if not 0 < i < len(at):
            continue
        a, b, f = truth[i - 1]["pose"], truth[i]["pose"], (t - at[i - 1]) / max(at[i] - at[i - 1], 1)
        x, y, yaw = r["pose"]
        if last is not None:
            d = turned(last, yaw)
            ux, uy = ux - abs(d) * math.cos(last + d / 2), uy - abs(d) * math.sin(last + d / 2)
        last = yaw
        rows.append((x, y, a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), ux, uy))
    return rows if len(rows) >= 20 else None


def fit(paths) -> float:
    num = sum(u * (tx - x) + v * (ty - y) for rows in paths for x, y, tx, ty, u, v in rows)
    return num / sum(u * u + v * v for rows in paths for *_, u, v in rows)


def errors(rows, slip: float) -> list:
    return [math.hypot(x + slip * u - tx, y + slip * v - ty) for x, y, tx, ty, u, v in rows]


def main(argv) -> int:
    if not argv or argv[0].startswith("-"):
        print(__doc__)
        return 2
    runs = {}
    for name in argv:
        rows = path_of(Path(name))
        if rows is None:
            print(f"too short, left out: {name}")
        else:
            runs[name] = rows
    groups = {}
    for name, rows in runs.items():
        groups.setdefault((round(rows[0][2], 1), round(rows[0][3], 1)), []).append(name)
    if len(groups) < 3:
        print(f"{len(groups)} different starts: 3 or more are needed to judge the number on runs it was not fitted to")
        return 1
    before, after, slips = [], [], []
    for names in groups.values():
        slips.append(fit([rows for n, rows in runs.items() if n not in names]))
        for n in names:
            before.append(errors(runs[n], 0.0))
            after.append(errors(runs[n], slips[-1]))
    say = lambda e: (f"at the end {100 * statistics.median(q[-1] for q in e):.1f} cm median, {100 * max(q[-1] for q in e):.1f} worst; "   # noqa: E731
                     f"largest on the way {100 * statistics.median(max(q) for q in e):.1f} median, {100 * max(max(q) for q in e):.1f} worst")
    print(f"{len(runs)} runs from {len(groups)} starts")
    print(f"turn_slip_m_per_rad {fit(runs.values()):.4f}  ({min(slips):.4f} to {max(slips):.4f} with one start left out)")
    print(f"position error with none:            {say(before)}")
    print(f"position error with it, held out:    {say(after)}")
    print(f"worse with it: {sum(a[-1] > b[-1] for a, b in zip(after, before))} of {len(runs)} runs")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
