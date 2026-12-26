"""The simulated depth camera's image face as a program the host service starts (RFC-0039's revision of 2026-12-25, R5; RFC-0053 4.3): `outpost-runner image-face`, started with
`start_daemon` from the runner's venv, never imported, its pid file `image-face.pid` and log `image-face.log` in the entry's folder. It is the second program beside `outpost_host.face`
(the duck's camera, seam 7), never a replacement for it: the two differ in socket, in what they serve and in the condition that starts them, and `Face.stop` and `Face.adopt` identify
the program by name, so they never touch this one.

It is started for a simulated entry whose profile declares a depth camera with `source: "image"` (`outpost_host.drivers.declares_image`), on a host that has an `image` socket
(the host the driver described with `image: true`) and a truth to render from. `names_a_driver` is not its condition: the OAK and the RPLIDAR are both sensor pages with a driver, so
it is true for every kit variant, and the camera face would then be started where the host has no `camera` socket. Not for a `real` entry, and not for an entry whose referee reads no
truth (`referee: {truth: false}`).

`start` waits for `hello` on the image socket (`methods: ["camera.image"]`, the contract `runfile.navcontract.CAMERA_CONTRACT` says) within `ready_s`, then asks for one frame and wants
an `answer`: a hello says the program is there, not that the gate can render (a GL context that cannot be made would show only at the first frame). It fails the `up` at once with the
program's own stderr line when it exits first. **A face that fails fails the `up`, and the robot is taken down with it** (the service's cleanup): a robot whose profile declares a depth
camera has asked for one, and a bring-up that leaves it blind would look like a working robot to a perception process that depends on it (RFC-0053 4.4; the review of 2026-12-26). The program holds the truth token (it renders through the gate's truth read, which only the referee and this program have): the
service gives it by environment, as it gives the referee's. `stop` is by pid file, only for a process that is still `outpost-runner image-face`; `adopt` is the face's rule: the pid
file's process is still the image face and its socket answers. It takes no simulator lock itself (the `up` that starts it holds it)."""

from __future__ import annotations

import json
import socket
import time
from pathlib import Path

from outpost_host import host as H
from outpost_host import kinds as K
from outpost_host.drivers import HOST_SOURCE, _profile, _referee_version_args, _repo_path, declares_image, start_daemon, stop_daemon
from outpost_host.mujoco import TOKEN_ENV
from outpost_host.simulator import command_of
from runfile.navcontract import CAMERA_CONTRACT

PROGRAM = "outpost-runner image-face"
NAME = "image-face"
READY_S = 30.0          # chosen, as the face's: the program reads its host from the service, the profile, and binds one socket


def _hello(path: Path, timeout: float = 3.0) -> bool:
    """Whether something answers `hello` on `path` as the image face does: the camera contract the clients read, and the one method `camera.image`."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(timeout)
            s.connect(str(path))
            s.sendall(b'{"jsonrpc": "2.0", "id": 1, "method": "hello", "params": {}}\n')
            result = json.loads(s.makefile().readline())["result"]
            return result["contract"] == CAMERA_CONTRACT and result["methods"] == ["camera.image"]
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _first_frame(path: Path, timeout: float = 60.0) -> str | None:
    """None when the face answers one `camera.image` with `status: "answer"`, else why not (the face's own `unavailable` reason, or what went wrong asking)."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(timeout)
            s.connect(str(path))
            s.sendall(b'{"jsonrpc": "2.0", "id": 2, "method": "camera.image", "params": {}}\n')
            result = json.loads(s.makefile().readline())["result"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return f"asking for a frame: {type(exc).__name__}: {exc}"
    return None if result.get("status") == "answer" else f"a first camera.image was {result.get('status')!r}, reason {result.get('reason')!r}"


def _socket_of(job, running) -> Path | None:
    """The image socket of the host the driver brought up, or None when the host has none or no truth to render from."""
    if running is None or not running.host_json:
        return None
    host = H.parse(running.host_json, job.state / HOST_SOURCE)
    return K.socket(host, "image") if K.has_truth(host) else None


class ImageFace:
    """`start(job, running)`, `stop(job)`, `adopt(job, record)` as the service calls them, like `outpost_host.face.Face`. `program`: the runner's executable (default: libs/runner's
    own venv's `outpost-runner`); a test names a stub. `host_url`: this service's own address, which the face reads its host from (the service sets it once bound)."""

    def __init__(self, program: str | Path | None = None, host_url: str | None = None, ready_s: float = READY_S):
        self.program, self.host_url, self.ready_s = program, host_url, ready_s

    def start(self, job, running) -> dict | None:
        """`{"socket": path}` of the image face this entry's `up` started, or None when this entry has none (see the module: nothing is then started or written)."""
        if job.environment == "real" or (getattr(job.entry, "referee", None) or {}).get("truth") is False:
            return None
        path = _socket_of(job, running)
        if path is None or not declares_image(_profile(job)):
            return None
        if not self.host_url:
            raise RuntimeError("the image face reads its simulator host from the service's /environments: the service gave it no URL")
        program = Path(self.program) if self.program else _repo_path("libs", "runner", ".venv", "bin", "outpost-runner")
        job.report("starting the simulated depth camera's image face")
        proc = start_daemon([str(program), "image-face", "--robot", job.robot, "--host-service", self.host_url, *_referee_version_args(job)], job.state, NAME, program=PROGRAM,
                            env={"OUTPOST_INSTALLATION": str(job.installation.source), **({TOKEN_ENV: running.truth_token} if running.truth_token else {})})
        end = time.monotonic() + self.ready_s
        while time.monotonic() < end:
            code = proc.poll()
            if code is not None:
                raise RuntimeError(f"{PROGRAM} exited {code}: {self._line(job)}")
            if _hello(path):
                why = _first_frame(path)
                if why is not None:
                    self.stop(job)
                    raise RuntimeError(f"{PROGRAM} answered hello on {path} but gives no frame: {why}")
                return {"socket": str(path)}
            time.sleep(0.2)
        raise RuntimeError(f"{PROGRAM} did not answer on {path} within {self.ready_s:g} s: {self._line(job)}")

    @staticmethod
    def _line(job) -> str:
        """The program's own words: its last `outpost-runner image-face:` line, else the end of its log."""
        try:
            lines = [ln.strip() for ln in (job.state / f"{NAME}.log").read_text().splitlines() if ln.strip()]
        except OSError:
            return "no log"
        said = [ln for ln in lines if ln.startswith("outpost-runner image-face:")]
        return (said[-1] if said else " | ".join(lines)[-400:]) or "no output"

    def stop(self, job) -> None:
        """The entry's image face stopped (the pid file says there is one): SIGTERM, SIGKILL after the grace, only for a process that is still `outpost-runner image-face`."""
        stop_daemon(job.state, NAME, program=PROGRAM)

    def adopt(self, job, record) -> dict | None:
        """The image face an earlier service left running, or None when it is not (still) that face: the pid file's process is `outpost-runner image-face` and its socket answers
        hello. Nothing is signalled here."""
        try:
            pid = int((job.state / f"{NAME}.pid").read_text().strip() or 0)
        except (OSError, ValueError):
            return None
        cmd = command_of(pid)
        path = Path(record.get("socket", "")) if isinstance(record, dict) else None
        if not cmd or "<defunct>" in cmd or PROGRAM not in cmd or not path or not _hello(path):
            return None
        return {"socket": str(path)}
