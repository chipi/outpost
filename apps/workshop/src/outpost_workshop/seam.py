"""A client of the sensor reader's control seam (libs/sensor/CONTRACT.md), written from that document: JSON-RPC 2.0 over TCP, one JSON
object per line. The Workshop imports nothing of the repository's, so this speaks the wire and no more. Reads (`hello`, `devices.list`,
`streams.list`, the calibration) each open their own short connection and take no controller. The Workshop's controls go through
`ReaderLink`: one connection per reader that holds the controller for the Workshop, taken when the first control call comes and given up
by `controller.release` or when the Workshop stops (the reader then puts back every setting the Workshop changed)."""
import ipaddress
import json
import os
import re
import socket
import threading
from pathlib import Path

NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")

# what a page may ask of a reader through the Workshop: the reads, a connection's own region, and the controller's methods; the Workshop
# takes the controller itself before the first of those (a page never acquires it by name)
READS = frozenset({"hello", "devices.list", "device.identity", "device.capabilities", "device.origins", "device.dump", "device.settings", "device.link", "calibration.read", "calibration.file",
                   "streams.list", "stats.region", "stats.hold", "stats.release", "stats.compare", "record.status", "record.list", "vocabulary.terms", "drivers.list"})
CONTROLS = frozenset({"streams.start", "streams.stop", "settings.apply", "controller.release", "record.start", "record.stop", "snapshot"})


class SeamError(Exception):
    """The reader could not be asked, or answered an error; the message says which."""


# `require_loopback` below and `require_port` in server.py are copies of libs/sensor's (net.py): this app imports nothing of the repository,
# by design. Integration makes one copy (VIEWER-PLATFORM-PLAN step 7); libs/sensor/tests/test_copies_agree.py holds the copies to the same answers.
def require_loopback(host: str) -> str:
    try:
        ok = ipaddress.ip_address(host).is_loopback
    except ValueError:
        ok = host == "localhost"
    if not ok:
        raise ValueError(f"refusing {host!r}: the Workshop and the readers it asks are on loopback only (the remote entrance is not built, ADR-0042 decisions 4 and 5)")
    return host


READER_KEYS = {"host", "control", "ws", "recordings"}


def _port(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 65535


def load_installation(path) -> tuple[dict, dict, dict, str | None]:
    """(readers, ws_ports, recordings_ports, recordings folder) of an installation-style file: JSON `{"readers": {NAME: {"host"?, "control", "ws"?, "recordings"?}}}`
    (ADR-0042 decision 3: the Workshop's installation names the readers' addresses; the repository's own installation file is `runfile`'s, which this
    app imports nothing of, so this is the same shape for the same key, read here). `control` is the reader's control seam, which the Workshop asks and
    controls; `ws` its browser face (Foxglove) and `recordings` its own recordings server, which the page opens itself (decision 5: no app forwards a
    stream). `recordings` beside `readers` is the machine's one recordings folder (RFC-0042 section 3.5): the Workshop does not start readers, so each reader's own
    `--recordings` must be the same folder, and the Workshop checks it (api.py). A name twice, a port out of range, an unknown key or a host that is not
    loopback is refused. Other top-level keys are left alone."""
    try:
        with open(path) as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError(f"--installation {path}: {e}") from None
    readers = doc.get("readers", {}) if isinstance(doc, dict) else None
    if not isinstance(readers, dict):
        raise ValueError(f"--installation {path}: wants an object with a \"readers\" object of NAME: {{host?, control, ws?, recordings?}}")
    folder = doc.get("recordings")
    if folder is not None and not (isinstance(folder, str) and folder):
        raise ValueError(f"--installation {path}: `recordings` is the recordings folder, a path, got {folder!r}")
    out, ws, rec = {}, {}, {}
    for name, entry in readers.items():
        where = f"--installation {path}: reader {name!r}"
        if not NAME.match(name):
            raise ValueError(f"{where}: a name of lower-case letters, digits and hyphens")
        if not isinstance(entry, dict) or not set(entry) <= READER_KEYS or "control" not in entry:
            raise ValueError(f"{where}: wants an object with `control` and optionally `host`, `ws` and `recordings` (got {entry!r})")
        for key in ("control", "ws", "recordings"):
            if key in entry and not _port(entry[key]):
                raise ValueError(f"{where}: `{key}` is a port from 1 to 65535, got {entry[key]!r}")
        out[name] = (require_loopback(entry.get("host", "127.0.0.1")), entry["control"])
        if "ws" in entry:
            ws[name] = entry["ws"]
        if "recordings" in entry:
            rec[name] = entry["recordings"]
    return out, ws, rec, folder


def load_catalog_settings(path) -> tuple[str | None, list]:
    """(catalog, catalogs) of the installation file: `catalog` is the private catalog's folder, `catalogs` a list of other people's folders (RFC-0046 A3).
    `~` is the person's home and a relative path is relative to the installation file's folder. The Workshop's own installation holds them until `runfile`'s
    does, with the robotics lab (RFC-0046 A8, CAT-3). Neither key is required."""
    try:
        with open(path) as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError(f"--installation {path}: {e}") from None
    if not isinstance(doc, dict):
        raise ValueError(f"--installation {path}: wants a JSON object")
    base = Path(os.path.abspath(path)).parent

    def folder(v, where):
        if not (isinstance(v, str) and v):
            raise ValueError(f"--installation {path}: `{where}` is a folder path, got {v!r}")
        p = Path(v).expanduser()
        return str(p if p.is_absolute() else base / p)

    private = folder(doc["catalog"], "catalog") if "catalog" in doc else None
    others = doc.get("catalogs", [])
    if not isinstance(others, list):
        raise ValueError(f"--installation {path}: `catalogs` is a list of folder paths, got {others!r}")
    return private, [folder(v, f"catalogs[{i}]") for i, v in enumerate(others)]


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
