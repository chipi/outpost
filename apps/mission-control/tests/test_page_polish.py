"""Mission Control's page, what the screenshots of 2026-12-07 showed, each with the check that fails without its fix. In headless Chromium, as
test_page_gaps.py does it: the real server (a fake robot and a duck behind the fake adapter), the page driven by what a person does.

  1  no status glyph takes the colour-emoji presentation (the info glyph was U+2139, which Chromium draws as an emoji)
  2  the Observatory is named "Observatory" in the top bar, not by its old name
  3  a battery is a whole percent everywhere the page prints one (the fake at 98.7 % showed "98.7%")
  4  the Parts table never breaks a part's name mid-word (at 1440 and 390 px)
  5  the robot picker's text fits at 390 px; the area draft's two fields have visible labels; History and compare, with no versions, says so
  6  an alarm of no run (the battery rule's) shows no "s into the run" and no "(?)" detector; raised again, it is a second row

Runs in the viewer's environment (see test_page.py): make test-mission-control-pages"""

import atexit
import json
import os
import re
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

from common import check, finish, installation_file, robot_file
from pageboot import boot, open_robot, show_map

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import installation

tmp = Path(tempfile.mkdtemp(prefix="mc-page-polish-"))
atexit.register(shutil.rmtree, tmp, True)
# the duck with no version store: its robot file runs, so History and compare has no versions


class Obs(BaseHTTPRequestHandler):
    """A stand-in Observatory for the runs pane: two runs of the duck, none of anything else (test_robot_runs.py has the route's cases)."""
    def do_GET(self):
        q = {k: v[-1] for k, v in parse_qs(urlparse(self.path).query).items()}
        rows = [{"key": f"duck/apartment/r{i}", "title": "Goal run in the apartment", "kind": "goal-run", "scene": "apartment", "status": "ended",
                 "started_at_ns": i * 10**18, "length_s": 12.0, "verdict": "reached", "outcome": None} for i in (1, 2)] if q.get("robot") == "duck" else []
        data = json.dumps(rows).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


obs = ThreadingHTTPServer(("127.0.0.1", 0), Obs)
threading.Thread(target=obs.serve_forever, daemon=True).start()
OBS_URL = f"http://127.0.0.1:{obs.server_address[1]}"
os.environ[installation.ENV] = str(installation_file(tmp / "installation.json", {"duck": {"variant": "sim"}}, state=str(tmp / "inst-state"), observatory=OBS_URL))

mc = MissionControl([RobotConfig(robot_file("fake-1")), RobotConfig({"id": "duck-1", "robot": "duck", "variant": "sim", "adapter": {"type": "fake"}})],
                    state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()
for rid in ("fake-1", "duck-1"):
    mc.robots[rid].adapter.robot._moved_m = 2.6        # battery 100 - 0.5 * 2.6 = 98.7 %


def wait(page, js, timeout=8000, arg=None):
    page.wait_for_function(js, arg=arg, timeout=timeout, polling=30)


def holds(page, js, timeout=4000, arg=None):
    try:
        page.wait_for_function(js, arg=arg, timeout=timeout, polling=30)
        return True
    except Exception:
        return False


errors = []

with sync_playwright() as p:
    browser = launch(p)

    def newpage(width=1280, height=900):
        ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme="dark")
        pg = ctx.new_page()
        pg.set_default_timeout(8000)
        pg.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        pg.on("console", lambda m: errors.append("console: " + m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
        return pg

    def go(pg, hash_=""):
        boot(pg, BASE + "/" + hash_, "window.__mc && window.__mc.ready")

    # --- 1: no glyph is an emoji ------------------------------------------------------------------------------------------------------------------------------
    pg = newpage()
    go(pg)
    wait(pg, "!!document.getElementById('robot-fake-1')")
    emoji = pg.evaluate("""import('/lib/status.js').then((m) => m.STATUS.filter((s) => {
        const g = m.glyph(s); return /\\p{Extended_Pictographic}/u.test(g) && !g.endsWith('\\uFE0E'); }))""")
    check("1: no status glyph is drawn as a colour emoji (an emoji-capable code point needs the text selector U+FE0E after it)", emoji == [], emoji)
    pg.context.close()

    # --- 2: the Observatory's name ----------------------------------------------------------------------------------------------------------------------------
    # the link itself shows only behind the Observatory's origin (test_one_origin_page.py reads it there); the name is the shared brand's
    pg = newpage()
    go(pg)
    name = pg.evaluate("import('/lib/brand.js').then((m) => m.APPS.observatory.name)")
    check("2: the shared brand names the Observatory Observatory", name == "Observatory", name)
    check("2: no word on the page is the old name", not re.search(r"miniview", pg.evaluate("document.body.innerText"), re.I), pg.evaluate("document.body.innerText")[:200])
    pg.context.close()

    # --- 3: the battery is a whole percent ------------------------------------------------------------------------------------------------------------------
    pg = newpage()
    go(pg)
    wait(pg, "document.querySelector('#robot-duck-1')?.getAttribute('data-online') === 'true'")
    open_robot(pg, "duck-1", "details")          # a robot's card is in its details panel, open on the robot chosen
    wait(pg, "document.querySelector('[data-card=\"duck-1\"]')?.classList.contains('chosen')")
    card = pg.locator("#robot-duck-1 .kv").inner_text()
    check("3: the overview card prints the battery as a whole percent, the number and its unit apart (UXS-003, the mockup)", "battery 99 %" in card.replace("\n", " ") and "98.7" not in card, card)
    # the robot list's rows: a picture from the registration, else initials; only the chosen robot's row shows its details
    wait(pg, "(() => { const i = document.querySelector('#robot-duck-1 .thumb img'); return !!i && i.complete && i.naturalWidth > 0; })()")
    check("rows: the duck's row shows its registration's picture", True)
    with urllib.request.urlopen(BASE + "/api/v1/robots/duck-1/image", timeout=10) as r:
        check("rows: GET /robots/duck-1/image is the duck's PNG", r.status == 200 and r.headers.get("Content-Type", "").startswith("image/png") and r.read(8) == b"\x89PNG\r\n\x1a\n")
    try:
        urllib.request.urlopen(BASE + "/api/v1/robots/fake-1/image", timeout=10)
        check("rows: a robot with no picture is 404", False, "200")
    except urllib.error.HTTPError as e:
        check("rows: a robot with no picture is 404", e.code == 404, e.code)
    check("rows: the fake robot, with no picture, shows its initials", pg.locator("#robot-fake-1 .thumb.glyph").inner_text() == "FR",
          pg.locator("#robot-fake-1 .thumb").inner_text())
    check("rows: the robot not chosen shows no details", not pg.locator('[data-card="fake-1"] .rdetail').is_visible() and not pg.locator("#robot-fake-1 .kv").is_visible())
    check("rows: the chosen robot's row shows its environment, details and link", pg.locator('[data-card="duck-1"] .rdetail').is_visible() and pg.locator('#mc-links a[href="#robot/duck-1"]').is_visible())
    # the chosen robot's runs, from the Observatory: each by its title, newest first, a link to the run there, and a link to all of them
    open_robot(pg, "duck-1", "drives")
    wait(pg, "document.querySelectorAll('#rr-list a.rrun').length === 2")
    links = pg.evaluate("[...document.querySelectorAll('#rr-list a.rrun')].map((a) => [a.querySelector('.rt').textContent, a.getAttribute('href'), a.dataset.tone])")
    check("runs: the duck's runs, newest first, each by its title and a link to it in the Observatory", links == [
        ["Goal run in the apartment", f"{OBS_URL}/watch/duck/apartment/r2", "ok"], ["Goal run in the apartment", f"{OBS_URL}/watch/duck/apartment/r1", "ok"]], links)
    check("runs: the pane links all the robot's runs, the Observatory's list filtered to it", pg.get_attribute("#rr-all", "href") == f"{OBS_URL}/web/three/?robot=duck#scenes"
          and pg.locator("#rr-all").is_visible(), pg.get_attribute("#rr-all", "href"))
    open_robot(pg, "fake-1", "drives")
    wait(pg, "document.querySelectorAll('#rr-list li').length === 0 && /No runs/.test(document.getElementById('rr-why').textContent)")
    check("runs: a robot with no runs says so, and has no link to a list", pg.locator("#rr-all").is_hidden())
    open_robot(pg, "duck-1", "drives")
    wait(pg, "document.querySelector('[data-card=\"duck-1\"]')?.classList.contains('chosen') && document.querySelectorAll('#rr-list a.rrun').length === 2")
    open_robot(pg, "duck-1")
    show_map(pg)
    # the words box (RFC-0061 S4) stands over the map and names the robot; the goal pane (item 6): the limits and the name folded with what they hold said
    box = pg.locator("#say").bounding_box()
    asks, label = pg.get_attribute("#say", "aria-label"), pg.evaluate("window.__mc.S.robots.find((r) => r.id === 'duck-1').label")
    check("goal: the words box is a textarea beside the map, at least 44 px tall and wide enough for a sentence, asking what the chosen robot should do", pg.evaluate("document.getElementById('say').tagName") == "TEXTAREA"
          and box["height"] >= 44 and box["width"] >= 280 and box["x"] + box["width"] <= pg.locator("#mapcard").bounding_box()["x"] and asks == f"What should {label} do?", (box, asks, label))
    open_robot(pg, "duck-1", "drive")
    pg.click("#g-manual > summary")
    check("goal: 'Set it yourself' is folded under the plan, saying what it holds (UXS-003, the mockup), and Plan is the pane's primary",
          not pg.locator("#g-kind").is_visible() and pg.locator("#g-manual > summary").inner_text().replace("\n", " ").startswith("Set it yourself")
          and "point, area, object" in pg.locator("#g-manual-sum").inner_text() and "primary" in pg.get_attribute("#say-go", "class"))
    pg.click("#g-manual > summary")
    check("goal: the limits and the name are folded, and say what they hold", not pg.locator("#g-maxspeed").is_visible() and not pg.locator("#g-name").is_visible()
          and pg.locator("#g-limits-sum").inner_text() == "expect it to reach", pg.locator("#g-limits-sum").inner_text())
    pg.click("#g-limits > summary")
    pg.fill("#g-maxspeed", "0.2")
    pg.check(".g-must[value=fall]")
    check("goal: the limits' summary follows what is set", pg.locator("#g-limits-sum").inner_text() == "expect it to reach · must not fall · 0.2 m/s", pg.locator("#g-limits-sum").inner_text())
    pg.click("#g-save")
    wait(pg, "document.getElementById('g-savefold').open && document.activeElement === document.getElementById('g-name')")
    check("goal: Save with no name opens the name's fold and puts the cursor there", True)
    pg.uncheck(".g-must[value=fall]")
    pg.fill("#g-maxspeed", "")
    # the lower panels (step 7): folded until opened, each saying what it holds, and an opened one stays open on this browser
    # a panel opens its own folds on arrival, so this runs in a new page (a new browser profile), reading the folds in the details panel, which holds none of them
    pg.context.close()
    pg = newpage()
    go(pg)
    open_robot(pg, "duck-1", "details")
    folded = pg.evaluate("[...document.querySelectorAll('button.panelhead')].map((b) => [b.id, b.getAttribute('aria-expanded'), document.getElementById(b.getAttribute('aria-controls')).hidden])")
    check("folds: Library, Trained models, Training, Areas and objects and Events are folded", folded == [["library-head", "false", True], ["areas-head", "false", True], ["winners-head", "false", True], ["training-head", "false", True], ["log-head", "false", True]], folded)
    check("folds: each says what it holds while folded", pg.inner_text("#library-sum") == "0 goals" and pg.inner_text("#areas-sum") == "0 areas · 0 objects"
          and pg.inner_text("#log-sum").endswith("events"), [pg.inner_text(x) for x in ("#library-sum", "#areas-sum", "#log-sum")])
    open_robot(pg, "duck-1", "places")          # the places panel opens Areas and objects; one click shuts it, the next opens it
    pg.click("#areas-head")
    pg.click("#areas-head")
    check("folds: a click opens one", pg.locator("#area-draw").is_visible() and pg.get_attribute("#areas-head", "aria-expanded") == "true")
    pg.reload()
    wait(pg, "window.__mc && window.__mc.ready")
    open_robot(pg, "duck-1", "details")
    check("folds: an opened one is open again after a reload, the others folded", pg.get_attribute("#areas-head", "aria-expanded") == "true"
          and pg.get_attribute("#library-head", "aria-expanded") == "false")
    open_robot(pg, "duck-1", "details")
    wait(pg, "document.querySelector('[data-card=\"duck-1\"]')?.classList.contains('chosen')")
    pg.goto(BASE + "/#robot/duck-1")
    wait(pg, "!document.getElementById('robot-page').hidden && /battery/.test((document.querySelector('#rp-facts') || {}).textContent || '')")      # filled, not only present: CI read it empty
    facts = pg.locator("#rp-facts").inner_text()
    check("3: the robot page's facts line prints it as a whole percent", "battery 99%" in facts.replace("\n", " ") and "98.7" not in facts, facts)
    wait(pg, "!!document.querySelector('#readiness-checks [data-check=battery]')")
    rd = pg.locator("#readiness-checks [data-check=battery]").inner_text()
    check("3: the readiness check prints it as a whole percent", "99" in rd and "98.7" not in rd, rd)

    # --- 4: the Parts table keeps a name whole ---------------------------------------------------------------------------------------------------------------
    for w in (1440, 390):
        pg2 = newpage(w, 900)
        go(pg2, "#robot/duck-1/checks")
        wait(pg2, "document.querySelectorAll('#rp-parts [data-part]').length > 0")
        broken = pg2.evaluate("""[...document.querySelectorAll('#rp-parts td.k')].filter((td) => {
            const r = document.createRange(); r.selectNodeContents(td); return r.getClientRects().length > 1; }).map((td) => td.textContent)""")
        names = pg2.evaluate("[...document.querySelectorAll('#rp-parts td.k')].map((td) => td.textContent)")
        check(f"4: at {w} px every part name sits on one line (names: {names})", bool(names) and not broken, broken)
        pg2.context.close()
    pg.context.close()

    # --- 5a: the picker's text fits at 390 px ---------------------------------------------------------------------------------------------------------------
    pg = newpage(390, 844)
    go(pg, "#robot/duck-1")
    wait(pg, "!document.getElementById('robot-page').hidden && document.querySelectorAll('#rp-picker option').length > 1")
    # the bar's connection badge is wider while it says "connecting" (60 px of room for the picker against 103 px once live): the
    # check is of the settled bar, so it waits for live, else it measures whichever moment the stream opened in (CI, b44fda6)
    wait(pg, "document.getElementById('conn').textContent.trim() === 'live'")
    fit = pg.evaluate("""(() => { const s = document.getElementById('rp-picker'), cs = getComputedStyle(s), c = document.createElement('canvas').getContext('2d');
        c.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
        const t = s.selectedOptions[0].textContent, room = s.getBoundingClientRect().width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - 24;
        return { t, text: c.measureText(t).width, room }; })()""")
    check("5: the robot picker's selected text fits its box at 390 px", fit["text"] <= fit["room"], fit)
    unsettled = pg.evaluate("""(() => { const s = document.getElementById('rp-picker'), cs = getComputedStyle(s), c = document.createElement('canvas').getContext('2d');
        const conn = document.getElementById('conn'), was = conn.textContent; conn.textContent = 'reconnecting';
        c.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
        const t = s.selectedOptions[0].textContent, room = s.getBoundingClientRect().width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - 24;
        const out = { t, text: c.measureText(t).width, room, badge: document.getElementById('connbox').getBoundingClientRect().width,
                      said: document.getElementById('connbox').textContent.includes('reconnecting') };
        conn.textContent = was; return out; })()""")
    check("5: with the badge reconnecting, it shows its glyph only at 390 px, its word still read out, and the picker's text still fits",
          unsettled["text"] <= unsettled["room"] and unsettled["badge"] < 48 and unsettled["said"], unsettled)
    texts = pg.evaluate("""(() => { const S = window.__mc.S, was = S.robots[1].label; S.robots[1].label = S.robots[0].label; window.__mc.renderRobotPage();
        const t = [...document.querySelectorAll('#rp-picker option')].map((o) => o.textContent); S.robots[1].label = was; window.__mc.renderRobotPage(); return t; })()""")
    check("5: when two robots share a label, the picker tells them apart by id", len(texts) == 2 and texts[0] != texts[1] and all("(" in t for t in texts), texts)
    pg.context.close()

    # --- 5b: the area draft's fields have labels that stay visible ------------------------------------------------------------------------------------------
    pg = newpage()
    go(pg)
    wait(pg, "!!document.getElementById('robot-fake-1')")
    open_robot(pg, None, "places")
    pg.evaluate("document.getElementById('area-draft').hidden = false")
    lab = pg.evaluate("""['area-name', 'area-type'].map((id) => { const l = document.querySelector(`label[for=${id}]`) || document.getElementById(id).closest('label');
        return l && l.getBoundingClientRect().width > 0 ? l.textContent.trim().replace(/\\s+/g, ' ').slice(0, 30) : null; })""")
    check("5: the area draft's name and type fields each have a visible label", all(lab) and lab[0] != lab[1], lab)
    pg.context.close()

    # --- 5c: History and compare with no versions says so ----------------------------------------------------------------------------------------------------
    pg = newpage()
    go(pg, "#robot/duck-1/settings")
    wait(pg, "!!document.querySelector('#st-blocks [data-block]')")
    pg.click("#st-history-open")
    pg.locator("#st-history").wait_for()
    cmp_ = pg.evaluate("""({ a: [...document.querySelectorAll('#st-diff-a option')].map((o) => o.textContent), b: [...document.querySelectorAll('#st-diff-b option')].map((o) => o.textContent),
        dis: document.getElementById('st-diff-a').disabled && document.getElementById('st-diff-b').disabled, out: document.getElementById('st-diff-out').textContent })""")
    check("5: with no versions the Compare selects say so and are disabled, and the area under them says why",
          cmp_["dis"] and len(cmp_["a"]) == 1 and "no versions" in cmp_["a"][0] and len(cmp_["b"]) == 1 and "no versions" in cmp_["b"][0] and "two versions" in cmp_["out"], cmp_)
    pg.context.close()

    # --- 6: an alarm of no run (the battery rule's) -----------------------------------------------------------------------------------------------------------
    # as battery.py raises it: no run, so no `t` (the run's clock) and no detector; raised again 30 s later while low, a second row
    pg = newpage()
    go(pg)
    wait(pg, "document.getElementById('conn').textContent === 'live'")
    low = {"anomaly": "low_battery", "severity": "major", "source": "robot", "module": "fake", "summary": "the battery is at 15 %", "values": {"battery_pct": 15}}
    mc.bus.emit("anomaly", robot="fake-1", goal_run=None, watch=None, anomaly=low)
    wait(pg, "!document.getElementById('alarm').hidden")
    pg.click("#alarm")
    wait(pg, "!!document.querySelector('#alarm-insp h3')")
    insp = pg.locator("#alarm-insp").inner_text()
    check("6: an alarm of no run says no time into a run, and no '(?)' for a detector it does not have", "into the run" not in insp and "(?)" not in insp and "robot: fake" in insp, insp)
    mc.bus.emit("anomaly", robot="fake-1", goal_run=None, watch=None, anomaly=low)
    check("6: raised again, it is a second row (the event's own time tells the two apart)",
          holds(pg, "[...document.querySelectorAll('#alarm-list button .what')].filter((e) => e.textContent.includes('low_battery')).length === 2"),
          pg.evaluate("[...document.querySelectorAll('#alarm-list button .what')].map((e) => e.textContent)"))
    pg.context.close()

    # --- 7: the app switcher in the top bar ---------------------------------------------------------------------------------------------------------------
    # the Observatory's address comes from the installation through GET /robots, so the switcher has it with no robot open; STOP never moves for it
    pg = newpage(1440, 900)
    boot(pg, BASE + "/", "window.__mc && window.__mc.ready && !!document.querySelector('.ui-switcher')")
    wait(pg, "!!window.__mc.S.observatory")
    sw = pg.evaluate("[...document.querySelectorAll('header .ui-switcher a')].map((a) => [a.textContent, a.getAttribute('href'), a.getAttribute('aria-current'), a.getAttribute('aria-disabled')])")
    check("7: the switcher lists the three apps with the page's own current; the Observatory's and the Workshop's links come from the installation's address, none disabled",
          sw == [["Observatory", OBS_URL + "/", None, None], ["Mission Control", "/", "page", None], ["Workshop", OBS_URL + "/workshop/", None, None]], sw)
    geo = lambda: pg.evaluate("""() => { const g = (id) => { const r = document.getElementById(id).getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; };
        const hit = (id) => { const b = document.getElementById(id), r = b.getBoundingClientRect(), e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return e === b || b.contains(e); };
        const h = document.querySelector('header.top').getBoundingClientRect();
        return {stop: g('stop-robot'), all: g('stop-all'), bar: [Math.round(h.top), Math.round(h.height)], hit: hit('stop-robot') && hit('stop-all'),
                compact: document.querySelector('.ui-switcher').hasAttribute('data-compact'), vw: innerWidth,
                fits: document.querySelector('header.top').scrollWidth <= document.querySelector('header.top').clientWidth}; }""")
    boot(pg, BASE + "/#robot/duck-1", "window.__mc && window.__mc.ready && !document.getElementById('robot-page').hidden")
    wait(pg, "document.getElementById('stop-robot').textContent === 'STOP Microduck'")
    settle = lambda: pg.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    settle()
    wide = geo()
    pg.set_viewport_size({"width": 1100, "height": 900})
    settle()
    tight = geo()
    inside = lambda g: g["stop"][0] + g["stop"][2] <= g["vw"] and g["all"][0] + g["all"][2] <= g["stop"][0] and g["stop"][2] > 0
    # at 13 px (UXS-003) the bar fits at 1100 px with the switcher whole; when it does not fit the switcher gives way first (brand.js), so the rule held here
    # is that STOP is whole and nothing overflows, not that the switcher collapsed
    check("7: on a robot page at 1100 px STOP and STOP ALL are on the first row of the bar, in the viewport, uncovered, and as wide as at 1440 px; the bar does not overflow",
          inside(tight) and tight["hit"] and tight["stop"][1] < tight["bar"][0] + tight["bar"][1] and tight["stop"][2] == wide["stop"][2] and tight["all"][2] == wide["all"][2]
          and tight["fits"], [wide, tight])
    check("7: the bar stays one row there (its height is the same as at 1440 px)", tight["bar"][1] == wide["bar"][1], [wide["bar"], tight["bar"]])
    pg.set_viewport_size({"width": 600, "height": 900})
    boot(pg, BASE + "/", "window.__mc && window.__mc.ready && !!document.querySelector('.ui-switcher')")
    wait(pg, "document.querySelector('.ui-switcher').hasAttribute('data-compact')")
    pg.click(".ui-switcher-toggle")
    menu = pg.evaluate("[...document.querySelectorAll('.ui-switcher li a')].map((a) => a.getBoundingClientRect().width > 0)")
    pg.keyboard.press("Escape")
    check("7: under 720 px the switcher is a button that opens the three links; Escape closes it",
          menu == [True, True, True] and not pg.evaluate("document.querySelector('.ui-switcher').hasAttribute('data-open')"), menu)
    pg.context.close()
    browser.close()

check("no script error and no console error in the whole session", not errors, errors[:5])
finish("test_page_polish")
