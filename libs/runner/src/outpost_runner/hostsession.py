"""A batch course's session with the host service (ADR-0040 decision 6 and amendment 1): `outpost-runner challenge` and the other courses bring the robot up through the
service's `up {robot, environment, scene, referee: false}` (no referee: the course is its own), restart it per seed with `place {robot, scene}`, read the simulator host
from `/environments` (`host_json`, parsed by the library's own reader) and take it down. No host file, no reset of its own: the same bring-up and placement as Mission
Control's, the operator's `outpost-host serve`, in front of the same simulator.

    s = Session("duck", environment="pollen")       # the service from the installation's entry, else http://127.0.0.1:8050
    host = s.restart(scene=content)                 # up with the scene, or a restart in it when it is up already; the host as the service now describes it
    ...
    s.down()

The course is its own referee: it asks the service for the truth port's token once per `up` (`_claim`, ADR-0040 amendment 5), before any navigator is started, and holds it in
memory only (on the host the sampler reads the truth by); the navigator it starts is given neither the token nor the service's URL.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

from outpost_runner.placement import HostService, Refused
from runfile.navcontract import by_perception

DEFAULT_URL = "http://127.0.0.1:8050"
UP_S = 420.0            # a bring-up: the simulator restart (about 45 s), the gate, the connector
PLACE_S = 300.0
DOWN_S = 300.0          # a take-down: the service waits up to its LOCK_WAIT_S (120 s) for the machine lock, with no progress to report, then stops the processes; the bound must outlast that


def pick(robot: str, environment: str | None, rows: list) -> dict:
    """The robot's row among `rows` (/environments): its one environment, or the one named."""
    mine = [r for r in rows if r.get("robot") == robot]
    if not mine:
        raise Refused("no_such_robot", f"the host service has no environment for {robot}: the installation's `environments` names none for it")
    if environment is None:
        if len(mine) > 1:
            raise Refused("which_environment", f"{robot} has environments {[r['environment'] for r in mine]}: name one (--environment)")
        return mine[0]
    row = next((r for r in mine if r.get("environment") == environment), None)
    if row is None:
        raise Refused("no_such_environment", f"{robot} has no environment {environment!r} (it has {[r['environment'] for r in mine]})")
    return row


def host_of(row: dict, url: str = DEFAULT_URL):
    """The simulator host an up row describes (`host_json`), read by the library's own reader."""
    if not row.get("host_json"):
        raise Refused("no_host", f"{row.get('robot')} in {row.get('environment')} is not up: the service has no host to describe")
    import outpost_host        # here, not at import: the courses' argument parsing is also read where the navigator is the payload and has no host library
    return outpost_host.parse(row["host_json"], Path(url))


def face_of(row: dict) -> Path | None:
    """The camera socket the host service itself serves (VIEWER-PLATFORM-PLAN step 4: its `outpost-runner face` program, started for a robot whose registration has a reader),
    from the robot's row; None for a robot with no reader, whose camera the referee or the course serves from a thread, as it always did."""
    face = row.get("face")
    return Path(face["socket"]) if isinstance(face, dict) and face.get("socket") else None


def reader_routes(row: dict) -> tuple:
    """The addresses of the robot's sensor reader (its stream, control seam and recordings, loopback `host:port`s) as `(host, port)`, from the row's `sensors`; none for a
    robot with no reader. The navigator reaches a reader through no path (ADR-0022): its connections to these are counted like those to the truth, expected 0."""
    out = []
    for readers in (row.get("sensors") or {}).values():
        for reader in readers.values():
            for key in ("ws", "control", "recordings"):
                address = str(reader.get(key) or "").rpartition("//")[2].partition("/")[0].rpartition(":")      # `http://127.0.0.1:PORT/`: the path is not the port
                if address[1] and address[2].isdigit():
                    out.append((address[0] or "127.0.0.1", int(address[2])))
    return tuple(out)


def reader_control(row: dict) -> str | None:
    """The control seam (`host:port`) of the robot's sensor reader, from the row's `sensors`: where the referee records for a goal (libs/runner/CONTRACT.md, "The hand-off"); None for a
    robot with no reader, and for one whose reader failed to start (its row has no address). One reader per robot is built; with more, none is picked by guess."""
    found = [r.get("control") for readers in (row.get("sensors") or {}).values() for r in readers.values() if r.get("state") != "failed" and r.get("control")]
    return str(found[0]) if len(found) == 1 else None


def perception_of(row: dict) -> dict | None:
    """The robot's perception process from its row's own `perception` key (RFC-0053 3.3: a key of its own, because `reader_control` takes none when `sensors` holds two readers); None for a
    robot with no such process. A failed one is returned as it is, `{state: "failed", reason}`: the referee refuses the goal with it (`perception_failure`)."""
    row = row.get("perception")
    return row if isinstance(row, dict) else None


def perception_off(perception: dict | None) -> str | None:
    """Why the robot's perception process is off (`{state: "off", reason}`: the installation has no `gateway` block, or the profile's `model` is not one of its aliases, so no process was started), or None.
    An off row is not a failure: a goal that does not need perception runs, with no perception recording, and the run says it was off."""
    return (perception.get("reason") or "no reason given") if isinstance(perception, dict) and perception.get("state") == "off" else None


def needs_perception(goal: dict) -> bool:
    """Whether a goal cannot run without the perception process: the one place that says so, and the one to extend when a goal kind needs a model (RFC-0058: `go_to_object` with `via: "perception"`)."""
    return by_perception(goal)


def perception_failure(perception: dict | None) -> str | None:
    """Why a goal on a robot with a perception row cannot run: the row says it failed, or names no control seam. None when there is none, it is off (`perception_off`) or it runs."""
    if perception is None or perception_off(perception):
        return None
    if perception.get("state") == "failed":
        return f"the perception process failed to start: {perception.get('reason') or 'no reason given'}"
    return None if perception.get("control") else "the perception process has no control address in the host service's row"


def perception_socket(perception: dict | None) -> str | None:
    """The Unix socket a navigator asks for detections (the perception seam, RFC-0053 3.2), handed to it as `--perception`: the row's `navigator_socket`, and never its `socket`, which is the image
    socket the process alone holds (ADR-0022). None for a robot with no such process, an off or failed one, or one that serves no seam."""
    if perception is None or perception_off(perception) or perception_failure(perception):
        return None
    return perception.get("navigator_socket") or None


def perception_routes(perception: dict | None) -> tuple:
    """The perception process's TCP address (its control seam, loopback `host:port`) as `(host, port)`: the navigator reaches it through no path (ADR-0022), so its connections to it are counted
    with the truth's, expected 0. The image socket is a Unix socket and is not counted (RFC-0053 3.3). Nothing for a robot with none, or a failed one."""
    control = str((perception or {}).get("control") or "").rpartition(":")
    return ((control[0] or "127.0.0.1", int(control[2])),) if control[1] and control[2].isdigit() else ()


def service_url(robot: str, environment: str | None = None, given: str | None = None) -> str:
    """The service to ask: the one given, else the host of the installation's entry for the robot, else the default."""
    if given:
        return given
    from runfile import installation
    inst = installation.load(required=False)
    entries = [e for e in (inst.environments if inst else ()) if e.robot == robot and (environment is None or e.environment == environment)]
    return entries[0].host if entries else DEFAULT_URL


def version_mismatch(row: dict, asked: int | None) -> str | None:
    """Why a run asking for stored profile version `asked` (None: the library profile) cannot use a robot that is up already, from its /environments row: the version it was brought up on
    is another (a service that names none is read as the library profile). A record naming a version the robot does not run would be false, so this is a refusal."""
    have = row.get("profile_version")
    if have == asked:
        return None
    name = lambda n: "the library profile" if n is None else f"profile version {n}"
    return f"{row.get('robot')} is up on {name(have)}, and this run asks for {name(asked)}: take it down (`outpost-host down {row.get('robot')}`) and run this again"


def add_args(ap) -> None:
    ap.add_argument("--host-service", help=f"the host service's URL (default: the host of the installation's `environments` entry for the robot, else {DEFAULT_URL}); "
                    "the course brings the robot up there and reads the simulator's addresses from it: no host file")
    ap.add_argument("--environment", help="the robot's environment (default: its only one)")


def add_stepped_arg(ap) -> None:
    ap.add_argument("--stepped", action="store_true", help="one simulated clock for every program (RFC-0062): the same seed gives the same run whatever else the machine does. The NXT in mujoco only")


class Session:
    def __init__(self, robot: str, environment: str | None = None, url: str | None = None, token: str | None = None, profile_version: int | None = None,
                 stepped: bool = False):
        self.robot, self.stepped = robot, stepped
        self.profile_version = profile_version     # a stored version of the robot's profile the service brings it up on (the connector's; RFC-0044 step 6b), None: the installation's
        self.url = service_url(robot, environment, url).rstrip("/")
        self.svc = HostService(self.url, token)
        self.environment = environment or pick(robot, None, self.svc.environments())["environment"]
        self.truth_token: str | None = None     # the truth port's token, the course's alone: in this process's memory, never in an environment, an argument or a file
        self._asked = False

    def row(self) -> dict:
        return pick(self.robot, self.environment, self.svc.environments())

    def host(self):
        host = host_of(self.row(), self.url)
        return dataclasses.replace(host, truth_token=self.truth_token) if self.truth_token else host

    def _wait(self, timeout: float, what: str) -> None:
        st = self.svc.wait(self.robot, timeout)
        if st.get("state") not in ("up",):
            raise Refused("failed", f"the host service did not {what} {self.robot}: {st.get('state')} {st.get('reason') or ''}".strip())

    def _same_version(self, row: dict) -> None:
        why = version_mismatch(row, self.profile_version)
        if why:
            raise Refused("profile_version_mismatch", why)
        if bool((row.get("host_json") or {}).get("stepped")) != self.stepped:
            raise Refused("other_clock", f"{self.robot} is up {'on real time' if self.stepped else 'stepped'} and this course asked for the other: take it down first")

    def _claim(self) -> bool:
        """Ask the service for the truth port's token, the one reader's (ADR-0040 amendment 5): this course is the robot's referee. True when this session holds it, or when the
        robot's truth takes none (the duck's body server, a real robot's); False when it was given out for this `up` already, to someone else."""
        if self._asked:
            return True
        try:
            self.truth_token = self.svc.truth_token(self.robot)
        except Refused as exc:
            if exc.code == "claimed":
                return False
            if exc.code != "no_token":
                raise
        self._asked = True
        return True

    def _claimed(self) -> Refused:
        return Refused("claimed", f"{self.robot}'s truth token went to another caller for this `up`: that caller may be running a course on it, so it is not taken down here. "
                       f"If it is gone, take the robot down (`outpost-host down {self.robot}`) and run this again")

    def up(self, scene=None):
        """The robot up with no referee, in `scene` (by content) when it is not up yet; the host, with the truth token when the robot's truth has one. A robot up already whose
        token went to another caller is refused `claimed`: the token is given once per `up`, its holder may be running a course, and taking the robot down under it is the
        operator's (`outpost-host down`)."""
        row = self.row()
        if row.get("up"):
            self._same_version(row)
            if row.get("referee"):
                raise Refused("has_referee", f"{self.robot} is up in {self.environment} with its own navigator (a referee at {row['referee']}): a course is its own referee. "
                              f"Take it down (`POST {self.url}/down`) or bring it up with referee false")
            if self._claim():
                return self.host()
            raise self._claimed()
        self.svc.up(self.robot, self.environment, scene=scene, referee=False, **({"profile_version": self.profile_version} if self.profile_version is not None else {}),
                    **({"stepped": True} if self.stepped else {}))
        self._wait(UP_S, "bring up")
        if not self._claim():
            raise self._claimed()
        return self.host()

    def restart(self, scene=None, start=None):
        """The simulator restarted clean: brought up with `scene` when it is not up, else `place`d (in `scene`, at `start` or where its `up` started it; the token is kept); the host as it
        is now (a restart may take other ports)."""
        row = self.row()
        if not row.get("up"):
            return self.up(scene)
        self._same_version(row)
        if row.get("referee"):
            raise Refused("has_referee", f"{self.robot} is up in {self.environment} with its own navigator: take it down first, a course is its own referee")
        if not self._claim():
            raise self._claimed()
        start = start if start is not None else (row.get("start") if scene is None else None)
        self.svc.place(self.robot, list(start) if start is not None else None, scene)
        self._wait(PLACE_S, "place")
        return self.host()

    def down(self) -> None:
        try:
            self.svc.down(self.robot)
            self.svc.wait(self.robot, DOWN_S)
            self.truth_token, self._asked = None, False
        except Refused as exc:
            print(f"hostsession: taking {self.robot} down: {exc}", flush=True)
