"""The gate programs' one server (ADR-0041 decision 2, ADR-0040 decision 10): the lease, the JSON-RPC 2.0 newline protocol, the error table and
the socket server that nxt-web and the EV3's gate (apps/ev3-gate/ev3_gate.py) both serve their robots with. A gate program adds only its
robot's own methods (`robot.*`) and its own safety (a deadman, a range stop); who may drive, for how long, and what ends it is here, once.

This file is also the brick's: ev3_gate.py carries a verbatim copy of everything from its first `import` to the end, between its BEGIN and END markers
(apps/ev3-gate/vendor_gate.py writes it, tests/test_vendored_gate.py holds the two equal), because the brick runs one file under Python 3.5
with the standard library only. So this module is held to that: no f-strings, no variable annotations, no dataclasses, no `secrets`, no
imports of the lab's own packages. `protocol` and the codes below are copies of robotgate's and runfile.jsonrpc's, checked by
apps/ev3-gate/tests/test_constants.py.

The lease belongs to the connection that acquired it and ends with it (RFC-0017 section 3.4): a connection holds the lease's session id,
and an HTTP client (nxt-web's page) holds it as a cookie-like token it sends back. No lease, no motion; STOP is accepted from anyone and
ends the lease. Every end of a lease stops the motors first (`stop`, given by the program)."""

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
