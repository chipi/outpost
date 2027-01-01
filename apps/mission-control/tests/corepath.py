"""The core path for tests (ADR-0040 decision 7, C6 of docs/wip/CORE-PATH-PLAN.md): a robot in an environment, brought up as an operator brings it up, driven through
Mission Control's HTTP API, its runs read through the Observatory's API. Shared by test_core_path.py and the simulator sessions (sim_duck.py, sim_nxt.py, ...).

    stack = Stack("nxt-shooterbot", "mujoco")
    with stack:                      # a scratch installation; `outpost-host serve`, `observatory serve` and `mission-control serve` started as programs
        stack.bring_up()             # Mission Control's choice of the environment: it asks the host service for /up, and waits for `up`
        stack.api("POST", "/goal-runs", {...})
    # leaving the block takes the robot down and stops the three programs

It imports none of outpost_host, outpost_runner, outpost_connect, duck or outpost_brick, nor does a test that uses it: nothing here starts a gate, a connector, a referee or a
simulator, and no host file is written. What a test needs of the simulator it reads from the addresses the host service's /environments gives (`env_row()`, `truth()`): an
HTTP truth for the LEGO robots, the body server's own for Pollen's duck."""

import ast
import json
import math
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from common import check, failures
from runfile import childenv, parentwatch
from runfile.scratch import SCRATCH_CANDIDATES, SCRATCH_ENV, SCRATCH_MIN_BYTES, SCRATCH_MIN_INODES, _fstype, free_port, scratch_root  # noqa: F401 - moved to runfile.scratch (a pass shares it); the tests name them here

REPO = Path(__file__).resolve().parents[3]
FORBIDDEN_IMPORTS = ("outpost_host", "outpost_runner", "outpost_connect", "duck", "outpost_brick", "simhost", "labrunner", "mission_control")
API = "/api/v1"
SCENE = "scenes/apartment/scene.json"
WORLD = "apartment"         # the world a simulated robot is brought up in, chosen at bring-up as on Mission Control's card (RFC-0048); SCENE is its file
UP_WITHIN_S = 180
DOWN_WITHIN_S = 60
SOCKET_PATH_MAX = 107
ENDED = ("reached", "failed", "cancelled", "stopped", "timeout", "refused", "aborted", "done", "interrupted", "not_found", "stalled", "stopped_by_guardrail")


class Stop(Exception):
    """A stage cannot proceed: the session ends here, with the reason."""


def call(method: str, url: str, body=None, timeout=15.0):
    """(status, json) of one HTTP call; status None when the call did not connect."""
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, {"raw": raw.decode(errors="replace")[:200]}
    except (OSError, ValueError) as exc:
        return None, {"error": f"{type(exc).__name__}: {exc}"}


def wait_for(cond, seconds, every=0.5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(every)
    return None


def stands_still(truth, seconds=0.6) -> bool:
    """One look: the truth pose (x, y, yaw) is the same `seconds` apart."""
    a = truth()
    time.sleep(seconds)
    b = truth()
    return math.dist(a[:2], b[:2]) < 1e-3 and abs(a[2] - b[2]) < 1e-3


def wait_still(truth, timeout=10.0, seconds=0.3) -> bool:
    """The robot comes to rest within `timeout`. A stop that lands late (the tracks coast, the gate was not scheduled) is still a stop; one
    that never lands fails after the bound."""
    return bool(wait_for(lambda: stands_still(truth, seconds), timeout, 0.1))


def imports_of(path: Path) -> set:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


def check_imports(*paths: Path) -> None:
    """Stage 1's check: the test and this module import nothing that assembles a stack."""
    for path in paths:
        bad = imports_of(path) & set(FORBIDDEN_IMPORTS)
        check(f"1. {path.name} imports none of {', '.join(FORBIDDEN_IMPORTS)}", not bad, sorted(bad))
        if bad:
            raise Stop(f"{path.name} assembles its own stack")


def pollen_settings() -> dict:
    """Pollen's checkouts for the installation's `simulators.pollen` (C3), from this test's own source: the folder `OUTPOST_POLLEN_DIR` names (else `~/pollen`, where
    `outpost-host setup` puts them), holding `microduck` and `microduck_rl` at the commits of robots/duck/sim/pollen-pins.json. Never the operator's host file."""
    named = os.environ.get("OUTPOST_POLLEN_DIR")
    root = Path(named).expanduser() if named else Path.home() / "pollen"
    missing = [n for n in ("microduck", "microduck_rl") if not (root / n).is_dir()]
    if missing:
        raise Stop(f"the duck needs Pollen's checkouts for the installation's simulators.pollen: {root} has no {', '.join(missing)}; set OUTPOST_POLLEN_DIR to the folder "
                   f"that holds them (outpost-host setup clones them at the pins in robots/duck/sim/pollen-pins.json)")
    return {"microduck": str(root / "microduck"), "microduck_rl": str(root / "microduck_rl"), "cargo_bin": str(Path("~/.cargo/bin").expanduser())}


TAKEOVER = ["operator-laptop"]      # the test installation policy: the laptop may take the lock; the entry gives it to the gate at up


def entry_for(robot: str, environment: str, host: str, **over) -> dict:
    """The installation's entry for `robot` in `environment`: no world and no start (RFC-0048), which the bring-up names (WORLD) and the world's `starts` give."""
    if environment == "real":       # the robot stands where the operator put it (ADR-0040 decision 3)
        return {"robot": robot, "environment": environment, "host": host, **over}
    return {"robot": robot, "environment": environment, "host": host, "takeover": TAKEOVER, **over}


def world_start(robot: str) -> tuple:
    """Where `robot` starts in WORLD: the scene's `starts` (Pollen's duck at its dock, the origin; the LEGO robots at the apartment's (0, 2.3))."""
    from runfile import scenefile
    return tuple(scenefile.start_of(json.loads((REPO / SCENE).read_text()), robot) or (0.0, 0.0, 0.0))


def body_pose(address: tuple) -> tuple:
    """(x, y, yaw) from Pollen's body server at (host, port): a hello and a read, newline JSON."""
    with socket.create_connection(address, timeout=5) as s:
        f = s.makefile("rw")
        for req in ({"op": "hello", "protocol": 1, "joints": 15}, {"op": "read"}):
            f.write(json.dumps(req) + "\n")
            f.flush()
            r = json.loads(f.readline())
    w, x, y, z = r["imu"]["quat"]
    return (r["trunk"][0], r["trunk"][1], math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))


def pose(p) -> dict:
    """Mission Control's goal API takes a start pose as {x, y, yaw} (RFC-0036, goals.start_pose; a list is a 422 there), the host service's as [x, y, yaw]."""
    return dict(zip(("x", "y", "yaw"), p))


def program_env() -> dict:
    """This process's environment for the programs it starts: the allowlist of runfile.childenv (RFC-0053 Q12), so no key of the operator's reaches them, and without the Python environment the
    test itself runs in (a page test runs in the Observatory's, with Mission Control's source on PYTHONPATH), which would reach into each program's own `uv run` environment."""
    return childenv.service_env(os.environ)


def start_host_service(installation: Path, bind: str, log: Path, env: dict | None = None) -> subprocess.Popen:
    """`outpost-host serve` over `installation`, as an operator runs it (its own process group: `stop_service` ends it). The one place a test starts a host service."""
    return subprocess.Popen(["uv", "run", "--frozen", "--project", str(REPO / "libs" / "simhost"), "outpost-host", "serve", "--bind", bind],
                            env=dict(env if env is not None else program_env(), OUTPOST_INSTALLATION=str(installation), **parentwatch.of_this_process()), stdout=open(log, "w"), stderr=subprocess.STDOUT,
                            start_new_session=True)


def stop_service(proc: subprocess.Popen, term_s: float = 30.0) -> None:
    """The service's process group stopped by the pid captured at its start: SIGTERM, then SIGKILL when it does not end."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(term_s)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass



class Stack:
    """The programs an operator starts, over a scratch installation. `robots`: the installation's `robots` block beyond the registration (variant, profile, ...);
    `top`: more top-level keys; `entry`: more keys of the environment entry."""

    def __init__(self, robot: str, environment: str, *, robots: dict | None = None, top: dict | None = None, entry: dict | None = None, keep: bool = False,
                 mc_args: list | None = None, prefix: str = "cp-", seed_profile: Path | None = None):
        self.robot, self.environment, self.keep = robot, environment, keep
        self.extra_robot, self.top, self.entry_extra, self.mc_args, self.prefix = robots or {}, top or {}, entry or {}, mc_args or [], prefix
        self.seed_profile, self.store = seed_profile, None     # a profile to seed the robot's version store with (version 1), as an operator's machine has one
        self.procs: list = []
        self.tmp: Path | None = None
        self.mc = self.obs = ""
        self.spawn: tuple = ()
        self.last_place: tuple | None = None        # (status, body) of the last `place`, for a test that says why it failed
        self.state: Path | None = None

    # ---- the programs -----------------------------------------------------------------------------------------------------------------------------
    def __enter__(self):
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))     # a terminated test still stops its programs (the `with` unwinds)
        root = scratch_root()
        self.tmp = Path(tempfile.mkdtemp(prefix=self.prefix, dir=root))
        print(f"core path: {self.robot} on {self.environment}, working in {self.tmp}", flush=True)
        self.mc, self.obs = f"http://127.0.0.1:{free_port()}", f"http://127.0.0.1:{free_port()}"
        # never the default 127.0.0.1:8050: that is the operator's host service (W10), and a stack started there drove the operator's robot
        self.host_url = f"http://127.0.0.1:{free_port()}"
        longest = len(str(self.tmp / "state" / "host" / f"{self.robot}-{self.environment}" / f"{self.robot}-tof.sock"))
        if longest > SOCKET_PATH_MAX:        # a Unix socket's path is at most 107 bytes: the connector would die at start with a traceback that does not say so
            shutil.rmtree(self.tmp, True)
            raise Stop(f"the robot's sockets would have paths up to {longest} bytes, over the {SOCKET_PATH_MAX} a Unix socket allows: use a shorter prefix or a shorter TMPDIR")
        try:
            self._inputs()
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def take_down(self) -> bool:
        """The robot down through this stack's own host service, before the service is stopped: a service killed mid-takedown leaves the robot's programs running (they
        have process groups of their own, 2026-12-16). True when /status says `down` (or the service has nothing up) within DOWN_WITHIN_S, the last try forced."""
        def state():
            st, body = self.host("GET", "/status")
            return None if st is None else (body.get("robots", {}).get(self.robot) or {}).get("state", "down")

        if self.procs and self.procs[0].poll() is None and state() not in (None, "down"):
            for force in (False, True):
                self.host("POST", "/down", {"robot": self.robot, **({"force": True} if force else {})})
                if wait_for(lambda: state() in (None, "down"), DOWN_WITHIN_S, 1.0):
                    break
        return state() in (None, "down")

    def leftovers(self) -> dict:
        """pid -> command line of every live process still holding the scratch folder in its command line or environment (what a stopped stack left)."""
        found, needle = {}, str(self.tmp).encode()
        for p in Path("/proc").iterdir():
            if not p.name.isdigit() or int(p.name) == os.getpid():
                continue
            try:
                cmd = (p / "cmdline").read_bytes()
                if needle in cmd + (p / "environ").read_bytes() and (p / "stat").read_text().rsplit(")", 1)[1].split()[0] != "Z":
                    found[int(p.name)] = cmd.replace(b"\0", b" ").decode(errors="replace").strip()[-90:]
            except OSError:
                continue
        return found

    def __exit__(self, *exc):
        down = self.take_down() if self.tmp is not None else True
        if not down:
            print(f"core path: {self.robot} did not go down through its host service; the programs are stopped below", flush=True)
        for p in self.procs:
            if p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                except OSError:
                    pass
        for p in self.procs:
            try:
                p.wait(timeout=60)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except OSError:
                    pass
        left = self.leftovers() if self.tmp is not None else {}
        if left:
            print(f"core path: programs of {self.tmp} still running after the stack stopped (pid: command): {left}; the folder is kept", flush=True)
        if self.tmp is not None and (failures or any(exc)):
            self._keep_recordings()
        if self.tmp is not None and not left and not self.keep:
            shutil.rmtree(self.tmp, True)
        return False

    def _keep_recordings(self) -> None:
        """A failed session's recordings and its programs' logs copied to $CORE_PATH_KEPT (the nightly's), which would go with the scratch folder: the control loop's rate is in them."""
        to = os.environ.get("CORE_PATH_KEPT")
        if not to:
            return
        to = Path(to) / self.tmp.name
        try:
            for f in [*(self.tmp / "data" / "runs").rglob("*"), *self.tmp.rglob("*.log")]:
                if f.is_file():
                    there = to / f.relative_to(self.tmp)
                    there.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(f, there)
            print(f"core path: the recordings of this failed session are in {to}", flush=True)
        except OSError as exc:
            print(f"core path: the recordings were not all kept: {exc}", flush=True)

    def _start(self, name: str, argv: list, env: dict) -> subprocess.Popen:
        p = subprocess.Popen(argv, stdout=open(self.tmp / f"{name}.log", "w"), stderr=subprocess.STDOUT, start_new_session=True, env=env)
        self.procs.append(p)
        return p

    def log_tail(self, name: str, n: int = 180) -> str:
        f = self.tmp / f"{name}.log"
        return f.read_text()[-n:].strip().replace("\n", " | ") if f.is_file() else ""

    def _inputs(self) -> None:
        tmp = self.tmp
        data, self.state = tmp / "data", tmp / "state"
        for d in (data, self.state, tmp / "robots"):
            d.mkdir()
        if self.seed_profile is not None:
            from runfile.profilestore import Store
            self.store = self.state / "profiles"
            Store(self.store).seed(self.robot, self.seed_profile)
            self.extra_robot = {"profile": str(self.store / self.robot), **self.extra_robot}
        settings = {"simulators": {"pollen": pollen_settings()}} if self.environment == "pollen" else {}
        entry = entry_for(self.robot, self.environment, self.host_url, **self.entry_extra)
        self.spawn = () if self.environment == "real" else world_start(self.robot)
        self.installed = tmp / "installation.json"
        self.installed.write_text(json.dumps({
            **settings, "installation": 1, "data": str(data), "index": str(self.state / "index.sqlite"), "state": str(self.state), "observatory": self.obs,
            "environments": [entry], **self.top,
            "robots": {self.robot: {"registration": str(REPO / "robots" / self.robot / "registration.json"), **self.extra_robot}}}))
        self.data = data
        # nxt-web (a program the host service starts) records a drive session into $OBSERVATORY_DATA and keeps its config under $OUTPOST_GATE_DATA: both in this scratch folder, never the checkout's
        (tmp / "nxt-data").mkdir()
        env = dict(program_env(), OUTPOST_INSTALLATION=str(self.installed), OBSERVATORY_DATA=str(data), OUTPOST_GATE_DATA=str(tmp / "nxt-data"), **parentwatch.of_this_process())
        uv = ["uv", "run", "--frozen", "--project"]
        mc_port, obs_port = self.mc.rpartition(":")[2], self.obs.rpartition(":")[2]
        self._start("host", uv + [str(REPO / "libs" / "simhost"), "outpost-host", "serve", "--bind", self.host_url.removeprefix("http://")], env)
        self._start("observatory", uv + [str(REPO / "apps" / "observatory"), "observatory", "--data", str(data), "serve", "--bind", f"127.0.0.1:{obs_port}"], env)
        self._start("mission-control", uv + [str(REPO / "apps" / "mission-control"), "mission-control", "serve", "--robots", str(tmp / "robots"),
                                             "--state", str(self.state / "mc"), "--bind", f"127.0.0.1:{mc_port}", *self.mc_args], env)
        for i, (name, url) in enumerate((("host", self.host_url + "/status"), ("observatory", self.obs + API + "/health"), ("mission-control", self.mc + API + "/health"))):
            proc = self.procs[i]
            up = wait_for(lambda: call("GET", url)[0] == 200 or proc.poll() is not None, 60)
            ok = bool(up) and proc.poll() is None
            if ok and name == "host":       # the service that answers is this stack's: its installation's one entry, not another service on the port
                rows = call("GET", self.host_url + "/environments")[1].get("environments", [])
                ok = [(r.get("robot"), r.get("environment")) for r in rows] == [(self.robot, self.environment)]
            check(f"1. {name} serves {url}", ok, self.log_tail(name) if not ok else None)
            if not ok:
                raise Stop(f"{name} did not come up: " + self.log_tail(name))

    # ---- Mission Control and the Observatory ------------------------------------------------------------------------------------------------------
    def api(self, method: str, path: str, body=None, timeout=30.0):
        """(status, json) of Mission Control's API."""
        return call(method, self.mc + API + path, body, timeout)

    def j(self, method: str, path: str, body=None) -> dict:
        """Mission Control's answer, the JSON only (the test's own checks read the status where it matters)."""
        return self.api(method, path, body)[1]

    def run(self, run_id) -> dict:
        return self.j("GET", f"/goal-runs/{run_id}").get("run") or {}

    def robot_view(self) -> dict:
        return self.j("GET", f"/robots/{self.robot}").get("robot") or {}

    def finished(self, run_id, seconds: float, every: float = 0.5) -> dict | None:
        """The run once it is no longer queued or running, or None."""
        return wait_for(lambda: (r := self.run(run_id)).get("state") not in ("queued", "running", None) and r, seconds, every)

    def observatory(self, path: str):
        return call("GET", self.obs + API + path)

    # ---- the host service -------------------------------------------------------------------------------------------------------------------------
    def host(self, method: str, path: str, body=None):
        return call(method, self.host_url + path, body)

    def env_row(self) -> dict:
        """The host service's /environments row of this robot in this environment: `up`, and when up `gate`, `truth`, `referee`, `sockets`."""
        rows = self.host("GET", "/environments")[1].get("environments", [])
        return next((e for e in rows if (e.get("robot"), e.get("environment")) == (self.robot, self.environment)), {})

    def place(self, start=None, scene=None, force=False) -> bool:
        """Restart the simulator through the host service (`place`), at `start` [x, y, yaw] or where the entry has it, and wait until it is up again."""
        body = {"robot": self.robot, **({"start": list(start)} if start is not None else {}), **({"scene": scene} if scene is not None else {}), **({"force": True} if force else {})}
        st, reply = self.host("POST", "/place", body)
        self.last_place = (st, reply)
        if st is None or not 200 <= st < 300:
            return False
        time.sleep(0.5)
        return bool(wait_for(lambda: (self.host("GET", "/status")[1].get("robots", {}).get(self.robot) or {}).get("state") == "up", UP_WITHIN_S, 1.0))

    def truth(self) -> tuple:
        """The simulator's truth pose (x, y, yaw), from the address /environments gives: nxt-web's and the EV3 simulator's HTTP truth, or the body server's own."""
        # while the host service restarts the simulator (a placed goal) its row says `restarting`: the address is where it was, and it answers again when the restart
        # is done; a reader waits for that, and when there is no address at all says what the service says of the robot
        row = wait_for(lambda: (r := self.env_row()).get("truth") and not r.get("restarting") and r, UP_WITHIN_S, 1.0) or self.env_row()
        address = row.get("truth")
        if not address:
            said = (self.host("GET", "/status")[1].get("robots", {}).get(self.robot) or {})
            raise Stop(f"{self.robot} in {self.environment} has no truth address up: the host service says {said.get('state')} {said.get('reason') or ''}".strip())
        host, _, port = address.rpartition(":")
        if self.environment == "pollen":
            return body_pose((host, int(port)))
        # the LEGO truth ports answer only with a token (ADR-0022), which the host service gives to no caller: the referee holds it and reads the truth for us
        reply = wait_for(lambda: (r := self.referee("runner.truth")) and (r if "pose" in r or (r.get("error") or {}).get("code") != "placing" else None), UP_WITHIN_S, 1.0)
        if not isinstance(reply, dict) or "pose" not in reply:
            raise Stop(f"{self.robot} in {self.environment}: the referee could not give the truth: {reply}")
        return tuple(reply["pose"])

    def truth_status(self, token: str | None) -> int | None:
        """The HTTP status of a truth read with `token` (None: no Authorization header): 401 is the truth port refusing a caller that has no token."""
        address = self.env_row().get("truth")
        req = urllib.request.Request(f"http://{address}/api/sim/truth", headers={"Authorization": f"Bearer {token}"} if token else {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as exc:
            return exc.code

    def referee(self, method: str, params=None, timeout=30.0):
        """One call of the referee's own socket (outpost-runner referee's runner.* methods), at the address /environments gives."""
        address = self.env_row().get("referee")
        if not address:
            raise Stop(f"{self.robot} has no referee up")
        host, _, port = address.rpartition(":")
        with socket.create_connection((host, int(port)), timeout=timeout) as s:
            s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}) + "\n").encode())
            reply = json.loads(s.makefile("r").readline())
        return reply.get("result", reply.get("error"))

    @property
    def entry_folder(self) -> Path:
        """The host service's folder of this robot in this environment: its programs' logs (gate.log, gate.jsonl, referee.log) and the referee's `nav` folder."""
        return self.state / "host" / f"{self.robot}-{self.environment}"

    def nav_folder(self) -> Path:
        """Where the referee writes each goal's own folder (runner.json, truth.jsonl, ticks.jsonl): the entry's folder under the installation's state."""
        return self.state / "host" / f"{self.robot}-{self.environment}" / "nav"

    # ---- the stages ---------------------------------------------------------------------------------------------------------------------------------
    def bring_up(self, up_within_s: float = UP_WITHIN_S) -> None:
        """Stage 2: Mission Control lists the robot's environments (from the host service); asking for one brings it up and Mission Control reports `up`."""
        if self.environment != "real":
            got = subprocess.run([sys.executable, str(REPO / "scripts" / "worktree.py"), "check", "--drive", self.robot], capture_output=True, text=True)
            check(f"2. this checkout has what a drive of {self.robot} starts", got.returncode == 0, got.stdout.strip() or got.stderr[-500:])
            if got.returncode:
                raise Stop("this checkout is not set up: `make worktree-setup`")
        base = f"{self.mc}{API}/robots/{self.robot}"
        st, body = call("GET", base + "/environments")
        listed = [e.get("environment") for e in body.get("environments", [])] if st == 200 else []
        check(f"2. Mission Control lists {self.robot}'s environments from the host service, with {self.environment}", self.environment in listed, (st, body))
        if self.environment not in listed:
            raise Stop(f"{self.environment} is not among {self.robot}'s environments")
        st, body = call("POST", base + "/environment", {"environment": self.environment, **({} if self.environment == "real" else {"world": WORLD})})
        check(f"2. asking for {self.environment} is accepted at once", st is not None and 200 <= st < 300, (st, body))
        if st is None or not 200 <= st < 300:
            raise Stop(f"the environment was refused: {body}")

        def up():
            if ((self.host("GET", "/status")[1].get("robots") or {}).get(self.robot) or {}).get("state") == "failed":
                return "failed"                 # it will not come up by waiting: the reason is in the row below
            s, b = call("GET", base + "/environments")
            return s == 200 and any(e.get("environment") == self.environment and e.get("up") is True for e in b.get("environments", []))

        ok = wait_for(up, up_within_s, 2.0) is True
        check(f"2. Mission Control reports {self.robot} on {self.environment} up within {up_within_s} s", ok, self.host("GET", "/status")[1] if not ok else None)
        if not ok:
            raise Stop("the environment did not come up")
        online = bool(wait_for(lambda: self.robot_view().get("online"), 90, 1.0))
        check(f"2. Mission Control sees {self.robot} online through the gate", online, self.robot_view() if not online else None)
        out = os.environ.get("CORE_PATH_ROW_OUT")       # rule 5's before and after (AGENTS.md): the host service's row for this robot, written for a diff against another checkout's
        if out:
            Path(out).write_text(json.dumps(self.env_row(), sort_keys=True, indent=1))

    def down(self) -> None:
        """Stage 5: the host service's /down; its /status says the robot is `down`."""
        st, body = self.host("POST", "/down", {"robot": self.robot})
        check("5. the host service takes /down", st is not None and 200 <= st < 300, (st, body))
        state = wait_for(lambda: (self.host("GET", "/status")[1].get("robots", {}).get(self.robot) or {}).get("state") == "down", 60, 1.0)
        check(f"5. its /status says {self.robot} is down", bool(state), self.host("GET", "/status")[1])
