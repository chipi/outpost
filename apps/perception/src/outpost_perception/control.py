"""The process's control seam: a reader's own commands, so the referee records it with the one client (RFC-0053 Q6, 1.2; `outpost_runner.partrecord`). Newline JSON-RPC 2.0 on a loopback TCP port, a
connection per client, and the connection IS the controller: it is held until `controller.release` or until the connection drops, and a controller that drops while a recording runs ends the
recording and the asking at once (the referee died: paid calls must not go on with no one to read them).

    hello                {protocol: "outpost-perception", contract: 1, version}
    streams.list         {active: ["answers", "calls"], offered: [...]}      the streams the process always runs; the referee records "what runs"
    controller.acquire   {controller: true}  or the refusal `held`
    controller.release   {controller: false}
    record.start         (the controller) {streams?, max_s?, max_usd?, names?, decimate_hz?, note?} -> {path, streams, max_s, max_usd, names}: a recording and the asks begin, the goal's first moment.
                         `names`: things to look for in the goal's own words, beside the profile's kinds; `cannot_name` when the profile gives no size for them
    record.stop          (the controller) {path, messages, perception}: the file whole; a call in flight is written `goal_ended` and abandoned (Q27)
    record.status        {recording: bool, path?, messages?, perception?: what the goal's asks did and cost so far, while it records}
    look                 {names?} -> {status: "starting" | "answer" | "unavailable", model?, boxes: [{label, confidence, distance_m, x0, y0, x1, y1}], captured_at_ns?, width?, height?, reason?, standing?}: what the camera
                         sees by name, for a person who watches (look.py); the latest, at once, of the model the goals ask: a goal's own answer while one asks, else the next ask on its way; `standing`: what stands there unnamed (stands.py); the refusal `no_look` in a stepped run
    picture              {sha256} -> {sha256, png}: the small picture a detection's `evidence.picture` names, base64, for a person to look at; null when it is not held (any more). It is asked
                         here and not on the perception seam: a navigator gets no picture (ADR-0022)

A command the reader has and this process has not (`settings.apply`, `streams.start`, `snapshot`) is -32601: this process is not a device.
"""

import base64
import json
import re
import socketserver
import threading
import uuid

from outpost_perception import CONTROL_CONTRACT, PROTOCOL
from outpost_perception.record import STREAMS, Recording, Refused, program_version


NAME = re.compile(r"[^\W\d_][\w' -]{0,39}")      # a few plain words: they go into the model's prompt
LOOK_NAMES_MAX = 20      # what a home calls its things, for the live picture
NAMES_MAX = 8       # the kinds of one search (missions.goals.KINDS_MAX): a goal's listed kinds are sent too


class RpcError(Exception):
    def __init__(self, code: int, message: str, data: dict | None = None):
        super().__init__(message)
        self.code, self.data = code, data


def refusal(code: str, message: str) -> RpcError:
    return RpcError(-32000, message, {"code": code})


class Control:
    """The state behind the seam: who is the controller, and the goal's recording and loop. `start_goal(max_s)` -> a Loop (already started) and `recording`: the process's own."""

    def __init__(self, recording: Recording, make_loop, say=lambda m: None, costs: bool = True, can_name=lambda names: False, pictures=None, free: bool = False, look=None):
        self.look = look            # look.Look, or None: this process names nothing for a person who watches
        self.free = free            # its replies count as 0, so no sum ever ends a goal's asks: the goal's time has to
        self.costs = costs          # its calls may cost money (every gateway but a test's stand-in): no goal starts without saying how much
        self.recording, self.make_loop, self.say, self.can_name = recording, make_loop, say, can_name
        self.pictures = {} if pictures is None else pictures      # {sha256: PNG}, the process's
        self._lock = threading.Lock()
        self._controller = None
        self.loop = None

    def acquire(self, who) -> None:
        with self._lock:
            if self._controller not in (None, who):
                raise refusal("held", "another client holds the controller")
            self._controller = who

    def release(self, who) -> None:
        with self._lock:
            if self._controller == who:
                self._controller = None
        self._end_if_dropped(who)

    def _end_if_dropped(self, who) -> None:
        with self._lock:
            loop = self.loop if self._controller is None else None
        if loop is not None:
            self.say("the controller left with a recording running: the asks end")
            self.stop()

    def hold(self, who) -> None:
        with self._lock:
            if self._controller != who:
                raise refusal("not_controller", "this call needs the controller: call controller.acquire")

    @staticmethod
    def _names(params: dict, most: int) -> list:
        names = params.get("names") or []
        if not isinstance(names, list) or len(names) > most or not all(isinstance(n, str) and NAME.fullmatch(n) for n in names):
            raise RpcError(-32602, f"param 'names' is a list of at most {most} things, each a few plain words of at most 40 characters")
        return names

    def start(self, params: dict):
        streams = params.get("streams")
        if streams is not None and (not isinstance(streams, list) or not set(streams) <= set(STREAMS)):
            raise RpcError(-32602, f"param 'streams' is a list of {list(STREAMS)}")
        max_s, max_usd = params.get("max_s"), params.get("max_usd")
        for name, v, what in (("max_s", max_s, "seconds"), ("max_usd", max_usd, "dollars, 0 or more")):
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not abs(v) < float("inf") or (name == "max_usd" and v < 0)):
                raise RpcError(-32602, f"param '{name}' must be a number of {what}")
        names = self._names(params, NAMES_MAX)
        if names and not self.can_name(names):
            raise refusal("cannot_name", f"this robot's profile gives no size for a thing it does not list: it cannot look for {', '.join(names)}")
        if self.costs and max_usd is None:
            raise refusal("no_budget", "a goal that asks a model says what it may spend (`max_usd`): the goal's budget.usd")
        if self.free and max_s is None:
            raise refusal("no_budget", "a goal that asks a free model says how long it may take (`max_s`): no sum of money ends its asks")
        with self._lock:
            if self.loop is not None:
                raise refusal("recording", "a recording is already running")
        try:
            path = self.recording.start(max_s)
        except ValueError as exc:
            raise RpcError(-32602, str(exc)) from None
        except Refused as exc:
            raise refusal("write_failed", str(exc)) from None
        with self._lock:
            self.loop = self.make_loop(max_s, max_usd, *([names] if names else []))
        self.loop.start()
        return {"path": str(path), "streams": list(STREAMS), "max_s": max_s, "max_usd": max_usd, "names": names}

    def stop(self) -> dict:
        with self._lock:
            loop, self.loop = self.loop, None
        if loop is None:
            return {"path": str(self.recording.path) if self.recording.path else None, "messages": dict(self.recording.messages)}
        try:
            return loop.stop()
        except Refused as exc:
            raise refusal("write_failed", str(exc)) from None

    def status(self) -> dict:
        with self._lock:
            loop = self.loop
        return {"recording": loop is not None, **({"perception": dict(loop.asker.counts)} if loop is not None else {}), **({"path": str(self.recording.path), "messages": dict(self.recording.messages)} if self.recording.path else {})}

    def call(self, who, method: str, params: dict):
        if method == "hello":
            return {"protocol": PROTOCOL, "contract": CONTROL_CONTRACT, "version": program_version()}
        if method == "streams.list":
            return {"offered": [{"name": s} for s in STREAMS], "active": list(STREAMS), "refused": {}, "fault": None}
        if method == "controller.acquire":
            self.acquire(who)
            return {"controller": True}
        if method == "controller.release":
            self.release(who)
            return {"controller": False}
        if method == "picture":
            png = self.pictures.get(str(params.get("sha256")))
            return {"sha256": params.get("sha256"), "png": None if png is None else base64.b64encode(png).decode()}
        if method == "look":
            if self.look is None:
                raise refusal("no_look", "nobody watches a stepped run")
            return self.look.seen(self._names(params, LOOK_NAMES_MAX))
        if method == "record.status":
            return self.status()
        if method in ("record.start", "record.stop"):
            self.hold(who)
            return self.start(params) if method == "record.start" else self.stop()
        raise RpcError(-32601, f"no method {method!r}")


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        control: Control = self.server.control
        who = object()
        try:
            for line in self.rfile:
                reply = self._answer(control, who, line)
                if reply is not None:
                    self.wfile.write((json.dumps(reply) + "\n").encode())
                    self.wfile.flush()
        except (OSError, ValueError):
            pass
        finally:
            control.release(who)        # the connection is the controller: it dropped

    @staticmethod
    def _answer(control: Control, who, line: bytes):
        try:
            call = json.loads(line)
            if not isinstance(call, dict) or not isinstance(call.get("method"), str):
                raise ValueError("not a call")
        except ValueError:
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not a JSON-RPC 2.0 call"}}
        ident, params = call.get("id"), call.get("params") or {}
        if not isinstance(params, dict):
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32602, "message": "params must be an object"}}
        try:
            result = control.call(who, call["method"], params)
        except RpcError as exc:
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": exc.code, "message": str(exc), **({"data": exc.data} if exc.data else {})}}
        except Exception as exc:        # noqa: BLE001 - what raised is for the log, not a client: a repr can carry a path
            ref = uuid.uuid4().hex[:8]
            control.say(f"control call failed (ref {ref}): {type(exc).__name__}: {exc}")
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32603, "message": f"internal error (ref {ref}; the log has the detail)"}}
        return None if "id" not in call else {"jsonrpc": "2.0", "id": ident, "result": result}


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, control: Control, port: int = 0):
        super().__init__(("127.0.0.1", port), _Handler)
        self.control = control

    @property
    def address(self) -> str:
        return f"127.0.0.1:{self.server_address[1]}"
