"""The navigator API for a robot whose navigation is all the core's (RFC-0038 step 10, ADR-0035: one navigator for every robot): the NXT's
and the EV3's, whose plugin set is `navcore.plugins` and whose profile names it. No robot package is installed for them: this module is
what their registration's `navigator_api` runs, behind `outpost-runner referee`.

    python -m navcore.generic --robot CONNECTOR.sock --depth RANGE.sock --bind API.sock --data DIR --out DIR --profile FILE [--variant sim] [--map MAP.sock]

The server, its methods and its goal runs are navcore.server's. What a robot gives them here is read from its profile and nothing else: the
robot's name (the profile's `id`: the first part of its runs' keys), the run's robot record (that name and the footprint), the plugin set
(`plugins.load`), the joints, the odometry scale (`localisation.odometry.scale`, else 1). The run it writes declares the navigator's own four signals, the
robot's `move_limited_by`, the joints its profile names (`joints.names`: those its state carries an angle for, in the order of its `joints` list; none for
a profile that names none) and no IMU or body (a robot whose state carries none, and nothing here checks that against its state), and its sensor's
frames are `range_frame` records (a 1-D range sensor: `navcore.runlog.RANGE_FRAME`). The robot has no recovery to attempt
(`MAX_ATTEMPTS` 0: none is measured for it, and the numbers of a recovery are a robot's) and no map service. It has one calibration procedure,
`navcore.turncal`, when its profile has a gyro and it is given views of distances (`--view`); else none.

`--map SOCK` is the map the robot draws itself (RFC-0069): the socket of the mapping process, handed to the navigator as `sockets["map"]`, and the localisation is the profile's `plugins.localisation_live`
(else its `plugins.localisation`) in place of `plugins.localisation`. Without it nothing changes.

A profile that names a plugin the core does not have is refused at the first goal, naming it (`navcore.plugins.load`); such a robot gives its
own package and its own command, as the duck does."""

import argparse
import dataclasses
import types
from pathlib import Path

from navcore import plugins, recovery, runlog, turncal
from navcore import server as core
from navcore.clock import use
from navcore.interfaces import RobotKit
from navcore.navigator import Navigator
from navcore.plugins import perception_sensor
from runfile import steppedclock
from runfile.profile import load_profile
from runfile.profilestore import describe, resolve

NAME, VERSION = "navcore-nav-server", "0.1.0"

NO_RECOVERY = types.SimpleNamespace(MAX_ATTEMPTS=0, CREEP_M=0.0, CREEP_FLOOR_MM=0.0, START_MARGIN_M=0.0, pose_refusal=recovery.pose_refusal)

KIT = RobotKit(load_plugins=lambda profile: plugins.load(profile),
               local_controller=lambda profile, setting, tick_s: plugins.local_controller(profile, setting, tick_s),
               joints=(), recovery=NO_RECOVERY)


class CoreNavigator(Navigator):
    kit = KIT

    def __init__(self, *args, nav_fixes=frozenset({"detour"}), **kwargs):
        """`detour` is on here: a new route longer than the best so far counts its progress from its own length. Without it the 15 s rule ended two paid searches for a cube while the robot was
        driving the longer way and getting closer (8.3 m to 6.5 m left, 7.9 m to 4.7 m; 2026-12-29). The duck chooses for itself: there it made no difference."""
        super().__init__(*args, nav_fixes=nav_fixes, **kwargs)


def kit(profile, live: bool = False) -> RobotKit:
    """The core's kit with the joints this profile names; `live`: its localisation is the one for a map the robot draws itself (navcore.plugins.load)."""
    return dataclasses.replace(KIT, joints=tuple(profile.get("joints.names", ())), **({"load_plugins": lambda p: plugins.load(p, live=True)} if live else {}))


def load(variant: str | None, path):
    """The profile at `path` (a file, or a store folder: its current version, read now) in the environment `variant`, with `meta` saying which
    file and what its checksum is: the checksum the runner's evaluator takes of the same file, which it compares with the navigator's."""
    file = resolve(Path(path))
    profile = load_profile(file, variant or "real")
    profile.meta = {**describe(file), "source": "given"}
    return profile


def perception_refused(variant: str | None, path) -> str | None:
    """Why this robot takes no `--perception` (contract 1.13), or None: its profile, in this variant, has no sensor of the kind `perception`."""
    profile = load(variant, path)
    if perception_sensor.declared(profile):
        return None
    return f"--perception: the profile of {profile.get('id')} has no perception sensor in its {variant or 'real'} variant"


class GoalRun(core.GoalRun):
    def new_runlog(self, name: str, out: Path, goal_run: dict):
        srv = self.server
        profile = srv.profile()
        robot = profile.get("id")
        return runlog.RunLog(srv.data, runlog.robot_record(robot, profile), self.spec.get("scene") or srv.scene, name, "goal-run",
                             runlog.declared_signals(kit(profile).joints, imu=False, body_state=False), {"program": srv.name, "version": srv.version}, out_dir=out,
                             goal_run={**goal_run, "robot": robot}, frame_kind=runlog.RANGE_FRAME)

    def new_navigator(self, out: Path):
        srv = self.server
        return type("CoreNavigator", (CoreNavigator,), {"kit": kit(srv.profile(), srv.live)})(
            srv.links, srv.profile, log=out / "ticks.jsonl", runlog=self.runlog, client=srv.client, depth_impairment=srv.depth_impairment)


class NavServer(core.NavServer):
    name, version = NAME, VERSION

    def __init__(self, sockets: dict, data: Path, out: Path, scene: str = "apartment", client: str = "nav-server", variant: str | None = "sim",
                 profile: Path | None = None, depth_impairment: int | None = None):
        super().__init__(sockets, data, out, scene, client)
        if profile is None:
            raise ValueError("the profile of the robot this navigator runs: the core knows no robot's own")
        if depth_impairment is not None and variant != "sim":
            raise ValueError(f"--depth-impairment is the simulator's: the {variant or 'real'!r} robot's range frames are not impaired")
        self.variant, self.path = variant, profile
        self.live = "map" in sockets            # the map socket is the mapping process's: the robot draws its own map
        self.depth_impairment = {"enabled": True, "seed": depth_impairment} if depth_impairment is not None else None

    def profile(self):
        """The profile this server hands its goals, read again at each use (a version chosen since applies from the next goal)."""
        return load(self.variant, self.path)

    def new_run(self, spec: dict) -> GoalRun:
        return GoalRun(self, spec)

    def base_scale(self) -> float:
        return float(self.profile().get("localisation.odometry.scale", 1.0))

    def range_sensing(self):
        return kit(self.profile(), self.live).load_plugins(self.profile())["range_sensing"]

    def calibration_procedures(self) -> list:
        profile = self.profile()
        return [{"id": turncal.PROCEDURE, "params": turncal.params(profile, {})}] if turncal.offered(profile, self.links) else []

    def calibration_params(self, procedure: str, given: dict) -> dict:
        if procedure != turncal.PROCEDURE or not self.calibration_procedures():
            raise KeyError(procedure)
        return turncal.params(self.profile(), given)

    def new_calibration(self, procedure: str, params: dict):
        return turncal.TurnCalibration(self.links, self.client, params)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for k, what in (("robot", "the robot's socket: a connector's or a gate's"), ("depth", "the range sensor's socket")):
        ap.add_argument(f"--{k}", type=Path, required=True, help=what)
    ap.add_argument("--bind", required=True, help="a unix socket's path, or host:port (loopback: the API has no login)")
    ap.add_argument("--client", default="nav-server", help="the name the navigator takes the lease under")
    ap.add_argument("--data", type=Path, required=True, help="where each goal run's own run is written (its runner copies it on)")
    ap.add_argument("--out", type=Path, default=Path("state/nav"), help="the navigator's own output folders, one per goal run")
    ap.add_argument("--scene", default="apartment", help="the scene the runs are filed under")
    ap.add_argument("--variant", default="sim", help="the robot profile's variant (sim, or real)")
    ap.add_argument("--profile", type=Path, required=True, help="the profile version to run (its runner's choice): a file, or a store folder")
    ap.add_argument("--inputs", type=Path, metavar="FILE", help="everything the navigator is told is kept in this file, for a playback (RFC-0067); off unless given")
    ap.add_argument("--depth-impairment", type=int, metavar="SEED", help="the simulated range sensor's impairments on, with this seed (the simulator only)")
    ap.add_argument("--models", type=Path, metavar="DIR", help="the installation's folder of learned models, handed on by the runner; this robot's navigator has no learned plugin and ignores it")
    ap.add_argument("--clock", type=Path, metavar="SOCK", help="a stepped run's clock (RFC-0062), served by the simulator's gate program: every wait is on it. In a simulator only")
    ap.add_argument("--view", type=Path, metavar="SOCK", help="where views of distances are asked for (`range.view`): a localisation that is put right on a known map by them")
    ap.add_argument("--perception", type=Path, metavar="SOCK", help="the perception process's socket (contract 1.13): only for a robot whose profile has a perception sensor")
    ap.add_argument("--map", type=Path, metavar="SOCK", help="the mapping process's socket (RFC-0069): the robot draws its own map, and its localisation is the profile's plugins.localisation_live")
    args = ap.parse_args()
    if args.perception and (why := perception_refused(args.variant, args.profile)):
        ap.error(why)
    if args.clock:
        if args.variant != "sim":
            ap.error("--clock is a simulator's: a real robot's time is real")
        use(steppedclock.Remote(args.clock))
    links = {"robot": args.robot, "depth": args.depth, **({"perception": args.perception} if args.perception else {}), **({"view": args.view} if args.view else {}),
             **({"map": args.map} if args.map else {})}
    nav = NavServer(links, args.data, args.out, args.scene, args.client, args.variant, args.profile,
                    args.depth_impairment)
    core.serve(nav, args.bind, args.inputs)


if __name__ == "__main__":
    main()
