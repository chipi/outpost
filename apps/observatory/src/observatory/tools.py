"""A robot's own tools under the Observatory's verbs: `observatory record --robot duck ...` runs the program the robot's registration names
under `tools.record` (runfile.registry), with the rest of the command line. The Observatory never imports the robot's code (ADR-0041
decision 4): a tool is a command in the robot's own environment, so the verb is generic and the robot decides what it does."""

import subprocess
import sys

from runfile import registry

VERBS = {
    "record": "record a robot's live run as an Observatory run",
    "rerun": "a run exported for the Rerun viewer",
    "replay": "a run replayed against the robot's own navigator",
    "picture": "a still picture of a run's world, from the robot's model",
    "world": "the world model a run built, written or shown",
}


def add_arguments(sub) -> None:
    for verb, hlp in VERBS.items():
        p = sub.add_parser(verb, help=f"{hlp}: the robot's registered `tools.{verb}`; arguments after --robot go to it", add_help=False)
        p.add_argument("--robot", required=True, help="the registered robot whose tool runs")
        p.set_defaults(fn=run, verb=verb)


def command(robot: str, verb: str) -> list:
    """The robot's command for `verb`; SystemExit naming what is missing when it has none."""
    try:
        reg = registry.module(robot)
    except LookupError as exc:
        raise SystemExit(str(exc)) from None
    tool = getattr(reg, "TOOLS", {}).get(verb)
    if not tool:
        have = ", ".join(sorted(getattr(reg, "TOOLS", {}))) or "none"
        raise SystemExit(f"{robot} registers no {verb} tool (its registration's `tools`: {have})")
    return tool


def run(args) -> None:
    sys.exit(subprocess.call(command(args.robot, args.verb) + list(args.tool_args)))
