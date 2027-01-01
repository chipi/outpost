"""A robot that cannot come up ends the bring-up at once, with the reason (corepath.py; 2027-01-01: five drives each waited out their 180 s). One small server stands
in for Mission Control and the host service; no program of the lab is started, no simulator.

Run: cd apps/mission-control && uv run --frozen python tests/test_bring_up_fails.py"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import corepath
from common import check, finish

LIMIT_S, SOON_S = 15.0, 5.0
REASON = "HostError: kind 'mujoco' needs MuJoCo in nxt-web's venv"
asked: list = []


class StandIn(BaseHTTPRequestHandler):
    def answer(self):
        asked.append((self.command, self.path))
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        raw = json.dumps({"robots": {"r": {"state": "failed", "reason": REASON}}} if self.path == "/status"
                         else {"environments": [{"environment": "mujoco", "up": False}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    do_GET = do_POST = answer

    def log_message(self, *_):
        pass


server = ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
threading.Thread(target=server.serve_forever, daemon=True).start()
seen: list = []
corepath.check = lambda name, cond, detail="": seen.append((name, bool(cond), str(detail)))       # its FAIL lines are what this test expects


def bring_up(missing: str) -> tuple:
    """(how it stopped, seconds, its failed checks) of a bring-up in a checkout that lacks `missing`."""
    corepath.subprocess = SimpleNamespace(run=lambda *_, **__: SimpleNamespace(returncode=int(bool(missing)), stdout=missing, stderr=""))
    seen.clear(), asked.clear()
    stack = corepath.Stack("r", "mujoco")
    stack.mc = stack.host_url = f"http://127.0.0.1:{server.server_port}"
    began = time.monotonic()
    try:
        stack.bring_up(LIMIT_S)
        why = "came up"
    except corepath.Stop as exc:
        why = str(exc)
    return why, time.monotonic() - began, [detail for _, ok, detail in seen if not ok]


why, took, failed = bring_up("")
check("a robot the host service reports failed stops the bring-up", why == "the environment did not come up", why)
check(f"within {SOON_S:.0f} s, not at the end of its {LIMIT_S:.0f}", took < SOON_S, round(took, 1))
check("and its one failed check says the host service's reason", len(failed) == 1 and "needs MuJoCo" in failed[0], failed)

why, took, failed = bring_up("MISSING libs/runner: no environment")
check("a checkout that lacks a part stops before the robot is asked for", "make worktree-setup" in why and asked == [], (why, asked))
check("and its failed check names the part", failed == ["MISSING libs/runner: no environment"], failed)

server.shutdown()
finish("BRING UP FAILS")
