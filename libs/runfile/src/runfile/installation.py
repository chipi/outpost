"""The installation file (phase 5 step 1, RFC-0023 D9): what one machine of the lab holds that is not a robot's and not a
simulator's. The robot's profile holds only the robot; the host file (libs/simhost) holds only the simulator; this holds where this
machine keeps its runs, its state and its services, and, per robot it runs, where that robot's navigator and profile are.

    {"installation": 1,
     "data": "<data>", "index": "<data>/index/index.sqlite",
     "observatory": "http://127.0.0.1:8070", "state": "~/.local/state/outpost",
     "robots": {"duck": {"navigator": "127.0.0.1:8061", "gate": "~/.cache/duck-sim/duck-a-gate.sock",
                         "profile": "~/.local/state/outpost/profiles/duck",
                         "registration": "<checkout>/robots/duck/registration.json", "variant": "sim"}}}

`data` is the root of the lab's folders (runfile.layout, ADR-0043): runs, scenes, evaluations, models, index and state sit under it at fixed names. `index`, `state` and
`models` name those folders where they are not under it, and a key named wins over the default; `state` (default `<data>/state`) is where the host service keeps
its sockets and the profile store, so a deep `data` may need it named short.

A robot whose software runs beside a connector over its own link (the NXT behind nxt-web) also names `placement` (where this machine
runs it: one of its registration's `placements`) and `connections`, the address of each connector ("nxt-web": its HTTP URL, for its
own page; "nxt-gate": host:port of its gate socket, where Mission Control reaches it, RFC-0033 gap 4; the EV3's gate is "ev3-gate", the same), so Mission Control never
assumes a localhost; the duck's gate is "duck-gate", the path of a Unix socket (and "duck-robot", "duck-depth", "duck-map" the sockets of its navigator, `real` only: the host
service's `real` driver gives them to the referee); a sensor in the robot's profile names the connection it comes from.

`environments` (ADR-0040 amendment 2, ADR-0041 decision 9) is one entry per robot and environment, the host file's successor: where the robot
runs in that environment (`host`, the URL of the host service on that machine, which Mission Control asks to bring it up), and `takeover`, the client
names that may take the control lock from its holder
(RFC-0017 §8 question 1; the host service gives the gate its list at `up`; absent: nobody may). The list is the machine's policy, not the robot's: it is per entry, and the
profile's `control.takeover` stays empty. `referee` ({"rtf_low": number, "truth": false}) sets the referee's `--rtf-low` (the factor under which a run has no verdict) and `--no-truth` (it reads no truth, as on a real robot); `"inputs": true` its `--inputs` (what the navigator is told is kept, for a playback). The gate program is the robot's own
(`robot.json`), not an entry's. `allow_real_runs` (true or false, default false) lets a run that moves the real robot go, in this entry's environment: the
robot file's key of that name, for a robot that has entries and so no robot file (ADR-0040 decision 4); the first-run safety review comes first. A robot that has entries is brought up, and its gate's and navigator's addresses are given, by that host service
(Mission Control reads them there): it needs no `navigator`, `gate` or `connections` of its own under `robots`, and has no Mission Control robot file.
Those keys stay for a robot with no entries (the real duck and bricks, a stack assembled by hand). The robot must be one of `robots` or a registered one; one entry per robot and environment.
An entry names no world and no start (RFC-0048): the world is chosen when the robot is brought up (`up {robot, environment, scene}`), and where the robot
starts is that scene's `starts`; an entry with `scene` or `spawn` is refused.

    "environments": [{"robot": "nxt-shooterbot", "environment": "mujoco", "host": "http://127.0.0.1:8050"}]

`simulators` holds a machine's own settings per simulator, which are no robot's and no entry's: {"pollen": {"microduck": path, "microduck_rl": path,
"cargo_bin": path}} names Pollen's checkouts. This reader checks the shape only (names to objects of paths); the host library's adapter for the
simulator checks the keys it needs when it brings an entry up.

`models` (absent: `<data>/models`) is the folder of learned models, each `<sha256>.onnx` with its record `<sha256>.onnx.json` (RFC-0044 section 4.3;
`outpost-runner model import` fills it): the runner hands it to the navigator as `--models DIR`, because the navigator never reads the installation.

`units`, `readers`, `catalog` and `catalogs` are the Workshop's (ADR-0042 decision 3, RFC-0046 A3; they were its own
installation-style file until 2026-12-21). `units` is the units file (RFC-0043 section 3.3; absent: `<data>/state/workshop/units.json`).
There is no `recordings` folder key: a sensor recording is a run, written under `<data>/runs` (RFC-0042's amendment of 2026-12-22, A6), and a file that still
has the key at the top level is refused with the line to delete. `readers` names each sensor reader the Workshop asks: {NAME: {"host"?: "127.0.0.1", "control": PORT, "ws"?: PORT, "recordings"?: PORT}}, its control
seam, its browser face (Foxglove) and its recordings server. This reader checks the shape only; the Workshop also refuses a host that is not loopback. A reader that a browser on
another machine reaches through a TLS terminator also names `ws_public` (a `wss://` base) and `recordings_public` (an `https://` base), where that browser opens them: the
reader itself stays on loopback (ADR-0042's amendment of 2026-12-23). Neither carries a token: the token is the reader's environment's (`OUTPOST_SENSOR_TOKEN`) and the person's.
`catalog` is the private sensor catalog's folder and `catalogs` a list of other people's (RFC-0046 A3); a relative one is relative to this file's folder.

`gateway` (absent: no model is offered; RFC-0052, RFC-0055) is the Workshop's settings for asking a model about a unit's frame: `base_url` (the LiteLLM proxy's OpenAI-compatible
base), `key_file` (the absolute path of the mode-0600 env-format file holding `LITELLM_API_KEY`; the key itself is never in this file) and `aliases`, {model alias: the coordinate convention
the model answers in (`pixels`, `xy1000` or `yx1000`)}, for example {"robot-er2": "yx1000", "robot-vlm": "xy1000"} (named `aliases`, not `models`, which is the learned models' folder above). `allow_test_frames` (default false)
lets the Workshop hold a frame from a fake or simulated reader and send it as origin `sim`; without it only a real device's frame is held. This reader checks the shape only; the Workshop checks the base and the file.
`free` lists the aliases that cost nothing, and `look_usd_per_day` (default 0.5) is what each robot's live picture may spend in a day, outside its goals, to name what it shows.
Every program that reads this file (the Workshop, Mission Control, the host service) must be built with this version of runfile before a file gains `gateway`: an older one refuses the unknown key and will not start.

`telemetry` (absent: off) names the `environment` and the OTLP/HTTP URL of each signal; `runs.archive_after_days` (default 30) is
`observatory archive`'s age (docs/wip/TELEMETRY-RETENTION-DESIGN.md).

Robots are keyed by their registered name: a `registration` file named here (runfile.registry; the operator's decision a), else
the entry point `outpost.robots` of a package installed beside the reader. Every key but `installation` is
optional; a machine running no robot has `robots: {}`. Read from `--installation` where a command takes one, else
$OUTPOST_INSTALLATION, else ~/.config/outpost/installation.json. A missing or wrong file is an error naming the file and
what is wrong; unknown keys are errors. Standard library only: every part of the lab may read it."""

from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from runfile import sensors

VERSION = 1
ENV = "OUTPOST_INSTALLATION"
DEFAULT = Path("~/.config/outpost/installation.json")
KEYS = {"installation", "data", "index", "observatory", "state", "robots", "environments", "simulators", "telemetry", "runs", "models",
        "units", "readers", "catalog", "catalogs", "gateway", "import_key_file", "trainers", "train_service", "approval_key_file"}
GATEWAY_KEYS = {"base_url", "key_file", "aliases"}
GATEWAY_OPTIONAL = {"allow_test_frames", "stand_in", "free", "look_usd_per_day"}
GATEWAY_COORDS = ("pixels", "xy1000", "yx1000")      # a model's own coordinate convention (RFC-0052 section 6; outpost_modelgate's COORDS)
TRAINER_KEYS = {"name", "kind", "accelerator", "memory_gb"}
TRAINER_OPTIONAL = {"owner", "rate_usd_per_h", "max_runtime", "keep_clear", "ends_before", "setup_min", "teardown_min"}
TRAINER_SSH_KEYS = {"host", "user", "key_file", "known_hosts"}
TRAINER_LOCAL_KEYS = {"run_as", "python", "work"}       # a local entry runs a recipe as another user (RFC-0057 step 5): there is no entry that runs one as the operator
DEFAULT_WORK = "/var/lib/outpost-train"
LOGIN = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]*")
TRAINER_KINDS = ("local", "ssh", "manual")
TRAINER_ACCELERATORS = ("none", "cuda")
TRAINER_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DURATION = re.compile(r"^[1-9][0-9]*[smhd]$")         # one number, one unit: GNU `timeout` refuses 3h30m (RFC-0057 section 2)
CLOCK = r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"
SPAN = re.compile(rf"^({CLOCK})-({CLOCK})$")
CLOCK_RX = re.compile(rf"^{CLOCK}$")
# a string that is a credential, never to be written in the installation file (RFC-0057 section 3: a key file is named by its path)
SECRET_RX = re.compile(r"sk-[A-Za-z0-9_-]{20,}|-----BEGIN [A-Z ]*" r"PRIVATE KEY-----|\bghp_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}|\bhf_[A-Za-z0-9]{20,}"
                       r"|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|\bxox[abpr]-[A-Za-z0-9-]{10,}|\bAIza[0-9A-Za-z_-]{30,}")
ENVIRONMENT_KEYS = {"robot", "environment", "host", "takeover", "referee", "allow_real_runs"}
WORLD_KEYS = ("scene", "spawn")        # an entry's world and start before RFC-0048: refused, with where they went
REFEREE_KEYS = {"rtf_low", "truth", "inputs"}
TELEMETRY_KEYS = {"environment", "traces", "metrics", "logs", "metrics_interval_s"}
SIGNALS = ("traces", "metrics", "logs")
RUNS_KEYS = {"archive_after_days"}
ARCHIVE_AFTER_DAYS = 30
METRICS_INTERVAL_S = 15
RECORDINGS_GONE = ("the key `recordings` is gone (RFC-0042's amendment of 2026-12-22). Sensor recordings are now runs, written under the data folder's `runs`. "
                   "Delete the line `\"recordings\": ...` at the top level of this file. Mission Control, the Observatory and the Workshop all read this file and "
                   "each refuses to start until it is deleted. Do not delete `recordings` inside a reader's entry under `readers`: that is a port, and stays. "
                   "Recordings made before are left where they are.")
READER_KEYS = {"host", "control", "ws", "recordings", "ws_public", "recordings_public"}
READER_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
ROBOT_KEYS = {"navigator", "gate", "profile", "registration", "variant", "placement", "connections"}
SOCKET_CONNECTIONS = {"nxt-gate", "ev3-gate"}     # connections whose address is host:port (a JSON-RPC socket), not an http(s) URL
# connections whose address is the path of a Unix socket: the duck's gate and, for a robot a host service reaches on `real`, the sockets its navigator is given (robot, depth, map):
# the duck's are the link's forwards (`outpost-runner link`), the LEGO robots' an operator-run `outpost-connect` in front of the brick's gate
PATH_CONNECTIONS = {"duck-gate", "duck-robot", "duck-depth", "duck-map", "nxt-robot", "nxt-depth", "ev3-robot", "ev3-depth"}


class InstallationError(ValueError):
    """The installation file is missing or does not describe an installation."""


class NotNamed(LookupError):
    """A folder or file this machine must name (by a variable or in the installation file) and names nowhere; the message says where
    to name it. A library raises it; a command turns it into its exit message."""


def _path(v) -> Path:
    return Path(os.path.expanduser(str(v)))


@dataclass(frozen=True)
class Robot:
    name: str
    navigator: str | None = None          # host:port of the robot's navigator API (Mission Control's address for it)
    gate: Path | None = None              # the socket of the robot's gate (RFC-0017): Mission Control's way to the robot
    profile: Path | None = None           # the profile version this machine runs; None: the robot's own (repository) profile
    registration: Path | None = None      # the robot's registration file (runfile.registry); None: its package's entry point
    variant: str | None = None            # the profile variant this machine runs it in (sim, real); None: sim with a truth, else real
    placement: str | None = None          # where this machine runs the robot's software (one of its registration's placements)
    connections: dict = field(default_factory=dict)   # connection name -> address of the robot's connector here (nxt-web: a URL; nxt-gate and ev3-gate: host:port; PATH_CONNECTIONS: a socket's path)


@dataclass(frozen=True)
class Environment:
    """One robot in one environment on one machine: a simulator the robot's registration supports (mujoco, pollen), or `real`."""
    robot: str
    environment: str
    host: str                             # the URL of the host service that brings it up (outpost-host serve)
    takeover: tuple = ()                  # client names that may take the control lock from its holder in this environment; (): nobody
    referee: dict = field(default_factory=dict)       # the referee's settings here: rtf_low (the factor under which a run has no verdict), truth (false: it reads none), inputs (true: what the navigator is told is kept, RFC-0067)
    allow_real_runs: bool = False         # a run that moves the real robot in this environment (`real`) is allowed: the machine's key, written after the safety review


@dataclass(frozen=True)
class Trainer:
    """One place that can train (RFC-0057 section 3): `local` (this machine), `ssh` (a machine you can log in to, rented or your own) or `manual` (anywhere you carry a bundle)."""
    name: str
    kind: str
    accelerator: str                      # none | cuda: the owner's word, which the lab cannot prove
    memory_gb: float                      # what a job may use (on a machine whose GPU shares its memory with the CPU: the container's cap, not the pool)
    owner: str | None = None              # informational text for the Inventory and a result's provenance; no rule depends on it
    rate_usd_per_h: float | None = None   # an estimate's rate, never a bill
    max_runtime: str | None = None        # the longest run it gives, one number and one unit (12h)
    host: str | None = None               # ssh only
    user: str | None = None
    key_file: Path | None = None          # the private key's file, an absolute path; never the key
    known_hosts: Path | None = None       # the pinned host key's file, an absolute path
    keep_clear: tuple = ()                # UTC spans ("23:45-03:00", which may cross midnight) in which no job may start
    ends_before: str | None = None        # UTC time of day ("23:20") by which a job started that day must have ended
    setup_min: int = 0                    # minutes before the run and after it that the window must also hold
    teardown_min: int = 0
    run_as: str | None = None             # local only: the user the recipe and its checkout run as, through `sudo -n -u`; a user that exists for nothing else
    python: Path | None = None            # local only: a python that user can run (an absolute path); the adapter makes no venv and installs nothing
    work: Path | None = None              # local only: the folder holding each job's working folder (default /var/lib/outpost-train), writable by the operator and by `run_as`


@dataclass(frozen=True)
class Reader:
    """A sensor reader the Workshop asks (libs/sensor/CONTRACT.md): its ports on `host`."""
    name: str
    control: int                          # its control seam (JSON-RPC over TCP), which the Workshop asks and controls
    host: str = "127.0.0.1"
    ws: int | None = None                 # its browser face (Foxglove WebSocket), which the page opens itself
    recordings: int | None = None         # its recordings server, which the page opens itself
    ws_public: str | None = None          # the `wss://` base a browser on another machine opens the browser face at: a TLS terminator (Caddy) in front of `ws` (ADR-0042's amendment of 2026-12-23)
    recordings_public: str | None = None  # the `https://` base of the recordings server, the same way


@dataclass(frozen=True)
class ModelGateway:
    base_url: str                         # the LiteLLM proxy's OpenAI-compatible base, https (or http on a lab network; the gateway checks which)
    key_file: Path                        # the file holding LITELLM_API_KEY, mode 0600 (outpost_modelgate.keyfile); never the key
    aliases: dict                         # model alias -> the coordinate convention that model answers in
    allow_test_frames: bool = False       # a fake or simulated reader's frame may be held and sent as origin `sim` (a demo or a test); never as `real`
    stand_in: bool = False                # what answers at base_url is a test's fake, no model: the perception process's recording and the run's check say `stand-in`, never `live`
    free: tuple = ()                      # the aliases that cost nothing: a reply of theirs that names no price counts as 0 (LiteLLM leaves its cost header out at a price of 0); any other's counts at an assumed price
    look_usd_per_day: float = 0.5         # what a robot's live picture may spend in a day to name what it shows, in dollars, outside its goals (a goal has its own budget); 0: only a model that is free


@dataclass(frozen=True)
class Telemetry:
    environment: str                      # deployment.environment.name: dev, prod, check
    traces: str | None = None             # each signal's OTLP/HTTP (protobuf) URL, used as given; None: that signal is off
    metrics: str | None = None
    logs: str | None = None
    metrics_interval_s: int = METRICS_INTERVAL_S


@dataclass(frozen=True)
class Installation:
    source: Path
    data: Path | None = None
    index: Path | None = None
    observatory: str | None = None
    state: Path | None = None
    robots: dict = field(default_factory=dict)          # name -> Robot
    environments: tuple = ()                            # Environment, one per robot and environment
    simulators: dict = field(default_factory=dict)      # simulator name -> {setting: Path}: this machine's own settings of each simulator
    telemetry: Telemetry | None = None                  # None: telemetry is off
    archive_after_days: int = ARCHIVE_AFTER_DAYS        # `observatory archive`: runs younger than this stay
    models: Path | None = None                          # the folder of learned models, `<sha256>.onnx` and its record `<sha256>.onnx.json` (RFC-0044 section 4.3); None: none
    units: Path | None = None                           # the Workshop's units file; None: runfile.layout's default
    readers: dict = field(default_factory=dict)         # name -> Reader
    catalog: Path | None = None                         # the private sensor catalog's folder; None: the Workshop's default
    catalogs: tuple = ()                                # other people's catalogs' folders
    gateway: ModelGateway | None = None                 # the Workshop's model settings (RFC-0055); None: the Workshop offers no model
    import_key_file: Path | None = None                 # the file holding the key that lets a result be imported (RFC-0057); None: no result can be imported
    trainers: tuple = ()                                # Trainer, one per place that can train (RFC-0057 section 3)
    train_service: str | None = None                    # the trainer service's URL, http://127.0.0.1:<port> (RFC-0057 step 5)
    approval_key_file: Path | None = None               # the file holding the key that signs a training approval (RFC-0057 step 5): Mission Control mints with it, the trainer service verifies; None: no approval can be minted or accepted

    def robot(self, name: str) -> Robot | None:
        return self.robots.get(name)

    def trainer(self, name: str) -> Trainer | None:
        return next((t for t in self.trainers if t.name == name), None)

    def environment(self, robot: str, environment: str) -> Environment | None:
        return next((e for e in self.environments if (e.robot, e.environment) == (robot, environment)), None)


def where(path: str | Path | None = None) -> Path:
    """The installation file this process reads: the one given, else $OUTPOST_INSTALLATION, else the default."""
    if path:
        return _path(path)
    return _path(os.environ.get(ENV) or DEFAULT)


def parse(d, source: Path) -> Installation:
    def bad(why: str) -> InstallationError:
        return InstallationError(f"{source}: {why}")

    if not isinstance(d, dict):
        raise bad("not a JSON object")
    if "recordings" in d:       # before the unknown-keys error: it was a key, and the message says what to delete (RFC-0042's amendment of 2026-12-22, A6)
        raise bad(RECORDINGS_GONE)
    extra = set(d) - KEYS
    if extra:
        raise bad(f"unknown keys {sorted(extra)} (known: {sorted(KEYS)})")
    if d.get("installation") != VERSION:
        raise bad(f"'installation' is {d.get('installation')!r}, this reader knows version {VERSION}")
    for k in ("data", "index", "state", "observatory"):
        if k in d and not (isinstance(d[k], str) and d[k]):
            raise bad(f"'{k}' must be a non-empty string")
    if "observatory" in d and not d["observatory"].startswith(("http://", "https://")):
        raise bad(f"'observatory' must be an http(s) URL, not {d['observatory']!r}")
    robots_raw = d.get("robots", {})
    if not isinstance(robots_raw, dict):
        raise bad("'robots' must be an object of robot name: settings")
    robots = {}
    for name, r in robots_raw.items():
        if not (isinstance(name, str) and name and "/" not in name):
            raise bad(f"robot name {name!r} must be a registered robot's name, like duck")
        if name == sensors.STAND:
            raise bad(f"robots.{name}: {name!r} is not a robot's name: it is the first part of a Workshop recording's key (RFC-0042's amendment, A1)")
        if not isinstance(r, dict):
            raise bad(f"robots.{name} must be an object")
        extra = set(r) - ROBOT_KEYS
        if extra:
            raise bad(f"robots.{name}: unknown keys {sorted(extra)} (known: {sorted(ROBOT_KEYS)})")
        nav = r.get("navigator")
        if nav is not None and not (isinstance(nav, str) and nav.rpartition(":")[2].isdigit()):
            raise bad(f"robots.{name}.navigator must be host:port, not {nav!r}")
        gate = r.get("gate")
        if gate is not None and not (isinstance(gate, str) and gate):
            raise bad(f"robots.{name}.gate must be the path of the gate's socket")
        prof = r.get("profile")
        if prof is not None and not (isinstance(prof, str) and prof):
            raise bad(f"robots.{name}.profile must be a path")
        reg = r.get("registration")
        if reg is not None and not (isinstance(reg, str) and reg):
            raise bad(f"robots.{name}.registration must be the path of the robot's registration file")
        variant = r.get("variant")
        if variant is not None and not (isinstance(variant, str) and variant):
            raise bad(f"robots.{name}.variant must be the name of a profile variant, like sim or real")
        placement = r.get("placement")
        if placement is not None and not (isinstance(placement, str) and placement):
            raise bad(f"robots.{name}.placement must be a name, like workstation")
        conns = r.get("connections", {})
        if not isinstance(conns, dict):
            raise bad(f"robots.{name}.connections must be an object of connection name: URL")
        for cname, url in conns.items():
            if cname in SOCKET_CONNECTIONS:
                host, _, port = url.rpartition(":") if isinstance(url, str) else ("", "", "")
                if not (host and "/" not in host and port.isdigit()):
                    raise bad(f"robots.{name}.connections.{cname} must be host:port, not {url!r}")
            elif cname in PATH_CONNECTIONS:
                if not (isinstance(url, str) and url.startswith(("/", "~"))):
                    raise bad(f"robots.{name}.connections.{cname} must be the absolute path of a Unix socket, not {url!r}")
            elif not (isinstance(url, str) and url.startswith(("http://", "https://"))):
                raise bad(f"robots.{name}.connections.{cname} must be an http(s) URL, not {url!r}")
        robots[name] = Robot(name, nav, _path(gate) if gate else None, _path(prof) if prof else None,
                             _path(reg) if reg else None, variant, placement, dict(conns))
    environments = _environments(d["environments"], set(robots), bad) if "environments" in d else ()
    simulators = _simulators(d["simulators"], bad) if "simulators" in d else {}
    telemetry = _telemetry(d["telemetry"], bad) if "telemetry" in d else None
    after = ARCHIVE_AFTER_DAYS
    if "runs" in d:
        runs = d["runs"]
        if not isinstance(runs, dict):
            raise bad("'runs' must be an object")
        extra = set(runs) - RUNS_KEYS
        if extra:
            raise bad(f"runs: unknown keys {sorted(extra)} (known: {sorted(RUNS_KEYS)})")
        after = runs.get("archive_after_days", after)
        if not (isinstance(after, int) and not isinstance(after, bool) and after >= 1):
            raise bad(f"runs.archive_after_days must be an integer of 1 or more, not {after!r}")
    models = d.get("models")
    if "models" in d:
        if not (isinstance(models, str) and models):
            raise bad("'models' must be the path of the folder holding the learned models")
        if _path(models).exists() and not _path(models).is_dir():
            raise bad(f"'models' {models!r} is a file, not a folder")
    if "units" in d and not (isinstance(d["units"], str) and d["units"]):
        raise bad("'units' must be a non-empty string, a path")
    readers = _readers(d["readers"], bad) if "readers" in d else {}

    def folder(v, key):
        if not (isinstance(v, str) and v):
            raise bad(f"'{key}' must be a folder's path, not {v!r}")
        p = _path(v)
        return p if p.is_absolute() else Path(os.path.abspath(source)).parent / p

    catalog = folder(d["catalog"], "catalog") if "catalog" in d else None
    others = d.get("catalogs", [])
    if not isinstance(others, list):
        raise bad(f"'catalogs' must be a list of folders' paths, not {others!r}")
    gateway = _gateway(d["gateway"], bad) if "gateway" in d else None
    if "import_key_file" in d and not (isinstance(d["import_key_file"], str) and d["import_key_file"] and _path(d["import_key_file"]).is_absolute()):
        raise bad("import_key_file must be an absolute path of the file holding the import key (~ is allowed); the key itself never goes in this file")
    if "approval_key_file" in d and not (isinstance(d["approval_key_file"], str) and d["approval_key_file"] and _path(d["approval_key_file"]).is_absolute()):
        raise bad("approval_key_file must be an absolute path of the file holding the approval key (~ is allowed); the key itself never goes in this file")
    if "approval_key_file" in d and "import_key_file" in d and os.path.normpath(_path(d["approval_key_file"])) == os.path.normpath(_path(d["import_key_file"])):
        raise bad("approval_key_file and import_key_file name the same file: the key that lets a job be approved must not also let a result be imported (RFC-0057 step 5)")
    trainers = _trainers(d["trainers"], bad) if "trainers" in d else ()
    service = _train_service(d["train_service"], bad) if "train_service" in d else None
    return Installation(source, _path(d["data"]) if "data" in d else None, _path(d["index"]) if "index" in d else None,
                        d.get("observatory"), _path(d["state"]) if "state" in d else None, robots, environments, simulators, telemetry, after,
                        _path(models) if models else None, _path(d["units"]) if "units" in d else None,
                        readers, catalog,
                        tuple(folder(v, f"catalogs[{i}]") for i, v in enumerate(others)), gateway,
                        _path(d["import_key_file"]) if "import_key_file" in d else None,
                        trainers, service, _path(d["approval_key_file"]) if "approval_key_file" in d else None)


def _number(v, positive: bool) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and (v > 0 if positive else v >= 0)


def _minutes(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def _trainers(raw, bad) -> tuple:
    if not isinstance(raw, list):
        raise bad("'trainers' must be a list of {name, kind, accelerator, memory_gb, ...}")
    out, seen, used_run_as = [], set(), set()
    for i, e in enumerate(raw):
        where = f"trainers[{i}]"
        if not isinstance(e, dict):
            raise bad(f"{where} must be an object")
        extra = set(e) - TRAINER_KEYS - TRAINER_OPTIONAL - TRAINER_SSH_KEYS - TRAINER_LOCAL_KEYS
        if extra:
            raise bad(f"{where}: unknown keys {sorted(extra)} (known: {sorted(TRAINER_KEYS | TRAINER_OPTIONAL | TRAINER_SSH_KEYS | TRAINER_LOCAL_KEYS)})")
        for k, v in e.items():
            for s in (v if isinstance(v, list) else [v]):
                if isinstance(s, str) and SECRET_RX.search(s):
                    raise bad(f"{where}.{k} looks like a secret: a credential is a key file named by its absolute path, never written in this file")
        name = e.get("name")
        if not (isinstance(name, str) and TRAINER_NAME.match(name)):
            raise bad(f"{where}.name is required: lower-case letters, digits and hyphens, starting with a letter or digit, not {name!r}")
        where = f"trainers[{i}] ({name})"
        if name in seen:
            raise bad(f"{where}: a second entry for trainer {name!r}: one entry per name")
        seen.add(name)
        kind = e.get("kind")
        if kind not in TRAINER_KINDS:
            raise bad(f"{where}.kind must be one of {list(TRAINER_KINDS)}, not {kind!r}")
        if e.get("accelerator") not in TRAINER_ACCELERATORS:
            raise bad(f"{where}.accelerator must be one of {list(TRAINER_ACCELERATORS)}, not {e.get('accelerator')!r}")
        if not _number(e.get("memory_gb"), True):
            raise bad(f"{where}.memory_gb must be a positive number, not {e.get('memory_gb')!r}")
        if "owner" in e and not (isinstance(e["owner"], str) and e["owner"].strip()):
            raise bad(f"{where}.owner must be text, or left out")
        if "rate_usd_per_h" in e and not _number(e["rate_usd_per_h"], False):
            raise bad(f"{where}.rate_usd_per_h must be a number of 0 or more, not {e['rate_usd_per_h']!r}")
        if "max_runtime" in e and not (isinstance(e["max_runtime"], str) and DURATION.match(e["max_runtime"])):
            raise bad(f"{where}.max_runtime must be one number and one unit (s, m, h or d), like 12h; not {e['max_runtime']!r}")
        for k in ("setup_min", "teardown_min"):
            if k in e and not _minutes(e[k]):
                raise bad(f"{where}.{k} must be a whole number of minutes, 0 or more, not {e[k]!r}")
        if "ends_before" in e and not (isinstance(e["ends_before"], str) and CLOCK_RX.match(e["ends_before"])):
            raise bad(f"{where}.ends_before must be a UTC time of day, HH:MM (no zone), not {e['ends_before']!r}")
        spans = e.get("keep_clear", [])
        if not (isinstance(spans, list) and all(isinstance(x, str) and SPAN.match(x) and SPAN.match(x).group(1) != SPAN.match(x).group(2) for x in spans)):
            raise bad(f"{where}.keep_clear must be a list of UTC spans, HH:MM-HH:MM (a span may cross midnight), not {spans!r}")
        ssh = {k: e[k] for k in TRAINER_SSH_KEYS if k in e}
        if kind != "ssh" and ssh:
            raise bad(f"{where}: {', '.join(sorted(ssh))} belongs to an ssh entry, and this one is {kind}")
        local = {k: e[k] for k in TRAINER_LOCAL_KEYS if k in e}
        if kind != "local" and local:
            raise bad(f"{where}: {', '.join(sorted(local))} belongs to a local entry, and this one is {kind}")
        run_as = python = work = None
        if kind == "local":
            run_as = e.get("run_as")
            if not (isinstance(run_as, str) and LOGIN.fullmatch(run_as) and run_as != "root"):
                raise bad(f"{where}: a local entry needs run_as, the login name of the user its recipes run as (a user made for this, never root and never you), not {run_as!r}: "
                          "there is no entry that runs a recipe as the operator")
            if run_as in used_run_as:
                raise bad(f"{where}: run_as {run_as!r} is another entry's: one user, one entry (two jobs of one user could kill each other's processes)")
            used_run_as.add(run_as)
            if not (isinstance(e.get("python"), str) and e["python"] and _path(e["python"]).is_absolute()):
                raise bad(f"{where}.python must be an absolute path of a python that {run_as} can run, not {e.get('python')!r}")
            python = _path(e["python"])
            wk = e.get("work", DEFAULT_WORK)
            if not (isinstance(wk, str) and wk and _path(wk).is_absolute()):
                raise bad(f"{where}.work must be an absolute path of the folder that holds the jobs' working folders, not {wk!r}")
            work = _path(wk)
        host = user = key_file = known_hosts = None
        if kind == "ssh":
            missing = sorted(TRAINER_SSH_KEYS - set(e))
            if missing:
                raise bad(f"{where}: an ssh entry needs {', '.join(missing)}")
            host, user = e["host"], e["user"]
            if not (isinstance(host, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:_-]*", host)):
                raise bad(f"{where}.host must be a host name or address (no user, no leading hyphen), not {host!r}")
            if not (isinstance(user, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", user)):
                raise bad(f"{where}.user must be a login name, not {user!r}")
            for k in ("key_file", "known_hosts"):
                if not (isinstance(e[k], str) and e[k] and _path(e[k]).is_absolute()):
                    raise bad(f"{where}.{k} must be an absolute path (~ is allowed); the key itself never goes in this file")
            key_file, known_hosts = _path(e["key_file"]), _path(e["known_hosts"])
        out.append(Trainer(name, kind, e["accelerator"], e["memory_gb"], e.get("owner"), e.get("rate_usd_per_h"), e.get("max_runtime"), host, user, key_file, known_hosts,
                           tuple(spans), e.get("ends_before"), e.get("setup_min", 0), e.get("teardown_min", 0), run_as, python, work))
    return tuple(out)


def _train_service(v, bad) -> str:
    try:
        u = urlsplit(v) if isinstance(v, str) else None
        port = u.port if u else None
    except ValueError:
        u = port = None
    if not (u and u.scheme in ("http", "https") and u.hostname and port and u.username is None and u.password is None and not u.query and not u.fragment
            and u.path in ("", "/")):
        raise bad(f"'train_service' must be the trainer service's URL with a port, like http://127.0.0.1:8090 (no user information, path, query or fragment), not {v!r}")
    return v.rstrip("/")


def _gateway(raw, bad) -> ModelGateway:
    if not isinstance(raw, dict):
        raise bad("'gateway' must be an object with base_url, key_file and aliases")
    extra = set(raw) - GATEWAY_KEYS - GATEWAY_OPTIONAL
    if extra:
        raise bad(f"gateway: unknown keys {sorted(extra)} (known: {sorted(GATEWAY_KEYS | GATEWAY_OPTIONAL)})")
    missing = sorted(GATEWAY_KEYS - set(raw))
    if missing:
        raise bad(f"gateway lacks {', '.join(missing)}")
    if not (isinstance(raw["base_url"], str) and raw["base_url"].startswith(("http://", "https://"))):
        raise bad(f"gateway.base_url must be an http(s) URL, not {raw['base_url']!r}")
    if not (isinstance(raw["key_file"], str) and raw["key_file"] and _path(raw["key_file"]).is_absolute()):
        raise bad("gateway.key_file must be the absolute path of the file holding the key (~ is allowed); the key itself never goes in this file")
    aliases = raw["aliases"]
    if not (isinstance(aliases, dict) and aliases and all(isinstance(a, str) and a and c in GATEWAY_COORDS for a, c in aliases.items())):
        raise bad(f"gateway.aliases must be {{model alias: coordinate convention}} with a convention from {list(GATEWAY_COORDS)}")
    if not isinstance(raw.get("allow_test_frames", False), bool):
        raise bad("gateway.allow_test_frames must be true or false")
    if not isinstance(raw.get("stand_in", False), bool):
        raise bad("gateway.stand_in must be true or false")
    free = raw.get("free", [])
    if not (isinstance(free, list) and all(isinstance(a, str) and a in aliases for a in free)):
        raise bad("gateway.free must be a list of names from gateway.aliases: the models that cost nothing")
    look = raw.get("look_usd_per_day", 0.5)
    if isinstance(look, bool) or not isinstance(look, (int, float)) or not 0 <= look < float("inf"):
        raise bad("gateway.look_usd_per_day must be a number of dollars, 0 or more")
    return ModelGateway(raw["base_url"], _path(raw["key_file"]), dict(aliases), raw.get("allow_test_frames", False), raw.get("stand_in", False), tuple(free), float(look))


def _port(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 65535


def _public_base(v, scheme: str) -> bool:
    """A public base: `scheme://host[:port][/path]`, no user information, query or fragment (a token is never written in the file)."""
    if not (isinstance(v, str) and v.startswith(scheme + "://")):
        return False
    try:
        u = urlsplit(v)
        return bool(u.hostname) and u.scheme == scheme and u.username is None and u.password is None and not u.query and not u.fragment and "#" not in v and "?" not in v
    except ValueError:
        return False


def _readers(raw, bad) -> dict:
    if not isinstance(raw, dict):
        raise bad("'readers' must be an object of reader name: {host?, control, ws?, recordings?}")
    out = {}
    for name, r in raw.items():
        where = f"readers.{name}"
        if not READER_NAME.match(name):
            raise bad(f"{where}: a reader's name is lower-case letters, digits and hyphens")
        if not isinstance(r, dict) or "control" not in r:
            raise bad(f"{where} must be an object with `control` and optionally `host`, `ws` and `recordings`, not {r!r}")
        extra = set(r) - READER_KEYS
        if extra:
            raise bad(f"{where}: unknown keys {sorted(extra)} (known: {sorted(READER_KEYS)})")
        for k in ("control", "ws", "recordings"):
            if k in r and not _port(r[k]):
                raise bad(f"{where}.{k} is a port from 1 to 65535, not {r[k]!r}")
        host = r.get("host", "127.0.0.1")
        if not (isinstance(host, str) and host):
            raise bad(f"{where}.host must be a non-empty string, not {host!r}")
        for k, scheme in (("ws_public", "wss"), ("recordings_public", "https")):
            if k in r and not _public_base(r[k], scheme):
                raise bad(f"{where}.{k} must be {'a wss://' if scheme == 'wss' else 'an https://'} URL with a host and no user information, query or fragment, "
                          f"like {scheme}://reader.example.net/, not {r[k]!r}")
        out[name] = Reader(name, r["control"], host, r.get("ws"), r.get("recordings"), r.get("ws_public"), r.get("recordings_public"))
    return out


def _simulators(raw, bad) -> dict:
    if not isinstance(raw, dict):
        raise bad("'simulators' must be an object of simulator name: settings")
    out = {}
    for name, cfg in raw.items():
        if not (isinstance(cfg, dict) and all(isinstance(k, str) and isinstance(v, str) and v for k, v in cfg.items())):
            raise bad(f"simulators.{name} must be an object of setting: path")
        out[name] = {k: _path(v) for k, v in cfg.items()}
    return out


def _environments(raw, named: set, bad) -> tuple:
    if not isinstance(raw, list):
        raise bad("'environments' must be a list of {robot, environment, host}")
    from runfile import registry
    known = named | set(registry.names(None))        # the robots this file names, and the ones registered by entry point
    out, seen = [], set()
    for i, e in enumerate(raw):
        where = f"environments[{i}]"
        if not isinstance(e, dict):
            raise bad(f"{where} must be an object")
        old = [k for k in WORLD_KEYS if k in e]
        if old:
            raise bad(f"{where}: {' and '.join(repr(k) for k in old)} no longer belong to an entry (RFC-0048): the world is chosen when the robot is brought up "
                      f"(Mission Control's card, `outpost-host up --scene <id>`), and where it starts is the scene's `starts`; remove them from the entry")
        extra = set(e) - ENVIRONMENT_KEYS
        if extra:
            raise bad(f"{where}: unknown keys {sorted(extra)} (known: {sorted(ENVIRONMENT_KEYS)})")
        for k in ("robot", "environment", "host"):
            if not (isinstance(e.get(k), str) and e[k]):
                raise bad(f"{where}.{k} is required, a non-empty string")
        robot, env = e["robot"], e["environment"]
        if robot not in known:
            raise bad(f"{where}.robot {robot!r} is neither in 'robots' nor registered (known: {sorted(known) or 'none'})")
        if not re.fullmatch(r"[a-z0-9_-]+", env):
            raise bad(f"{where}.environment must be a simulator's name or real, like mujoco; not {env!r}")
        if not re.match(r"https?://[^/\s]+$", e["host"].rstrip("/")):
            raise bad(f"{where}.host must be the host service's http(s) URL, like http://127.0.0.1:8050, not {e['host']!r}")
        if (robot, env) in seen:
            raise bad(f"{where}: a second entry for robot {robot!r} in environment {env!r}: one entry per robot and environment")
        seen.add((robot, env))
        takeover = e.get("takeover", [])
        if not (isinstance(takeover, list) and all(isinstance(n, str) and n.strip() for n in takeover)):
            raise bad(f"{where}.takeover must be a list of client names, not {takeover!r}")
        referee = e.get("referee", {})
        if not isinstance(referee, dict) or set(referee) - REFEREE_KEYS:
            raise bad(f"{where}.referee must be an object with keys from {sorted(REFEREE_KEYS)}, not {referee!r}")
        rtf = referee.get("rtf_low")
        if rtf is not None and not (isinstance(rtf, (int, float)) and not isinstance(rtf, bool) and math.isfinite(rtf) and rtf > 0):
            raise bad(f"{where}.referee.rtf_low must be a positive number, not {rtf!r}")
        if "truth" in referee and not isinstance(referee["truth"], bool):
            raise bad(f"{where}.referee.truth must be true or false, not {referee['truth']!r}")
        if "inputs" in referee and not isinstance(referee["inputs"], bool):
            raise bad(f"{where}.referee.inputs must be true or false (true: what the navigator is told is kept, for a playback), not {referee['inputs']!r}")
        allow = e.get("allow_real_runs", False)
        if not isinstance(allow, bool):
            raise bad(f"{where}.allow_real_runs must be true or false, not {allow!r}")
        out.append(Environment(robot, env, e["host"].rstrip("/"), tuple(n.strip() for n in takeover), dict(referee), allow))
    return tuple(out)


def _telemetry(t, bad) -> Telemetry:
    if not isinstance(t, dict):
        raise bad("'telemetry' must be an object")
    extra = set(t) - TELEMETRY_KEYS
    if extra:
        raise bad(f"telemetry: unknown keys {sorted(extra)} (known: {sorted(TELEMETRY_KEYS)})")
    if "environment" not in t:
        raise bad("telemetry: needs 'environment' (like dev) and at least one of 'traces', 'metrics', 'logs'; leave the block out to keep telemetry off")
    env = t["environment"]
    if not (isinstance(env, str) and re.fullmatch(r"[a-z0-9_-]+", env)):
        raise bad(f"telemetry.environment must match ^[a-z0-9_-]+$, not {env!r}")
    for k in SIGNALS:
        if k in t and not (isinstance(t[k], str) and re.match(r"https?://[^/\s]+", t[k])):
            raise bad(f"telemetry.{k} must be an http(s) URL, not {t[k]!r}")
    if not any(k in t for k in SIGNALS):
        raise bad("telemetry: needs at least one of 'traces', 'metrics', 'logs'")
    n = t.get("metrics_interval_s", METRICS_INTERVAL_S)
    if not (isinstance(n, int) and not isinstance(n, bool) and 5 <= n <= 300):
        raise bad(f"telemetry.metrics_interval_s must be an integer from 5 to 300, not {n!r}")
    return Telemetry(env, t.get("traces"), t.get("metrics"), t.get("logs"), n)


def load(path: str | Path | None = None, required: bool = True) -> Installation | None:
    """The installation this process runs in (see `where`). A missing file raises InstallationError, or, with required=False,
    returns None (a machine not set up yet keeps today's defaults)."""
    p = where(path)
    try:
        text = p.read_text()
    except FileNotFoundError:
        if not required:
            return None
        raise InstallationError(f"{p}: no installation file. Write one for this machine (docs/wip/PHASE5-STEP1-DESIGN.md), "
                                f"or point ${ENV} at one") from None
    try:
        d = json.loads(text)
    except json.JSONDecodeError as e:
        raise InstallationError(f"{p}: not JSON ({e})") from None
    return parse(d, p)
