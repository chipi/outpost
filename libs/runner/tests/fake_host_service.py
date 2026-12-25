"""A stand-in for `outpost-host serve` in the private host service's tests (test_private_host.py): `python fake_host_service.py HOST:PORT 'JSON [[robot, env], ...]' RECORD`.
It answers GET /environments and GET /status, takes POST /down (the robot named as the fourth argument never goes down: an environment name would not reach it, RFC-0053 part 2) and writes one line to RECORD for each request and for the
SIGTERM that stops it, so a test sees the order: every robot down before the stop. Standard library only; the real service is tested in libs/simhost/tests/test_service.py."""

import json
import os
import signal
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

bind, pairs, record = sys.argv[1], json.loads(sys.argv[2]), sys.argv[3]
state = {r: "up" for r, _ in pairs}
stuck = sys.argv[4] if len(sys.argv) > 4 else None
lock = threading.Lock()


def note(line: str) -> None:
    with lock, open(record, "a") as f:
        f.write(line + "\n")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body: dict, status: int = 200) -> None:
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        note(f"GET {self.path} host={self.headers.get('Host')} auth={self.headers.get('Authorization')}")
        if self.path == "/environments":
            self._send({"environments": [{"robot": r, "environment": e, "up": state[r] == "up"} for r, e in pairs]})
        else:
            self._send({"robots": {r: {"state": s} for r, s in state.items()}})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        note(f"POST {self.path} {json.dumps(body, sort_keys=True)}")
        if self.path == "/down" and body.get("robot") != stuck:
            state[body["robot"]] = "down"
        self._send({"state": state.get(body.get("robot"), "down")})


server = ThreadingHTTPServer((bind.rpartition(":")[0], int(bind.rpartition(":")[2])), H)


def stop(*_):
    note("SIGTERM")
    threading.Thread(target=server.shutdown, daemon=True).start()


signal.signal(signal.SIGTERM, stop)
note(f"START {bind} installation={os.environ.get('OUTPOST_INSTALLATION')} token={os.environ.get('OUTPOST_HOST_TOKEN')}")
server.serve_forever()
