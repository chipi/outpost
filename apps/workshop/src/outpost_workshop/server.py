"""`outpost-workshop serve`: the Workshop's HTTP API (contract 1, apps/workshop/CONTRACT.md) and its pages; the standard library, and runfile for the installation (cli.py).

    GET /api/v1/sensors  /sensors/{id}  /sensors/{id}/pictures/{name}  /lessons  /lessons/{id}  /lessons/{id}/compare  /catalogs  /units  /units/{label}  /units/{label}/live  /units/{label}/runs  /units/{label}/depth-error  /units/{label}/scan-view  /units/{label}/tof-view  /units/{label}/imu-view  /units/{label}/detections-view  /units/{label}/camera-view  /units/{label}/model/calls  /units/{label}/model/calls/{id}  /units/{label}/model/datasets  /units/{label}/model/datasets/{name}  /units/{label}/model/datasets/{name}/export  /units/{label}/lego-view  /units/{label}/measure  /units/{label}/camera-ruler  /sensors/{id}/measured  /kinds  /drivers  /discover  /presets  /projects  /projects/{id}
    POST /api/v1/units  /units/{label}/record  /units/{label}/model/frames  /units/{label}/model/ask  /units/{label}/model/find3d  /units/{label}/model/labels  /units/{label}/model/datasets/{name}/freeze  /units/{label}/measured  /units/{label}/imu-view  /units/{label}/detections-view  /units/{label}/lego-view  /presets  /readers/{name}/rpc  /sensors/{id}/compare  /sensors/{id}/promote  /projects  /projects/{id}/attempts|refs|outcome|scores|goal|goal/lock|goal/amend|draft|conclude                          JSON, see api.py
         (a POST forwarded by the Observatory from a Host that is not loopback needs X-Workshop-Token: the reader's OUTPOST_SENSOR_TOKEN)
    GET /  /sensors  /sensors/{id}  /units/{label}  /discover  /drivers  /learn  /projects  /projects/{id}   the pages (web/)
    GET /web/{file}                                                                    the pages' own files
    GET /lib/...                                                                       libs/web, an allowlist: the tokens, the kit, the fonts, the viewer and what it imports

Loopback only and no default port, as the sensor reader is (ADR-0042 decisions 4 and 5). Every error is JSON, {"error": {"code", "message"}}."""
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import socket
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import api, modelask, seam

log = logging.getLogger("outpost_workshop")
WEB = Path(__file__).resolve().parent / "web"
LIB = Path(__file__).resolve().parents[4] / "libs" / "web"
# what /lib/ serves of libs/web: what the pages import and the viewer with what it imports (three.js, the decoder), no other app's files
LIB_ALLOWED = ("tokens.css", "ui.css", "fonts", "status.js", "brand.js", "provenance.js", "motion.js", "lazy.js", "sheet.js", "confirm.js", "confirm.css", "parts", "worldview.js", "layout/store.js", "palette", "viewer", "stage", "vendor/three.module.js", "vendor/three.core.js",
               "vendor/controls", "vendor/npm")
# what a page loads from /lib/: code, styles, data and fonts and images; the READMEs and licence texts that sit beside them are not served
LIB_SUFFIXES = (".js", ".mjs", ".css", ".json", ".woff2", ".woff", ".png", ".svg", ".jpg", ".webp")
PAGES = {"": "inventory.html", "sensors": "sensors.html", "drivers": "drivers.html", "discover": "discover.html", "learn": "learn.html", "projects": "projects.html", "worlds": "worlds.html"}
MAX_BODY = 1 << 20   # the frames route of the model tools takes FRAME_BODY_MAX (modelask)
LINGER_S, LINGER_BYTES = 5.0, 64 << 20   # after a refusal sent before the body was read: how long and how much of it is still taken in
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".woff2": "font/woff2",
         ".txt": "text/plain; charset=utf-8", ".json": "application/json", ".md": "text/markdown; charset=utf-8",
         ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}
FILE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
# the reader's token (ADR-0042's amendment of 2026-12-23): the Workshop asks it of a POST that came through the Observatory's mount from a Host that is not loopback
TOKEN_ENV = "OUTPOST_SENSOR_TOKEN"
TOKEN = re.compile(r"[A-Za-z0-9._~-]{16,128}")
LOOPBACK_NAMES = {"127.0.0.1", "localhost", "[::1]"}


# a copy of libs/sensor's entrance.read_token (the Workshop imports nothing of the reader's); libs/sensor/tests/test_copies_agree.py holds them to the same answers
def read_token(environ=None) -> str | None:
    value = (os.environ if environ is None else environ).get(TOKEN_ENV)
    if not value:
        return None
    if not TOKEN.fullmatch(value):
        raise ValueError(f"{TOKEN_ENV} must be 16 to 128 characters of letters, digits and . _ ~ - (it is {len(value)} long, or has another character)")
    return value


def loopback_host(host_header: str) -> bool:
    """The host part of a Host or X-Forwarded-Host value is a loopback name: `127.0.0.1:8070`, `localhost`, `[::1]:8070`. Anything else, an empty value too, is not."""
    host = host_header.strip().lower()
    m = re.fullmatch(r"(\[::1\]|[^:\[\]]+)(?::([0-9]{1,5}))?", host)  # the port, when there is one, is digits
    return bool(m) and m.group(1) in LOOPBACK_NAMES


# a copy of libs/sensor net.py's `require_port` (and see seam.py: `require_loopback` is a copy too); integration makes one copy
# (VIEWER-PLATFORM-PLAN step 7), and libs/sensor/tests/test_copies_agree.py holds them to the same answers
def require_port(port) -> int:
    """There is no default port: the caller names one, or 0 for a free one."""
    if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65535:
        raise ValueError(f"a port is required (0 to 65535, 0 for a free one), got {port!r}")
    return port


INLINE_SCRIPT = re.compile(rb"<script(?![^>]*\ssrc=)[^>]*>(.*?)</script>", re.S)


def page_policy(html: bytes) -> str:
    """The Content-Security-Policy of one page (RFC-0059 section 6.5): scripts are this app's files and the page file's own inline ones, each by its sha256 (the theme, and the import map, which
    a browser takes inline only). Anything else inline, a handler attribute included, does not run, so text that reached the page as markup could not act on an approval in the same origin.
    A page opens a reader's streams on other ports and machines itself (ADR-0042 decision 5), so `connect-src` is any http(s) and ws(s); a style attribute may be inline."""
    # the unit page (the only one whose import map names /npm/) decodes a stream's messages with protobufjs, which builds its decoder as a function: `unsafe-eval` there and nowhere else, and no inline script
    evals = " 'unsafe-eval'" if b'"/npm/"' in html else ""
    hashes = "".join(f" 'sha256-{base64.b64encode(hashlib.sha256(m).digest()).decode()}'" for m in INLINE_SCRIPT.findall(html))
    return (f"default-src 'self'; script-src 'self'{hashes}{evals}; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: http: https:; media-src 'self' blob: http: https:; font-src 'self' data:; "
            "connect-src 'self' data: blob: http: https: ws: wss:; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'")


class Handler(BaseHTTPRequestHandler):
    server: "WorkshopServer"
    protocol_version = "HTTP/1.1"
    unread = False   # a refusal was sent and the request's body was not read

    def finish(self) -> None:
        """Closing with unread bytes resets the connection, and a client that is still sending then never sees the refusal: take in the rest first, within LINGER_S and LINGER_BYTES."""
        if self.unread:
            end, left = time.monotonic() + LINGER_S, LINGER_BYTES
            try:
                self.connection.shutdown(socket.SHUT_WR)
                while left > 0 and (wait := end - time.monotonic()) > 0:
                    self.connection.settimeout(wait)
                    got = len(self.rfile.read1(1 << 16))
                    if not got:
                        break
                    left -= got
            except OSError:
                pass
        super().finish()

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

    def _origin_ok(self) -> bool:
        # a POST from another origin (a page on the web, a form) names its own Origin; ours, or none (a script or curl), is let through
        origin = self.headers.get("Origin")
        return origin is None or origin in {f"http://127.0.0.1:{self.server.port}", f"http://localhost:{self.server.port}"}

    def _remote_post_ok(self) -> bool:
        """A POST the Observatory forwarded from a browser at a Host that is not loopback needs the token (ADR-0042's amendment of 2026-12-23). The Observatory's own request here is always from
        loopback, so it says the browser's Host in `X-Forwarded-Host` (replacing any the client sent) and passes the page's `X-Workshop-Token`. No such header: a script on this machine or a page
        opened here, answered as before. Sends the refusal itself and answers False when it refuses."""
        if len(self.headers.get_all("X-Forwarded-Host") or []) > 1 or len(self.headers.get_all("X-Workshop-Token") or []) > 1:
            self._refuse(400, "bad_request", "X-Forwarded-Host and X-Workshop-Token may each be given once")  # two readings of one request: the first is what get() reads
            return False
        forwarded = self.headers.get("X-Forwarded-Host")
        if forwarded is None or loopback_host(forwarded):
            return True
        if self.server.token is None:
            self._refuse(403, "remote_posts_off", f"this POST came from {forwarded}, not from this machine, and this Workshop has no {TOKEN_ENV} to ask for: remote use is view only, control is on loopback")
            return False
        given = self.headers.get("X-Workshop-Token") or ""
        if not hmac.compare_digest(given.encode(), self.server.token.encode()):
            self._refuse(401, "unauthorized", "a POST that comes from another machine carries the reader's token in the header X-Workshop-Token")
            return False
        return True

    def _remote(self) -> bool:
        """The request came through the Observatory's /workshop/ mount (or claims to). The mount replaces the Host with the Workshop's own loopback address and says the browser's in `X-Forwarded-Host`,
        which it sets on every request it forwards (apps/observatory server.py, `_forward`): a browser at 127.0.0.1:8070 (a tunnel, a local one) would look local if that value were read. So the
        mark is the header's presence, not its value, and the Workshop's own token header marks it too. A direct request, from a script or a page on the Workshop's own port, has neither."""
        return bool(self.headers.get_all("X-Forwarded-Host") or self.headers.get_all("X-Workshop-Token"))

    def _body(self, limit: int = MAX_BODY):
        """The JSON body of a POST. It is read before any refusal but `too_large`, so those leave the connection usable; `too_large` closes it."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= limit:
            self.close_connection = self.unread = True
            raise api.ApiError(413, "too_large", f"a request body is at most {limit} bytes")
        raw = self.rfile.read(n)
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            raise api.ApiError(415, "unsupported_media_type", "a POST is application/json (a cross-origin page cannot send that without our leave)")
        try:
            return json.loads(raw)
        except ValueError:
            raise api.ApiError(400, "bad_request", "the body is not JSON") from None

    def _refuse(self, status: int, code: str, message: str, extra: dict | None = None) -> None:
        """A refusal sent before the request's body is read: the connection is closed, or the unread body would be parsed as the next request."""
        self.close_connection = self.unread = True
        self._error(status, code, message, {"Connection": "close", **(extra or {})})

    def _handle(self) -> None:
        if self.command not in ("GET", "POST"):
            return self._refuse(405, "method_not_allowed", f"{self.command} is not allowed: the API reads with GET and writes only by the POSTs of CONTRACT.md", {"Allow": "GET, POST"})
        if not self._host_ok():
            return self._refuse(403, "bad_host", "the Host header must be this server's own loopback address")
        url = urlsplit(self.path)
        segs = [unquote(s) for s in (url.path[1:] if url.path != "/" else "").rstrip("/").split("/")]
        try:
            if len(segs) >= 5 and segs[:3] == ["api", "v1", "units"] and segs[4] == "model" and self._remote():
                # the model tools spend money and send a picture out: on the machine they run on, never through the Observatory's mount from another (RFC-0055 section 5), token or not
                return self._refuse(403, "remote_model_calls_off", "the model tools answer on the machine the Workshop runs on only: this request was forwarded from another machine")
            if self.command == "POST":
                if segs[:2] != ["api", "v1"]:
                    return self._refuse(405, "method_not_allowed", "POST is for /api/v1 only", {"Allow": "GET"})
                if not self._origin_ok():
                    return self._refuse(403, "bad_origin", "the Origin of a POST must be this server's own")
                if not self._remote_post_ok():
                    return None
                status, value = self._post(segs[2:], self._body(modelask.FRAME_BODY_MAX if len(segs) == 6 and segs[4:] == ["model", "frames"] else MAX_BODY))
                return self._json(status, value)
            if len(segs) == 5 and segs[:3] == ["api", "v1", "worlds"] and segs[4] == "plan.svg":
                return self._send(200, self.server.workshop.world_plan(segs[3], parse_qs(url.query).get("version", [None])[-1]), "image/svg+xml", {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})
            if len(segs) == 6 and segs[:2] == ["api", "v1"] and segs[2] == "sensors" and segs[4] == "pictures":
                return self._file(self.server.workshop.picture(segs[3], segs[5]))
            if len(segs) == 4 and segs[:3] == ["api", "v1", "recognition"]:
                return self._file(self.server.workshop.recognition_picture(segs[3]))
            if len(segs) == 5 and segs[:3] == ["api", "v1", "robots"] and segs[4] == "picture":
                return self._file(self.server.workshop.robot_picture(segs[3]))
            if len(segs) == 8 and segs[:3] == ["api", "v1", "units"] and segs[4:6] == ["model", "datasets"] and segs[7] == "export":
                data, fname = self.server.workshop.model_export(segs[3], segs[6], {k: v[-1] for k, v in parse_qs(url.query).items()})
                return self._send(200, data, "application/zip", {"Content-Disposition": f'attachment; filename="{fname}"'})
            if segs[:2] == ["api", "v1"]:
                value = self._api(segs[2:], {k: v[-1] for k, v in parse_qs(url.query).items()})
                if isinstance(value, dict) and isinstance(value.get("model_tools"), dict) and self._remote():
                    value = {**value, "model_tools": {k: v for k, v in value["model_tools"].items() if k != "spend"}}   # what the key has spent is the machine's own
                return self._json(200, value)
            self._page(segs)
        except api.ApiError as e:
            self._error(e.status, e.code, e.message, {"Connection": "close"} if self.unread else None)
        except Exception:
            ident = uuid.uuid4().hex[:8]
            log.exception("error %s on %s", ident, self.path)
            self._error(500, "internal", f"the Workshop failed on this request (log id {ident})")

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _handle

    def _post(self, rest: list, body):
        w = self.server.workshop
        if rest and rest[0] == "projects":
            return w.project_post(rest[1:], body, self.headers.get_all("X-Client") or [])
        if rest and rest[0] == "worlds":
            return w.worlds_post(rest[1:], body, self.headers.get_all("X-Client") or [])
        if rest == ["units"]:
            return 201, w.add_unit(body)
        if rest == ["presets"]:
            created, preset = w.save_preset(body)
            return (201 if created else 200), preset
        if len(rest) == 3 and rest[0] == "readers" and rest[2] == "rpc":
            return 200, w.rpc(rest[1], body)
        if len(rest) == 3 and rest[0] == "sensors" and rest[2] == "compare":
            return 200, w.promote_compare(rest[1], body)
        if len(rest) == 3 and rest[0] == "sensors" and rest[2] == "promote":
            return 200, w.promote(rest[1], body)
        if len(rest) == 4 and rest[0] == "units" and rest[2] == "model" and rest[3] == "frames":
            return 201, w.model_hold(rest[1], body)
        if len(rest) == 4 and rest[0] == "units" and rest[2] == "model" and rest[3] == "ask":
            return 200, w.model_ask(rest[1], body)
        if len(rest) == 4 and rest[0] == "units" and rest[2] == "model" and rest[3] == "find3d":
            return 200, w.model_find3d(rest[1], body)
        if len(rest) == 4 and rest[0] == "units" and rest[2] == "model" and rest[3] == "labels":
            return 201, w.model_label(rest[1], body)
        if len(rest) == 6 and rest[0] == "units" and rest[2] == "model" and rest[3] == "datasets" and rest[5] == "freeze":
            return 201, w.model_freeze(rest[1], rest[4])
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "record":
            return 200, w.record_from_device(rest[1], body)
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "measured":
            return 201, w.keep_measured(rest[1], body)
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "imu-view":
            return 200, w.imu_view(rest[1], {}, body)
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "detections-view":
            return 200, w.detections_view(rest[1], body)   # a POST that only computes: the boxes and the window are the request's, nothing is kept   # a POST that only computes: the window is the request's, nothing is kept
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "lego-view":
            return 200, w.lego_view_compute(rest[1], body)
        if rest and rest[0] in ("sensors", "lessons", "catalogs", "units", "kinds", "drivers", "discover", "presets", "trainers"):  # a route that exists, for GET
            raise api.ApiError(405, "method_not_allowed", f"/api/v1/{'/'.join(rest)} is not a POST route")
        raise api.ApiError(404, "not_found", f"no such API route /api/v1/{'/'.join(rest)}")

    def _api(self, rest: list, query: dict):
        w = self.server.workshop
        if rest == ["sensors"]:
            return w.sensors_list(query)
        if len(rest) == 2 and rest[0] == "sensors":
            return w.sensor(rest[1])
        if rest == ["lessons"]:
            return w.lessons_list()
        if len(rest) == 2 and rest[0] == "lessons":
            return w.lesson(rest[1], query.get("sensor"))
        if len(rest) == 3 and rest[0] == "lessons" and rest[2] == "compare":
            return w.lesson_compare(rest[1], query)
        if rest == ["catalogs"]:
            return w.catalogs_list()
        if rest == ["units"]:
            return w.units_list(query)
        if len(rest) == 2 and rest[0] == "units":
            return w.unit_answer(rest[1])
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "live":
            return w.live(rest[1])
        if len(rest) == 4 and rest[0] == "units" and rest[2] == "model" and rest[3] == "calls":
            return w.model_calls(rest[1], query)
        if len(rest) == 5 and rest[0] == "units" and rest[2] == "model" and rest[3] == "calls":
            return w.model_call(rest[1], rest[4])
        if len(rest) == 4 and rest[0] == "units" and rest[2] == "model" and rest[3] == "datasets":
            return w.model_datasets(rest[1])
        if len(rest) == 5 and rest[0] == "units" and rest[2] == "model" and rest[3] == "datasets":
            return w.model_dataset(rest[1], rest[4])
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "lego-view":
            return w.lego_view(rest[1])
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "runs":
            return w.unit_runs(rest[1], query.get("role", "explore"))
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "depth-error":
            return w.depth_error(rest[1], query)
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "scan-view":
            return w.scan_view(rest[1], query)
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "tof-view":
            return w.tof_view(rest[1], query)
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "imu-view":
            return w.imu_view(rest[1], query)
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "detections-view":
            return w.detections_view(rest[1])
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "camera-view":
            return w.camera_view(rest[1], query)
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "measure":
            return w.measure_plan(rest[1])
        if len(rest) == 3 and rest[0] == "units" and rest[2] == "camera-ruler":
            return w.camera_ruler(rest[1], query)
        if len(rest) == 3 and rest[0] == "sensors" and rest[2] == "measured":
            return w.measured_facts(rest[1], query)
        if len(rest) == 3 and rest[0] == "sensors" and rest[2] == "recognition":
            return w.recognition(rest[1])
        if len(rest) == 3 and rest[0] == "sensors" and rest[2] == "width":
            return w.sensor_width(rest[1])
        if rest == ["kinds"]:
            return w.kinds(owned=query.get("owned") in ("1", "true"))
        if rest == ["drivers"]:
            return w.drivers()
        if rest == ["discover"]:
            return w.discover()
        if rest == ["presets"]:
            return w.presets(query.get("sensor"))
        if rest == ["trainers"]:
            return w.trainers_list()
        if rest and rest[0] == "worlds":
            return w.worlds_get(rest[1:], query)
        if rest == ["projects"]:
            return w.projects_list()
        if len(rest) == 2 and rest[0] == "projects":
            return w.project(rest[1])
        if len(rest) == 3 and rest[0] == "projects" and rest[2] == "drives":
            return w.project_drives(rest[1], query.get("set", ""), query.get("scene", ""))
        raise api.ApiError(404, "not_found", f"no such API route /api/v1/{'/'.join(rest)}")

    def _page(self, segs: list) -> None:
        if len(segs) == 1 and segs[0] in PAGES:
            return self._file(WEB / PAGES[segs[0]])
        if len(segs) == 2 and segs[0] == "sensors" and segs[1]:
            return self._file(WEB / "sensor.html")
        if len(segs) == 2 and segs[0] == "units" and segs[1]:
            return self._file(WEB / "unit.html")
        if len(segs) == 2 and segs[0] == "projects" and segs[1]:
            return self._file(WEB / "project.html")
        if len(segs) == 2 and segs[0] == "worlds" and segs[1]:
            return self._file(WEB / "world.html")
        if len(segs) == 2 and segs[0] == "web" and FILE_NAME.fullmatch(segs[1]) and (WEB / segs[1]).is_file():
            return self._file(WEB / segs[1])
        if segs[0] == "lib" and len(segs) > 1:
            target = (LIB / "/".join(segs[1:])).resolve()
            try:
                inside = target.relative_to(LIB.resolve()).as_posix()
            except ValueError:
                inside = ""
            served = target.suffix in LIB_SUFFIXES or target.name == "+esm"  # a jsDelivr bundle has no extension (libs/web/vendor/npm/README.md)
            if inside and served and any(inside == a or inside.startswith(a + "/") for a in LIB_ALLOWED) and target.is_file():
                return self._file(target)
        raise api.ApiError(404, "not_found", f"no such route {self.path}")

    def _file(self, path: Path) -> None:
        # a jsDelivr bundle is named `+esm`, with no extension (libs/web/vendor/npm/README.md)
        ctype = TYPES[".js"] if path.name == "+esm" else TYPES.get(path.suffix, "application/octet-stream")
        data = path.read_bytes()
        self._send(200, data, ctype, {"Content-Security-Policy": page_policy(data), "X-Frame-Options": "SAMEORIGIN"} if path.suffix == ".html" else None)


class WorkshopServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, workshop: api.Workshop, host: str = "127.0.0.1", token: str | None = None):
        seam.require_loopback(host)
        if token is not None and not TOKEN.fullmatch(token):
            raise ValueError(f"the token must be 16 to 128 characters of letters, digits and . _ ~ - ({TOKEN_ENV})")
        self.token = token
        require_port(port)
        if not LIB.is_dir():
            raise ValueError(f"libs/web not found at {LIB}: the Workshop runs from a checkout of the repository")
        self.workshop = workshop
        super().__init__((host, port), Handler)

    @property
    def port(self) -> int:
        return self.server_address[1]

    def serve_forever(self, poll_interval: float = 0.5) -> None:
        self.workshop.start_live()  # the readers are asked in the background while the server runs; server_close stops it
        super().serve_forever(poll_interval)

    def server_close(self) -> None:
        super().server_close()
        self.workshop.close()  # the readers' connections: the reader reverts what the Workshop set when they close
