"""The mapping process the referee runs beside a navigator that draws its own map (RFC-0069 step 4, section 5): `apps/mapping`'s `outpost-mapping serve`, with the Rust mapper behind it.

    cmd = mapperproc.command(profile, variant, robot_socket, view_socket, socket, sensor)
    mapper = mapperproc.Mapper(cmd, socket, log, env).start()         # MapperRefused, with its own last line, when it cannot start
    mapper.record()          # what the run says it was drawn by: the program, its version, the mapper's command and checksum
    mapper.stop()

It is the referee's: started just before the navigator and stopped just after it. It is given the robot's socket (the odometry) and the view socket, and the profile; never the truth's address, the scene file or the image
socket, and only the environment names `navigator_env` allows (ADR-0022). The referee counts its connections to the truth as it does the navigator's (`GoalWatch._count_mapping`). Its output goes to a log of the referee's,
and a start that fails is refused with that log's last line.
"""

from __future__ import annotations

import hashlib
import subprocess
import time
from pathlib import Path

from outpost_runner.rpc import Rpc
from runfile.parentwatch import STARTER_ENV, of_this_process

REPO = Path(__file__).resolve().parents[4]
PROGRAM = REPO / "apps" / "mapping" / ".venv" / "bin" / "outpost-mapping"
MAPPER = REPO / "libs" / "slam" / "maploc" / "target" / "release" / "maploc"
READY_S = 60.0          # chosen: the program waits up to 30 s for the first view when the profile cannot stand in for one, and the simulator's view socket binds after the host service started the robot


class MapperRefused(RuntimeError):
    """The mapping process could not start; the message is its own last line."""


def command(profile, variant: str, robot_socket, view_socket, socket, sensor: str | None = None, keep=None) -> list:
    """The program's command line, with only what the process needs: the profile, the two sockets it reads, the one it serves, the mapper's command, and this process's pid and start time: it ends when
    this one does, a referee that is killed stops nothing."""
    return [str(PROGRAM), "serve", "--profile", str(profile), "--variant", variant, "--robot-socket", str(robot_socket), "--view-socket", str(view_socket), "--socket", str(socket),
            *(["--ends-with", mine] if (mine := of_this_process().get(STARTER_ENV)) else []), *(["--sensor", sensor] if sensor else []), *(["--keep", str(keep)] if keep else []), "--mapper", str(MAPPER)]


def checksum(path: Path) -> str | None:
    try:
        return "sha256:" + hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


class Mapper:
    def __init__(self, cmd: list, socket, log: Path, env: dict, ready_s: float | None = None):
        self.cmd, self.socket, self.log, self.env = list(cmd), Path(socket), Path(log), env
        self.ready_s = READY_S if ready_s is None else ready_s
        self.proc = None
        self.hello: dict = {}
        self._from = 0

    @property
    def pid(self) -> int | None:
        return self.proc.pid if self.proc is not None else None

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def last_line(self) -> str:
        """The last line the process wrote in this start, its own words; empty when it wrote none."""
        try:
            with open(self.log, "rb") as f:
                f.seek(self._from)
                lines = [ln.strip() for ln in f.read().decode("utf-8", "replace").splitlines() if ln.strip()]
        except OSError:
            return ""
        return lines[-1] if lines else ""

    def start(self) -> "Mapper":
        self.log.parent.mkdir(parents=True, exist_ok=True)
        self._from = self.log.stat().st_size if self.log.exists() else 0
        self.socket.unlink(missing_ok=True)
        try:
            with open(self.log, "ab") as out:
                self.proc = subprocess.Popen(self.cmd, stdout=out, stderr=subprocess.STDOUT, env=self.env, start_new_session=True)
        except OSError as exc:
            raise MapperRefused(f"{self.cmd[0]}: {exc}") from None
        end = time.monotonic() + self.ready_s
        while True:
            if self.proc.poll() is not None:
                raise MapperRefused(self.last_line() or f"the mapping process ended with exit {self.proc.returncode} and said nothing")
            if self.socket.exists():
                try:
                    rpc = Rpc(self.socket, timeout=5.0)
                    try:
                        self.hello = rpc.call("hello")
                    finally:
                        rpc.close()
                    return self
                except Exception:       # noqa: BLE001 - bound but not answering yet, or gone: the loop looks at the process again
                    pass
            if time.monotonic() > end:
                why = self.last_line() or f"the mapping process did not answer on {self.socket} within {self.ready_s:g} s"
                self.stop()
                raise MapperRefused(why)
            time.sleep(0.1)

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(5)
        self.socket.unlink(missing_ok=True)

    def record(self) -> dict:
        """What a run says it was drawn by: the program and its version (its own `hello`), and the mapper behind it by its command and checksum."""
        return {"program": str(PROGRAM), "version": self.hello.get("version"), "contract": self.hello.get("contract"),
                "mapper": {"command": str(MAPPER), "sha256": checksum(MAPPER)}}
