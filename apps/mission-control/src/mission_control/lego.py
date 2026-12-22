"""The LEGO robots (RFC-0014 §3.7 step 4; RFC-0033 gap 4; RFC-0036 section 2.2; ADR-0040 decision 10): Mission Control's adapter over a LEGO
robot's gate, one adapter for the NXT and the EV3, configured by what the gate reports: its `hello` name (`nxt-web`, `ev3-gate`) says which gate
program stands in front of the brick (ADR-0040 decision 10, amendment 2). Until the first connection the adapter knows only the LEGO gate the robot
file's `gate` (or the installation's connection) names, and says so in those words.

Both gates speak one protocol, JSON-RPC 2.0 over TCP: the lease, the stop, `robot.state`, `robot.health`. The NXT's gate is nxt-web (robots/nxt-shooterbot), the
only process on the brick's link (USB or Bluetooth), beside its HTTP API, which is for its own page: its exclusive lock, its STOP and its takeover list
are the robot's (RFC-0017 §3.2), and Mission Control keeps no second copy. The EV3's gate runs on the brick (apps/ev3-gate/ev3_gate.py on ev3dev), with
the lease, the 0.6 s deadman and the stop under 15 cm on the brick itself. `LegoGate` gives the robot runtime the interface of an in-process gate
(open, close, handle, who, tick), as the duck's `RemoteGate` does: one connection to the gate per Mission Control client, the lease its own and ended
with it, `hello {client}` checked with `check_protocol` and its `name` one of `PROGRAMS`. The gate does not push a lost lease, so
`who()`, which the runtime calls at every poll, looks for a connection whose lease is gone and tells that client.

What differs is in `PROGRAMS`, one row per gate program, and only what the gate really does differently: nxt-web records a run for a drive session and has
diagnostics (`robot.record.*`, `robot.diagnostics`) and reads its sensors by port; the EV3's gate has none of those, names its sensors by kind and says its
own mode. Neither has a default address (where the brick is depends on how it is networked): for a robot that has installation entries (ADR-0040 decision 4)
the host service's, while its chosen environment is up (environments.py); for a robot file, its `gate` or the installation's connection.

Neither robot has a pose or a map of its own: its state is the tracks and the battery. A robot file that points at a registered robot takes the profile's
`capabilities.navigator` and so a navigator: the core's, behind outpost-runner referee (RFC-0038 steps 10 and 11), reached by the shared `NavigatorClient` at `navigator`
(the host service's `referee` for a robot with installation entries; else the robot file's adapter block, the installation's `robots.<robot>.navigator`,
else 127.0.0.1:8061). A robot file that holds the robot itself declares
none, and a goal for it is refused for lack of a navigator. Mission Control reaches the brick only through its gate; never through a device."""

import os
import socket
import threading
import time
from dataclasses import dataclass
from typing import Callable

from robotgate import PROTOCOL, GateError, ProtocolError
from runfile import installation

from runfile.profile import NO_DRIVE

from .battery import BatteryRule
from .errors import ApiError
from .wire import CALL_TIMEOUT_S, NavigatorClient, TOKEN_ENV, Wire

GATE_NAME = "mission-control"
DEFAULT_NAVIGATOR = "127.0.0.1:8061"      # outpost-runner referee's own default (--bind), the duck's too
FULL = 100          # the gates drive the tracks in percent, -100 to 100


@dataclass(frozen=True)
class Program:
    """One gate program, as the gate's `hello` names it: what its adapter says and reads differently."""
    name: str                       # the gate's own `hello` name
    model: str                      # the robot's model in its facts
    peer: str                       # what error messages call the process behind the gate socket
    connection: str                 # the installation's `connections` key that names the gate for a registered robot
    records: bool                   # serves robot.record.* and robot.diagnostics
    sensors_by_port: bool           # state `sensors` by port; else the state's `has_range`, `range_m` and `gyro`, the declared sensors by kind
    mode_from_gate: bool            # the state's `mode` is the robot's; else it is nxt-web's drive mode, which is not
    action_kinds: dict              # the robot file's actions this gate's robot has, by kind (RFC-0032)
    range_id: str                   # the robot file's id of the range sensor, which the stop alarms quote
    module: str                     # the alarms' module for the link and the battery
    stops_module: str               # and for the brick's own two stops
    deadman_s: str                  # the brick's deadman, as the alarm says it
    link_lost: str                  # what the link alarm says


PROGRAMS = {
    "nxt-web": Program("nxt-web", "NXT", "nxt-web", "nxt-gate",
                       records=True, sensors_by_port=True, mode_from_gate=False, action_kinds={"fire": "effector"}, range_id="ultrasonic",
                       module="nxt-web", stops_module="robotd-lite", deadman_s="0.5",
                       link_lost="the NXT stopped answering: nxt-web or the brick's link is gone; the brick stops its tracks by itself when commands stop"),
    "ev3-gate": Program("ev3-gate", "EV3", "the EV3's gate", "ev3-gate",
                        records=False, sensors_by_port=False, mode_from_gate=True, action_kinds={}, range_id="range",
                        module="ev3-gate", stops_module="ev3-gate", deadman_s="0.6",
                        link_lost="the EV3 stopped answering: its gate or the network link is gone; the brick stops its tracks by itself when commands stop"),
}


class LegoWire(Wire):
    """One TCP connection to a LEGO gate: the wire (hello, requests answered by id, the check of the gate's protocol) over TCP instead of a Unix
    socket. `address` is (host, port)."""

    def _token_param(self) -> dict:
        token = os.environ.get(TOKEN_ENV)       # a gate beyond loopback asks for it in `hello` (ADR-0040 decision 11); on loopback it is ignored
        return {"token": token} if token else {}

    @staticmethod
    def _open(address) -> socket.socket:
        sock = socket.create_connection(address, timeout=CALL_TIMEOUT_S)
        sock.settimeout(None)
        return sock


class _Conn:
    def __init__(self, client: str, notify):
        self.client, self.notify = client, notify
        self.wire: LegoWire | None = None       # opened by the connection's first call: the gate may be down when Mission Control starts
        self.holding = False                    # this connection took a lease that nobody has said is gone
        self.lease_id = None


def _clamp(v: float) -> int:
    return int(round(max(-FULL, min(FULL, v))))


class LegoGate:
    """The interface RobotRuntime uses of a gate, over a LEGO gate's socket."""

    remote = True

    def __init__(self, link, adapter: "LegoAdapter"):
        self.link, self.adapter = link, adapter
        self._conns: dict = {}
        self._next = 0
        self._lock = threading.Lock()
        # the recording nxt-web is making for a drive session of ours (a format 2 run, ADR-0013): started with the first session that
        # holds the robot, stopped with the last. One that was already running (Record pressed on nxt-web's page) is not ours to stop.
        # Only a gate program that records (`Program.records`) has one: the EV3's gate serves no robot.record.* to ask.
        self.recorded: str | None = None
        self.record_error: str | None = None
        self._rec_lock = threading.Lock()
        self._taking = 0            # connections between the gate's answer to an acquire or a takeover and their saying they hold: the recording is not theirs to end yet

    # --- connections: a client of Mission Control is a connection here and a connection at the gate, where its lease lives ----------

    def open(self, client: str, notify=None) -> int:
        with self._lock:
            self._next += 1
            self._conns[self._next] = _Conn(client, notify)
            return self._next

    def close(self, cid: int) -> None:
        """Closing the connection frees the robot if it held it: the gate ends a lease with its connection (RFC-0017 §3.4)."""
        with self._lock:
            conn = self._conns.pop(cid, None)
        if conn is not None and conn.wire is not None:
            conn.wire.close()

    def tick(self) -> None:
        pass

    def _holding(self) -> bool:
        return any(c.holding for c in list(self._conns.values()))

    def _wire(self, conn: _Conn, even_if_lease_lost: bool = False) -> LegoWire:
        """The connection's wire, opened on first use. A connection that held a lease and whose wire closed has lost it with the
        wire: its calls are refused as the gate refuses an ended lease, until `who` has told the client. STOP is never refused, so
        it opens a wire again."""
        wire = conn.wire
        if wire is not None and wire.alive:
            return wire
        if conn.holding and not even_if_lease_lost:
            raise GateError("lease_ended", f"your lease ended: the connection to {self.adapter.peer} closed; acquire again", reason="disconnected")
        conn.wire = self.adapter.connect(conn.client)
        return conn.wire

    def _records(self) -> bool:
        """Whether the gate program behind the adapter records a run for a drive session: asked once a connection has said which program it is."""
        program = self.adapter.program
        return program is not None and program.records

    def _record_start(self) -> None:
        """A drive session leaves a run. A failure costs the run, never the session: the error stays in `record_error`, which the
        robot's state shows."""
        if not self._records():
            return
        with self._rec_lock:
            if self.recorded is not None:
                return
            try:
                reply = self.adapter.rpc("robot.record.start")
            except (OSError, RuntimeError, GateError) as exc:
                self.record_error = f"{type(exc).__name__}: {exc}"
                return
            self.record_error = None
            if not reply.get("already"):
                self.recorded = reply.get("recording")

    def _record_stop(self) -> None:
        """Ends our recording once no session of ours holds the robot (a release, a lease lost, a client gone)."""
        if not self._records():
            return
        with self._rec_lock:
            if self.recorded is None or self._holding() or self._taking:
                return
            self.recorded = None
            try:
                self.adapter.rpc("robot.record.stop")
            except (OSError, RuntimeError, GateError) as exc:
                self.record_error = f"{type(exc).__name__}: {exc}"

    def _conn(self, cid: int) -> _Conn:
        conn = self._conns.get(cid)
        if conn is None:
            raise GateError("unknown_connection", "this connection is closed")
        return conn

    # --- the gate's methods -------------------------------------------------------------------------------------

    def handle(self, cid: int, method: str, params: dict | None = None):
        params = params or {}
        if method == "robot.state":
            return self.link.via(lambda m, p: self.adapter.state(), method, params)
        return self.link.via(lambda m, p: self._call(cid, m, p), method, params)

    def _call(self, cid: int, method: str, params: dict):
        conn = self._conn(cid)
        if method in ("gate.acquire", "gate.takeover"):
            # the gate has a new holder the moment it answers, a poll's `who` then finds the old connection's lease gone and no connection holding until this one says
            # it does: that window ended the recording of a takeover, which is one session after another (found by test-core-path ROBOT=nxt-shooterbot ENV=mujoco under load)
            with self._lock:
                self._taking += 1
            try:
                reply = self._wire(conn, even_if_lease_lost=True).call(method)
                conn.holding, conn.lease_id = True, reply["lease_id"]
            finally:
                with self._lock:
                    self._taking -= 1
            self._record_start()
            return {"lease_id": reply["lease_id"], "expires_in_s": reply["expires_in_s"]}
        if method == "gate.release":
            if not conn.holding:
                raise GateError("not_holder", "this connection does not hold the robot")
            conn.holding = False
            try:
                if conn.wire is not None and conn.wire.alive:
                    conn.wire.call("gate.release")
            finally:
                self._record_stop()
            return {"ok": True}
        if method == "gate.keepalive":
            if not conn.holding:
                raise GateError("no_lease", "this connection does not hold the robot: acquire first")
            return self._wire(conn).call("gate.keepalive")
        if method == "gate.who":
            return self.adapter.rpc("gate.who")
        if method == "robot.move":
            left, right = self.adapter.tracks(params.get("vx", 0.0), params.get("vyaw", 0.0))
            self._wire(conn).call("robot.move", {"left": left, "right": right})
            return {"ok": True, "applied": [params.get("vx", 0.0), 0.0, params.get("vyaw", 0.0)]}
        if method == "robot.stop":
            try:
                reply = self._wire(conn, even_if_lease_lost=True).call("robot.stop")
            except ProtocolError:
                raise
            except RuntimeError as exc:         # the gate answered with an error of its own: STOP is never refused, say it was not confirmed
                return {"ok": True, "confirmed": False, "errors": [str(exc)]}
            return {"ok": True, "confirmed": reply.get("confirmed") is True, "errors": list(reply.get("errors") or [])}
        if method == "robot.health":
            return self.adapter.health()
        raise GateError("unknown_method", f"the LEGO gate has no method {method}")

    def who(self) -> dict:
        """The lock's holder, from the gate. A connection of ours whose lease is no longer the current one is told (the lease_lost
        of the duck's gate), with the gate's own reason, which a keepalive on the ended lease returns."""
        try:
            who = self.link.via(lambda m, p: self.adapter.rpc("gate.who"), "gate.who", {})
        except OSError as exc:
            return {"protocol": PROTOCOL, "holder": None, "lease_id": None, "unreachable": str(exc)}
        for conn in list(self._conns.values()):
            wire = conn.wire
            gone = wire is None or not wire.alive
            if conn.holding and (gone or who.get("holder") is None or who.get("lease_id") != conn.lease_id):
                conn.holding = False
                reason = "disconnected" if gone else "lost"
                if not gone:
                    try:
                        wire.call("gate.keepalive")
                    except GateError as exc:
                        reason = exc.data.get("reason") or str(exc)
                    except (OSError, RuntimeError):
                        pass
                if conn.notify:
                    conn.notify("lease_lost", {"reason": reason})
        self._record_stop()
        return {"protocol": PROTOCOL, **who}


class LegoWatcher:
    """A LEGO robot's alarms (RFC-0019's record, source "robot"), from each poll's state: a low battery, a lost link, a deadman stop, an
    obstacle stop. The runtime asks `update` after every poll and puts what it returns on the bus, where the page's fit verdict and
    the robot's `alarms` read them like the duck's. The robot has no navigator, which is where the duck's alarms come from; the words are the gate
    program's own (`Program`).

    One alarm of a name is not raised twice inside its gap: a held drive meets the same wall every 200 ms, and the battery sags under
    load. The low battery is battery.py's rule, raised again while it holds;
    the others fire on the change."""

    GAP_S = {"obstacle_stop": 10.0, "deadman_stop": 10.0, "link_lost": 10.0}

    def __init__(self, program: "Program | str | Callable | None" = None, placing: Callable[[], bool] | None = None):
        """`program` is the gate program the words come from: a `Program`, its name, or a function that gives it (or None) when asked, which is how the
        adapter's watcher follows the gate's own `hello`. None until a gate has said: only the battery's rule runs before then, in the generic words.
        `placing` says whether the host service is restarting the simulator for a placement: the gate is away on purpose for 2 to 8 s (measured, 12
        placements on this machine unloaded), longer than the two seconds a link may be silent, so that loss is no `link_lost`."""
        self._program = program
        self._placing = placing
        self._last: dict = {}
        self._flags = {"obstacle_stop": False, "deadman_stop": False}
        self.battery_rule = BatteryRule("lego", "; the brick will stop driving soon")      # the one rule every robot gets (battery.py); the runtime reads its view
        self._was_online = False

    @property
    def program(self) -> "Program | None":
        p = self._program() if callable(self._program) else self._program
        return PROGRAMS[p] if isinstance(p, str) else p

    def _raise(self, name: str, severity: str, module: str, summary: str, now: float, **values) -> list:
        if name in self._last and now - self._last[name] < self.GAP_S[name]:
            return []
        self._last[name] = now
        return [{"anomaly": name, "severity": severity, "source": "robot", "module": module, "summary": summary, "values": values}]

    def update(self, status: dict | None, online: bool, now: float) -> list:
        p = self.program
        if p is None:         # no gate has said which program it is: nothing to say in its words, the battery's rule is every robot's
            return self.battery_rule.update(status, now) if status is not None else []
        self.battery_rule.module = p.module
        out = []
        if self._was_online and not online and not (self._placing is not None and self._placing()):
            out += self._raise("link_lost", "major", p.module, p.link_lost, now)
        self._was_online = online
        if status is None:
            return out
        flags = status.get("flags") or {}
        rng = ((status.get("sensors") or {}).get(p.range_id) or {}).get("range_m")
        if flags.get("obstacle_stop") and not self._flags["obstacle_stop"]:
            out += self._raise("obstacle_stop", "minor", p.stops_module, "the brick stopped the tracks: something is closer than 15 cm ahead"
                               + (f" ({rng * 100:.0f} cm)" if rng is not None else ""), now, range_m=rng)
        if flags.get("deadman_stop") and not self._flags["deadman_stop"]:
            out += self._raise("deadman_stop", "major", p.stops_module, f"the tracks stopped because no drive command arrived for {p.deadman_s} s", now)
        self._flags = {k: bool(flags.get(k)) for k in self._flags}
        out += self.battery_rule.update(status, now)
        return out


class LegoAdapter:
    """Robot file: {"type": "lego", "gate": "127.0.0.1:8001"}, or, for a robot with installation entries, {"type": "lego"} made for it (environments.py).
    The gate program is not in it: the adapter takes it from the gate's `hello` name (`nxt-web` or `ev3-gate`, `PROGRAMS`) on its first connection,
    `program`, None before. `gate` is the LEGO gate's socket, host:port: nxt-web's (--gate-host and --gate-port) or the brick's (ev3_gate.py's --host and
    --port). There is no default: where the gate is depends on how the robot is networked, so the host service gives it (a robot with entries), or the file
    names it, or, for a robot file that points at a registered robot, the installation's connection (`robots.<robot>.connections.nxt-gate` or `ev3-gate`).
    The HTTP `url` this block named before RFC-0033 gap 4 is no longer read: a file that still has it is refused, saying so.

    What a full track command is, the forward speed of both tracks at 100 and the turn of the tracks 50 apart each way, is the robot's profile
    (`locomotion.cruise_mps` and `yaw_max_rad_s`; RFC-0044, rule 1 of AGENTS.md: a robot value reaches code only through the profile). An adapter block
    that names `full_speed_mps`, `full_turn_rps` or the battery's span is refused: it would override the profile. A robot whose profile declares neither (or that has
    no profile) is refused: the factsheet's maximumSpeed and maximumAngularSpeed are no source of them (RFC-0044 step 4c). The speeds are not measured, so they are assumed values. The battery's 0 % and 100 % are the profile's `battery.empty_mv` and `full_mv` (assumed too); a robot with no profile has no battery percent. The robot's capabilities.sensors name the sensors:
    nxt-web's by port, the EV3's by kind, `range` and `gyro`; the gate reports what it finds, and a declared sensor the brick does not have is left out of
    the state."""

    def __init__(self, cfg, clock=time.monotonic):
        from .robots import ConfigError

        options = cfg.adapter
        self.program: Program | None = None        # the gate's own, from its `hello` (`connect`); a gate that has not answered yet has none
        locomotion = cfg.profile.data.get("locomotion", {}) if cfg.profile is not None else {}
        self.drive = not (cfg.profile is not None and (cfg.profile.data.get("body") or {}).get("drive") == NO_DRIVE)      # body.drive none is a robot with no drive (the bench rig), declared in its profile: nothing to turn a speed into
        if "url" in options:
            raise ConfigError(f"{cfg.id}: the LEGO adapter reaches the gate socket, not nxt-web's HTTP API (RFC-0033 gap 4): name "
                              f"\"gate\": \"host:port\" in the adapter block instead of \"url\"")
        named = [k for k in ("full_speed_mps", "full_turn_rps", "battery_empty_mv", "battery_full_mv") if k in options]
        if named:
            raise ConfigError(f"{cfg.id}: the adapter block names {', '.join(named)}, which would override the profile of robot {cfg.robot!r}: "
                              f"a robot's speeds come only from its profile (locomotion.cruise_mps and yaw_max_rad_s; RFC-0044, rule 1), and the battery's span "
                              f"is not a setting of the adapter's")
        self._env = getattr(cfg, "environments", None)      # a robot with installation entries: the host service's addresses, while it is up
        self._robot = cfg.robot
        if self._env is not None:
            self._gate_static = self._nav_static = None
        else:
            gate = options.get("gate") or self._connection(cfg, ConfigError)
            if gate is None:
                raise ConfigError(f"{cfg.id}: the LEGO adapter needs \"gate\": \"host:port\" in the adapter block (or, for a registered robot, "
                                  f"robots.{cfg.robot or '<robot>'}.connections.nxt-gate or ev3-gate in the installation, or environments entries for "
                                  f"it): it has no default address")
            self._gate_static = self._address(cfg.id, gate, ConfigError)
            self._nav_static = options.get("navigator") or self._navigator(cfg, ConfigError) or DEFAULT_NAVIGATOR
        self.navigator_declared = bool(cfg.capabilities.get("navigator"))
        self.max_vx = locomotion.get("cruise_mps")
        self.max_vyaw = locomotion.get("yaw_max_rad_s")
        if self.drive and (not self.max_vx or not self.max_vyaw):
            missing = [k for k, v in (("cruise_mps", self.max_vx), ("yaw_max_rad_s", self.max_vyaw)) if not v]
            raise ConfigError(f"{cfg.id}: the LEGO adapter needs the profile's locomotion.{' and '.join(missing)} to turn a speed into a track command; "
                              f"{'robot ' + repr(cfg.robot) + ' declares none (its profile says why)' if cfg.profile is not None else 'the robot file points at no profile'}: "
                              f"the factsheet's maximumSpeed and maximumAngularSpeed are no source of them (RFC-0044 step 4c)")
        self.max_vx, self.max_vyaw = (float(self.max_vx), float(self.max_vyaw)) if self.drive else (None, None)
        # the brick's battery in millivolts, as a percent of the profile's span (battery.empty_mv, full_mv; assumed, not measured); a robot with no
        # profile has no span, so no percent
        battery = cfg.profile.data.get("battery") if cfg.profile is not None else None
        self.empty_mv, self.full_mv = (float(battery["empty_mv"]), float(battery["full_mv"])) if battery else (None, None)
        self._declared_sensors = cfg.capabilities.get("sensors", [])      # read by the gate program's own convention once it has said which it is (`sensors`)
        self.clock = clock
        self._gate = None
        self._probe: LegoWire | None = None
        self._probe_lock = threading.Lock()

    def _where(self, key: str) -> str:
        """The host service's address of `key` (`gate`, `referee`) for the robot's chosen environment: ConnectionError, which is what an offline robot
        says, when it is not up."""
        found = self._env.addresses(self._robot)
        if found is None or not found.get(key):
            raise ConnectionError(self._env.why_not(self._robot))
        return found[key]

    @property
    def gate_address(self) -> tuple:
        if self._env is None:
            return self._gate_static
        host, _, port = self._where("gate").rpartition(":")
        return host, int(port)

    @property
    def nav_address(self) -> str:
        return self._nav_static if self._env is None else self._where("referee")

    @property
    def peer(self) -> str:
        """What error messages call the process behind the gate socket."""
        return self.program.peer if self.program is not None else "the LEGO gate"

    @property
    def model(self) -> str:
        return self.program.model if self.program is not None else "LEGO robot"

    @property
    def action_kinds(self) -> dict:
        return self.program.action_kinds if self.program is not None else {}

    @property
    def program_name(self) -> str | None:
        return self.program.name if self.program is not None else None

    @property
    def sensors(self) -> dict:
        """The sensors the profile (or the robot file) declares, by the id the state names them with: {id: (the gate's port, kind)}; the EV3's have
        no port, and which is which is the gate program's."""
        if self.program is not None and self.program.sensors_by_port:
            return {s["id"]: (str(s["port"]), s.get("kind")) for s in self._declared_sensors if "port" in s}
        return {s["id"]: (None, s.get("kind")) for s in self._declared_sensors}

    def _address(self, robot_id: str, text, error) -> tuple:
        host, _, port = str(text).rpartition(":")
        if not host or "/" in host or not port.isdigit() or not 0 < int(port) < 65536:
            raise error(f"{robot_id}: the LEGO gate is host:port, not {text!r}")
        return host, int(port)

    @staticmethod
    def _connection(cfg, error) -> str | None:
        """The gate socket from this machine's installation (`robots.<robot>.connections.nxt-gate` or `ev3-gate`, whichever the robot has: the
        program is not known before the first connection), for a robot file that points at a registered robot; None when it names none."""
        if cfg.robot is None:
            return None
        try:
            inst = installation.load(required=False)
        except installation.InstallationError as exc:
            raise error(f"{cfg.id}: {exc}") from None
        r = inst.robot(cfg.robot) if inst is not None else None
        keys = [p.connection for p in PROGRAMS.values()]
        if r is not None and "nxt-web" in r.connections and not any(k in r.connections for k in keys):
            raise error(f"{cfg.id}: the installation names nxt-web's HTTP address (robots.{cfg.robot}.connections.nxt-web); Mission Control "
                        f"reaches its gate socket now (RFC-0033 gap 4): add robots.{cfg.robot}.connections.nxt-gate, host:port")
        return next((r.connections[k] for k in keys if k in r.connections), None) if r is not None else None

    @staticmethod
    def _navigator(cfg, error) -> str | None:
        """outpost-runner referee's address from this machine's installation (`robots.<robot>.navigator`, as the duck's), for a robot file that points
        at a registered robot; None when it names none."""
        if cfg.robot is None:
            return None
        try:
            inst = installation.load(required=False)
        except installation.InstallationError as exc:
            raise error(f"{cfg.id}: {exc}") from None
        r = inst.robot(cfg.robot) if inst is not None else None
        return r.navigator if r is not None else None

    @property
    def address_text(self) -> str:
        try:
            host, port = self.gate_address
        except ConnectionError:
            return "(no address: the environment is not up)"
        return f"{host}:{port}"

    def connect(self, client: str) -> LegoWire:
        """A new connection to the gate, `hello {client}` answered, its protocol checked (ProtocolError: another is refused) and its name one of
        `PROGRAMS` (another program at that address is refused). The name is the adapter's gate program from then on."""
        address = self.gate_address
        try:
            wire = LegoWire(address, client)
        except ProtocolError:
            raise
        except OSError as exc:
            raise ConnectionError(f"{self.peer} does not answer at {self.address_text}: {exc}") from None
        program = PROGRAMS.get(wire.hello.get("name"))
        if program is None:
            wire.close()
            raise ConnectionError(f"the gate at {self.address_text} says it is {wire.hello.get('name')!r}, not a LEGO gate program ({', '.join(PROGRAMS)})")
        self.program = program
        return wire

    def rpc(self, method: str, params: dict | None = None):
        """One call on the adapter's own connection (state, health, who, the recording, the diagnostics): it needs no lease. Opened
        on first use and again when it has closed, so a restarted gate is found again."""
        with self._probe_lock:
            if self._probe is None or not self._probe.alive:
                self._probe = self.connect(GATE_NAME + "-who")
            wire = self._probe
        return wire.call(method, params)

    def call(self, method: str, params: dict | None = None):
        raise NotImplementedError("a LEGO robot's calls go through its gate (make_gate)")

    def make_gate(self, link) -> LegoGate:
        self._gate = LegoGate(link, self)
        return self._gate

    def make_watcher(self) -> LegoWatcher:
        return LegoWatcher(lambda: self.program, None if self._env is None else (lambda: self._env.placing(self._robot)))

    def make_navigator(self, gate, clock=time.monotonic) -> NavigatorClient:
        """The navigator API of RFC-0014 §3.7 over TCP to outpost-runner referee, as the duck's: the same client, since the server in front of the
        navigator is the same one (RFC-0038 steps 10 and 11). Only a robot whose profile declares a navigator capability is given it (RobotRuntime);
        asked for one on a robot file that declares none, it says so (501)."""
        if not self.navigator_declared:
            raise ApiError(501, "not_built", f"this {self.model}'s robot file declares no navigator capability")
        return NavigatorClient(self.nav_address if self._env is None else (lambda: self.nav_address), clock)

    def watch_url(self, run_key):
        return None

    def tracks(self, vx: float, vyaw: float) -> tuple:
        if not self.drive:
            raise ApiError(409, "no_drive", f"{self._robot} has no drive: its profile declares body.drive none")
        fwd = max(-1.0, min(1.0, float(vx) / self.max_vx)) * FULL
        turn = max(-1.0, min(1.0, float(vyaw) / self.max_vyaw)) * FULL / 2
        return _clamp(fwd - turn), _clamp(fwd + turn)

    def _read(self, method: str) -> dict:
        """A read on the gate: one that fails is the gate not answering, whatever the reason it gives (a brick whose link broke included)."""
        try:
            return self.rpc(method)
        except (ProtocolError, ConnectionError):
            raise
        except (OSError, RuntimeError, GateError) as exc:
            raise ConnectionError(f"{self.peer} does not answer at {self.address_text}: {exc}") from None

    def _status(self) -> dict:
        st = self._read("robot.state")
        if not st.get("connected"):
            raise ConnectionError(f"{self.peer} {'has no brick' if self.program.records else 'cannot read the brick'}: {st.get('error') or 'not connected'}")
        return st

    def battery_pct(self, mv) -> int | None:
        if mv is None or self.empty_mv is None:
            return None
        return int(round(max(0.0, min(1.0, (mv - self.empty_mv) / (self.full_mv - self.empty_mv))) * 100))

    def _sensors(self, st: dict) -> dict:
        """What the declared sensors read, one that the gate does not report left out, never made up. nxt-web's: each sensor's newest reading, from its
        sampler (`sensors`, by port; another program that owns the brick leaves it out), an ultrasonic reading 255 cm when nothing is in range. The EV3's:
        `range` in metres (None for nothing in range), `gyro` as an angle in degrees and a rate in degrees per second."""
        out = {}
        for sid, (port, kind) in self.sensors.items():
            if self.program.sensors_by_port:
                reading = (st.get("sensors") or {}).get(port)
                if reading is None:
                    continue
                if kind == "range":
                    cm = reading.get("value")
                    out[sid] = {"range_m": None if cm is None or cm >= 255 else round(cm / 100, 2)}
                else:
                    out[sid] = {"value": reading.get("value"), "label": reading.get("label")}
                if reading.get("error"):
                    out[sid]["error"] = reading["error"]
            elif kind == "range" and st.get("has_range"):
                out[sid] = {"range_m": st.get("range_m")}
            elif kind == "gyro" and st.get("gyro"):
                out[sid] = {"angle_deg": st["gyro"]["angle"], "rate_dps": st["gyro"]["rate"]}
        return out

    def state(self) -> dict:
        st = self._status()
        stops = st.get("stops") or {}
        # the tracks the gate last commanded; a brick that stopped itself (the obstacle, the deadman) is not moving, whatever was asked
        halted = bool(stops.get("deadman_stop") or stops.get("obstacle_stop"))
        left, right = st.get("left", 0), st.get("right", 0)
        vx = 0.0 if halted or not self.drive else (left + right) / 2 / FULL * self.max_vx
        vyaw = 0.0 if halted or not self.drive else (right - left) / FULL * self.max_vyaw
        number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)         # noqa: E731
        joints = {n: a for n, a in (st.get("joints") or {}).items() if number(a)}     # the angles the gate measures: the tracks' (and nxt-web's shooter's) motors
        velocities = {n: v for n, v in (st.get("joint_velocities") or {}).items() if number(v)}        # their measured speeds, rad/s
        powers = {n: p for n, p in (st.get("powers") or {}).items() if number(p)}      # the duty cycles they were commanded: percent, a power and not an angle
        ports = {n: p for n, p in (st.get("motors") or {}).items() if isinstance(p, str)}      # which port each of those motors is on
        rec = st.get("recording")
        miniview = (rec or {}).get("miniview") or {}
        gate = self._gate
        # the run nxt-web is recording (ours for a drive session, or one started on its page): its key is the Observatory's
        recording = None if rec is None else {"name": rec["name"], "rows": rec["rows"], "run": miniview.get("key"),
                                              "run_error": miniview.get("error"), "ours": gate is not None and gate.recorded == rec["name"]}
        mode = st.get("mode") if self.program.mode_from_gate else None
        # flags are the conditions that make it not fit to go: the running program is a fact, not a flag, so it stands beside them
        return {"recording": recording, "recording_error": gate.record_error if gate is not None else None, "velocity": {"vx": round(vx, 4), "vyaw": round(vyaw, 4)},
                "mode": mode or ("stopped" if halted and (left or right) else "moving" if left or right else "idle"),
                "tracks": {"left": left, "right": right},
                **({"positions": st["positions"]} if "positions" in st else {}),
                "link": st.get("link"), "battery_mv": st.get("battery_mv"), "battery_pct": self.battery_pct(st.get("battery_mv")),
                "fake": bool(st.get("fake")), "program": st.get("program"),
                "sensors": self._sensors(st),
                **({"joints": joints} if joints else {}),
                **({"joint_velocities": velocities} if velocities else {}),
                **({"joint_powers": powers} if powers else {}),
                **({"joint_ports": ports} if ports else {}),
                "flags": {"deadman_stop": bool(stops.get("deadman_stop")), "obstacle_stop": bool(stops.get("obstacle_stop"))}}

    # --- RFC-0032: what the brick is and runs, from what the gate already says; the file names the one action (`fire`), here only its kind ---

    @staticmethod
    def _what_simulates(st: dict) -> dict:
        """What the gate says stands in for the brick: the engine under a simulator, else whether it is the plain fake (nothing moves)."""
        sim = st.get("simulator")
        return {"simulated": True, "engine": sim.get("engine")} if sim else {"fake": bool(st.get("fake"))}

    def facts(self) -> dict:
        st = self._status()
        p = self.program
        interface = {"link": st.get("link"), "link_detail": st.get("link_detail"), **self._what_simulates(st), "via": p.name}
        if not p.records:
            health = self._read("robot.health")
            wire = self._probe
            hello = wire.hello if wire is not None else {}
            interface["link_detail"] = health.get("link_detail")
            return {"identity": {"model": p.model, "name": st.get("name")},
                    "software": [{"name": hello.get("name", p.name), "running": hello.get("version"), "installed": None}],
                    "interface": interface,
                    "battery": {"mv": st.get("battery_mv"), "pct": self.battery_pct(st.get("battery_mv"))},
                    "behaviours": [], "absent": []}
        out = {"identity": {"model": p.model, "name": st.get("name")},
               "software": [], "interface": interface,
               "battery": {"mv": st.get("battery_mv"), "pct": self.battery_pct(st.get("battery_mv"))},
               "behaviours": [{"slot": "program", "artefact": {"kind": "rxe", "origin": "local", "name": st["program"]}}] if st.get("program") else [],
               "absent": []}
        try:       # the firmware is in nxt-web's diagnostics, not its status
            firmware = self._read("robot.diagnostics").get("firmware")
        except (OSError, RuntimeError) as exc:
            firmware = None
            out["absent"].append({"part": "software", "reason": f"nxt-web's diagnostics did not answer: {exc}"})
        if firmware:
            out["software"].append({"name": "nxt-firmware", "running": firmware, "installed": None})
        return out

    def health(self) -> dict:
        st = self._read("robot.health")
        if not st.get("ok"):
            raise ConnectionError(f"{self.peer} {'has no brick' if self.program.records else 'cannot read the brick'}: {st.get('error') or ('not connected' if self.program.records else 'not ok')}")
        return {"ok": True, "battery_mv": st.get("battery_mv"), "battery_pct": self.battery_pct(st.get("battery_mv")), "link": st.get("link")}

    def map(self) -> dict:
        raise ApiError(404, "no_map", f"the {self.model} has no map")

    def map_version(self) -> int:
        return 0

    def sighting(self) -> dict:
        raise ApiError(404, "no_recogniser", f"the {self.model} has no camera")
