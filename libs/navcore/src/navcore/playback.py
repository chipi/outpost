"""A recorded drive's position, found again by today's code (RFC-0067 section 4.2, the position alone): the rows of `inputs.jsonl` (`runfile.told`) given to a localisation plugin in the order they came,
with no robot, no thread and no goal. What the program did at its own moments (asked for a correction, took the map, was placed, commanded a speed) is done again at the same rows.

    fixes = play(rows, plugin)      # one Fix for each correction the drive asked for: what this code answers, and what the drive's did
    trail: list given to `play`     # the believed position after each state of the wheels, (the drive's clock, pose)
    apart(fixes)                    # how far the two lie from each other

The same code must give the drive's own positions; if it does not, something it used is not in the file, and the recording gives no answer (4.4). A plugin that asks its map service is answered with what
the service said then (`Answers`). It never says pass or fail, and it reads no truth.

A robot's course navigator is the program that runs it (`--play FILE --profile P --out OUT`, `main` below): it has the robot's plugins. `outpost-runner playback` starts it and measures the trail
against the truth, which this module never gets.

Not played: a look for a place to map from (`settle`), which moves no belief; and a loop closure taken by landmarks, which another part of the navigator decides (`closures` counts them).
"""

import argparse
import dataclasses
import json
import math
import sys
from pathlib import Path

from navcore.client import odom_pose
from navcore.clock import use


@dataclasses.dataclass(frozen=True)
class Fix:
    i: int                      # the row of the drive's own answer
    t: float                    # its time, the drive's clock
    taken: bool
    pose: tuple | None
    was_taken: bool             # what the drive answered
    was: tuple | None


class NotInTheRecording(RuntimeError):
    """The plugin asked its map service something the drive did not ask at that moment."""


class Answers:
    """The map service as the drive heard it: a call is answered with the recorded answer to the same call between this row and the end of the correction (`fixed`). What arrived while the drive waited
    for that answer is `told` first, as it was then."""

    def __init__(self, rows: list, told=lambda row: None):
        self._rows, self._told, self.at = rows, told, 0

    def call(self, method: str, params: dict | None = None) -> dict:
        for k in range(self.at, len(self._rows)):
            r = self._rows[k]
            if r["kind"] == "note" and r["what"] == "fixed":
                break
            if r["kind"] == "call" and r["method"] == method and r["link"] == "map":
                for passed in range(self.at, k):
                    self._told(passed)
                self.at = k + 1
                if "failed" in r:
                    raise ConnectionError(f"{method}: {r['failed']} in the drive")
                if "error" in r["msg"]:
                    raise RuntimeError(f"{method}: {r['msg']['error']}")
                return r["msg"].get("result", {})
        raise NotInTheRecording(f"{method} was not asked in the drive after row {self.at}")


class Clock:
    """The drive's time at the row being played: what the plugin reads in place of the machine's."""

    def __init__(self):
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now


def read(path) -> list:
    """The rows of a recording. A last line cut short (a program that was killed) is left out."""
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.endswith("\n"):
                break
            rows.append(json.loads(line))
    if not rows or rows[0]["kind"] != "about":
        raise ValueError(f"{path} is no recording of what a navigator was told")
    return rows


def play(rows: list, plugin, clock: Clock | None = None, trail: list | None = None) -> list:
    fixes, got, given = [], None, set()

    def told(k: int) -> None:
        """Row k's message handed to the plugin, once."""
        r = rows[k]
        if k in given or r["kind"] not in ("stream", "call"):
            return
        given.add(k)
        if clock is not None:
            clock.now = r["t"]
        if r["kind"] == "stream" and r["msg"].get("method") == "robot.state":
            s = r["msg"]["params"]
            plugin.on_odom(s["t_ns"], odom_pose(s))
            if trail is not None and (pose := plugin.pose()) is not None:
                trail.append((r["t"], tuple(pose)))
        elif r["kind"] == "call" and r["method"] == "range.view" and hasattr(plugin, "sight"):
            view = (r.get("msg") or {}).get("result")
            if view and view.get("status") == "answer":
                plugin.sight(view["captured_at_ns"], [tuple(p) for p in view["points"]])

    answers = Answers(rows, told)
    plugin.bind(answers if plugin.source else None)
    for k, r in enumerate(rows):
        told(k)
        if r["kind"] != "note":
            continue
        if clock is not None:
            clock.now = r["t"]
        answers.at, what = k + 1, r["what"]
        if what == "commanded":
            plugin.commanded(r["vx"], r["vyaw"], r["vy"])
        elif what == "know" and hasattr(plugin, "know"):
            plugin.know(r["grid"])
        elif what == "place":
            plugin.place(tuple(r["pose"]))
        elif what == "nudge":
            plugin.nudge(r["dx"], r["dy"])
        elif what == "fix":
            got = plugin.fix(lambda **event: None)
        elif what == "fixed":
            pose = plugin.pose()
            fixes.append(Fix(r["i"], r["t"], bool(got), tuple(pose) if pose else None, bool(r["taken"]), tuple(r["pose"]) if r["pose"] else None))
    return fixes


def closures(rows: list) -> int:
    return sum(r["kind"] == "note" and r["what"] == "closure" for r in rows)


def apart(fixes: list) -> dict:
    """How far this code's positions lie from the drive's own: metres and degrees, the middle one and the largest, and how many corrections were answered differently."""
    both = [f for f in fixes if f.pose and f.was]
    m = sorted(math.dist(f.pose[:2], f.was[:2]) for f in both)
    deg = sorted(abs(math.degrees(math.remainder(f.pose[2] - f.was[2], math.tau))) for f in both)
    return {"asked": len(fixes), "answered_otherwise": sum(f.taken != f.was_taken for f in fixes), "placed_otherwise": sum((f.pose is None) != (f.was is None) for f in fixes),
            "m": {"median": m[len(m) // 2], "max": m[-1]} if m else None, "deg": {"median": deg[len(deg) // 2], "max": deg[-1]} if deg else None}


def asked(argv: list | None = None) -> bool:
    return "--play" in (sys.argv[1:] if argv is None else argv)


def main(load, plugins) -> None:
    """The program: `load(variant, path)` reads the profile, `plugins(profile)` makes the robot's plugins, as its navigator does. It writes one JSON object to --out."""
    ap = argparse.ArgumentParser(description="a recorded drive's position found again by this code (RFC-0067)", allow_abbrev=False)
    ap.add_argument("--play", type=Path, required=True, metavar="FILE", help="the recording (a run's inputs.jsonl)")
    ap.add_argument("--profile", type=Path, required=True)
    ap.add_argument("--variant", default="sim")
    ap.add_argument("--out", type=Path, required=True, metavar="FILE", help="where the answer goes: `apart`, `fixes`, `trail`, `closures`, `about`")
    a = ap.parse_args()
    rows, clock, trail = read(a.play), Clock(), []
    clock.now = rows[0]["t"]
    before = use(clock)
    try:
        fixes = play(rows, plugins(load(a.variant, a.profile))["localisation"], clock, trail)
    finally:
        use(before)
    a.out.write_text(json.dumps({"apart": apart(fixes), "fixes": [dataclasses.asdict(f) for f in fixes], "trail": trail, "closures": closures(rows), "about": rows[0]["about"], "started": rows[0]["t"]}))
