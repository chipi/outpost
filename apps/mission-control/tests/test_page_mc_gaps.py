"""Mission Control's page, the gaps of the acceptance pass of 2026-12-09 that are the page's own, in headless Chromium (the real server, two fake robots,
an answer rewritten by the browser's own route where the check is how the page says what the server sent):

  D1     the home map draws the robot, and during a goal the goal point and the plan, with no site chosen (as the acceptance pass saw it with the duck)
  N6     a robot with no live map and no pose of its own (the NXT in the simulator): its card says why it has no pose, shows the navigator's belief while a goal
         runs, and the map shows the scene it was offered
  T4     the Training panel (RFC-0057 step 4): a job.json recorded in the form, a request listed with its state, the operator's presses move it (a manual
         request has no cancel and no STOP), the import's confirm is recorded only when the Observatory reports it, and a refusal is said in the page
  N7(b)  a goal run that ended `refused` after it had moved is said "stopped after N s: no path on the map", not "refused", N the navigator's result.time_s (the Observatory's run page says it too); one that never started stays refused

Runs in the viewer's environment (see test_page.py): make test-mission-control-pages"""

import atexit
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import check, finish, installation_file, robot_file
from pageboot import boot, open_robot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import installation

ROOT = Path(__file__).resolve().parents[3]
# the Observatory's environment, where the page tests run, has no copy of libs/learning (Mission Control's own has): a new request is validated by it
sys.path[:0] = [str(ROOT / "libs" / "learning" / "src"), str(ROOT / "libs" / "modelgate" / "src")]

SHOTS = Path(os.environ.get("MISSION_CONTROL_SHOTS", tempfile.mkdtemp(prefix="mc-shots-")))
SHOTS.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp(prefix="mc-page-mc-gaps-"))
atexit.register(shutil.rmtree, tmp, True)

os.environ[installation.ENV] = str(installation_file(tmp / "installation.json", state=str(tmp / "inst-state"), robots={
    "nxt-shooterbot": {"registration": str(ROOT / "robots" / "nxt-shooterbot" / "registration.json"), "variant": "sim"}}))
mc = MissionControl([RobotConfig(robot_file("fake-1")), RobotConfig(robot_file("fake-2")), RobotConfig({"id": "nxt-sim", "robot": "nxt-shooterbot", "adapter": {"type": "fake"}})],
                    state_dir=tmp / "state")
SCENE = {"kind": "occupancy_grid", "resolution_m": 1.0, "origin": [-1.0, -1.0], "width": 2, "height": 2, "data": [100, 0, 0, 0], "frame": "site", "version": 0,
         "scene": "apartment", "scene_sha256": "sha256:x", "band_m": 0.12}
nxt = mc.robot("nxt-sim")
nxt.navigator.scene_map = lambda: dict(SCENE)                    # what the runner's scene.map would answer
_handle = nxt.gate.handle


def _no_pose(conn, method, *a, **k):
    """The NXT reports no pose of its own (its tracks' dead reckoning is the navigator's): Mission Control's own reads see none; the fake navigator's connection still does."""
    out = _handle(conn, method, *a, **k)
    return {key: v for key, v in out.items() if key != "pose"} if method == "robot.state" and conn == nxt._conn else out


nxt.gate.handle = _no_pose
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()


def call(method, path, body=None):
    req = urllib.request.Request(BASE + "/api/v1" + path, data=None if body is None else json.dumps(body).encode(), method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def wait(page, js, timeout=8000, arg=None):
    page.wait_for_function(js, arg=arg, timeout=timeout, polling=30)


def holds(page, js, timeout=4000, arg=None):
    try:
        page.wait_for_function(js, arg=arg, timeout=timeout, polling=30)
        return True
    except Exception:
        return False


errors = []
POINT = {"kind": "point", "params": {"x": 0.3, "y": 0.1}, "must_not": [], "expect": "reach"}
FINAL = ("reached", "done", "refused", "timeout", "stalled", "cancelled", "failed")


def finished_run(x):
    rid = call("POST", "/goal-runs", {"goal": {**POINT, "params": {"x": x, "y": 0.0}, "sim_first": True}, "robots": ["fake-1"]})["run"]["id"]
    end = time.time() + 30
    while call("GET", f"/goal-runs/{rid}")["run"]["state"] not in FINAL and time.time() < end:
        time.sleep(0.1)
    return rid


RUN = finished_run(0.3)


def rewrite_run(rid, **over):
    """The run `rid` as the server would give it had it ended another way: GET /goal-runs and GET /goal-runs/{id} carry the same fields."""
    def edit(r):
        return {**r, **{k: v for k, v in over.items() if k != "progress"}, **({"progress": {**(r.get("progress") or {}), **over["progress"]} if over["progress"] else None} if "progress" in over else {})}

    def handler(route):
        resp = route.fetch()
        j = resp.json()
        if "run" in j and j["run"].get("id") == rid:
            j["run"] = edit(j["run"])
        if "runs" in j:
            j["runs"] = [edit(r) if r.get("id") == rid else r for r in j["runs"]]
        route.fulfill(response=resp, json=j)
    return handler


with sync_playwright() as p:
    browser = launch(p)

    def newpage(width=1280, height=900, scheme="dark"):
        ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme)
        pg = ctx.new_page()
        pg.set_default_timeout(8000)
        pg.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        pg.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
        return pg

    def close(pg):
        pg.unroute_all(behavior="ignoreErrors")
        pg.context.close()

    def go(pg, hash_=""):
        boot(pg, BASE + "/" + hash_, "window.__mc && window.__mc.ready")

    PROBE = """(spec) => {
      window.__mc.draw();
      const cv = document.getElementById('map'), ctx = cv.getContext('2d'), dpr = window.devicePixelRatio || 1, css = getComputedStyle(document.documentElement);
      const rgb = (v) => { const c = document.createElement('canvas'); c.width = c.height = 1; const g = c.getContext('2d'); g.fillStyle = css.getPropertyValue(v).trim(); g.fillRect(0, 0, 1, 1); return [...g.getImageData(0, 0, 1, 1).data]; };
      const near = (x, y, want) => { const [sx, sy] = window.__mc.toScreen(x, y);
        for (let dx = -2; dx <= 2; dx++) for (let dy = -2; dy <= 2; dy++) { const d = ctx.getImageData(Math.round(sx * dpr) + dx, Math.round(sy * dpr) + dy, 1, 1).data;
          if (Math.abs(d[0] - want[0]) < 12 && Math.abs(d[1] - want[1]) < 12 && Math.abs(d[2] - want[2]) < 12) return true; }
        return false; };
      return spec.map(([x, y, v]) => near(x, y, rgb(v)));
    }"""

    # --- N6: the NXT in the simulator on the home page ---------------------------------------------------------------------------------
    pg = newpage()
    go(pg, "")
    wait(pg, "!!document.getElementById('robot-nxt-sim')")
    open_robot(pg, "nxt-sim", "details")        # its card is in "About this robot"
    wait(pg, "window.__mc.S.robot === 'nxt-sim'")
    card = lambda: pg.locator("#robot-nxt-sim").inner_text().replace("\n", " ")        # noqa: E731
    holds(pg, "document.getElementById('robot-nxt-sim').innerText.includes('pose')")
    check("N6: a robot that reports no pose says why on its card, not a dash", "no localisation" in card(), card())
    open_robot(pg, "nxt-sim", "drive")        # the map is the view of "Drive it by hand"
    check("N6: the map says which map it shows", holds(pg, "((document.getElementById('mapnote') || {}).innerText || '').includes(\"the simulator's scene\")", 4000),
          pg.evaluate("(document.getElementById('mapnote') || {}).innerText"))
    got = pg.evaluate(PROBE, [[-0.5, -0.5, "--data-occupied"], [0.5, 0.5, "--data-free"]])
    check("N6: with no live map the map draws the scene it was offered (the occupied cell, then a free one)", got == [True, True], got)
    rid = call("POST", "/goal-runs", {"goal": {**POINT, "params": {"x": 3.0, "y": 0.0}, "sim_first": True}, "robots": ["nxt-sim"]})["run"]["id"]
    wait(pg, f"window.__mc.S.runs.some((r) => r.id === {rid} && r.state === 'running' && r.progress && r.progress.pose)", 15000)
    open_robot(pg, "nxt-sim", "details")
    check("N6: while a goal runs the card shows the navigator's belief of the pose",
          holds(pg, "/pose\\s+-?\\d+\\.\\d\\d, -?\\d+\\.\\d\\d/.test(document.getElementById('robot-nxt-sim').innerText)", 6000), card())
    call("POST", f"/goal-runs/{rid}/cancel")
    close(pg)

    # --- D1: the home map during a goal --------------------------------------------------------------------------------------------
    pg = newpage()
    go(pg, "")
    open_robot(pg, "fake-1", "drive")        # the home map is the view of "Drive it by hand"
    wait(pg, "!!window.__mc.S.robots.find((r) => r.id === 'fake-1' && r.status && r.status.pose) && window.__mc.S.robot === 'fake-1'")
    check("D1: the robot has no site", pg.evaluate("window.__mc.S.site") is None)
    pose = pg.evaluate("window.__mc.S.robots.find((r) => r.id === 'fake-1').status.pose")
    check("D1: the robot's pose is drawn on the map with no site chosen", pg.evaluate(PROBE, [[pose["x"], pose["y"], "--data-truth"]]) == [True], pose)
    goal = [pose["x"] + 3.0, pose["y"]]
    rid = call("POST", "/goal-runs", {"goal": {**POINT, "params": {"x": goal[0], "y": goal[1]}, "sim_first": True}, "robots": ["fake-1"]})["run"]["id"]
    wait(pg, f"window.__mc.S.runs.some((r) => r.id === {rid} && r.state === 'running' && r.progress && r.progress.pose)", 15000)
    holds(pg, f"window.__mc.S.runs.some((r) => r.id === {rid} && r.progress && r.progress.plan)", 5000)       # a navigator that reports none never gets here: the check below fails
    run = pg.evaluate(f"window.__mc.S.runs.find((r) => r.id === {rid})")
    along = [[pose["x"] + 1.0 + 0.1 * i, pose["y"], "--data-plan"] for i in range(15)]       # the plan is dashed: some point of the stretch between is on a dash
    got = pg.evaluate(PROBE, [[goal[0], goal[1], "--data-plan"], *along])
    check("D1: during the goal the map draws the goal point", got[0] is True, got[0])
    check("D1: during the goal the map draws the plan the navigator reports (progress.plan)", any(got[1:]) and len((run["progress"] or {}).get("plan") or []) >= 2,
          (got[1:], (run["progress"] or {}).get("plan")))
    call("POST", f"/goal-runs/{rid}/cancel")
    wait(pg, f"window.__mc.S.runs.some((r) => r.id === {rid} && r.state === 'cancelled')", 15000)
    after = pg.evaluate(PROBE, [[goal[0], goal[1], "--data-plan"]])
    check("D1: the goal point is gone when the run has ended", after == [False], after)
    close(pg)

    # --- R1: the robot's own goal run holds it: busy, not a warning --------------------------------------------------------------------
    pg = newpage()
    go(pg, "#robot/fake-1/checks")
    wait(pg, "!!document.querySelector('#readiness-checks [data-check=free]')")
    check("R1: a free robot reads ready", pg.locator("#verdict").get_attribute("data-status") == "ok" and pg.locator("#readiness-checks [data-check=free]").get_attribute("data-status") == "ok",
          pg.locator("#verdict").inner_text())
    rid = call("POST", "/goal-runs", {"goal": {**POINT, "params": {"x": 3.0, "y": 0.0}, "sim_first": True}, "robots": ["fake-1"]})["run"]["id"]
    wait(pg, f"window.__mc.S.runs.some((r) => r.id === {rid} && r.state === 'running')", 15000)
    pg.evaluate("window.__mc.refreshRobot('fake-1')")
    holds(pg, "document.querySelector('#readiness-checks [data-check=free]')?.dataset.status === 'neutral'", 6000)
    free = pg.locator("#readiness-checks [data-check=free]")
    check("R1: its own goal run holding it is busy, not a warning", free.get_attribute("data-status") == "neutral" and f"goal run #{rid}" in free.inner_text()
          and "busy" in free.inner_text(), free.inner_text())
    check("R1: the header says busy, not check first", pg.locator("#verdict").inner_text().split()[-1] == "busy" and pg.locator("#readiness-overall").inner_text().split()[-1] == "busy"
          and pg.locator("#verdict").get_attribute("data-status") == "neutral", (pg.locator("#verdict").inner_text(), pg.locator("#verdict").get_attribute("data-status")))
    pg.screenshot(path=str(SHOTS / "r1-busy-desktop-dark.png"))
    check("R1: the page's front says it is driving, and that nothing needs a person", pg.locator("#rp-says h1").text_content() == "It is driving."
          and pg.locator("#rp-says li[data-status=warn], #rp-says li[data-status=error]").count() == 0, pg.locator("#rp-says").text_content())
    call("POST", f"/goal-runs/{rid}/cancel")
    wait(pg, f"window.__mc.S.runs.some((r) => r.id === {rid} && r.state === 'cancelled')", 15000)
    call("POST", "/robots/fake-2/lock", {"client": "someone-else"})
    pg.evaluate("location.hash = '#robot/fake-2/checks'")
    wait(pg, "window.__mc.S.robot === 'fake-2'")
    pg.evaluate("window.__mc.refreshRobot('fake-2')")
    holds(pg, "document.querySelector('#readiness-checks [data-check=free]')?.dataset.status === 'warn'", 6000)
    check("R1: a lease held by someone else still warns, and the header says check first", pg.locator("#readiness-checks [data-check=free]").get_attribute("data-status") == "warn"
          and "someone-else" in pg.locator("#readiness-checks [data-check=free]").inner_text() and pg.locator("#verdict").inner_text().split("\n", 1)[-1] == "check first",
          (pg.locator("#readiness-checks [data-check=free]").inner_text(), pg.locator("#verdict").inner_text()))
    close(pg)

    # --- R2: the link the EV3 reports ("local": its gate runs on the robot itself) is a link the card knows ---------------------------------
    pg = newpage()
    go(pg, "#robot/fake-2")
    wait(pg, "!!document.querySelector('#readiness-checks [data-check=link]')")
    pg.evaluate("""() => { const mc = window.__mc, r = mc.S.robots.find((x) => x.id === 'fake-2'); r.status = {...r.status, link: 'local'}; mc.renderRobotPage(); }""")
    link = pg.locator("#readiness-checks [data-check=link]")
    check("R2: link 'local' reads ok and says what it is, not unknown", link.get_attribute("data-status") == "ok" and "local" in link.inner_text()
          and "does not know" not in link.inner_text(), link.inner_text())
    pg.evaluate("""() => { const mc = window.__mc, r = mc.S.robots.find((x) => x.id === 'fake-2'); r.status = {...r.status, link: 'carrier-pigeon'}; mc.renderRobotPage(); }""")
    check("R2: a link the card does not know is still unknown", link.get_attribute("data-status") == "unknown", link.inner_text())
    close(pg)

    # --- N7(b): refused after it moved --------------------------------------------------------------------------------------------------
    for label, over, words, reason_text in (
        ("moved 22 s", {"state": "refused", "reason": "no path on the map", "result": {"status": "refused", "time_s": 22.0}, "progress": {"elapsed_s": 24.0}},
         "stopped", "stopped after 22 s: no path on the map"),
        ("no time_s but a progress time", {"state": "refused", "reason": "no path on the map", "result": {"status": "refused"}, "progress": {"elapsed_s": 22.0}},
         "refused", "no path on the map"),
        ("never moved", {"state": "refused", "reason": "no path on the map", "progress": {"elapsed_s": 0.0}}, "refused", "no path on the map"),
        ("no progress at all", {"state": "refused", "reason": "start boxed in", "progress": None}, "refused", "start boxed in"),
    ):
        pg = newpage()
        pg.route(re.compile(rf".*/api/v1/goal-runs(/{RUN})?(\?.*)?$"), rewrite_run(RUN, **over))
        go(pg, "")
        open_robot(pg, "fake-1", "drive")
        wait(pg, f"!!document.querySelector('#run-list [data-run=\"{RUN}\"]')")
        pg.evaluate(f"document.querySelector('#run-list [data-run=\"{RUN}\"]').click()")
        wait(pg, "!!document.getElementById('run-state')")
        listed = pg.locator(f"#run-list [data-run='{RUN}']").inner_text()
        badge = pg.locator("#run-state").inner_text()
        reason = pg.locator("#run-reason").inner_text() if holds(pg, "!!document.getElementById('run-reason')", 1500) else ""
        check(f"N7b [{label}]: the run's badge says {words!r}", badge.strip() == words, badge)
        check(f"N7b [{label}]: the run list says it too", words in listed and ("refused" in listed) == (words == "refused"), listed)
        check(f"N7b [{label}]: the reason line is {reason_text!r}", reason == reason_text, reason)
        close(pg)

    # --- T4: the Training panel ---------------------------------------------------------------------------------------------------------
    TRAIN_JOB = {"job": 1, "kind": "policy", "trainer": "colab",
                 "recipe": {"repo": "https://example.test/microduck-nav", "commit": "a" * 40, "entry": "train", "environment": {"lock_sha256": "b" * 64}},
                 "checkpoint_interval": 50, "seed": 7, "max_runtime": "210m", "out_dir": "logs/out", "attempt": 1,
                 "requirements": {"accelerator": "cuda", "memory_gb": 8, "gpu_hours_cap": 3}}
    imports = {}

    class TrainObs(BaseHTTPRequestHandler):
        def do_GET(self):
            jid = self.path.rsplit("/", 1)[-1]
            hit = imports.get(jid)
            data = json.dumps({"job_id": jid, "receipt": hit, "result": {"state": "stopped_with_checkpoint"}} if hit else {"error": "none"}).encode()
            self.send_response(200 if hit else 404)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    tobs = ThreadingHTTPServer(("127.0.0.1", 0), TrainObs)
    threading.Thread(target=tobs.serve_forever, daemon=True).start()
    was = os.environ[installation.ENV]
    os.environ[installation.ENV] = str(installation_file(tmp / "training-installation.json", {}, observatory=f"http://127.0.0.1:{tobs.server_address[1]}",
                                                         trainers=[{"name": "colab", "kind": "manual", "accelerator": "cuda", "memory_gb": 16}]))
    pg = newpage()
    go(pg, "#training")
    wait(pg, "!!document.getElementById('training-head')")
    check("T4: the Training panel is a page of its own (#training), opened, and says there are no requests", pg.get_attribute("#training-head", "aria-expanded") == "true"
          and pg.is_visible("#training-body"), pg.get_attribute("#training-head", "aria-expanded"))
    check("T4: opened it says so, and says nothing reaches a trainer and there is no STOP", "No training request yet." in pg.inner_text("#training-list")
          and "no STOP" in pg.inner_text("#training-body"), pg.inner_text("#training-body")[:300])
    pg.click("#training-new > summary")
    pg.fill("#training-job", "not json")
    pg.click("#training-record")
    wait(pg, "!document.getElementById('toast').hidden && document.getElementById('toast').classList.contains('err')")
    check("T4: a job that is not JSON is said in the page, and nothing is recorded", "not JSON" in pg.inner_text("#toast") and call("GET", "/training-requests")["requests"] == [])
    pg.fill("#training-job", json.dumps({**TRAIN_JOB, "trainer": "nowhere"}))
    pg.click("#training-record")
    wait(pg, "document.getElementById('toast').textContent.includes('unknown_trainer')")
    check("T4: a job the validation refuses is said with its reason, and nothing is recorded", call("GET", "/training-requests")["requests"] == [], pg.inner_text("#toast"))
    pg.fill("#training-job", json.dumps(TRAIN_JOB))
    pg.fill("#training-note", "tonight")
    pg.click("#training-record")
    wait(pg, "!!document.querySelector('#training-list [data-training]')")
    row = pg.locator("#training-list [data-training]")
    check("T4: a valid job is a request in the list: its trainer and kind, its state, its commit, its cap and the operator's note",
          row.get_attribute("data-training-state") == "requested" and "colab" in row.inner_text() and "Nothing watches colab" in row.inner_text() and "Waiting for your go" in row.inner_text() and "a" * 12 in row.inner_text()
          and row.locator("[data-limit=gpu] b").inner_text() == "3 h" and row.locator("[data-limit=usd] b").inner_text() == "No limit" and "tonight" in row.inner_text() and pg.inner_text("#training-sum") == "1 request, 1 open", row.inner_text())
    check("T4: the form is empty again, and the same job recorded again is the one request", pg.input_value("#training-job") == "")
    pg.fill("#training-job", json.dumps(TRAIN_JOB))
    pg.click("#training-record")
    wait(pg, "document.getElementById('toast').textContent.includes('already request')")
    check("T4: ... still one request", len(call("GET", "/training-requests")["requests"]) == 1)
    acts = lambda: pg.eval_on_selector_all("#training-list [data-action=state]", "els => els.map(e => e.dataset.to)")
    check("T4: a manual request offers the states that may follow and no cancel, and no stop", acts() == ["window_given", "expired"] and not pg.locator("#training-list >> text=/stop/i").count()
          and "no cancel" in row.inner_text(), acts())
    for to, then in (("window_given", ["up", "expired"]), ("up", ["running", "expired"]), ("running", ["done", "stopped_with_checkpoint", "interrupted", "failed"])):
        pg.click(f"#training-list [data-action=state][data-to={to}]")
        wait(pg, f"document.querySelector('#training-list [data-training]').dataset.trainingState === '{to}'")
        check(f"T4: pressing {to} moves the request there, and the page then offers {then}", acts() == then, acts())
    pg.click("#training-list [data-action=state][data-to=stopped_with_checkpoint]")
    wait(pg, "!!document.querySelector('#training-list [data-training-confirm]')")
    check("T4: a run that ended with a checkpoint says so, offers nothing further, and offers to record the import",
          "Stopped on time" in pg.inner_text("#training-list [data-role=state]") and acts() == [], pg.inner_text("#training-list"))
    pg.click("#training-list [data-training-history] > summary")
    past = pg.locator("#training-list .tr-past li").all_inner_texts()
    check("T4: the history has every state the request went through, who set it and the note", [p.split(" by ")[0] for p in past] == ["Waiting for your go", "Approved", "Machine is up", "Running", "Stopped on time"]
          and all(" by " in p for p in past) and "tonight" in past[0], past)
    pg.click("#training-list [data-training-confirm] > summary")
    jid = call("GET", "/training-requests")["requests"][0]["job_id"]
    pg.fill("#training-list [aria-label^='Bundle sha256']", "1" * 64)
    pg.fill("#training-list [aria-label^='Model sha256']", "2" * 64)
    pg.click("#training-list [data-action=confirm-import]")
    wait(pg, "document.getElementById('toast').textContent.includes('not_imported') || document.getElementById('toast').textContent.includes('holds no imported run')")
    check("T4: a confirm the Observatory does not know is refused in the page and recorded nowhere", call("GET", "/training-requests")["requests"][0]["import"] is None, pg.inner_text("#toast"))
    imports[jid] = {"job_id": jid, "bundle_sha256": "1" * 64, "model_sha256": "2" * 64}
    pg.fill("#training-list [aria-label^='Bundle sha256']", "1" * 64)
    pg.fill("#training-list [aria-label^='Model sha256']", "2" * 64)
    pg.click("#training-list [data-action=confirm-import]")
    wait(pg, "!!document.querySelector('#training-list [data-training-import]')")
    check("T4: once the Observatory reports it, the import is recorded and the page says by whom", "model " + "2" * 12 in pg.inner_text("#training-list [data-training-import]"), pg.inner_text("#training-list"))
    pg.reload()
    wait(pg, "!!document.querySelector('#training-list [data-training]')")
    check("T4: the ledger is the server's: after a reload the request, its state and its import are all there", pg.locator("#training-list [data-training]").count() == 1
          and pg.get_attribute("#training-head", "aria-expanded") == "true" and bool(pg.locator("#training-list [data-training-import]").count()))
    check("T4: the page's theme tokens are the panel's own colours: no fixed colour in the panel's script or style rules", not re.search(r"#[0-9a-fA-F]{3,6}\b|rgb\(",
          (ROOT / "apps/mission-control/src/mission_control/web/training.js").read_text() + "".join(ln for ln in (ROOT / "apps/mission-control/src/mission_control/web/style.css").read_text().splitlines() if "#training" in ln)))
    close(pg)
    # --- T5: the go (RFC-0057 step 5): the operator's own press, with what it covers in front of them ---------------------------------------
    key = tmp / "approval.key"
    key.write_text("approval-page-test-key-not-a-secret\n")
    os.chmod(key, 0o600)
    os.environ[installation.ENV] = str(installation_file(tmp / "approve-installation.json", {}, approval_key_file=str(key),
                                                         trainers=[{"name": "laptop", "kind": "local", "accelerator": "cuda", "memory_gb": 16, "run_as": "outpost-train", "python": "/usr/bin/python3"},
                                                                   {"name": "colab", "kind": "manual", "accelerator": "cuda", "memory_gb": 16}]))
    WHOLE = """() => { const go = document.querySelector('[data-training-approve]'), press = go.querySelector('[data-action=approve]').getBoundingClientRect();
      return [...go.querySelectorAll('.tr-job dd')].every((d) => { const b = d.getBoundingClientRect(); return b.height > 0 && b.bottom <= press.top && d.scrollHeight <= d.clientHeight + 1 && !d.closest('details'); }); }"""
    LONG_ARG = "--note=<img src=x onerror=window.__pwned=1><b>bold</b>" + "-and-a-very-long-argument-with-no-break" * 8
    local_job = {**TRAIN_JOB, "trainer": "laptop", "attempt": 2, "out_dir": "logs/out/with/a/long/path",
                 "recipe": {**TRAIN_JOB["recipe"], "entry": "scripts/train_nav.py", "args": {"template": {"seed": "--seed"}, "extra": ["--task", "Nav", LONG_ARG]}}, "requirements": {"accelerator": "cuda", "memory_gb": 8, "gpu_hours_cap": 3, "usd_cap": 5, "ends_before": "2026-12-27T23:20:00Z"}}
    call("POST", "/training-requests", {"job": local_job})
    pg = newpage()
    go(pg, "#training")
    wait(pg, "!!document.getElementById('training-head')")
    wait(pg, "!!document.querySelector('#training-list [data-training]')")
    laptop = pg.locator("#training-list [data-training]", has_text="laptop")
    colab = pg.locator("#training-list [data-training]", has_text="colab")
    check("T5: a manual trainer has no approval button", colab.locator("[data-action=approve]").count() == 0 and colab.locator("[data-training-approve]").count() == 0)
    details = " ".join(laptop.locator(s).inner_text() for s in ("[data-approve-details]", "[data-job-field=commit]", ".tr-limits"))
    check("T5: before the press the page shows the trainer, the full commit, the USD cap and the GPU-hours ceiling side by side, and the window",
          "laptop" in details and "a" * 40 in details and "$5" in details and "3 h" in details and "27 Dec 2026, 23:20 UTC" in details, details)
    shown = {k: laptop.locator(f"[data-job-field={k}]").inner_text() for k in ("repo", "entry", "args", "inputs", "out_dir")}
    check("T5: before the press the page shows the stored job as text: the repository, the entry, the arguments (long ones whole), the inputs and the out_dir",
          shown["repo"] == "https://example.test/microduck-nav" and shown["entry"] == "scripts/train_nav.py" and "--seed <seed>" in shown["args"] and "--task Nav" in shown["args"]
          and LONG_ARG in shown["args"].replace("\n", "") and shown["inputs"] == "none" and shown["out_dir"] == "logs/out/with/a/long/path", shown)
    more = {k: laptop.locator(f"[data-job-field={k}]").inner_text() for k in ("max_runtime", "smoke_runtime", "gates", "seed", "resume_from", "checkpoint_interval", "profile", "requirements")}
    check("T5: ... and the run's own limits and settings: max_runtime, smoke_runtime, gates, seed, resume_from, checkpoint_interval, profile and the requirements",
          more["max_runtime"] == "210m" and more["smoke_runtime"] == "none" and more["gates"] == "none" and more["seed"] == "7" and more["resume_from"] == "none"
          and more["checkpoint_interval"] == "50" and more["profile"] == "none" and '"gpu_hours_cap":3' in more["requirements"].replace(" ", "") and '"accelerator":"cuda"' in more["requirements"].replace(" ", ""), more)
    check("T5: ... every line of it whole, above the button and in no fold", pg.evaluate(WHOLE))
    ident = {k: laptop.locator(f"[data-job-field={k}]").inner_text() for k in ("kind", "attempt", "environment")}
    check("T5: ... and the job's kind and attempt, and its environment pin on its own line", ident == {"kind": "policy", "attempt": "2", "environment": "lock_sha256 " + "b" * 64}, ident)
    check("T5: ... as text and never as HTML: the markup in an argument is on the page as characters, makes no element and runs nothing",
          laptop.locator("[data-approve-job] img").count() == 0 and laptop.locator("[data-approve-job] b").count() == 0 and "<b>bold</b>" in shown["args"] and not pg.evaluate("() => !!window.__pwned"))
    pg.set_viewport_size({"width": 375, "height": 800})
    pg.wait_for_timeout(200)
    over = pg.evaluate("""() => { const el = document.querySelector('[data-approve-job]'); const d = document.documentElement;
      return {doc: d.scrollWidth - d.clientWidth, box: el.scrollWidth - el.clientWidth, right: el.getBoundingClientRect().right, vw: window.innerWidth}; }""")
    check("T5: at phone width (375) a long argument wraps: the page does not scroll sideways and the job's box ends inside the screen", over["doc"] <= 1 and over["box"] <= 1 and over["right"] <= over["vw"] + 1, over)
    pg.set_viewport_size({"width": 1280, "height": 900})
    check("T5: a request that has not been approved offers the submit go and no other", laptop.locator("[data-action=approve]").evaluate_all("els => els.map(e => e.dataset.approve)") == ["submit"])
    n_before = len(call("GET", "/training-requests")["requests"][0]["events"])
    events_of = lambda: len(next(q for q in call("GET", "/training-requests")["requests"] if q["trainer"] == "laptop")["events"])      # noqa: E731
    key_in = laptop.locator("[data-approve-key]")
    laptop.locator("[data-action=approve]").click()
    wait(pg, "!!document.querySelector('[data-approve-error]')")
    check("T5: pressed with no approval token in the card it says to enter one, in the card, and makes nothing (the Access token box stays shut)",
          "approval token" in laptop.locator("[data-approve-error]").inner_text() and pg.is_hidden("#tokenbox") and events_of() == n_before and laptop.locator("[data-approve-text]").count() == 0)
    attrs = pg.evaluate("""() => { const i = document.querySelector('[data-approve-key]'), l = document.querySelector('label[for="' + i.id + '"]');
      return {type: i.type, ac: i.autocomplete, form: !!i.closest('form'), label: l && l.textContent.trim(), submit: i.form.querySelector('[data-action=approve]').type}; }""")
    check("T5: the approval token is a password field in a real form, labelled 'Your approval token', for a password manager to fill",
          attrs == {"type": "password", "ac": "current-password", "form": True, "label": "Your approval token", "submit": "submit"}, attrs)
    pg.set_viewport_size({"width": 390, "height": 800})
    pg.wait_for_timeout(200)
    size = pg.evaluate("""() => { const d = document.documentElement; return {h: document.querySelector('[data-approve-key]').getBoundingClientRect().height, side: d.scrollWidth - d.clientWidth,
      btn: document.querySelector('[data-action=approve]').getBoundingClientRect().height}; }""")
    check("T5: at 390 px the field and the button are 44 px tall at least and nothing is sideways", size["h"] >= 44 and size["btn"] >= 44 and size["side"] <= 1, size)
    pg.set_viewport_size({"width": 1280, "height": 900})
    plain_token = mc.tokens.create("plain-page")[1]
    key_in.fill(plain_token)
    laptop.locator("[data-action=approve]").click()
    wait(pg, "!!document.querySelector('[data-approve-error]') && document.querySelector('[data-approve-error]').textContent.includes('only an approval token')")
    check("T5: a token that is not an approver one is refused in the card with the reason, the field is empty again, and nothing is made",
          "only an approval token" in laptop.locator("[data-approve-error]").inner_text() and key_in.input_value() == "" and events_of() == n_before)
    operator_token = mc.tokens.create_approver("operator")[1]
    key_in.fill(operator_token)
    laptop.locator("[data-action=approve]").click()
    wait(pg, "!!document.querySelector('[data-approve-text]')")
    shown = pg.input_value("[data-approve-text]")
    row = next(q for q in call("GET", "/training-requests")["requests"] if q["trainer"] == "laptop")
    check("T5: the press makes the approval, shown once in the page; the request is window_given and its new event names the nonce, not the token",
          shown.startswith("ap1.") and row["state"] == "window_given" and len(row["events"]) == n_before + 1 and shown.split(".")[1] not in json.dumps(row["events"])
          and shown not in json.dumps(row["events"]), (shown[:20], row["state"]))
    where = pg.evaluate("""(t) => ({s: window.__mc.S.token, local: JSON.stringify(Object.entries(localStorage)).includes(t), session: JSON.stringify(Object.entries(sessionStorage)).includes(t),
      url: location.href.includes(t), cookie: document.cookie.includes(t), stored: localStorage.getItem('mc-token'), es: window.__mc.S.es ? window.__mc.S.es.url.includes(t) : false})""", operator_token)
    check("T5: the approver token is in no S.token, no storage, no URL, no cookie and not in the event stream's address", where == {"s": None, "local": False, "session": False, "url": False, "cookie": False, "stored": None, "es": False}, where)
    check("T5: once held, the card says so, offers 'Forget it' and no field", laptop.locator("[data-approve-held]").count() == 1 and laptop.locator("[data-approve-key]").count() == 0
          and "Forget it" in laptop.locator("[data-approve-held]").inner_text())
    check("T5: the approval to copy stands before what it covers, and is said to work once", pg.evaluate("""() => { const t = document.querySelector('[data-approve-token]'), j = document.querySelector('[data-approve-job]');
      return t.getBoundingClientRect().bottom <= j.getBoundingClientRect().top && t.textContent.includes('works once'); }"""))
    pg.click("[data-action=approve-done]")
    check("T5: 'I have it' drops the approval from the page, and a reload does not bring it back", pg.locator("[data-approve-text]").count() == 0)
    pg.reload()
    wait(pg, "!!document.querySelector('#training-list [data-training]')")
    check("T5: after the reload the page offers the submit go again (a lost token is made again) and the cancel go, and no token", pg.locator("[data-approve-text]").count() == 0
          and pg.locator("#training-list [data-training]", has_text="laptop").locator("[data-action=approve]").evaluate_all("els => els.map(e => e.dataset.approve)") == ["submit", "cancel"])
    laptop = pg.locator("#training-list [data-training]", has_text="laptop")
    check("T5: after a reload the approver token is gone from the page: the field is back", laptop.locator("[data-approve-key]").count() == 1 and laptop.locator("[data-approve-held]").count() == 0)
    laptop.locator("[data-approve-key]").fill(operator_token)
    pg.evaluate("renderTraining()")
    check("T5: a repaint while the field is being filled does not empty it", laptop.locator("[data-approve-key]").input_value() == operator_token)
    check("T5: Enter in the field can give only the go to start: a stop is a button of its own, never the form's submit",
          laptop.locator("[data-action=approve]").evaluate_all("els => els.map(e => [e.dataset.approve, e.type])") == [["submit", "submit"], ["cancel", "button"]])
    laptop.locator("[data-action=approve][data-approve=cancel]").click()
    wait(pg, "!!document.querySelector('[data-approve-text]')")
    pg.click("[data-action=approve-done]")
    laptop.locator("[data-action=forget-key]").click()
    check("T5: 'Forget it' drops it: the field is back and the next press needs it again", laptop.locator("[data-approve-key]").count() == 1 and laptop.locator("[data-approve-held]").count() == 0)
    laptop.locator("[data-approve-key]").fill(operator_token)
    laptop.locator("[data-action=approve][data-approve=submit]").click()
    wait(pg, "!!document.querySelector('[data-approve-text]')")
    pg.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide', {persisted: true}))")
    pg.click("[data-action=approve-done]")
    check("T5: leaving the page (pagehide) forgets it too", laptop.locator("[data-approve-key]").count() == 1)
    # a token revoked behind the page's back: the held one is refused and cleared
    revoked = mc.tokens.create_approver("revoked-one")
    laptop.locator("[data-approve-key]").fill(revoked[1])
    laptop.locator("[data-action=approve][data-approve=submit]").click()
    wait(pg, "!!document.querySelector('[data-approve-text]')")
    pg.click("[data-action=approve-done]")
    mc.tokens.revoke(revoked[0])
    laptop.locator("[data-action=approve][data-approve=submit]").click()
    wait(pg, "!!document.querySelector('[data-approve-error]')")
    check("T5: a held token the server now refuses (401) is cleared, and the card says why", laptop.locator("[data-approve-key]").count() == 1 and "does not know that token" in laptop.locator("[data-approve-error]").inner_text())
    # the ordinary token box
    pg.evaluate("document.getElementById('tokenbox').hidden = false")
    pg.fill("#token", operator_token)
    pg.click("#token-set")
    wait(pg, "!document.getElementById('toast').hidden && document.getElementById('toast').classList.contains('err')")
    check("T5: the Access token box refuses an approver token with a plain sentence, stores nothing and holds no S.token",
          "approval token" in pg.inner_text("#toast") and pg.evaluate("localStorage.getItem('mc-token')") is None and pg.evaluate("window.__mc.S.token") is None and pg.input_value("#token") == "")
    pg.fill("#token", plain_token)
    pg.click("#token-set")
    wait(pg, "window.__mc.S.token !== null")
    check("T5: ... and an ordinary token is kept as before", pg.evaluate("localStorage.getItem('mc-token')") == plain_token and pg.is_hidden("#tokenbox"))
    pg.evaluate("document.getElementById('tokenbox').hidden = false")
    pg.fill("#token", "mc_unknown_token_value")
    pg.click("#token-set")
    wait(pg, "document.getElementById('toast').textContent.includes('not known')")
    check("T5: ... a token the server does not know is not kept either, and the one kept before stays", pg.evaluate("localStorage.getItem('mc-token')") == plain_token)
    pg.route("**/api/v1/tokens/self", lambda route: route.abort())
    pg.fill("#token", plain_token + "x")
    pg.click("#token-set")
    wait(pg, "document.getElementById('toast').textContent.includes('Could not ask')")
    check("T5: ... and when the check cannot be answered (the network) nothing is stored", pg.evaluate("localStorage.getItem('mc-token')") == plain_token)
    pg.unroute("**/api/v1/tokens/self")
    pg.evaluate("t => localStorage.setItem('mc-token', t)", operator_token)
    pg.reload()
    wait(pg, "window.__mc && window.__mc.ready")
    check("T5: an approver token already stored is removed on load, from storage and from S.token, and the page says so",
          pg.evaluate("localStorage.getItem('mc-token')") is None and pg.evaluate("window.__mc.S.token") is None, pg.evaluate("localStorage.getItem('mc-token')"))
    # the deep link
    rid = next(q for q in call("GET", "/training-requests")["requests"] if q["trainer"] == "laptop")["id"]
    close(pg)
    pg = newpage()
    go(pg, f"#training/{rid}")
    wait(pg, "document.activeElement && document.activeElement.dataset && !!document.activeElement.dataset.training")
    link = pg.evaluate("""() => { const r = document.activeElement.getBoundingClientRect(); return {open: document.getElementById('training-head').getAttribute('aria-expanded'), id: document.activeElement.dataset.training,
      robot: document.getElementById('robot-page').hidden, folds: localStorage.getItem('rl.mc.folds'), top: r.top, vh: window.innerHeight}; }""")
    check("T5: #training/<id> opens the home page with the Training panel unfolded and that request's card in focus",
          link["open"] == "true" and link["id"] == str(rid) and link["robot"] and link["folds"] in (None, "{}") and -2 < link["top"] < link["vh"], link)
    pg.evaluate("location.hash = '#training/99999'")
    wait(pg, "!!document.querySelector('[data-training-unknown]')")
    check("T5: an id the ledger does not hold is said in the panel, and the other requests are still listed", "99999" in pg.inner_text("[data-training-unknown]") and pg.locator("#training-list [data-training]").count() >= 2)
    pg.evaluate("location.hash = '#robot/fake-1'")
    wait(pg, "!document.getElementById('robot-page').hidden")
    check("T5: the #robot/... route is as before", pg.evaluate("location.hash") == "#robot/fake-1" and pg.is_visible("#robot-page"))
    # project text is text
    MARK = "<img src=x onerror=window.__pwned=1><b>bold</b>"
    made = call("POST", "/training-requests", {"job": {**TRAIN_JOB, "attempt": 5, "recipe": {**TRAIN_JOB["recipe"], "args": {"template": {}, "extra": [MARK]}}}, "note": MARK})
    close(pg)
    pg = newpage()
    go(pg, "#training")
    wait(pg, f"!!document.querySelector('[data-training=\"{made['request']['id']}\"]')")
    card = pg.locator(f"[data-training='{made['request']['id']}']")
    check("T5: a note holding markup is shown as text: the characters are there, no element was made, nothing ran", MARK in card.locator(".tr-note").inner_text() and card.locator("img, b.x").count() == 0
          and card.locator(".tr-note img, .tr-note b").count() == 0 and not pg.evaluate("() => !!window.__pwned"))
    close(pg)
    os.environ[installation.ENV] = was

    tobs.shutdown()
    tobs.server_close()

    browser.close()

check("no script error and no console error in the whole session", not errors, errors[:5])
finish("test_page_mc_gaps")
