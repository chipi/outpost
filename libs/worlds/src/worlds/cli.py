"""outpost-world: make a world from words, build one from its steps, check it for a robot, draw its floor plan. No simulator. Only `make --planner` asks a model, and that may cost money.

    outpost-world list                                  the example worlds
    outpost-world build NAME|FILE [--robot PROFILE] [--out FOLDER]
    outpost-world make "a small cafe with six tables" --planner planner.json | --script answers.json [--on NAME|FILE] [--out FOLDER]"""

import argparse
import json
import math
import sys
from html import escape
from pathlib import Path

from . import build, check, designer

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
            f'<rect x="{x0}" y="{-y1}" width="{x1 - x0}" height="{y1 - y0}" fill="{hexa(scene["ground"]["colour"])}"/>{"".join(body)}'
            f'<circle cx="{sx}" cy="{-sy}" r="{r}" fill="#f59632"/><line x1="{sx}" y1="{-sy}" x2="{sx + 2 * r * math.cos(turn)}" y2="{-sy - 2 * r * math.sin(turn)}" stroke="#f59632" stroke-width="{r / 2}"/></svg>')


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="outpost-world", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="verb", required=True)
    sub.add_parser("list")
    b = sub.add_parser("build")
    b.add_argument("world")
    b.add_argument("--robot", type=Path, default=PROFILE, help="a robot's profile.json (its simulator values are used)")
    b.add_argument("--out", type=Path, help="write scene.json, world.json and plan.svg here")
    m = sub.add_parser("make")
    m.add_argument("text")
    how = m.add_mutually_exclusive_group(required=True)
    how.add_argument("--planner", type=Path, help="planner.json: the model proxy, the model's name and the file its token is in; its calls may cost money")
    how.add_argument("--script", type=Path, help="a JSON list of answers in place of a model: free")
    m.add_argument("--on", help="change this world (an example's name or a world.json) instead of making a new one")
    m.add_argument("--robot", type=Path, default=PROFILE)
    m.add_argument("--out", type=Path)
    m.add_argument("--detail", choices=list(designer.DETAIL), help="how much a new world gets beyond the words; with it the place is designed before it is built")
    m.add_argument("--style", default="", help="how it should look, in your own words")
    m.add_argument("--thoughts", type=int, default=8, help="how often the model may be asked at most (default 8)")
    a = ap.parse_args(argv)
    if a.verb == "make":
        return make(a)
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
        write(d, a.out)
    return 0


def write(description: dict, out: Path) -> None:
    scene = build.build(description)
    out.mkdir(parents=True, exist_ok=True)
    (out / "scene.json").write_text(build.canonical(scene))
    (out / "world.json").write_text(json.dumps(description, indent=1, ensure_ascii=False) + "\n")
    (out / "plan.svg").write_text(plan_svg(scene))
    print(f"written to {out}")


def make(a) -> int:
    """A world from words, each step said as it is built. 0: made; 1: not made, with the reason; 2: it could not be tried."""
    import time

    from runfile.profile import load_profile

    try:
        model = designer.Script(json.loads(a.script.read_text())) if a.script else designer.load(a.planner)
        if model is None:
            raise ValueError(f"there is no {a.planner}")
        robot = check.robot_of(load_profile(a.robot, "sim"))
        d = designer.Designer(a.text, designer.planner(model), description=read(a.on) if a.on else None, robot=robot, now=time.time(), by=model.model, detail=a.detail, style=a.style, budget={"thoughts": a.thoughts})
    except (OSError, ValueError) as exc:
        print(f"outpost-world: {exc}", file=sys.stderr)
        return 2
    d.propose(time.time())
    while True:
        while d.state == "asking":
            print("? " + d.asked["question"] + (f" ({' / '.join(d.asked['options'])})" if d.asked["options"] else ""))
            try:
                d.reply(input("> ") or "you choose", time.time())
            except EOFError:
                d.stop("nobody answered", time.time())
        if d.state == "proposed":
            d.start(time.time())
        if not d.ready():
            break
        print(f"- {d.current()['say']}", flush=True)
        d.work(time.time())
    for s in d.steps:
        if s.get("result", {}).get("state") == "refused":
            print(f"  refused once: {s['result']['reason']}")
    print(d.answer)
    print(f"asked {d.by} {d.thoughts} time{'s' if d.thoughts != 1 else ''}")
    if a.out and d.description is not None:
        write(d.description, a.out)
    return 0 if d.state == "done" else 1


if __name__ == "__main__":
    sys.exit(main())
