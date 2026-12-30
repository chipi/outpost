"""What a navigator is told, kept as it arrived (runfile/told.py, RFC-0067 4.1), over real Unix sockets: calls with what was asked, streams before their handler, a call with no answer, a socket that was
not named, and a file that cannot be written, which costs the file and not the call.
Run: cd libs/runfile && uv run python tests/test_told.py"""

import json
import socketserver
import tempfile
import threading
import time
from pathlib import Path

from helpers import Checks
from runfile import jsonrpc, told

check = Checks("told")
tmp = Path(tempfile.mkdtemp(prefix="told-"))


def serve(name):
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            for line in self.rfile:
                req = json.loads(line)
                if req["method"] == "gone":
                    return
                if req["method"] == "sub":
                    for k in range(3):
                        self.wfile.write((json.dumps({"jsonrpc": "2.0", "method": "tick", "params": {"k": k}}) + "\n").encode())
                    continue
                reply = jsonrpc.error(req["id"], -32000, "no", {"why": "asked"}) if req["method"] == "bad" else jsonrpc.result(req["id"], {"got": req.get("params")})
                self.wfile.write((json.dumps(reply) + "\n").encode())

    path = tmp / f"{name}.sock"
    srv = socketserver.ThreadingUnixStreamServer(str(path), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return path


def raises(kind, call):
    try:
        call()
    except kind:
        return True
    return False


robot, clock = serve("robot"), serve("clock")
c = jsonrpc.Client(robot)
check("nothing is kept until a program asks for it", told.kept() is None and c.call("look", {"yaw": 1}) == {"got": {"yaw": 1}})

times = iter(range(1000))
f = tmp / "run" / "inputs.jsonl"
told.keep(f, {"robot": robot}, {"program": "test"}, now=lambda: float(next(times)))
c.call("look", {"yaw": 2})
other = jsonrpc.Client(clock)
other.call("clock.now")
refused = raises(jsonrpc.RpcError, lambda: c.call("bad"))
handled = []
s = jsonrpc.Stream(robot, "sub", None, "tick", lambda m: handled.append((m["k"], told.kept()._n)))
until = time.monotonic() + 5
while len(handled) < 3 and time.monotonic() < until:
    time.sleep(0.01)
s.close()
broke = raises(ConnectionError, lambda: c.call("gone"))
told.kept().note("fix", taken=True)
told.stop()
rows = [json.loads(x) for x in f.read_text().splitlines()]
check("the first row says what the program is", rows[0]["about"] == {"program": "test"} and rows[0]["kind"] == "about", rows[0])
check("the rows are numbered in order", [r["i"] for r in rows] == list(range(len(rows))), rows)
calls = [r for r in rows if r["kind"] == "call"]
check("a call has what was asked, when, and the answer as it came", calls[0]["method"] == "look" and calls[0]["params"] == {"yaw": 2} and calls[0]["asked"] < calls[0]["t"]
      and calls[0]["msg"]["result"] == {"got": {"yaw": 2}} and calls[0]["link"] == "robot", calls[0])
check("a refusal is kept and still raised", refused and calls[1]["msg"]["error"]["data"] == {"why": "asked"}, calls)
check("a call with no answer is kept as failed and still raised", broke and calls[2]["failed"] == "ConnectionError" and "msg" not in calls[2], calls)
streams = [r for r in rows if r["kind"] == "stream"]
check("a stream's messages are kept, each before its handler had it", [r["msg"]["params"]["k"] for r in streams] == [0, 1, 2] and all(r["i"] < n for r, (_, n) in zip(streams, handled)), (streams, handled))
check("a socket that was not named is not kept", not any("clock" in json.dumps(r) for r in rows), rows)
check("a note is a row", rows[-1]["what"] == "fix" and rows[-1]["taken"] is True, rows[-1])

c = jsonrpc.Client(robot)
k = told.keep(tmp / "full.jsonl", {"robot": robot}, {})
k._f.error = OSError("the disk is full")
check("a file that cannot be written costs the file and not the call", c.call("look", {"yaw": 3}) == {"got": {"yaw": 3}} and k.error is not None and c.call("look") == {"got": None}, k.error)
told.stop()
check.done()
