"""`outpost-workshop serve`: the Workshop's HTTP API (contract 1, apps/workshop/CONTRACT.md) and its pages, standard library only.

    GET /api/v1/sensors  /sensors/{id}  /units  /units/{label}  /kinds  /drivers      JSON, see api.py
    GET /  /sensors  /sensors/{id}  /units/{label}  /drivers                           the pages (web/)
    GET /web/{file}                                                                    the pages' own files
    GET /lib/...                                                                       libs/web, an allowlist: the tokens, the kit, the fonts

Loopback only and no default port, as the sensor reader is (ADR-0042 decisions 4 and 5). Every error is JSON, {"error": {"code", "message"}}."""
import json
import logging
import re
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import api, seam

log = logging.getLogger("outpost_workshop")
WEB = Path(__file__).resolve().parent / "web"
LIB = Path(__file__).resolve().parents[4] / "libs" / "web"
# what /lib/ serves of libs/web: what the pages import, nothing else (no vendored three.js, no other app's files)
LIB_ALLOWED = ("tokens.css", "ui.css", "fonts", "status.js", "brand.js", "motion.js")
PAGES = {"": "inventory.html", "sensors": "sensors.html", "drivers": "drivers.html"}
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".woff2": "font/woff2",
         ".txt": "text/plain; charset=utf-8"}
FILE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")


def require_port(port) -> int:
    """There is no default port: the caller names one, or 0 for a free one."""
    if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65535:
        raise ValueError(f"a port is required (0 to 65535, 0 for a free one), got {port!r}")
    return port


class Handler(BaseHTTPRequestHandler):
    server: "WorkshopServer"
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:
        pass

    def _send(self, status: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Workshop-Contract", str(api.CONTRACT))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, value) -> None:
        self._send(status, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _error(self, status: int, code: str, message: str, extra: dict | None = None) -> None:
        body = json.dumps({"error": {"code": code, "message": message}}, ensure_ascii=False).encode()
        self._send(status, body, "application/json; charset=utf-8", extra)

    def _host_ok(self) -> bool:
        # a page on another origin could point a rebound DNS name at this port: only our own address is a valid Host
        return self.headers.get("Host") in {f"127.0.0.1:{self.server.port}", f"localhost:{self.server.port}"}

    def _handle(self) -> None:
        if self.command != "GET":
            return self._error(405, "method_not_allowed", f"{self.command} is not allowed: the Workshop's API reads only in contract 1", {"Allow": "GET"})
        if not self._host_ok():
            return self._error(403, "bad_host", "the Host header must be this server's own loopback address")
        url = urlsplit(self.path)
        segs = [unquote(s) for s in (url.path[1:] if url.path != "/" else "").rstrip("/").split("/")]
        try:
            if segs[:2] == ["api", "v1"]:
                return self._json(200, self._api(segs[2:], {k: v[-1] for k, v in parse_qs(url.query).items()}))
            self._page(segs)
        except api.ApiError as e:
            self._error(e.status, e.code, e.message)
        except Exception:
            ident = uuid.uuid4().hex[:8]
            log.exception("error %s on %s", ident, self.path)
            self._error(500, "internal", f"the Workshop failed on this request (log id {ident})")

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _handle

    def _api(self, rest: list, query: dict):
        w = self.server.workshop
        if rest == ["sensors"]:
            return w.sensors_list()
        if len(rest) == 2 and rest[0] == "sensors":
            return w.sensor(rest[1])
        if rest == ["units"]:
            return w.units_list(query)
        if len(rest) == 2 and rest[0] == "units":
            return w.unit(rest[1])
        if rest == ["kinds"]:
            return w.kinds(owned=query.get("owned") in ("1", "true"))
        if rest == ["drivers"]:
            return w.drivers()
        raise api.ApiError(404, "not_found", f"no such API route /api/v1/{'/'.join(rest)}")

    def _page(self, segs: list) -> None:
        if len(segs) == 1 and segs[0] in PAGES:
            return self._file(WEB / PAGES[segs[0]])
        if len(segs) == 2 and segs[0] == "sensors" and segs[1]:
            return self._file(WEB / "sensor.html")
        if len(segs) == 2 and segs[0] == "units" and segs[1]:
            return self._file(WEB / "unit.html")
        if len(segs) == 2 and segs[0] == "web" and FILE_NAME.fullmatch(segs[1]) and (WEB / segs[1]).is_file():
            return self._file(WEB / segs[1])
        if segs[0] == "lib" and len(segs) > 1:
            target = (LIB / "/".join(segs[1:])).resolve()
            try:
                inside = target.relative_to(LIB.resolve()).as_posix()
            except ValueError:
                inside = ""
            if inside and any(inside == a or inside.startswith(a + "/") for a in LIB_ALLOWED) and target.is_file():
                return self._file(target)
        raise api.ApiError(404, "not_found", f"no such route {self.path}")

    def _file(self, path: Path) -> None:
        self._send(200, path.read_bytes(), TYPES.get(path.suffix, "application/octet-stream"))


class WorkshopServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, workshop: api.Workshop, host: str = "127.0.0.1"):
        seam.require_loopback(host)
        require_port(port)
        if not LIB.is_dir():
            raise ValueError(f"libs/web not found at {LIB}: the Workshop runs from a checkout of the repository")
        self.workshop = workshop
        super().__init__((host, port), Handler)

    @property
    def port(self) -> int:
        return self.server_address[1]
