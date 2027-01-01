"""The lab's JSON-RPC 2.0 over a Unix socket, newline framed (RFC-0033 §3): one table of error codes for every socket server, one
line in and one line out, and the one client (RFC-0033 question 4).

A reply carries the request's id whenever the request could be read, so a client that waits for its own id (`Client`) gets the error
at once instead of waiting for its timeout. A line that is not JSON is answered with id null: dropping it leaves its sender waiting
for ever. The client is here, not in the runner or a robot, so a payload that imports nothing of the lab's has it too; what a gate's
refusal means (`robotgate.lease_lost`) is the caller's, handed in as `errors`. Standard library only: a payload, a robot and the
runner all import it."""

import json
import socket
import threading

from . import told

PARSE_ERROR = -32700        # the line is not JSON; its id cannot be read
INVALID_REQUEST = -32600    # JSON, but not a request (not an object, or no method)
METHOD_NOT_FOUND = -32601   # no such method on this socket
INTERNAL_ERROR = -32603     # the method raised: a bug, or a failure it did not mean to report
REFUSED = -32000            # the server's own refusal, its reason in data (the gate's lease codes)


class UnknownMethod(KeyError):
    """The one KeyError that means "no such method"; any other KeyError in a handler is a bug and an internal error."""

    def __str__(self) -> str:
        return f"no method {self.args[0]!r}" if self.args else "no method"


def result(rid, value) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "result": value}


def error(rid, code: int, message: str, data=None) -> dict:
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": rid, "error": err}


class BadRequest(Exception):
    """A line that is no request; `reply` is the error to send for it (the table's -32700 or -32600, the id when it could be read)."""

    def __init__(self, reply: dict):
        super().__init__(reply["error"]["message"])
        self.reply = reply


def read_request(line):
    """(method, id, params) of a request line, or a BadRequest holding the reply. A server that answers its own methods (the lease
    proxy) reads its lines with this, so it speaks the table as `answer` does."""
    try:
        req = json.loads(line)
    except ValueError as exc:
        raise BadRequest(error(None, PARSE_ERROR, f"not JSON: {exc}")) from None
    if not isinstance(req, dict):
        raise BadRequest(error(None, INVALID_REQUEST, "a request is a JSON object"))
    rid = req.get("id")
    if not isinstance(req.get("method"), str):
        raise BadRequest(error(rid, INVALID_REQUEST, "a request names its method"))
    params = req.get("params") or {}
    if not isinstance(params, dict):
        raise BadRequest(error(rid, INVALID_REQUEST, "params must be an object"))
    return req["method"], rid, params


def answer(line, call) -> dict:
    """The reply to one request line: `call(method, params)` gives the result; what it raises becomes the error."""
    try:
        method, rid, params = read_request(line)
    except BadRequest as bad:
        return bad.reply
    try:
        return result(rid, call(method, params))
    except UnknownMethod as exc:
        return error(rid, METHOD_NOT_FOUND, str(exc))
    except Exception as exc:                                    # noqa: BLE001 - every error is the caller's answer
        to_rpc = getattr(exc, "to_rpc", None)       # a refusal the method means (robotgate.GateError): its own -32000 and data
        if callable(to_rpc):
            return {"jsonrpc": "2.0", "id": rid, "error": to_rpc()}
        return error(rid, INTERNAL_ERROR, f"{type(exc).__name__}: {exc}")


class RpcError(RuntimeError):
    """The server answered a call with an error object. `str()` is `method: <the error object>`."""

    def __init__(self, method: str, error):
        super().__init__(f"{method}: {error}")
        err = error if isinstance(error, dict) else {}
        data = err.get("data")
        self.method, self.error = method, error
        self.code, self.message, self.data = err.get("code"), err.get("message"), data if isinstance(data, dict) else {}


CONFIRM_S = 30.0         # how long a confirmed subscription waits for its answer, real time


class Client:
    """Request/response on one socket, one request and its reply at a time. Not for streams (`Stream`).

    `hello`: the params of a first call to `hello` (the name a gate knows this connection by); its result goes to
    `check_hello`, and a connection whose hello fails is closed. `errors(method, error)` may turn a reply's error object into the
    exception to raise (the gate's lease refusals); it gives None for the rest, which are an `RpcError`."""

    def __init__(self, path, timeout: float = 5.0, hello: dict | None = None, check_hello=None, errors=None):
        self._errors, self._path = errors, str(path)
        self._sock = socket.socket(socket.AF_UNIX)
        self._sock.settimeout(timeout)
        self._sock.connect(str(path))
        self._f = self._sock.makefile("rw")
        self._id = 0
        self._lock = threading.Lock()
        if hello is not None:
            try:
                reply = self.call("hello", hello)
                if check_hello:
                    check_hello(reply)
            except BaseException:
                self.close()
                raise

    def call(self, method: str, params: dict | None = None) -> dict:
        kept = told.kept()
        asked = kept.now() if kept else None
        try:
            line, msg = self._ask(method, params)
        except Exception as exc:
            if kept:
                kept.heard(self._path, "call", None, method=method, params=params, asked=asked, failed=type(exc).__name__)
            raise
        if kept:
            kept.heard(self._path, "call", line, method=method, params=params, asked=asked)
        if "error" in msg:
            raised = self._errors(method, msg["error"]) if self._errors else None
            raise raised or RpcError(method, msg["error"])
        return msg.get("result", {})

    def _ask(self, method: str, params: dict | None) -> tuple:
        """The reply to one request: (its line, the message)."""
        with self._lock:
            self._id += 1
            req = {"jsonrpc": "2.0", "id": self._id, "method": method}
            if params is not None:
                req["params"] = params
            self._f.write(json.dumps(req) + "\n")
            self._f.flush()
            while True:
                line = self._f.readline()
                if not line:
                    raise ConnectionError(f"{method}: the connection was closed before the reply")
                msg = json.loads(line)
                if msg.get("id") == self._id:
                    return line, msg

    def close(self) -> None:
        """Ends the connection now: closing the socket alone leaves it open for as long as `_f`, the file made of it, is held."""
        try:
            self._sock.shutdown(socket.SHUT_RDWR)       # a call waiting in another thread ends too, with ConnectionError
        except OSError:
            pass
        self._sock.close()


class Stream:
    """A subscription on its own socket, read on a daemon thread: the params of the latest `notification` kept in `latest`, and
    `on_message(latest)` called for each. `hello` (params) is sent first, unanswered: its reply is not a notification and is skipped.
    `params` None leaves the request without any.

    `close()` is quiet: the thread ends without a traceback. Any other failure of the thread (a line that is not JSON, a socket that
    broke) is kept in `error` and raised on the thread as well, so `latest` going stale is not silent. The read is on the socket,
    not a file made of it: a file object cannot be read again after its first timeout.

    `confirm` (a stepped run, RFC-0062): the subscription asks for it, is in place when this returns, and every message is confirmed with a `stream.dealt` once
    `on_message` has returned, which is what its sender waits for before time goes on.

    `on_refused(message)` is called when the other side answers the subscription with an error: nothing will ever come on it. `on_end(why)` when the
    stream ended and it was not closed here: the other side hung up, or the read failed."""

    def __init__(self, path, method: str, params: dict | None, notification: str, on_message=None, hello: dict | None = None,
                 timeout: float = 1.0, confirm: bool = False, on_refused=None, on_end=None):
        self.latest = None
        self.error = None
        self._notification, self._on_message, self._path = notification, on_message, str(path)
        self._stop, self._on_refused, self._on_end = threading.Event(), on_refused, on_end
        self._confirm, self._answered = confirm, threading.Event()
        if confirm:
            params = {**(params or {}), "confirm": True}
        self._sock = socket.socket(socket.AF_UNIX)
        self._sock.connect(str(path))
        self._sock.settimeout(timeout)
        lines = []
        if hello is not None:
            lines.append({"jsonrpc": "2.0", "id": 0, "method": "hello", "params": hello})
        req = {"jsonrpc": "2.0", "id": 1, "method": method}
        if params is not None:
            req["params"] = params
        lines.append(req)
        self._sock.sendall("".join(json.dumps(m) + "\n" for m in lines).encode())
        threading.Thread(target=self._run, daemon=True).start()
        if confirm and not self._answered.wait(CONFIRM_S):
            self.close()
            raise ConnectionError(f"{method}: not answered in {CONFIRM_S:g} s")

    def _run(self) -> None:
        buf = b""
        try:
            while not self._stop.is_set():
                try:
                    chunk = self._sock.recv(65536)
                except (TimeoutError, socket.timeout):
                    continue
                if not chunk:
                    self._ended("the other side closed it")
                    return
                *lines, buf = (buf + chunk).split(b"\n")
                for line in lines:
                    msg = json.loads(line)
                    if msg.get("method") == self._notification:
                        if (kept := told.kept()) is not None:
                            kept.heard(self._path, "stream", line)
                        self.latest = msg["params"]
                        try:
                            if self._on_message:
                                self._on_message(self.latest)
                        finally:
                            if self._confirm and not self._stop.is_set():
                                self._sock.sendall(b'{"jsonrpc": "2.0", "method": "stream.dealt"}\n')
                    elif msg.get("id") == 1:
                        self._answered.set()
                        if msg.get("error") and self._on_refused:
                            self._on_refused(msg["error"].get("message") or "no reason given")
        except Exception as exc:                                    # noqa: BLE001 - kept in .error, and raised as it always was
            if self._stop.is_set() and isinstance(exc, (OSError, ValueError)):
                return                                              # closed under the read
            self.error = exc
            self._ended(f"{type(exc).__name__}: {exc}")
            raise

    def _ended(self, why: str) -> None:
        if self._on_end is not None and not self._stop.is_set():
            self._on_end(why)

    def close(self) -> None:
        self._stop.set()
        try:
            self._sock.shutdown(socket.SHUT_RDWR)       # wakes a read in progress at once; the thread sees the stop
        except OSError:
            pass
        self._sock.close()
