"""The EV3's gate (RFC-0036 section 2.2): the NXT gate's protocol, served by one program on the brick under ev3dev.

JSON-RPC 2.0, one object per line, over TCP, as nxt-web's gate socket (robots/nxt-shooterbot/src/outpost_brick/gate.py) and robotgate speak it.
Standard library only, written for Python 3.5 (believed to be what ev3dev's last release ships; not verified on a brick): no
f-strings, no variable annotations, no dataclasses, no `secrets`. tests/test_py35_syntax.py holds the file to that. It cannot import
anything of the lab's on the brick, and the brick gets one file: the server it shares with nxt-web (the lease, the JSON-RPC protocol, the
error table, libs/gateserver's outpost_gate.core) is carried below as a verbatim copy between BEGIN and END markers, written by
vendor_gate.py and held equal to the library's file by tests/test_vendored_gate.py; tests/test_constants.py checks its protocol number and
error codes against robotgate and runfile.

There is no authentication: anyone who can reach the port can drive the robot. It binds 127.0.0.1 unless told otherwise; on the brick
pass --host with the address of the USB or Wi-Fi link, on a network you trust.

| method | lease | answers |
| --- | --- | --- |
| `hello {client}` | no | `{name, version, protocol}` |
| `gate.who` | no | `{protocol, holder, lease_id, since?, expires_in_s?}` |
| `gate.acquire`, `gate.takeover` | | `{protocol, lease_id, expires_in_s}` |
| `gate.keepalive` | yes | the same |
| `gate.release` | yes | `{protocol, ok}` |
| `robot.move {left, right}` | yes | `{ok}`: each side in percent, -100 to 100 |
| `robot.stop` | no | `{ok, confirmed, errors}` |
| `robot.state` | no | the two duty cycles, positions, joints, gyro, range, `sensors` (by port, `{kind, value, ...}`: the NXT gate's shape), battery, mode, `fake`, `simulated`, and `simulator {engine}` when the hardware says it is simulated (ev3_sim.py's); the ports `motors`, the NXT's `tacho` by port, `powers`, `speeds` and `joint_velocities`; `age_s`, how long ago the sensors were read (up to SENSOR_EVERY_S and a tick) |
| `robot.health` | no | `{ok, error, battery_mv, link, link_detail}` |
| `fake.set {...}` | no | `{ok}`: with --fake only, sets the simulated sensors and wheel positions |

Not served, unlike the NXT's: its recording and diagnostics methods (robot.record.*, robot.diagnostics).

The two deadmen of docs/wip/NXT-MVP1.md live here, on the brick: no `robot.move` for 0.6 s brakes the motors, and a range sensor
under 15 cm stops forward motion (turning and reversing stay allowed). A range sensor that cannot be read stops forward motion as
well: unseen is not clear. A closed connection that held the lease brakes them too."""

import argparse
import glob
import math
import signal
import sys

# BEGIN outpost_gate.core: the gate programs' one server (imports collections, json, os, socketserver, threading, time)
import collections
import hmac
import ipaddress
import json
import os
import socket
import socketserver
import threading
import time

PROTOCOL = 1                # robotgate.PROTOCOL
LEASE_S = 20.0              # robotgate.LEASE_SECONDS: 10 to 30 s (RFC-0017 section 3.3)
PARSE_ERROR = -32700        # runfile.jsonrpc's table
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INTERNAL_ERROR = -32603
REFUSED = -32000
UNNAMED = "unnamed client"
REMEMBERED_ENDS = 64        # sessions whose lease ended, kept to refuse them with the reason
TOKEN_ENV = "OUTPOST_HOST_TOKEN"        # the host service's own name for its token: the gate it starts gets it in its environment, never as an argument
OPEN_WITHOUT_TOKEN = ("robot.stop",)    # STOP only ever makes the robot safer: open to anyone, as Mission Control's STOP is


class GateError(Exception):
    """A refusal the gate means: -32000, `data {gate: code, protocol}` (robotgate.GateError). `code` is for programs, the message for people."""

    def __init__(self, code, message, **data):
        super(GateError, self).__init__(message)
        self.code = code
        self.data = data

    def to_rpc(self):
        data = {"gate": self.code, "protocol": PROTOCOL}
        data.update(self.data)
        return {"code": REFUSED, "message": str(self), "data": data}


class UnknownMethod(Exception):
    pass


def _error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def answer(line, call):
    """The reply to one request line, in runfile.jsonrpc.answer's terms: `call(method, params)` gives the result, what it raises the error."""
    try:
        req = json.loads(line.decode("utf-8") if isinstance(line, bytes) else line)
    except ValueError as exc:
        return _error(None, PARSE_ERROR, "not JSON: {}".format(exc))
    if not isinstance(req, dict):
        return _error(None, INVALID_REQUEST, "a request is a JSON object")
    rid = req.get("id")
    if not isinstance(req.get("method"), str):
        return _error(rid, INVALID_REQUEST, "a request names its method")
    params = req.get("params") or {}
    if not isinstance(params, dict):
        return _error(rid, INVALID_REQUEST, "params must be an object")
    try:
        return {"jsonrpc": "2.0", "id": rid, "result": call(req["method"], params)}
    except UnknownMethod as exc:
        return _error(rid, METHOD_NOT_FOUND, "no method {!r}".format(str(exc)))
    except GateError as exc:
        return {"jsonrpc": "2.0", "id": rid, "error": exc.to_rpc()}
    except Exception as exc:            # noqa - every error is the caller's answer
        return _error(rid, INTERNAL_ERROR, "{}: {}".format(type(exc).__name__, exc))


class Conn(object):
    """One client connection: the name it said in `hello`, and the session of its last lease (kept after the lease ended, so the refusal can say why)."""

    def __init__(self):
        self.client = None
        self.session = None
        self.authorised = False

    @property
    def name(self):
        return self.client or UNNAMED


class Lease(object):
    """The exclusive control lock: one driver at a time. `stop` stops the motors and is called first at every end of a lease; `event(kind, **detail)`
    is the program's command log; `mutex` is the program's own lock when it wants one lock over the lease and the motors, so a deadman and a move
    never interleave. `no_lease_hint` finishes the refusal a client with no lease gets."""

    def __init__(self, stop, clock=time.monotonic, wall=time.time, lease_s=LEASE_S, takeover_names=(), event=None, mutex=None,
                 no_lease_hint="(gate.acquire); STOP stays open"):
        self._stop = stop
        self._clock = clock
        self._wall = wall
        self.lease_s = lease_s
        self.takeover_names = frozenset(takeover_names)
        self._event = event or (lambda kind, **detail: None)
        self._mutex = mutex or threading.RLock()
        self._no_lease_hint = no_lease_hint
        self._lease_id = 0
        self._session = None
        self._client = None
        self._since = 0.0
        self._renewed = 0.0
        self._ended = collections.OrderedDict()

    def acquire(self, client):
        with self._mutex:
            self.tick()
            if self._session is not None:
                raise self._held()
            return self._grant(client)

    def takeover(self, client):
        with self._mutex:
            self.tick()
            if client not in self.takeover_names:
                raise GateError("not_allowed", "{} is not on the takeover list".format(client))
            if self._session is not None:
                self._end("taken_over_by {}".format(client), "lock taken over", by=client)
            return self._grant(client)

    def release(self, session):
        with self._mutex:
            self.tick()
            if session is None or session != self._session:
                raise GateError("not_holder", "this session does not hold the lock")
            self._end("released", "lock released")

    def disconnect(self, session):
        """The gate socket's connection closed: if its session holds the lock, the lease ends with it (RFC-0017 section 3.4), the motors
        stopped first. A session that holds nothing (never acquired, ended, or an HTTP client's) changes nothing."""
        with self._mutex:
            self.tick()
            if session is not None and session == self._session:
                self._end("disconnected", "lock ended by disconnect")

    def stop_from(self, client):
        """STOP from anyone: it ends the lease and latches (the holder's next command is refused). The caller stops the motors itself, held or not."""
        with self._mutex:
            self.tick()
            if self._session is not None:
                self._end("stopped_by {}".format(client), "lock ended by stop", by=client)

    def check(self, session, what="motion"):
        """Called before every command that moves the robot. Renews the holder's lease."""
        with self._mutex:
            self.tick()
            if session is not None and session == self._session:
                self._renewed = self._clock()
                return
            if session is not None:
                reason = self._ended.get(session)
                if reason is not None:
                    raise GateError("lease_ended", "your lease ended: {}; acquire again".format(reason), reason=reason)
                raise GateError("no_lease", "unknown session: acquire the lock first")
            if self._session is not None:
                raise self._held()
            raise GateError("no_lease", "no lease: take the control lock first {}".format(self._no_lease_hint))

    def keepalive(self, session):
        self.check(session, "keepalive")
        if session is None:
            raise GateError("no_lease", "keepalive needs the holder's session")
        return {"lease_id": self._lease_id, "expires_in_s": self.lease_s}

    def tick(self):
        with self._mutex:
            if self._session is not None and self._clock() - self._renewed > self.lease_s:
                self._end("expired", "no command for {:g} s".format(self.lease_s))

    def who(self):
        with self._mutex:
            self.tick()
            if self._session is None:
                return {"holder": None, "lease_id": self._lease_id}
            return {"holder": self._client, "since": self._since, "lease_id": self._lease_id,
                    "expires_in_s": round(max(0.0, self.lease_s - (self._clock() - self._renewed)), 3)}

    def _grant(self, client):
        self._lease_id += 1
        self._session = os.urandom(8).hex()
        self._client = client
        self._since = self._wall()
        self._renewed = self._clock()
        self._event("lock acquired", client=client, lease_id=self._lease_id)
        return {"session": self._session, "lease_id": self._lease_id, "expires_in_s": self.lease_s}

    def _end(self, reason, text, **extra):
        """Every end of a lease stops the motors first, then frees the robot."""
        try:
            self._stop()
        except Exception as exc:        # noqa - the lease ends anyway; the log says what the motors did
            self._event("lock stop", ok=False, error="{}: {}".format(type(exc).__name__, exc))
        self._ended[self._session] = reason
        while len(self._ended) > REMEMBERED_ENDS:
            self._ended.popitem(last=False)
        self._event(text, client=self._client, lease_id=self._lease_id, reason=reason, **extra)
        self._session = None
        self._client = None

    def _held(self):
        return GateError("held", "driven by {} since {}".format(self._client, time.strftime("%H:%M", time.localtime(self._since))),
                         holder=self._client, since=self._since)


def is_loopback(host):
    """Whether a bind address is loopback only: an address that is, or a name every address of which is. "" and 0.0.0.0 bind every interface."""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    try:
        found = set(ipaddress.ip_address(i[4][0]).is_loopback for i in socket.getaddrinfo(host, None))
    except (OSError, ValueError):
        return False
    return found == set([True])


def hello(conn, params, name, version):
    """`hello {client}`: names the connection, answers `{name, version, protocol}`."""
    client = params.get("client")
    if isinstance(client, str) and client.strip():
        conn.client = client.strip()
    return {"name": name, "version": version, "protocol": PROTOCOL}


def gate_method(lease, conn, method, event=None):
    """The `gate.*` methods over a Lease: who, acquire, takeover, keepalive, release. `event(kind, **detail)` is the program's log of who took
    and gave the lock and what was refused (who and keepalive are not logged: a client polls them)."""
    action = method[len("gate."):]
    try:
        if method == "gate.who":
            reply = lease.who()
        elif method in ("gate.acquire", "gate.takeover"):
            got = lease.takeover(conn.name) if method == "gate.takeover" else lease.acquire(conn.name)
            conn.session = got["session"]
            if event:
                event("lock", action=action, client=conn.name)
            reply = {"lease_id": got["lease_id"], "expires_in_s": got["expires_in_s"]}
        elif method == "gate.keepalive":
            reply = lease.keepalive(conn.session)
        elif method == "gate.release":
            lease.release(conn.session)
            if event:
                event("lock", action=action, client=conn.name)
            reply = {"ok": True}
        else:
            raise UnknownMethod(method)
    except GateError as exc:
        if event and action not in ("who", "keepalive"):
            event("lock", ok=False, error=str(exc), lock=exc.code, action=action, client=conn.name)
        raise
    out = {"protocol": PROTOCOL}
    out.update(reply)
    return out


class Handler(socketserver.StreamRequestHandler):
    """One line in, one line out; the connection's end gives its lease up. `server.gate` has `call(conn, method, params)` and `disconnect(session)`."""

    def handle(self):
        conn = Conn()
        try:
            for line in self.rfile:
                line = line.strip()
                if line:
                    reply = answer(line, lambda method, params: self.server.call(conn, method, params))
                    self.wfile.write((json.dumps(reply) + "\n").encode("utf-8"))
        except (OSError, ValueError):
            pass
        finally:
            self.server.gate.disconnect(conn.session)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, host, port, gate=None, token=None):
        """Binds now, so a port in use stops the program before it touches its robot; `attach` gives it the gate it fronts if it was not given one.
        Bound beyond loopback (ADR-0040 decision 11) it needs a token, `token` or $OUTPOST_HOST_TOKEN, and does not start without one: a connection's methods
        are then refused `unauthorized` until its `hello` carries the token. On loopback it is open and the token, if any, is ignored."""
        self.token = None
        if not is_loopback(host):
            self.token = token or os.environ.get(TOKEN_ENV) or None
            if not self.token:
                raise ValueError("the gate is bound to {!r}, beyond loopback: set ${} (a connection's `hello` must carry it) or bind 127.0.0.1".format(host, TOKEN_ENV))
        socketserver.ThreadingTCPServer.__init__(self, (host, port), Handler)
        self.gate = gate

    def call(self, conn, method, params):
        """The gate's `call`, behind the token when there is one: `hello {token}` authorises the connection (the gate program never sees the token)."""
        if self.token and not conn.authorised:
            given = params.get("token") if method == "hello" else None
            if given is not None:
                if not hmac.compare_digest(str(given).encode("utf-8"), self.token.encode("utf-8")):
                    raise GateError("unauthorized", "the token is wrong")
                conn.authorised = True
            elif method != "hello" and method not in OPEN_WITHOUT_TOKEN:
                raise GateError("unauthorized", "this gate is reachable beyond loopback: `hello` with the token first (${})".format(TOKEN_ENV))
        if method == "hello" and "token" in params:
            params = dict((k, v) for k, v in params.items() if k != "token")
        return self.gate.call(conn, method, params)

    def attach(self, gate):
        self.gate = gate

    def serve_in_background(self):
        thread = threading.Thread(target=self.serve_forever, name="gate-socket", daemon=True)
        thread.start()
        return thread
# END outpost_gate.core

NAME = "ev3-gate"
VERSION = "1"

DEADMAN_S = 0.6
MIN_RANGE_CM = 15.0
TICK_S = 0.02               # how often the watchdog looks; the deadman is late by at most this
SENSOR_EVERY_S = 0.05
FULL = 100


def port_letter(address):
    """ev3dev's address `outB` as the brick's own letter, `B`."""
    return address[3:] if address.startswith("out") else address


# --- the hardware: ev3dev's sysfs, or memory ---------------------------------------------------------------------------------------

class FakeHardware(object):
    """The brick in memory: records the duty cycles and holds what the sensors read, set by a test."""

    fake = True

    def __init__(self, gyro=True, ranger=True, left="outB", right="outC"):
        self.ports = [port_letter(left), port_letter(right)]
        self.duty = [0, 0]
        self.braked = 0                     # how many times the motors were braked
        self.positions = [0, 0]
        self.speeds = [0.0, 0.0]            # degrees per second
        self.battery_mv = 7400
        self.range_cm = None                # None: nothing in range
        self.has_gyro, self.has_range = gyro, ranger
        self.gyro = [0.0, 0.0]              # angle, rate
        self.sensors = {}                   # port -> a sensor's reading as `fake.set` gave it (colour, infrared, touch); the ultrasonic is made from range_cm
        self.failing = None                 # a message: every read says it

    def set_duty(self, left, right):
        self.duty = [left, right]

    def brake(self):
        self.duty = [0, 0]
        self.braked += 1

    def read(self):
        if self.failing:
            raise IOError(self.failing)
        sensors = dict(self.sensors)
        if self.has_range and "4" not in sensors:
            sensors["4"] = {"kind": "ultrasonic", "unit": "cm", "value": self.range_cm}
        return {"positions": list(self.positions), "speeds": list(self.speeds),
                "gyro": {"angle": self.gyro[0], "rate": self.gyro[1]} if self.has_gyro else None,
                "range_cm": self.range_cm if self.has_range else None, "has_range": self.has_range,
                "sensors": sensors, "battery_mv": self.battery_mv}

    def apply(self, params):
        """`fake.set`: only the keys given change."""
        if "range_cm" in params:
            self.range_cm = None if params["range_cm"] is None else float(params["range_cm"])
        if "battery_mv" in params:
            self.battery_mv = int(params["battery_mv"])
        if "positions" in params:
            self.positions = [int(params["positions"]["left"]), int(params["positions"]["right"])]
        if "speeds" in params:
            self.speeds = [float(params["speeds"]["left"]), float(params["speeds"]["right"])]
        if "gyro_angle" in params:
            self.gyro[0] = float(params["gyro_angle"])
        if "gyro_rate" in params:
            self.gyro[1] = float(params["gyro_rate"])
        if "sensors" in params:
            self.sensors = dict(params["sensors"])
        if "failing" in params:
            self.failing = params["failing"] or None


class Ev3devHardware(object):
    """ev3dev's sysfs, from its documentation (docs.ev3dev.org, "Motors" and "Sensors"): not verified on a brick.

    Motors: /sys/class/tacho-motor/motorN, found by `address` (outA..outD); duty_cycle_sp then `command` run-direct, `stop_action`
    brake then `command` stop. Sensors: /sys/class/lego-sensor/sensorN, found by `driver_name`: lego-ev3-gyro, lego-ev3-us,
    lego-ev3-ir, lego-ev3-color, lego-ev3-touch; the port of one is the number its `address` ends in (ev3-ports:in4). Battery: /sys/class/power_supply/lego-ev3-battery/voltage_now, in microvolts."""

    fake = False

    def __init__(self, left="outB", right="outC", root="/sys/class"):
        self.root = root
        self.ports = [port_letter(left), port_letter(right)]
        self.motors = [self._find("tacho-motor", "address", left), self._find("tacho-motor", "address", right)]
        for m in self.motors:
            self._write(m, "stop_action", "brake")
        self.gyro_dir = self._find("lego-sensor", "driver_name", "lego-ev3-gyro", required=False)
        self.us_dir = self._find("lego-sensor", "driver_name", "lego-ev3-us", required=False)
        self.ir_dir = self._find("lego-sensor", "driver_name", "lego-ev3-ir", required=False)
        self.color_dir = self._find("lego-sensor", "driver_name", "lego-ev3-color", required=False)
        self.touch_dir = self._find("lego-sensor", "driver_name", "lego-ev3-touch", required=False)
        if self.gyro_dir:
            self._write(self.gyro_dir, "mode", "GYRO-G&A")      # value0 angle in degrees, value1 rate in degrees per second
        if self.us_dir:
            self._write(self.us_dir, "mode", "US-DIST-CM")
        elif self.ir_dir:
            self._write(self.ir_dir, "mode", "IR-PROX")
        self.has_range = bool(self.us_dir or self.ir_dir)
        self.has_gyro = bool(self.gyro_dir)

    def _find(self, kind, attribute, wanted, required=True):
        for d in sorted(glob.glob(os.path.join(self.root, kind, "*"))):
            if self._read(d, attribute) == wanted:
                return d
        if required:
            raise RuntimeError("no {} with {} {} under {}".format(kind, attribute, wanted, self.root))
        return None

    @staticmethod
    def _read(directory, name):
        with open(os.path.join(directory, name)) as f:
            return f.read().strip()

    @staticmethod
    def _write(directory, name, value):
        with open(os.path.join(directory, name), "w") as f:
            f.write(str(value))

    def set_duty(self, left, right):
        for m, duty in zip(self.motors, (left, right)):
            self._write(m, "duty_cycle_sp", duty)
            self._write(m, "command", "run-direct")

    def brake(self):
        """Both motors are told to stop even if the first write fails."""
        error = None
        for m in self.motors:
            try:
                self._write(m, "stop_action", "brake")
                self._write(m, "command", "stop")
            except (IOError, OSError) as exc:
                error = error or exc
        if error:
            raise error

    def _deg_per_s(self, motor):
        """The tacho's `speed` is in counts per second; count_per_rot says how many counts a turn is (360 on the large and medium motors)."""
        return float(self._read(motor, "speed")) * 360.0 / float(self._read(motor, "count_per_rot"))

    def _value(self, directory, index=0):
        return float(self._read(directory, "value{}".format(index))) / (10 ** int(self._read(directory, "decimals")))

    def _port(self, directory):
        """The port a sensor is plugged into: the number its `address` ends in (ev3-ports:in4 is 4)."""
        return self._read(directory, "address").rsplit("in", 1)[-1]

    def _sensors(self):
        """Every sensor the gate knows by its driver, by port, in the NXT gate's words (`{kind, value, ...}`): what is read, never a conversion. A colour or infrared sensor is said in the mode its `mode` file gives; the gate sets none (only the gyro's and the ultrasonic's, or the infrared's alone, as it always did)."""
        out = {}
        if self.us_dir:
            cm = self._value(self.us_dir)
            out[self._port(self.us_dir)] = {"kind": "ultrasonic", "unit": "cm", "value": None if cm >= 255 else cm}
        if self.color_dir:
            out[self._port(self.color_dir)] = {"kind": "color", "mode": self._read(self.color_dir, "mode"), "value": self._value(self.color_dir)}
        if self.ir_dir:
            out[self._port(self.ir_dir)] = {"kind": "infrared", "mode": self._read(self.ir_dir, "mode"), "value": self._value(self.ir_dir)}
        if self.touch_dir:
            out[self._port(self.touch_dir)] = {"kind": "touch", "value": int(self._value(self.touch_dir))}
        return out

    def read(self):
        range_cm = None
        if self.us_dir:
            cm = self._value(self.us_dir)
            range_cm = None if cm >= 255 else cm        # the sensor says 255 cm for nothing in range
        elif self.ir_dir:
            pct = self._value(self.ir_dir)
            range_cm = None if pct >= 100 else pct * 0.7        # IR-PROX is 0 to 100 percent of about 70 cm
        gyro = None
        if self.gyro_dir:
            gyro = {"angle": self._value(self.gyro_dir, 0), "rate": self._value(self.gyro_dir, 1)}
        mv = int(self._read(os.path.join(self.root, "power_supply", "lego-ev3-battery"), "voltage_now")) // 1000
        return {"positions": [int(self._read(m, "position")) for m in self.motors], "speeds": [self._deg_per_s(m) for m in self.motors], "gyro": gyro,
                "range_cm": range_cm, "has_range": self.has_range, "sensors": self._sensors(), "battery_mv": mv}


# --- the gate: lease, deadmen, methods ---------------------------------------------------------------------------------------------

class Gate(object):
    """The EV3's methods and its two deadmen. The lease rules are outpost_gate's (one holder, a lease tied to its connection, a takeover
    list, STOP from anyone), the same nxt-web serves. One lock guards the lease and the motors, so a deadman and a move never interleave."""

    def __init__(self, hardware, takeover_names=(), clock=time.monotonic, wall=time.time, lease_s=LEASE_S):
        self.hw = hardware
        self.clock = clock
        self.mutex = threading.RLock()
        self.lease = Lease(self._brake, clock=clock, wall=wall, lease_s=lease_s, takeover_names=takeover_names, mutex=self.mutex)
        self.duty = [0, 0]
        self.last_move = clock()
        self.stops = {"deadman_stop": False, "obstacle_stop": False}
        self.reading = None             # the newest sensor read
        self.reading_at = 0.0
        self.read_at = None         # when the reading was taken; reading_at goes back to 0 to ask for a new one
        self.read_error = None
        self.last_error = None          # the newest motor error

    # -- the motors
    def _drive(self, left, right):
        self.hw.set_duty(left, right)
        self.duty = [left, right]

    def _brake(self):
        """Always latches the duty at zero, whatever the hardware said."""
        self.duty = [0, 0]
        try:
            self.hw.brake()
        except Exception as exc:        # noqa - the caller reports it; the motors are as stopped as they can be made
            self.last_error = "{}: {}".format(type(exc).__name__, exc)
            raise

    def disconnect(self, session):
        """The connection closed: a lease it held ends with it, the motors braked first."""
        self.lease.disconnect(session)

    # -- the watchdog
    def tick(self):
        """The deadman and the range stop; called by the watchdog thread every TICK_S, and by tests."""
        with self.mutex:
            self.lease.tick()
            now = self.clock()
            if now - self.reading_at >= SENSOR_EVERY_S:
                self._sense(now)
            if (self.duty[0] or self.duty[1]) and now - self.last_move > DEADMAN_S:
                self.stops["deadman_stop"] = True
                self._safe_brake()
            elif self._forward() and self._too_close():
                self.stops["obstacle_stop"] = True
                self._safe_brake()

    def _sense(self, now):
        self.reading_at = self.read_at = now
        try:
            self.reading = self.hw.read()
            self.read_error = None
        except Exception as exc:        # noqa - health says it; a sensor that cannot be read is not "nothing ahead"
            self.reading = None
            self.read_error = "{}: {}".format(type(exc).__name__, exc)

    def _safe_brake(self):
        try:
            self._brake()
        except Exception:               # noqa - last_error has it, robot.health says it
            pass

    def _forward(self):
        return self.duty[0] + self.duty[1] > 0

    def _too_close(self):
        if self.reading is None:
            return bool(getattr(self.hw, "has_range", False))       # a range sensor that cannot be read is not "nothing ahead"
        cm = self.reading.get("range_cm")
        return cm is not None and cm < MIN_RANGE_CM

    # -- the methods
    def call(self, conn, method, params):
        if method == "hello":
            return hello(conn, params, NAME, VERSION)
        with self.mutex:
            if method.startswith("gate."):
                return gate_method(self.lease, conn, method)
            if method == "robot.move":
                return self._move(conn, params)
            if method == "robot.stop":
                return self._stop(conn)
            if method == "robot.state":
                return self._state()
            if method == "robot.health":
                return self._health()
            if method == "fake.set" and getattr(self.hw, "fake", False):
                self.hw.apply(params)
                self.reading_at = 0.0       # the next tick reads it
                return {"ok": True}
        raise UnknownMethod(method)

    def _move(self, conn, params):
        self.lease.check(conn.session)
        if getattr(self.hw, "drive", True) is False:       # a robot with no drive (the simulated bench rig): refused before anything is reset
            raise GateError("no_drive", "this robot has no drive: its profile declares body.drive none, so robot.move is refused")
        try:
            left, right = (max(-FULL, min(FULL, int(params.get(k, 0)))) for k in ("left", "right"))
        except (TypeError, ValueError):
            raise GateError("bad_params", "left and right are whole numbers, percent, -100 to 100")
        self.last_move = self.clock()
        self.stops = {"deadman_stop": False, "obstacle_stop": False}
        if left + right > 0:
            self._sense(self.last_move)         # a fresh read: the cached one may be up to SENSOR_EVERY_S old
        if left + right > 0 and self._too_close():
            self.stops["obstacle_stop"] = True
            self._brake()
            return {"ok": True}
        self._drive(left, right)
        return {"ok": True}

    def _stop(self, conn):
        """STOP is never refused: it ends the lease, and a motor that will not stop is `confirmed: false` with the reason."""
        errors = []
        with self.mutex:
            self.lease.tick()
            try:
                self._brake()
            except Exception as exc:        # noqa
                errors.append("{}: {}".format(type(exc).__name__, exc))
            self.lease.stop_from(conn.name)
        return {"ok": True, "confirmed": not errors, "errors": errors}

    def _state(self):
        r = self.reading or {}
        halted = self.stops["deadman_stop"] or self.stops["obstacle_stop"]
        moving = bool(self.duty[0] or self.duty[1])
        cm = r.get("range_cm")
        ports = getattr(self.hw, "ports", ("B", "C"))
        speeds = r.get("speeds") or [0.0, 0.0]
        wheels = bool(r) and r.get("positions") is not None       # a robot with no drive (the simulated bench rig) reads no tachos
        out = {"connected": self.read_error is None, "error": self.read_error, "name": NAME, "fake": bool(getattr(self.hw, "fake", False)),
                "simulated": bool(getattr(self.hw, "simulated", False)),
                "left": self.duty[0], "right": self.duty[1],
                "positions": {"left": r["positions"][0], "right": r["positions"][1]} if wheels else None,
                "joints": {"left": round(math.radians(r["positions"][0]), 5), "right": round(math.radians(r["positions"][1]), 5)} if wheels else None,
                "motors": {"left": ports[0], "right": ports[1]},
                "tacho": {ports[0]: r["positions"][0], ports[1]: r["positions"][1]} if wheels else None,
                "powers": {"left": self.duty[0], "right": self.duty[1]},
                "speeds": {"left": speeds[0], "right": speeds[1]} if wheels else None,
                "joint_velocities": {"left": round(math.radians(speeds[0]), 5), "right": round(math.radians(speeds[1]), 5)} if wheels else None,
                "gyro": r.get("gyro"),
                "range_m": None if cm is None else round(cm / 100.0, 3), "has_range": bool(r.get("has_range")), "sensors": r.get("sensors") or {},
                "battery_mv": r.get("battery_mv"), "link": "local", "stops": dict(self.stops),
                "mode": "moving" if moving else "stopped" if halted else "idle"}
        if self.read_at is not None:
            out["age_s"] = round(max(0.0, self.clock() - self.read_at), 4)
        if out["simulated"]:
            out["simulator"] = {"engine": getattr(self.hw, "engine", None)}
        if out["fake"]:
            out["fake_hardware"] = {"duty": list(self.hw.duty), "braked": self.hw.braked}      # what the motors were told, not what the gate thinks
        return out

    def _health(self):
        r = self.reading or {}
        error = self.read_error or self.last_error
        detail = "{} simulator".format(getattr(self.hw, "engine", None) or "a") if getattr(self.hw, "simulated", False) else "ev3dev, on the brick"
        return {"ok": self.read_error is None, "error": error, "battery_mv": r.get("battery_mv"), "link": "local", "link_detail": detail}


# --- the socket ---------------------------------------------------------------------------------------------------------------------------

def watchdog(gate, stop, wait=None):
    while not stop.is_set():
        try:
            gate.tick()
        except Exception as exc:        # noqa - the watchdog must outlive any one bad tick
            sys.stderr.write("watchdog: {}: {}\n".format(type(exc).__name__, exc))
        (wait or stop.wait)(TICK_S)


def serve(hardware, host, port, takeover=(), note="", clock=time.monotonic, wall=time.time, wait=None, thread=None):
    """Run the gate on `hardware` until SIGTERM or Ctrl-C: the brick's own main, and what ev3_sim.py calls with a simulated hardware. The last four
    are a simulator's: its clock, how the watchdog waits on it and what makes the watchdog's thread (name, target, args); the brick's are real time."""
    gate = Gate(hardware, takeover, clock=clock, wall=wall)
    server = Server(host, port, gate)
    stop = threading.Event()
    # a killed program leaves run-direct motors running: SIGTERM ends serve_forever so the `finally` brakes them (SIGKILL cannot be caught)
    signal.signal(signal.SIGTERM, lambda signum, frame: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        gate.hw.brake()             # whatever the last program left running
    except Exception as exc:        # noqa
        sys.stderr.write("could not brake at start: {}: {}\n".format(type(exc).__name__, exc))
    if thread is None:
        threading.Thread(target=watchdog, args=(gate, stop, wait), name="watchdog", daemon=True).start()
    else:
        thread("gate-watchdog", watchdog, (gate, stop, wait)).start()
    sys.stdout.write("{} listening on {}:{}{}\n".format(NAME, host, server.server_address[1], note))
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        try:
            gate.hw.brake()
        except Exception:               # noqa
            pass


def main(argv=None):
    ap = argparse.ArgumentParser(description="The EV3's gate: the NXT gate's JSON-RPC protocol over TCP, on ev3dev")
    ap.add_argument("--host", default="127.0.0.1", help="the address to listen on (default 127.0.0.1, open; beyond loopback it needs $OUTPOST_HOST_TOKEN, which a connection's hello carries)")
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--fake", action="store_true", help="in-memory hardware: nothing on the brick is touched")
    ap.add_argument("--left", default="outB", help="the motor port of the left track")
    ap.add_argument("--right", default="outC", help="the motor port of the right track")
    ap.add_argument("--takeover", action="append", default=[], metavar="NAME", help="a client name that may take the lease over (repeatable)")
    args = ap.parse_args(argv)
    hardware = FakeHardware(left=args.left, right=args.right) if args.fake else Ev3devHardware(args.left, args.right)
    serve(hardware, args.host, args.port, args.takeover, " (fake hardware)" if args.fake else "")


if __name__ == "__main__":
    main()
