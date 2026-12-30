"""The perception process as a program the host service starts (RFC-0053 3.1, 3.3, 3.5 step c5): `apps/perception/.venv/bin/outpost-perception serve`, started with `start_daemon` after the face and
before the referee, its pid file `outpost-perception-<robot>.pid` and log `outpost-perception-<robot>.log` in the entry's folder. Programs, never imports (check_boundaries).

Who gets one: a simulated entry whose robot's merged profile in the simulator's variant has a `perception` sensor (a remote model is the simulator's, ADR-0028 decision 6, so a `real` entry
gets none, and a vanilla robot never has the block), on a host kind with an image socket (`outpost_host.socket(host, "image")`, RFC-0053 4.4) and a truth. Its environment is a replacement, not a
merge (`start_daemon(replace_env=True)`): `runfile.childenv.perception_env` (the interpreter's and the system's names) and the one key-file variable of the vision segment. The gateway is the
installation's `gateway` block, the Workshop's (RFC-0055 section 1; one config, amending RFC-0053 3.3's "from the service's own environment"): its `key_file` is that variable's value (a path, never
the key), and its `base_url`, the alias the profile's `sensors.perception.model` names and that alias's coordinate convention are arguments (`--gateway-base`, `--model`, `--coords`; the operator, 2026-12-26: the
profile names the model, never the block's first alias). A service's own `OUTPOST_MODELGATE_KEY_FILE_VISION` is not read.
No `OUTPOST_INSTALLATION`: the program is given its profile path, the face's image socket and the gateway's three values as arguments. An installation with no `gateway` block, a profile that names no `model` and a `model` that is not one of the block's aliases are an **off** row, `{state: "off", reason}`
(the operator, 2026-12-26): no process starts, the robot is up, and a goal that does not need perception runs, with no perception recording, and says it was off; one that needs it is refused (the referee).

A perception process that cannot start does not fail the robot: it is up and the row's `perception` says `{state: "failed", reason}`, and a goal on a robot that declares a perception sensor is
refused while it says so (the referee, never run without it). `up` waits for the address file and the control seam's hello within READY_S; a process that exits first is the reason, with its own
`outpost-perception:` line. `stop` is by pid file, only for a process that is still `outpost-perception` for this entry. A restarted service adopts a running one: the pid file's process is
still it, its address file names that pid, and its control seam answers hello. It takes no simulator lock and holds no truth token.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from runfile import childenv, profile

from outpost_host import host as H
from outpost_host import kinds as K
from outpost_host.drivers import HOST_SOURCE, _profile, _repo_path, start_daemon
from outpost_host.reader import _rpc
from outpost_host.simulator import command_of, terminate

PROGRAM = "outpost-perception"
CONTRACT = 1
READY_S = 60.0              # chosen: the program waits up to 30 s for the face's image socket (its own READY_S), then binds its seam
ADDRESS_FILE = "outpost-perception.address.json"
STATE = "perception"        # the program's own state folder under the entry's: its recordings are `perception/recordings`


def address_file(job) -> Path:
    return job.state / ADDRESS_FILE


def _name(job) -> str:
    return f"{PROGRAM}-{job.robot}"


def names_perception(job) -> bool:
    """Whether the robot's profile, in the simulator's variant, has a `perception` sensor. Nothing is read for a `real` entry; a profile or registration that cannot be read is no perception
    (it is the simulator's and the referee's to say, as the face's rule has it)."""
    if job.environment == "real":
        return False
    try:
        sensors = profile.load_profile(_profile(job), "sim").data.get("sensors") or {}
    except Exception:
        return False
    return any(isinstance(e, dict) and e.get("kind", i) == "perception" for i, e in sensors.items())


def _failed(job, reason: str) -> dict:
    return {"name": job.robot, "state": "failed", "reason": " ".join(str(reason).split())[:500]}


def _off(job, reason: str) -> dict:
    return {"name": job.robot, "state": "off", "reason": " ".join(str(reason).split())[:500]}


def look_of(job) -> tuple:
    """((alias, coordinate convention), None) of the model that names what the camera sees for a person who watches, or (None, why nothing does): `sensors.<id>.look_model`, and only one the
    installation's gateway block lists as free, since it is asked for as long as somebody watches."""
    entry, gateway = _sensor(job), job.installation.gateway
    alias, coords = entry.get("look_model"), entry.get("look_coords")
    if not alias or not coords:
        return None, "the robot's profile names no model for the live picture (look_model, look_coords)"
    if alias not in gateway.aliases:
        return None, f"the model for the live picture, {alias}, is not in this installation's gateway block"
    if alias not in gateway.free:
        return None, f"the model for the live picture, {alias}, is not one this installation says is free"
    return (alias, coords), None


def _sensor(job) -> dict:
    sensors = profile.load_profile(_profile(job), "sim").data.get("sensors") or {}
    return next((e for i, e in sensors.items() if isinstance(e, dict) and e.get("kind", i) == "perception"), {})


def model_of(job) -> str | None:
    """The gateway alias the robot's profile names for the perception sensor (`sensors.<id>.model`, the simulator's variant, rule 1), or None when it names none."""
    return _sensor(job).get("model")


def _read_address(job) -> dict | None:
    try:
        doc = json.loads(address_file(job).read_text())
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("contract") == CONTRACT and doc.get("control") else None


def _row(job, doc: dict) -> dict:
    """What the row and up.json's adopter need: the image socket the process holds, its control seam (a reader's commands, loopback TCP), where its recordings are written (what the run's merge reads
    a part from: the service and the runner are on one machine), its pid (the runner counts its connections to the truth, RFC-0053 3.3) and the socket it serves the navigator (`navigator_socket`,
    RFC-0058 a2: the referee hands it on as `--perception`; `socket` is the image's and is never handed on)."""
    return {"name": doc.get("name", job.robot), "socket": doc["image"], "control": doc["control"], "recordings_dir": doc["recordings_dir"], "pid": doc["pid"], "contract": doc["contract"],
            "look": doc.get("look") is True, **({"navigator_socket": doc["navigator_socket"]} if doc.get("navigator_socket") else {})}


def _hello(address: str) -> bool:
    hello = _rpc(address, "hello")
    return isinstance(hello, dict) and hello.get("protocol") == PROGRAM and hello.get("contract") == CONTRACT


def _is_ours(job, pid: int) -> bool:
    """Whether `pid` is outpost-perception started for this entry: a word of its command line is the program and it names this entry's address file."""
    cmd = command_of(pid)
    return bool(cmd) and "<defunct>" not in cmd and any(Path(t).name == PROGRAM for t in cmd.split()) and str(address_file(job)) in cmd


class Perception:
    """`start(job, running)`, `stop(job)`, `record(job, row)` and `adopt(job, record)` as the service calls them. `program`: the executable (default: apps/perception's own venv's); a test names a
    stub. `keep_frames`: a diagnostic of the service (`outpost-host serve --keep-frames`), not a robot value: the process keeps every frame it sends in `<entry>/perception/frames`. `environ`: the environment the program's allowlisted names (the interpreter's, the system's) are taken from (default this process's)."""

    def __init__(self, program: str | Path | None = None, ready_s: float = READY_S, environ=None, keep_frames: bool = False):
        self.program, self.ready_s, self.environ, self.keep_frames = program, ready_s, environ, keep_frames

    def start(self, job, running) -> dict | None:
        """The row of the perception process this `up` started; None when this entry has none (nothing is started or written); or the failed row (the robot is up all the same)."""
        if not names_perception(job) or running is None or not running.host_json:
            return None
        host = H.parse(running.host_json, job.state / HOST_SOURCE)
        image = K.socket(host, "image") if K.has_truth(host) else None
        if image is None:       # a profile that names perception on a host that can give it no frames: said, never run without it
            return _failed(job, f"the profile names a perception sensor and a {host.kind} host with {'no truth' if not K.has_truth(host) else 'no image socket'} cannot give it frames")
        try:
            return self._start(job, image, getattr(host, "clock_socket", None))
        except Exception as exc:        # a program that is not built, a key file that is not there, a face that does not answer: the robot stays up
            try:
                self.stop(job)
            except Exception:
                pass
            return _failed(job, str(exc))

    def _start(self, job, image: Path, clock: Path | None = None) -> dict:
        program = Path(self.program) if self.program else _repo_path("apps", "perception", ".venv", "bin", PROGRAM)
        gateway = getattr(job.installation, "gateway", None)
        if gateway is None:
            return _off(job, "the installation has no `gateway` block (base_url, key_file, aliases): the perception process has no model to ask (RFC-0055 section 1)")
        alias = model_of(job)
        known = ", ".join(sorted(gateway.aliases))
        if alias is None:
            return _off(job, f"the profile's perception sensor names no `model` (variants.sim.sensors.<id>.model): the gateway block's aliases are {known}, and none is taken for it")
        if alias not in gateway.aliases:
            return _off(job, f"the profile's perception model {alias!r} is not one of the gateway block's aliases ({known}): no other model is asked in its place")
        coords = gateway.aliases[alias]
        look, why_not = look_of(job)
        if why_not:
            job.report(f"nothing names what the camera sees for who watches it: {why_not}")
        self.stop(job)
        address = address_file(job)
        state = job.state / STATE
        state.mkdir(parents=True, exist_ok=True)
        argv = [str(program), "serve", "--profile", str(_profile(job)), "--image-socket", str(image), "--navigator-socket", str(image.with_name(f"{job.robot}-perception.sock")), "--state", str(state), "--address-file", str(address), "--name", job.robot,
                "--gateway-base", gateway.base_url, "--model", alias, "--coords", coords,
                *(["--look-model", look[0], "--look-coords", look[1]] if look else []),
                *(["--clock", str(clock)] if clock else []), *(["--stand-in"] if gateway.stand_in else []), *(["--free"] if alias in gateway.free else []), *(["--keep-frames", str(state / "frames")] if self.keep_frames else [])]
        environ = {**(self.environ if self.environ is not None else os.environ), childenv.VISION_KEY_FILE: str(gateway.key_file)}
        job.report("starting the perception process")
        proc = start_daemon(argv, job.state, _name(job), env=childenv.perception_env(environ), program=str(address), replace_env=True)
        end = time.monotonic() + self.ready_s
        while time.monotonic() < end:
            code = proc.poll()
            if code is not None:
                raise RuntimeError(f"{PROGRAM} exited {code}: {self._line(job)}")
            doc = _read_address(job)
            if doc is not None and doc.get("pid") == proc.pid and _hello(doc["control"]):
                return _row(job, doc)
            time.sleep(0.2)
        raise RuntimeError(f"{PROGRAM} did not answer within {self.ready_s:g} s (its address file {address}): {self._line(job)}")

    @staticmethod
    def _line(job) -> str:
        """The program's own words: its last `outpost-perception:` line, else the end of its log."""
        try:
            lines = [ln.strip() for ln in (job.state / f"{_name(job)}.log").read_text().splitlines() if ln.strip()]
        except OSError:
            return "no log"
        said = [ln for ln in lines if ln.startswith(f"{PROGRAM}:")]
        return (said[-1] if said else " | ".join(lines)[-400:]) or "no output"

    @staticmethod
    def off(row) -> str | None:
        """The reason of an off row (no process was meant to start), or None."""
        return (row.get("reason") or "off") if isinstance(row, dict) and row.get("state") == "off" else None

    @staticmethod
    def failure(row) -> str | None:
        """The reason of a failed row, or None when it runs (or there is none)."""
        return (row.get("reason") or "failed") if isinstance(row, dict) and row.get("state") == "failed" else None

    def record(self, job, row: dict | None = None) -> dict:
        """What up.json keeps so that a later service looks for this process: no address (the address file has it), no secret. A failure is kept as such, so the row survives a restart."""
        reason, off = self.failure(row), self.off(row)
        if off:
            return {"name": job.robot, "off": off}
        return {"name": job.robot, "failed": reason} if reason else {"name": job.robot, "address_file": str(address_file(job))}

    def stop(self, job) -> None:
        """The entry's perception process stopped, whether or not the profile names one now (the pid file says there is one): SIGTERM, SIGKILL after the grace; only a process that is
        outpost-perception for this entry is signalled. Its address file goes with it (a killed one leaves it)."""
        pid_file = job.state / f"{_name(job)}.pid"
        if pid_file.exists():
            try:
                pid = int(pid_file.read_text().strip() or 0)
            except ValueError:
                pid = 0
            if not _is_ours(job, pid):
                pid_file.unlink(missing_ok=True)       # a pid that is somebody else's now: its record goes, the process is not signalled
            elif not terminate(pid_file, str(address_file(job))):
                return
        address_file(job).unlink(missing_ok=True)

    def adopt(self, job, record) -> dict | None:
        """The row of the process an earlier service left running, or None when it is not (still) that process. Nothing is signalled here. A record of a failure adopts the failed row."""
        if isinstance(record, dict) and record.get("failed"):
            return _failed(job, record["failed"])
        if isinstance(record, dict) and record.get("off"):
            return _off(job, record["off"])
        try:
            pid = int((job.state / f"{_name(job)}.pid").read_text().strip() or 0)
        except (OSError, ValueError):
            return None
        doc = _read_address(job)
        if doc is None or doc.get("pid") != pid or not _is_ours(job, pid) or not _hello(doc["control"]):
            return None
        return _row(job, doc)
