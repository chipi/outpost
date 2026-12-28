"""outpost-gate for the robots whose gate program lives in this environment (ADR-0041 decision 4): `--robot R --env E --bind HOST:PORT`.

The robot's own `robot.json` names its gate program (`backend`): the NXT's (this package's web.py: the brick link, the page and the recorder) or
the EV3's workstation program on MuJoCo (apps/ev3-gate/ev3_sim.py, loaded by path, so the brick's file is unchanged). A robot with no folder
beside this checkout (the packaged image on a machine near the NXT) is the NXT's. The flags are one set: outpost_gate.args.add_common, then the
program's own."""

import argparse
import importlib.util
import json
import sys
from pathlib import Path

from outpost_gate.args import add_common, parse_bind

REPO = Path(__file__).resolve().parents[4]      # robots/<robot>/src/outpost_brick/cli.py: the checkout, or nothing useful in an installed image


def backend_of(robot: str) -> str | None:
    """`backend` of robots/<robot>/robot.json in this checkout; None when there is no such file (an installed image)."""
    try:
        return json.loads((REPO / "robots" / robot / "robot.json").read_text()).get("backend")
    except (OSError, ValueError):
        return None


def parser() -> argparse.ArgumentParser:
    from outpost_brick import web
    ap = argparse.ArgumentParser(prog="outpost-gate", description=__doc__.split("\n\n")[0])
    add_common(ap)
    web.add_arguments(ap)
    ap.add_argument("--model", type=Path, help="the EV3's MuJoCo model (robots/<robot>/robot.xml); the EV3's program only")
    ap.add_argument("--takeover", action="append", default=[], metavar="NAME", help="a client name that may take the lease over (repeatable); the EV3's program only")
    return ap


def run_ev3(args, ap: argparse.ArgumentParser) -> None:
    if args.env != "mujoco" or args.fake:
        ap.error("this robot's gate program runs here only as --env mujoco: the real EV3's is ev3_gate.py, on the brick")
    if args.truth_listen is None or args.world is None or args.model is None:
        ap.error("--env mujoco for this robot takes --truth-port, --world and --model")
    path = REPO / "apps" / "ev3-gate" / "ev3_sim.py"
    if not path.is_file():
        ap.error(f"{path} does not exist: the EV3's workstation program is in the checkout, not in an installed image")
    try:
        host, port = parse_bind(args.bind)
    except ValueError as exc:
        ap.error(str(exc))
    sys.path.insert(0, str(path.parent))     # ev3_sim_mujoco and ev3_gate are beside it
    spec = importlib.util.spec_from_file_location("ev3_sim", str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules["ev3_sim"] = module
    spec.loader.exec_module(module)
    x, y, yaw = args.start
    from outpost_brick import web

    profile = web.world_profile(args, ap)
    module.main(["--model", str(args.model), "--world", str(args.world), "--start", str(x), str(y), str(yaw), "--host", host, "--port", str(port),
                 "--truth-port", str(args.truth_listen), "--profile", str(profile)] + (["--clock", str(args.clock)] if args.clock else []) + [a for n in args.takeover for a in ("--takeover", n)])


def main(argv=None) -> None:
    ap = parser()
    args = ap.parse_args(argv)
    if (REPO / "robots").is_dir() and not (REPO / "robots" / args.robot / "robot.json").is_file():
        ap.error(f"--robot {args.robot!r} is not a robot of this checkout (robots/{args.robot}/robot.json): the gate runs for a registered robot")
    if backend_of(args.robot) == "ev3-gate":
        run_ev3(args, ap)
    else:
        from outpost_brick import web
        web.serve(args, ap)


if __name__ == "__main__":
    main()
