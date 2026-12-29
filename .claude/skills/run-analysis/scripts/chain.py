#!/usr/bin/env python3
"""What the duck knew of an obstacle before it touched it: seen, kept, planned round. Replays the recorded depth frames through the
duck's own sensor code, placed by the simulator's truth. Runs in robots/duck/.venv; analyse_runs.py calls it.

    chain.py RUN_FOLDER RECORDING_FOLDER OBSTACLE CONTACT_T      # JSON on stdout

The frames are read with this checkout's sensor code and thresholds, and the mount and the memory's reach the run recorded."""

from __future__ import annotations

import bisect
import json
import math
import sys
from pathlib import Path

from duck.plugins.tof8x8 import Tof8x8
from runfile import mcapio
from runfile.profile import load_profile

REPO = Path(__file__).resolve().parents[4]
ON_M = 0.04             # a return this near the obstacle's side is a return from it (the pose error and the sensor's noise)
KNOWN_M = 0.05          # a remembered point this near it is a memory of it
LOOKS = ("step_look", "glance")


def lines(path: Path) -> list:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def gap(b: dict, x: float, y: float) -> float:
    """From a point to the box's footprint, 0 inside."""
    dx, dy, c, s = x - b["cx"], y - b["cy"], math.cos(b["yaw"]), math.sin(b["yaw"])
    return math.hypot(max(abs(dx * c + dy * s) - b["hx"], 0), max(abs(-dx * s + dy * c) - b["hy"], 0))


def in_look(t: float, rows: list) -> bool:
    """Was the duck standing for a look: between a step_look and the glance that ended it."""
    last = None
    for r in rows:
        if r["t"] > t:
            break
        if r["event"] in LOOKS:
            last = r["event"]
    return last == "step_look"


def verdict(seen: int, low: int, reach: int, look: int, remembered: float | None) -> str:
    if remembered is not None:
        return "known, touched anyway"
    if not seen:
        return "seen only as low, not kept" if low else "never seen"
    if not reach:
        return "seen only beyond the memory's reach"
    return "seen near only during a look" if look == reach else "seen near, not kept"


def main() -> int:
    folder, recording, name, t_hit = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], float(sys.argv[4])
    data = recording.absolute().parents[3]
    scene = json.loads((data / "scenes" / recording.parent.name / "scene.json").read_text())
    box = next((b for b in scene["boxes"] if b["name"] == name), None)
    if box is None:
        raise SystemExit(f"{name} is not a box of the scene")
    rows, truth = lines(folder / "ticks.jsonl"), lines(folder / "truth.jsonl")
    ticks = [r for r in rows if not r.get("event") and r.get("pose") and r.get("wall_ns")]
    events = [r for r in rows if r.get("event") and r.get("t") is not None and r["t"] <= t_hit]
    cal = next((r for r in rows if r.get("event") == "calibration"), {})
    if not ticks or not truth:
        raise SystemExit("no ticks with a clock, or no truth")
    offset = sorted(r["wall_ns"] - r["t"] * 1e9 for r in ticks)[len(ticks) // 2]
    walls = [r["wall_ns"] for r in truth]
    sensor = Tof8x8(load_profile(REPO / "robots/duck/profile.json", "sim"), mount=cal.get("tof"))
    reach_m = (cal.get("resolved") or {}).get("layer_m") or sensor.layer_m

    def on_it(points: list, pose: list) -> list:
        c, s = math.cos(pose[2]), math.sin(pose[2])
        return [p for p in points if gap(box, pose[0] + p[0] * c - p[1] * s, pose[1] + p[0] * s + p[1] * c) < ON_M]

    seen, near, low, reach, look, first, frames = 0, None, 0, 0, 0, None, 0
    for t, kind, p in mcapio.read(recording):
        if kind != "depth_frame" or t > t_hit or not p.get("state"):
            continue
        frames += 1
        s = p["state"]
        state = {"imu": {"quat": s["quat"]}, "odom": {"position": [0.0, 0.0, s["odom_z"]]}, "frames": {"tof": s["tof"]}}
        pose = truth[min(bisect.bisect_left(walls, offset + t * 1e9), len(truth) - 1)]["pose"]
        hits = on_it(sensor.obstacle_points(p, state, within_m=sensor.range_m), pose)
        low += bool(on_it(sensor.low_points(p, state, within_m=sensor.range_m), pose))
        if hits:
            sx, sy = sensor.sensor_offset(state)
            d = min(math.hypot(h[0] - sx, h[1] - sy) for h in hits)
            seen, near, first = seen + 1, d if near is None else min(near, d), t if first is None else first
            if d <= reach_m:
                reach += 1
                look += in_look(t, events)
    if not frames:
        raise SystemExit("the recording has no depth frame before the contact")
    knew = [r["t"] for r in events if r["event"] == "world" and isinstance(r.get("blocked"), list)
            and any(gap(box, *q[:2]) < KNOWN_M for q in r["blocked"])]
    plans = [r for r in events if r["event"] == "plan" and r.get("path")]
    remembered = round(t_hit - knew[0], 1) if knew else None
    print(json.dumps({
        "obstacle": name, "height_m": round(box["z1"], 3), "frames": frames, "reach_m": reach_m, "seen_frames": seen, "seen_low_frames": low,
        "seen_nearest_m": None if near is None else round(near, 2), "seen_first_before_s": None if first is None else round(t_hit - first, 1),
        "in_reach_frames": reach, "in_look_frames": look, "remembered_before_s": remembered,
        "plan_gap_m": round(min(gap(box, *q[:2]) for q in plans[-1]["path"]), 3) if plans else None,
        "verdict": verdict(seen, low, reach, look, remembered)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
