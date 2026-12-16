"""A robot of the installation that cannot be read (its registration folder is not where the installation says: not mounted in the container) does
not stop Mission Control: the server starts, lists that robot offline with the reason, and serves the others (found 2026-12-16: the redeploy of
895502e5 exited and crash-looped on `names backend None`). The command line is started as the container starts it, with its own installation, state
and a free port.
Run: cd apps/mission-control && uv run python tests/test_unreadable_robot.py"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from common import check, finish

REPO = Path(__file__).resolve().parents[3]
NXT, EV3, TRACK3R = "nxt-shooterbot", "ev3-base", "ev3-track3r"
tmp = Path(tempfile.mkdtemp(prefix="unreadable-"))
(tmp / "robots").mkdir()
host = "http://127.0.0.1:1"        # no host service: both robots are offline, and one is offline for its own reason
path = tmp / "installation.json"
path.write_text(json.dumps({
    "installation": 1, "state": str(tmp / "state"),
    "environments": [{"robot": NXT, "environment": "mujoco", "host": host}, {"robot": EV3, "environment": "mujoco", "host": host},
                     {"robot": TRACK3R, "environment": "real", "host": host}],
    "robots": {NXT: {"registration": str(tmp / "not-mounted" / NXT / "registration.json")},
               EV3: {"registration": str(REPO / "robots" / EV3 / "registration.json")},
               TRACK3R: {"registration": str(REPO / "robots" / TRACK3R / "registration.json")}}}))
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
BASE = f"http://127.0.0.1:{port}/api/v1"
env = {**os.environ, "OUTPOST_INSTALLATION": str(path)}
proc = subprocess.Popen([sys.executable, "-m", "mission_control.cli", "serve", "--robots", str(tmp / "robots"), "--state", str(tmp / "state"),
                         "--host", "127.0.0.1", "--port", str(port)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def get(p, body=None):
    try:
        req = urllib.request.Request(BASE + p, data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


try:
    up = None
    for _ in range(100):
        if proc.poll() is not None:
            break
        try:
            up = get("/health")
            break
        except OSError:
            time.sleep(0.1)
    code = proc.poll()
    check("Mission Control starts with one robot unreadable (it does not exit)", code is None and up is not None and up[0] == 200,
          (code, proc.stdout.read() if code is not None else up))
    if code is None:
        st, b = get("/robots")
        rows = {r["id"]: r for r in b.get("robots", [])}
        check("both robots are listed, the readable one is served", st == 200 and set(rows) == {NXT, EV3, TRACK3R}, b)
        bad = rows.get(NXT, {})
        check("the unreadable robot is offline, with a reason that names its registration and says it cannot be read",
              bad.get("online") is False and "registration" in bad.get("offline_reason", "") and NXT in bad["offline_reason"]
              and str(tmp / "not-mounted") in bad["offline_reason"], bad)
        good = rows.get(EV3, {})
        check("the other robot has its own state: its environment and its own reason (the host service does not answer)", good.get("environment") == "mujoco"
              and "does not answer" in good.get("offline_reason", ""), good)
        st, b = get(f"/robots/{EV3}")
        check("the readable robot is served by its own route", st == 200 and b["robot"]["id"] == EV3, b)
        track = rows.get(TRACK3R, {})
        check("a robot that parses but whose adapter cannot be made (the Track3r declares no speed) is listed offline with that reason",
              track.get("online") is False and track.get("kind") == "unreadable" and "speed" in track.get("offline_reason", ""), track)
        answers = {p: get(f"/robots/{NXT}{p}") for p in ("", "/map", "/facts", "/actions", "/profile", "/calibration")}
        check("no route the page reads for the unreadable robot answers a 500", all(s != 500 for s, _ in answers.values()),
              {p: s for p, (s, _) in answers.items()})
        st, b = get("/goal-runs", {"goal": {"kind": "point", "params": {"x": 1.0, "y": 0.0}}, "robots": [NXT]})
        check("a goal for it is the offline answer (503 robot_offline), nothing queued", st == 503 and b["error"]["code"] == "robot_offline", (st, b))
        check("the server is still ok afterwards", get("/health")[0] == 200 and proc.poll() is None)
finally:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()

finish("test_unreadable_robot")
