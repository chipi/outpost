"""The answer to a search for several things, on Mission Control's page (RFC-0061 S4), in headless Chromium: how many it found, each with its picture and room, what it did not find and where it looked,
what it took, the floor plan with the route beside it, and "Look again", which writes the request and starts nothing. And the robots' tiles: each robot's own words and what it senses.
The real server; the ended request, its run and a stand-in Observatory are written here: nothing drives.

Runs in the viewer's environment (see test_page.py): make test-mission-control-pages"""

import atexit
import json
import os
import shutil
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import FAKE_FILE, check, finish, pointer, robot_file
from pageboot import boot, open_robot

from mission_control import runplan
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from observatory.shots import launch

SHOTS = Path(os.environ.get("MISSION_CONTROL_SHOTS", tempfile.mkdtemp(prefix="mc-shots-")))
SHOTS.mkdir(parents=True, exist_ok=True)
STATE = tempfile.mkdtemp(prefix="mc-answer-")
atexit.register(shutil.rmtree, STATE, True)
INSTALLATION = Path(STATE) / "installation.json"        # the EV3 as a registered robot: its words are its registration's
INSTALLATION.write_text(json.dumps({"installation": 1, "data": STATE, "index": STATE + "/index", "state": STATE + "/state",
                                    "robots": {"ev3-base": {"registration": str(Path(__file__).resolve().parents[3] / "robots/ev3-base/registration.json")}}}))
os.environ["OUTPOST_INSTALLATION"] = str(INSTALLATION)
KEY = "fake/flat/mc1-1"
SCENE = {"id": "flat", "name": "A flat", "kind": "apartment", "frame": "world", "bounds": [0, 6, 0, 4], "rooms": [{"name": "Kitchen", "x0": 0, "x1": 3, "y0": 0, "y1": 4}, {"name": "Bathroom", "x0": 3, "x1": 6, "y0": 0, "y1": 4}],
         "boxes": [], "hazards": [], "starts": {}, "objects": []}
FOUND = [{"id": "obj-1", "kind": "yellow_cube", "x": 1.0, "y": 1.0}, {"id": "obj-2", "kind": "blue_cube", "x": 4.5, "y": 2.0}]
CARD = {"route": {"basis": "truth", "points": [[0.5, 0.5], [2.0, 2.0], [4.0, 2.0]]}, "found": [{"id": o["id"], "kind": o["kind"], "at": [o["x"], o["y"]], "t": 1} for o in FOUND]}



class Stand(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = {f"/api/v1/runs/{KEY}/card": CARD, "/api/v1/scenes/flat": SCENE}.get(self.path)
        raw = json.dumps(body or {"error": "no"}).encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


stand = ThreadingHTTPServer(("127.0.0.1", 0), Stand)
stand.daemon_threads = True
threading.Thread(target=stand.serve_forever, daemon=True).start()
runplan._observatory = lambda mc, rid: f"http://127.0.0.1:{stand.server_address[1]}"
mc = MissionControl([RobotConfig(robot_file("fake-1")), RobotConfig({k: v for k, v in pointer("ev3-base", "ev3-1", "x", gate="127.0.0.1:9").items() if k != "label"})], state_dir=STATE)
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()
mc.sites.create("Home", "apartment")
mc.assign_site("fake-1", "home")
now = time.time()
WHY = "looked from 13 places and saw 94% of the floor; 1 places could not be reached"
rid = mc.store.execute("INSERT INTO goal_runs (goal, robot, site_id, target, state, reason, progress, guardrails, conditions, run_key, created_at, started_at, ended_at) VALUES (?, 'fake-1', 'home', 'sim', 'not_found', ?, ?, '{}', '{}', ?, ?, ?, ?)",
                       (json.dumps({"kind": "find", "params": {}, "expect": {}}), WHY, json.dumps({"looks": [1, 2, 3]}), KEY, now - 600, now - 600, now))


def task(found, missing, text="find all the coloured boxes"):
    step = {"tool": "find", "inputs": {}, "say": "look for the boxes", "why": "", "state": "not_found" if missing else "done", "run": rid,
            "result": {"state": "not_found" if missing else "succeeded", "reason": WHY, "found": found, "missing": missing}}
    doc = {"text": text, "state": "not_found" if missing else "done", "steps": [step], "questions": [], "answer": "THE LONG ANSWER with (1.0, 1.0) in it.", "created_at": now - 600, "started_at": now - 600, "ended_at": now,
           "thinking": False, "budget": {"usd": 0.5}, "spent": {"calls": 3, "usd": 0.31, "unpriced": 0, "unknown": False}}
    mc.store.execute("INSERT INTO tasks (robot, text, state, doc, run, created_at, ended_at) VALUES ('fake-1', ?, ?, ?, ?, ?, ?)", (text, doc["state"], json.dumps(doc), json.dumps({"site": "home"}), now - 600, now))


task([{**FOUND[0], "area": "Kitchen"}, {**FOUND[1], "area": "Bathroom"}], ["green_cube"])
errors = []
with sync_playwright() as p:
    browser = launch(p)
    for view, size in (("desktop", {"width": 1360, "height": 900}), ("phone", {"width": 390, "height": 844})):
        page = browser.new_context(viewport=size, color_scheme="dark").new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        boot(page, BASE + "/", "window.__mc && window.__mc.ready")
        page.wait_for_selector("[data-item=ev3-1] .rl-kinds")
        tile = page.locator("[data-item=ev3-1]").inner_text()
        check(f"{view}: a robot's tile has its short name, its model, what it does and what it senses", all(w in tile for w in ("EV3 REAL\n", "EV3 base \u00b7 The real robot", "stops before walls", "Distance")), tile)
        check(f"{view}: a robot with no words of its own keeps its name", FAKE_FILE["label"] in page.locator("[data-item=fake-1]").inner_text() or "fake-1" in page.locator("[data-item=fake-1]").inner_text(), page.locator("[data-item=fake-1]").inner_text())
        open_robot(page, "fake-1")
        page.wait_for_selector("#mc-plan svg")
        page.wait_for_selector("[data-action=task-watch], [data-action=task-again]")
        check(f"{view}: the answer is how many it found", page.locator("#task-answer").inner_text() == "I found 2 boxes.", page.locator("#task-answer").inner_text())
        cards = page.locator(".tk-finds li")
        check(f"{view}: a card for each, with its room", [c.replace("\n\n", "\n") for c in cards.all_inner_texts()] == ["Yellow box\nKitchen", "Blue box\nBathroom"], cards.all_inner_texts())
        check(f"{view}: with no picture kept, a card shows the thing's mark", cards.locator(".tk-face .floor-mark, .tk-face svg").count() == 2, cards.first.inner_html())
        gone = page.locator(".tk-missing").inner_text()
        check(f"{view}: what it did not find, and where it looked", all(w in gone for w in ("No green box", "13 places", "94% of the floor", "One place I could not reach")), gone)
        check(f"{view}: what it took", page.locator("#task-meta").inner_text() == "10 min \u00b7 3 pictures \u00b7 $0.31", page.locator("#task-meta").inner_text())
        check(f"{view}: the long answer and the steps are one press away", not page.locator(".tk-how .tk-steps").is_visible() and "THE LONG ANSWER" in page.locator(".tk-how").text_content())
        check(f"{view}: the floor plan has the route and both finds", page.locator("#mc-plan svg polyline, #mc-plan svg path").count() >= 1 and page.locator("#mc-plan [data-thing], #mc-plan .floor-thing").count() == 2, page.locator("#mc-plan").inner_html()[:600])
        check(f"{view}: nothing is wider than the page", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        page.screenshot(path=str(SHOTS / f"answer-{view}.png"))
        n = len(json.loads(urllib.request.urlopen(BASE + "/api/v1/tasks").read())["tasks"])
        page.click("[data-action=task-again]")
        check(f"{view}: Look again writes the request and starts nothing", page.locator("#say").input_value() == "Find the green cube." and len(json.loads(urllib.request.urlopen(BASE + "/api/v1/tasks").read())["tasks"]) == n, page.locator("#say").input_value())
        page.click("#task [data-action=task-drop]")
        page.wait_for_function("document.getElementById('mc-plan').hidden")
        check(f"{view}: asked for something else, the view is the robot's again", page.evaluate("['mapcard', 'mc-3d', 'mc-photo'].some((i) => !document.getElementById(i).hidden)"))
    task([FOUND[0]], [])
    page = browser.new_context(viewport={"width": 1360, "height": 900}, color_scheme="light").new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    boot(page, BASE + "/", "window.__mc && window.__mc.ready")
    open_robot(page, "fake-1")
    page.wait_for_selector(".tk-finds li")
    check("one thing found: named, with no list of what is missing and nothing to look for again", page.locator("#task-answer").inner_text() == "I found the yellow box." and page.locator(".tk-missing, [data-action=task-again]").count() == 0, page.locator("#task").inner_text())
    check("a find in no room says where it is", "At 1.0, 1.0" in page.locator(".tk-finds").inner_text(), page.locator(".tk-finds").inner_text())
    browser.close()
check("no page errors", not errors, errors)
srv.shutdown()
stand.shutdown()
finish("test_answer_page")
