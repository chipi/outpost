"""The Workshop behind the Observatory's origin (RFC-0042 section 3.1, ADR-0038 rule 5; integration step b): /workshop/... is forwarded, GET and POST, to
OBSERVATORY_WORKSHOP, with neither the Authorization header nor a cookie. The Workshop's own Host and Origin checks see the forwarder, not the browser, so
the Observatory makes them: a Host that is not its own is refused on every request (a DNS-rebinding page), and a POST whose Origin is another's. The
upstream is a stand-in that records what it was asked (the real pair is tested by the Workshop's page test).
Run: cd apps/observatory && uv run python tests/test_workshop_proxy.py"""

import http.client
import json
import os
import socket
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from helpers import Checks, catalog, serve

check = Checks("WORKSHOP PROXY")
SEEN: list = []


class Upstream(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _handle(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        SEEN.append({"method": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
        out = b"<html>workshop</html>" if self.path == "/" else json.dumps({"method": self.command, "path": self.path, "n": len(body)}).encode()
        self.send_response(201 if self.command == "POST" else 200)
        self.send_header("Content-Type", "text/html; charset=utf-8" if self.path == "/" else "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST = _handle


up = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
up.daemon_threads = True
threading.Thread(target=up.serve_forever, daemon=True).start()


def call(port, method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request(method, path, body=body, headers=headers or {})
    r = c.getresponse()
    out = (r.status, r.read(), {k.lower(): v for k, v in r.getheaders()})
    c.close()
    return out


with tempfile.TemporaryDirectory() as tmp:
    cat = catalog(Path(tmp) / "data")
    httpd, base = serve(cat, follow=False)
    port = httpd.server_address[1]
    own = {"Host": f"127.0.0.1:{port}"}
    for k in ("OBSERVATORY_WORKSHOP", "OBSERVATORY_HOSTS"):
        os.environ.pop(k, None)

    st, body, _ = call(port, "GET", "/workshop/")
    check("with no Workshop named, /workshop/ is a 404 that says so", st == 404 and b"OBSERVATORY_WORKSHOP" in body, (st, body[:120]))

    os.environ["OBSERVATORY_WORKSHOP"] = f"http://127.0.0.1:{up.server_address[1]}/"
    st, body, h = call(port, "GET", "/workshop/")
    check("the page: /workshop/ is the Workshop's /", st == 200 and body == b"<html>workshop</html>" and SEEN[-1]["path"] == "/", (st, body))
    st, _, h = call(port, "GET", "/workshop")
    check("/workshop with no slash goes to workshop/ (relative: the pages' relative addresses need it)", st == 301 and h["location"] == "workshop/", (st, h))
    st, body, _ = call(port, "GET", "/workshop/api/v1/units?kind=camera")
    check("a GET: the path after /workshop and the query go across", st == 200 and SEEN[-1]["path"] == "/api/v1/units?kind=camera", SEEN[-1]["path"])
    st, body, _ = call(port, "GET", "/workshop/", headers={"Host": f"localhost:{port}"})
    check("localhost on this port is this server's own address too", st == 200, st)

    payload = json.dumps({"label": "OAK-1"}).encode()
    st, body, _ = call(port, "POST", "/workshop/api/v1/units", payload, {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}",
                                                                          "Authorization": "Bearer mc_secret", "Cookie": "session=observatory"})
    seen = SEEN[-1]
    check("a POST from this origin: the body and its type go across, 201 comes back", st == 201 and seen["body"] == payload
          and seen["headers"].get("content-type") == "application/json", (st, seen["headers"]))
    check("neither the Authorization header nor the cookie reaches the Workshop", "authorization" not in seen["headers"] and "cookie" not in seen["headers"], seen["headers"])
    check("the browser's Origin is not passed on (the Workshop sees no other origin)", "origin" not in seen["headers"], seen["headers"])
    n = len(SEEN)
    st, _, _ = call(port, "POST", "/workshop/api/v1/units", payload, {"Content-Type": "application/json"})
    check("a POST with no Origin (a script, curl) goes across, as the Workshop itself lets it", st == 201 and len(SEEN) == n + 1, st)

    n = len(SEEN)
    st, body, _ = call(port, "POST", "/workshop/api/v1/readers/oak/rpc", b"{}", {"Content-Type": "application/json", "Origin": "http://evil.example"})
    check("a POST whose Origin is another site's is refused here, and never reaches the Workshop", st == 403 and len(SEEN) == n and b"Origin" in body, (st, body))
    st, body, _ = call(port, "GET", "/workshop/api/v1/units", headers={"Host": f"evil.example:{port}"})
    check("a GET under a rebound name (a Host not this server's) is refused, and never reaches the Workshop", st == 403 and len(SEEN) == n, (st, body))
    st, body, _ = call(port, "POST", "/workshop/api/v1/units", b"{}", {"Host": f"evil.example:{port}", "Origin": f"http://evil.example:{port}",
                                                                     "Content-Type": "application/json"})
    check("... and a POST under one, its Origin matching its Host, too", st == 403 and len(SEEN) == n, st)

    # ADR-0042's amendment of 2026-12-23: the Workshop refuses a POST that came through here from a Host that is not loopback unless it carries the token, so it must be told the Host the
    # browser used (this forwarder's own request to it is always from loopback) and be given the token the page sent. The Host is this server's, never the client's word for it.
    os.environ["OBSERVATORY_HOSTS"] = "reader-page.example.net:8445"
    st, _, _ = call(port, "POST", "/workshop/api/v1/units", payload, {"Host": "reader-page.example.net:8445", "Content-Type": "application/json", "X-Workshop-Token": "example-token-bbbbbbbbbbbb",
                                                                    "X-Forwarded-Host": f"127.0.0.1:{port}", "Authorization": "Bearer mc_secret", "X-Client": "operator"})
    seen = SEEN[-1]
    check("the page's X-Client is passed on: a project write names who it is from (RFC-0059 section 5)", seen["headers"].get("x-client") == "operator", seen["headers"])
    check("the Workshop is told the Host the browser used, X-Forwarded-Host", st == 201 and seen["headers"].get("x-forwarded-host") == "reader-page.example.net:8445", seen["headers"])
    check("must fail: a client's own X-Forwarded-Host (a loopback claim from a remote page) is replaced by the real Host, not passed", f"127.0.0.1:{port}" not in seen["headers"].get("x-forwarded-host", ""), seen["headers"])
    check("the page's X-Workshop-Token is passed on, and Mission Control's Authorization still is not", seen["headers"].get("x-workshop-token") == "example-token-bbbbbbbbbbbb" and "authorization" not in seen["headers"], seen["headers"])
    st, _, _ = call(port, "GET", "/workshop/api/v1/units", headers=own)
    check("a GET from this server's own loopback address says so: X-Forwarded-Host is that address", st == 200 and SEEN[-1]["headers"].get("x-forwarded-host") == f"127.0.0.1:{port}", SEEN[-1]["headers"])
    os.environ.pop("OBSERVATORY_HOSTS")

    os.environ["OBSERVATORY_HOSTS"] = "mini.tail:8070, lab.local:8070"
    st, _, _ = call(port, "GET", "/workshop/", headers={"Host": "mini.tail:8070"})
    check("OBSERVATORY_HOSTS names more of this server's addresses", st == 200, st)
    st, _, _ = call(port, "POST", "/workshop/api/v1/units", b"{}", {"Host": "lab.local:8070", "Origin": "http://lab.local:8070", "Content-Type": "application/json"})
    check("... for a POST's Origin too", st == 201, st)
    os.environ.pop("OBSERVATORY_HOSTS")

    for method in ("PUT", "DELETE"):
        st, _, _ = call(port, method, "/workshop/api/v1/units/x", b"{}" if method == "PUT" else None, own)
        check(f"a {method} is not forwarded (the Workshop answers GET and POST only)", st == 405, st)

    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    dead = s.getsockname()[1]
    s.close()
    os.environ["OBSERVATORY_WORKSHOP"] = f"http://127.0.0.1:{dead}"
    st, body, _ = call(port, "GET", "/workshop/api/v1/units")
    check("a Workshop that does not answer is a 502 that says so", st == 502 and json.loads(body)["error"]["code"] == "workshop_unreachable", (st, body))

    st, body, _ = call(port, "GET", "/workshops/")
    check("only /workshop is the Workshop's: /workshops/ is the Observatory's own 404", st == 404 and b"OBSERVATORY_WORKSHOP" not in body, (st, body))
    os.environ["OBSERVATORY_CONTROL"] = ""
    st, body, _ = call(port, "GET", "/api/v1/health")
    check("the Observatory's own API is unchanged", st == 200 and json.loads(body)["ok"] is True, (st, body))
    httpd.shutdown()

up.shutdown()
check.done()
