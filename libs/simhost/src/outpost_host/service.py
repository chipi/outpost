"""The host service (ADR-0040 decision 11 and amendment 1, ADR-0041): one per machine, which brings a robot up in one of its environments, places
it, and takes it down. `outpost-host serve [--bind HOST:PORT]` (default 127.0.0.1:8050). Standard library only, JSON over HTTP.

    GET  /environments   {"environments": [{robot, environment, up, host, scene?, spawn?,  and, when up: gate, truth, referee?, sockets?, sensors?, host_json}]}
                         this machine's entries of the installation; `host_json` is the simulator host's own description (a caller that needs the host reads it with
                         outpost_host.parse: there is no host file); the addresses are host:port (the gate's and the referee's TCP, the truth's
                         HTTP), a gate's Unix socket a path, as the process listens (loopback: see "Reach")
    POST /up             {robot, environment, scene?, profile_version?, referee?}   202 {"state": "starting"}; poll /status
    POST /down           {robot, force?}                                            202; 409 goal_running while the referee has a goal running
    POST /place          {robot, start?, scene?, force?}                            202 {"state": "placing"}; 409 as /down; 422 cannot_place
    POST /truth-token    {robot}                                                    200 {"truth_token"}: once per `up`, to the caller of an `up` with `referee: false` (ADR-0040 amendment 5)
    GET  /status         {"robots": {R: {"state": down|starting|up|placing|failed, "reason"?, "environment"?, "op"?, "sensors"?}}, "lock": {held, holder}}
                         `sensors` ({R: {name: {name, ws, control, recordings, recordings_dir, device, contract, unit?}}}; `unit` is `{label, serial, model, page}`, the Workshop's unit behind the reader, only when one was found) is there for a robot whose profile names a sensor page with a driver (outpost_host.reader): a `real` robot's, or, for a page whose driver reads the robot's own gate (`lego`), a simulated one's too; a reader that could not start is `{name, state: "failed", reason}` and the robot is up;
                         the /environments row alone has `face` ({socket}), only when the simulated camera's face runs as the service's program (outpost_host.face, for a robot whose profile names a sensor page with a driver, on a host with a camera socket and a truth),
                         and `image` ({socket}), only when the simulated depth camera's image face runs (outpost_host.imageface, for a robot whose profile declares a `depth_image` sensor with `source` "image", on a host with an image socket and a truth; RFC-0039's revision of 2026-12-25): never in `face`, which a referee hands its navigator as `--camera`

`up` and `place` answer at once and work in a thread; `/status` is how a caller waits. `op` is there while a thread works (`down` is one: the state
stays `up` until it is done). `scene` is the scene's own JSON by content (the service writes the world file under the entry's folder) or the path of
a scene file; `profile_version` a stored version of the robot's profile (the connector is started with it); `referee: false` brings up the
simulator, the gate and the connector without a referee (the challenge course is its own). One operation at a time takes the machine's simulator
lock (outpost_host.lock): the service is one holder of it beside ``outpost-host lock`` and the library's own reset.

Reach: bound to loopback by default. Bound beyond it, the service refuses to start without $OUTPOST_HOST_TOKEN, and `up`, `down` and `place` need
`Authorization: Bearer <token>`; `environments` and `status` stay open. A token that is set is also required on loopback. The gate, the connector's
sockets and the referee the service starts listen on loopback in this version, whatever the service is bound to; the gate's server and the referee follow
the same rule when a program is bound beyond loopback by hand (no start without $OUTPOST_HOST_TOKEN, which the service passes to what it starts).
The truth port's token is the referee's: `/environments` never carries it. An `up` with `referee: false` has no referee: its caller is its own and asks `/truth-token` once. `/status` has `progress` while `up` or `place` works.
A service that was killed leaves its programs: `adopt` (called by `outpost-host serve`) takes an up entry over or stops a half-started one.

The simulators, gates and referee are started by `drivers` (outpost_host.drivers) through the host kinds, as programs, never as imports: this module
holds the state machine, the API and the rules (refusals, the token, the lock), and runs against any driver that has `up`, `place`, `down`.
On SIGTERM or Ctrl-C the service takes down what it brought up."""

from __future__ import annotations

import contextlib
import hmac
import ipaddress
import json
import os
import re
import socket
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from outpost_host import lock
from outpost_host.simulator import command_of

DEFAULT_BIND = "127.0.0.1:8050"
TOKEN_ENV = "OUTPOST_HOST_TOKEN"
MAX_BODY = 16 << 20           # a scene by content
LOCK_WAIT_S = 120.0           # a cleanup waits this long for the machine lock, then stops its own processes anyway
STATES = ("down", "starting", "up", "placing", "failed")
RECORD = "up.json"              # in an entry's folder: written when its bring-up is done, so a service that starts later finds the entry up (adopt)
REFEREE_PROGRAM = "outpost-runner referee"      # what the referee's command line names; its pid file is `referee.pid` in the entry's folder


SCENE_ID = re.compile(r"[a-z0-9][a-z0-9_-]*")       # a scene named by its id (scenes/<id>/scene.json), as Mission Control sends the world (RFC-0048)
SCENES = Path(__file__).resolve().parents[4] / "scenes"


class Refused(Exception):
    """An answer that is no: the HTTP status, a code a caller can match, the reason."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def scene_by_id(scene):
    """A scene named by its id is the repository's scenes/<id>/scene.json (RFC-0048: the world is chosen at bring-up and sent by id, so a run keeps the
    world's name); a path or a scene by content is left as it is. An id with no scene file is refused."""
    if not isinstance(scene, str) or not SCENE_ID.fullmatch(scene):
        return scene
    path = SCENES / scene / "scene.json"
    if not path.is_file():
        raise Refused(404, "no_such_scene", f"no scene {scene!r}: the repository has no {path}")
    return path


def _scene_raw(scene) -> dict | None:
    if isinstance(scene, dict):
        return scene
    p = Path(os.path.expanduser(str(scene)))
    p = p if p.is_absolute() else SCENES.parent / p
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return None


def scene_start(scene, robot: str) -> tuple | None:
    """Where `robot` starts in a scene, a file or content (`runfile.scenefile.start_of`: its `starts`, or a content scene's single `start`), or None:
    no scene, a file that is not there (refused later, where the scene is needed), or a scene that names none."""
    from runfile import scenefile
    raw = _scene_raw(scene) if scene is not None else None
    if raw is None:
        return None
    try:
        return scenefile.start_of(raw, robot)
    except scenefile.SceneError as exc:
        raise Refused(400, "bad_scene", str(exc)) from None


def _world_id(job) -> str | None:
    """The id of the scene a job runs in: a content scene's checksum id, a file's own id; None, no scene."""
    from runfile import scenefile
    scene = job.scene
    if isinstance(scene, dict):
        return scenefile.content_id(scene)
    raw = _scene_raw(scene) if scene is not None else None
    return raw.get("id") if raw else None


def start_of(robot: str, scene) -> tuple | None:
    """The start of an `up`: the scene's start for the robot (RFC-0048 point 2), None with no scene or a scene that names none (its origin)."""
    return scene_start(scene, robot) if scene is not None else None


@dataclass
class Job:
    """What a driver is given for one robot in one environment."""
    robot: str
    environment: str
    entry: object                       # runfile.installation.Environment
    installation: object                # runfile.installation.Installation
    state: Path                         # this entry's own folder: pid files, logs, sockets
    scene: Path | str | None = None     # the scene file (a path), or a simulator's own scene name
    spawn: tuple | None = None
    profile_version: int | None = None
    stepped: bool = False               # a stepped run (RFC-0062): asked for at `up`, a simulator's only
    progress: object = field(default=None, repr=False, compare=False)       # set by the service: where a step of the work is told (`report`)

    def report(self, phase: str, n: int | None = None, of: int | None = None) -> None:
        """The driver says what it is doing now (`phase`, and `n` of `of` when it tries again): `/status` gives it while the work goes on, and a caller that waits
        follows it (its stall bound is per step, not for the whole). A driver that reports nothing is waited for by the caller's own bound."""
        if self.progress is not None:
            self.progress(phase, n, of)


@dataclass
class Running:
    """What a driver brought up: the addresses a caller reaches, and what the referee and a later place or down need."""
    addresses: dict                     # gate, truth: host:port (or a socket path); sockets: {name: path}
    host_json: dict | None = None       # the simulator host's own description (outpost_host.parse reads it): /environments carries it, so no file is read
    lease_socket: Path | None = None    # where the referee takes the robot's lease
    host: object = None                 # the driver's own handle for place and down
    truth_token: str | None = field(default=None, repr=False)      # the truth port's token (ADR-0022): the referee's, at launch only


@dataclass
class Slot:
    state: str = "down"
    reason: str | None = None
    environment: str | None = None
    op: str | None = None
    job: Job | None = None
    running: Running | None = None
    referee: str | None = None          # host:port of the robot's referee, when one was started
    cancel: bool = False                # a `down` with force while starting: the bring-up ends down, not up
    progress: dict | None = None        # the step the driver told last (`Job.report`) while `up` or `place` works: {phase, try?, of?, step}
    steps: int = 0                      # how many it has told: `progress.step`, which moves with every report
    truth_claimed: bool = False         # the truth token was given to its one reader (`truth_token`): for the life of this `up`; an adopted entry's is, so a restarted service never gives it out
    face: dict | None = None            # the simulated camera's face this `up` started (outpost_host.face, for a robot whose profile names a sensor page with a driver): {socket}; the row says it, a referee and a course serve no camera of their own then
    image: dict | None = None           # the simulated depth camera's image face this `up` started (outpost_host.imageface, for a robot whose profile declares a depth camera the gate renders): {socket}; the row says it under `image`, never `face`
    perception: dict | None = None      # the perception process this `up` started (outpost_host.perception, for a robot whose simulator profile has a `perception` sensor): {name, socket, control, recordings_dir, pid, contract, navigator_socket?}, or {name, state: "failed", reason}, or {name, state: "off", reason} (no process was started: no gateway block, or a model the block lacks); the row says it under its own key (RFC-0053 3.3)
    sensors: dict | None = None         # the sensor reader this `up` started (outpost_host.reader, a `real` robot whose profile names a sensor page with a driver, or a simulated one whose page's driver reads the robot's gate, `lego`): {robot: {name: {name, ws, control, recordings, recordings_dir, device, contract}}}, or {robot: {name: {name, state: "failed", reason}}}


def referee_goal_running(address: str, timeout: float = 3.0) -> bool:
    """Whether the referee at host:port reports a goal running (its `runner.status`, last_goal.state). A referee that does not answer is not
    running one. The token the service was started with goes in the request: the referee it started asks for it only beyond loopback."""
    host, _, port = address.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), timeout=timeout) as s:
            s.settimeout(timeout)
            token = os.environ.get(TOKEN_ENV)
            s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": "runner.status", "params": {"token": token} if token else {}}) + "\n").encode())
            reply = json.loads(s.makefile().readline())
    except (OSError, ValueError):
        return False
    last = ((reply.get("result") or {}).get("last_goal") or {}) if isinstance(reply, dict) else {}
    return last.get("state") == "running"


def is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    try:
        found = {ipaddress.ip_address(i[4][0]).is_loopback for i in socket.getaddrinfo(host, None)}
    except (OSError, ValueError):
        return False
    return found == {True}


def split_bind(bind: str) -> tuple:
    host, _, port = bind.rpartition(":")
    if not host or not port.isdigit() or not 0 <= int(port) < 65536:
        raise ValueError(f"--bind must be HOST:PORT, like {DEFAULT_BIND}, not {bind!r}")
    return host.strip("[]"), int(port)


def _need(body: dict, key: str, kind=str):
    v = body.get(key)
    if not isinstance(v, kind) or (kind is str and not v):
        raise Refused(400, "bad_request", f"'{key}' is required: {'a non-empty string' if kind is str else kind.__name__}")
    return v


def _pose(v, key: str) -> tuple:
    if not (isinstance(v, list) and len(v) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) != float("inf") for x in v)):
        raise Refused(400, "bad_request", f"'{key}' must be [x, y, yaw] in metres and radians, not {v!r}")
    return tuple(float(x) for x in v)


def _resolve(name: str) -> set:
    try:
        return {a[4][0] for a in socket.getaddrinfo(name, None)}
    except OSError:
        return set()


def _own_addresses() -> set:
    return _resolve(socket.gethostname()) | _resolve("localhost") | {"127.0.0.1", "::1"}


class _Cancelled(Exception):
    """A bring-up that was told to stop (`down` with force while starting)."""


class Service:
    def __init__(self, installation, drivers: dict, referee=None, bind: str = DEFAULT_BIND, token: str | None = None, ask=referee_goal_running,
                 say=lambda m: print(m, flush=True), reader=None, face=None, image_face=None, perception=None):
        """`drivers`: environment name -> a driver (`starts_simulator` False when it starts none: it takes no simulator lock; `up(job) -> Running`, `place(job, running, start, scene) -> Running`, `down(job, running)`,
        `refuses_place(job, start) -> str | None`). `referee`: `start(job, running) -> address`, `stop(job)`; None: no referee at all. `reader`: the sensor reader
        (outpost_host.reader.Reader: `start(job, running) -> sensors | None`, `stop(job)`, `record(job, sensors)`, `adopt(job, record) -> sensors | None`); None: none is ever started. `face`: the simulated camera's face
        (outpost_host.face.Face: `start(job, running) -> {socket} | None`, `stop(job)`, `adopt(job, record) -> {socket} | None`); None: none is ever started. `image_face`: the simulated depth camera's
        image face, the same three methods (outpost_host.imageface.ImageFace); None: none is ever started. `perception`: the perception
        process (outpost_host.perception.Perception: `start(job, running) -> row | None`, `stop(job)`, `record(job, row)`, `adopt(job, record) -> row | None`, `failure(row)`); None: none is ever started."""
        self.inst, self.drivers, self.referee, self.ask, self.say, self.reader, self.face = installation, drivers, referee, ask, say, reader, face
        self.image_face = image_face
        self.perception = perception
        self.host, self.port = split_bind(bind)
        self.token = token or None
        if not is_loopback(self.host) and not self.token:
            raise ValueError(f"bound to {self.host}, beyond loopback: set ${TOKEN_ENV} (up, down and place need it) or bind 127.0.0.1")
        self.slots: dict = {}
        self._mutex = threading.Lock()
        self._threads: list = []
        self.lock_wait_s = LOCK_WAIT_S      # how long a cleanup waits for the machine lock before it stops its own processes anyway
        self.server: ThreadingHTTPServer | None = None

    # -- what this machine's entries are ------------------------------------------------------------------------------------------------------

    def entries(self) -> list:
        """The installation's entries for this machine: those whose `host` is this service's URL, or all of them when they name one host only."""
        every = list(self.inst.environments)
        if len({e.host for e in every}) <= 1:
            return every
        return [e for e in every if self._is_me(e.host)]

    def _is_me(self, url: str) -> bool:
        u = urlsplit(url)
        port = self.server.server_address[1] if self.server else self.port
        if (u.port or 80) != port:
            return False
        name = u.hostname or ""
        if name in {self.host, "localhost", "127.0.0.1", "::1", socket.gethostname()}:
            return True
        if self.host not in ("0.0.0.0", "::"):
            return False
        # bound to every interface: the entry is mine only if its host is one of this machine's own addresses
        return bool(_own_addresses() & _resolve(name))

    def _entry(self, robot: str, environment: str):
        for e in self.entries():
            if (e.robot, e.environment) == (robot, environment):
                return e
        raise Refused(404, "no_such_environment", f"this machine has no entry for robot {robot!r} in environment {environment!r} "
                      f"(its entries: {[f'{e.robot}/{e.environment}' for e in self.entries()] or 'none'})")

    def _state_dir(self, entry) -> Path:
        from runfile import installation, layout
        try:
            host = layout.host(self.inst)
        except installation.NotNamed:
            raise Refused(409, "no_state_folder", f"{self.inst.source}: the installation names no `state` folder (nor a `data` whose state/ folder is the default), where an environment's processes keep their files") from None
        return host / f"{entry.robot}-{entry.environment}"

    # -- the API ------------------------------------------------------------------------------------------------------------------------------

    def environments(self) -> dict:
        """The entries and their addresses. The truth port's token (ADR-0022) is never here, for any caller: the referee is started with it and no one else is given it
        (a caller that needs the truth asks the referee, `runner.truth`)."""
        out = []
        with self._mutex:
            for e in self.entries():
                slot = self.slots.get(e.robot)
                row = {"robot": e.robot, "environment": e.environment, "up": False, "host": e.host}
                if slot and slot.state in ("up", "placing", "starting") and slot.environment == e.environment and slot.running is not None:
                    a = slot.running.addresses
                    # while the simulator is up but the referee not yet (`starting`), the row has the addresses and `host_json` and is not `up`: the referee
                    # being started reads its own host from here (ADR-0040 amendment 1: no host file)
                    row.update(up=slot.state == "up", **{k: a[k] for k in ("gate", "truth", "sockets") if k in a})
                    if slot.state == "placing":
                        row["restarting"] = True        # the simulator is being restarted: the addresses are where they were (a place keeps them) and answer again when it is up; a reader waits
                    if slot.running.host_json is not None:
                        row["host_json"] = slot.running.host_json
                    row["profile_version"] = slot.job.profile_version if slot.job is not None else None      # the stored version this `up` runs the robot on; None, the library profile
                    if slot.job is not None:
                        row["world"] = _world_id(slot.job)      # the scene this `up` runs in, by id (RFC-0048: Mission Control says which world runs)
                        row["start"] = list(slot.job.spawn) if slot.job.spawn is not None else None
                    if slot.referee:
                        row["referee"] = slot.referee
                    if slot.sensors:
                        row["sensors"] = slot.sensors
                    if slot.face:
                        row["face"] = slot.face
                    if slot.image:
                        row["image"] = slot.image
                    if slot.perception:         # a key of its own: `sensors` holds the one reader, and the referee picks the one reader of it
                        row["perception"] = slot.perception
                out.append(row)
        return {"environments": out}

    def status(self) -> dict:
        with self._mutex:
            robots = {e.robot: {"state": "down"} for e in self.entries()}
            for name, s in self.slots.items():
                row = {"state": s.state}
                if s.reason:
                    row["reason"] = s.reason
                if s.environment and s.state != "down":
                    row["environment"] = s.environment
                if s.op:
                    row["op"] = s.op
                    if s.progress and s.op in ("up", "place"):
                        row["progress"] = dict(s.progress)
                if s.sensors and s.state != "down":
                    row["sensors"] = s.sensors
                robots[name] = row
        return {"robots": robots, "lock": lock.status()}

    def up(self, body: dict) -> tuple:
        robot, env = _need(body, "robot"), _need(body, "environment")
        entry = self._entry(robot, env)
        driver = self.drivers.get(env)
        if driver is None:
            raise Refused(422, "not_supported", f"no host driver for environment {env!r} on this machine (it has: {sorted(self.drivers) or 'none'})")
        scene = body.get("scene")
        if scene is not None and not isinstance(scene, (dict, str)):
            raise Refused(400, "bad_request", "'scene' must be the scene's JSON (an object), its id, or the path of a scene file")
        scene = scene_by_id(scene)
        if scene is None and env != "real":
            raise Refused(409, "no_scene", f"bringing {robot} up in {env} needs the world it runs in: name a scene (`up {{robot, environment, scene}}`, by its id, "
                          "its content or a file; Mission Control's card sends the world chosen on it). An installation entry names none (RFC-0048).")
        start = start_of(robot, scene)
        version = body.get("profile_version")
        if version is not None and (not isinstance(version, int) or isinstance(version, bool) or version < 1):
            raise Refused(400, "bad_request", "'profile_version' must be a stored version number (1 or more)")
        with_referee = body.get("referee", True)
        if not isinstance(with_referee, bool):
            raise Refused(400, "bad_request", "'referee' must be true or false")
        stepped = body.get("stepped", False)
        if not isinstance(stepped, bool):
            raise Refused(400, "bad_request", "'stepped' must be true or false")
        if stepped and env != "mujoco":
            raise Refused(422, "not_supported", f"a stepped run is MuJoCo's only (RFC-0062): {robot} in {env} runs on real time")
        with self._mutex:
            slot = self.slots.setdefault(robot, Slot())
            if slot.job is not None and slot.environment == env and (slot.op == "up" or slot.state == "up") and slot.job.stepped != stepped:
                raise Refused(409, "other_clock", f"{robot} is up {'stepped' if slot.job.stepped else 'on real time'}: take it down first")
            if slot.op == "up" and slot.environment == env:
                return 202, {"state": "starting"}
            if slot.op:
                raise Refused(409, "busy", f"{robot} is busy ({slot.op}): poll /status")
            if slot.state == "up" and slot.environment == env:
                return 200, {"state": "up"}
            if slot.state in ("up", "placing"):
                raise Refused(409, "up_elsewhere", f"{robot} is up in {slot.environment!r}: take it down first")
            job = Job(robot, env, entry, self.inst, self._state_dir(entry), scene, start, version, stepped)
            slot.state, slot.reason, slot.environment, slot.op, slot.job, slot.running, slot.referee = "starting", None, env, "up", job, None, None
            slot.cancel, slot.progress, slot.truth_claimed, job.progress = False, None, False, self._reporter(slot)
        self._spawn(self._do_up, slot, driver, job, with_referee and self.referee is not None)
        return 202, {"state": "starting"}

    def down(self, body: dict) -> tuple:
        robot, force = _need(body, "robot"), bool(body.get("force", False))
        with self._mutex:
            slot = self.slots.get(robot)
            if slot is None or slot.state == "down" and not slot.op:
                return 200, {"state": "down"}
            if slot.op == "up" and force:
                slot.cancel = True          # the bring-up in flight sees it between its steps and cleans up
                return 202, {"state": slot.state, "op": "cancel"}
            if slot.op:
                raise Refused(409, "busy", f"{robot} is busy ({slot.op}): poll /status")
            slot.op = "down"            # reserved: the referee is asked outside the lock (its answer may take seconds), and another verb meanwhile is `busy`
        try:
            self._refuse_running(slot, force, "take it down")
        except Refused:
            with self._mutex:
                slot.op = None
            raise
        self._spawn(self._do_down, slot)
        return 202, {"state": slot.state, "op": "down"}

    def place(self, body: dict) -> tuple:
        robot, force = _need(body, "robot"), bool(body.get("force", False))
        start = _pose(body["start"], "start") if body.get("start") is not None else None
        scene = body.get("scene")
        if scene is not None and not isinstance(scene, (dict, str)):
            raise Refused(400, "bad_request", "'scene' must be the scene's JSON (an object), its id, or the path of a scene file")
        scene = scene_by_id(scene)
        if start is None and scene is None:
            raise Refused(400, "bad_request", "place needs a 'start' pose, a 'scene', or both")
        with self._mutex:
            slot = self.slots.get(robot)
            if slot is None or slot.state != "up" and not slot.op:
                raise Refused(409, "not_up", f"{robot} is not up (state {slot.state if slot else 'down'}): nothing to place")
            if slot.op:
                raise Refused(409, "busy", f"{robot} is busy ({slot.op}): poll /status")
            why = self.drivers[slot.environment].refuses_place(slot.job, start)
            if why:
                raise Refused(422, "cannot_place", why)
            slot.op = "place"           # reserved, as in `down`; the state says `placing` once the referee has said no goal is running
        try:
            self._refuse_running(slot, force, "place it")
        except Refused:
            with self._mutex:
                slot.op = None
            raise
        with self._mutex:
            slot.state, slot.reason, slot.progress = "placing", None, None
            slot.job.progress = self._reporter(slot)
        self._spawn(self._do_place, slot, start, scene)
        return 202, {"state": "placing"}

    def truth_token(self, body: dict) -> tuple:
        """The truth port's token (ADR-0022, ADR-0040 amendment 5) to the one caller that is the robot's referee: an `up` with `referee: false` has none of ours, so its
        caller (the challenge course) reads the truth itself and asks for the token here, once per `up`, as `up`, `down` and `place` are asked (the service's token when it has
        one). A second ask is `claimed`; an entry with a referee (that caller asks the referee, `runner.truth`), one this service adopted, a robot with no truth port
        (the duck's, a real robot's) and one that is not up are refused. `place` keeps the token and the claim; `down` and a new `up` forget both."""
        robot = _need(body, "robot")
        with self._mutex:
            slot = self.slots.get(robot)
            if slot is None or slot.state not in ("up", "placing") or slot.running is None:
                raise Refused(409, "not_up", f"{robot} is not up (state {slot.state if slot else 'down'}): there is no truth token to give")
            if slot.referee:
                raise Refused(409, "has_referee", f"{robot} has a referee at {slot.referee}, which holds the truth token: ask it (`runner.truth`)")
            token = slot.running.truth_token
            if not token:
                raise Refused(404, "no_token", f"{robot} in {slot.environment!r} has no truth token: its truth port takes none")
            if slot.truth_claimed:
                raise Refused(409, "claimed", f"{robot}'s truth token was given out for this `up` already: it is given once; take the robot down and up again for a new one")
            slot.truth_claimed = True
        return 200, {"truth_token": token}

    def _refuse_running(self, slot: Slot, force: bool, what: str) -> None:
        if not force and slot.referee and self.ask(slot.referee):
            raise Refused(409, "goal_running", f"the referee at {slot.referee} reports a goal running: stop it, or pass force to {what} anyway")

    # -- the work, in threads ---------------------------------------------------------------------------------------------------------------

    def _spawn(self, fn, *args) -> None:
        t = threading.Thread(target=fn, args=args, name=f"outpost-host-{fn.__name__}")
        self._threads.append(t)
        t.start()

    def _reporter(self, slot: Slot):
        def report(phase: str, n: int | None = None, of: int | None = None) -> None:
            with self._mutex:
                slot.steps += 1
                slot.progress = {"phase": phase, **({"try": n, "of": of} if n is not None else {}), "step": slot.steps}
        return report

    def _record_up(self, slot: Slot) -> None:
        """What a later service needs to adopt this entry as up: its environment, its referee, and what `up` was asked for. No secret: the driver's own record
        (the host's description, the truth token) is another file, with mode 0600."""
        job = slot.job
        scene = job.scene if isinstance(job.scene, (str, Path)) else str(job.state / "scene.json") if job.scene is not None else None
        try:
            job.state.mkdir(parents=True, exist_ok=True)
            (job.state / RECORD).write_text(json.dumps({"environment": slot.environment, "referee": slot.referee, "scene": None if scene is None else str(scene),
                                                        "start": None if job.spawn is None else list(job.spawn),
                                                        "profile_version": job.profile_version, **({"stepped": True} if job.stepped else {}),
                                                        **({"reader": self.reader.record(job, slot.sensors)} if slot.sensors and self.reader is not None else {}),      # the key only when one runs: no reader, the record is as it was
                                                        **({"face": slot.face} if slot.face and self.face is not None else {}),
                                                        **({"image": slot.image} if slot.image and self.image_face is not None else {}),
                                                        **({"perception": self.perception.record(job, slot.perception)} if slot.perception and self.perception is not None else {})}))
        except OSError as exc:
            self.say(f"outpost-host: {job.robot}: the record that lets a restarted service adopt it could not be written: {exc}")

    @staticmethod
    def _forget(job: Job) -> None:
        (job.state / RECORD).unlink(missing_ok=True)

    def _failed(self, slot: Slot, exc: BaseException, keep: bool = False) -> None:
        with self._mutex:
            slot.state, slot.reason, slot.op = "failed", f"{type(exc).__name__}: {exc}"[:1500], None
            if not keep:
                slot.running, slot.referee, slot.sensors, slot.face, slot.image, slot.perception = None, None, None, None, None, None
                self._forget(slot.job)
        self.say(f"outpost-host: {slot.job.robot} failed: {slot.reason}")

    def _cleanup(self, slot: Slot, driver) -> None:
        try:
            if self.perception is not None:     # first (RFC-0053 3.3): by its pid file, as the reader's; a call it has out is not waited for
                self.perception.stop(slot.job)
        except Exception as exc:
            self.say(f"outpost-host: stopping {slot.job.robot}'s perception process: {exc}")
        try:
            if self.referee is not None:
                self.referee.stop(slot.job)
        except Exception as exc:                # a cleanup that fails must not hide the failure that caused it
            self.say(f"outpost-host: stopping {slot.job.robot}'s referee: {exc}")
        try:
            if self.face is not None:       # by its pid file, as the reader's
                self.face.stop(slot.job)
        except Exception as exc:
            self.say(f"outpost-host: stopping {slot.job.robot}'s camera face: {exc}")
        try:
            if self.image_face is not None:     # by its pid file, as the face's
                self.image_face.stop(slot.job)
        except Exception as exc:
            self.say(f"outpost-host: stopping {slot.job.robot}'s image face: {exc}")
        try:
            if self.reader is not None:     # by its pid file, whether or not the profile names a camera now
                self.reader.stop(slot.job)
        except Exception as exc:
            self.say(f"outpost-host: stopping {slot.job.robot}'s sensor reader: {exc}")
        try:
            driver.down(slot.job, slot.running)
        except Exception as exc:
            self.say(f"outpost-host: taking {slot.job.robot} down: {exc}")

    @staticmethod
    def _sim_lock(driver, command: str, **kw):
        """The machine's simulator lock for what a driver does, unless it starts no simulator (`starts_simulator = False`: a real robot's `up` and `down`)."""
        if getattr(driver, "starts_simulator", True) is False:
            return contextlib.nullcontext()
        return lock.held(command=command, **kw)

    def _cleanup_locked(self, slot: Slot, driver, what: str) -> None:
        """`_cleanup` under the machine lock, which it waits for `lock_wait_s` only: our own processes are stopped even when someone else holds it."""
        try:
            with self._sim_lock(driver, f"outpost-host {what} {slot.job.robot}", timeout=self.lock_wait_s):
                self._cleanup(slot, driver)
        except lock.LockTimeout as exc:
            self.say(f"outpost-host: {slot.job.robot}: {exc}; stopping its processes without the lock")
            self._cleanup(slot, driver)

    def _do_up(self, slot: Slot, driver, job: Job, with_referee: bool) -> None:
        try:
            with self._sim_lock(driver, f"outpost-host up {job.robot} {job.environment}"):
                running = driver.up(job)
                with self._mutex:
                    slot.running = running
                    cancelled = slot.cancel
                if cancelled:
                    raise _Cancelled()
                face = self.face.start(job, running) if self.face is not None else None       # before the referee, which finds its socket answering: a face that fails fails the `up`
                with self._mutex:
                    slot.face = face
                    cancelled = slot.cancel
                if cancelled:
                    raise _Cancelled()
                image = self.image_face.start(job, running) if self.image_face is not None else None      # the depth camera's, beside the face and never in its place: a face that fails fails the `up`
                with self._mutex:
                    slot.image = image
                sensors = self.reader.start(job, running) if self.reader is not None else None      # after the image face, whose socket a simulated camera's reader reads, and before the referee: a reader that fails is a row that says so, the robot is up
                why = self.reader.failure(sensors) if self.reader is not None else None
                if why:
                    self.say(f"outpost-host: {job.robot}: its sensor reader failed, and the robot is up without it: {why}")
                with self._mutex:
                    slot.sensors = sensors
                    cancelled = slot.cancel
                if cancelled:
                    raise _Cancelled()
                perception = self.perception.start(job, running) if self.perception is not None else None      # after the face and the image face (its image socket) and before the referee; one that fails is a row that says so, the robot is up
                why = self.perception.failure(perception) if self.perception is not None else None
                if why:
                    self.say(f"outpost-host: {job.robot}: its perception process failed, and the robot is up without it (a goal that needs it is refused): {why}")
                elif self.perception is not None and self.perception.off(perception):
                    self.say(f"outpost-host: {job.robot}: its perception process is off, and the robot is up without it (goals that do not need it run; one that does is refused): {self.perception.off(perception)}")
                with self._mutex:
                    slot.perception = perception
                    cancelled = slot.cancel
                if cancelled:
                    raise _Cancelled()
                # a real robot's referee needs the host its driver describes (the sockets the installation names); a driver that gave none has a robot with no navigator of ours
                address = self.referee.start(job, running) if with_referee and (job.environment != "real" or running.host_json is not None) else None
                with self._mutex:
                    cancelled = slot.cancel
                if cancelled:
                    raise _Cancelled()
        except BaseException as exc:
            self._cleanup_locked(slot, driver, "up (cleanup)")
            if isinstance(exc, _Cancelled) or slot.cancel:
                with self._mutex:
                    slot.state, slot.reason, slot.op, slot.running, slot.referee, slot.cancel = "down", None, None, None, None, False
                    slot.sensors = slot.face = slot.image = slot.perception = None
                self._forget(job)
                self.say(f"outpost-host: {job.robot} start cancelled")
            else:
                self._failed(slot, exc)
            return
        with self._mutex:
            slot.referee, slot.state, slot.op = address, "up", None
        self._record_up(slot)
        self.say(f"outpost-host: {job.robot} is up in {job.environment}")

    def _do_place(self, slot: Slot, start, scene) -> None:
        driver = self.drivers[slot.environment]
        try:
            with self._sim_lock(driver, f"outpost-host place {slot.job.robot}"):
                running = driver.place(slot.job, slot.running, start, scene)
        except BaseException as exc:
            self._failed(slot, exc, keep=True)
            return
        with self._mutex:
            slot.running, slot.state, slot.op = running, "up", None

    def _do_down(self, slot: Slot) -> None:
        driver = self.drivers[slot.environment]
        try:
            self._cleanup_locked(slot, driver, "down")
        finally:
            with self._mutex:
                slot.state, slot.reason, slot.op, slot.running, slot.referee = "down", None, None, None, None
                slot.sensors = slot.face = slot.image = slot.perception = None
            self._forget(slot.job)

    # -- what an earlier service left ---------------------------------------------------------------------------------------------------------

    @staticmethod
    def _alive(pid_file: Path, name: str) -> bool:
        """Whether the pid file's process is still `name`: it is there and its command line names the program (a pid can be reused; nothing is signalled here)."""
        try:
            pid = int(pid_file.read_text().strip() or 0)
        except (OSError, ValueError):
            return False
        cmd = command_of(pid)
        return bool(cmd) and name in cmd and "<defunct>" not in cmd

    def adopt(self) -> None:
        """Find what an earlier service left running, by the pid files of this machine's entries (call it once, before serving). An entry that was up, with every
        one of its programs still the program its pid file names, is adopted: state `up`, its addresses and referee restored from the records, so it is taken
        down or placed as if this service had started it. Anything else that an earlier service left, a half-started entry or an up one with a program gone, is
        stopped: this service never leaves a process behind. A pid file whose process is not its program is never signalled (`simulator.terminate` checks
        the command line) and its record goes."""
        for e in self.entries():
            driver = self.drivers.get(e.environment)
            restore = getattr(driver, "restore", None)
            try:
                state = self._state_dir(e)
            except Refused:
                continue
            if restore is None or not ((state / RECORD).exists() or (state / "host.json").exists()):
                continue
            job = Job(e.robot, e.environment, e, self.inst, state, None, None, None)
            try:
                up = json.loads((state / RECORD).read_text()) if (state / RECORD).exists() else None
            except (OSError, ValueError):
                up = None
            try:
                running = restore(job)
            except Exception as exc:        # a record that cannot be read: what its pid files name is still stopped below
                self.say(f"outpost-host: {e.robot}: the record of what an earlier service started cannot be read ({type(exc).__name__}: {exc})")
                running = None
            programs = list(driver.programs(job, running)) if running is not None else []
            if up and up.get("referee"):
                programs.append((state / "referee.pid", REFEREE_PROGRAM))
            gone = [name for pid_file, name in programs if not self._alive(pid_file, name)]
            sensors = None
            if up and up.get("reader"):         # a reader this entry's `up` started: still that reader, or the entry is not adopted (and the reader is stopped with the rest)
                sensors = self.reader.adopt(job, up["reader"]) if self.reader is not None else None
                if sensors is None:
                    gone.append("outpost-sensor")
            face = None
            if up and up.get("face"):           # a face this entry's `up` started: still that face, or the entry is not adopted (and the face is stopped with the rest)
                face = self.face.adopt(job, up["face"]) if self.face is not None else None
                if face is None:
                    gone.append("outpost-runner face")
            image = None
            if up and up.get("image"):          # an image face this entry's `up` started: still that program, or the entry is not adopted (and it is stopped with the rest)
                image = self.image_face.adopt(job, up["image"]) if self.image_face is not None else None
                if image is None:
                    gone.append("outpost-runner image-face")
            perception = None
            if up and up.get("perception"):     # a perception process this entry's `up` started (or its failure): still that process, or the entry is not adopted (and the process is stopped with the rest)
                perception = self.perception.adopt(job, up["perception"]) if self.perception is not None else None
                if perception is None:
                    gone.append("outpost-perception")
            with self._mutex:
                taken = self.slots.get(e.robot)
            if up and running is not None and (programs or sensors) and not gone and not (taken and taken.state != "down"):      # a real robot's reader is a program of the entry that no driver lists
                job.scene, job.profile_version, job.stepped = up.get("scene"), up.get("profile_version"), bool(up.get("stepped"))
                job.spawn = tuple(up["start"]) if up.get("start") else None
                with self._mutex:
                    self.slots[e.robot] = slot = Slot("up", None, e.environment, None, job, running, up.get("referee"), truth_claimed=True, sensors=sensors, face=face, image=image, perception=perception)
                job.progress = self._reporter(slot)
                self.say(f"outpost-host: adopted {e.robot} in {e.environment}: {len(programs)} programs still running from an earlier service"
                         + (" and its sensor reader" if sensors else "") + (" and its camera face" if face else "") + (" and its image face" if image else "")
                         + (" and its perception process" if perception else ""))
                continue
            slot = Slot("down", None, e.environment, None, job, running)
            self._cleanup_locked(slot, driver, "adopt (cleanup)")
            self._forget(job)
            self.say(f"outpost-host: stopped what an earlier service left of {e.robot} in {e.environment}"
                     + (f" (gone already: {', '.join(gone)})" if up and gone else "" if up else " (it was still starting)"))

    # -- the HTTP server ------------------------------------------------------------------------------------------------------------------------

    def serve(self) -> None:
        service = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            server_version = "outpost-host"

            def log_message(self, *args) -> None:
                pass

            def _send(self, status: int, body: dict) -> None:
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _fail(self, e: Refused) -> None:
                self._send(e.status, {"ok": False, "error": {"code": e.code, "message": e.message}})

            def do_GET(self) -> None:
                path = urlsplit(self.path).path.rstrip("/")
                try:
                    if path == "/environments":
                        self._send(200, service.environments())
                    elif path == "/status":
                        self._send(200, service.status())
                    else:
                        raise Refused(404, "not_found", f"no route GET {path}")
                except Refused as e:
                    self._fail(e)

            def do_POST(self) -> None:
                path = urlsplit(self.path).path.rstrip("/")
                routes = {"/up": service.up, "/down": service.down, "/place": service.place, "/truth-token": service.truth_token}
                try:
                    if path not in routes:
                        raise Refused(404, "not_found", f"no route POST {path}")
                    service._authorise(self.headers.get("Authorization"))
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > MAX_BODY:
                        raise Refused(413, "too_large", f"the body is over {MAX_BODY} bytes")
                    try:
                        body = json.loads(self.rfile.read(n) or b"{}")
                    except ValueError:
                        raise Refused(400, "bad_request", "the body is not JSON") from None
                    if not isinstance(body, dict):
                        raise Refused(400, "bad_request", "the body must be a JSON object")
                    status, answer = routes[path](body)
                    self._send(status, {"ok": True, **answer})
                except Refused as e:
                    self._fail(e)
                except Exception as e:      # a handler's own fault: said, not a dropped connection
                    self._fail(Refused(500, "internal", f"{type(e).__name__}: {e}"))

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True
            address_family = socket.AF_INET6 if ":" in self.host else socket.AF_INET

        self.server = Server((self.host, self.port), Handler)
        self.port = self.server.server_address[1]
        self.server.serve_forever()

    def _authorise(self, header: str | None) -> None:
        if not self.token:
            return
        given = header[7:] if header and header[:7].lower() == "bearer " else ""
        if not hmac.compare_digest(given.encode(), self.token.encode()):
            raise Refused(401, "unauthorized", f"up, down and place need `Authorization: Bearer <${TOKEN_ENV}>`")

    def shutdown(self, bring_down: bool = True) -> None:
        """Stop serving; then take down what this service brought up (each robot's referee, then its simulator) and wait for the work in flight."""
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
        with self._mutex:
            for slot in self.slots.values():
                if slot.op == "up":
                    slot.cancel = True      # a start still in flight ends at its next step instead of finishing
        for t in list(self._threads):
            t.join(timeout=600)
        if not bring_down:
            return
        for slot in list(self.slots.values()):
            if slot.state in ("up", "failed", "placing", "starting") and slot.job is not None:
                self._cleanup_locked(slot, self.drivers[slot.environment], "down")
                self._forget(slot.job)
                slot.state, slot.running, slot.referee, slot.op, slot.cancel = "down", None, None, None, False
                slot.sensors = None
