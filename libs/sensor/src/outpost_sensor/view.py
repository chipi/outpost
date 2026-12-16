"""`outpost-sensor view`: the standalone page (ADR-0042 decision 1). Static files from libs/web (the page, the viewer,
the stage, the tokens, three.js and the protobuf decoder), a `/config.json` that says where the reader's browser face
is, and, when a control address is given, `/rpc`: one JSON-RPC request per POST, forwarded to the control seam. A
browser cannot open raw TCP, so the page cannot reach the seam itself. It does not record, and it never controls: the
proxy passes the read methods and `stats.region` only (`record.*` and `snapshot` never pass). It forwards no stream and no recording
(ADR-0042 decision 5): with `--recordings` it tells the page the reader's own recordings address, which the page opens itself. Loopback only, like `serve`."""

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from outpost_sensor.net import LOOPBACK, require_loopback, require_port

WEB = Path(__file__).resolve().parents[4] / "libs" / "web"

# what /lib/ serves, relative to libs/web: the viewer's own files and what it imports, nothing else of libs/web
LIB_ALLOWED = ("tokens.css", "ui.css", "fonts", "viewer", "stage", "vendor/three.module.js", "vendor/three.core.js", "vendor/controls", "vendor/npm")

# what a page loads from /lib/: code, styles, data and fonts and images; the READMEs and licence texts that sit beside them are not served
LIB_SUFFIXES = (".js", ".mjs", ".css", ".json", ".woff2", ".woff", ".png", ".svg", ".jpg", ".webp")

# the read methods and the one view parameter (a region): the page never takes the controller
RPC_ALLOWED = frozenset(
    {"hello", "devices.list", "device.identity", "device.capabilities", "device.settings", "device.link", "calibration.read", "streams.list", "stats.region"}
)

TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".json": "application/json", ".woff2": "font/woff2", ".woff": "font/woff", ".txt": "text/plain; charset=utf-8", ".md": "text/markdown; charset=utf-8"}


def content_type(path: Path) -> str:
    # a jsDelivr bundle is named `+esm`, with no extension (libs/web/vendor/npm/README.md)
    return "text/javascript; charset=utf-8" if path.name == "+esm" else TYPES.get(path.suffix, "application/octet-stream")


def parse_ws(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("ws", "wss") or not parts.hostname or parts.port is None:
        raise ValueError(f"--ws must be ws://127.0.0.1:PORT, got {url!r}")
    require_loopback(parts.hostname)
    return url


def parse_recordings(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.port is None or parts.path not in ("", "/") or parts.query:
        raise ValueError(f"--recordings must be http://127.0.0.1:PORT/ (the reader's --recordings-port), got {url!r}")
    require_loopback(parts.hostname)
    return f"{parts.scheme}://{parts.netloc}/"


def parse_control(address: str) -> tuple[str, int]:
    host, sep, port = address.rpartition(":")
    if not sep or not port.isdigit():
        raise ValueError(f"--control must be HOST:PORT, got {address!r}")
    return require_loopback(host), require_port(int(port))


class ControlProxy:
    """One TCP connection to the control seam for the life of the page's server, so a region the page sets lives as long as the
    page does (the seam drops it when its connection closes). Requests are one at a time."""

    def __init__(self, host: str, port: int, timeout: float = 5.0):
        self.address, self.timeout = (host, port), timeout
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._file = None

    def _connect(self) -> None:
        self._sock = socket.create_connection(self.address, timeout=self.timeout)
        self._file = self._sock.makefile("rwb")

    def _drop(self) -> None:
        for c in (self._file, self._sock):
            try:
                c and c.close()
            except OSError:
                pass
        self._sock = self._file = None

    def call(self, line: bytes) -> bytes:
        with self._lock:
            for attempt in (0, 1):
                if self._sock is None:
                    self._connect()
                try:
                    self._file.write(line + b"\n")
                    self._file.flush()
                except OSError:
                    self._drop()  # nothing was read yet: a dead connection, so one fresh one is tried
                    if attempt:
                        raise
                    continue
                try:
                    reply = self._file.readline()
                except OSError:
                    reply = b""
                if not reply:
                    self._drop()
                    raise ConnectionError("the control seam closed the connection")
                return reply.rstrip(b"\n")
        raise ConnectionError("unreachable")

    def close(self) -> None:
        with self._lock:
            self._drop()


class _Handler(BaseHTTPRequestHandler):
    server: "ViewServer"
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:
        pass

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _host_ok(self) -> bool:
        # a page on another origin could point a rebound DNS name at this port: only our own address is a valid Host
        return self.headers.get("Host") in {f"127.0.0.1:{self.server.port}", f"localhost:{self.server.port}"}

    def do_GET(self) -> None:
        if not self._host_ok():
            return self._send(403, b"bad host", "text/plain")
        path = unquote(urlsplit(self.path).path)
        if path == "/":
            return self._file(WEB / "viewer" / "standalone.html")
        if path == "/config.json":
            cfg = {"ws": self.server.ws, "control": self.server.proxy is not None, "recordings": self.server.recordings}
            return self._send(200, json.dumps(cfg).encode(), "application/json")
        if path.startswith("/lib/"):
            rel = path[len("/lib/"):]
            target = (WEB / rel).resolve()
            try:
                inside = target.relative_to(WEB.resolve()).as_posix()
            except ValueError:
                return self._send(404, b"not found", "text/plain")
            served = target.suffix in LIB_SUFFIXES or target.name == "+esm"  # a jsDelivr bundle has no extension (libs/web/vendor/npm/README.md)
            if served and any(inside == a or inside.startswith(a + "/") for a in LIB_ALLOWED):
                return self._file(target)
        self._send(404, b"not found", "text/plain")

    def _file(self, path: Path) -> None:
        if not path.is_file():
            return self._send(404, b"not found", "text/plain")
        self._send(200, path.read_bytes(), content_type(path))

    def do_POST(self) -> None:
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))  # read first, so a refusal leaves the connection usable
        if not self._host_ok():
            return self._send(403, b"bad host", "text/plain")
        if urlsplit(self.path).path != "/rpc" or self.server.proxy is None:
            return self._send(404, b"not found", "text/plain")
        try:
            request = json.loads(raw)
            if not isinstance(request, dict) or "id" not in request:  # a notification has no reply: the proxy would wait for one until its timeout
                raise ValueError("not a request object with an id")
        except ValueError:
            return self._send(400, b'{"error": "a JSON-RPC request object with an id is required"}', "application/json")
        if request.get("method") not in RPC_ALLOWED:
            reply = {"jsonrpc": "2.0", "id": request.get("id"), "error": {"code": -32601, "message": "this page may not call that method"}}
            return self._send(200, json.dumps(reply).encode(), "application/json")
        try:
            body = self.server.proxy.call(json.dumps(request).encode())
        except OSError as exc:
            reply = {"jsonrpc": "2.0", "id": request.get("id"), "error": {"code": -32000, "message": f"the control seam is unreachable: {exc}"}}
            return self._send(502, json.dumps(reply).encode(), "application/json")
        self._send(200, body, "application/json")


class ViewServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, ws: str, control: str | None, port: int, host: str = LOOPBACK, recordings: str | None = None):
        self.ws = parse_ws(ws)
        self.recordings = parse_recordings(recordings) if recordings else None
        self.proxy = ControlProxy(*parse_control(control)) if control else None
        if not (WEB / "viewer" / "standalone.html").is_file():
            raise ValueError(f"the viewer's files are not at {WEB}: `view` runs from a checkout of the repository")
        super().__init__((require_loopback(host), require_port(port)), _Handler)
        self.port = self.server_address[1]

    def server_close(self) -> None:
        super().server_close()
        if self.proxy:
            self.proxy.close()
