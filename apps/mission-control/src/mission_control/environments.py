"""Mission Control's environments (ADR-0040 decisions 4 and 11): a robot from the library, then one of its environments, each an entry of the
installation (`runfile.installation.environments`: robot, environment, host, scene, spawn).

Mission Control never starts a simulator and never names one: it asks the entry's host service (`outpost-host serve`, ADR-0041) by its URL, as it
asks the navigator and the Observatory.

    GET  {host}/environments   which entries are up, and an up one's addresses: gate, referee (the navigator), truth, sockets
    GET  {host}/status         per robot: down | starting | up | placing | failed, with its reason
    POST {host}/up             {robot, environment}: answered at once (202 starting); Mission Control reports it up when the service does,
                               with $OUTPOST_HOST_TOKEN when it is set (the service asks for one when it is bound beyond loopback)

A robot that has entries is `environment-driven`: the installation, not a robot file, says where its gate and its navigator are, and only while
the chosen environment is up (`addresses`). The truth address is the host service's to give and the navigator never gets it (ADR-0022): Mission
Control does not use it. A read of a host service is kept for READ_TTL_S, so the robots' state loops do not each ask.

`robot_configs` makes the robot configuration of each such robot: its registered name is its id, its adapter is chosen from the `backend` of the
robot's own `robot.json` (a LEGO gate program: lego; robotd: the duck's), and the profile is the registered one.

Each environment also carries its registration's status (RFC-0046, CAT-5: `runfile.registry.states_of`): `draft`, `verified`, or `stale` (verified at another merged
profile, "verified, profile changed since"), read against the profile this machine runs the robot on. Anything but verified is a warning, never a lock: Mission
Control still brings it up and drives it."""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from runfile import registry

from .robots import ConfigError, RobotConfig, unreadable_config

TOKEN_ENV = "OUTPOST_HOST_TOKEN"
READ_TTL_S = 1.0        # how long a read of a host service is kept: the state loops of several robots share it
CALL_S = 2.0            # the longest any one call to a host service may take: none on the core path blocks longer (ADR-0040 decision 3)
ADAPTERS = {"nxt-web": "lego", "ev3-gate": "lego", "robotd": "duck-sim"}      # `backend` of a robot's robot.json -> the adapter type
STATUS_TEXT = {"draft": "draft", "verified": "verified", "stale": "verified, profile changed since", "unknown": "status not known"}
UP_STATES = ("up", "placing")        # the robot is there; a placing one has its simulator restarted under it and keeps its addresses


class HostRefused(Exception):
    """The host service said no, or could not be asked: a code a caller can match (`unreachable`, `up_elsewhere`, `busy`...), the HTTP status, why."""

    def __init__(self, code: str, message: str, status: int = 502):
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.status = code, message, status


def backend_of(robot: str, inst) -> str | None:
    """The `backend` of the robot's robot.json, beside its registration file; None when the robot has no such file."""
    try:
        reg = registry.module(robot, inst)
    except LookupError:
        return None
    reg_file = getattr(reg, "REGISTRATION", None)
    if reg_file is None:
        return None
    try:
        return json.loads((Path(reg_file).parent / "robot.json").read_text()).get("backend")
    except (OSError, ValueError):
        return None


def camera_ai(row) -> dict | None:
    """The camera AI of an up robot, from its host service row's `perception` key (RFC-0053 3.3): `{state: on}`, `{state: off, reason}` or `{state: failed, reason}`; None for a robot whose
    row has none (no perception sensor). Only these words leave: the row's `control` address, the key's path and the gateway's address are never kept. `refuses_goals` is the referee's own
    rule for a failed process (`outpost_runner.hostsession.perception_failure`: it refuses every goal); an off process refuses only a goal that needs perception
    (`hostsession.needs_perception`: `via: "perception"`), which Mission Control does not copy: it leaves that to the referee's refusal (`perception_off`), shown as the run's reason."""
    p = row.get("perception") if isinstance(row, dict) else None
    if not isinstance(p, dict):
        return None
    reason = " ".join(str(p.get("reason") or "no reason given").split())[:500]
    if p.get("state") == "off":
        return {"state": "off", "reason": reason, "refuses_goals": False}
    if p.get("state") == "failed":
        return {"state": "failed", "reason": reason, "refuses_goals": True}
    if p.get("control"):
        return {"state": "on", "refuses_goals": False}
    return {"state": "failed", "reason": "the host service's row for its perception process has no control address", "refuses_goals": True}      # the referee refuses this too


class Environments:
    def __init__(self, inst, token: str | None = None, clock=time.monotonic, ttl: float = READ_TTL_S, timeout: float = CALL_S):
        self.inst, self.clock, self.ttl, self.timeout = inst, clock, ttl, timeout
        self.token = token if token is not None else os.environ.get(TOKEN_ENV)
        self._entries: dict = {}
        for e in inst.environments:
            self._entries.setdefault(e.robot, []).append(e)
        self._chosen: dict = {}
        self._status_cache: dict = {}       # robot -> (the registration's and the profile's stat, {environment: status}, the robot's status)
        self._reads: dict = {}      # host URL -> (when, what it said)
        self._seen: dict = {}       # robot -> (environment, its /environments row): the last one seen up, kept while the simulator is placed
        self._lock = threading.Lock()       # the tables
        self._host_locks: dict = {}         # host URL -> the lock of one read of it: a host that hangs holds up only the robots that are on it

    # --- what the installation says ------------------------------------------------------------------------------------------------------

    def robots(self) -> list:
        return list(self._entries)

    def has(self, robot: str) -> bool:
        return robot in self._entries

    def entries(self, robot: str) -> list:
        return list(self._entries.get(robot, ()))

    def takeover(self, robot: str) -> list:
        """Every client name any of the robot's entries lets take the lock: with `control.takeover`, the names no token may be minted for."""
        return sorted({n for e in self._entries.get(robot, ()) for n in e.takeover})

    def allows_real_runs(self, robot: str) -> bool:
        """Whether the installation's entry for the environment chosen for the robot allows a run that moves the real robot (`allow_real_runs`, default no)."""
        entry = self.entry(robot, self.chosen(robot))
        return entry is not None and entry.allow_real_runs

    def entry(self, robot: str, environment: str):
        return next((e for e in self._entries.get(robot, ()) if e.environment == environment), None)

    def status(self, robot: str, environment: str) -> dict | None:
        """The registration's status of the robot's environment, read now: `{state: draft|verified|stale|unknown, text, warning, verified?: {at, commit}, reason?}`;
        None for a robot with no registration file. Kept while the registration file and the profile it runs on stand unchanged (`unknown`, with the reason, when they cannot be read)."""
        return self._statuses(robot).get(environment)

    def robot_status(self, robot: str) -> str | None:
        self._statuses(robot)
        return self._status_cache.get(robot, (None, None, None))[2]

    def _statuses(self, robot: str) -> dict:
        r = self.inst.robot(robot)
        if r is None or r.registration is None:
            return {}
        try:
            profile = registry.profile_file(robot, self.inst)
            sig = tuple((p.stat().st_mtime_ns, p.stat().st_size) for p in (Path(r.registration), Path(profile)))
        except (OSError, ValueError, LookupError) as exc:
            return self._unknown(robot, str(exc))
        with self._lock:
            cached = self._status_cache.get(robot)
        if cached and cached[0] == sig:
            return cached[1]
        try:
            reg = registry.module(robot, self.inst)
            rows = registry.states_of(reg, profile)
        except (OSError, ValueError, LookupError) as exc:
            return self._unknown(robot, str(exc))
        out = {}
        for env, row in rows.items():
            out[env] = {"state": row["state"], "text": STATUS_TEXT[row["state"]], "warning": row["state"] != "verified",
                        **({"verified": {"at": row["verified"]["at"], "commit": row["verified"]["commit"]}} if "verified" in row else {})}
        with self._lock:
            self._status_cache[robot] = (sig, out, reg.STATUS)
        return out

    def _unknown(self, robot: str, why: str) -> dict:
        """Every environment of the robot as `unknown` with the reason: a registration that cannot be read does not stop the listing."""
        return {e.environment: {"state": "unknown", "text": STATUS_TEXT["unknown"], "warning": True, "reason": why} for e in self._entries.get(robot, ())}

    # --- the host services ---------------------------------------------------------------------------------------------------------------

    def _call(self, host: str, method: str, path: str, body: dict | None = None) -> dict:
        headers = {"Content-Type": "application/json"}
        if method == "POST" and self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(host + path, data=None if body is None else json.dumps(body).encode(), method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as exc:
            try:
                err = json.loads(exc.read())["error"]
                raise HostRefused(err.get("code", f"http_{exc.code}"), err.get("message", ""), exc.code) from None
            except (ValueError, KeyError, TypeError, AttributeError):
                raise HostRefused(f"http_{exc.code}", str(exc.reason), exc.code) from None
        except (OSError, ValueError) as exc:        # refused, reset, timed out, not JSON
            raise HostRefused("unreachable", f"the host service at {host} did not answer: {exc}") from None

    def _read(self, host: str, fresh: bool = False) -> dict:
        """What the host service says now: `{rows: {(robot, environment): row}, status: {robot: {...}}, error: why it could not be read | None}`."""
        with self._lock:
            lock = self._host_locks.setdefault(host, threading.Lock())
        with lock:
            at, data = self._reads.get(host, (None, None))
            if data is not None and not fresh and self.clock() - at < self.ttl:
                return data
            try:
                rows = self._call(host, "GET", "/environments").get("environments") or []
                status = self._call(host, "GET", "/status").get("robots") or {}
                data = {"rows": {(r["robot"], r["environment"]): r for r in rows}, "status": status, "error": None}
            except (HostRefused, KeyError, TypeError, AttributeError) as exc:     # a failure is kept for the ttl too: a hung host holds up one call, not each
                data = {"rows": {}, "status": {}, "error": str(exc)}
            self._reads[host] = (self.clock(), data)
            return data

    def _state(self, entry, data: dict) -> tuple:
        """(state, reason, elsewhere) of one entry: down | starting | up | placing | failed | unreachable | unknown. A robot the host service has up
        or starting in another environment is `down` here, with that environment as `elsewhere` (the service takes one at a time)."""
        if data["error"]:
            return "unreachable", data["error"], None
        if (entry.robot, entry.environment) not in data["rows"]:
            return "unknown", f"the host service at {entry.host} has no entry for {entry.robot} in {entry.environment}", None
        st = data["status"].get(entry.robot) or {"state": "down"}
        theirs = st.get("environment")
        if st["state"] != "down" and theirs not in (None, entry.environment):
            return "down", None, theirs
        return st["state"], st.get("reason"), None

    # --- what Mission Control shows ------------------------------------------------------------------------------------------------------

    def chosen(self, robot: str) -> str | None:
        """The environment the operator chose for the robot; else the one a host service has up (as last read, no call here); else its first entry."""
        if robot in self._chosen:
            return self._chosen[robot]
        seen = self._seen.get(robot)
        if seen is not None:
            return seen[0]
        entries = self._entries.get(robot)
        return entries[0].environment if entries else None

    def choose(self, robot: str, environment: str) -> None:
        if self.entry(robot, environment) is None:
            raise KeyError(environment)
        self._chosen[robot] = environment

    def listing(self, robot: str, fresh: bool = False) -> list:
        """One row per environment of the robot: `{environment, host, state, up, chosen, real, bring_up, status, reason?, progress?, elsewhere?, scene?, spawn?}`;
        `bring_up` says whether asking for it can work now (it is down or failed, and the service answers)."""
        out = []
        chosen = self.chosen(robot)
        for e in self._entries.get(robot, ()):
            data = self._read(e.host, fresh)
            state, reason, elsewhere = self._state(e, data)
            row = {"environment": e.environment, "host": e.host, "state": state, "up": state in UP_STATES, "chosen": e.environment == chosen,
                   "real": e.environment == "real", "bring_up": state in ("down", "failed") and elsewhere is None}
            if reason:
                row["reason"] = reason
            progress = (data["status"].get(e.robot) or {}).get("progress") if state in ("starting", "placing") else None
            if progress:
                row["progress"] = progress      # what the host service is doing and which try (ADR-0040 decision 3: a wait follows progress), for the page
            if elsewhere:
                row["elsewhere"] = elsewhere
            host_row = data["rows"].get((robot, e.environment)) or {}
            if host_row.get("world"):
                row["world"] = host_row["world"]        # the world the host service brought it up in (RFC-0048), while it is up
            if host_row.get("start") is not None:
                row["start"] = host_row["start"]
            if state in UP_STATES and camera_ai(host_row):
                row["camera_ai"] = camera_ai(host_row)
            status = self.status(robot, e.environment)
            if status is not None:
                row["status"] = status
            out.append(row)
        return out

    def placing(self, robot: str) -> bool:
        """Whether the host service is restarting the chosen environment's simulator for a placement now, read from the service and not from the cache:
        the robot's gate is away on purpose and comes back. False when the service does not answer."""
        env = self.chosen(robot)
        entry = self.entry(robot, env) if env else None
        return entry is not None and self._state(entry, self._read(entry.host, fresh=True))[0] == "placing"

    def addresses(self, robot: str) -> dict | None:
        """The chosen environment's addresses as the host service gives them (`gate`, `referee`, `truth`, `sockets`), None when it is not up. A placing
        one is up still: the service answers `up: false` while it restarts the simulator, and the robot's gate and referee are where they were."""
        env = self.chosen(robot)
        entry = self.entry(robot, env) if env else None
        if entry is None:
            return None
        data = self._read(entry.host)
        state, _, _ = self._state(entry, data)
        row = data["rows"].get((robot, env))
        if state == "up" and row and row.get("up"):
            self._seen[robot] = (env, row)
            return row
        if state == "placing":
            if row and row.get("gate"):
                self._seen[robot] = (env, row)      # the service keeps the addresses while it restarts the simulator: a reader that never saw the robot up has them
                return row
            seen = self._seen.get(robot)
            return seen[1] if seen and seen[0] == env else None
        if self._seen.get(robot, (None,))[0] == env:
            del self._seen[robot]
        return None

    def readers(self, robot: str) -> list:
        """The sensor readers the host service says run for the robot in its chosen environment (VIEWER-PLATFORM-PLAN step 6): `[{name, ws, device, contract, unit?}]` (a reader that failed to start: `{name, state: "failed", reason, unit?}`, no address; `unit` is `{label, serial, model, page}`), from its
        `/status` (`sensors: {<robot>: {<name>: {...}}}`), only while the environment is up. The reader's `control` and `recordings` addresses and its recordings folder are
        not given: the page that shows the camera is view only, the control seam is the Workshop's or a person's, and a goal run never changes a camera's settings."""
        env = self.chosen(robot)
        entry = self.entry(robot, env) if env else None
        if entry is None:
            return []
        data = self._read(entry.host)
        if self._state(entry, data)[0] not in UP_STATES:
            return []
        sensors = (data["status"].get(robot) or {}).get("sensors")
        mine = sensors.get(robot) if isinstance(sensors, dict) else None
        out = []
        for r in (mine.values() if isinstance(mine, dict) else ()):
            if not (isinstance(r, dict) and isinstance(r.get("name"), str)):
                continue
            unit = {"unit": r["unit"]} if isinstance(r.get("unit"), dict) else {}        # the Workshop's unit behind the reader, as the service names it (absent: none was found); passed through, never looked up here
            if r.get("state") == "failed":      # a reader the service could not start: the robot is up, and the page says why (no address to give)
                out.append({"name": r["name"], "state": "failed", "reason": r["reason"] if isinstance(r.get("reason"), str) else "", **unit})
            elif isinstance(r.get("ws"), str):
                out.append({"name": r["name"], "ws": r["ws"], "device": r.get("device"), "contract": r.get("contract"), **unit})
        return out

    def why_not(self, robot: str) -> str:
        """Why the robot's chosen environment has no addresses: said as the reason an offline robot gives."""
        env = self.chosen(robot)
        entry = self.entry(robot, env) if env else None
        if entry is None:
            return f"{robot} has no environment: the installation names none for it"
        state, reason, elsewhere = self._state(entry, self._read(entry.host))
        said = {"unreachable": f"the host service at {entry.host} does not answer ({reason})", "starting": "it is starting",
                "failed": f"it failed: {reason}", "unknown": reason}.get(state, "it is not up")
        return f"{robot} is not up in {env}: {said}" + (f" ({robot} is up in {elsewhere})" if elsewhere else "") + "; bring it up"

    def bring_up(self, robot: str, environment: str, world: str | dict | None = None) -> dict:
        """Ask the entry's host service for `up`, in `world` (a scene's id, RFC-0048; a made world's own content, RFC-0063) when one is named: answered at once (`{state: starting}`, or `up`
        when it already is). HostRefused when it says no."""
        entry = self.entry(robot, environment)
        if entry is None:
            raise KeyError(environment)
        try:
            answer = self._call(entry.host, "POST", "/up", {"robot": robot, "environment": environment, **({"scene": world} if world else {})})
        finally:
            self._reads.pop(entry.host, None)        # what was read before this is no longer what is so
        return {k: v for k, v in answer.items() if k != "ok"}

    def take_down(self, robot: str, environment: str, force: bool = False) -> dict:
        """Ask the entry's host service for `down` of the robot: answered at once (`{state, op: down}`; the service ends its programs in a thread). HostRefused when it says no
        (`goal_running` while its referee has a goal running, unless `force`)."""
        entry = self.entry(robot, environment)
        if entry is None:
            raise KeyError(environment)
        try:
            answer = self._call(entry.host, "POST", "/down", {"robot": robot, **({"force": True} if force else {})})
        finally:
            self._reads.pop(entry.host, None)
        return {k: v for k, v in answer.items() if k != "ok"}


def robot_configs(inst, environments: Environments, taken: set) -> list:
    """The configuration of each robot that has environment entries and no robot file: id and robot are the registered name, the adapter follows
    the robot's `backend`. A robot with a file already (`taken`: the registered names the robot files point at) is a conflict, not a second copy.
    A robot that cannot be read (not registered, its registration folder not there, no robot.json, a backend Mission Control has no adapter for, a
    profile that does not load) does not stop the others: it is an `unreadable` robot, offline with the reason."""
    out = []
    for robot in environments.robots():
        if robot in taken:
            raise ConfigError(f"robot {robot!r}: the installation has environment entries for it ({inst.source}) and a robot file points at it too: "
                              f"remove the robot file (the entries say where it runs)")
        try:
            out.append(_robot_config(robot, inst, environments))
        except ConfigError as exc:
            out.append(unreadable_config(robot, str(exc)))
    return out


def _robot_config(robot: str, inst, environments: Environments) -> RobotConfig:
    try:
        registry.module(robot, inst)
    except LookupError as exc:
        raise ConfigError(f"robot {robot!r} cannot be read: {exc}") from None
    backend = backend_of(robot, inst)
    if backend not in ADAPTERS:
        raise ConfigError(f"robot {robot!r} cannot be read: its robot.json names backend {backend!r}; Mission Control has an adapter for "
                          f"{sorted(ADAPTERS)} (or the robot has no robot.json beside its registration)")
    return RobotConfig({"id": robot, "robot": robot, "adapter": {"type": ADAPTERS[backend], "call_timeout_s": 5.0}}, environments=environments)
