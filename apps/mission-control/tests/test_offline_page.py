"""A robot with installation entries and no host service answering: Mission Control's page and the robot's own page load with the robot shown offline, no
console error, no script error and no failed request or 4xx/5xx (a found-in-production defect: the map read answered 500, and the page asked for it
of a robot it had listed offline). No simulator, no robot.

Runs in the viewer's environment (see test_page.py): make test-mission-control-pages"""

import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import Clock, check, finish, installation_file
from pageboot import boot, open_robot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.environments import Environments, robot_configs
from runfile import installation

tmp = Path(tempfile.mkdtemp(prefix="offpage-"))
path = installation_file(tmp / "installation.json", environments=[{"robot": "duck", "environment": "pollen", "host": "http://127.0.0.1:1"}])
os.environ["OUTPOST_INSTALLATION"] = str(path)          # the registry reads it: never this machine's installation
inst = installation.load(path)
envs = Environments(inst, ttl=0.0, timeout=1.0)
clock = Clock()
mc = MissionControl(robot_configs(inst, envs, set()), state_dir=tmp / "state", environments=envs)
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()

errors, failed = [], []
with sync_playwright() as p:
    browser = launch(p)
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, color_scheme="dark")
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.on("console", lambda m: errors.append(f"console {m.type}: {m.text}") if m.type in ("error", "warning") and "GL Driver Message" not in m.text else None)
    counting = [True]
    page.on("requestfailed", lambda r: failed.append(f"failed: {r.url} {r.failure}") if counting[0] and not (r.url.endswith("/api/v1/events") and "ERR_ABORTED" in str(r.failure)) else None)
    page.on("response", lambda r: failed.append(f"http {r.status}: {r.url}") if r.status >= 400 and "favicon" not in r.url else None)

    boot(page, BASE + "/", "window.__mc && window.__mc.ready")
    open_robot(page, "duck", "details")
    page.wait_for_selector('[data-card="duck"]')
    card = page.locator('[data-card="duck"]')
    check("the robot is listed offline, with why", "offline" in card.inner_text() and "does not answer" in card.inner_text(), card.inner_text()[:300])
    page.click("#robot-duck")
    page.wait_for_timeout(1500)
    page.goto(BASE + "/#robot/duck")
    page.wait_for_function("window.__mc && window.__mc.ready && !document.getElementById('robot-page').hidden")
    page.wait_for_timeout(1500)
    check("the robot's own page is open", page.locator("#robot-page").is_visible())
    counting[0] = False
    browser.close()

check("no console error or warning, no script error, in the whole session", not errors, errors[:6])
check("no request failed and no response was 4xx or 5xx", not failed, failed[:6])
srv.shutdown()
mc.close()
shutil.rmtree(tmp, True)
finish("test_offline_page")
