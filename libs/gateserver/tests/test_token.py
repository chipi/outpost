"""The gate's token (ADR-0040 decision 11: "The gate and the referee it starts follow the same rule"): bound on loopback the server is open, as
before; bound beyond it, the server will not start without $OUTPOST_HOST_TOKEN, and a connection's methods are refused `unauthorized` until its
`hello` names the token (STOP stays open: it only ever makes the robot safer). Real TCP on a free port; a stand-in gate. Standard library only.
Run: make test-libs, or cd libs/gateserver && uv run python tests/test_token.py"""

import json
import os
import socket

from outpost_gate import Server

failures = []
TOKEN = "s3cret-token-for-the-test"


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:200]}]" if detail else ""))
    if not cond:
        failures.append(name)


class Gate:
    def call(self, conn, method, params):
        if method == "hello":
            conn.client = params.get("client")
            return {"name": "stand-in", "seen": sorted(params)}
        return {"method": method}

    def disconnect(self, session):
        pass


def serve(host, **kw):
    server = Server(host, 0, Gate(), **kw)
    server.serve_in_background()
    return server


def talk(server, *requests):
    out = []
    with socket.create_connection(("127.0.0.1", server.server_address[1]), timeout=5) as s:
        f = s.makefile("rw")
        for i, (method, params) in enumerate(requests):
            f.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}) + "\n")
            f.flush()
            out.append(json.loads(f.readline()))
    return out


os.environ.pop("OUTPOST_HOST_TOKEN", None)

loop = serve("127.0.0.1")
r = talk(loop, ("gate.who", {}))
check("loopback with no token stays open (as before)", r[0].get("result") == {"method": "gate.who"}, r)
loop.shutdown()
loop.server_close()

try:
    Server("0.0.0.0", 0, Gate())
    refused = None
except ValueError as exc:
    refused = str(exc)
check("bound beyond loopback with no token: it does not start, and says which variable", refused is not None and "OUTPOST_HOST_TOKEN" in refused, refused)

wide = serve("0.0.0.0", token=TOKEN)
r = talk(wide, ("robot.move", {}), ("gate.who", {}), ("hello", {"client": "mc"}), ("robot.move", {}))
check("beyond loopback a method before the token is refused unauthorized", all(x.get("error", {}).get("data", {}).get("gate") == "unauthorized" for x in r[:2]), r[:2])
check("a hello with no token answers (the name only) and does not authorise", r[2].get("result", {}).get("name") == "stand-in" and "error" in r[3], r[2:])
r = talk(wide, ("hello", {"client": "mc", "token": "wrong"}), ("gate.who", {}))
check("a wrong token is refused unauthorized, and does not authorise", r[0].get("error", {}).get("data", {}).get("gate") == "unauthorized"
      and r[1].get("error", {}).get("data", {}).get("gate") == "unauthorized", r)
r = talk(wide, ("hello", {"client": "mc", "token": TOKEN}), ("gate.who", {}), ("robot.move", {}))
check("the right token in hello authorises the connection", all("result" in x for x in r), r)
check("the gate program is not given the token in hello's params", r[0]["result"]["seen"] == ["client"], r[0])
r = talk(wide, ("robot.stop", {}))
check("STOP is open to a caller with no token", r[0].get("result") == {"method": "robot.stop"}, r)
r2 = talk(wide, ("hello", {"client": "mc", "token": TOKEN}))
r3 = talk(wide, ("gate.who", {}))
check("authorisation belongs to the connection: the next connection starts unauthorised", "result" in r2[0] and "error" in r3[0], (r2, r3))
wide.shutdown()
wide.server_close()

os.environ["OUTPOST_HOST_TOKEN"] = TOKEN
env = serve("0.0.0.0")
r = talk(env, ("gate.who", {}), ("hello", {"token": TOKEN}), ("gate.who", {}))
check("the token comes from $OUTPOST_HOST_TOKEN when the program is not given one", "error" in r[0] and "result" in r[1] and "result" in r[2], r)
env.shutdown()
env.server_close()

print()
print("GATE TOKEN", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)
