"""The reader's recordings, served by the reader itself (ADR-0042 decision 5: no app forwards a stream, and a recording is the stream's bytes). One
HTTP server on loopback of its own, GET only, byte-ranged: `GET /<name>.mcap`, a file of the recordings folder and nothing else. A page replays
a recording by opening that address directly; the Workshop and `outpost-sensor view` only tell the page where it is.

The page is on another origin (the Workshop's or `view`'s port), so the answers carry CORS. The reader cannot know which origins the pages are
at, so the origin is echoed back only when it is a loopback one (any port) and never `*`: a page on the web, whose Origin is its own site,
gets no CORS header and so cannot read a recording, even through a rebound DNS name (the Host check refuses that name first). The one
other method answered is the OPTIONS preflight a cross-origin Range request makes."""

import logging
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from outpost_sensor.net import LOOPBACK, parse_range, require_loopback, require_port
from outpost_sensor.recorder import NAME, Recorder, Refused

log = logging.getLogger("outpost_sensor")
CHUNK = 1 << 20


def loopback_origin(origin: str | None) -> bool:
    """An Origin header of a page on this machine: http or https, a loopback host, any port."""
    if not origin:
        return False
    parts = urlsplit(origin)
    try:
        require_loopback(parts.hostname or "")
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and not parts.path.strip("/") and not parts.query


class _Handler(BaseHTTPRequestHandler):
    server: "_Server"
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:
        pass

    def _cors(self) -> dict:
        origin = self.headers.get("Origin")
        headers = {"Vary": "Origin"}
        if loopback_origin(origin):
            headers.update({"Access-Control-Allow-Origin": origin, "Access-Control-Expose-Headers": "Content-Range, Accept-Ranges, Content-Length"})
        return headers

    def _send(self, code: int, body: bytes = b"", ctype: str = "text/plain", extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        for k, v in {**self._cors(), **(extra or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _host_ok(self) -> bool:
        # a page on another origin could point a rebound DNS name at this port: only our own address is a valid Host
        return self.headers.get("Host") in {f"127.0.0.1:{self.server.port}", f"localhost:{self.server.port}"}

    def do_OPTIONS(self) -> None:
        if not self._host_ok():
            return self._send(403, b"bad host")
        if not loopback_origin(self.headers.get("Origin")):
            return self._send(403, b"this origin may not read recordings")
        self._send(204, extra={"Access-Control-Allow-Methods": "GET", "Access-Control-Allow-Headers": "Range", "Access-Control-Max-Age": "600"})

    def do_GET(self) -> None:
        if not self._host_ok():
            return self._send(403, b"bad host")
        name = unquote(urlsplit(self.path).path).lstrip("/")
        if not NAME.fullmatch(name):  # no listing, no other route
            return self._send(404, b"not found")
        try:
            path = self.server.recorder.recording_path(name)
        except Refused as e:
            return self._send(409 if e.code == "recording_in_progress" else 404, b"not available")
        try:
            with open(path, "rb") as f:
                size = os.fstat(f.fileno()).st_size
                try:
                    rng = parse_range(self.headers.get("Range"), size)
                except ValueError:
                    return self._send(416, extra={"Content-Range": f"bytes */{size}"})
                first, last = rng if rng else (0, size - 1)
                length = max(0, last - first + 1)
                self.send_response(206 if rng else 200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(length))
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Accept-Ranges", "bytes")
                if rng:
                    self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
                for k, v in self._cors().items():
                    self.send_header(k, v)
                self.end_headers()
                f.seek(first)
                left = length
                try:  # a piece at a time: a whole recording is never held in memory
                    while left:
                        piece = f.read(min(CHUNK, left))
                        if not piece:  # the file is shorter than it was: the promised length cannot be kept, and the connection is the only way to say so
                            self.close_connection = True
                            break
                        self.wfile.write(piece)
                        left -= len(piece)
                except OSError:
                    self.close_connection = True
        except OSError:
            self._send(404, b"not available")

    def _refuse(self) -> None:
        self.close_connection = True
        self._send(405, b"recordings are read with GET", extra={"Allow": "GET, OPTIONS", "Connection": "close"})

    do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = _refuse


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, recorder: Recorder, port: int, host: str):
        self.recorder = recorder
        super().__init__((host, port), _Handler)

    @property
    def port(self) -> int:
        return self.server_address[1]


class RecordingsServer:
    def __init__(self, recorder: Recorder, port: int, host: str = LOOPBACK):
        require_loopback(host)
        require_port(port)
        self._server = _Server(recorder, port, host)
        self._thread = threading.Thread(target=self._server.serve_forever, name="recordings", daemon=True)
        self._thread.start()

    @property
    def port(self) -> int:
        return self._server.port

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
