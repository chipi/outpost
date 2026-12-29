"""Mission Control's two screens (RFC-0063 section 12) in headless Chromium: the robots as pictures; one robot not started, a world chosen by its picture, started, asked, driving, done; the
panels that take the conversation's place; what another robot waits for. The real Mission Control and the real Workshop, with fake robots and a stand-in for the host service and for the
Observatory's forwarding. No simulator, no model. It is here and not in an app because no app may import the other.
Run in the Observatory's environment: python scripts/test_mission_page.py [--shots DIR]"""

import argparse
import atexit
import copy
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "apps" / "mission-control" / "tests"))
from common import FAKE_FILE, check, finish, robot_file  # noqa: E402

args = argparse.ArgumentParser()
args.add_argument("--shots", type=Path)
SHOTS = args.parse_args().shots
tmp = Path(tempfile.mkdtemp(prefix="mission-page-"))
atexit.register(shutil.rmtree, tmp, True)


def ask(method, url, body=None):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


from outpost_workshop import api, madeworlds  # noqa: E402
from outpost_workshop.server import WorkshopServer  # noqa: E402

(tmp / "units.json").write_text("{}")
(tmp / "sensors").mkdir()
workshop = WorkshopServer(0, api.Workshop(tmp / "sensors", tmp / "units.json", state=tmp / "workshop"))
threading.Thread(target=workshop.serve_forever, args=(0.01,), daemon=True).start()
W = f"http://127.0.0.1:{workshop.port}/api/v1"
for name in ("stadium", "maze", "park", "warehouse", "office", "childs-room", "family-flat"):
    st, b = ask("POST", W + "/worlds", {"example": name, "said": name})
    assert st == 201, b
FLAT = b["versions"][0]["scene"]
# The warehouse's check is held until the page has shown it as being checked: a slow machine takes longer over it than the list waits (GitHub, 2026-12-29).
CHECKED, quick = threading.Event(), madeworlds.check.check
madeworlds.check.check = lambda d, robot: quick(d, robot) if d["name"].lower() != "warehouse" or CHECKED.wait(120) else None
madeworlds.ANSWER_S = 0.5
APARTMENT = json.loads((REPO / "scenes" / "apartment" / "scene.json").read_text())

ROBOTS = {"nxt-shooterbot": ("NXT Shooterbot", "mujoco"), "ev3-base": ("EV3", "mujoco"), "duck": ("Microduck", "pollen")}
ROWS = {(r, e): {"robot": r, "environment": e, "up": False} for r, (_, sim) in ROBOTS.items() for e in (sim, "real")}
STATUS = {r: {"state": "down"} for r in ROBOTS}
CALLS = []


class Host(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path.startswith("/workshop/api/v1/"):
            self._send(*ask("GET", W + self.path[len("/workshop/api/v1"):]))
        elif self.path == "/api/v1/scenes":
            self._send(200, {"scenes": [{"id": "apartment", "name": "The simulated apartment", "kind": "apartment"}]})
        elif self.path == "/api/v1/scenes/apartment":
            self._send(200, {**APARTMENT, "id": "apartment"})
        elif self.path == "/environments":
            self._send(200, {"environments": [{**row, "host": URL} for row in ROWS.values()]})
        elif self.path == "/status":
            self._send(200, {"robots": STATUS, "lock": {"held": False}})
        else:
            self._send(404, {"ok": False, "error": {"code": "not_found", "message": self.path}})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        CALLS.append((self.path, body))
        r = body["robot"]
        if self.path == "/down":
            for (robot, _), row in ROWS.items():
                if robot == r:
                    row.update(up=False)
                    row.pop("world", None)
            STATUS[r] = {"state": "down"}
        else:
            STATUS[r] = {"state": "starting", "environment": body["environment"], "progress": {"phase": "building the world", "try": 1, "of": 3}}
        self._send(202, {"ok": True, "state": STATUS[r]["state"]})


host = ThreadingHTTPServer(("127.0.0.1", 0), Host)
threading.Thread(target=host.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{host.server_address[1]}"


def up(robot, world, start):
    env = ROBOTS[robot][1]
    ROWS[(robot, env)].update(up=True, world=world, start=start)
    STATUS[robot] = {"state": "up", "environment": env}


path = tmp / "installation.json"
path.write_text(json.dumps({"installation": 1, "state": str(tmp / "state"), "observatory": URL, "environments": [{"robot": r, "environment": e, "host": URL} for r, e in ROWS],
                            "robots": {r: {"registration": str(REPO / "robots" / r / "registration.json")} for r in ROBOTS}}))
os.environ["OUTPOST_INSTALLATION"] = str(path)

from mission_control.api import serve  # noqa: E402
from mission_control.core import MissionControl  # noqa: E402
from mission_control.environments import Environments  # noqa: E402
from mission_control.robots import RobotConfig, read_profile  # noqa: E402
from observatory.shots import launch  # noqa: E402
from runfile import installation  # noqa: E402

fs = copy.deepcopy(FAKE_FILE["factsheet"])
fs["physicalParameters"] = {"maximumSpeed": 1.0, "maximumAngularSpeed": 6.0}
envs = Environments(installation.load(path), token=None, ttl=0.0)
configs = [RobotConfig(robot_file(r, label=label, factsheet=fs, rates={"state_hz": 5.0, "map_hz": 2.0, "max_state_hz": 10.0})) for r, (label, _) in ROBOTS.items()]
for c in configs:
    c.robot, c.variant, c.profile = c.id, "sim", read_profile(c.id, "sim")       # a fake robot with the registered one's picture and size
mc = MissionControl(configs, state_dir=tmp / "state", environments=envs)
server = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{server.server_address[1]}"
threading.Thread(target=server.serve_forever, daemon=True).start()
mc.start()
errors = []

with sync_playwright() as p:
    browser = launch(p)
    page = browser.new_context(viewport={"width": 1440, "height": 900}, color_scheme="dark").new_page()
    page.set_default_timeout(20000)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    def wait(js, what=None, timeout=20):
        for until in [time.time() + timeout]:
            while time.time() < until:
                if page.evaluate(js):
                    return True
                page.wait_for_timeout(80)
        check(f"waited for {what or js}", False, page.evaluate("document.body.innerText")[:600])
        return False

    def shot(name):
        if not SHOTS:
            return
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.wait_for_timeout(500)
        page.screenshot(path=str(SHOTS / f"{name}.png"))
        for w, scheme, tag in ((390, "dark", "phone"), (1440, "light", "light")):
            page.set_viewport_size({"width": w, "height": 844 if w == 390 else 900})
            page.emulate_media(color_scheme=scheme)
            page.wait_for_timeout(400)
            page.screenshot(path=str(SHOTS / f"{name}-{tag}.png"))
        page.set_viewport_size({"width": 1440, "height": 900})
        page.emulate_media(color_scheme="dark")
        page.wait_for_timeout(300)

    narrow = "document.documentElement.scrollWidth <= innerWidth"
    page.goto(BASE + "/")
    wait("window.__mc && window.__mc.ready && document.querySelectorAll('#fleet-list [data-item]').length === 3", "the three robots")
    check("the first page is the robots, each a picture that opens it", page.locator("#fleet-list a[href='#mission/ev3-base']").count() == 1 and page.is_hidden("#mission"))
    check("a robot that is not started says so", page.inner_text("[data-item=ev3-base] .rl-state").endswith("Not started"), page.inner_text("[data-item=ev3-base]"))
    check("STOP ALL is there and no one robot's STOP", page.is_visible("#stop-all") and page.is_hidden("#stop-robot"))
    shot("fleet")

    page.click("[data-item=ev3-base]")
    wait("!document.getElementById('mission').hidden && window.__mc.S.robot === 'ev3-base' && document.getElementById('mc-choose')", "the robot's page, with the choice of where to run")
    check("not started: the box to write in is closed and says what to do first", page.is_disabled("#say") and page.get_attribute("#say", "placeholder") == "Start the robot first")
    check("its own STOP is there", page.is_visible("#stop-robot") and "EV3" in page.inner_text("#stop-robot"),
          page.evaluate("[document.getElementById('stop-robot').hidden, document.getElementById('stop-robot').textContent, location.hash, window.__mc.S.robot, document.querySelector('h1.sr').textContent]"))
    shot("not-started")
    page.click("#mc-choose")
    wait("document.querySelectorAll('[data-world-pick]').length === 8 && [...document.querySelectorAll('.mc-worlds img')].every((i) => i.src)", "eight worlds with their pictures", 90)
    check("the worlds people made and the lab's own, each with its picture", page.locator("[data-world-pick=apartment]").count() == 1)
    slow = page.locator("[data-world-pick]", has_text="arehouse")
    wait("[...document.querySelectorAll('[data-world-pick]')].some((b) => b.textContent.includes('arehouse') && b.textContent.includes('Being checked'))", "the warehouse is still being checked", 90)
    check("a world still being checked for this robot is shown, says so, and cannot be chosen yet", slow.is_disabled() and "Being checked" in slow.inner_text(), slow.inner_text())
    CHECKED.set()
    wait("![...document.querySelectorAll('[data-world-pick]')].some((b) => b.textContent.includes('Being checked'))", "the page shows what the check found, with nothing pressed", 90)
    big = page.locator("[data-world-pick]", has_text="tadium")
    check("a world that is not for this robot cannot be chosen, and says why", big.is_disabled() and len(big.inner_text()) > 12, big.inner_text())
    check("STOP stays over the sheet", page.evaluate("(() => { const b = document.getElementById('stop-all').getBoundingClientRect(); return document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2).id; })()") == "stop-all")
    page.fill("#where-q", "flat")
    check("search leaves what matches", page.locator("[data-world-pick]").count() == 1 and page.evaluate("document.activeElement.id") == "where-q")
    page.fill("#where-q", "")
    page.click(f"[data-world-pick={FLAT}]")
    shot("where")
    page.click("#where-go")
    wait("/Building the world/.test(document.getElementById('mc-live').textContent)", "what the host service is doing")
    check("the world itself was sent", CALLS and CALLS[-1][0] == "/up" and CALLS[-1][1]["scene"]["id"] == FLAT, CALLS[-1:])
    check("... and the page says how far it is", "try 1 of 3" in page.inner_text("#mc-live"), page.inner_text("#mc-live"))
    shot("starting")
    STATUS["ev3-base"] = {"state": "failed", "environment": "mujoco", "reason": "the simulator did not answer in 60 s"}
    wait("document.getElementById('mc-again')", "a start that failed")
    check("a start that failed says why and can be tried again", "did not answer in 60 s" in page.inner_text("#mc-live"), page.inner_text("#mc-live"))
    n = len(CALLS)
    page.click("#mc-again")
    wait("/Building the world/.test(document.getElementById('mc-live').textContent)", "the second try")
    check("Try again asks for the same world", len(CALLS) == n + 1 and CALLS[-1][1].get("scene", {}).get("id") == FLAT, CALLS[-1:])
    flat = ask("GET", f"{W}/worlds/scenes/{FLAT}")[1]["scene"]
    page.evaluate("window.__maps = 0; new MutationObserver(() => { if (!document.getElementById('mapcard').hidden) window.__maps++; }).observe(document.getElementById('mapcard'), { attributes: true })")
    up("ev3-base", FLAT, flat["starts"]["default"])
    wait("/Ready/.test(document.getElementById('mc-state').textContent) && !document.getElementById('say').disabled", "ready")
    wait("document.querySelector('#mc-3d canvas') && !document.getElementById('mc-3d').hidden && document.getElementById('mapcard').hidden && document.getElementById('mc-tools').textContent", "the world in 3D, with no reload")
    check("... and no empty map was shown before it", page.evaluate("window.__maps") == 0, page.evaluate("window.__maps"))
    check("the page the robot was started from shows its world by itself", "not up" not in page.evaluate("document.getElementById('mapnote').textContent"), page.evaluate("document.getElementById('mapnote').textContent"))
    page.reload()
    wait("window.__mc && window.__mc.ready && document.querySelector('#mc-3d canvas') && document.getElementById('mc-tools').textContent", "the world in 3D")
    check("ready: it says what it can do and find", "I can find a thing" in page.inner_text("#mc-hello") and "plant" in page.inner_text("#mc-hello"), page.inner_text("#mc-hello"))
    check("the world is named over the view", "flat" in page.inner_text("#world-pill").lower(), page.inner_text("#world-pill"))
    page.wait_for_timeout(1200)
    shot("ready")
    # the two routes behind this page, asked as another program would
    st, b = ask("GET", f"{BASE}/api/v1/robots/ev3-base/tools")
    check("its tools, by the API: what it can do, the things it can find, the rooms it knows, no model", st == 200 and "find" in " ".join(b["tools"]) and "plant" in b["kinds"] and len(b["areas"]) > 2 and b["model"] is None, b)
    st, b = ask("GET", f"{BASE}/api/v1/robots/ev3-base/worlds/{FLAT}/scene")
    check("a listed world's file, by the API, is the one the Workshop made", st == 200 and b["scene"]["boxes"] == flat["boxes"] and b["scene"]["bounds"] == flat["bounds"], str(b)[:200])
    for what, path in (("a world that is not listed", "ev3-base/worlds/nowhere/scene"), ("a path for a world", "ev3-base/worlds/..%2F..%2Fsecret/scene"), ("a robot that is not there", "nobody/tools"), ("a robot that is not there, for a world", f"nobody/worlds/{FLAT}/scene")):
        got = ask("GET", f"{BASE}/api/v1/robots/{path}")
        check(f"{what}: 404", got[0] == 404 and got[1]["ok"] is False, got)

    st, far = ask("POST", BASE + "/api/v1/tasks", {"robot": "ev3-base", "text": "go to 40, 40", "map_mode": "scene"})
    check("a point outside the world is answered with how far the world goes, and nothing is started", st in (200, 201) and far["task"]["state"] == "impossible" and "40, 40 is outside" in far["task"]["answer"] and flat["name"] in far["task"]["answer"], far)
    page.fill("#say", "go to 1, 1 and find the plant")
    wait("/find the plant/.test(document.getElementById('say-read').textContent)", "the sentence read back")
    page.press("#say", "Enter")
    wait("document.getElementById('task').dataset.state === 'proposed'", "the plan")
    check("the plan stands under what was asked, and nothing moves yet", page.inner_text("#task-said") == "go to 1, 1 and find the plant" and page.locator("#task .tk-steps li").count() == 2)
    shot("plan")
    page.click("#task [data-action=task-start]")
    wait("/Driving/.test(document.getElementById('mc-state').textContent)", "driving")
    shot("driving")
    page.click("[data-mview=map]")
    check("the map is one press away", page.is_visible("#map") and page.is_hidden("#mc-3d"))
    shot("map")
    wait("document.getElementById('task').dataset.state === 'done'", "the answer", 60)
    page.click("[data-mview=above]")
    check("the answer names the room, not the flat it is in", "in the Kitchen" in page.inner_text("#task"), page.inner_text("#task"))
    check("the box is empty for the next request", page.input_value("#say") == "")
    shot("done")

    page.click("#mc-dots")
    wait("!document.getElementById('mc-side').hidden && document.querySelector('.env-down')", "more about the robot")
    shot("details")
    page.click("#mc-links a[href$='/drive']")
    wait("!document.getElementById('goal-panel').hidden && document.getElementById('map').clientWidth > 0", "driving by hand")
    b = page.locator("#map").bounding_box()
    page.mouse.click(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)
    check("a tap on the map sets the point, beside the panel", page.input_value("#g-x") != "" and page.is_visible("#g-run"), page.input_value("#g-x"))
    shot("drive")
    for panel, sel in (("places", "#area-draw"), ("drives", "#run-list"), ("models", "#winners-list"), ("events", "#event-log"), ("earlier", "#earlier-list details")):
        page.evaluate(f"location.hash = '#mission/ev3-base/{panel}'")
        wait(f"(() => {{ const e = document.querySelector('{sel}'); return e && e.offsetParent !== null; }})()", panel)
        check(f"panel {panel}: nothing is wider than the page", page.evaluate(narrow))
        shot("panel-" + panel)
    for shared, sel in (("training", "#training-list"), ("models", "#winners-list"), ("events", "#event-log")):
        page.evaluate(f"location.hash = '#{shared}'")
        wait(f"document.querySelector('{sel}').offsetParent !== null && document.getElementById('mc-show').hidden", shared)

    # a robot that waits for a person is said on every other robot's page
    mc.planner = None
    up("duck", "apartment", [0.0, 0.0, 0.0])
    mc._real = lambda rt, target: rt.cfg.id == "duck"
    mc._rehearsal = lambda *a: None
    st, t = ask("POST", BASE + "/api/v1/tasks", {"robot": "duck", "text": "go to 1, 1 and go to 0, 0"})
    st, t = ask("POST", f"{BASE}/api/v1/tasks/{t['task']['id']}/start", {"step": t["task"]["steps"][0]["id"]})
    page.evaluate("location.hash = '#mission/ev3-base'")
    wait("/Microduck waits for your yes/.test(document.getElementById('elsewhere').textContent)", "the other robot's question", 60)
    page.click("#elsewhere a")
    wait("document.getElementById('task').dataset.state === 'waiting'", "its question")
    check("one press goes to it", "Waits for your yes" in page.inner_text("#mc-state") and page.locator("#elsewhere a").count() == 0)
    page.evaluate("location.hash = ''")
    wait("document.querySelectorAll('#fleet-list .mc-inset[src]').length === 2", "the robots in their worlds")
    check("the robots' page says it too", page.inner_text("[data-item=duck] .rl-state").endswith("Waits for your yes"), page.inner_text("[data-item=duck]"))
    shot("fleet-up")
    page.set_viewport_size({"width": 390, "height": 844})
    for at in ("", "#mission/ev3-base", "#mission/ev3-base/details", "#mission/duck", "#mission/nxt-shooterbot"):
        page.evaluate(f"location.hash = '{at}'")
        page.wait_for_timeout(500)
        check(f"phone {at or 'home'}: nothing is wider than the page", page.evaluate(narrow))
    browser.close()
check("no error in the page", not errors, errors)
finish("test_mission_page")
sys.stdout.flush()
os._exit(0)
