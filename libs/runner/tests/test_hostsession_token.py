"""A course's route to the truth token (ADR-0040 amendment 5): `hostsession.Session` brings the robot up with no referee, asks the host service for the token (given
once per `up`), keeps it in memory and hands it to the simulator host the sampler reads the truth by; a `place` keeps it; a robot up already whose token went to another
caller is refused `claimed` (not taken down under it); a robot whose truth takes no token (the duck's) is given none. Against a stand-in service with the real service's rule
(libs/simhost/tests/test_service.py tests the real one); no simulator.
Run: make test-libs, or cd libs/runner && uv run python tests/test_hostsession_token.py"""

import dataclasses
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from outpost_runner import hostsession

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


@dataclasses.dataclass(frozen=True)
class Host:
    truth_token: str | None = dataclasses.field(default=None, repr=False)


hostsession.host_of = lambda row, url="": Host()          # the host's own description is outpost_host's, tested there: here only what the session adds to it


def stand_in(gives_token: bool = True) -> tuple:
    """(server, url, calls): the service's state machine for one robot, `r1`, with the token rule of outpost_host.service.Service.truth_token."""
    s = {"up": False, "claimed": False, "n": 0, "token": None, "referee": None, "scene": None}
    calls = []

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
                self._send(200, {"environments": [{"robot": "r1", "environment": "mujoco", "up": s["up"], "host": "x", **({"host_json": {"kind": "fake"}} if s["up"] else {}),
                                                   **({"referee": s["referee"]} if s["referee"] else {})}]})
            else:
                self._send(200, {"robots": {"r1": {"state": "up" if s["up"] else "down"}}})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            path = self.path.rstrip("/")
            calls.append((path, body))
            if path == "/up":
                s.update(up=True, claimed=False, n=s["n"] + 1, referee=None if body.get("referee") is False else "127.0.0.1:1", scene=body.get("scene"))
                s["token"] = f"tk-{s['n']}" if gives_token else None
                self._send(202, {"ok": True, "state": "starting"})
            elif path == "/place":
                self._send(202, {"ok": True, "state": "placing"})
            elif path == "/down":
                s.update(up=False, claimed=False, token=None, referee=None)
                self._send(202, {"ok": True, "state": "up"})
            elif path == "/truth-token":
                if not s["up"]:
                    self._send(409, {"ok": False, "error": {"code": "not_up", "message": "x"}})
                elif s["referee"]:
                    self._send(409, {"ok": False, "error": {"code": "has_referee", "message": "x"}})
                elif not s["token"]:
                    self._send(404, {"ok": False, "error": {"code": "no_token", "message": "x"}})
                elif s["claimed"]:
                    self._send(409, {"ok": False, "error": {"code": "claimed", "message": "x"}})
                else:
                    s["claimed"] = True
                    self._send(200, {"ok": True, "truth_token": s["token"]})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}", calls


srv, url, calls = stand_in()
s = hostsession.Session("r1", "mujoco", url)
host = s.restart(scene={"id": "a"})
check("a robot that is down is brought up with no referee, and the course asks for the token once", [c[0] for c in calls] == ["/up", "/truth-token"] and calls[0][1]["referee"] is False, calls)
check("... the host the sampler reads the truth by holds the token the service gave", host.truth_token == "tk-1" and s.truth_token == "tk-1", host)
check("... it is in this process's memory only: not in its environment (the navigator inherits that), and not in the host's text", "tk-1" not in " ".join(os.environ.values())
      and "tk-1" not in repr(host))
calls.clear()
host = s.restart(scene={"id": "b"})
check("a restart in another scene is a `place`, which keeps the token: no second ask, the same token", [c[0] for c in calls] == ["/place"] and host.truth_token == "tk-1", calls)
s.down()
check("`down` forgets the token", s.truth_token is None and [c[0] for c in calls][-1] == "/down", calls)
host = s.restart(scene={"id": "c"})
check("... and the next bring-up is a new `up` with a new token", host.truth_token == "tk-2", host)
calls.clear()
other = hostsession.Session("r1", "mujoco", url)
for verb in ("restart", "up"):
    calls.clear()
    try:
        getattr(other, verb)(scene={"id": "d"})
        refused, said = "", ""
    except hostsession.Refused as exc:
        refused, said = exc.code, exc.message
    check(f"a robot up already whose token went to another caller is refused `claimed` by {verb}: it is not taken down under that caller", refused == "claimed"
          and [c[0] for c in calls] == ["/truth-token"], (refused, calls))
    check(f"... the refusal names `outpost-host down r1` as the way out ({verb})", "outpost-host down r1" in said, said)
check("... and the robot is still up, its first session's token unchanged", other.truth_token is None and s.truth_token == "tk-2" and s.row()["up"] is True, (other.truth_token, s.truth_token))
srv.shutdown()

srv, url, calls = stand_in(gives_token=False)
s = hostsession.Session("r1", "mujoco", url)
host = s.restart(scene={"id": "a"})
check("a robot whose truth takes no token (the duck's) is given none, and the course goes on", host.truth_token is None and s.truth_token is None and [c[0] for c in calls] == ["/up", "/truth-token"], calls)
calls.clear()
s.restart(scene={"id": "b"})
check("... and does not ask again for each seed", [c[0] for c in calls] == ["/place"], calls)
srv.shutdown()

srv, url, calls = stand_in()
s = hostsession.Session("r1", "mujoco", url)
s.svc.up("r1", "mujoco")        # up with a referee: a course is its own referee
try:
    s.restart(scene={"id": "a"})
    refused = ""
except hostsession.Refused as exc:
    refused = exc.code
check("a robot up with its own referee is refused (has_referee): its token is the referee's", refused == "has_referee", refused)
srv.shutdown()

print("\nHOSTSESSION TOKEN " + ("FAIL" if failures else "PASS"))
raise SystemExit(1 if failures else 0)
