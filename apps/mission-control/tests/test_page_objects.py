"""Mission Control's page: My place (RFC-0066 T1), what the robots have seen at a site: the tiles by room, a thing's card, correcting it, naming it, forgetting it and taking it back, two
records that are one thing, and a name a goal can use. In headless Chromium as test_page_review.py does it: the real server (two fake robots), things merged into a site by the server's own
call, the page driven by what a person does. No fixed sleeps.

Runs in the viewer's environment (see test_page.py): make test-mission-control-pages"""

import atexit
import hashlib
import json
import shutil
import struct
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import check, finish, robot_file, ERROR_BUDGET
from pageboot import boot, open_robot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig

tmp = Path(tempfile.mkdtemp(prefix="mc-page-objects-"))
atexit.register(shutil.rmtree, tmp, True)

mc = MissionControl([RobotConfig(robot_file("fake-1")), RobotConfig(robot_file("fake-2"))], state_dir=tmp / "state")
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
    """True when `js` becomes true within the time; False (not an exception) when it does not, so a missing feature is a FAIL line, not a crash."""
    try:
        page.wait_for_function(js, arg=arg, timeout=timeout, polling=30)
        return True
    except Exception:
        return False


def until(pg, pred, timeout=4.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        pg.wait_for_timeout(30)
    return pred()


errors = []


def png(rgb):
    chunk = lambda kind, body: struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))      # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress((b"\0" + bytes(rgb) * 8) * 8)) + chunk(b"IEND", b"")


# a place with a kitchen and a hall: a mug noted twice 0.16 m apart, a bottle that is not sure yet, a chair outside every room
SITE = call("POST", "/sites", {"name": "lab", "kind": "room"})["site"]["id"]
call("POST", f"/sites/{SITE}/areas", {"name": "Kitchen", "outline": [[0, 0], [2, 0], [2, 2], [0, 2]]})
call("POST", f"/sites/{SITE}/areas", {"name": "Hall", "outline": [[2, 0], [4, 0], [4, 2], [2, 2]]})
call("PUT", "/robots/fake-1/site", {"site": SITE})
NEAR = {"assoc_m": 0.15, "unique_m": 0.15}
SEEN = [("n1", "mug", 0.5, 0.5, 5), ("n2", "mug", 0.66, 0.5, 3), ("n3", "red_ball", 3.0, 1.0, 4), ("n4", "bottle", 1.5, 1.5, 1), ("n5", "chair", 5.0, 5.0, 3)]
mc.sites._budget_of = lambda robot: NEAR
mc.sites.merge_run_objects(SITE, [{"id": i, "kind": k, "x": x, "y": y, "confidence": 0.9, "n": n, "confirmed": n >= 3} for i, k, x, y, n in SEEN], "fake-1", {}, NEAR)
MUG, MUG2, BALL, BOTTLE, CHAIR = [f"obj-{k}" for k in range(1, 6)]
shot = png((200, 40, 40))
mc.sites.keep_picture(SITE, MUG, hashlib.sha256(shot).hexdigest(), 40, shot)
tile = lambda oid: f"#place [data-thing='{oid}']"       # noqa: E731
site = lambda: {o["id"]: o for o in call("GET", f"/sites/{SITE}/objects")["objects"]}       # noqa: E731

with sync_playwright() as p:
    browser = launch(p)

    def newpage(width=1280, height=900):
        ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme="dark")
        pg = ctx.new_page()
        pg.set_default_timeout(8000)
        pg.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        pg.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
        return pg

    def go(pg):
        boot(pg, BASE + "/", "window.__mc && window.__mc.ready")
        pg.evaluate("location.hash = '#mission/fake-1/things'")
        wait(pg, "([s]) => !!document.querySelector(s)", arg=[tile(MUG)])

    def reqs(pg):
        seen = []
        pg.on("request", lambda r: seen.append((r.method, r.url.split("/api/v1", 1)[-1], r.post_data)) if "/api/v1" in r.url else None)
        return seen

    def write(pg, key, text):
        """Correct one line of the open card."""
        pg.click(f"#pl-card [data-edit={key}]")
        pg.fill("#pl-card form input", text)
        pg.press("#pl-card form input", "Enter")
        return holds(pg, "() => !document.querySelector('#pl-card form')")

    # --- the way in ------------------------------------------------------------------------------------------------------------------------
    pg = newpage()
    boot(pg, BASE + "/", "window.__mc && window.__mc.ready")
    open_robot(pg, "fake-1", "places")
    check("the rooms' panel says how many things there are and leads to My place", holds(pg, "document.getElementById('things-sum').textContent.startsWith('5 things')"), pg.inner_text("#to-things"))
    pg.click("#to-things")
    check("... which is a page of its own, with STOP for this robot still there", holds(pg, "([s]) => !!document.querySelector(s)", arg=[tile(MUG)]) and pg.is_visible("#place") and pg.is_visible("#stop-robot")
          and pg.is_visible("#stop-all") and not pg.is_visible("#mission"))

    # --- the tiles --------------------------------------------------------------------------------------------------------------------------
    rooms = pg.evaluate("[...document.querySelectorAll('.pl-room')].map((r) => [r.querySelector('h3').textContent, [...r.querySelectorAll('[data-thing]')].map((t) => t.dataset.thing)])")
    check("things are shown by room, the sure ones first, and what is outside every room last", rooms == [["Hall", [BALL]], ["Kitchen", [MUG, MUG2, BOTTLE]], ["Outside every room", [CHAIR]]], rooms)
    check("a thing that is not sure yet says so, and a sure one does not", "Not sure yet" in pg.inner_text(tile(BOTTLE)) and "Not sure" not in pg.inner_text(tile(MUG)))
    check("a thing with a picture shows it; one without says there is none", holds(pg, "([s]) => document.querySelector(s + ' img')?.naturalWidth === 8", arg=[tile(MUG)]) and "No picture yet" in pg.inner_text(tile(BALL)))
    at = pg.evaluate("""() => { const c = (e) => { const b = e.getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2, b]; }, rooms = [...document.querySelectorAll('#pl-plan .floor-room')].map(c), ball = c(document.querySelector('#pl-plan [data-at="%s"] rect'));
        return rooms.map((r) => ball[0] > r[2].left && ball[0] < r[2].right && ball[1] > r[2].top && ball[1] < r[2].bottom); }""" % BALL)
    check("the floor from above has every thing, and one in the hall stands in the hall", at == [False, True] and pg.locator("#pl-plan .floor-thing").count() == 5, at)
    check("... with the rooms' names", pg.evaluate("[...document.querySelectorAll('#pl-plan .floor-name')].map((e) => e.textContent)") == ["Kitchen", "Hall"])
    pg.hover(tile(BALL))
    check("the thing pointed at in the list stands out on the floor", pg.evaluate("[...document.querySelectorAll('#pl-plan .floor-thing.on')].map((e) => e.dataset.at)") == [BALL])
    pg.click(f"#pl-plan [data-at='{BOTTLE}']")
    check("a press on a thing on the floor opens its card, and the card has its place in the room", holds(pg, "document.querySelector('#pl-card h2')?.textContent === 'Bottle' && !document.getElementById('pl-card').hidden")
          and pg.evaluate("(() => { const b = document.querySelector('#pl-card .pl-mini [data-on=true]').getBoundingClientRect(), c = document.querySelector('#pl-card .pl-mini circle').getBoundingClientRect(), x = c.x + c.width / 2, y = c.y + c.height / 2; return x > b.x && x < b.right && y > b.y && y < b.bottom; })()"))
    pg.keyboard.press("Escape")
    pg.click("[data-room=Kitchen]")
    check("a room's button shows that room alone", pg.evaluate("[...document.querySelectorAll('.pl-room h3')].map((e) => e.textContent)") == ["Kitchen"])
    pg.click("[data-room='']")

    # --- one thing noted twice ---------------------------------------------------------------------------------------------------------------
    ask = pg.inner_text(".pl-ask")
    check("two of a sort close together are asked about", "Is this one mug?" in ask and "16 cm apart" in ask, ask)
    pg.click("[data-same=yes]")
    check("'It is one' leaves one, and the question goes", holds(pg, "([s]) => !document.querySelector(s) && !document.querySelector('.pl-ask')", arg=[tile(MUG2)]) and set(site()) == {MUG, BALL, BOTTLE, CHAIR})

    # --- the card: who says what, and a person's word -----------------------------------------------------------------------------------------
    pg.click(tile(MUG))
    facts = pg.inner_text(".pl-facts")
    check("a tile opens the thing's card: what it is and who says so", pg.inner_text("#pl-card h2") == "Mug" and "the camera" in facts and "assumed" in facts and "Kitchen" in facts, facts)
    check("... and that it was noted twice", "8 times" in pg.inner_text(".pl-n") and "2 things that you said are one" in pg.inner_text(".pl-n"), pg.inner_text(".pl-n"))
    write(pg, "is", "Cup")
    check("a correction is kept as yours, and the camera's word stays readable under it", holds(pg, "document.querySelector('#pl-card h2').textContent === 'Cup'") and "the camera said mug" in pg.inner_text(".pl-facts")
          and pg.locator(".pl-facts li").first.locator(".who").inner_text() == "you" and site()[MUG]["note"]["is"] == {"value": "Cup", "by": "person"} and site()[MUG]["kind"] == "mug", pg.inner_text(".pl-facts"))
    write(pg, "colour", "white")
    pg.click("#pl-card [data-edit=moves]")
    check("its colour and whether it moves too", until(pg, lambda: site()[MUG]["note"]["moves"] == {"value": False, "by": "person"} and site()[MUG]["note"]["colour"] == {"value": "white", "by": "person"})
          and holds(pg, "document.querySelector('#pl-card [data-edit=moves]').textContent === 'Stays where it is'"), site()[MUG]["note"])

    # --- naming ------------------------------------------------------------------------------------------------------------------------------
    write(pg, "name", "my mug")
    check("a name is on the card and the tile", holds(pg, "([s]) => document.querySelector('#pl-card h2').textContent === 'my mug' && document.querySelector(s + ' b').textContent === 'my mug'", arg=[tile(MUG)]))
    call("POST", f"/sites/{SITE}/objects/{CHAIR}/label", {"label": "the blue chair"})
    check("a thing named elsewhere shows its name here by itself", holds(pg, "([s]) => document.querySelector(s + ' b').textContent === 'the blue chair'", arg=[tile(CHAIR)]))
    write(pg, "name", "The Blue Chair")
    check("a name another thing has is refused in words, and the old one stays", holds(pg, "document.getElementById('toast').textContent.includes('already called') && !document.getElementById('toast').hidden")
          and site()[MUG]["label"] == "my mug", pg.inner_text("#toast"))
    pg.keyboard.press("Escape")
    check("Escape leaves the writing, and once more the card; the tile has the focus again", holds(pg, "!document.querySelector('#pl-card form') && !document.getElementById('pl-card').hidden"))
    pg.keyboard.press("Escape")
    check("... the card is closed", holds(pg, "([s]) => document.getElementById('pl-card').hidden && document.activeElement === document.querySelector(s)", arg=[tile(MUG)]))

    # --- Go there: the goal form, filled and not started ---------------------------------------------------------------------------------------
    seen = reqs(pg)
    pg.click(tile(MUG))
    pg.click("#pl-go")
    check("Go there opens the form that sends it, filled with the name; nothing has moved", until(pg, lambda: pg.evaluate("location.hash") == "#mission/fake-1/drive" and pg.is_visible("#g-obj"))
          and pg.evaluate("[document.getElementById('g-kind').value, document.getElementById('g-objby').value, document.getElementById('g-obj').value]") == ["go_to_object", "label", "my mug"]
          and not any(s[0] == "POST" for s in seen), pg.evaluate("location.hash"))
    labels = pg.evaluate("[...document.querySelectorAll('#g-obj-list option')].map((o) => o.value).sort()")
    check("goal: the label field suggests the site's names", labels == ["my mug", "the blue chair"], labels)
    pg.select_option("#g-objby", "kind")
    check("goal: by kind it suggests the kinds", pg.evaluate("[...document.querySelectorAll('#g-obj-list option')].map((o) => o.value).sort()") == ["bottle", "chair", "mug", "red_ball"])
    pg.select_option("#g-objby", "label")
    pg.fill("#g-obj", "my mug")
    pg.click("#g-run")
    check("goal: Run now posts the go_to_object goal by that label", until(pg, lambda: any(
        s[0] == "POST" and s[1] == "/goal-runs" and json.loads(s[2])["goal"]["params"] == {"label": "my mug"} for s in seen)), [s[:2] for s in seen if s[0] == "POST"])

    # --- clearing a name, forgetting, taking back ------------------------------------------------------------------------------------------------
    pg.evaluate("location.hash = '#mission/fake-1/things'")
    pg.click(tile(MUG))
    write(pg, "name", "")
    check("an empty name clears it", until(pg, lambda: site()[MUG]["label"] is None) and holds(pg, "document.querySelector('#pl-card h2').textContent === 'Cup'"))
    pg.click("#pl-forget")
    check("Forget it takes the thing off the page and offers to undo it", holds(pg, "([s]) => !document.querySelector(s) && !!document.getElementById('pl-undo')", arg=[tile(MUG)]) and MUG not in site())
    pg.click("#pl-undo")
    check("Undo brings it back as it was", holds(pg, "([s]) => !!document.querySelector(s) && !document.getElementById('pl-undo')", arg=[tile(MUG)]) and site()[MUG]["note"]["is"]["value"] == "Cup")
    pg.click(tile(MUG))
    pg.click("#pl-forget")
    pg.click(".pl-gone summary")
    pg.click(f"[data-gone='{MUG}'] .danger")
    check("one press of Delete for good deletes nothing", holds(pg, "document.querySelector('.pl-gone .danger').textContent === 'Sure?'") and [o["id"] for o in call("GET", f"/sites/{SITE}/objects")["forgotten"]] == [MUG])
    pg.click(f"[data-gone='{MUG}'] .danger")
    check("the second does", until(pg, lambda: call("GET", f"/sites/{SITE}/objects")["forgotten"] == []) and holds(pg, "!document.querySelector('.pl-gone')"))
    pg.context.close()

    # --- a robot with no place, and a place with nothing in it ------------------------------------------------------------------------------------
    pg = newpage()
    boot(pg, BASE + "/", "window.__mc && window.__mc.ready")
    pg.evaluate("location.hash = '#mission/fake-2/things'")
    check("a robot that is in no place says so", holds(pg, "document.querySelector('.pl-none')?.textContent.includes('is not in a place yet')"))
    EMPTY = call("POST", "/sites", {"name": "new", "kind": "room"})["site"]["id"]
    call("PUT", "/robots/fake-2/site", {"site": EMPTY})
    pg.reload()
    check("an empty place says what to do", holds(pg, "document.querySelector('.pl-none')?.textContent.includes('has not seen anything here yet')"))
    pg.context.close()

    # --- a phone ------------------------------------------------------------------------------------------------------------------------------------
    pg = newpage(400, 800)
    go_tile = tile(BALL)
    boot(pg, BASE + "/", "window.__mc && window.__mc.ready")
    pg.evaluate("location.hash = '#mission/fake-1/things'")
    wait(pg, "([s]) => !!document.querySelector(s)", arg=[go_tile])
    check("phone: no horizontal page scroll", pg.evaluate("document.documentElement.scrollWidth <= innerWidth"))
    pg.click(go_tile)
    box = pg.evaluate("(() => { const b = document.getElementById('pl-card').getBoundingClientRect(), s = document.getElementById('stop-robot').getBoundingClientRect(), t = document.elementFromPoint(s.x + s.width / 2, s.y + s.height / 2); return { left: b.left, right: b.right, stop: !!t.closest('#stop-robot') }; })()")
    check("phone: the card is on the screen and never over STOP", box["left"] >= 0 and box["right"] <= 400 and box["stop"], box)
    pg.context.close()
    browser.close()

check("no page error and no console error", not errors, errors)
mc.close()
srv.shutdown()
finish("test_page_objects")
