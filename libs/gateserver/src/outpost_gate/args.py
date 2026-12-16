"""The flags every gate program takes, in one place (ADR-0041 decision 5): `--robot R --env E --bind HOST:PORT`. A gate program adds
its own after these. Standard library only."""

import argparse

ENVIRONMENTS = ("mujoco", "real")


def parse_bind(text: str, what: str = "--bind") -> tuple:
    """`HOST:PORT` as (host, port); a ValueError naming the flag when it is not that. The host may be empty (every interface is not
    meant: a gate moves a robot), and the port may be 0 (any free one)."""
    host, sep, port = str(text).rpartition(":")
    if not sep or not port.isdigit() or not 0 <= int(port) < 65536:
        raise ValueError(f"{what} is HOST:PORT (127.0.0.1:8001), not {text!r}")
    return host or "127.0.0.1", int(port)


def add_common(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--robot", required=True, help="the registered robot this gate is for")
    ap.add_argument("--env", choices=ENVIRONMENTS, default="real", help="the environment: a simulator's name, or real (default)")
    ap.add_argument("--bind", required=True, metavar="HOST:PORT", help="where the gate socket (JSON-RPC, Mission Control's way in) listens; it moves "
                    "the robot, so there is no default and 0.0.0.0 is never implied")
    ap.add_argument("--fake", action="store_true", help="the test double: a simulated brick, nothing moves")
