"""The sensor reader as a program the host service starts (VIEWER-PLATFORM-PLAN step 3; the reader's start contract is libs/sensor/CONTRACT.md, "Started by a host
service"). Programs, never imports: `libs/sensor/.venv/bin/outpost-sensor serve` is started with `start_daemon`, its pid file `outpost-sensor-<robot>.pid` and log
`outpost-sensor-<robot>.log` in the entry's folder, and nothing of `outpost_sensor` is imported (check_boundaries).

TEMPORARY, the operator's decision of 2026-12-18 (option b): only libs/sensor's FAKE device, and only for a robot whose registration says so
(`"reader": {"device": "fake", "temporary": true}`, runfile.registry; off by default, on for no robot of the repository). That switch is not a robot value (AGENTS.md
rule 1): it starts a stand-in. It is replaced by option (a): a robot gets a reader when its profile's `sensors.<id>` names a sensor page with a `driver` (RFC-0043),
the settings then being the profile's and the device the page's, and then this module's `_flag` reads the profile and the registration key goes.

What `up` does with it: starts the reader beside the gate, waits for its address file and its control seam (hello contract 1, `streams.list`, and the `--start` streams
active) within READY_S, and fails the `up` at once, with the reader's own stderr line, when the process exits first. `down` stops it: SIGTERM, then SIGKILL after the
grace, only when the pid file's command line names `outpost-sensor` and this entry's address file (a pid can be reused), and removes the address file a hard kill leaves.
A restarted service adopts a running reader: the pid file's process is still it, its address file names that pid, and its control seam answers hello (`adopt`).
It takes no simulator lock and is given no claim to it."""

from __future__ import annotations

import json
import socket
import time
from pathlib import Path

from outpost_host.drivers import _repo_path, start_daemon
from outpost_host.simulator import command_of, terminate

PROGRAM = "outpost-sensor"
READY_S = 30.0                  # the contract's bound for the address file: chosen there, not measured
CONTRACT = 1
ADDRESS_FILE = "outpost-sensor.address.json"        # in the entry's folder; its path is the token a stop matches the command line by
STATE = "reader"                                    # the reader's own state folder under the entry's: its recordings are `reader/recordings`


def address_file(job) -> Path:
    return job.state / ADDRESS_FILE


def _name(job) -> str:
    return f"{PROGRAM}-{job.robot}"


def _rpc(address: str, method: str, timeout: float = 3.0):
    """One JSON-RPC call to the reader's control seam (a line each way); the result, or None when it does not answer as the reader."""
    host, _, port = address.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": {}}) + "\n").encode())
            return json.loads(s.makefile().readline()).get("result")
    except (OSError, ValueError, AttributeError):
        return None


def _flag(job) -> dict | None:
    """The temporary switch: the robot's registration's `reader` (runfile.registry), None when it has none or is registered by entry point. A registration that is
    malformed is an error, not an off switch."""
    from runfile import registry
    try:
        reg = registry.module(job.robot, job.installation)
    except registry.RegistrationError:
        raise
    except LookupError:
        return None
    return getattr(reg, "READER", None)


def _read_address(job) -> dict | None:
    try:
        doc = json.loads(address_file(job).read_text())
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("contract") == CONTRACT else None


def _sensors(job, doc: dict) -> dict:
    """What the row and /status give for the robot's readers: `{<robot>: {<reader name>: {...}}}`, the reader's addresses, the folder its recordings go to (what the run's
    merge, TruthCopy.add_part, reads a recording from: the service and the runner are on one machine), and its device and contract as its address file states them. One
    reader per robot is all the temporary switch allows; the shape holds several, and the folder here is then per reader."""
    return {job.robot: {doc["name"]: {"name": doc["name"], "ws": doc["ws"], "control": doc["control"], "recordings": doc["recordings"],
                                      "recordings_dir": str(job.state / STATE / "recordings"), "device": doc.get("device"), "contract": doc["contract"]}}}


def _is_reader(job, pid: int) -> bool:
    """Whether `pid` is outpost-sensor started for this entry: a word of its command line is the program (by name: the address file's own name holds the text) and it names this entry's address file."""
    cmd = command_of(pid)
    return bool(cmd) and "<defunct>" not in cmd and any(Path(t).name == PROGRAM for t in cmd.split()) and str(address_file(job)) in cmd


class Reader:
    """`start(job, running)`, `stop(job)`, `record(job)` and `adopt(job, record)` as the service calls them. `program`: the reader's executable (default: libs/sensor's
    own venv's); a test names a stub."""

    def __init__(self, program: str | Path | None = None, ready_s: float = READY_S):
        self.program, self.ready_s = program, ready_s

    def start(self, job, running) -> dict | None:
        """The reader started for this entry, its sensors (see `_sensors`), or None when the robot's registration does not switch it on (nothing is started, nothing
        is written) or the entry is a real robot's (a fake beside the real one would be a lie)."""
        flag = _flag(job) if job.environment != "real" else None
        if flag is None:
            return None
        program = Path(self.program) if self.program else _repo_path("libs", "sensor", ".venv", "bin", PROGRAM)
        self.stop(job)
        address = address_file(job)
        state = job.state / STATE
        state.mkdir(parents=True, exist_ok=True)
        argv = [str(program), "serve", "--device", flag["device"], "--name", job.robot, "--ws-port", "0", "--control-port", "0", "--recordings-port", "0",
                "--state", str(state), "--address-file", str(address)] + (["--start", ",".join(flag["start"])] if flag["start"] else [])
        job.report("starting the temporary fake reader")
        proc = start_daemon(argv, job.state, _name(job), program=str(address))
        end = time.monotonic() + self.ready_s
        while time.monotonic() < end:
            code = proc.poll()
            if code is not None:
                raise RuntimeError(f"{PROGRAM} exited {code}: {self._line(job)}")
            doc = _read_address(job)
            if doc is not None and doc.get("pid") == proc.pid and self._ready(doc, flag["start"]):
                return _sensors(job, doc)
            time.sleep(0.2)
        raise RuntimeError(f"{PROGRAM} did not answer within {self.ready_s:g} s (its address file {address}): {self._line(job)}")

    @staticmethod
    def _ready(doc: dict, start: list) -> bool:
        """The control seam answers: hello gives contract 1 and `streams.list` answers, with every `--start` stream active."""
        hello = _rpc(doc["control"], "hello")
        if not (isinstance(hello, dict) and hello.get("protocol") == PROGRAM and hello.get("contract") == CONTRACT):
            return False
        listed = _rpc(doc["control"], "streams.list")
        return isinstance(listed, dict) and set(start) <= set(listed.get("active") or [])

    @staticmethod
    def _line(job) -> str:
        """The reader's own words: its last `outpost-sensor:` line on stderr (the log has stderr and stdout together), else the end of the log."""
        try:
            lines = [ln.strip() for ln in (job.state / f"{_name(job)}.log").read_text().splitlines() if ln.strip()]
        except OSError:
            return "no log"
        said = [ln for ln in lines if ln.startswith(f"{PROGRAM}:")]
        return (said[-1] if said else " | ".join(lines)[-400:]) or "no output"

    def record(self, job) -> dict:
        """What up.json keeps so that a later service looks for this reader: no address (the address file has them), no secret."""
        return {"name": job.robot, "address_file": str(address_file(job))}

    def stop(self, job) -> None:
        """The entry's reader stopped, whether or not the registration switches it on now (the pid file says there is one): SIGTERM, SIGKILL after the grace, reaped; only
        a process that is outpost-sensor for this entry is signalled. Its address file goes with it (a killed reader leaves it); a reader that would not go keeps it."""
        pid_file = job.state / f"{_name(job)}.pid"
        if pid_file.exists():
            try:
                pid = int(pid_file.read_text().strip() or 0)
            except ValueError:
                pid = 0
            if not _is_reader(job, pid):
                pid_file.unlink(missing_ok=True)       # a pid that is somebody else's now: its record goes, the process is not signalled
            elif not terminate(pid_file, str(address_file(job))):
                return
        address_file(job).unlink(missing_ok=True)

    def adopt(self, job, record) -> dict | None:
        """The sensors of the reader an earlier service left running, or None when it is not (still) that reader: the pid file's process is outpost-sensor for this
        entry, its address file names the same pid, and its control seam answers hello. Nothing is signalled here."""
        try:
            pid = int((job.state / f"{_name(job)}.pid").read_text().strip() or 0)
        except (OSError, ValueError):
            return None
        doc = _read_address(job)
        if doc is None or doc.get("pid") != pid or not _is_reader(job, pid):
            return None
        hello = _rpc(doc["control"], "hello")
        if not (isinstance(hello, dict) and hello.get("protocol") == PROGRAM and hello.get("contract") == CONTRACT):
            return None
        return _sensors(job, doc)
