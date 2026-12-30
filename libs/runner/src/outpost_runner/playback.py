"""outpost-runner playback RUN --position: a recorded drive's position found again by this checkout's code, without driving (RFC-0067 4.2).

RUN is a run's folder with `inputs.jsonl` (`outpost-runner challenge --inputs`) and `truth.jsonl`, or an inputs file with --truth. The robot's own program plays the recording; the truth is read here, in
another program, and never reaches it (ADR-0022). It prints one JSON line:

    apart       how far this code's positions lie from the drive's own at its corrections: with the code that drove, nothing
    error_m     how far they lie from the truth over the drive: the median and the worst moment
    drove_m     the same for the drive's own positions, at its corrections only (a recording keeps no others)

It says no pass or fail. To compare two codes, run it in both checkouts on the same recordings.
"""

import argparse
import bisect
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from outpost_runner import robots
from runfile import childenv

NEAR_NS = 60_000_000        # a truth sample farther than this from a position is not its truth


def error(points: list, truth: list) -> dict | None:
    """`points` [(wall_ns, pose)] against `truth` [(wall_ns, pose)], both in time order: metres, the median and the worst, and how many had a truth near them."""
    at = [t for t, _ in truth]
    off = []
    for t, pose in points:
        k = bisect.bisect(at, t)
        near = min((j for j in (k - 1, k) if 0 <= j < len(at)), key=lambda j: abs(at[j] - t), default=None)
        if near is not None and abs(at[near] - t) <= NEAR_NS:
            off.append(math.dist(pose[:2], truth[near][1][:2]))
    off.sort()
    return {"median": round(off[len(off) // 2], 4), "worst": round(off[-1], 4), "of": len(off)} if off else None


def play(inputs: Path, robot: str, variant: str, profile: Path) -> dict:
    with tempfile.TemporaryDirectory(prefix="playback-") as tmp:
        out = Path(tmp) / "answer.json"
        cmd = [*robots.navigator_command("PAYLOAD", robot), "--play", str(inputs), "--profile", str(profile), "--variant", variant, "--out", str(out)]
        done = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, env=childenv.inherit(os.environ)[0])
        if done.returncode != 0:
            raise SystemExit(f"playback: the robot's program ended {done.returncode}: {done.stderr.strip()[-600:]}")
        return json.loads(out.read_text())


def result(answer: dict, truth: list | None) -> dict:
    row = {"apart": answer["apart"], "corrections": sum(f["taken"] for f in answer["fixes"]), "closures_not_played": answer["closures"]}
    wall, started = answer["about"].get("wall_ns"), answer.get("started")
    if truth and wall is not None:
        def at(t):
            return wall + round((t - started) * 1e9)
        row["error_m"] = error([(at(t), p) for t, p in answer["trail"]], truth)
        row["drove_m"] = error([(at(f["t"]), f["was"]) for f in answer["fixes"] if f["was"]], truth)
    return row


def main() -> int:
    ap = argparse.ArgumentParser(prog="outpost-runner playback", description=__doc__.split("\n\n")[0], allow_abbrev=False)
    ap.add_argument("run", type=Path, help="a run's folder, or its inputs file")
    ap.add_argument("--position", action="store_true", required=True, help="the position alone, the one kind there is")
    ap.add_argument("--truth", type=Path, help="the drive's truth.jsonl (default: beside the inputs; none: no error is said)")
    ap.add_argument("--variant", default="sim")
    robots.add_robot_arg(ap)
    robots.add_profile_version_arg(ap)
    args = ap.parse_args()
    robots.select(args.robot)
    robots.pin_profile_version(args.profile_version)
    inputs = args.run / "inputs.jsonl" if args.run.is_dir() else args.run
    if not inputs.is_file():
        raise SystemExit(f"playback: {inputs} is not there: the drive was not recorded (outpost-runner challenge --inputs)")
    path = args.truth or inputs.parent / "truth.jsonl"
    truth = [(r["wall_ns"], r["pose"]) for r in map(json.loads, path.read_text().splitlines()) if r.get("pose")] if path.is_file() else None
    print(json.dumps({"run": str(args.run), "robot": args.robot, **result(play(inputs, robots.get().NAME, args.variant, robots.profile_file()), truth)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
