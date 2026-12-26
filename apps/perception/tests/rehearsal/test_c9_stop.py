"""scripts/slow_loop_c9.py goal stops with exit 3, before any goal, unless the host service's perception row is running (an off row must never pass for a perception run). A stand-in host service on
loopback gives the row; no referee exists, so a goal that did start would fail at the referee's address instead (not exit 3, and without the STOP line).
Run: cd apps/perception && uv run python tests/rehearsal/test_c9_stop.py
"""

import json
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
sys.path.insert(0, str(HERE.parents[3] / "libs" / "runfile" / "tests"))
from helpers import Checks  # noqa: E402
from runfile.scratch import scratch_root  # noqa: E402

check = Checks("C9 STOP")
SCRIPT = HERE.parents[3] / "scripts" / "slow_loop_c9.py"
row = {}


class Host(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"environments": [{"robot": "ev3-base-oak", "referee": "127.0.0.1:9", "perception": row}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), Host)
threading.Thread(target=server.serve_forever, daemon=True).start()
d = Path(tempfile.mkdtemp(prefix="c9stop-", dir=scratch_root()))
(d / "installation.json").write_text(json.dumps({"environments": [{"robot": "ev3-base-oak", "host": f"http://127.0.0.1:{server.server_address[1]}"}]}))


def goal():
    p = subprocess.run([sys.executable, str(SCRIPT), "goal", str(d), "--within-s", "5"], capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout + p.stderr


for label, state in (("off", {"state": "off", "reason": "no gateway block in the installation"}), ("failed", {"state": "failed", "reason": "the key file is missing"}), ("no row", {}),
                     ("running but with no control address", {"state": "running"})):
    row.clear()
    row.update(state)
    code, out = goal()
    check(f"a perception row that is {label}: exit 3, the STOP line says why, no goal was started", code == 3 and "STOP: the perception row is not running" in out and "runner.place" not in out, (code, out[-200:]))
row.clear()
row.update({"state": "running", "control": "127.0.0.1:1"})
code, out = goal()
check("a running row is not stopped: the script goes on to the referee (which this test has none of)", code != 3 and "STOP" not in out, (code, out[-200:]))
server.shutdown()
check.done()
