"""What the robot sees, by name (web/seeing.js), in headless Chromium: the camera panel with the boxes of a reader's detections, green for a thing this home remembers and blue for one it
does not. The reader is libs/sensor's own program on its fake camera with its made-up detector (two blocks and a disc), so the boxes come over the wire a real camera's own recognition
uses; the host service is a fake one. No simulator, no camera. A reader that names nothing has no switch, and says so.
Runs in the viewer's environment (see test_page.py), with libs/sensor synced: make test-mission-control-pages"""

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]

from playwright.sync_api import sync_playwright

from common import check, finish, robot_file
from pageboot import boot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.environments import Environments, robot_configs
from mission_control.robots import RobotConfig
from runfile import installation

tmp = Path(tempfile.mkdtemp(prefix="seepage-"))
HOST = {"status": {}, "rows": {}}


class FakeHost(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        raw = json.dumps({"environments": list(HOST["rows"].values())} if self.path == "/environments" else {"robots": HOST["status"], "lock": {"held": False}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeHost)
fake.daemon_threads = True
threading.Thread(target=fake.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{fake.server_address[1]}"
NXT = "nxt-shooterbot"
DEVICE = {"maker": "Luxonis", "model": "OAK-D Pro", "serial": "14442C10D1"}


def say(sensors=None, state="up"):
    HOST["status"][NXT] = {"state": state, "environment": "mujoco", **({"sensors": sensors} if sensors else {})}
    HOST["rows"][(NXT, "mujoco")] = {"robot": NXT, "environment": "mujoco", "up": state == "up", "host": URL, "gate": "127.0.0.1:1", "referee": "127.0.0.1:2",
                                     **({"sensors": sensors} if sensors else {})}


SENSOR = REPO / "libs" / "sensor"
readers = []


def reader(*flags):
    """libs/sensor's reader on its fake camera, and the row a host service gives for it."""
    p = subprocess.Popen([str(SENSOR / ".venv" / "bin" / "python"), str(SENSOR / "tests" / "serve_fake_drops.py"), str(tmp / "recordings"), *flags], stdout=subprocess.PIPE, text=True)
    readers.append(p)
    ws = p.stdout.readline().split(": ", 1)[1].strip()
    return {NXT: {NXT: {"name": NXT, "ws": ws, "device": DEVICE, "contract": 1}}}


say()
path = tmp / "installation.json"
path.write_text(json.dumps({"installation": 1, "environments": [{"robot": NXT, "environment": "mujoco", "host": URL}],
                            "robots": {NXT: {"registration": str(REPO / "robots" / NXT / "registration.json")}}}))
os.environ["OUTPOST_INSTALLATION"] = str(path)
inst = installation.load(path)
envs = Environments(inst, ttl=0.0)
mc = MissionControl([RobotConfig(robot_file()), *robot_configs(inst, envs, set())], state_dir=tmp / "state", environments=envs)
srv = serve(mc, "127.0.0.1", 0)
PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
BUDGET = {"assoc_m": 0.15, "unique_m": 0.15}
mc.sites.create("Home", "home")
mc.sites.merge_run_objects("home", [{"id": "b1", "kind": "block", "x": 1.0, "y": 0.5, "n": 4, "confirmed": True, "confidence": 0.9, "evidence": [{"captured_at_ns": 1}]}], NXT, {}, BUDGET)
mc.assign_site(NXT, "home")
mc.start()

errors, failed = [], []
LAYER = "#rp-camera .see-layer .see-box"


def boxes(page):
    return page.evaluate("""() => { const s = document.querySelector('#rp-camera .see-layer').getBoundingClientRect();
      return [...document.querySelectorAll('#rp-camera .see-box')].map((e) => { const r = e.getBoundingClientRect();
        return { text: e.textContent, see: e.dataset.see, x: (r.x - s.x) / s.width, y: (r.y - s.y) / s.height, w: r.width / s.width, colour: getComputedStyle(e).borderTopColor }; }); }""")


try:
    with sync_playwright() as p:
        browser = launch(p)

        def session(width=1280, theme="dark", script=None):
            page = browser.new_context(viewport={"width": width, "height": 900}, color_scheme=theme).new_page()
            page.set_default_timeout(15000)
            if script:
                page.add_init_script(script)
            page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
            page.on("console", lambda m: errors.append(f"console {m.type}: {m.text}") if m.type in ("error", "warning") and "GL Driver Message" not in m.text else None)
            page.on("response", lambda r: failed.append(f"http {r.status}: {r.url}") if r.status >= 400 and "favicon" not in r.url else None)
            boot(page, f"http://127.0.0.1:{PORT}/#robot/{NXT}/checks", "window.__mc && window.__mc.ready")
            page.wait_for_selector("#rp-camera:not([hidden])")
            page.click("#rp-camera-head")
            page.wait_for_selector("#rp-camera .see-side")
            return page

        say(reader("detections"))
        page = session()
        page.wait_for_function(f"document.querySelectorAll('{LAYER}').length === 3")
        page.wait_for_timeout(500)
        got = boxes(page)
        kinds = sorted((b["text"].split(" ")[0], b["see"]) for b in got)
        check("every box the camera sends is on the picture, a thing this home remembers as known and another as new", kinds == [("Block", "known"), ("Block", "known"), ("Disc", "new")], got)
        check("... with its distance, and none for the disc, where the camera has no depth reading", sorted(b["text"] for b in got) == ["Block 1.0 m", "Block 1.0 m", "Disc"], [b["text"] for b in got])
        for what, ok, detail in page.evaluate((Path(__file__).parent / "follow_checks.js").read_text().split("\n", 2)[2].replace("./follow.js", page.evaluate("new URL('follow.js', document.querySelector('script[src$=\"settings.js\"]').src).href"))):
            check(f"a box between two answers: {what}", ok, detail)
        disc = next(b for b in got if b["see"] == "new")
        check("... where the camera said it is", abs(disc["x"] - 0.15) < 0.02 and abs(disc["y"] - 0.20) < 0.02 and abs(disc["w"] - 0.20) < 0.02, disc)
        check("... known and new in two colours", len({b["colour"] for b in got}) == 2, {b["colour"] for b in got})
        check("the viewer's own boxes are not drawn a second time", page.evaluate("[...document.querySelectorAll('#rp-camera .vw-overlay')].every((e) => getComputedStyle(e).display === 'none')"))
        side = page.locator("#rp-camera .see-side").inner_text()
        check("the list beside it says the same in words", side.count("This home remembers one") == 2 and side.count("Not in this home's memory yet") == 1, side)
        check("the counts are on the filters", page.locator(".see-chip:visible").all_inner_texts() == ["Known 2", "New here 1"], page.locator(".see-chip:visible").all_inner_texts())
        page.click(".see-chip[data-see=known]")
        check("a filter hides its boxes and keeps its count", [b["see"] for b in boxes(page)] == ["new"] and page.locator(".see-chip").first.inner_text() == "Known 2", boxes(page))
        page.click(".see-chip[data-see=known]")
        page.click(".see-sw")
        check("switched off: the plain picture", not boxes(page) and page.locator(".see-sw").get_attribute("aria-checked") == "false" and "plain picture" in page.locator(".see-side").inner_text())
        page.click(".see-sw")
        page.wait_for_function(f"document.querySelectorAll('{LAYER}').length === 3")
        readers[0].kill()
        page.wait_for_function(f"document.querySelectorAll('{LAYER}').length === 0", timeout=8000)
        check("a camera that stopped leaves no old box on the picture", True)
        page.context.close()
        errors[:] = [e for e in errors if "WebSocket" not in e]          # the reader was stopped on purpose

        say(reader("detections"))
        page = session(width=390, theme="light")
        page.wait_for_function(f"document.querySelectorAll('{LAYER}').length === 3")
        check("on a phone the list is under the picture and nothing runs off the side", page.evaluate("document.documentElement.scrollWidth <= innerWidth && document.querySelector('.see-side').getBoundingClientRect().top > document.querySelector('.see-layer').getBoundingClientRect().bottom"),
              page.evaluate("document.documentElement.scrollWidth"))
        page.context.close()

        # a camera that names nothing itself, and a connected visual AI that does (GET /robots/{id}/seen): the same boxes, from an answer that is some pictures old
        # the fake camera's picture changes all over from one to the next, so nothing in it can be followed: each answer here is about the picture on show (following is follow_checks.js's)
        STAND_IN = """window.__seen = { doc: { ok: true, status: "starting", boxes: [] }, asks: 0 };
          const real = window.fetch;
          window.fetch = (url, ...rest) => { if (!String(url).endsWith("/seen")) return real(url, ...rest);
            __seen.asks += 1;
            const t = window.__mc.camera() && window.__mc.camera().colourDeviceTime();
            return Promise.resolve(new Response(JSON.stringify({ ...__seen.doc, captured_at_ns: ((t || 0) + (__seen.doc.ahead || 0)) * 1e9, ...(__seen.doc.standing ? { standing: { ...__seen.doc.standing, captured_at_ns: (t || 0) * 1e9 } } : {}) }), { status: 200, headers: { "Content-Type": "application/json" } })); };"""
        answers = lambda doc: page.evaluate("(d) => { __seen.doc = d; }", {"ok": True, **doc})
        asks = lambda: page.evaluate("__seen.asks")

        say(reader("noinference"))
        page = session(script=STAND_IN)
        page.wait_for_function("document.querySelector('.see-side').textContent.includes('The visual AI is looking')")
        check("a connected visual AI that has not answered yet: it says so, and draws nothing", page.locator(".see-sw").is_visible() and not boxes(page))
        BOX = {"confidence": None, "distance_m": 1.2, "x0": 0.4, "y0": 0.4, "x1": 0.6, "y1": 0.6}
        answers({"status": "answer", "model": "m", "width": 1, "height": 1, "boxes": [{**BOX, "label": "block"}, {**BOX, "label": "mug", "at": [1.2, 0.1], "place": [2.2, 1.1], "x0": 0.1, "x1": 0.3}]})
        page.wait_for_function(f"document.querySelectorAll('{LAYER}').length === 2")
        check("its boxes are drawn as a camera's own are: known green, new blue", sorted((b["text"], b["see"]) for b in boxes(page)) == [("Block 1.2 m", "known"), ("Mug 1.2 m", "new")], boxes(page))
        # a click: what is known of a thing, or the way to remember one that is new
        page.click(".see-box[data-see=known]")
        check("a click on a known thing says so and leads to what the robot knows", "remembers one" in page.locator(".see-pop").inner_text() and page.locator(".see-pop a").get_attribute("href").startswith("#mission/"),
              page.locator(".see-pop").inner_text())
        page.keyboard.press("Escape")
        check("... Escape closes it, and the box has the focus again", page.locator(".see-pop").count() == 0 and page.evaluate("document.activeElement.classList.contains('see-box')"))
        page.click(".see-row[data-see=new]")
        check("a new thing is offered under its name, ready to change", page.locator(".see-pop input").input_value() == "Mug", page.locator(".see-pop").inner_text())
        inside = page.evaluate("() => { const p = document.querySelector('.see-pop').getBoundingClientRect(), s = document.querySelector('#rp-camera').getBoundingClientRect(); return p.left >= s.left && p.right <= s.right && p.top >= s.top && p.bottom <= s.bottom; }")
        check("... in a window that is all in view", inside)
        if os.environ.get("SEE_SHOTS"):
            page.locator("#rp-camera").screenshot(path=os.environ["SEE_SHOTS"] + "/new.png")
        page.click(".see-pop button[type=submit]")
        page.wait_for_function("!document.querySelector('.see-pop .see-wrong').hidden")
        check("a refusal is said in the window, which stays", "during a mission" in page.locator(".see-wrong").inner_text() and failed.pop().startswith("http 409"), page.locator(".see-wrong").inner_text())
        errors[:] = [e for e in errors if "409" not in e]
        mc.robot(NXT).cfg.error_budget = BUDGET
        mc.robot(NXT).navigator.pose_at = lambda ns: {"x": 1.0, "y": 1.0, "yaw": 0.0}
        page.fill(".see-pop input", "Tea cup")
        n = asks()
        page.wait_for_function("(n) => __seen.asks >= n + 2", arg=n)        # the model answers again, with a newer picture, while the window is open
        page.click(".see-pop button[type=submit]")
        page.wait_for_function("!document.querySelector('.see-pop')")
        kept = [(o["note"]["is"]["value"], o["x"], o["y"]) for o in mc.sites.objects("home") if o["kind"] == "mug"]
        check("... and with a place known it is remembered under the name that was given", kept == [("Tea cup", 2.2, 1.1)], kept)
        answers({"status": "answer", "model": "m", "width": 1, "height": 1, "boxes": []})
        page.wait_for_function(f"document.querySelectorAll('{LAYER}').length === 0")
        check("... and a newer picture of it, taken meanwhile, does not offer it again", page.locator(".see-past").is_hidden(), page.locator(".see-past").inner_text())
        # a thing whose place is known stays in the list after it left the view
        PAST = "#rp-camera .see-past .see-row"
        answers({"status": "answer", "model": "m", "width": 1, "height": 1, "boxes": [{**BOX, "label": "teddy", "at": [2.0, -0.5], "place": [3.0, 0.5]}, {**BOX, "label": "book", "x0": 0.1, "x1": 0.3}]})
        page.wait_for_function(f"[...document.querySelectorAll('{LAYER}')].some((e) => e.textContent.startsWith('Teddy'))")
        check("what is in view is not in Just seen", page.locator(".see-past").is_hidden())
        answers({"status": "answer", "model": "m", "width": 1, "height": 1, "boxes": []})
        page.wait_for_selector(PAST)
        check("a new thing that left the view is in Just seen, and one whose place is not known is not", page.locator(PAST).count() == 1 and "Teddy" in page.locator(PAST).inner_text() and " ago" in page.locator(PAST).inner_text(), page.locator(".see-past").inner_text())
        check("... with its piece of the picture it was seen in", page.evaluate("(q) => { const c = document.querySelector(q + ' canvas'); return c.getContext('2d').getImageData(0, 0, c.width, c.height).data.some((v, i) => i % 4 === 3 && v); }", PAST))
        page.click(PAST)
        check("a click offers it under its name, and says when and how far away it was", page.locator(".see-pop input").input_value() == "Teddy" and "1.2 m from the robot" in page.locator(".see-pop").inner_text() and page.locator(".see-pop canvas").count() == 1,
              page.locator(".see-pop").inner_text())
        if os.environ.get("SEE_SHOTS"):
            page.locator("#rp-camera").screenshot(path=os.environ["SEE_SHOTS"] + "/past.png")
        page.fill(".see-pop input", "Bear")
        page.click(".see-pop button[type=submit]")
        page.wait_for_function("!document.querySelector('.see-pop') && document.querySelector('.see-past').hidden")
        kept = [(o["note"]["is"]["value"], o["x"], o["y"]) for o in mc.sites.objects("home") if o["kind"] == "teddy"]
        check("... and remembers it where it stood, and it leaves the list", kept == [("Bear", 3.0, 0.5)], kept)
        # the model's picture is seldom one that came here (two a second do): the nearest is shown
        answers({"status": "answer", "model": "m", "width": 1, "height": 1, "ahead": 0.2, "boxes": [{**BOX, "label": "kite", "at": [2.0, 0.1], "place": [4.0, 4.0]}]})
        page.wait_for_function("__seen.doc.ahead && document.querySelector('.see-side').textContent.includes('Kite')")
        answers({"status": "answer", "model": "m", "width": 1, "height": 1, "boxes": []})
        page.wait_for_selector(PAST)
        check("a thing seen between two pictures that came here is shown from the nearest", "Kite" in page.locator(PAST).inner_text() and page.evaluate("(q) => { const c = document.querySelector(q + ' canvas'); return c.getContext('2d').getImageData(0, 0, c.width, c.height).data.some((v, i) => i % 4 === 3 && v); }", PAST), page.locator(".see-past").inner_text())
        page.click(".see-clear")
        answers({"status": "answer", "model": "m", "width": 1, "height": 1, "boxes": [{**BOX, "label": "teddy", "known": "thing three", "place": [2.2, 1.1]}]})
        page.wait_for_function(f"[...document.querySelectorAll('{LAYER}')].some((e) => e.textContent.startsWith('Thing three'))")
        check("a thing the AI names at a remembered place has the name this home gave it, and is not offered again", [b["see"] for b in boxes(page)] == ["known"], boxes(page))
        answers({"status": "answer", "model": "m", "width": 1, "height": 1, "boxes": [{**BOX, "label": "kite", "at": [1.2, 0.1]}]})
        page.wait_for_function(f"[...document.querySelectorAll('{LAYER}')].some((e) => e.textContent.startsWith('Kite'))")
        page.click(".see-box[data-see=new]")
        check("a thing seen while the robot's place is not known says so at once, and asks for no name", "during a mission" in page.locator(".see-pop").inner_text() and not page.locator(".see-pop input").count(), page.locator(".see-pop").inner_text())
        page.keyboard.press("Escape")
        answers({"status": "answer", "model": "m", "width": 1, "height": 1, "boxes": []})
        page.wait_for_function(f"document.querySelectorAll('{LAYER}').length === 0")
        answers({"status": "unavailable", "reason": "day_spent", "limit_usd": 0.5, "boxes": []})
        page.wait_for_function("document.querySelector('.see-side').textContent.includes('$0.50 for naming things is used up')")
        check("the day's money for it is spent: it says so, and that a mission still names what it sees", "A mission still names" in page.locator(".see-side").inner_text())
        # what stands there and nobody named: no model is needed for it
        STANDS = {"distance_m": 1.4, "at": [1.5, -0.2], "place": [2.5, 0.8], "wide_m": 0.1, "high_m": 0.1, "y0": 0.4, "y1": 0.6}
        standing = lambda *b: answers({"status": "unavailable", "reason": "timeout", "boxes": [], "standing": {"width": 1, "height": 1, "boxes": list(b)}})
        standing({**STANDS, "x0": 0.1, "x1": 0.25, "known": "tea cup"}, {**STANDS, "x0": 0.5, "x1": 0.65})
        page.wait_for_function(f"document.querySelectorAll('{LAYER}').length === 2")
        check("what stands at a remembered place has its name in green; what nobody named is Unknown, dashed and in a third colour", sorted((b["text"], b["see"]) for b in boxes(page)) == [("Tea cup 1.4 m", "known"), ("Unknown 1.4 m", "unknown")]
              and page.evaluate("getComputedStyle(document.querySelector('.see-box[data-see=unknown]')).borderTopStyle") == "dashed" and page.locator(".see-chip:visible").all_inner_texts() == ["Known 1", "New here 0", "Unknown 1"], boxes(page))
        page.click(".see-box[data-see=unknown]")
        check("a click asks what it is, with nothing filled in", "What is this?" in page.locator(".see-pop").inner_text() and page.locator(".see-pop input").input_value() == "", page.locator(".see-pop").inner_text())
        page.click(".see-pop .see-say button >> nth=1")
        check("a suggestion fills the name", page.locator(".see-pop input").input_value() == "Shoe")
        page.fill(".see-pop input", "Red vase")
        if os.environ.get("SEE_SHOTS"):
            page.locator("#rp-camera").screenshot(path=os.environ["SEE_SHOTS"] + "/unknown.png")
        page.click(".see-pop button[type=submit]")
        page.wait_for_function("!document.querySelector('.see-pop')")
        kept = [(o["kind"], o["x"], o["y"]) for o in mc.sites.objects("home") if o["kind"] == "red_vase"]
        check("... and it is remembered under it, where it stands", kept == [("red_vase", 2.5, 0.8)], kept)
        answers({"status": "answer", "model": "m", "width": 1, "height": 1, "boxes": [{**BOX, "label": "cone", "x0": 0.5, "x1": 0.65}], "standing": {"width": 1, "height": 1, "boxes": [{**STANDS, "x0": 0.5, "x1": 0.65}]}})
        page.wait_for_function(f"[...document.querySelectorAll('{LAYER}')].some((e) => e.textContent.startsWith('Cone'))")
        check("a thing that is both named and standing there is one box, the named one", len(boxes(page)) == 1, boxes(page))
        page.evaluate("(d) => { __seen.doc = d; }", {"ok": True, "status": "answer", "model": "m", "width": 1, "height": 1, "boxes": [{**BOX, "label": n, "at": [1.2, 0.1], "place": [i, 0.0]} for i, n in enumerate(("cone", "can", "cat", "shoe", "duck", "car"))]})
        page.wait_for_function(f"document.querySelectorAll('{LAYER}').length === 6")
        answers({"status": "answer", "model": "m", "width": 1, "height": 1, "boxes": []})
        page.wait_for_selector(PAST)
        check("it keeps the last five", page.locator(PAST).count() == 5, page.locator(".see-past").inner_text())
        page.click(".see-clear")
        page.wait_for_timeout(500)
        check("Clear empties it", page.locator(".see-past").is_hidden())
        answers({"status": "answer", "model": "m", "width": 1, "height": 1, "boxes": [{**BOX, "label": "block"}, {**BOX, "label": "mug", "at": [1.2, 0.1], "x0": 0.1, "x1": 0.3}]})
        page.wait_for_function(f"document.querySelectorAll('{LAYER}').length === 2")
        page.click(".see-sw")
        page.wait_for_timeout(300)
        n = asks()
        page.wait_for_timeout(2500)
        check("switched off: no box, and nothing is asked", not boxes(page) and asks() == n, (n, asks()))
        page.click(".see-sw")
        page.wait_for_function(f"document.querySelectorAll('{LAYER}').length === 2")
        answers({"status": "unavailable", "reason": "timeout", "boxes": []})
        page.wait_for_function("document.querySelector('.see-side').textContent.includes('does not answer now')", timeout=20000)
        check("one that stopped answering: it says so, and its last boxes go when they are old", not boxes(page))
        page.click("#rp-camera-head")
        page.wait_for_timeout(300)
        n = asks()
        page.wait_for_timeout(2500)
        check("the panel closed: nothing is asked", asks() == n, (n, asks()))
        page.context.close()

        say(reader("noinference"))
        page = session(width=390, theme="light", script=STAND_IN)
        answers({"status": "answer", "model": "m", "width": 1, "height": 1, "boxes": [{**BOX, "label": "ball", "at": [1.2, 0.1], "x0": 0.7, "x1": 0.95}]})
        page.click(".see-box")
        check("on a phone the window is inside the picture and the live picture is the first one", page.evaluate("""() => { const b = (q) => document.querySelector(q).getBoundingClientRect(), p = b('.see-pop'), s = b('.see-layer');
              return p.left >= s.left && p.right <= s.right && document.documentElement.scrollWidth <= innerWidth && [...document.querySelectorAll('#rp-camera .vw-panel')].every((e) => e.contains(document.querySelector('.see-layer')) || !e.offsetHeight || e.getBoundingClientRect().top >= s.bottom - 1); }"""),
              page.evaluate("[...document.querySelectorAll('#rp-camera .vw-panel, .see-layer, .see-pop')].map((e) => { const r = e.getBoundingClientRect(); return [e.className, r.left, r.right, r.top, r.bottom].join(' '); })"))
        if os.environ.get("SEE_SHOTS"):
            page.locator("#rp-camera").screenshot(path=os.environ["SEE_SHOTS"] + "/phone.png")
        page.context.close()

        say(reader("noinference"))
        page = session()
        page.wait_for_function("document.querySelector('.see-side').textContent.includes('Nothing here names')")
        check("a camera that names nothing: no switch, no filter, and it says what would", page.locator(".see-sw").is_hidden() and page.locator(".see-chips").is_hidden() and not boxes(page), page.locator(".see-side").inner_text())
        page.context.close()
        browser.close()
finally:
    for r in readers:
        r.kill()
        r.wait()

check("no console error or warning, no script error", not errors, errors[:6])
check("no response was 4xx or 5xx", not failed, failed[:6])
srv.shutdown()
mc.close()
fake.shutdown()
shutil.rmtree(tmp, True)
finish("test_seeing_page")
