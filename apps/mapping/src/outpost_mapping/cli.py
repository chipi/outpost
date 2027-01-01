"""`outpost-mapping serve`: runs one slam mapper for a robot (RFC-0069 step 4). Started with the profile, the robot's socket, the view socket, the socket to serve and the mapper's command, it checks what it needs of the profile,
starts the mapper, feeds it, and waits for SIGTERM.

    outpost-mapping serve --profile P --robot-socket S --view-socket V --socket OUT [--variant sim] [--odometry-sensor ID] [--sensor ID] [--ready-s 30] [--answer-timeout-s 10] [--view-hz 5] [--keep FILE] [--ends-with PID:START] --mapper PATH [ARGS...]

`--mapper` takes the rest of the line: the program a mapper is, as slam.process.ProcessMapper starts it.

Exit 2 and one `outpost-mapping:` line on stderr for what stops it from starting: profile keys that are missing (named), a view that carries what the profile lacks, a view socket that gives no view, a mapper that does not start.
Once it runs, a mapper that ends or does not answer is not started again: the state is `lost`, with the reason (seam.py).
"""

import argparse
import signal
import sys
import threading
import time
from pathlib import Path

from runfile import parentwatch
from runfile.behind import Behind
from slam.process import ProcessMapper

from outpost_mapping import PROTOCOL, config, feeds, mapping, seam, views

READY_S = 30.0          # chosen: the simulator's view socket binds after the host service started the robot


def die(message: str):
    print(f"{PROTOCOL}: {message}", file=sys.stderr, flush=True)
    raise SystemExit(2)


def say(message: str) -> None:
    print(f"{PROTOCOL}: {message}", file=sys.stderr, flush=True)


class Kept:
    """The lines the mapper was given, in a file beside the run, written behind it (runfile.behind). A disk that is full or too slow ends the file, said once, and never the map."""

    def __init__(self, path: Path):
        self.path, self._to = path, None
        try:
            self._to = Behind(open(path, "x"))
        except OSError as exc:
            say(f"{path}: {exc}: this map's input is not kept")

    def _ends(self, exc) -> None:
        say(f"{self.path}: {exc}: what the mapper is given is not kept from here on")
        self._to = None

    def __call__(self, line: str) -> None:
        if self._to is not None:
            try:
                self._to.write(line)
            except (OSError, ValueError) as exc:
                self._ends(exc)

    def close(self) -> None:
        if self._to is not None:
            try:
                self._to.close()
            except OSError as exc:
                self._ends(exc)
            self._to = None


def check_views(cfg, path, ready_s: float) -> None:
    """When the profile cannot make up for a view that lacks its sigma or its origin, look at one view now and refuse by the keys' names. A profile that has both needs no look."""
    if cfg.sigma_m is not None and cfg.origin is not None:
        return
    probe = feeds.Views(path, None, cfg, lambda m: None)
    end = time.monotonic() + ready_s
    while True:
        got = probe.ask()
        if got is not None:
            break
        if time.monotonic() > end:
            die(f"the view socket {path} gave no view in {ready_s:g} s, so what the views lack of the profile's sigma and origin cannot be checked")
        time.sleep(0.2)
    probe.close()
    gap = views.sensor_gap(got, cfg)
    if gap:
        die("the view socket's views carry no " + ("sigma_m" if got.get("sigma_m") is None else "origin") + " and the profile lacks " + ", ".join(gap))


def serve(args) -> None:
    parentwatch.start_from_env({parentwatch.STARTER_ENV: args.ends_with})
    try:
        cfg = config.load(args.profile, args.variant, args.odometry_sensor, args.sensor)
    except config.ConfigError as exc:
        die(str(exc))
    check_views(cfg, args.view_socket, args.ready_s)
    kept = Kept(args.keep) if args.keep else None
    try:
        mapper = ProcessMapper(args.mapper, args.answer_timeout_s, kept)
    except OSError as exc:
        die(f"the mapper {args.mapper[0]}: {exc}")
    work = mapping.Mapping(mapper, cfg.start, args.answer_timeout_s, command=Path(args.mapper[0]).name)
    odometry = asker = server = None
    try:
        try:
            odometry = feeds.Odometry(args.robot_socket, work, say, cfg.state_hz)
        except OSError as exc:
            die(f"the robot's socket {args.robot_socket}: {exc}")
        asker = feeds.Views(args.view_socket, work, cfg, say, args.view_hz)
        asker.start()
        try:
            server = seam.Server(args.socket, work).start()
        except OSError as exc:
            die(f"the socket {args.socket}: {exc}")
        say(f"serving {args.socket}, mapper {work.command}, odometry {args.robot_socket}, views {args.view_socket}")
        stopped = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: stopped.set())
        try:
            stopped.wait()
        except KeyboardInterrupt:
            pass
    finally:
        if asker:
            asker.close()
        if odometry:
            odometry.close()
        if server:
            server.stop()
        work.stop()
        if kept:
            kept.close()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog=PROTOCOL, description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve", help="feed one mapper the robot's odometry and views, and answer where the robot is and what the map is")
    s.add_argument("--profile", required=True, type=Path, help="the robot's profile file: the odometry sensor's noise (see config.py for the keys)")
    s.add_argument("--variant", default="sim", choices=("sim", "real"), help="which environment's values to read")
    s.add_argument("--robot-socket", required=True, type=Path, help="the robot's socket: robot.subscribe gives the odometry")
    s.add_argument("--view-socket", required=True, type=Path, help="the socket that answers range.view")
    s.add_argument("--ends-with", metavar="PID:START", help="end when this process is gone (runfile.parentwatch.of_this_process); one started by hand is not told")
    s.add_argument("--socket", required=True, type=Path, help="the Unix socket to serve map.status and map.grid on")
    s.add_argument("--odometry-sensor", default="odometry", help="the id of the odometry sensor in the profile")
    s.add_argument("--sensor", help="the id of the view's sensor in the profile: its range_sd_m and mount stand in for a view that carries no sigma or origin, and its id names a view that names none")
    s.add_argument("--ready-s", type=float, default=READY_S, help="how long to wait for a first view when the profile cannot stand in for one")
    s.add_argument("--answer-timeout-s", type=float, default=10.0, help="how long the mapper may take over one answer before it counts as gone")
    s.add_argument("--view-hz", type=float, default=feeds.VIEW_HZ, help="how often a view is asked for: about 5 a second; faster only for a test that replays a drive")
    s.add_argument("--keep", type=Path, help="a new file for every line the mapper is given (one that exists is not written over), so that a drive's map can be drawn again from what the robot itself had")
    s.add_argument("--mapper", required=True, nargs=argparse.REMAINDER, help="the mapper's command, the rest of the line")
    args = ap.parse_args(argv)
    if not args.mapper:
        ap.error("--mapper needs the mapper's command")
    serve(args)


if __name__ == "__main__":
    main()
