"""outpost-connect: the connector in front of one LEGO gate (RFC-0038 section 3.4).

    outpost-connect --robot nxt-shooterbot --gate 127.0.0.1:8001 --bind /run/outpost/nxt-robot.sock
        # the profile is the robot's own, from the registry; --profile FILE names another. Its speeds and its wheel geometry are the profile's, in the
        # robot's variant (the installation's robots.<name>.variant, else sim: the connector fronts a simulator's gate unless the installation says real)

The navigator's `sockets.robot` is then the --bind path."""

import argparse
import signal
import sys
import threading
import time
from pathlib import Path

from runfile import registry, steppedclock

from . import connector, settings

GIVEN = settings.PORTS


def settings_of(robot: str, profile: Path, given: dict) -> settings.Settings:
    """The connector's settings for the registered robot: the profile file in the variant the installation runs the robot in (else sim); ports from `given`."""
    return settings.load(profile, registry.variant(robot, "sim"), **given)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="outpost-connect", description=__doc__.splitlines()[0])
    ap.add_argument("--robot", required=True, help="the registered robot this connector is for: its profile is the robot's own unless --profile names another")
    ap.add_argument("--gate", required=True, help="the LEGO gate's JSON-RPC socket, host:port (the gate's --bind)")
    ap.add_argument("--bind", required=True, type=Path, help="the Unix socket that is the navigator's robot socket")
    ap.add_argument("--depth-socket", type=Path, help="a second Unix socket, the navigator's sockets.depth: range.stream, the gate's range as frames")
    ap.add_argument("--profile", type=Path, help="a profile file other than the robot's registered one (a stored version): the only source of its speeds (locomotion) and its "
                    "wheel geometry (localisation.odometry)")
    ap.add_argument("--left")
    ap.add_argument("--right")
    ap.add_argument("--invert-left", action="store_true", default=None)
    ap.add_argument("--invert-right", action="store_true", default=None)
    ap.add_argument("--clock", type=Path, metavar="SOCK", help="a stepped run's clock (RFC-0062), served by the simulator's gate program: the states are stamped and paced on it")
    ap.add_argument("--poll-hz", type=float, default=connector.POLL_HZ)
    args = ap.parse_args(argv)
    host, _, port = args.gate.rpartition(":")
    if not host or not port.isdigit():
        ap.error(f"--gate is host:port, not {args.gate!r}")
    given = {k: v for k, v in vars(args).items() if k in GIVEN and v is not None}
    try:
        robot = settings_of(args.robot, args.profile or registry.profile_file(args.robot), given)
    except (settings.SettingsError, LookupError) as exc:
        print(f"outpost-connect: {exc}", file=sys.stderr)
        return 2
    server, hub = connector.serve(args.bind, (host, int(port)), robot, args.poll_hz, steppedclock.Remote(args.clock) if args.clock else time)
    ranged = connector.serve_range(args.depth_socket, hub) if args.depth_socket else None
    print(f"outpost-connect: {args.bind}{f' and {args.depth_socket}' if ranged else ''} -> {args.gate}", flush=True)
    done = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: done.set())
    done.wait()
    if ranged:
        ranged.shutdown()
        ranged.server_close()
        args.depth_socket.unlink(missing_ok=True)
    server.shutdown()
    server.server_close()
    hub.close()
    args.bind.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
