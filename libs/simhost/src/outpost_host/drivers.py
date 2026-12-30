"""The service's drivers (outpost_host.service): per environment, how one robot is brought up, placed and taken down through the host kinds, and
the referee started beside it. Programs, never imports: the simulators, the gate programs, `outpost-connect`, `outpost-gate` and `outpost-runner referee` are
started from the repository's venvs; this module imports `runfile` (the installation, the registry, the scene) and nothing of the runner.

Where each thing that the old host file held comes from (docs/wip/CORE-PATH-PLAN.md, C3):
  - the entry's folder (pid files, logs, sockets): `<installation.state>/host/<robot>-<environment>/`;
  - ports: free ones, picked at `up` (the gate's, the truth's, nxt-web's page, the duck's body server, the referee's);
  - project paths: the repository this package sits in;
  - the gate program: `backend` in the robot's `robot.json` (beside its registration);
  - the LEGO connector's speeds and wheel geometry: its profile's (`registry.profile_file`, or a stored version), nothing of the host's;
  - Pollen's checkouts: the installation's `simulators.pollen`.
No host file is written: the host's own description goes to the callers in /environments (`host_json`), and the referee reads it from there."""

from __future__ import annotations

import dataclasses
import json
import math
import os
import secrets
import socket
import subprocess
import time
from pathlib import Path

from outpost_host import host as H
from outpost_host import kinds as K
from outpost_host import lock, memlog, mujoco
from outpost_host.service import REFEREE_PROGRAM, TOKEN_ENV, Job, Refused, Running, scene_start
from outpost_host.simulator import STAND_TRIES, command_of, own, terminate

REPO = Path(__file__).resolve().parents[4]
DUCK_SIM_ROBOT = "duck-a"       # duck-sim's own name for its one simulated duck: the prefix of its sockets
HOST_SOURCE = "host"          # the `source` outpost_host.parse takes: only the base of relative paths; nothing is written there


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _repo_path(*parts: str) -> Path:
    p = REPO.joinpath(*parts)
    if not p.exists():
        raise RuntimeError(f"{p} does not exist: the repository is taken to be {REPO} (a non-editable install of outpost_host cannot find it), "
                           f"and the program is built by `make sync-libs sync-gate`")
    return p


def start_daemon(argv: list, state: Path, name: str, env: dict | None = None, program: str | None = None, replace_env: bool = False) -> subprocess.Popen:
    """A program in its own session, logging to `<state>/<name>.log`, its pid in `<state>/<name>.pid`; the lock claim is not passed on. With `replace_env` the program starts with `env` and
    nothing else (RFC-0053 3.3: the perception process, which holds a model's key and may not inherit the service's installation path, its tokens or another segment's key file); the face
    and the reader keep the merge, which passes the service's whole environment."""
    stop_daemon(state, name, program=program)
    state.mkdir(parents=True, exist_ok=True)
    proc = own(subprocess.Popen(argv, stdout=open(memlog.at(state / f"{name}.log"), "w"), stderr=subprocess.STDOUT, start_new_session=True,
                                env=dict(env or {}) if replace_env else {**lock.child_env(), **(env or {})}))
    (state / f"{name}.pid").write_text(str(proc.pid))
    return proc


def stop_daemon(state: Path, name: str, wait_s: float = 20.0, program: str | None = None) -> None:
    """The program `start_daemon` started, SIGTERM, a wait of `wait_s`, then SIGKILL; only if its command line still names `name` (a pid can be
    reused). The pid file stays while the process is still there."""
    terminate(state / f"{name}.pid", program or name, wait_s)


RECORD = "host.json"      # in the entry's folder: the simulator host's own description and the truth token, with mode 0600; a service that starts later reads it (service.adopt)


def write_record(job: Job, host) -> None:
    """The host's description, kept beside its pid files from before its programs start: a service that died in the middle of an `up` leaves a record that says how
    to stop what it started, and one that died while the entry was up, how to adopt it."""
    job.state.mkdir(parents=True, exist_ok=True)
    fd = os.open(job.state / RECORD, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"host": host.as_json(), "truth_token": getattr(host, "truth_token", None)}, f)


def read_record(job: Job):
    """The host of the entry's record, as `parse` reads it, and its token; ValueError or OSError when there is none or it is not readable."""
    rec = json.loads((job.state / RECORD).read_text())
    return H.parse(rec["host"], job.state / HOST_SOURCE), rec.get("truth_token")


NO_LAYOUT = "unmapped"       # scenes/unmapped/scene.json: a real robot's runs, kind `no layout` (no rooms, boxes or hazards), never a world to bring a robot up in


def _scene_file(job: Job, scene, what: str = "scene.json") -> Path | str | None:
    """The scene a driver drives in: the one given (by content: written under the entry's folder; or a path), else the job's."""
    if isinstance(scene, dict):
        job.state.mkdir(parents=True, exist_ok=True)
        path = job.state / what
        path.write_text(json.dumps(scene))
        return path
    scene = scene if scene is not None else job.scene
    if scene is None:
        return None
    p = Path(os.path.expanduser(str(scene)))
    return p if p.is_absolute() else REPO / p


def _dock(job: Job) -> tuple | None:
    """The duck's dock: the start its `up` worked out (the scene's `starts`, RFC-0048), kept in the up record for a restored job."""
    return job.spawn


def _has_drive(profile_path: Path) -> bool:
    """Whether the robot's profile, merged for the simulator, does not declare `body.drive` none: the one place a robot says it cannot be driven (RFC-0042's amendment of 2026-12-22)."""
    from runfile import profile
    return profile.load_profile(profile_path, "sim").get("body.drive") != profile.NO_DRIVE


def declares_image(profile_path: Path) -> bool:
    """Whether the robot's profile, merged for the simulator, declares a depth camera whose frames come from the host's `image` socket (a sensor of kind `depth_image` with `source`
    "image", RFC-0039's revision of 2026-12-25, R5): the one rule for the host's `image` socket and the image face. The sensor page's id (`oak`) names facts, never a device."""
    from runfile import profile
    sensors = profile.load_profile(profile_path, "sim").get("sensors") or {}
    return any(isinstance(s, dict) and s.get("kind") == "depth_image" and s.get("source") == "image" for s in sensors.values())


def _profile(job: Job) -> Path:
    from runfile import installation, layout, registry
    from runfile.profilestore import Store
    if job.profile_version is not None:
        try:
            folder = layout.profiles(job.installation)
        except installation.NotNamed:
            raise Refused(409, "no_state_folder", "profile_version needs the installation's `state` (or `data`, whose state/ folder is the default), where the profile versions are kept") from None
        p = Store(folder).path(job.robot, job.profile_version)
        if not p.is_file():
            raise Refused(404, "no_such_profile_version", f"{job.robot} has no stored profile version {job.profile_version} ({p})")
        return p
    return registry.profile_file(job.robot, job.installation)


def _takeover_file(job: Job) -> Path | None:
    """The entry's takeover list as the file the gate programs read (one name per line), under the entry's folder; None for an empty list."""
    if not job.entry.takeover:
        return None
    job.state.mkdir(parents=True, exist_ok=True)
    path = job.state / "takeover.txt"
    path.write_text("".join(f"{n}\n" for n in job.entry.takeover))
    return path


class Mujoco:
    """The LEGO robots on MuJoCo: the robot's gate program (`backend` of its robot.json) with the simulator inside, and outpost-connect in front."""

    def _robot_dir(self, job: Job) -> Path:
        from runfile import registry
        try:
            reg = registry.module(job.robot, job.installation)
        except LookupError as exc:
            raise Refused(404, "not_registered", str(exc)) from None
        reg_file = getattr(reg, "REGISTRATION", None)
        if reg_file is None:
            raise Refused(422, "no_robot_json", f"{job.robot} is registered by entry point, with no folder to read its robot.json from")
        return Path(reg_file).parent

    def _gate_program(self, job: Job, allowed: tuple = H.GATE_PROGRAMS) -> str:
        robot_json = self._robot_dir(job) / "robot.json"
        try:
            program = json.loads(robot_json.read_text()).get("backend")
        except (OSError, ValueError) as exc:
            raise Refused(422, "no_robot_json", f"{robot_json}: {exc}") from None
        if program not in allowed:
            raise Refused(422, "no_gate_program", f"{robot_json}: 'backend' is {program!r}; a gate program {'on MuJoCo ' if allowed is H.GATE_PROGRAMS else ''}is one of {list(allowed)}")
        return program

    def _host(self, job: Job, scene, start, running: Running | None = None):
        if start is None:
            raise Refused(409, "no_spawn", f"no start for {job.robot}/{job.environment}: the scene names none in `starts` (RFC-0048), and neither does the request")
        if scene is None:
            raise Refused(409, "no_scene", f"no world for {job.robot}/{job.environment}: bring it up with a scene (its id, as Mission Control sends it)")
        if not Path(scene).is_file():
            raise Refused(404, "no_such_scene", f"{scene} is not a file")
        if running is not None:
            host = dataclasses.replace(running.host, scene=Path(scene), start=tuple(start))
            write_record(job, host)
            return host
        gate, truth, page = free_port(), free_port(), free_port()
        d = {"host": H.VERSION, "kind": "mujoco", "robot": job.robot, "state": str(job.state), "gate_program": self._gate_program(job),
             "gate": f"127.0.0.1:{gate}", "truth_port": truth, "project": str(_repo_path("robots", "nxt-shooterbot")), "scene": str(scene),
             "start": list(start)}
        profile = _profile(job)
        if _has_drive(profile):
            d["connector"] = {"profile": str(profile)}       # a robot with no drive (`body.drive` none in its profile, the bench rig) has no connector: nothing moves it, so no `odom` to wait for
        if job.stepped:
            if "connector" not in d:
                raise Refused(422, "not_supported", f"{job.robot} has no stepped run: it has no drive, so no connector follows the clock (RFC-0062)")
            d["stepped"] = True
        if d["gate_program"] == "nxt-web":
            d["page_port"] = page
        elif (model := self._robot_dir(job) / "robot.xml").is_file():
            # the robot's own model, not the EV3 base's that the host's default is; a symlink to a body's model (a kit variant's) is resolved here, because MuJoCo reads the
            # meshes beside the file it is given and the variant's folder has none
            d["model"] = str(model.resolve() if model.is_symlink() else model)
        if "connector" not in d and "model" in d and Path(d["model"]).parent != self._robot_dir(job):
            d["profile"] = str(profile)         # a model reached through a symlink (a kit variant's) has the body's profile beside it, not the robot's: the gate is told which (the connector's is that file when there is one)
        if d["gate_program"] == "ev3-gate" and declares_image(profile):
            d["image"] = True               # the gate renders the profile's depth camera, and the image face serves it on the host's `image` socket
        names = _takeover_file(job)
        if names is not None:
            d["takeover_names"] = str(names)
        host = dataclasses.replace(H.parse(d, job.state / HOST_SOURCE), truth_token=secrets.token_urlsafe(24))      # one per `up`; a place keeps it (the referee holds it)
        write_record(job, host)
        return host

    def _running(self, host) -> Running:
        host.state.mkdir(parents=True, exist_ok=True)
        ghost = host.gate.rpartition(":")[0]
        socks = {k: str(v) for k, v in host.connector_sockets.items()}
        return Running({"gate": host.gate, "truth": f"{ghost}:{host.truth_port}", "sockets": socks}, host.as_json(), K.gate(host), host, truth_token=host.truth_token)

    def up(self, job: Job) -> Running:
        host = self._host(job, _scene_file(job, job.scene), job.spawn if job.spawn is not None else scene_start(_scene_file(job, job.scene), job.robot))
        try:
            job.report("starting the gate program and the connector")
            K.reset(host)
            return self._running(host)
        except BaseException:
            self.down(job, Running({}, host=host))
            raise

    def restore(self, job: Job) -> Running:
        """The entry's Running as an earlier service left it (its record), with nothing asked of the simulator."""
        host, token = read_record(job)
        return self._running(dataclasses.replace(host, truth_token=token))

    def programs(self, job: Job, running: Running) -> list:
        """(pid file, what its command line names) of what `up` started: the gate program and, with a connector block, outpost-connect."""
        host = running.host
        return [(host.state / f"{host.gate_program}.pid", host.program.name)] + ([(host.state / "outpost-connect.pid", "outpost-connect")] if host.connector else [])

    def place(self, job: Job, running: Running, start, scene) -> Running:
        sc = _scene_file(job, scene) if scene is not None else running.host.scene
        host = self._host(job, sc, start or scene_start(scene, job.robot) or running.host.start, running)
        job.report("restarting the gate program and the connector at the start")
        K.reset(host)
        return self._running(host)

    def down(self, job: Job, running: Running | None) -> None:
        if running is not None and running.host is not None:
            K.down(running.host)
            (job.state / RECORD).unlink(missing_ok=True)

    def refuses_place(self, job: Job, start) -> str | None:
        return None


def _duck_scene(path: Path):
    """A scene file as the duck's world needs it (outpost_host.duckworld reads a scene by shape: `id`, `boxes` and `floors`, each a name, cx, cy, hx, hy, z0, z1, yaw). The
    challenge course sends its scene by content with the floors it built (the slabs, a lower one beyond a drop) beside the Observatory's boxes and hazards. A scene file
    with none (scenes/<id>/scene.json, an installation entry's `scene`) gets the floor its description says: the bounds less each drop (_floors_of), which for the
    apartment is Pollen's own apartment floor. Pollen's simulator has no floor of its own once its plane is replaced, so a scene with neither is refused."""
    from types import SimpleNamespace

    from runfile import scenefile
    try:
        raw = json.loads(path.read_text())
        scenefile.carried(raw, str(path))
        piece = lambda d: SimpleNamespace(name=d["name"], cx=d["cx"], cy=d["cy"], hx=d["hx"], hy=d["hy"], z0=d["z0"], z1=d["z1"], yaw=d.get("yaw", 0.0),   # noqa: E731
                                          colour=d.get("colour"), shape=d.get("shape", "box"))
        floors = raw.get("floors") or _floors_of(path, raw)
        return SimpleNamespace(id=raw["id"], boxes=[piece(b) for b in raw["boxes"]], floors=[piece(f) for f in floors],
                               objects=raw.get("objects") or [], markings=raw.get("markings") or [], ground=raw.get("ground"))
    except (OSError, ValueError, KeyError) as exc:
        raise Refused(422, "bad_scene", f"{path}: {type(exc).__name__}: {exc}") from None


FLOOR_Z = (-0.01, 0.0)      # m: a slab 1 cm thick whose top is the floor, as Pollen's apartment's floor_w and floor_e are (robots/duck/sim/apartment_layout.json)


def _floors_of(path: Path, raw: dict) -> list:
    """The floor of a scene that has bounds and drops but no slabs: the bounds cut by each drop's edges into columns, each column's cells outside every drop merged
    along y. A drop's treads, if it has any, are the scene's boxes already. A drop turned by a yaw is refused: cutting it would be a guess at the scene."""
    bounds = raw.get("bounds")
    if not bounds:
        raise Refused(422, "no_floors", f"{path}: Pollen's simulator needs the scene's `floors` (slabs: cx, cy, hx, hy, z0, z1, yaw), or its `bounds` to make them "
                      f"from, to build its world")
    x0, x1, y0, y1 = (float(v) for v in bounds)
    drops = [h for h in raw.get("hazards") or [] if h.get("kind") == "drop"]
    turned = [h.get("name", "?") for h in drops if abs(float(h.get("yaw", 0.0))) > 1e-9]
    if turned:
        raise Refused(422, "no_floors", f"{path}: the drop {', '.join(turned)} is turned by a yaw; give the scene its `floors` for Pollen's simulator")
    clip = lambda v, lo, hi: min(max(float(v), lo), hi)   # noqa: E731
    holes = [(clip(h["x0"], x0, x1), clip(h["x1"], x0, x1), clip(h["y0"], y0, y1), clip(h["y1"], y0, y1)) for h in drops]
    xs = sorted({x0, x1, *(v for h in holes for v in h[:2])})
    ys = sorted({y0, y1, *(v for h in holes for v in h[2:])})
    floors = []
    for i, (a, b) in enumerate(zip(xs, xs[1:])):
        run = None
        for c, d in [*zip(ys, ys[1:]), (None, None)]:
            solid = c is not None and not any(h[0] <= a and b <= h[1] and h[2] <= c and d <= h[3] for h in holes)
            if solid:
                run = (run[0], d) if run else (c, d)
                continue
            if run:
                floors.append({"name": f"floor_{i}_{len(floors)}", "cx": (a + b) / 2, "cy": (run[0] + run[1]) / 2, "hx": (b - a) / 2, "hy": (run[1] - run[0]) / 2,
                               "z0": FLOOR_Z[0], "z1": FLOOR_Z[1], "yaw": 0.0})
                run = None
    return floors


STAND_TOL = (0.10, 0.10, 0.05)      # m, m, rad: how far the truth may read from the dock. Measured on 30-odd restarts: x 0.05 m ahead and y within 0.01 m every time (the stand-up's
DOCK_TOL = (3e-3, 3e-3, 1e-3)       # m, m, rad: how near the dock a start is to be taken for the dock's own (a restart at the dock, not a placement elsewhere); the number the EV3 host's pose tolerance has, which this was borrowed from, now the duck's own
                                    # own settle), yaw 0.02 to 0.29 rad; 0.05 rad moves a goal 1.6 m away by 8 cm, 0.29 by 0.46 m, into the cabinet


class Pollen:
    """Pollen's simulator for the duck: duck-sim and mapd through the `pollen-duck-sim` kind, then `outpost-gate` in front of robotd's socket.
    Not exercised by this repo's tests (it needs Pollen's checkout and the duck's patched duck-sim)."""

    def _host(self, job: Job, truth_port: int | None = None):
        cfg = job.installation.simulators.get("pollen")
        if not cfg or not {"microduck", "microduck_rl"} <= set(cfg):
            raise Refused(409, "no_simulator_settings", f"{job.installation.source}: `simulators.pollen` with `microduck` and `microduck_rl` (Pollen's "
                          f"checkouts) is needed to bring up {job.robot} in pollen")
        d = {"host": H.VERSION, "kind": "pollen-duck-sim", "robot": DUCK_SIM_ROBOT,
             "pollen": {"microduck": str(cfg["microduck"]), "microduck_rl": str(cfg["microduck_rl"])},
             "state": str(job.state / "sim"), "truth_port": truth_port or free_port(), "cargo_bin": str(cfg.get("cargo_bin", "~/.cargo/bin"))}
        host = H.parse(d, job.state / HOST_SOURCE)
        write_record(job, host)
        return host

    def _pose(self, host) -> tuple:
        """The duck's truth now (x, y, yaw), read from its body server."""
        reader = K.truth_reader(host)
        try:
            return tuple(float(v) for v in reader.read()[0])
        finally:
            reader.close()

    def _stand_up(self, job: Job, host, arg) -> None:
        """The simulator restarted at its dock, and again until the truth reads the duck standing at its world's start within STAND_TOL (ADR-0040 decision 3: with a
        placement the start pose is the truth at the start). Pollen's restart leaves the duck facing 0.02 to 0.29 rad off the dock's yaw, which frames a goal's map by a heading
        the duck does not have. A world with no start for it names no dock to compare with: one restart. A duck that does not stand straight in STAND_TRIES restarts fails the up."""
        dock = _dock(job)
        seen = None
        for n in range(1, STAND_TRIES + 1):
            job.report("restarting the simulator", n, STAND_TRIES)
            K.reset(host, *([arg] if arg else []))
            if dock is None:
                return
            job.report("checking that the duck stands at its dock", n, STAND_TRIES)
            seen = self._pose(host)
            if all(abs(a - b) <= t for a, b, t in zip(seen[:2], dock[:2], STAND_TOL[:2])) and abs(math.remainder(seen[2] - dock[2], math.tau)) <= STAND_TOL[2]:
                return
        raise RuntimeError(f"the duck did not stand within {STAND_TOL[0]} m and {STAND_TOL[2]} rad of its dock {[round(v, 3) for v in dock]} in {STAND_TRIES} restarts: "
                           f"the truth read {[round(v, 3) for v in seen]} the last time")

    def up(self, job: Job, truth_port: int | None = None) -> Running:
        named = scene_start(job.scene, job.robot)
        if named is not None and not (all(abs(v) <= t for v, t in zip(named[:2], DOCK_TOL[:2])) and abs(math.remainder(named[2], math.tau)) <= DOCK_TOL[2]):
            raise Refused(400, "bad_scene", f"the scene starts {job.robot} at {[round(v, 3) for v in named]}; Pollen's simulator stands the duck at its dock, "
                          "the scene's origin, and cannot place it: a scene's start for the duck is [0, 0, 0] (RFC-0048 point 2)")
        host = self._host(job, truth_port)
        scene = _scene_file(job, job.scene)
        arg = str(scene) if scene is not None else None
        try:
            if arg and arg.endswith(".json"):
                arg = str(K.world(host, _duck_scene(Path(arg)), job.state / "scenarios"))
            self._stand_up(job, host, arg)
            job.state.mkdir(parents=True, exist_ok=True)
            job.report("starting outpost-gate")
            gate = K.require_socket(host, "gate")
            gate.unlink(missing_ok=True)
            names = _takeover_file(job)
            start_daemon([str(_repo_path("libs", "runner", ".venv", "bin", "outpost-gate")), "--robot", job.robot, "--env", "pollen",
                          "--bind", str(gate), "--gate", str(K.require_socket(host, "robot"))]
                         + (["--takeover-names", str(names)] if names else []) + ["--log", str(job.state / "gate.jsonl")], job.state, "gate", program="outpost-gate")
            end = time.monotonic() + 30
            while not gate.exists():
                if time.monotonic() > end:
                    raise RuntimeError(f"outpost-gate did not listen on {gate}:\n{(job.state / 'gate.log').read_text()[-600:]}")
                time.sleep(0.2)
        except BaseException:
            self.down(job, Running({}, host=host))
            raise
        return self._running(host)

    def _running(self, host) -> Running:
        gate, truth = K.require_socket(host, "gate"), K.truth_address(host)
        return Running({"gate": str(gate), "truth": f"{truth[0]}:{truth[1]}"}, host.as_json(), gate, host)

    def restore(self, job: Job) -> Running:
        return self._running(read_record(job)[0])

    def programs(self, job: Job, running: Running) -> list:
        """What `up` started: outpost-gate, mapd, and duck-sim's body server and robotd (named as duck-sim itself checks them before it stops them)."""
        host = running.host
        return [(job.state / "gate.pid", "outpost-gate"), (host.state / "mapd.pid", "mapd"), (host.state / "body.pid", f"body_server --port {host.truth_port}"),
                (host.state / f"{host.robot}.pid", f"{host.state}/{host.robot}.sock")]

    def place(self, job: Job, running: Running, start, scene) -> Running:
        why = self.refuses_place(job, start)
        if why:
            raise RuntimeError(why)
        # a restart at the dock: the clean run a placed goal is (ADR-0040 decision 3); with a scene, in that scene (the challenge course's, one per seed)
        # the same body-server port: duck-sim stops what its pid file names only if the command line has the port it is told, so a restart on another port left the old simulator running
        return self.up(dataclasses.replace(job, scene=scene) if scene is not None else job, running.host.truth_port)

    def down(self, job: Job, running: Running | None) -> None:
        stop_daemon(job.state, "gate", program="outpost-gate")
        if running is not None and running.host is not None:
            K.down(running.host)
            (job.state / RECORD).unlink(missing_ok=True)

    def refuses_place(self, job: Job, start) -> str | None:
        """ADR-0040 decision 3: a start other than the dock's is refused. The dock is the world's start for the duck; the pose a start is compared with it by is the
        DOCK_TOL, the yaw modulo a turn."""
        if start is None:
            return None
        dock = _dock(job) if job is not None else None
        if dock is None:
            return ("Pollen's simulator cannot place the duck, and its world names no start to compare the start with: it starts at its dock "
                    "(a scene alone restarts it)")
        tol = DOCK_TOL
        if all(abs(a - b) <= t for a, b, t in zip(start[:2], dock[:2], tol[:2])) and abs(math.remainder(start[2] - dock[2], math.tau)) <= tol[2]:
            return None
        return (f"Pollen's simulator cannot place the duck away from its dock {[round(v, 3) for v in dock]}: the start {[round(v, 3) for v in start]} "
                "is another pose (a scene alone restarts it)")


def _referee_args(entry) -> list:
    """The entry's `referee` settings as the referee's own flags: `rtf_low` (the factor under which a run has no verdict), `truth: false` (no truth read, as on a real robot), `inputs: true` (what the navigator is told is kept, for a playback)."""
    ref = getattr(entry, "referee", None) or {}
    return (["--rtf-low", str(ref["rtf_low"])] if "rtf_low" in ref else []) + (["--no-truth"] if ref.get("truth") is False else []) + (["--inputs"] if ref.get("inputs") else [])


def _referee_version_args(job) -> list:
    """The referee's `--profile-version N` for an `up` that named a stored version (the connector starts on the same file, `_profile`): none, and the referee reads the installation's source."""
    return ["--profile-version", str(job.profile_version)] if job.profile_version is not None else []


class Referee:
    """`outpost-runner referee` (outpost_runner.navapi) as a program, pointed at the robot's lease socket and the host service's own address."""

    def __init__(self, ready_s: float = 120.0, host_url: str | None = None):
        """`host_url`: this service's own URL, which the referee asks to restart the simulator when it is placed (`--host-service`); the service sets
        it once it is bound (outpost_host.cli.serve). None: a referee that cannot place (its placement fails `no_host_service`)."""
        self.ready_s = ready_s
        self.host_url = host_url

    def _scene_args(self, job: Job) -> list:
        """The referee's `--scene`: the scene file's own id; a scene sent by content is named by a checksum of its canonical JSON (`scenefile.content_id`), its file
        written under the entry's `scenes` folder, which the referee reads it from (`--scene-root`); the runs and the Observatory's copy carry that id."""
        from runfile import scenefile
        if isinstance(job.scene, dict):
            scene = scenefile.with_content_id(job.scene)
            path = job.state / "scenes" / scene["id"] / "scene.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(scene))
            return ["--scene", scene["id"], "--scene-root", str(job.state / "scenes")]
        if job.scene is None and job.environment == "real":
            return ["--scene", NO_LAYOUT]       # a real robot is in no world: its runs are the no-layout scene's, as the importer names a real run with no map
        sc = _scene_file(job, job.scene)
        if not (isinstance(sc, Path) and sc.is_file()):
            raise RuntimeError(f"the referee runs in a world, and {job.robot}'s up names no scene file (it has {job.scene!r}): RFC-0048, every simulated up names one")
        return ["--scene", scenefile.read(sc).id]

    def start(self, job: Job, running: Running) -> str:
        inst = job.installation
        if not self.host_url:
            raise RuntimeError("the referee reads its simulator host from the service's /environments: the service gave it no URL (--host-service)")
        if inst.data is None:
            raise RuntimeError(f"{inst.source}: the installation names no `data` folder, where the referee writes its runs")
        program = _repo_path("libs", "runner", ".venv", "bin", "outpost-runner")
        address = f"127.0.0.1:{free_port()}"
        job.report("starting the referee")
        proc = start_daemon([str(program), "referee", "--robot", job.robot, "--bind", address, "--data", str(inst.data),
                             "--out", str(job.state / "nav"), *self._scene_args(job)]
                            + (["--gate", str(running.lease_socket)] if running.lease_socket else [])
                            + (["--host-service", self.host_url] if self.host_url else []) + _referee_args(job.entry) + _referee_version_args(job),
                            job.state, "referee", program=REFEREE_PROGRAM, env={"OUTPOST_INSTALLATION": str(inst.source),
                                                          **({mujoco.TOKEN_ENV: running.truth_token} if running.truth_token else {}),      # the referee's alone: the navigator it starts is not given it
                                                          **({TOKEN_ENV: os.environ[TOKEN_ENV]} if os.environ.get(TOKEN_ENV) else {})})
        host, _, port = address.rpartition(":")
        end = time.monotonic() + self.ready_s
        while time.monotonic() < end:
            if proc.poll() is not None:
                raise RuntimeError(f"outpost-runner referee exited ({proc.returncode}):\n{(job.state / 'referee.log').read_text()[-800:]}")
            try:
                with socket.create_connection((host, int(port)), timeout=1.0) as s:
                    s.settimeout(3.0)
                    s.sendall(b'{"jsonrpc": "2.0", "id": 1, "method": "hello", "params": {"client": "outpost-host"}}\n')
                    if s.makefile().readline():
                        return address
            except OSError:
                time.sleep(0.3)
        raise RuntimeError(f"outpost-runner referee did not answer on {address} within {self.ready_s:.0f} s:\n{(job.state / 'referee.log').read_text()[-800:]}")

    def stop(self, job: Job) -> None:
        stop_daemon(job.state, "referee", program=REFEREE_PROGRAM)


class Real:
    """A real robot (`real`): nothing is started and nothing is moved, and nothing here talks to the robot. The host service gives the gate address the installation names for the
    robot (`robots.<robot>.connections`: `nxt-gate` or `ev3-gate`, host:port, or the duck's `duck-gate`, a Unix socket's path; by the `backend` of its robot.json) and, when the
    installation also names the sockets its navigator is given (`<nxt|ev3|duck>-robot`, `-depth`, and for the duck `-map`: the link's forwards, or an operator-run connector), a host
    of the kind `real` for the referee the service starts beside it (DUCK-BRINGUP.md N1 and N2). The referee takes the lease at the gate (the duck's) or at the connector's robot
    socket (the LEGO robots', which relays `gate.*`), reads no truth and places nothing: the operator placed the robot (ADR-0040 decision 3)."""

    PREFIX = {"nxt-web": "nxt", "ev3-gate": "ev3", "robotd": "duck"}        # the connection names of a robot, by the backend of its robot.json
    starts_simulator = False        # nothing is started: the service does not take the simulator lock for it

    def up(self, job: Job) -> Running:
        program = Mujoco()._gate_program(job, H.REAL_GATE_PROGRAMS)
        prefix = self.PREFIX[program]
        robot = job.installation.robots.get(job.robot)
        named = robot.connections if robot is not None else {}
        gate = named.get(f"{prefix}-gate")
        if not gate:
            raise Refused(409, "no_connection", f"the installation names no robots.{job.robot}.connections.{prefix}-gate: where the real robot's gate is")
        gate = os.path.expanduser(gate) if program == "robotd" else gate
        socks = {k: os.path.expanduser(named[f"{prefix}-{k}"]) for k in ("robot", "depth", "map") if named.get(f"{prefix}-{k}")}
        if not {"robot", "depth"} <= set(socks):
            return Running({"gate": gate})       # no sockets for a navigator: the robot is up with its gate, and no navigator of ours
        lease = Path(gate) if program == "robotd" else Path(socks["robot"])
        return Running({"gate": gate}, {"host": H.VERSION, "kind": "real", "robot": job.robot, "sockets": {**socks, "gate": str(lease)}}, lease)

    def restore(self, job: Job) -> Running:
        """The entry's Running as an earlier service left it: the installation says where the robot is, there is nothing else to read."""
        return self.up(job)

    def programs(self, job: Job, running: Running) -> list:
        return []       # the driver started none (the referee is the service's)

    def place(self, job: Job, running: Running, start, scene) -> Running:
        raise RuntimeError("a real robot is placed by hand")

    def down(self, job: Job, running: Running | None) -> None:
        pass

    def refuses_place(self, job: Job, start) -> str | None:
        return "a real robot is placed by hand: nothing here moves it"


def default_drivers() -> dict:
    return {"mujoco": Mujoco(), "pollen": Pollen(), "real": Real()}
