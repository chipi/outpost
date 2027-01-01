"""A host service of an evaluation's own, for one arm (RFC-0045 Amendment 1, decision 2): `outpost-host serve` started from the arm's checkout, on a free loopback port, over an
installation written for the evaluation (an entry for each robot and environment of the dataset, `host` the private URL, the registrations the arm's own), its working folder
on a tmpfs (runfile.scratch). The operator's service on 127.0.0.1:8050 is never used: the host service runs its own checkout's code (`REPO` in outpost_host.drivers), so an
arm in another checkout needs a service of its own.

    with PrivateHost(arm, [("nxt-shooterbot", "mujoco")], data) as host:
        host.url, host.installation       # the one URL and the one installation file the evaluation hands to everything it starts
        host.env()                        # the environment of a program the evaluation starts: OUTPOST_INSTALLATION is this installation
    # leaving the block takes every robot down through the service, then stops the service (by the pid captured at its start), then checks nothing of it is left

A robot that does not go down is said, loudly, and its scratch folder is kept: stopping the service under a robot leaves the robot's programs running (OPEN-ITEMS, the
test stack of 2026-12-16)."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from outpost_runner.placement import HostService, Refused
from runfile import childenv, parentwatch
from runfile.scratch import free_port, scratch_root

SOCKET_PATH_MAX = 107          # a Unix socket's path is at most 107 bytes
UP_S = 60.0                    # the service answering
DOWN_S = 120.0
STOP_S = 30.0
POLLEN_DIR_ENV = "OUTPOST_POLLEN_DIR"
SPAWN = {"pollen": [0.0, 0.0, 0.0], "mujoco": [0.0, 2.3, 1.5708]}      # a robot's standing place when brought up: Pollen's duck at its dock, the LEGO robots at the apartment's (0, 2.3)
SCENE = "scenes/apartment/scene.json"


def up_scene(arm: Path, environment: str) -> dict:
    """The world an evaluation brings a robot up in: the arm's own apartment, sent by content with its `start` for this environment. An installation entry names
    no world (RFC-0048), and the content's single `start` is read alike by an arm from before RFC-0048 (its drivers' content start) and after (the alias of `starts`),
    so every arm stands the robot at SPAWN in the same world."""
    scene = json.loads((Path(arm) / SCENE).read_text())
    scene.pop("starts", None)
    return {**scene, "start": SPAWN[environment]}


class HostError(RuntimeError):
    """The private service did not come up, or something of it is left: the message says what."""


def pollen_settings() -> dict:
    """Pollen's checkouts for the installation's `simulators.pollen`: the folder $OUTPOST_POLLEN_DIR names (else ~/pollen, where `outpost-host setup` puts them)."""
    named = os.environ.get(POLLEN_DIR_ENV)
    root = Path(named).expanduser() if named else Path.home() / "pollen"
    missing = [n for n in ("microduck", "microduck_rl") if not (root / n).is_dir()]
    if missing:
        raise HostError(f"the duck needs Pollen's checkouts: {root} has no {', '.join(missing)}; set {POLLEN_DIR_ENV} to the folder that holds them")
    return {"microduck": str(root / "microduck"), "microduck_rl": str(root / "microduck_rl"), "cargo_bin": str(Path("~/.cargo/bin").expanduser())}


def installation_for(arm: Path, pairs: list, url: str, tmp: Path, data: Path, pollen: dict | None = None, models: Path | None = None) -> dict:
    """The evaluation's installation: one entry per (robot, environment), every `host` the private `url`, each robot registered from the arm's own folder; the state and the
    index under `tmp`, the runs under `data`. Nothing of the operator's installation is in it but `models`, its folder of learned models when it names one outside the data
    folder: a profile names a model by its checksum, and the arm's navigator finds the file there (without the key it is <data>/models)."""
    state = tmp / "state"
    return {"installation": 1, "data": str(data), "index": str(state / "index.sqlite"), "state": str(state), **({"models": str(models)} if models else {}),
            **({"simulators": {"pollen": pollen}} if pollen else {}),
            "environments": [{"robot": r, "environment": e, "host": url} for r, e in pairs],
            "robots": {r: {"registration": str(Path(arm) / "robots" / r / "registration.json")} for r in sorted({r for r, _ in pairs})}}


def service_argv(arm: Path, bind: str) -> list:
    return ["uv", "run", "--frozen", "--project", str(Path(arm) / "libs" / "simhost"), "outpost-host", "serve", "--bind", bind]


def program_env(log=None) -> dict:
    """This process's environment for a program it starts, by the allowlist of runfile.childenv (the one rule of the navigator's, RFC-0053 Q12): without the Python environment it runs in,
    without a token of the operator's host service, and without any other name nobody listed. `log`, an open file, gets one line naming what was left out (names, never values)."""
    return childenv.service_env(os.environ, log)


def processes_with(needle: str, ignore: tuple = ()) -> list:
    """(pid, command line) of every process whose command line holds `needle` (a folder only the evaluation's programs were given), outside `ignore`: what a stopped stack left."""
    found = []
    for p in Path("/proc").iterdir():
        if not p.name.isdigit() or int(p.name) in ignore or int(p.name) == os.getpid():
            continue
        try:
            cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
        except OSError:
            continue
        if needle in cmd:
            found.append((int(p.name), cmd))
    return found


class PrivateHost:
    def __init__(self, arm: Path, pairs: list, data: Path, prefix: str = "ps-", argv=service_argv, keep: bool = False, models: Path | None = None, gateway: dict | None = None):
        """`gateway`: the installation's block of that name, for a robot whose profile names a vision model; None: its perception process is off."""
        self.gateway = gateway
        self.arm, self.pairs, self.data, self.prefix, self.argv, self.keep, self.models = Path(arm), list(pairs), Path(data), prefix, argv, keep, models
        self.tmp: Path | None = None
        self.url = ""
        self.installation: Path | None = None
        self.proc: subprocess.Popen | None = None
        self.leaked: list = []

    def urls(self) -> set:
        """Every URL the evaluation uses to reach a host service: the one."""
        return {self.url}

    def env(self, log=None) -> dict:
        return dict(program_env(log), OUTPOST_INSTALLATION=str(self.installation))

    def __enter__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix=self.prefix, dir=scratch_root()))
        try:
            port = free_port()
            self.url = f"http://127.0.0.1:{port}"
            longest = max(len(str(self.tmp / "state" / "host" / f"{r}-{e}" / f"{r}-tof.sock")) for r, e in self.pairs)
            if longest > SOCKET_PATH_MAX:
                raise HostError(f"the robots' sockets would have paths up to {longest} bytes, over the {SOCKET_PATH_MAX} a Unix socket allows: use a shorter TMPDIR or OUTPOST_SCRATCH")
            (self.tmp / "state").mkdir()
            (self.tmp / "service-data").mkdir()
            (self.tmp / "gate-data").mkdir()
            self.installation = self.tmp / "installation.json"
            self.installation.write_text(json.dumps({**({"gateway": self.gateway} if self.gateway else {}), **installation_for(self.arm, self.pairs, self.url, self.tmp, self.data,
                                                                     pollen_settings() if any(e == "pollen" for _, e in self.pairs) else None, self.models)}, indent=1))
            # nxt-web, a program the service starts, records into $OBSERVATORY_DATA and keeps its settings under $OUTPOST_GATE_DATA: in this folder, never the checkout's or the operator's
            log = open(self.tmp / "host.log", "w")
            env = dict(self.env(log), OBSERVATORY_DATA=str(self.tmp / "service-data"), OUTPOST_GATE_DATA=str(self.tmp / "gate-data"), **parentwatch.of_this_process())
            self.proc = subprocess.Popen(self.argv(self.arm, self.url.removeprefix("http://")),
                                         env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True, cwd=self.arm)
            self._wait_up()
        except BaseException:
            self._stop()
            self._remove()
            raise
        return self

    def _wait_up(self) -> None:
        end = time.monotonic() + UP_S
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                raise HostError(f"the private host service ended (exit {self.proc.returncode}): {self.log_tail()}")
            try:
                with urllib.request.urlopen(self.url + "/environments", timeout=2) as r:
                    rows = json.loads(r.read()).get("environments", [])
                if sorted((x.get("robot"), x.get("environment")) for x in rows) == sorted(self.pairs):
                    return
                raise HostError(f"the service at {self.url} lists {[(x.get('robot'), x.get('environment')) for x in rows]}, not this evaluation's {self.pairs}: it is not the service this evaluation started")
            except HostError:
                raise
            except (OSError, ValueError):
                time.sleep(0.5)
        raise HostError(f"the private host service did not answer in {UP_S:g} s: {self.log_tail()}")

    def log_tail(self, n: int = 400) -> str:
        f = self.tmp / "host.log" if self.tmp else None
        return f.read_text()[-n:].strip().replace("\n", " | ") if f and f.is_file() else ""

    def take_down(self) -> list:
        """Every robot of the evaluation down, through the service; the robots still not down (their names), after a forced attempt."""
        svc = HostService(self.url, "")
        left = []
        for robot in sorted({r for r, _ in self.pairs}):
            for force in (False, True):
                try:
                    if svc.status(robot).get("state") != "down":
                        svc.down(robot, force=force)
                        svc.wait(robot, DOWN_S)
                except Refused as exc:
                    print(f"private host: taking {robot} down: {exc}", flush=True)
                try:
                    if svc.status(robot).get("state") == "down":
                        break
                except Refused:
                    pass
            else:
                left.append(robot)
        return left

    def _stop(self) -> None:
        """The service's process group, by the pid captured at its start: SIGTERM, then SIGKILL when it does not end."""
        p = self.proc
        if p is None:
            return
        try:
            os.killpg(p.pid, signal.SIGTERM)
            p.wait(STOP_S)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait(STOP_S)
        except OSError:
            pass

    def _remove(self) -> None:
        if self.tmp is not None and not self.keep:
            shutil.rmtree(self.tmp, True)

    def __exit__(self, *exc):
        left = self.take_down() if self.proc is not None and self.proc.poll() is None else []
        self._stop()
        mine = processes_with(str(self.tmp)) if self.tmp is not None else []
        self.leaked = mine
        if left or mine:
            print(f"PRIVATE HOST: robots not taken down: {left}; processes left holding {self.tmp}: {mine}; the folder is kept", flush=True)
        else:
            self._remove()
        return False
