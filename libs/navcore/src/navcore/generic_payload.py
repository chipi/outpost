"""The core's navigator as a payload, for a robot whose navigation is all the core's (the NXT's and the EV3's: `navcore.generic` is their navigator API, this
is their payload, RFC-0021 §3): the courses' navigator, one process per course run, its navigator kept from one goal to the next. A robot's profile and the
robot's own sockets are all it is given; no robot package is installed for these robots.

    python -m navcore.generic_payload --robot CONNECTOR.sock --depth RANGE.sock --bind P.sock --out DIR --data DATA --scene S --name N --profile FILE
        [--variant sim] [--client NAME] [--map SOCK] [--map-file GRID.yaml --map-sha256 HEX --map-source scene --start-pose X,Y,YAW]

`--map SOCK` is the mapping process's socket (RFC-0069): the robot draws its own map, its localisation is the profile's `plugins.localisation_live` (else `plugins.localisation`), and the payload takes
the goal kind `explore`, which it takes only when its localisation draws a map (`live_map`).

A robot with no live map (its localisation draws none: dead reckoning) plans on the prior map the course hands it with `--map-file` and stands at `--start-pose` on
it, as a goal's `map` and `start_pose` do for the navigator API (RFC-0040 S1, `navcore.server.GoalRun`); the course reads the scene, the navigator never does
(ADR-0022). The payload, its methods and its goal kinds are `navcore.payload`'s; the run it writes is `navcore.generic`'s."""

import argparse
from pathlib import Path

from navcore import payload as core, playback, runlog
from navcore.clock import current, time, use
from navcore.generic import CoreNavigator, kit, load, perception_refused
from navcore.mapsource import PriorMap
from navcore.universal import CELL
from runfile import steppedclock, told
from runfile.navcontract import MAP_SOURCES

NAME, VERSION = "navcore-payload", "0.1.0"
STATE_WAIT_S = 10.0         # how long the payload waits for the robot's first state before it places the robot on the map (as navcore.server.STATE_WAIT_S)


class Payload(core.Payload):
    name, version = NAME, VERSION
    kinds = ("point",)          # no live map to explore with: a goal to a point on the map it was given; `explore` is added when the localisation draws a map (__init__)

    def __init__(self, sockets: dict, out: Path, data: Path, scene: str, name: str, variant: str | None, profile: Path, client: str | None = None,
                 depth_impairment: int | None = None, local_controller: dict | None = None, prior: dict | None = None):
        """`prior`: {"file": the grid's YAML, "sha256", "source", "start": (x, y, yaw)}: the map this run plans on, the robot standing at `start` on it. A `map` socket among `sockets`: the robot draws its own map."""
        self.variant, self.path, self.client, self.local_controller, self.prior = variant, profile, client, local_controller, prior
        self.live = "map" in sockets
        self.depth_impairment = {"enabled": True, "seed": depth_impairment} if depth_impairment is not None else None
        super().__init__(sockets, out, data, scene, name)
        if self.nav.localisation.live_map:
            self.kinds = ("point", "explore")

    def _profile(self):
        return load(self.variant, self.path)

    def new_runlog(self, data: Path, scene: str, name: str):
        profile = self._profile()
        robot = profile.get("id")
        return runlog.RunLog(data, runlog.robot_record(robot, profile), scene, name, "challenge",
                             runlog.declared_signals(kit(profile).joints, imu=False, body_state=False), {"program": NAME, "version": VERSION}, out_dir=self.out,
                             frame_kind=runlog.RANGE_FRAME)

    def new_navigator(self, sockets: dict):
        nav = type("CoreNavigator", (CoreNavigator,), {"kit": kit(self._profile(), self.live)})(
            sockets, self._profile, log=self.out / "ticks.jsonl", runlog=self.runlog, client=self.client, depth_impairment=self.depth_impairment,
            local_controller=self.local_controller)
        try:
            if self.prior is not None:
                self._plan_on(nav, self.prior)
            elif not nav.localisation.live_map:
                raise ValueError(f"this robot's localisation ({nav.localisation.name}) draws no map and the payload was given none (--map-file): its navigator would plan on the "
                                 f"free box, blind to every wall. The course that hands it the scene is outpost-runner challenge")
        except BaseException:
            nav.close()
            raise
        return nav

    @staticmethod
    def _plan_on(nav, prior: dict) -> None:
        """The navigator planning on the prior map, the robot placed on it (navcore.server.GoalRun._plan_on_prior_map and _place)."""
        end = time.monotonic() + STATE_WAIT_S
        while nav.state.latest is None:
            if time.monotonic() > end:
                raise RuntimeError(f"the robot has sent no state in {STATE_WAIT_S:g} s: it cannot be placed on the map without its odometry")
            time.sleep(0.02)
        nav.map_source = PriorMap(prior["file"], {"x": 0.0, "y": 0.0, "yaw": 0.0}, float(nav.profile.get(CELL)), sha256=prior["sha256"], source=prior["source"])
        place = nav.localisation.place
        if place is None:
            raise RuntimeError(f"the {nav.localisation.name} localisation of this robot cannot be placed on the map")
        told.note("place", pose=tuple(prior["start"]))
        place(tuple(prior["start"]))


def main() -> None:
    if playback.asked():
        return playback.main(load, lambda profile: kit(profile).load_plugins(profile))
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], allow_abbrev=False)      # `--model` (gone, RFC-0044 step 6b) must not read as `--models`
    for k in ("robot", "depth"):
        ap.add_argument(f"--{k}", type=Path, required=True, help=f"the robot's {k} socket")
    ap.add_argument("--bind", type=Path, required=True, help="the socket the runner calls")
    ap.add_argument("--out", type=Path, required=True, help="the navigator's own files (ticks.jsonl)")
    ap.add_argument("--data", type=Path, required=True, help="where its own run is written (not the Observatory's data folder)")
    ap.add_argument("--scene", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--variant", default="sim", help="the robot profile's variant (sim, or real)")
    ap.add_argument("--profile", type=Path, required=True, help="the profile version to run (its runner's choice): a file, or a store folder")
    ap.add_argument("--client", help="the name to speak to a gate as, when --robot is a gate's socket")
    ap.add_argument("--depth-impairment", type=int, metavar="SEED", help="the simulated range sensor's impairments on, with this seed (the simulator only)")
    ap.add_argument("--map-file", type=Path, help="the prior map's grid file (YAML): the course's scene converted for this robot")
    ap.add_argument("--map-sha256", help="the grid pair's sha256 (64 lower-case hex digits)")
    ap.add_argument("--map-source", choices=MAP_SOURCES, help="what the map is (contract 1.11 `source`)")
    ap.add_argument("--start-pose", help="X,Y,YAW: where the robot stands on the prior map")
    ap.add_argument("--recover-refusals", action="store_true", help="refused: this robot has no recovery to attempt (navcore.generic.NO_RECOVERY)")
    ap.add_argument("--nav-fix", help="refused: the core has none of the duck's fixes under test")
    ap.add_argument("--camera", type=Path, help="refused: this robot has no camera")
    ap.add_argument("--models", type=Path, metavar="DIR", help="the installation's folder of learned models, handed on by the runner; this robot's navigator has no learned plugin and ignores it")
    ap.add_argument("--clock", type=Path, metavar="SOCK", help="a stepped run's clock (RFC-0062), served by the simulator's gate program: every wait is on it. In a simulator only")
    ap.add_argument("--view", type=Path, metavar="SOCK", help="where views of distances are asked for (`range.view`): a localisation that is put right on a known map by them")
    ap.add_argument("--perception", type=Path, metavar="SOCK", help="the perception process's socket (contract 1.13): only for a robot whose profile has a perception sensor")
    ap.add_argument("--map", type=Path, metavar="SOCK", help="the mapping process's socket (RFC-0069): the robot draws its own map, and its localisation is the profile's plugins.localisation_live")
    core.add_inputs_arg(ap)
    a = ap.parse_args()
    if a.camera:
        ap.error("this robot has no camera: --camera is the duck's")
    if a.nav_fix or a.recover_refusals:
        ap.error("--nav-fix and --recover-refusals are the duck's for now: this robot's navigator has none of them")
    if a.perception and (why := perception_refused(a.variant, a.profile)):
        ap.error(why)
    given = [a.map_file, a.map_sha256, a.map_source, a.start_pose]
    if any(v is not None for v in given) and not all(v is not None for v in given):
        ap.error("--map-file, --map-sha256, --map-source and --start-pose go together")
    prior = None if a.map_file is None else {"file": a.map_file, "sha256": a.map_sha256, "source": a.map_source,
                                             "start": tuple(float(v) for v in a.start_pose.split(","))}
    if prior is not None and len(prior["start"]) != 3:
        ap.error("--start-pose is X,Y,YAW")
    if a.clock:
        if a.variant != "sim":
            ap.error("--clock is a simulator's: a real robot's time is real")
        use(steppedclock.Remote(a.clock))
    with steppedclock.counted(current(), "nav-start", drives=True):        # it waits for the robot's first state
        sockets = {"robot": a.robot, "depth": a.depth, **({"perception": a.perception} if a.perception else {}), **({"view": a.view} if a.view else {}),
                   **({"map": a.map} if a.map else {})}
        core.keep_inputs(a.inputs, sockets, NAME, VERSION, a.variant)
        payload = Payload(sockets, a.out, a.data, a.scene, a.name, a.variant, a.profile, client=a.client,
                          depth_impairment=a.depth_impairment, prior=prior)
    core.serve(payload, a.bind, "navcore-payload")


if __name__ == "__main__":
    main()
