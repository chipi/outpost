"""outpost-world: build a world from its steps, check it for a robot, draw its floor plan. No simulator, no model.

    outpost-world list                                  the example worlds
    outpost-world build NAME|FILE [--robot PROFILE] [--out FOLDER]"""

import argparse
import json
import math
import sys
from html import escape
from pathlib import Path

from . import build, check
from .catalogue import COLOURS

EXAMPLES = Path(__file__).parent / "examples"
PROFILE = Path(__file__).resolve().parents[4] / "robots" / "nxt-shooterbot" / "profile.json"


def read(name: str) -> dict:
    path = EXAMPLES / f"{name}.json"
    return json.loads((path if path.is_file() else Path(name)).read_text())


def plan_svg(scene: dict) -> str:
    """The world from straight above, 1 m a unit, low things first."""
    x0, x1, y0, y1 = scene["bounds"]
    hexa = lambda c: "#" + "".join(f"{round(v * 255):02x}" for v in c[:3])
    def shape(b, extra=""):
        if b.get("shape") == "cylinder":
            return f'<circle cx="{b["cx"]}" cy="{-b["cy"]}" r="{b["hx"]}" fill="{hexa(b["colour"])}"{extra}/>'
        return (f'<rect x="{b["cx"] - b["hx"]:.4f}" y="{-b["cy"] - b["hy"]:.4f}" width="{2 * b["hx"]:.4f}" height="{2 * b["hy"]:.4f}" fill="{hexa(b["colour"])}"'
                f' transform="rotate({-math.degrees(b["yaw"]):.3f} {b["cx"]} {-b["cy"]})"{extra}/>')
    sx, sy, turn = scene["starts"]["default"]
    ring = f' stroke="#fff" stroke-width="{max(x1 - x0, y1 - y0) / 500:.4f}"'
    body = [shape(m) for m in scene.get("markings", [])] + [shape(b) for b in sorted(scene["boxes"], key=lambda b: b["z1"])] + [shape(build.as_box(o), ring) for o in scene.get("objects", [])]
    r = max(0.1, (x1 - x0) / 150)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0 - 0.3} {-y1 - 0.3} {x1 - x0 + 0.6} {y1 - y0 + 0.6}"><title>{escape(scene["name"])}</title>'
            f'<rect x="{x0}" y="{-y1}" width="{x1 - x0}" height="{y1 - y0}" fill="{hexa(COLOURS[build.GROUNDS[scene["ground"]]])}"/>{"".join(body)}'
            f'<circle cx="{sx}" cy="{-sy}" r="{r}" fill="#f59632"/><line x1="{sx}" y1="{-sy}" x2="{sx + 2 * r * math.cos(turn)}" y2="{-sy - 2 * r * math.sin(turn)}" stroke="#f59632" stroke-width="{r / 2}"/></svg>')


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="outpost-world", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="verb", required=True)
    sub.add_parser("list")
    b = sub.add_parser("build")
    b.add_argument("world")
    b.add_argument("--robot", type=Path, default=PROFILE, help="a robot's profile.json (its simulator values are used)")
    b.add_argument("--out", type=Path, help="write scene.json, world.json and plan.svg here")
    a = ap.parse_args(argv)
    if a.verb == "list":
        for p in sorted(EXAMPLES.glob("*.json")):
            print(f"{p.stem:16} {json.loads(p.read_text())['name']}")
        return 0
    from runfile.profile import load_profile
    try:
        d = read(a.world)
        scene, facts = build.build(d), check.check(d, check.robot_of(load_profile(a.robot, "sim")))
    except (OSError, ValueError) as exc:
        print(f"outpost-world: {exc}", file=sys.stderr)
        return 2
    print(f"{scene['name']}: {facts['size_m'][0]:g} x {facts['size_m'][1]:g} m, {facts['shapes']} shapes from {len(d['steps'])} steps")
    if facts["reach"] is not None:
        print(f"the robot reaches {facts['reach']:.0%} of the free floor" + (f", {facts['reach_with_surprises']:.0%} with the things not on its map" if facts["reach_with_surprises"] is not None else ""))
    for n in facts["notes"]:
        print("- " + n)
    print("for missions: " + ("not tried in the simulator yet" if facts["missions"] else "not yet"))
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "scene.json").write_text(build.canonical(scene))
        (a.out / "world.json").write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n")
        (a.out / "plan.svg").write_text(plan_svg(scene))
        print(f"written to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
