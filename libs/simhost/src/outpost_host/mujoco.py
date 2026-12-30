"""The host kind `mujoco` (ADR-0040 decision 10, RFC-0037, ADR-0039): a LEGO robot on MuJoCo, with the robot's own gate program as a parameter
of the host file (`gate_program`): the NXT's nxt-web run with --sim, or the EV3's gate program on a simulated brick (apps/ev3-gate/ev3_sim.py), each
in nxt-web's venv (the one with MuJoCo and outpost_mujoco). One adapter for both: its reset is a restart of that process at the start pose, then
`outpost-connect` in front of its gate; its truth is `GET /api/sim/truth` on the truth port, never the gate's, read-only and so with no lease
(ADR-0022); both gate programs serve it, and nothing else, on a port of its own (nxt-web --truth-port, ev3_sim.py --truth-port). nxt-web's own
page and API are on the host file's `page_port`, else a free port. Standard library only.

A restart answers its first truth with the start pose, so this reset meets "returns only when the simulator is settled" without exercising it
(NXT-D0 §1, item 5): the world is created at rest and advances only on commands."""

from __future__ import annotations

import json
import math
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from outpost_host import lock, memlog
from outpost_host.contactsource import Source
from outpost_host.host import HostError, MujocoHost, parse_mujoco
from outpost_host.simulator import command_of, own, terminate

# Per gate program (amendment 2): each keeps the wait and the tolerance it had.
SETTLE_S = {"nxt-web": 15.0,        # the world is built before the gate listens; nxt-web's start is quick
            "ev3-gate": 60.0}       # the model's meshes are read before the gate listens
POSE_TOL = {"nxt-web": (1e-3, 1e-3, 1e-3),      # m, m, rad: the world's reset is exact; this is for the JSON round trip
            "ev3-gate": (3e-3, 3e-3, 1e-3)}     # the EV3's model rocks 1 degree back onto its caster after a reset and settles about 1.2 mm from where it was placed
SIMULATES = {"nxt-web": ("range",), "ev3-gate": ("range", "gyro")}      # the sensor kinds whose readings each gate program's simulator makes


def simulates(host: MujocoHost) -> tuple:
    return SIMULATES[host.gate_program]


def has_mujoco(project: Path) -> bool:
    """Whether MuJoCo imports in nxt-web's own venv (an optional extra: `uv sync --extra mujoco`), asked of that interpreter and not
    of this process, which is another environment."""
    python = project / ".venv" / "bin" / "python"
    if not python.exists():
        return False
    try:
        return subprocess.run([str(python), "-c", "import mujoco"], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def parse(d: dict, source: Path) -> MujocoHost:
    """The host file's reader. A host is refused here, with the fix, when nxt-web's venv cannot import MuJoCo: the alternative is a reset that
    fails a minute later with the gate program's log."""
    host = parse_mujoco(d, source)
    if not has_mujoco(host.project):
        raise HostError(f"{source}: kind {host.kind!r} needs MuJoCo in nxt-web's venv, and {host.project / '.venv' / 'bin' / 'python'} "
                        f"cannot import it: run `uv sync --extra mujoco` in {host.project} (make sync-gate does)")
    return host


TOKEN_ENV = "OUTPOST_TRUTH_TOKEN"


def _token(host: MujocoHost) -> str | None:
    """The truth port's token: the host's own (the host service made it), else the environment's (the referee is started with it; a navigator is not)."""
    return host.truth_token or os.environ.get(TOKEN_ENV) or None


TRUTH_S = 2.0                # real seconds a read of the truth may take
STEPPED_TRUTH_S = 60.0       # ... in a stepped run (RFC-0062): the clock's own limit, since the run stands still while the machine holds its simulator


def _patience(host: MujocoHost) -> float:
    return TRUTH_S if getattr(host, "clock_socket", None) is None else STEPPED_TRUTH_S


def _get(url: str, timeout: float = TRUTH_S, token: str | None = None) -> dict:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _truth_url(host: MujocoHost, path: str) -> str:
    return f"http://{host.gate.rpartition(':')[0]}:{host.truth_port}{path}"


def read_truth(host: MujocoHost) -> tuple:
    """(wall_ns, (x, y, yaw)) now, from the simulator's own clock and model (outpost_brick SimRobot.truth; ev3_sim_mujoco.MujocoHardware.sim_truth)."""
    r = _get(_truth_url(host, "/api/sim/truth"), timeout=_patience(host), token=_token(host))
    return r["wall_ns"], tuple(r["pose"])


def read_render(host: MujocoHost, timeout: float = 30.0) -> dict:
    """The gate's render now (`GET /api/sim/render` on the truth port, the same token as the truth): `{wall_ns, pose, z, width, height, rgb, depth, camera}`, `rgb` and `depth` base64
    of the raw bytes (ev3_sim_mujoco.sim_render says which). A robot with no camera is a `LookupError("no_camera")`, a render that failed a `RuntimeError("render_failed: ...")`,
    a truth port that does not answer an OSError."""
    try:
        return _get(_truth_url(host, "/api/sim/render"), timeout=timeout, token=_token(host))
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read())
        except ValueError:
            body = {}
        if exc.code == 404 and body.get("error") == "no_camera":
            raise LookupError("no_camera") from None
        raise RuntimeError(f"render_failed: {body.get('detail') or body.get('error') or exc}") from None


def read_posture(host: MujocoHost, timeout: float = 10.0) -> dict:
    """The gate's posture now (`GET /api/sim/posture` on the truth port, the same token as the truth): the chassis's tilt and its peaks since the watch began, each drive element's floor
    contact, and the centre of mass and tipping lines (RFC-0039 R7). OSError when the truth port does not answer; ValueError for an answer that is not that."""
    return _get(_truth_url(host, "/api/sim/posture"), timeout=timeout, token=_token(host))


class Truth:
    """The reader a Sampler uses (the duck's is truth.Body): the same `read()` and `close()`. The truth is a pose on the floor and the chassis's height (`z`: a
    fall is a height under the profile's `evaluator.fall_z_m`), and the orientation is the yaw alone. `sim_time` is the world's own, so a run
    on a simulator that lost time says so (`Sampler.rtf`); None from a gate program from before it was served."""

    def __init__(self, host: MujocoHost):
        self._host = host

    def read(self) -> tuple:
        r = _get(_truth_url(self._host, "/api/sim/truth"), timeout=_patience(self._host), token=_token(self._host))
        pose = tuple(r["pose"])
        if "z" not in r:
            raise ValueError(f"the truth port at {self._host.gate.rpartition(':')[0]}:{self._host.truth_port} answered no `z`: a gate program from before the height was served")
        half = pose[2] / 2
        return pose, float(r["z"]), (math.cos(half), 0.0, 0.0, math.sin(half)), r.get("sim_time")

    def close(self) -> None:
        pass


def _truth_answers(host: MujocoHost) -> bool:
    """Something serves HTTP on the truth port (any status: a 404 is an answer)."""
    try:
        _get(_truth_url(host, "/api/status"), timeout=1.0)
        return True
    except urllib.error.HTTPError:
        return True
    except (OSError, ValueError):       # URLError is an OSError; ValueError is a body that is not JSON
        return False


def _gate_answers(host: MujocoHost) -> bool:
    """Something listens on the gate's port: the EV3's gate is a program of its own that a stray one could hold while the truth port is free
    (the truth port is answered above), and a restart would then fail to bind. Not asked of nxt-web, whose truth port is bound in the same start."""
    ghost, _, gport = host.gate.rpartition(":")
    try:
        with socket.create_connection((ghost, int(gport)), timeout=1.0):
            return True
    except OSError:
        return False


def _answers(host: MujocoHost) -> bool:
    return _truth_answers(host) or (host.gate_program == "ev3-gate" and _gate_answers(host))


def _stop_pid(pid_file: Path, name: str) -> None:
    """The process our reset started, from its pid file, stopped only if its command line names `name` (a pid can be reused); SIGKILL after the
    grace period, and the pid file kept while the process is still there."""
    terminate(pid_file, name)


def stop(host: MujocoHost) -> None:
    """The connector and then the gate program our reset started, stopped: each the pid file's process, only if it is that program. SIGTERM
    takes the gate's own stop-the-motors path, and the connector's removal of its two sockets; the connector goes first, so it never
    reconnects to a gate that is going away."""
    _stop_pid(host.state / "outpost-connect.pid", "outpost-connect")
    _stop_pid(host.state / f"{host.gate_program}.pid", host.program.name)
    for path in host.connector_sockets.values():
        path.unlink(missing_ok=True)           # a connector killed hard leaves them; the next one would unlink them itself, a caller must not see them


def socket_of(host: MujocoHost, name: str) -> Path | None:
    """The host's `robot` or `depth` socket, the connector's, or its `image` socket, the image face's; None for any other name, for a host with no connector block and for one with no `image`."""
    return {"image": host.image_socket, "view": host.view_socket}[name] if name in ("image", "view") else host.connector_sockets.get(name)


def world(host: MujocoHost, scene, out=None) -> Path:
    """The world the gate program drives in is a scene.json: nothing is written, so `out` is not used. The scene's own file when it has one; a scene built in
    memory (a challenge's) was sent to the host service by content, which wrote it as the file the host runs in (`host.scene`): that is its world."""
    path = getattr(scene, "path", None)
    return Path(path) if path is not None else host.scene


def contacts(host: MujocoHost, sampler, obstacles=(), floors=(), checker=None) -> Source:
    """The LEGO robots' body is the footprint circle, which the evaluator reads at every truth sample: its source has no physics step of its own,
    only the sample's, and no checker (the host has no Pollen checkout to run one from)."""
    return Source("circle", sampler.period, None, frozenset(floors))


def address(host: MujocoHost) -> tuple:
    """Where the truth is served: the truth port, which the referee counts connections to (the gate's is not it)."""
    return host.gate.rpartition(":")[0], host.truth_port


def _takeover_names(host: MujocoHost) -> list:
    """The EV3's gate takes its takeover list as one `--takeover` per name; the host's file is nxt-web's format (one per line, # comments)."""
    if host.takeover_names is None:
        return []
    return [n for n in (line.split("#", 1)[0].strip() for line in host.takeover_names.read_text().splitlines()) if n]


def _command(host: MujocoHost, scene) -> list:
    """`outpost-gate --robot R --env mujoco ...` for either gate program: the robot's own robot.json picks which (outpost_brick.cli)."""
    if not host.program.exists():
        raise RuntimeError(f"{host.program} does not exist: run `uv sync` in {host.project} (the host file's project)")
    x, y, yaw = host.start
    start = ["--start", str(x), str(y), str(math.degrees(yaw))]
    common = [str(host.program), "--robot", host.robot, "--env", "mujoco", "--bind", host.gate, "--world", str(scene or host.scene), "--truth-port", str(host.truth_port), *start]
    if host.connector is not None:          # the world's numbers and the connector's speeds are one file: the connector's (RFC-0044 step 4d)
        common += ["--profile", str(host.connector.profile)]
    elif host.profile is not None:          # no connector, a model not beside its robot's profile (a kit variant's, through a symlink): the file is named, never the body's by the model's folder
        common += ["--profile", str(host.profile)]
    if host.clock_socket is not None:
        common += ["--clock", str(host.clock_socket)]
    if host.gate_program == "nxt-web":
        ghost = host.gate.rpartition(":")[0]
        return common + (["--page", f"{ghost}:{host.page_port}"] if host.page_port else []) + \
            (["--takeover-names", str(host.takeover_names)] if host.takeover_names else [])
    return common + ["--model", str(host.model)] + [a for n in _takeover_names(host) for a in ("--takeover", n)]


def _connector_program(host: MujocoHost) -> bool:
    """Whether the host starts a connector; raises when its program is not built (before anything is stopped or started)."""
    c = host.connector
    if c is not None and not c.program.exists():
        raise RuntimeError(f"{c.program} does not exist: run `uv sync` in {c.program.parents[2]} (the host file's connector.program)")
    return c is not None


def _connector_command(host: MujocoHost) -> list:
    """outpost-connect in front of the gate (host.gate), serving the host's robot and depth sockets. It reads its speeds and its wheel geometry from the
    profile it is given, and from nothing else (RFC-0044 step 4a)."""
    c = host.connector
    socks = host.connector_sockets
    return [str(c.program), "--robot", host.robot, "--gate", host.gate, "--bind", str(socks["robot"]), "--depth-socket", str(socks["depth"]),
            "--profile", str(c.profile), *(["--clock", str(host.clock_socket)] if host.clock_socket is not None else [])]


def _ask(path: Path, method: str, params: dict | None = None):
    """One JSON-RPC call on a Unix socket, its `result`; OSError or ValueError when the socket does not answer, RuntimeError on an error object."""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(1.0)
    try:
        s.connect(str(path))
        s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, **({"params": params} if params is not None else {})}) + "\n").encode())
        reply = json.loads(s.makefile().readline())
    finally:
        s.close()
    if "error" in reply:
        raise RuntimeError(str(reply["error"]))
    return reply["result"]


def _connector_ready(host: MujocoHost) -> bool:
    """Both sockets answer `hello`, and `robot.state` has the gate's first state: the connector sees the robot, not only its sockets."""
    socks = host.connector_sockets
    try:
        _ask(socks["robot"], "hello", {"client": "outpost_host"})
        _ask(socks["depth"], "hello", {"client": "outpost_host"})
        return "odom" in _ask(socks["robot"], "robot.state")
    except (OSError, ValueError, RuntimeError):
        return False


def _start_connector(host: MujocoHost, cmd: list) -> None:
    """outpost-connect started after the gate, returned when both its sockets answer and `robot.state` has the gate's first state; a failure
    stops this kind's processes."""
    log = open(memlog.at(host.state / "outpost-connect.log"), "w")
    proc = own(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True, env=lock.child_env()))
    (host.state / "outpost-connect.pid").write_text(str(proc.pid))
    deadline = time.monotonic() + SETTLE_S[host.gate_program]
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            stop(host)
            raise RuntimeError(f"outpost-connect exited ({proc.returncode}) on start:\n{(host.state / 'outpost-connect.log').read_text()[-800:]}")
        if _connector_ready(host):
            return
        time.sleep(0.1)
    log_tail = (host.state / "outpost-connect.log").read_text()[-800:]
    stop(host)
    raise RuntimeError(f"outpost-connect did not answer on {host.connector_sockets['robot']} within {SETTLE_S[host.gate_program]:.0f} s:\n{log_tail}")


def _at_start(host: MujocoHost) -> bool:
    try:
        _, pose = read_truth(host)
    except (OSError, ValueError, KeyError):
        return False
    return all(abs(a - b) <= t for a, b, t in zip(host.start[:2], pose[:2], POSE_TOL[host.gate_program][:2])) and \
        abs(math.remainder(host.start[2] - pose[2], math.tau)) <= POSE_TOL[host.gate_program][2]


def _own_gate_runs(host: MujocoHost) -> bool:
    pid_file = host.state / f"{host.gate_program}.pid"
    try:
        cmd = command_of(int(pid_file.read_text().strip() or 0))
    except (OSError, ValueError):
        return False
    return bool(cmd) and host.program.name in cmd


def refuse_held_ports(host: MujocoHost) -> None:
    """A gate program started on a port that something else listens on either fails to bind or, worse, is mistaken for the one that answers there.
    When our own gate program is not what runs (the pid file says so), a gate, truth or page port that accepts a connection is another live
    simulator's: refused, before anything is stopped."""
    if _own_gate_runs(host):
        return
    ghost, _, gport = host.gate.rpartition(":")
    for what, port in (("gate", int(gport)), ("truth", host.truth_port), ("page", host.page_port)):
        if not port:
            continue
        try:
            with socket.create_connection((ghost, port), timeout=1.0):
                pass
        except OSError:
            continue
        raise RuntimeError(f"refusing to start {host.gate_program} for {host.robot}: its {what} port {ghost}:{port} is held by a live process that this reset did "
                           f"not start, so the start would collide with another simulator (the operator's or another entry's). Give this entry a port of its own")


def reset(host: MujocoHost, scene=None) -> None:
    """The gate program restarted at the host's start pose; `scene` (a scene.json path) replaces the host's for this start. Returns when it
    answers and its truth reads the start pose and, for a host with a connector block, when outpost-connect, started after it, answers on the
    robot and depth sockets and has the gate's first state. Raises if it does not."""
    cmd = _command(host, scene)
    connects = _connector_program(host)
    refuse_held_ports(host)
    stop(host)
    if _answers(host):
        # Not ours (no pid file named it): a restart would fail to bind, and the old server's answers would pass for ours.
        raise RuntimeError(f"something already answers at {_truth_url(host, '')} or {host.gate} that this reset did not start: stop it first")
    host.state.mkdir(parents=True, exist_ok=True)
    name = host.gate_program
    log = open(memlog.at(host.state / f"{name}.log"), "w")
    env = {**lock.child_env(), **({TOKEN_ENV: host.truth_token} if host.truth_token else {}),       # the token is the truth server's, by environment: never an argument
           **({"MUJOCO_GL": os.environ.get("MUJOCO_GL") or "egl"} if host.image else {})}       # the gate renders offscreen: headless EGL, before MuJoCo is imported
    proc = own(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True, env=env))
    (host.state / f"{name}.pid").write_text(str(proc.pid))
    deadline = time.monotonic() + SETTLE_S[name]
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"{name} exited ({proc.returncode}) on start:\n{(host.state / f'{name}.log').read_text()[-800:]}")
        if _at_start(host):
            if connects:
                _start_connector(host, _connector_command(host))
            return
        time.sleep(0.1)
    stop(host)
    raise RuntimeError(f"{name} did not settle at {host.start} within {SETTLE_S[name]:.0f} s ({_truth_url(host, '')})")


def down(host: MujocoHost, scene=None) -> None:
    stop(host)
    if host.image_socket is not None:          # the image face's, which `stop` leaves: a placement restarts the gate, not the face, and the perception process reads it after one (the service stops the face before this)
        host.image_socket.unlink(missing_ok=True)
        host.view_socket.unlink(missing_ok=True)
