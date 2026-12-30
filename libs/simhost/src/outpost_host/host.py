"""The simulator host's description (RFC-0021 §3): what one running simulator provides, so nothing of this machine is a default in the navigator. There is no
host file (ADR-0041 decision 9, W3): the host service builds the description from the installation's `environments` entry and `simulators` (outpost_host.drivers)
and gives it out as `host_json` in `/environments`; `parse` reads one into a Host, and `outpost_host.running` asks the service for the one that is up. The
description, as the service gives it for the duck:

    {"host": 1, "kind": "pollen-duck-sim", "robot": "duck-a",
     "pollen": {"microduck": "/work/pollen/microduck", "microduck_rl": "/work/pollen/microduck_rl"},
     "state": "~/.local/state/outpost/host/duck-pollen/sim", "truth_port": 7801, "cargo_bin": "~/.cargo/bin"}

`state` is duck-sim's own folder: the robot's sockets are `<robot>.sock`, `<robot>-tof.sock`, `<robot>-map.sock`,
the gate's `<robot>-gate.sock` and the camera's `<robot>-camera.sock` there, unless `sockets` names one (keys robot, depth,
map, gate, camera; the camera is served by the runner, RFC-0021 step 6). `truth_port` is the
body server's (the evaluator's only); null on a host with no truth (the real duck behind its forwarded sockets).

The description above is the duck's (`pollen-duck-sim`). Its `kind` picks the reader (kinds.KINDS); the LEGO robots' kind, `mujoco` (a robot's own
gate program on MuJoCo, no Pollen keys; ADR-0040 decision 10, RFC-0037, ADR-0039), is read into a MujocoHost (its parse refuses a host when
MuJoCo does not import in nxt-web's venv). `gate_program` names which program is the robot's gate: `nxt-web` (the NXT's: nxt-web run with
--sim) or `ev3-gate` (the EV3's: its gate program on a simulated brick, apps/ev3-gate/ev3_sim.py):

    {"host": 1, "kind": "mujoco", "robot": "nxt-1", "state": "~/.cache/nxt-sim", "gate_program": "nxt-web",
     "gate": "127.0.0.1:8001", "truth_port": 8000, "project": "<checkout>/robots/nxt-shooterbot",
     "scene": "scenes/apartment/scene.json", "start": [0, 0, 0]}

`gate` is the host:port the gate listens on, where Mission Control reaches the robot (RFC-0033 gap 4). `truth_port` is the HTTP port of the
simulator's truth (`GET /api/sim/truth` and `/api/sim/geometry`, read-only, on the gate's host; never the gate's port, ADR-0040 decisions 8 and
10): the `--truth-port` of both gate programs (nxt-web and ev3_sim.py), a port that serves nothing else; absent, the gate's port less one.
nxt-web's own page and API (`--port`) are on `page_port` when the file names one (nxt-web only), else on a free port. `start` is x, y in metres and yaw in radians (the truth's unit); `project` is the robots/nxt-shooterbot checkout (the nxt-web program's project)
whose venv runs the simulator (MuJoCo, outpost_mujoco). The optional `program` is the gate program's file (default `.venv/bin/outpost-gate` in `project`,
or `apps/ev3-gate/ev3_sim.py` beside it); `model` (EV3 only; default robots/ev3-base/robot.xml) is the robot's MuJoCo model, which
nxt-web has built in; the world's numbers (the ultrasonic's cone, range and mount, the body, the NXT's speed) are the robot's profile's, read by the gate program
(RFC-0044 step 4d): a `params` file is refused, `params: null` is what a host file once wrote and still loads; `takeover_names`
(both gate programs) is a file of client names (one per line) that may take the control lock from its holder, passed as `--takeover-names` (nxt-web) or `--takeover` per name (the EV3);
absent or null: nobody may.

A host file with a `connector` block (RFC-0038 steps 9b and 11) also has the robot's `robot` and `depth` sockets, `<robot>.sock` and
`<robot>-tof.sock` in `state`: a reset starts outpost-connect in front of the gate after the gate program has settled, and stops it with it.
The block names `program` (default `libs/legoconnect/.venv/bin/outpost-connect` beside the nxt-web checkout) and `profile` (default
`robots/nxt-shooterbot/profile.json`, or `robots/ev3-base/profile.json` for the EV3): the profile is the only source of the connector's speeds and of
its wheel geometry (`localisation.odometry`, the simulated tachos' own, measured by MuJoCo and recorded in `calibration/sim/`; RFC-0044 step 4a). A
block that names the geometry is refused.
Without the block the host has neither socket and no connector is started. The truth stays on its own port: the connector never carries
it (ADR-0022).

`image` (true; the EV3's gate program only) says the robot's profile declares a depth camera the gate renders (RFC-0039's revision of 2026-12-25, R5): the host then has an
`image` socket, `<robot>-image.sock` in `state`, which `outpost-runner image-face` serves (`camera.image`, RFC-0053 4.3) and the perception process and the simulated camera's
reader (outpost_host.reader, for a page to watch) hold; it is no
`camera` socket, so no navigator is handed it. A host without the key has none (`outpost_host.socket(host, "image")` is None) and is as it was.

    "connector": {"profile": "robots/nxt-shooterbot/profile.json"}

The kinds `nxt-mujoco-sim` and `ev3-mujoco-sim` this replaced are refused, naming `mujoco`; recorded runs keep the kind they were made with.

The kind `real` is a real robot's host (DUCK-BRINGUP.md N2): the host service's `real` driver describes it from the installation's connections, and the referee reads it as it reads a
simulator's. Nothing is simulated or started: it names the sockets a navigator is given, `gate` (where the lease is taken), `robot`, `depth` and, for the duck, `map`, and has no truth
(`has_truth` is false), no checkout and no camera socket:

    {"host": 1, "kind": "real", "robot": "duck", "sockets": {"gate": "~/.cache/duck-real/duck-gate.sock", "robot": "~/.cache/duck-real/duck.sock",
                                                              "depth": "~/.cache/duck-real/duck-tof.sock", "map": "~/.cache/duck-real/duck-map.sock"}}"""

from __future__ import annotations

import math
import os
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

VERSION = 1
SOCKETS = {"robot": "{robot}.sock", "depth": "{robot}-tof.sock", "map": "{robot}-map.sock", "gate": "{robot}-gate.sock",
           "camera": "{robot}-camera.sock"}
SOCKET_NAMES = tuple(SOCKETS)
KEYS = {"host", "kind", "robot", "pollen", "state", "truth_port", "cargo_bin", "sockets"}
MUJOCO_KEYS = {"host", "kind", "robot", "state", "gate_program", "gate", "truth_port", "project", "program", "model", "scene", "start", "params",
               "takeover_names", "page_port", "connector", "image", "profile", "stepped"}
GATE_PROGRAMS = ("nxt-web", "ev3-gate")
REAL_GATE_PROGRAMS = GATE_PROGRAMS + ("robotd",)      # a real robot's `backend` (robot.json): the duck's robotd is no gate program on MuJoCo, and is the real duck's
REAL_KEYS = {"host", "kind", "robot", "sockets"}
REAL_SOCKETS = ("gate", "robot", "depth", "map")    # a real host names these: the gate the navigator takes the lease at, and the sockets it is given; no camera (the runner serves one from the truth)
CONNECTOR_KEYS = {"program", "profile"}
GEOMETRY_KEYS = ("sprocket_diameter_m", "track_width_m")        # a connector block names none: the profile's localisation.odometry does
CONNECTOR_SOCKETS = {"robot": "{robot}.sock", "depth": "{robot}-tof.sock"}      # the duck's names (SOCKETS), for the two the connector serves


class HostError(ValueError):
    """A simulator host description is wrong."""


def _path(v) -> Path:
    return Path(os.path.expanduser(str(v)))


@dataclass(frozen=True)
class Host:
    source: Path
    kind: str
    robot: str
    microduck: Path
    microduck_rl: Path
    state: Path
    truth_port: int | None
    cargo_bin: Path
    sockets: dict = field(default_factory=dict)     # robot, depth, map, gate, camera -> Path

    @property
    def scenarios(self) -> Path:
        """Where challenge scenes are written for the simulator to load."""
        return self.state / "scenarios"

    @property
    def scene_dir(self) -> Path:
        """Pollen's robot folder: the scene files a challenge scene is built from."""
        return self.microduck_rl / "src" / "mjlab_microduck" / "robot" / "microduck"

    def as_json(self) -> dict:
        return {"host": VERSION, "kind": self.kind, "robot": self.robot,
                "pollen": {"microduck": str(self.microduck), "microduck_rl": str(self.microduck_rl)},
                "state": str(self.state), "truth_port": self.truth_port, "cargo_bin": str(self.cargo_bin),
                "sockets": {k: str(v) for k, v in self.sockets.items()}}


@dataclass(frozen=True)
class Connector:
    """The LEGO connector (libs/legoconnect, RFC-0038 section 3.4) a reset starts in front of nxt-web's gate. Its speeds and its wheel geometry
    are the profile's (outpost_connect.settings), never the host's."""
    program: Path           # <repo>/libs/legoconnect/.venv/bin/outpost-connect
    profile: Path           # the robot's profile: locomotion.cruise_mps and yaw_max_rad_s, the connector's only source of its speeds


@dataclass(frozen=True)
class MujocoHost:
    """The host of `mujoco`: a LEGO robot's gate program on MuJoCo (nxt-web --sim, or the EV3's gate on a simulated brick), nothing of Pollen's.
    A caller that reaches for a duck field (microduck, sockets, scenarios) gets an AttributeError at once, not a wrong path."""
    source: Path
    kind: str
    robot: str
    state: Path             # where our restart keeps the gate program's pid file and log
    gate_program: str       # "nxt-web" or "ev3-gate"
    gate: str               # host:port the gate listens on: where Mission Control reaches the robot, and outpost-connect's upstream
    truth_port: int         # the HTTP port of the truth (/api/sim/truth), on the gate's host
    project: Path           # robots/nxt-shooterbot: <project>/.venv/bin/python runs ev3_sim.py, and <project>/.venv/bin/outpost-gate is nxt-web
    program: Path           # what is started: .venv/bin/outpost-gate, or apps/ev3-gate/ev3_sim.py
    scene: Path             # scene.json for --world
    start: tuple            # x, y, yaw: metres, metres, radians (the unit of the truth's pose)
    model: Path | None = None               # the robot's MuJoCo model (--model), where the gate program takes one: the EV3's; None for nxt-web
    takeover_names: Path | None = None      # nxt-web's --takeover-names file, or None: nobody may take the lock
    connector: Connector | None = None      # started in front of the gate on reset; None: the host has no robot or depth socket
    page_port: int | None = None            # nxt-web's own page and API (--port), where a caller wants them; None: a free port nobody here needs
    profile: Path | None = None             # the robot's profile, for a gate program that has no connector to take it from and a model that is not beside it (a kit variant's robot.xml, a symlink resolved to the body's folder); else None
    image: bool = False                     # the robot's profile declares a depth camera the gate renders (RFC-0039's revision of 2026-12-25, R5): the host then has an `image` socket, the image face's
    stepped: bool = False                   # a stepped run (RFC-0062): the gate program's clock is every program's, served on `clock_socket`
    truth_token: str | None = field(default=None, repr=False, compare=False)    # the truth port's token (ADR-0022), made by the host service per `up`; never in as_json or a host file

    @property
    def connector_sockets(self) -> dict:
        """The connector's two Unix sockets (robot, depth) in the state folder, as the duck's are; empty without a connector. The LEGO robots
        have no map and no camera socket, and their gate is TCP (`gate`)."""
        if self.connector is None:
            return {}
        return {k: self.state / pattern.format(robot=self.robot) for k, pattern in CONNECTOR_SOCKETS.items()}

    @property
    def clock_socket(self) -> Path | None:
        """The stepped clock's Unix socket (`<robot>-clock.sock` in the state folder), served by the gate program; None on real time."""
        return self.state / f"{self.robot}-clock.sock" if self.stepped else None

    @property
    def image_socket(self) -> Path | None:
        """The image face's Unix socket (`<robot>-image.sock` in the state folder), served by `outpost-runner image-face`; None for a host with no camera to render (the vanilla robots')."""
        return self.state / f"{self.robot}-image.sock" if self.image else None

    @property
    def view_socket(self) -> Path | None:
        """The same face's other Unix socket (`<robot>-view.sock`): the depth picture as a planar view of distances, the navigator's (map_fix@1). It gives no picture."""
        return self.state / f"{self.robot}-view.sock" if self.image else None

    def connections(self) -> dict:
        return {"truth": f"http://{self.gate.rpartition(':')[0]}:{self.truth_port}", "gate": self.gate}

    def as_json(self) -> dict:
        d = {"host": VERSION, "kind": self.kind, "robot": self.robot, "state": str(self.state), "gate_program": self.gate_program, "gate": self.gate,
             "truth_port": self.truth_port, "project": str(self.project), "program": str(self.program), "scene": str(self.scene),
             "start": list(self.start)}
        if self.model is not None:
            d["model"] = str(self.model)
        d["takeover_names"] = None if self.takeover_names is None else str(self.takeover_names)
        if self.gate_program == "nxt-web":
            d["page_port"] = self.page_port
        if self.connector is not None:
            c = self.connector
            d["connector"] = {"program": str(c.program), "profile": str(c.profile)}
        if self.image:
            d["image"] = True
        if self.profile is not None:
            d["profile"] = str(self.profile)
        if self.stepped:
            d["stepped"] = True
        return d


@dataclass(frozen=True)
class RealHost:
    """The host of `real`: a real robot, where a host service reaches it (ADR-0040 decision 11, amendment 3 and DUCK-BRINGUP.md N2). Nothing is simulated and nothing here is started:
    the host is the sockets the referee gives its navigator, named by the installation's connections. It has no truth (`has_truth` is false), so the runner has no sampler,
    no truth guardrails and no camera for it, and a run on it is `real`."""
    source: Path
    kind: str
    robot: str
    sockets: dict       # gate, robot, depth, map (as named) -> Path

    def as_json(self) -> dict:
        return {"host": VERSION, "kind": self.kind, "robot": self.robot, "sockets": {k: str(v) for k, v in self.sockets.items()}}


def parse_real(d: dict, source: Path) -> RealHost:
    def bad(why: str) -> HostError:
        return HostError(f"{source}: {why}")

    extra = set(d) - REAL_KEYS
    if extra:
        raise bad(f"unknown keys {sorted(extra)} for kind {d['kind']!r} (known: {sorted(REAL_KEYS)})")
    robot = _robot(d, bad)
    named = d.get("sockets")
    if not isinstance(named, dict) or not set(named) <= set(REAL_SOCKETS) or not all(isinstance(v, str) and v for v in named.values()):
        raise bad(f"'sockets' must name sockets from {list(REAL_SOCKETS)}, each a path")
    missing = [k for k in ("gate", "robot", "depth") if k not in named]
    if missing:
        raise bad(f"'sockets' must name the gate, robot and depth sockets a navigator is given (missing {missing})")
    return RealHost(source, d["kind"], robot, {k: _path(v) for k, v in named.items()})


def parse(d: dict, source: Path):
    """The host a description (`host_json`) gives: its `kind` picks the reader (kinds.KINDS), which knows that kind's keys."""
    from outpost_host.kinds import KINDS     # kinds imports this module: the table is read when a file is, not at import

    if not isinstance(d, dict):
        raise HostError(f"{source}: not a JSON object")
    if d.get("host") != VERSION:
        raise HostError(f"{source}: 'host' is {d.get('host')!r}, this reader knows version {VERSION}")
    if d.get("kind") in ("nxt-mujoco-sim", "ev3-mujoco-sim"):
        raise HostError(f"{source}: the kind {d['kind']!r} was replaced by 'mujoco' with a `gate_program` (ADR-0040 decision 10): "
                        f"'nxt-web' for the NXT, 'ev3-gate' for the EV3")
    if d.get("kind") == "nxt-kinematic-sim":    # boundaries: allow-removed
        raise HostError(f"{source}: the kind 'nxt-kinematic-sim' was removed with the kinematic engine (ADR-0039): the NXT's kind is 'mujoco'")    # boundaries: allow-removed
    if d.get("kind") not in KINDS:
        raise HostError(f"{source}: 'kind' is {d.get('kind')!r}, known: {list(KINDS)}")
    return KINDS[d["kind"]].parse(d, source)


def _robot(d: dict, bad) -> str:
    robot = d.get("robot")
    if not isinstance(robot, str) or not robot or "/" in robot:
        raise bad(f"'robot' must be a name like duck-a, not {robot!r}")
    return robot


def _connector(c, project: Path, bad, robot: str = "nxt-shooterbot") -> Connector | None:
    if c is None:
        return None
    if isinstance(c, dict) and set(c) & set(GEOMETRY_KEYS):
        named = ", ".join(f"localisation.odometry.{k}" for k in GEOMETRY_KEYS if k in c)
        raise bad(f"'connector' names the wheel geometry: it is the robot's profile's ({named}; RFC-0044 step 4a), not the host's: remove it from the block")
    if not isinstance(c, dict) or not set(c) <= CONNECTOR_KEYS:
        raise bad("'connector' must be {} or {\"program\": outpost-connect, \"profile\": the robot's profile.json}: the wheel geometry is the profile's")
    for k in ("program", "profile"):
        if c.get(k) is not None and (not isinstance(c[k], str) or not c[k]):
            raise bad(f"'connector.{k}' must be a path")
    repo = project.parents[1]          # <repo>/robots/nxt-shooterbot: the checkout's own neighbours are the defaults
    return Connector(_path(c["program"]) if c.get("program") else repo / "libs" / "legoconnect" / ".venv" / "bin" / "outpost-connect",
                     _path(c["profile"]) if c.get("profile") else repo / "robots" / robot / "profile.json")


def parse_mujoco(d: dict, source: Path) -> MujocoHost:
    def bad(why: str) -> HostError:
        return HostError(f"{source}: {why}")

    extra = set(d) - MUJOCO_KEYS
    if extra:
        raise bad(f"unknown keys {sorted(extra)} for kind {d['kind']!r} (known: {sorted(MUJOCO_KEYS)})")
    robot = _robot(d, bad)
    if not isinstance(d.get("state"), str) or not d["state"]:
        raise bad("'state' must be a path")
    program_name = d.get("gate_program")
    if program_name not in GATE_PROGRAMS:
        raise bad(f"'gate_program' must be one of {list(GATE_PROGRAMS)}, not {program_name!r}")
    gate = d.get("gate")
    ghost, _, gport = gate.rpartition(":") if isinstance(gate, str) else ("", "", "")
    if not ghost or "/" in ghost or not gport.isdigit() or not 0 < int(gport) < 65536:
        raise bad(f"'gate' must be like 127.0.0.1:8001, not {gate!r}")
    truth_port = d.get("truth_port", int(gport) - 1)
    if not isinstance(truth_port, int) or isinstance(truth_port, bool) or not 0 < truth_port < 65536 or truth_port == int(gport):
        raise bad(f"'truth_port' must be a port number other than the gate's (default the gate's less one), not {truth_port!r}")
    if not isinstance(d.get("project"), str) or not d["project"]:
        raise bad("'project' must be the path of the robots/nxt-shooterbot checkout")
    if not isinstance(d.get("scene"), str) or not d["scene"]:
        raise bad("'scene' must be the path of the scene.json the gate program's simulator drives in")
    start = d.get("start")
    if not isinstance(start, list) or len(start) != 3 or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in start):
        raise bad(f"'start' must be [x, y, yaw] in metres and radians, not {start!r}")
    if d.get("params") is not None:
        raise bad("'params' is gone: the simulated world's numbers (the ultrasonic's cone, range and mount, the body, the speed) are the robot's profile's "
                  "(sensors, footprint, locomotion), RFC-0044 step 4d")
    only = {"nxt-web": ("page_port", "stepped"), "ev3-gate": ("model", "image", "profile", "stepped")}      # the keys one gate program takes and the other does not
    for k in {k for ks in only.values() for k in ks} - set(only[program_name]):
        if d.get(k) is not None:
            raise bad(f"'{k}' is not a key of gate_program {program_name!r}")
    for k in ("program", "model", "takeover_names", "profile"):
        if d.get(k) is not None and (not isinstance(d[k], str) or not d[k]):
            raise bad(f"'{k}' must be a path or null")
    if d.get("image") not in (None, True, False):
        raise bad(f"'image' must be true or false, not {d['image']!r}")
    if d.get("stepped") not in (None, True, False):
        raise bad(f"'stepped' must be true or false, not {d['stepped']!r}")
    page_port = d.get("page_port")
    if page_port is not None and (not isinstance(page_port, int) or isinstance(page_port, bool) or not 0 < page_port < 65536
                                  or page_port in (truth_port, int(gport))):
        raise bad(f"'page_port' must be a port number other than the gate's and the truth's, or null, not {page_port!r}")
    project = _path(d["project"])
    nxt = program_name == "nxt-web"
    program = _path(d["program"]) if d.get("program") else \
        project / ".venv" / "bin" / "outpost-gate"
    model = None if nxt else _path(d["model"]) if d.get("model") else project.parents[1] / "robots" / "ev3-base" / "robot.xml"
    return MujocoHost(source, d["kind"], robot, _path(d["state"]), program_name, d["gate"], truth_port, project, program, _path(d["scene"]),
                      tuple(float(v) for v in start), model,
                      _path(d["takeover_names"]) if d.get("takeover_names") else None,
                      _connector(d.get("connector"), project, bad, "nxt-shooterbot" if nxt else "ev3-base"), page_port, _path(d["profile"]) if d.get("profile") else None, bool(d.get("image")), bool(d.get("stepped")))


def parse_duck(d: dict, source: Path) -> Host:
    def bad(why: str) -> HostError:
        return HostError(f"{source}: {why}")

    extra = set(d) - KEYS
    if extra:
        raise bad(f"unknown keys {sorted(extra)} (known: {sorted(KEYS)})")
    robot = _robot(d, bad)
    pollen = d.get("pollen")
    if not isinstance(pollen, dict) or set(pollen) != {"microduck", "microduck_rl"} or \
            not all(isinstance(v, str) and v for v in pollen.values()):
        raise bad("'pollen' must name the two checkouts: {\"microduck\": path, \"microduck_rl\": path}")
    for k in ("state", "cargo_bin"):
        if not isinstance(d.get(k), str) or not d[k]:
            raise bad(f"'{k}' must be a path")
    port = d.get("truth_port")
    if port is not None and (not isinstance(port, int) or isinstance(port, bool) or not 0 < port < 65536):
        raise bad(f"'truth_port' must be a port number or null, not {port!r}")
    named = d.get("sockets") or {}
    if not isinstance(named, dict) or set(named) - set(SOCKETS) or not all(isinstance(v, str) and v for v in named.values()):
        raise bad(f"'sockets' may name only {sorted(SOCKETS)}, each a path")
    state = _path(d["state"])
    sockets = {k: _path(named[k]) if k in named else state / pattern.format(robot=robot) for k, pattern in SOCKETS.items()}
    return Host(source, d["kind"], robot, _path(pollen["microduck"]), _path(pollen["microduck_rl"]), state, port,
                _path(d["cargo_bin"]), sockets)
