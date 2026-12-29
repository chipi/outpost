"""The home page's labels and folds in the instrument look (UXS-003 section 3, DESIGN.md): section labels in sentence case with no letter-spacing,
the two lists of runs named for what they are, one fold control for every fold, the robot's link a button without a glyph arrow, and on a phone the
robot page's back chevron."""

import atexit
import os
import shutil
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import check, finish, installation_file
from pageboot import boot, open_robot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import installation
from runfile.profilestore import Store

tmp = Path(tempfile.mkdtemp(prefix="mc-labels-page-"))
atexit.register(shutil.rmtree, tmp, True)
STATE = tmp / "inst-state"
Store(STATE / "profiles").seed("duck", Path(__file__).resolve().parents[3] / "robots" / "duck" / "profile.json")
inst = tmp / "installation.json"
installation_file(inst, {"duck": {"variant": "sim", "profile": str(STATE / "profiles" / "duck")}}, state=str(STATE))
os.environ[installation.ENV] = str(inst)

mc = MissionControl([RobotConfig({"id": "duck-1", "robot": "duck", "variant": "sim", "adapter": {"type": "fake"}})], state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
mc.start()

READY = "window.__mc && window.__mc.ready"
errors = []

with sync_playwright() as p:
    browser = launch(p)
    for view, size in (("phone 390x844", {"width": 390, "height": 844}), ("desktop 1440x900", {"width": 1440, "height": 900})):
        ctx = browser.new_context(viewport=size, color_scheme="dark")
        page = ctx.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        boot(page, BASE + "/", READY)

        labels = []
        for panel in ("drive", "drives", "places", "details"):
            open_robot(page, "duck-1", panel)
            labels += page.evaluate("""[...document.querySelectorAll('main h2')].filter((h) => h.offsetParent).map((h) => {
                const s = getComputedStyle(h); return [h.textContent.trim(), s.textTransform, s.letterSpacing]; })""")
        check(f"{view}: every section label is untransformed and unspaced", labels and all(t == "none" and ls in ("normal", "0px") for _, t, ls in labels), labels)
        check(f"{view}: labels are written in sentence case", all(t != t.upper() for t, _, _ in labels), labels)
        names = [t for t, _, _ in labels]
        check(f"{view}: the two lists of runs say what they are", "Runs in the Observatory" in " ".join(names) and "Goals run from here" in names, names)

        heads = page.evaluate("""[...document.querySelectorAll('.t th, .shead, .bhead')].map((e) => getComputedStyle(e).textTransform)""")
        check(f"{view}: table, section-head and block heads are untransformed", all(t == "none" for t in heads), heads)

        folds = page.evaluate("""[...document.querySelectorAll('main details > summary')].map((s) => [s.parentElement.id || s.textContent.trim(),
            !!s.querySelector('svg.chev'), getComputedStyle(s).listStyleType, getComputedStyle(s).display])""")
        imp = [f for f in folds if f[0] == "map-import"]
        check(f"{view}: Import a map is a fold with the shared chevron and no native marker", imp and imp[0][1] and imp[0][2] == "none" and imp[0][3] == "flex", imp)
        check(f"{view}: every page fold draws the shared chevron", all(f[1] for f in folds if f[0] in ("map-import", "map-more", "g-manual", "g-limits", "g-savefold")), folds)

        link = page.locator('#mc-links a', has_text="Its page")
        check(f"{view}: the robot's link is a row without a glyph arrow", link.count() == 1 and "→" not in link.inner_text()
              and link.evaluate("(a) => getComputedStyle(a).textDecorationLine") == "none" and "mc-row" in (link.get_attribute("class") or ""), link.inner_text())

        boot(page, BASE + "/#robot/duck-1", READY + " && !document.getElementById('robot-page').hidden")
        back = page.locator("#rp-back")
        if size["width"] == 390:
            box = back.bounding_box()
            check(f"{view}: the robot page has a back chevron, 44 px, to the robot list", back.is_visible() and box and box["width"] >= 44 and box["height"] >= 44
                  and back.get_attribute("href") == "#" and back.evaluate("(a) => getComputedStyle(a, '::before').content") == '"‹"', box)
            check(f"{view}: no online pill on a phone", page.locator("#p-online").is_hidden())
            back.click()
            page.wait_for_function("location.hash === '' || location.hash === '#'")
            page.wait_for_function("document.getElementById('robot-page').hidden")
            check(f"{view}: the back chevron returns to the robot list", page.locator("#fleet-list").is_visible(), page.url)
        ctx.close()
    browser.close()

check("no page errors", not errors, errors)
srv.shutdown()
finish("labels page")
