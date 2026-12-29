"""The camera AI on Mission Control's page, in headless Chromium at phone width (390 px), dark and light: an up robot whose profile has a perception sensor shows "Camera AI" on its
card: on (the model the profile names), off with the reason, failed with the reason; a failed one says, beside the goal's Run now, that its navigator will refuse the goal, before it is
sent (an off one says nothing there: the navigator server's own refusal is the run's reason). A robot with no perception sensor shows no row. The robot's runs show the Observatory's
one-line score and a link to it. No control address, key path or gateway address reaches the page. No simulator, no robot.

Runs in the viewer's environment (see test_page.py): make test-mission-control-pages"""

import json
import os
import shutil
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]

from playwright.sync_api import sync_playwright

from common import check, finish, robot_file
from pageboot import boot, open_robot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.environments import Environments, robot_configs
from mission_control.robots import RobotConfig
from runfile import installation

tmp = Path(tempfile.mkdtemp(prefix="camaipage-"))
OAK, PLAIN = "ev3-base-oak", "ev3-base"
HOST = {"status": {}, "rows": {}}
KEY = "ev3-base-oak/apartment-objects/scored"
LINE = "6 asks, 6 answered; found 7, matched 7, wrong 0, missed 1; median error 0.06 m, largest 2.05 m. Answered by: stand-in, no AI model used."
CONTROL = "127.0.0.1:43517"
SCENES = [{"id": "apartment-objects", "name": "The apartment with objects", "kind": "apartment"}]


class Fake(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/environments":
            self._send(200, {"environments": list(HOST["rows"].values())})
        elif self.path == "/status":
            self._send(200, {"robots": HOST["status"], "lock": {"held": False}})
        elif self.path == "/api/v1/scenes":
            self._send(200, {"format": 1, "scenes": SCENES})
        elif self.path == "/api/v1/scenes/apartment-objects":
            self._send(200, {"id": "apartment-objects", "name": "The apartment with objects", "kind": "apartment", "frame": "world", "bounds": [-4.0, 4.0, -3.0, 3.0], "rooms": [], "boxes": [],
                             "hazards": [], "starts": {"default": [0.0, 2.3, 1.5708]}})
        elif self.path.startswith("/api/v1/runs?"):
            self._send(200, [{"key": KEY, "title": "Goal run", "kind": "goal-run", "scene": "apartment-objects", "status": "ended", "started_at_ns": 10**9, "length_s": 9.0,
                              "verdict": "reached", "outcome": None, "robot": OAK}])
        elif self.path == f"/api/v1/runs/{KEY}/perception":
            self._send(200, {"available": True, "state": "scored", "reason": None, "line": LINE, "score": {}, "answered_by": {}, "note": ""})
        else:
            self._send(404, {"ok": False, "error": {"code": "not_found", "message": self.path}})


fake = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
fake.daemon_threads = True
threading.Thread(target=fake.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{fake.server_address[1]}"


def say_up(robot, **more):
    HOST["status"][robot] = {"state": "up", "environment": "mujoco"}
    HOST["rows"][(robot, "mujoco")] = {"robot": robot, "environment": "mujoco", "up": True, "host": URL, "gate": "127.0.0.1:8001", "referee": "127.0.0.1:8061", **more}


path = tmp / "installation.json"
path.write_text(json.dumps({"installation": 1, "state": str(tmp / "state"), "observatory": URL,
                            "environments": [{"robot": r, "environment": "mujoco", "host": URL} for r in (OAK, PLAIN)],
                            "robots": {r: {"registration": str(REPO / "robots" / r / "registration.json")} for r in (OAK, PLAIN)}}))
os.environ["OUTPOST_INSTALLATION"] = str(path)
inst = installation.load(path)
envs = Environments(inst, ttl=0.0)
mc = MissionControl([RobotConfig(robot_file()), *robot_configs(inst, envs, set())], state_dir=tmp / "state", environments=envs)
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()

STATES = (("on", {"name": OAK, "socket": "/x/i.sock", "control": CONTROL, "recordings_dir": "/x", "pid": 1, "contract": 1}, "Camera AI on (robot-er2)", False),
          ("off", {"name": OAK, "state": "off", "reason": "the installation has no `gateway` block"}, "Camera AI off: the installation has no `gateway` block", False),
          ("failed", {"name": OAK, "state": "failed", "reason": "outpost-perception exited 1: the key file is not mode 0600"},
           "Camera AI failed: outpost-perception exited 1: the key file is not mode 0600", True))
errors = []
with sync_playwright() as p:
    browser = launch(p)
    for scheme in ("dark", "light"):
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, color_scheme=scheme)
        page = ctx.new_page()
        page.set_default_timeout(15000)
        page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        page.on("console", lambda m: errors.append(f"console {m.type}: {m.text}") if m.type == "error" else None)

        def wait(js):
            try:
                page.wait_for_function(js, timeout=20000)
                return True
            except Exception:
                return False

        say_up(PLAIN)
        say_up(OAK)
        boot(page, BASE + "/", "window.__mc && window.__mc.ready")
        open_robot(page, PLAIN, "details")
        check(f"{scheme}: a robot with no perception sensor has no Camera AI row", wait(f"!!document.querySelector('[data-env-for=\"{PLAIN}\"]')")
              and page.locator(".env-ai").count() == 0 and "Camera AI" not in page.inner_text(f"[data-card=\"{PLAIN}\"]"), page.inner_text(f"[data-card=\"{PLAIN}\"]")[:200])
        open_robot(page, OAK, "details")
        for state, row, words, refused in STATES:
            say_up(OAK, perception=row)
            page.evaluate("window.__mc.loadRobots()")
            ok = wait(f"(() => {{ const e = document.querySelector('[data-env-for=\"{OAK}\"] .env-ai'); return !!e && e.dataset.ai === '{state}'; }})()")
            got = " ".join(page.locator(f'[data-env-for="{OAK}"] .env-ai').inner_text().split()) if ok else None
            check(f"{scheme} 390: {state}: the card says '{words}'", ok and got == words, got)
            open_robot(page, OAK, "drive")
            note = page.locator("#goal-fresh")
            if refused:
                check(f"{scheme} 390: failed: Run now is said to be refused before it is sent, with the reason", wait("!document.getElementById('goal-fresh').hidden")
                      and "will refuse this goal" in note.text_content() and "mode 0600" in note.text_content(), note.text_content())
            else:
                check(f"{scheme} 390: {state}: no refusal is claimed before sending (the navigator server's own refusal is the run's reason)", wait("document.getElementById('goal-fresh').hidden")
                      or "refuse" not in note.text_content(), note.text_content())
            check(f"{scheme} 390: {state}: no control address, key path or gateway address on the page", CONTROL not in page.content() and "43517" not in page.content(), None)
            check(f"{scheme} 390: {state}: no horizontal scroll", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), page.evaluate("[document.documentElement.scrollWidth, innerWidth]"))
            open_robot(page, OAK, "details")
        say_up(OAK, perception={"name": OAK, "socket": "/x/i.sock", "control": CONTROL, "recordings_dir": "/x", "pid": 1, "contract": 1})
        open_robot(page, OAK, "drives")
        page.evaluate("window.__mc.loadRobots()")
        ok = wait("!!document.querySelector('#rr-list .rr-ai')")
        check(f"{scheme} 390: the robot's run shows the Observatory's one line, with a link to its score", ok and LINE in page.locator("#rr-list .rr-ai-v").text_content()
              and page.locator("#rr-list .rr-ai-link").get_attribute("href").endswith("/debrief/" + KEY), page.locator("#rr-list").text_content()[:200])
        ctx.close()
    browser.close()
check("no console error or page error", errors == [], errors[:3])
srv.shutdown()
mc.close()
fake.shutdown()
shutil.rmtree(tmp, True)
finish("camera_ai_page")
