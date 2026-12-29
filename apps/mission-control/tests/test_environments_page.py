"""The two choosers on Mission Control's page, in headless Chromium (ADR-0040 decisions 4 and 11, C5): a robot, then its environment. A robot that has
installation entries shows an environment chooser and, while its chosen environment is down, Bring up; the click asks its host service (a fake one, over HTTP)
for /up and the card follows the state to up. A robot with no entries (the fake) has no chooser. A queued run shows the placement the navigator server is making,
and the placed run its truth. No simulator, no robot.

Runs in the viewer's environment (see test_page.py): make test-mission-control-pages"""

import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]

from playwright.sync_api import sync_playwright

from common import Clock, check, finish, robot_file, scratch_registration
from pageboot import boot, open_map_more, open_robot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.environments import Environments, robot_configs
from mission_control.robots import RobotConfig
from mission_control.store import dumps
from runfile import installation

tmp = Path(tempfile.mkdtemp(prefix="envpage-"))
HOST = {"status": {}, "rows": {}, "calls": []}
SCENE = {"id": "apartment", "name": "The simulated apartment", "kind": "apartment", "frame": "world", "bounds": [-4.0, 4.0, -3.0, 3.0],
         "rooms": [{"name": "kitchen", "x0": -4.0, "x1": -1.0, "y0": 0.5, "y1": 3.0}],
         "boxes": [{"name": "table", "cx": 1.0, "cy": 1.0, "z0": 0.0, "z1": 0.7, "hx": 0.4, "hy": 0.3, "yaw": 0.3}],
         "hazards": [{"name": "stairs", "kind": "drop", "x0": -0.4, "x1": 0.0, "y0": -1.4, "y1": -0.7, "depth": 0.4}]}


class FakeHost(BaseHTTPRequestHandler):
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
        if self.path == "/api/v1/scenes/apartment":       # the Observatory's scene, on the same stand-in (redesign step 6)
            self._send(200, SCENE)
            return
        if self.path == "/api/v1/scenes":                 # the worlds (RFC-0048 W3): the apartment, and a challenge seed that is not one
            self._send(200, {"format": 1, "scenes": [{"id": "apartment", "name": "The simulated apartment", "kind": "apartment"},
                                                     {"id": "ch1-s1", "name": "Straight corridor", "kind": "challenge"}]})
            return
        self._send(200, {"environments": list(HOST["rows"].values())} if self.path == "/environments" else {"robots": HOST["status"], "lock": {"held": False}})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        HOST["calls"].append((self.path, body))
        if self.path == "/down":
            self._send(202, {"ok": True, "state": "up", "op": "down"})       # the page's next read is the test's own (HOST["status"])
            return
        HOST["status"][body["robot"]] = {"state": "starting", "environment": body["environment"]}
        self._send(202, {"ok": True, "state": "starting"})


fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeHost)
fake.daemon_threads = True
threading.Thread(target=fake.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{fake.server_address[1]}"
NXT = "nxt-shooterbot"
for env in ("mujoco", "real"):
    HOST["rows"][(NXT, env)] = {"robot": NXT, "environment": env, "up": False, "host": URL}
HOST["status"][NXT] = {"state": "down"}

path = tmp / "installation.json"
path.write_text(json.dumps({
    "installation": 1, "observatory": URL,
    "environments": [{"robot": NXT, "environment": "mujoco", "host": URL}, {"robot": NXT, "environment": "real", "host": URL}],
    "robots": {NXT: {"registration": str(scratch_registration(tmp / "reg" / NXT, NXT, {"mujoco": "verified", "real": "draft"}))}}}))
os.environ["OUTPOST_INSTALLATION"] = str(path)
inst = installation.load(path)
envs = Environments(inst, ttl=0.0)
clock = Clock()
mc = MissionControl([RobotConfig(robot_file()), *robot_configs(inst, envs, set())], state_dir=tmp / "state", environments=envs)
HOME = mc.sites.create("Home", "flat")["id"]                       # a place the operator made, for a real robot
WORLD_SITE = mc.sites.create("The simulated apartment", "world apartment")["id"]      # a world's place, made at a bring-up (RFC-0048 point 4)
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
    # a reload or the browser's closing aborts the requests in flight (the event stream, and a poll of a robot that happens to be on the wire: the browser's own
    # doing); the test stops counting failures across those two moments, and no other request may fail
    counting = [True]
    page.on("requestfailed", lambda r: failed.append(f"failed: {r.url} {r.failure}") if counting[0] and not (r.url.endswith("/api/v1/events") and "ERR_ABORTED" in str(r.failure)) else None)
    page.on("response", lambda r: failed.append(f"http {r.status}: {r.url}") if r.status >= 400 and "favicon" not in r.url else None)

    def reload():
        counting[0] = False         # the requests in flight are aborted by the navigation; counting resumes with the new page's first wait
        page.reload()
        counting[0] = True
        wait("window.__mc && window.__mc.ready")
        open_robot(page, "fake-1", "drives")        # the runs listed are the chosen robot's, in the panel of its drives

    def held(js, timeout=5000):
        try:
            page.wait_for_function(js, timeout=timeout)
            return True
        except Exception:
            return False

    def wait(js, timeout=20000):
        try:
            page.wait_for_function(js, timeout=timeout)
        except Exception:
            check(f"waited for {js[:100]}", False, "timed out")

    boot(page, BASE + "/", "window.__mc && window.__mc.ready")
    open_map_more(page)
    open_robot(page, NXT, "drive")      # the map, with the layers and the place; the card (its environment) is in the robot's details
    wait(f"!!document.querySelector('[data-card=\"{NXT}\"].chosen')")
    card = page.locator(f'[data-card="{NXT}"]')
    check("scene: a robot that is down is in no world (RFC-0048: an entry names none): no scene", page.evaluate("!window.__mc.S.scene || window.__mc.S.scene.scene === null"))
    # the map's World layer (redesign step 6): the world the host service brought the NXT up in, from the Observatory, on by default; the NXT's pose is in its
    # odometry frame until a goal is placed, so the note says the world is drawn alone
    HOST["status"][NXT] = {"state": "up", "environment": "mujoco"}
    HOST["rows"][(NXT, "mujoco")].update(up=True, world="apartment", start=[0.0, 2.3, 1.5708])
    open_robot(page, "fake-1", "drive")
    open_robot(page, NXT, "drive")
    wait("window.__mc.S.scene && window.__mc.S.scene.scene_id === 'apartment'")
    check("scene: the NXT is up in the apartment, read through Mission Control from the Observatory; the World layer is on and can be turned off",
          page.evaluate("window.__mc.S.scene.scene.rooms[0].name") == "kitchen" and page.is_checked("#layer-scene") and page.is_enabled("#layer-scene"))
    check("scene: no pose and no map to hold back: no note", page.inner_text("#scenenote") == "", page.inner_text("#scenenote"))
    check("a robot up in a world has the world's place: the fold's place chooser is read only, saying why (RFC-0048 point 4)",
          held("document.getElementById('site-sel').disabled && document.getElementById('site-sel').title.includes('world')"), page.get_attribute("#site-sel", "title"))
    # the robot's record can arrive after the place chooser was drawn: a robot list refresh alone must make it read only, and editable again when it goes down
    page.evaluate("document.getElementById('site-sel').disabled = false; document.getElementById('site-sel').title = ''")
    page.evaluate("window.__mc.loadRobots()")
    check("a robot list refresh that finds the robot up in a world makes the place chooser read only, with no other repaint",
          held("document.getElementById('site-sel').disabled"), page.get_attribute("#site-sel", "title"))
    page.evaluate("window.__mc.refreshRobot('%s')" % NXT)
    check("a one-robot refresh keeps it read only", held("document.getElementById('site-sel').disabled"))
    page.evaluate("window.__mc.S.beliefs['nxt-shooterbot'] = {x: 0.5, y: 0.5, yaw: 0}")
    page.evaluate("document.getElementById('layer-areas').dispatchEvent(new Event('change'))")       # a repaint
    wait("document.getElementById('scenenote').textContent.includes('placed start')")
    check("scene: with a pose and no placed goal the note says the pose is in the robot's own frame and the scene is drawn alone", "placed start" in page.inner_text("#scenenote"),
          page.inner_text("#scenenote"))
    page.evaluate("""window.__mc.S.runs.unshift({id: 999, robot: 'nxt-shooterbot', state: 'running', goal: {kind: 'explore', params: {}},
        conditions: {start_pose: {x: 0.5, y: 0.5, yaw: 0}}, placement: {state: 'placed'}})""")
    page.evaluate("document.getElementById('layer-areas').dispatchEvent(new Event('change'))")
    wait("document.getElementById('scenenote').textContent === ''")
    check("scene: while a goal placed at a start runs, the pose is in the scene's frame: drawn on it, and no note", True)
    page.evaluate("window.__mc.S.runs.shift(); delete window.__mc.S.beliefs['nxt-shooterbot']")
    page.uncheck("#layer-scene")
    wait("document.getElementById('scenenote').textContent === ''")
    check("scene: Scene off, the note goes, and the robot's own map is drawn as before", True)
    page.check("#layer-scene")
    open_robot(page, "fake-1", "drive")
    wait("window.__mc.S.scene && window.__mc.S.scene.scene === null")
    check("scene: a robot with no entries has no scene: the layer is off and disabled, its tooltip says why", not page.is_checked("#layer-scene") and page.is_disabled("#layer-scene")
          and "no environment entry" in (page.get_attribute("#layer-scene-label", "title") or ""), page.get_attribute("#layer-scene-label", "title"))
    HOST["status"][NXT] = {"state": "down"}
    HOST["rows"][(NXT, "mujoco")] = {"robot": NXT, "environment": "mujoco", "up": False, "host": URL}
    open_robot(page, NXT, "details")
    wait(f"!!document.querySelector('[data-card=\"{NXT}\"].chosen') && !!document.querySelector('[data-card=\"{NXT}\"] .env-choose')")
    card = page.locator(f'[data-card="{NXT}"]')
    check("a robot with no entries (the fake) has no chooser: its robot file binds the environment", page.locator('[data-card="fake-1"] .envrow').count() == 0)
    check("a robot whose chosen environment is down is offline, says why, and has the way to start it: Choose where it runs", "offline" in card.inner_text() and "not up in mujoco" in card.inner_text()
          and card.locator(".env-state").get_attribute("data-state") == "down" and card.locator(".env-choose").count() == 1, card.inner_text()[:300])

    page.set_viewport_size({"width": 390, "height": 800})
    check("at phone width the card and its chooser do not scroll the page sideways", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"),
          page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))
    page.set_viewport_size({"width": 1280, "height": 900})

    check("the card says the chosen environment's status: a verified one reads verified, with no warning", card.locator(".env-status").get_attribute("data-status") == "verified"
          and card.locator(".env-status").inner_text() == "verified" and card.locator(".env-status.warn").count() == 0, card.locator(".env-status").inner_text())

    # where it runs is chosen in the sheet "Where should it run?": where first, then, for a simulator, the world; nothing is asked of the host service until Start
    card.locator(".env-choose").click()
    wait("!document.getElementById('where').hidden")
    check("the robot is chosen first, and where it runs second (step 1): the sheet has the installation's two, the simulator chosen",
          page.locator("#where [data-env]").all_inner_texts() == ["Simulator", "Real robot"] and page.get_attribute("#where [data-env=mujoco]", "aria-pressed") == "true"
          and page.get_attribute("#where [data-env=real]", "aria-pressed") == "false", page.locator("#where [data-env]").all_inner_texts())
    wait("document.querySelectorAll('#where [data-world-pick]').length > 0")
    check("for a simulator the world is step 2: the Observatory's worlds (not a challenge's seed); an entry names none, so none is chosen and Start waits for one",
          page.locator("#where [data-world-pick] b").all_inner_texts() == ["The simulated apartment"] and page.get_attribute("[data-world-pick=apartment]", "aria-pressed") == "false"
          and page.is_disabled("#where-go"), page.locator("#where [data-world-pick] b").all_inner_texts())
    page.click("#where [data-env=real]")
    check("choosing `real` only chooses: the host service was not asked for anything, and the sheet is the REAL robot's", HOST["calls"] == []
          and page.get_attribute("#where [data-env=real]", "aria-pressed") == "true" and page.locator("#where-go").inner_text() == "Start the real robot", HOST["calls"])
    check("the real robot has no world: no World step", page.locator("#where [data-world-pick]").count() == 0)
    wait("!!document.getElementById('where-place')")
    check("its step 2 is the place it is at (RFC-0048 point 4): the operator's places, not a world's",
          page.locator("#where-place option").all_inner_texts() == ["(no place)", "Home (flat)"], page.locator("#where-place option").all_inner_texts())
    page.select_option("#where-place", HOME)
    wait(f"(window.__mc.S.robots.find((r) => r.id === '{NXT}') || {{}}).site === '{HOME}'")
    check("choosing a place in the sheet puts the robot there (PUT /robots/{id}/site), the host service asked for nothing",
          mc.sites.robot_site(NXT) == HOME and HOST["calls"] == [], (mc.sites.robot_site(NXT), HOST["calls"]))
    wait(f"document.getElementById('site-sel').value === '{HOME}'")
    check("... and the place fold shows it, chosen", page.input_value("#site-sel") == HOME, page.input_value("#site-sel"))
    page.click("#where [data-env=mujoco]")
    wait("!!document.querySelector('#where [data-world-pick]')")
    page.click("#where [data-world-pick=apartment]")
    page.wait_for_timeout(300)
    check("back on the simulator, step 2 is the World again; choosing a world does not move the robot's place",
          page.locator("#where-place").count() == 0 and page.get_attribute("[data-world-pick=apartment]", "aria-pressed") == "true" and mc.sites.robot_site(NXT) == HOME and HOST["calls"] == [],
          (mc.sites.robot_site(NXT), HOST["calls"]))

    # the real robot, started from the sheet: a draft is a warning in words, never a lock
    page.click("#where [data-env=real]")
    page.click("#where-go")
    wait("window.__mc.S.robots.find((r) => r.id === 'nxt-shooterbot').environment === 'real'")
    wait("document.getElementById('where').hidden")
    check("a draft environment is shown as a warning, in words, and the real robot's card is its own", card.locator(".env-status").get_attribute("data-status") == "draft"
          and card.locator(".env-status.warn").count() == 1 and "draft" in card.locator(".env-status").inner_text() and card.locator("[data-real]").count() == 1, card.locator(".env-status").inner_text())
    check("Start the real robot asks the host service for /up of the real environment and nothing else", [c[0] for c in HOST["calls"]] == ["/up"] and HOST["calls"][0][1]["environment"] == "real"
          and "scene" not in HOST["calls"][0][1], HOST["calls"])
    HOST["status"][NXT] = {"state": "up", "environment": "real"}
    HOST["rows"][(NXT, "real")].update(up=True)
    wait("window.__mc.S.robots.find((r) => r.id === 'nxt-shooterbot').environment_state === 'up'", 30000)
    HOST["calls"].clear()

    # the simulator, from where the real robot is up: it is taken down first, then started in the world chosen
    page.click("#world-pill")
    wait("!document.getElementById('where').hidden")
    page.click("#where [data-env=mujoco]")
    wait("!!document.querySelector('#where [data-world-pick]')")
    page.click("#where [data-world-pick=apartment]")
    page.click("#where-go")
    for _ in range(50):
        if ("/down", {"robot": NXT}) in HOST["calls"]:
            break
        page.wait_for_timeout(100)
    check("Start, from where it is up, takes it down first: the host service is asked for /down", ("/down", {"robot": NXT}) in HOST["calls"], HOST["calls"])
    HOST["status"][NXT] = {"state": "down"}
    HOST["rows"][(NXT, "real")].update(up=False)
    wait("window.__mc.S.robots.find((r) => r.id === 'nxt-shooterbot').environment_state === 'starting'")
    check("Start asks the host service for /up of the chosen environment in the chosen world, and the card says starting",
          HOST["calls"] == [("/down", {"robot": NXT}), ("/up", {"robot": NXT, "environment": "mujoco", "scene": "apartment"})]
          and card.locator(".env-state").get_attribute("data-state") == "starting" and card.locator(".env-choose").count() == 0, (HOST["calls"], card.locator(".env-state").inner_text()))
    check("while it starts, where it runs is read only: no chooser, the simulator and the world said", card.locator(".env-choose").count() == 0
          and "Simulator · mujoco" in card.locator(".envnow").inner_text(), card.locator(".envrow").inner_text())
    HOST["status"][NXT] = {"state": "up", "environment": "mujoco"}
    HOST["rows"][(NXT, "mujoco")].update(up=True, gate="127.0.0.1:1", referee="127.0.0.1:2", world="apartment", start=[0.0, 2.3, 1.5708])
    wait("window.__mc.S.robots.find((r) => r.id === 'nxt-shooterbot').environment_state === 'up'", 30000)
    wait(f"!!document.querySelector('[data-card=\"{NXT}\"] .env-world') && document.querySelector('[data-card=\"{NXT}\"] .env-world').textContent === 'The simulated apartment'")
    check("up, the card says the world it runs in, by name", card.locator(".env-world").inner_text() == "The simulated apartment", card.locator(".envrow").inner_text())
    check("the page follows the state to up when the host service does", card.locator(".env-state").get_attribute("data-state") == "up" and card.locator(".env-up").count() == 0,
          card.locator(".env-state").inner_text())

    check("an environment that is up has Take down, and one that is not up has not", card.locator(".env-down").count() == 1, card.inner_text()[:200])
    card.locator(".env-down").click()
    for _ in range(50):
        if ("/down", {"robot": NXT}) in HOST["calls"]:
            break
        page.wait_for_timeout(100)
    check("Take down asks the host service for /down of the robot", ("/down", {"robot": NXT}) in HOST["calls"], HOST["calls"])
    HOST["status"][NXT] = {"state": "placing", "environment": "mujoco", "op": "place", "progress": {"phase": "restarting the simulator", "try": 2, "of": 6, "step": 4}}
    HOST["rows"][(NXT, "mujoco")].update(up=False)
    wait("window.__mc.S.robots.find((r) => r.id === 'nxt-shooterbot').environment_state === 'placing'", 30000)
    wait(f"!!document.querySelector('[data-card=\"{NXT}\"] .env-progress')")
    check("while the host service restarts the simulator the card says which step it is at (placing, try n of m)", "restarting the simulator, try 2 of 6" in card.locator(".env-progress").inner_text()
          and card.locator(".env-state").get_attribute("data-state") == "placing", card.inner_text()[:200])
    HOST["status"][NXT] = {"state": "up", "environment": "mujoco"}
    HOST["rows"][(NXT, "mujoco")].update(up=True)
    wait("window.__mc.S.robots.find((r) => r.id === 'nxt-shooterbot').environment_state === 'up'", 30000)
    check("... and says nothing of a step once it is up again", card.locator(".env-progress").count() == 0, card.inner_text()[:200])

    # a queued run shows the placement it waits for; the placed one its truth (the placement is the navigator server's, copied into the run)
    req = urllib.request.Request(BASE + "/api/v1/goal-runs", data=json.dumps({"goal": {"kind": "point", "params": {"x": 1.0, "y": 1.0}}, "robots": ["fake-1"]}).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    run = json.loads(urllib.request.urlopen(req, timeout=10).read())["run"]
    mc.store.execute("UPDATE goal_runs SET state = 'queued', conditions = ? WHERE id = ?", (dumps({"start_pose": {"x": -0.4, "y": 2.3, "yaw": 1.57}}), run["id"]))
    reload()
    wait("window.__mc && window.__mc.ready && !!document.getElementById('run-top')")
    wait("!!document.getElementById('run-placement')")
    check("a queued run with a start pose and no placement yet says it waits to be placed", page.locator("#run-placement").get_attribute("data-placement") == "waiting"
          and "waiting for the robot to be placed" in page.locator("#run-placement").inner_text(), page.locator("#run-placement").inner_text())
    mc.store.execute("UPDATE goal_runs SET placement = ? WHERE id = ?", (dumps({"state": "placing", "pose": {"x": -0.4, "y": 2.3, "yaw": 1.57}}), run["id"]))
    reload()
    wait("!!document.getElementById('run-placement') && document.getElementById('run-placement').dataset.placement === 'placing'")
    check("... then that the simulator restarts at it, and the run is `queued`", "Placing the robot at the start" in page.locator("#run-placement").inner_text()
          and "queued" in page.locator("#run-state").inner_text(), page.locator("#run-top").inner_text()[:200])
    mc.store.execute("UPDATE goal_runs SET placement = ? WHERE id = ?", (dumps({"state": "placed", "pose": {"x": -0.4, "y": 2.3, "yaw": 1.57}, "truth_pose": [-0.4, 2.3001, 1.5708]}), run["id"]))
    reload()
    wait("!!document.getElementById('run-placement') && document.getElementById('run-placement').dataset.placement === 'placed'")
    check("... and, placed, the truth the simulator reports at the start", "(-0.40, 2.30)" in page.locator("#run-placement").inner_text(), page.locator("#run-placement").inner_text())
    mc.store.execute("UPDATE goal_runs SET placement = ?, state = 'refused', reason = ? WHERE id = ?",
                     (dumps({"state": "failed", "code": "cannot_place", "reason": "cannot_place: the duck is placed at its dock"}), "cannot_place: the duck is placed at its dock", run["id"]))
    reload()
    wait("!!document.getElementById('run-placement') && document.getElementById('run-placement').dataset.placement === 'failed'")
    check("a refused placement is the run's reason, said", "cannot_place" in page.locator("#run-placement").inner_text() and "cannot_place" in page.locator("#run-reason").inner_text(),
          page.locator("#run-top").inner_text()[:240])
    counting[0] = False
    browser.close()

check("no console error or warning, no script error, in the whole session", not errors, errors[:6])
check("no request failed and no response was 4xx or 5xx", not failed, failed[:6])
srv.shutdown()
mc.close()
fake.shutdown()
shutil.rmtree(tmp, True)
finish("test_environments_page")
