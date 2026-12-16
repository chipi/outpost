"""A client of the sensor reader's control seam (libs/sensor/CONTRACT.md), written from that document: JSON-RPC 2.0 over TCP, one JSON
object per line. The Workshop imports nothing of the repository's, so this speaks the wire and no more. Reads (`hello`, `devices.list`,
`streams.list`, the calibration) each open their own short connection and take no controller. The Workshop's controls go through
`ReaderLink`: one connection per reader that holds the controller for the Workshop, taken when the first control call comes and given up
by `controller.release` or when the Workshop stops (the reader then puts back every setting the Workshop changed)."""
import base64
import contextlib
import ipaddress
import json
import re
import socket
import threading

NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")

# what a page may ask of a reader through the Workshop: the reads, a connection's own region, and the controller's methods; the Workshop
# takes the controller itself before the first of those (a page never acquires it by name)
READS = frozenset({"hello", "devices.list", "device.identity", "device.capabilities", "device.settings", "device.link", "calibration.read",
                   "streams.list", "stats.region", "record.status", "record.list", "vocabulary.terms", "drivers.list"})
CONTROLS = frozenset({"streams.start", "streams.stop", "settings.apply", "controller.release", "record.start", "record.stop", "snapshot"})
RECORDING = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.mcap")
MAX_PIECE = 4 << 20  # the reader's record.read gives at most this much at once


class SeamError(Exception):
    """The reader could not be asked, or answered an error; the message says which."""


class RangeNotSatisfiable(Exception):
    def __init__(self, size: int):
        super().__init__(f"the recording is {size} bytes")
        self.size = size


# `require_loopback` and `parse_range` below, and `require_port` in server.py, are copies of libs/sensor's (net.py, view.py): this app imports nothing of the repository,
# by design. Integration makes one copy (VIEWER-PLATFORM-PLAN step 7); libs/sensor/tests/test_copies_agree.py holds the copies to the same answers.
def require_loopback(host: str) -> str:
    try:
        ok = ipaddress.ip_address(host).is_loopback
    except ValueError:
        ok = host == "localhost"
    if not ok:
        raise ValueError(f"refusing {host!r}: the Workshop and the readers it asks are on loopback only (the remote entrance is not built, ADR-0042 decisions 4 and 5)")
    return host


def _port(text: str) -> bool:
    return text.isdigit() and 1 <= int(text) <= 65535


def _entries(spec: str):
    """(name, host, control port, browser port or None) of each `NAME=HOST:PORT` or `NAME=HOST:PORT/WSPORT`; a name twice, a port out of
    range or a host that is not loopback is refused. WSPORT is the port of the reader's browser face (Foxglove), which a page opens itself."""
    seen = set()
    for part in filter(None, (s.strip() for s in spec.split(","))):
        name, eq, address = part.partition("=")
        address, slash, ws = address.partition("/")
        host, sep, port = address.rpartition(":")
        if not (eq and sep and NAME.match(name) and _port(port) and (not slash or _port(ws))):
            raise ValueError(f"--reader wants NAME=HOST:PORT or NAME=HOST:PORT/WSPORT (a name of lower-case letters, digits and hyphens; ports from 1 to 65535), got {part!r}")
        if name in seen:
            raise ValueError(f"--reader names {name!r} twice")
        seen.add(name)
        yield name, require_loopback(host), int(port), int(ws) if ws else None


def parse_readers(spec: str) -> dict:
    """{name: (host, control port)}"""
    return {name: (host, port) for name, host, port, _ in _entries(spec)}


def parse_ws_ports(spec: str) -> dict:
    """{name: browser-face port} for the readers that gave one."""
    return {name: ws for name, _, _, ws in _entries(spec) if ws}


def ask(address, methods, timeout: float = 1.5) -> dict:
    """{method: result} for each method, over one connection. Raises SeamError."""
    answers = {}
    try:
        with socket.create_connection(address, timeout=timeout) as sock, sock.makefile("rwb") as f:
            for i, method in enumerate(methods, 1):
                f.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method}).encode() + b"\n")
                f.flush()
                line = f.readline()
                if not line:
                    raise SeamError(f"the reader closed the connection before answering {method}")
                reply = json.loads(line)
                if "error" in reply:
                    raise SeamError(f"{method}: {reply['error'].get('message', reply['error'])}")
                answers[method] = reply.get("result")
    except (OSError, ValueError) as e:  # a refused or timed-out connection, or a line that is not JSON
        raise SeamError(f"{address[0]}:{address[1]}: {e}") from None
    return answers


# a copy of libs/sensor view.py's `parse_range` (see the note above `require_loopback`)
def parse_range(header: str | None, size: int) -> tuple[int, int] | None:
    """(first, last) bytes, inclusive, of a single `Range: bytes=...`; None for no usable header (the whole file); ValueError when it cannot
    be satisfied."""
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", (header or "").strip())
    if not m or not (m[1] or m[2]):
        return None
    if not m[1]:  # the last N bytes
        n = int(m[2])
        if n == 0 or size == 0:
            raise ValueError("unsatisfiable")
        return max(0, size - n), size - 1
    first = int(m[1])
    last = min(int(m[2]), size - 1) if m[2] else size - 1
    if first >= size or last < first:
        raise ValueError("unsatisfiable")
    return first, last


def open_recording(address, name: str, header: str | None, timeout: float = 5.0):
    """(size, range or None, length, chunks) of a recording of a reader, or of the byte range asked for, through the reader's `record.read`: the
    Workshop never opens a reader's disk. `chunks` yields the bytes a piece at a time over the connection this opened, and closes it when
    done or dropped, so a whole recording is never held in memory; a reader that ends the file early or fails mid-way raises SeamError from it.
    Raises SeamError (the reader could not be asked), LookupError (no such recording, or it is being written: the reader's words),
    RangeNotSatisfiable (the range cannot be satisfied)."""
    if not RECORDING.fullmatch(name):
        raise LookupError(f"{name!r} is not the name of a recording")
    where = f"{address[0]}:{address[1]}"
    stack = contextlib.ExitStack()
    n = 0

    def piece(f, offset: int, length: int) -> dict:
        nonlocal n
        n += 1
        f.write(json.dumps({"jsonrpc": "2.0", "id": n, "method": "record.read", "params": {"name": name, "offset": offset, "length": length}}).encode() + b"\n")
        f.flush()
        line = f.readline()
        if not line:
            raise SeamError("the reader closed the connection")
        reply = json.loads(line)
        if "error" in reply:
            raise LookupError(reply["error"].get("message", "the reader refused"))
        return reply["result"]

    try:
        sock = stack.enter_context(socket.create_connection(address, timeout=timeout))
        f = stack.enter_context(sock.makefile("rwb"))
        size = piece(f, 0, 0)["size"]
        try:
            rng = parse_range(header, size)
        except ValueError:
            raise RangeNotSatisfiable(size) from None
        first, last = rng if rng else (0, size - 1)
    except (OSError, ValueError, KeyError) as e:
        stack.close()
        raise SeamError(f"{where}: {e}") from None
    except BaseException:
        stack.close()
        raise

    def chunks():
        sent = 0
        try:
            while size and first + sent <= last:
                data = base64.b64decode(piece(f, first + sent, min(MAX_PIECE, last - first - sent + 1))["data"])
                if not data:  # the file is shorter than the reader said: asking again would never end
                    raise SeamError(f"the reader gave no bytes at offset {first + sent}")
                sent += len(data)
                yield data
        except (OSError, ValueError, LookupError) as e:
            raise SeamError(f"{where}: {e}") from None
        finally:
            stack.close()

    return size, rng, max(0, last - first + 1), chunks()


def probe(name: str, address) -> dict:
    """What one reader says about itself: its hello, its devices and the kinds of the streams they offer; or why it could not be asked."""
    where = f"{address[0]}:{address[1]}"
    try:
        a = ask(address, ("hello", "devices.list", "streams.list"))
    except SeamError as e:
        return {"name": name, "address": where, "reachable": False, "why": str(e), "hello": None, "devices": [], "kinds": []}
    hello = a["hello"]
    if not (isinstance(hello, dict) and hello.get("protocol") == "outpost-sensor"):
        return {"name": name, "address": where, "reachable": False, "why": f"it did not answer hello as an outpost-sensor reader: {hello!r}", "hello": None, "devices": [], "kinds": []}
    offered = (a["streams.list"] or {}).get("offered", [])
    return {"name": name, "address": where, "reachable": True, "why": None, "hello": hello, "devices": a["devices.list"] or [],
            "kinds": sorted({s["kind"] for s in offered if isinstance(s, dict) and "kind" in s})}


class ReaderLink:
    """The Workshop's one connection to a reader, holding the controller for it. Requests go one at a time. A connection that died has lost the
    controller (the reader reverts the settings when it closes), so the next control call acquires it again. `held` is a refusal by the reader,
    another client having the controller, and is passed on as the reader's own error."""

    def __init__(self, address, timeout: float = 5.0):
        self.address, self.timeout = tuple(address[:2]), timeout
        self._lock = threading.Lock()
        self._sock = None
        self._file = None
        self._holding = False
        self._id = 0

    def _drop(self) -> None:
        for c in (self._file, self._sock):
            try:
                c and c.close()
            except OSError:
                pass
        self._sock = self._file = None
        self._holding = False

    def _exchange(self, method: str, params: dict | None) -> dict:
        self._id += 1
        msg = {"jsonrpc": "2.0", "id": self._id, "method": method}
        if params:
            msg["params"] = params
        self._file.write(json.dumps(msg).encode() + b"\n")
        self._file.flush()
        line = self._file.readline()
        if not line:
            raise ConnectionError("the reader closed the connection")
        return json.loads(line)

    def _call(self, method: str, params: dict | None) -> dict:
        if self._sock is None:
            self._sock = socket.create_connection(self.address, timeout=self.timeout)
            self._file = self._sock.makefile("rwb")
        if method in CONTROLS and not self._holding:
            if method == "controller.release":
                return {"jsonrpc": "2.0", "result": {"controller": False}}  # not held: nothing to give up
            reply = self._exchange("controller.acquire", None)
            if "error" in reply:
                return reply
            self._holding = True
        reply = self._exchange(method, params)
        if method == "controller.release" and "result" in reply:
            self._holding = False
        return reply

    def call(self, method: str, params: dict | None = None) -> dict:
        """The reader's JSON-RPC reply to `method` (a result or an error), or raises SeamError when the reader cannot be reached. Only the
        methods of READS and CONTROLS are passed; any other is answered -32601 here and never sent."""
        if method not in READS and method not in CONTROLS:
            return {"jsonrpc": "2.0", "error": {"code": -32601, "message": f"the Workshop does not pass {method!r} to a reader"}}
        with self._lock:
            for attempt in (0, 1):
                reused = self._sock is not None
                try:
                    return self._call(method, params)
                except (OSError, ValueError) as e:
                    self._drop()
                    if reused and not attempt:
                        continue  # a connection gone stale between two calls (the reader restarted): one fresh one is tried
                    raise SeamError(f"{self.address[0]}:{self.address[1]}: {e}") from None

    @property
    def holding(self) -> bool:
        return self._holding

    def close(self) -> None:
        with self._lock:
            self._drop()
