"""outpost-runner playback RUN --position: a recorded drive's position found again by this checkout's code, without driving (RFC-0067 4.2).

RUN is a run's folder with `inputs.jsonl` (`outpost-runner challenge --inputs`) and `truth.jsonl`, or an inputs file with --truth. The robot's own program plays the recording; the truth is read here, in
another program, and never reaches it (ADR-0022). It prints one JSON line:

    apart       how far this code's positions lie from the drive's own at its corrections: with the code that drove, nothing
    error_m     how far they lie from the truth over the drive: the median and the worst moment
    drove_m     the same for the drive's own positions, at its corrections only (a recording keeps no others)

It says no pass or fail. To compare two codes, run it in both checkouts on the same recordings. With `--set NAME --as old|new` each answer is also kept, whole, at
<data>/playbacks/NAME/old|new/<drive>.json, where the Observatory's page `/drives?set=NAME` reads the two side by side.
"""

import argparse
import bisect
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from outpost_runner import robots
from runfile import build, childenv
from runfile.catalog import default_data

KEEP_MAX = 800              # points of a line a page draws, as the debrief's map has
HERE = Path(__file__).resolve().parent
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


def drive_name(inputs: Path, truth: Path | None) -> str | None:
    """The run the drive is known by (robot/scene/run), from the record beside its truth (a goal's runner.json, a challenge's result.json), or None."""
    for name, key in (("runner.json", "key"), ("result.json", "run")):
        for folder in dict.fromkeys(f.parent for f in (truth, inputs) if f):
            try:
                found = json.loads((folder / name).read_text()).get(key)
            except (OSError, ValueError, AttributeError):
                continue
            if isinstance(found, str) and found.count("/") == 2:
                return found
    return None


def kept(answer: dict, truth: list, key: str, code: str, row: dict) -> dict:
    """What the Observatory draws of one played drive: the believed positions and the true ones, `t` in seconds from the start, thinned to KEEP_MAX, with how far off each was."""
    wall, started = answer["about"]["wall_ns"], answer["started"]
    points = [(wall + round((t - started) * 1e9), p) for t, p in answer["trail"]]
    points, true = thinned(points), thinned([(t, p) for t, p in truth if points[0][0] <= t <= points[-1][0]])
    off = [error([p], truth) for p in points]
    return {"playback": 1, "run": key, "code": code, "error_m": row["error_m"], "drove_m": row["drove_m"],
            "points": [[round((t - wall) / 1e9, 3), *(round(v, 4) for v in p[:3]), o and o["worst"]] for (t, p), o in zip(points, off)],
            "truth": [[round((t - wall) / 1e9, 3), *(round(v, 4) for v in p[:3])] for t, p in true]}


def thinned(rows: list) -> list:
    step = max(1, -(-len(rows) // KEEP_MAX))
    out = rows[::step]
    return out if not rows or out[-1] is rows[-1] else [*out, rows[-1]]


def main() -> int:
    ap = argparse.ArgumentParser(prog="outpost-runner playback", description=__doc__.split("\n\n")[0], allow_abbrev=False)
    ap.add_argument("run", type=Path, help="a run's folder, or its inputs file")
    ap.add_argument("--position", action="store_true", required=True, help="the position alone, the one kind there is")
    ap.add_argument("--truth", type=Path, help="the drive's truth.jsonl (default: beside the inputs; none: no error is said)")
    ap.add_argument("--variant", default="sim")
    ap.add_argument("--set", help="keep the answer in this set of played drives, for the Observatory (letters, digits, `.`, `_`, `-`)")
    ap.add_argument("--as", dest="side", choices=("old", "new"), help="with --set: which of the two codes this checkout is")
    ap.add_argument("--data", type=Path, default=default_data(), help="with --set: the data folder (default: the installation's)")
    robots.add_robot_arg(ap)
    robots.add_profile_version_arg(ap)
    args = ap.parse_args()
    if bool(args.set) != bool(args.side):
        ap.error("--set and --as go together")
    if args.set and (not re.fullmatch(r"[A-Za-z0-9_.-]+", args.set) or ".." in args.set or args.set == "."):
        ap.error(f"--set is letters, digits, `.`, `_` and `-`, not {args.set!r}")
    if args.set and args.data is None:
        ap.error("--set needs a data folder: --data, or `data` in the installation file")
    robots.select(args.robot)
    robots.pin_profile_version(args.profile_version)
    inputs = args.run / "inputs.jsonl" if args.run.is_dir() else args.run
    if not inputs.is_file():
        raise SystemExit(f"playback: {inputs} is not there: the drive was not recorded (outpost-runner challenge --inputs)")
    path = args.truth or inputs.parent / "truth.jsonl"
    truth = [(r["wall_ns"], r["pose"]) for r in map(json.loads, path.read_text().splitlines()) if r.get("pose")] if path.is_file() else None
    if args.set:
        ours, robots_own = build.commit(HERE, 40), build.commit(robots.profile_file().parent, 40)
        if robots_own and robots_own != ours:      # the installation names another checkout's robot: its settings would be played, and this checkout's name written on the answer
            raise SystemExit(f"playback: the robot's profile is from another checkout ({robots.profile_file()}, {robots_own[:12]}) than this program ({(ours or build.UNKNOWN)[:12]}): "
                             f"name this checkout's registration in the installation file, or two sides may be the same code")
    answer = play(inputs, robots.get().NAME, args.variant, robots.profile_file())
    row = result(answer, truth)
    if args.set:
        key = drive_name(inputs, path if path.is_file() else None)
        if key is None or not row.get("error_m"):
            raise SystemExit("playback: --set keeps a drive with its truth and its record (runner.json or result.json) beside it: the page shows how far off each code was")
        out = args.data / "playbacks" / args.set / args.side / f"{key.replace('/', '~')}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.with_suffix(".part")
        part.write_text(json.dumps(kept(answer, truth, key, (build.commit(HERE, 12) or build.UNKNOWN) + (build.DIRTY if build.dirty(HERE) else ""), row)))
        part.replace(out)
    print(json.dumps({"run": str(args.run), "robot": args.robot, **row}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
