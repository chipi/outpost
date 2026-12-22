"""The simulated camera's face as a program the host service starts (VIEWER-PLATFORM-PLAN step 4, ADR-0042 decision 4): `outpost-runner face`, started with
`start_daemon` from the runner's venv, never imported (this library imports nothing of the runner), its pid file `face.pid` and log `face.log` in the entry's folder.

It is started for a robot whose profile, in the simulator's variant, names a sensor page that has a driver (outpost_host.reader.names_a_driver; the registration's temporary `reader`
switch is gone, ADR-0042's amendment of 2026-12-22 (second)): a robot with no such camera has no face of the service's, nothing is started or written, and the referee, or the batch course, serves the camera from a thread as it always did.
Not for a `real` entry (no simulator, no truth), not for an entry whose referee reads no truth (`referee: {truth: false}`: a camera made from the truth would give the
navigator what a real robot could not), and not for a host kind with no camera socket (the LEGO kinds: no face yet) or no truth.

`start` waits for the host's camera socket to answer seam 7's hello (the contract the navigator reads) within `ready_s`, and fails the `up` at once with the program's own
stderr line when it exits first: the referee is started after it and finds the socket. `stop` is by pid file, only for a process that is still `outpost-runner face`; the face
removes its socket when it ends (a killed one leaves it: the next face removes a socket no one answers on). `adopt` is the reader's rule: the pid file's process is still the
face and its socket answers. It takes no simulator lock itself (the `up` that starts it holds it) and holds no truth token."""

from __future__ import annotations

import json
import socket
import time
from pathlib import Path

from outpost_host import host as H
from outpost_host import kinds as K
from outpost_host.drivers import HOST_SOURCE, _repo_path, start_daemon, stop_daemon
from outpost_host.reader import names_a_driver
from outpost_host.simulator import command_of
from runfile.navcontract import CAMERA_CONTRACT

PROGRAM = "outpost-runner face"
NAME = "face"
READY_S = 30.0          # chosen, as the reader's: the program reads its host from the service, builds the camera model and binds one socket


def _hello(path: Path, timeout: float = 3.0) -> bool:
    """Whether something answers seam 7's hello on `path` with the contract the navigator reads."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(timeout)
            s.connect(str(path))
            s.sendall(b'{"jsonrpc": "2.0", "id": 1, "method": "hello", "params": {}}\n')
            return json.loads(s.makefile().readline())["result"]["contract"] == CAMERA_CONTRACT
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _socket_of(job, running) -> Path | None:
    """The camera socket of the host the driver brought up, or None when the host has none or no truth to make a camera from."""
    if running is None or not running.host_json:
        return None
    host = H.parse(running.host_json, job.state / HOST_SOURCE)
    return K.socket(host, "camera") if K.has_truth(host) else None


class Face:
    """`start(job, running)`, `stop(job)`, `record(job)` and `adopt(job, record)` as the service calls them. `program`: the runner's executable (default: libs/runner's own
    venv's `outpost-runner`); a test names a stub. `host_url`: this service's own address, which the face reads its host from (the service sets it once bound, as the referee's)."""

    def __init__(self, program: str | Path | None = None, host_url: str | None = None, ready_s: float = READY_S):
        self.program, self.host_url, self.ready_s = program, host_url, ready_s

    def start(self, job, running) -> dict | None:
        """`{"socket": path}` of the face this entry's `up` started, or None when this entry has none (see the module: nothing is then started or written)."""
        if job.environment == "real" or not names_a_driver(job) or (getattr(job.entry, "referee", None) or {}).get("truth") is False:
            return None
        path = _socket_of(job, running)
        if path is None:
            return None
        if not self.host_url:
            raise RuntimeError("the face reads its simulator host from the service's /environments: the service gave it no URL")
        program = Path(self.program) if self.program else _repo_path("libs", "runner", ".venv", "bin", "outpost-runner")
        job.report("starting the simulated camera's face")
        proc = start_daemon([str(program), "face", "--robot", job.robot, "--host-service", self.host_url], job.state, NAME, program=PROGRAM,
                            env={"OUTPOST_INSTALLATION": str(job.installation.source)})
        end = time.monotonic() + self.ready_s
        while time.monotonic() < end:
            code = proc.poll()
            if code is not None:
                raise RuntimeError(f"{PROGRAM} exited {code}: {self._line(job)}")
            if _hello(path):
                return {"socket": str(path)}
            time.sleep(0.2)
        raise RuntimeError(f"{PROGRAM} did not answer on {path} within {self.ready_s:g} s: {self._line(job)}")

    @staticmethod
    def _line(job) -> str:
        """The face's own words: its last `outpost-runner face:` line, else the end of its log."""
        try:
            lines = [ln.strip() for ln in (job.state / f"{NAME}.log").read_text().splitlines() if ln.strip()]
        except OSError:
            return "no log"
        said = [ln for ln in lines if ln.startswith("outpost-runner face:")]
        return (said[-1] if said else " | ".join(lines)[-400:]) or "no output"

    def stop(self, job) -> None:
        """The entry's face stopped, whether or not the registration switches it on now (the pid file says there is one): SIGTERM, SIGKILL after the grace, only for a
        process that is still `outpost-runner face`."""
        stop_daemon(job.state, NAME, program=PROGRAM)

    def adopt(self, job, record) -> dict | None:
        """The face an earlier service left running, or None when it is not (still) that face: the pid file's process is `outpost-runner face` and its socket answers hello.
        Nothing is signalled here."""
        try:
            pid = int((job.state / f"{NAME}.pid").read_text().strip() or 0)
        except (OSError, ValueError):
            return None
        cmd = command_of(pid)
        path = Path(record.get("socket", "")) if isinstance(record, dict) else None
        if not cmd or "<defunct>" in cmd or PROGRAM not in cmd or not path or not _hello(path):
            return None
        return {"socket": str(path)}
