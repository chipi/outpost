"""The host service, stood in for in a test that assembles the simulator itself (the runner's own tests of the referee: the service is `outpost-host serve`, and the
referee asks it for its simulator host and for a placement). It answers what the referee asks: `GET /environments` (the robot's row, `host_json` of the host as it is
now), `GET /status` (the robot's state) and `POST /place` (a restart at the start, in a thread, as the service does). Nothing else of the service is here; the real
one is tested in libs/simhost/tests/test_service.py and on the core path.

    srv, url = hostservice.serve("nxt-shooterbot", "mujoco", lambda: description, place=lambda start: restart(start))
    ... outpost-runner referee --host-service {url} ...
    srv.shutdown(); srv.server_close()
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def serve(robot: str, environment: str, description, place=None) -> tuple:
    """`description()`: the simulator host's description now, the dict `outpost_host.parse` reads (what `/environments` carries as `host_json`). `place(start)`: restarts the simulator at `start` (a
    tuple); None: a placement is refused 422 `cannot_place`. Returns (server, url)."""
    state = {"state": "up"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, status, body):
            raw = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path.rstrip("/") == "/environments":
                self._send(200, {"environments": [{"robot": robot, "environment": environment, "up": state["state"] == "up", "host": "stand-in",
                                                   "host_json": description()}]})
            else:
                self._send(200, {"robots": {robot: dict(state)}})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if place is None:
                self._send(422, {"ok": False, "error": {"code": "cannot_place", "message": "this stand-in places nothing"}})
                return

            def work():
                try:
                    place(tuple(body["start"]))
                    state.update(state="up", reason=None)
                except Exception as exc:        # noqa: BLE001 - what the service's status says of a restart that failed
                    state.update(state="failed", reason=f"{type(exc).__name__}: {exc}")
            state["state"] = "placing"
            threading.Thread(target=work, daemon=True).start()
            self._send(202, {"ok": True, "state": "placing"})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"
