"""A client of the sensor reader's control seam (libs/sensor/CONTRACT.md), written from that document: JSON-RPC 2.0 over TCP, one JSON
object per line. The Workshop imports nothing of the reader's, so this speaks the wire and no more. Reads (`hello`, `devices.list`,
`streams.list`, the calibration) each open their own short connection and take no controller. The Workshop's controls go through
`ReaderLink`: one connection per reader that holds the controller for the Workshop, taken when the first control call comes and given up
by `controller.release` or when the Workshop stops (the reader then puts back every setting the Workshop changed)."""
import ipaddress
import json
import socket
import threading

# what a page may ask of a reader through the Workshop: the reads, a connection's own region, and the controller's methods; the Workshop
# takes the controller itself before the first of those (a page never acquires it by name)
READS = frozenset({"hello", "devices.list", "device.identity", "device.capabilities", "device.origins", "device.dump", "device.settings", "device.link", "calibration.read", "calibration.file",
                   "streams.list", "stats.region", "stats.hold", "stats.release", "stats.compare", "record.status", "record.list", "vocabulary.terms", "drivers.list"})
CONTROLS = frozenset({"streams.start", "streams.stop", "settings.apply", "controller.release", "record.start", "record.stop", "snapshot"})


class SeamError(Exception):
    """The reader could not be asked, or answered an error; the message says which."""


# `require_loopback` below and `require_port` in server.py are copies of libs/sensor's (net.py): this app imports nothing of the reader,
# by design. Integration makes one copy (VIEWER-PLATFORM-PLAN step 7); libs/sensor/tests/test_copies_agree.py holds the copies to the same answers.
def require_loopback(host: str) -> str:
    try:
        ok = ipaddress.ip_address(host).is_loopback
    except ValueError:
        ok = host == "localhost"
    if not ok:
        raise ValueError(f"refusing {host!r}: the Workshop and the readers it asks are on loopback only (a reader on another machine is reached by its view-only remote entrance, not by the Workshop's controls: ADR-0042 decisions 4 and 5)")
    return host


def from_installation(inst) -> tuple[dict, dict, dict, str | None, list]:
    """(readers, ws_ports, recordings_ports, private catalog, other catalogs) of the lab's installation (`runfile.installation`, ADR-0042 decision 3), or of none.
    A reader's `control` is its control seam, which the Workshop asks and controls; `ws` its browser face (Foxglove) and `recordings` its own recordings server,
    which the page opens itself (decision 5: no app forwards a stream) to replay a plain file made before recordings were runs. There is no recordings folder
    any more: a recording is a run under the data folder (RFC-0042's amendment of 2026-12-22, A6). runfile checks the file's shape; a reader's host that is
    not loopback is refused here."""
    if inst is None:
        return {}, {}, {}, None, []
    readers, ws, rec = {}, {}, {}
    for name, r in inst.readers.items():
        readers[name] = (require_loopback(r.host), r.control)
        if r.ws is not None:
            ws[name] = r.ws
        if r.recordings is not None:
            rec[name] = r.recordings
    as_str = lambda p: None if p is None else str(p)  # noqa: E731
    return readers, ws, rec, as_str(inst.catalog), [str(p) for p in inst.catalogs]


def public_from_installation(inst) -> tuple[dict, dict]:
    """({reader: its public `wss://` base}, {reader: its public `https://` recordings base}) of the installation, for the readers that name them (ADR-0042's amendment of 2026-12-23).
    The page on another machine opens these instead of the loopback addresses; the reader itself is still on loopback, behind a TLS terminator."""
    if inst is None:
        return {}, {}
    return ({n: r.ws_public for n, r in inst.readers.items() if r.ws_public}, {n: r.recordings_public for n, r in inst.readers.items() if r.recordings_public})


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


def probe(name: str, address) -> dict:
    """What one reader says about itself: its hello, its devices and the kinds of the streams they offer; or why it could not be asked."""
    where = f"{address[0]}:{address[1]}"
    try:
        a = ask(address, ("hello", "devices.list", "streams.list"))
    except SeamError as e:
        return {"name": name, "address": where, "reachable": False, "why": str(e), "hello": None, "devices": [], "kinds": [], "telemetry": None}
    hello = a["hello"]
    if not (isinstance(hello, dict) and hello.get("protocol") == "outpost-sensor"):
        return {"name": name, "address": where, "reachable": False, "why": f"it did not answer hello as an outpost-sensor reader: {hello!r}", "hello": None, "devices": [], "kinds": [], "telemetry": None}
    offered = (a["streams.list"] or {}).get("offered", [])
    return {"name": name, "address": where, "reachable": True, "why": None, "hello": hello, "devices": a["devices.list"] or [],
            "kinds": sorted({s["kind"] for s in offered if isinstance(s, dict) and "kind" in s}), "telemetry": (a["streams.list"] or {}).get("telemetry")}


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
