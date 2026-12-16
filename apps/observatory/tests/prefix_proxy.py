"""A prefix-stripping reverse proxy, standard library only: `PrefixProxy(upstream, "/lab")` serves what `upstream` serves, at /lab/..., the way a
proxy with a path prefix does. Anything asked outside the prefix is a 404 and is listed in `.escaped`: a page that asks for `/lib/x.js` where it
is mounted at /lab/ has an address that assumes the root (the operator's rule of 2026-12-16: every web path is relative). The answer comes back
as it is, a stream a chunk at a time (Mission Control's event stream); a Location header is passed on untouched, so one that is root-absolute
is seen by the browser as it would be behind a real proxy."""

import http.client
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOP = {"connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade", "proxy-authenticate", "proxy-authorization"}


class PrefixProxy:
    def __init__(self, upstream: str, prefix: str):
        self.prefix = "/" + prefix.strip("/")
        self.escaped: list[str] = []
        up = urllib.parse.urlsplit(upstream)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *a):
                pass

            def _go(self):
                path = urllib.parse.urlsplit(self.path).path
                if path != outer.prefix and not path.startswith(outer.prefix + "/"):
                    outer.escaped.append(self.path + " <- " + str(self.headers.get("Referer")))
                    self.send_error(404, "outside the mount")
                    return
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else None
                headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP | {"host"}}
                conn = http.client.HTTPConnection(up.hostname, up.port, timeout=30)
                try:
                    conn.request(self.command, self.path[len(outer.prefix):] or "/", body, headers)
                    r = conn.getresponse()
                    self.send_response(r.status, r.reason)
                    for k, v in r.getheaders():
                        if k.lower() not in HOP:
                            self.send_header(k, v)
                    self.end_headers()
                    while self.command != "HEAD":
                        chunk = r.read1(65536)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass
                finally:
                    conn.close()

            do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = _go

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}{self.prefix}"

    def close(self):
        self.httpd.shutdown()
