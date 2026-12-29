"""What should the robot do, on Mission Control's page (RFC-0061 S4), in headless Chromium: the sentence read back while it is typed, the plan before anything moves, the steps ticked off,
the answer in words, a question of the planner's, a real robot's yes before every step, STOP, and on the map the floor the camera saw and what it found. At phone and desktop width. The real
server, two fake robots (one stands in for a real one), the language model written here: no call leaves this process.

Runs in the viewer's environment (see test_page.py): make test-mission-control-pages"""

import atexit
import copy
import json
import os
import shutil
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import FAKE_FILE, check, finish, robot_file
from pageboot import boot, open_robot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig

SHOTS = Path(os.environ.get("MISSION_CONTROL_SHOTS", tempfile.mkdtemp(prefix="mc-shots-")))
SHOTS.mkdir(parents=True, exist_ok=True)
STATE = tempfile.mkdtemp(prefix="mc-page-task-")
atexit.register(shutil.rmtree, STATE, True)
fs = copy.deepcopy(FAKE_FILE["factsheet"])
fs["physicalParameters"] = {"maximumSpeed": 1.0, "maximumAngularSpeed": 6.0}
mc = MissionControl([RobotConfig(robot_file(r, factsheet=fs, rates={"state_hz": 5.0, "map_hz": 2.0, "max_state_hz": 10.0})) for r in ("fake-1", "fake-2")], state_dir=STATE)
mc._real = lambda rt, target: rt.cfg.id == "fake-2"         # stands in for a robot that runs real
mc._rehearsal = lambda *a: None                             # as if each step had passed in the simulator
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()
mc.sites.create("Home", "apartment")
for r in ("fake-1", "fake-2"):
    mc.assign_site(r, "home")
ODD = "I have lost my plant, help"


class Model:
    """Asks which plant, then finds it, then says so."""

    model = "a-test-model"

    def __init__(self):
        self.go = threading.Event()        # the plan is worked out when the test says so

    def chat(self, system, user):
        if not user["questions"]:
            nxt = {"ask": "Which plant do you mean?", "options": ["The tall one", "Any plant"]}
        elif not user["steps"]:
            self.go.wait(20)
            nxt = {"tool": "find", "inputs": {"what": "plant"}, "say": "look for the plant"}
        else:
            nxt = {"report": "done", "answer": "There it is: I am in front of the plant."}
        return json.dumps({"why": "a test", "next": nxt, "plan": []}), {"model": self.model}


def get(path):
    with urllib.request.urlopen(BASE + "/api/v1" + path, timeout=10) as r:
        return json.loads(r.read())


def wait(page, js, timeout=60000):
    try:
        page.wait_for_function(js, timeout=timeout)
    except Exception:       # whose fault it is: what the server has, beside what the page shows
        print("STUCK the server:", [{k: t[k] for k in ("id", "robot", "state", "thinking", "steps")} for t in get("/tasks?limit=2")["tasks"]])
        print("STUCK the runs:", [{k: r.get(k) for k in ("id", "robot", "state", "reason")} for r in get("/goal-runs?limit=3")["runs"][:3]])
        print("STUCK the page:", page.evaluate("JSON.stringify([window.__mc.S.robot, window.__mc.S.conn, window.__mc.task.task])"))
        raise


STATE_IS = "document.getElementById('task').dataset.state === '{}' && !!window.__mc.task.task"
# the map's colour at a point of the world
TINTED = """([x, y]) => { const c = document.getElementById('map'), [sx, sy] = window.__mc.toScreen(x, y), k = c.width / c.clientWidth;
  return [...c.getContext('2d').getImageData(Math.round(sx * k), Math.round(sy * k), 1, 1).data]; }"""

errors = []
with sync_playwright() as p:
    browser = launch(p)
    for view, size in (("desktop", {"width": 1360, "height": 900}), ("phone", {"width": 390, "height": 844})):
        page = browser.new_context(viewport=size, color_scheme="dark").new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        boot(page, BASE + "/", "window.__mc && window.__mc.ready")
        open_robot(page, "fake-1")
        n = len(get("/tasks")["tasks"])
        box, card = page.locator("#ask").bounding_box(), page.locator("#mapcard").bounding_box()
        # the page's own layout: at desktop width the conversation is the column at the left of the view; under 900 px the view comes first and the box stays below it
        side_by_side = box["x"] + box["width"] <= card["x"] + 1 if view == "desktop" else card["y"] < box["y"]
        check(f"{view}: the question stands {'beside' if view == 'desktop' else 'under'} the map, and nothing is wider than the page", side_by_side and page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (box, card))
        page.fill("#say", "go to 1, 1 and find the plant")
        wait(page, "/find the plant/.test(document.getElementById('say-read').textContent)")
        check(f"{view}: read back in the order it will be done", page.locator("#say-read").inner_text() == "It will go to (1, 1), then find the plant.", page.locator("#say-read").inner_text())
        page.press("#say", "Enter")
        wait(page, STATE_IS.format("proposed"))
        runs = len(get("/goal-runs")["runs"])
        check(f"{view}: Enter shows the plan, both steps, and nothing runs", page.locator("#task .tk-steps li").count() == 2 and len(get("/tasks")["tasks"]) == n + 1, page.locator("#task").inner_text())
        page.screenshot(path=str(SHOTS / f"task-{view}-plan.png"))
        page.click("#task [data-action=task-start]")
        wait(page, "document.querySelector('#task [data-step=done]') && document.querySelector('#task [data-step=now]')")
        said = page.locator("#task").inner_text()        # before the picture: the second step can end while it is taken
        until = time.time() + 5        # a step is marked as the one being done just before its run is made
        while (started := len(get("/goal-runs")["runs"])) < runs + 2 and time.time() < until:
            page.wait_for_timeout(50)
        page.screenshot(path=str(SHOTS / f"task-{view}-running.png"))
        check(f"{view}: one Start: the first step is ticked and the second runs", "Working on it" in said and started == runs + 2, (said, started, runs))
        wait(page, STATE_IS.format("done"))
        check(f"{view}: the answer in words is the server's", page.locator("#task-answer").inner_text() == get("/tasks?robot=fake-1&limit=1")["tasks"][0]["answer"], page.locator("#task").inner_text())
        page.screenshot(path=str(SHOTS / f"task-{view}-done.png"))
        page.reload()
        wait(page, STATE_IS.format("done"))
        check(f"{view}: a reload still has the answer", page.locator("#task-answer").count() == 1)
        page.click("#task [data-action=task-drop]")
        check(f"{view}: asked for something else, the box is empty and in focus", page.evaluate("document.activeElement.id === 'say' && document.activeElement.value === ''"))

        # what cannot be done, with no model
        mc.planner = None
        page.fill("#say", ODD)
        wait(page, "!!document.querySelector('#say-read .tk-no')")
        page.click("#say-go")
        wait(page, STATE_IS.format("impossible"))
        check(f"{view}: what is not understood is said, with no Start", page.locator("#task [data-action=task-start]").count() == 0 and "Nothing moved" in page.locator("#task").inner_text(), page.locator("#task").inner_text())

        # what it may cost
        check(f"{view}: with nothing it could spend on, there is no sum to set", not page.locator("#say-spend").is_visible())
        mc.planner = Model()
        mc.planner.go.set()
        page.reload()
        wait(page, "document.getElementById('say-spend').offsetParent !== null")
        check(f"{view}: what a request may cost stands by the Plan button, and nothing is wider than the page", page.input_value("#say-spend") == ("0.50" if view == "desktop" else "0.20")
              and page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.input_value("#say-spend"))
        page.fill("#say", ODD + " now")
        page.fill("#say-spend", "")
        n = len(get("/tasks")["tasks"])
        page.click("#say-go")
        page.wait_for_timeout(300)
        check(f"{view}: an empty sum is asked for, and nothing is sent", len(get("/tasks")["tasks"]) == n and page.evaluate("document.activeElement.id") == "say-spend")
        page.fill("#say-spend", "0.2")
        page.screenshot(path=str(SHOTS / f"task-{view}-spend.png"))
        page.click("#say-go")
        wait(page, STATE_IS.format("asking"))
        check(f"{view}: the sum typed is the request's", get("/tasks?robot=fake-1&limit=1")["tasks"][0]["budget"]["usd"] == 0.2)
        page.click("#task [data-action=task-option] >> nth=1")
        wait(page, STATE_IS.format("proposed"))
        lost = []
        page.route("**/api/v1/goal-runs/*", lambda route: (lost.append(route.request.url), route.abort()) if route.request.method == "GET" else route.continue_())
        page.click("#task [data-action=task-start]")
        wait(page, STATE_IS.format("done"))
        check(f"{view}: the page says the task is over also when the run's own details did not come", len(lost) > 0, lost[:2])
        page.unroute("**/api/v1/goal-runs/*")
        check(f"{view}: and when it is over it says what it cost", "about $0.030 of at most $0.20 spent" in page.locator("#task-meta").inner_text(), page.locator("#task-meta").inner_text())
        page.screenshot(path=str(SHOTS / f"task-{view}-spent.png"))
        said = page.evaluate("""() => {
            const t = JSON.parse(JSON.stringify(TK.task)), step = t.steps.find((s) => s.run), run = S.runs.find((r) => r.id === step.run), was = run.progress;
            step.state = "now"; t.spent = { usd: 0.002, unpriced: 0, unknown: false };
            run.progress = { ...was, spend: { usd: 0.21, calls: 90, unpriced: 0 } };
            try { return tkSpent(t); } finally { run.progress = was; } }""")
        check(f"{view}: while a step runs, what it has cost so far is counted in", said == ", $0.21 of at most $0.20 spent", said)
        page.click("#task [data-action=task-drop]")

        # a language model, and its question
        mc.planner = Model()
        page.fill("#say", ODD + "!")
        wait(page, "/work out the steps/.test(document.getElementById('say-read').textContent)")
        page.click("#say-go")
        wait(page, STATE_IS.format("asking"))
        check(f"{view}: its question is asked, with its options and a line to type", "Which plant do you mean?" in page.locator("#task").inner_text() and page.locator("#task [data-action=task-option]").count() == 2
              and page.locator("#task-reply").is_visible() and page.locator("#task [data-action=task-start]").count() == 0, page.locator("#task").inner_text())
        page.screenshot(path=str(SHOTS / f"task-{view}-asking.png"))
        page.click("#task [data-action=task-option] >> nth=1")
        end = time.time() + 10
        while not get("/tasks?robot=fake-1&limit=1")["tasks"][0]["thinking"] and time.time() < end:
            page.wait_for_timeout(50)
        page.evaluate("window.__mc.loadTask()")        # as its event, or a page opened now, reads it
        wait(page, STATE_IS.format("thinking"))
        check(f"{view}: while the plan is worked out it says so, and there is no Start", page.locator("#task [data-action=task-start]").count() == 0 and "Working out the steps" in page.locator("#task").inner_text()
              and page.locator("#task-status").text_content() == "Working out the steps", (page.locator("#task").inner_text(), page.locator("#task-status").text_content()))
        mc.planner.go.set()
        wait(page, STATE_IS.format("proposed"))
        check(f"{view}: the answer makes the plan", "look for the plant" in page.locator("#task").inner_text() and get("/tasks?robot=fake-1&limit=1")["tasks"][0]["questions"][0]["answer"] == "Any plant")
        page.click("#task [data-action=task-start]")
        wait(page, STATE_IS.format("done"))
        check(f"{view}: and it is worked through", "in front of the plant" in page.locator("#task-answer").inner_text(), page.locator("#task-answer").inner_text())
        page.click("#task [data-action=task-drop]")
        page.fill("#say", ODD + "?")
        page.click("#say-go")
        wait(page, STATE_IS.format("asking"))
        page.fill("#task-reply", "the one by the window")
        page.focus("#task-reply")
        page.evaluate("window.__mc.loadTask()")
        page.wait_for_timeout(300)
        check(f"{view}: what is typed, and the focus, outlive a repaint", page.input_value("#task-reply") == "the one by the window" and page.evaluate("document.activeElement.id") == "task-reply")
        page.press("#task-reply", "Enter")
        wait(page, STATE_IS.format("proposed"))
        check(f"{view}: a typed answer goes too", get("/tasks?robot=fake-1&limit=1")["tasks"][0]["questions"][0]["answer"] == "the one by the window")
        page.click("#task [data-action=task-drop]")
        wait(page, "window.__mc.task.task === null")
        check(f"{view}: 'Not this' ends the task, and nothing ran", get("/tasks?robot=fake-1&limit=1")["tasks"][0]["state"] == "stopped")

        # the floor and the objects, as a navigator of contract 1.14 reports them
        before, after, cube, off = page.evaluate("""() => { const M = window.__mc, T = M.task, S = M.S, kept = [T.task, S.runs], at = %s;
          T.task = { id: 0, robot: 'fake-1', state: 'done', text: 't', answer: 'a', started_at: 1, ended_at: 2, run: { start_pose: { x: 0, y: 0, yaw: 0 } }, steps: [{ id: 1, say: 's', state: 'done', run: -1, result: { state: 'reached' } }] };
          S.runs = [{ id: -1, robot: 'fake-1', state: 'reached', progress: { looks: [], seen_objects: [] } }]; M.draw(); const before = at([0.6, 0.6]);
          S.runs[0].progress = { looks: [[[0, 0], [1.2, 0], [1.2, 1.2], [0, 1.2]]], seen_objects: [{ kind: 'red_cube', x: -0.6, y: 0.6 }] }; M.draw();
          const out = [before, at([0.6, 0.6]), at([-0.6, 0.6]), at([-0.6, -0.6])]; [T.task, S.runs] = kept; M.draw(); return out; }""" % TINTED)
        check(f"{view}: the floor a picture covered is tinted, and a found object stands on the map", after != before and cube[0] > cube[2] and cube != off, (before, after, cube, off))

        # a robot that runs real
        mc.planner = None
        open_robot(page, "fake-2")
        page.fill("#say", "go to 1, 1, go to 0, 1")
        page.click("#say-go")
        wait(page, STATE_IS.format("proposed"))
        check(f"{view}: a real robot's plan offers its first step only, and says why", page.locator("#task [data-action=task-start]").inner_text() == "Start step 1" and "before every step" in page.locator("#task").inner_text())
        posts = []
        page.on("request", lambda q: posts.append(q.post_data) if q.url.endswith("/start") else None)

        def press_twice(what):
            n = len(posts)
            page.click("#task [data-action=task-start]")
            wait(page, "document.querySelector('#task [data-action=task-start]').hasAttribute('data-armed')")
            check(f"{view}: {what}: the first press arms and posts nothing", len(posts) == n, posts)
            page.evaluate("window.__mc.loadTask()")        # the same task again, as its late event brings it on a slow machine
            check(f"{view}: {what}: the same task read again does not forget the first press", page.locator("#task [data-action=task-start][data-armed]").count() == 1)
            page.click("#task [data-action=task-start]")
        page.click("#task [data-action=task-start]")
        page.evaluate("() => { const t = window.__mc.task; t.task = { ...t.task, steps: t.task.steps.map((x) => ({ ...x, say: 'something else' })) }; return window.__mc.loadTask(); }")
        wait(page, "!document.querySelector('#task [data-action=task-start][data-armed]')")        # an event may have asked for the task again meanwhile: the last read is the one that draws
        check(f"{view}: a plan that changed under the first press forgets it, and posts nothing", page.locator("#task [data-action=task-start][data-armed]").count() == 0 and posts == [], posts)
        press_twice("the first step")
        wait(page, STATE_IS.format("waiting"))
        check(f"{view}: then it stands and asks, naming the step", page.locator("#task [data-action=task-start]").inner_text() == "Yes, go to (0, 1)", page.locator("#task").inner_text())
        page.screenshot(path=str(SHOTS / f"task-{view}-waiting.png"))
        press_twice("the yes to the next step")
        wait(page, STATE_IS.format("done"))
        check(f"{view}: each yes named its step", [json.loads(q) for q in posts] == [{"step": 1}, {"step": 2}], posts)
        page.click("#task [data-action=task-drop]")
        page.fill("#say", "go to 1, 1, go to 0, 1")
        page.click("#say-go")
        wait(page, STATE_IS.format("proposed"))
        press_twice("again")
        wait(page, STATE_IS.format("waiting"))
        page.evaluate("document.getElementById('stop-robot').click()")
        wait(page, STATE_IS.format("stopped"))
        check(f"{view}: STOP ends the task, not only the step", "Stopped" in page.locator("#task-answer").inner_text(), page.locator("#task-answer").inner_text())
        page.context.close()
    browser.close()

check("no error in the page", not errors, errors)
srv.shutdown()
mc.close()
finish("page_task")
