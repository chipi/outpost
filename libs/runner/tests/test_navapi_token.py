"""The referee's token (ADR-0040 decision 11: "The gate and the referee it starts follow the same rule"): bound on loopback outpost-runner referee is open, as
before; bound beyond it, it will not start without $OUTPOST_HOST_TOKEN, and each request must carry `params.token` (a caller opens one connection per call,
as Mission Control does, so the token is the request's, not the connection's). The runner and the navigator behind it are never given the token. A stand-in
runner on a real TCP port. Run: cd libs/runner && uv run python tests/test_navapi_token.py"""

import json
import os
import socket
import threading

from outpost_runner import navapi

failures = []
TOKEN = "s3cret-token-for-the-test"


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


class Runner:
    def __init__(self):
        self.seen = []

    def call(self, method, params):
        self.seen.append((method, dict(params)))
        return {"method": method}


def serve(host, runner, **kw):
    srv = navapi.Server((host, 0), runner, **kw)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def ask(srv, method, params=None):
    with socket.create_connection(("127.0.0.1", srv.server_address[1]), timeout=5) as s:
        s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}) + "\n").encode())
        return json.loads(s.makefile().readline())


os.environ.pop("OUTPOST_HOST_TOKEN", None)
r = Runner()
loop = serve("127.0.0.1", r)
check("loopback with no token stays open (as before)", ask(loop, "runner.status").get("result") == {"method": "runner.status"})
check("a loopback server is not asked for a token, and passes a token it was sent on as nothing", ask(loop, "goal.status", {"token": "x"}).get("result") is not None
      and r.seen[-1][1] == {}, r.seen)
loop.shutdown()
loop.server_close()

try:
    navapi.Server(("0.0.0.0", 0), Runner())
    why = None
except ValueError as exc:
    why = str(exc)
check("bound beyond loopback with no token: it does not start, and names the variable", why is not None and "OUTPOST_HOST_TOKEN" in why, why)
try:
    navapi.listen_token("0.0.0.0", None)
    early = None
except ValueError as exc:
    early = str(exc)
check("main asks before it starts the navigator (listen_token): beyond loopback with no token is refused", early is not None, early)
check("listen_token is the environment's on a wide bind, and none on loopback", navapi.listen_token("127.0.0.1", "t") is None
      and navapi.listen_token("0.0.0.0", "t") == "t")

r = Runner()
wide = serve("0.0.0.0", r, token=TOKEN)
a = ask(wide, "goal.start", {"kind": "point"})
check("beyond loopback a request with no token is refused unauthorized, and the runner never sees it", "error" in a and "unauthorized" in json.dumps(a) and not r.seen, a)
a = ask(wide, "runner.status", {"token": "wrong"})
check("a wrong token is refused unauthorized", "error" in a and "unauthorized" in json.dumps(a) and not r.seen, a)
a = ask(wide, "goal.start", {"kind": "point", "token": TOKEN})
check("the right token is accepted", a.get("result") == {"method": "goal.start"}, a)
check("the runner (and the navigator behind it) is not given the token", r.seen == [("goal.start", {"kind": "point"})], r.seen)
wide.shutdown()
wide.server_close()

print()
print("NAVAPI TOKEN", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
