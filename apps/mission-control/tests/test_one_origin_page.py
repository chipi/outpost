"""One origin (RFC-0024 step 3, phase 5 item 4c unit C1) in headless Chromium: Mission Control's page, API and event stream through the Observatory's
address (/control/), beside the Observatory's own page. The real two servers, the Observatory told where Mission Control is (OBSERVATORY_CONTROL);
Mission Control asks for a token on actions only (question 4). What is checked: the page loads from /control/ with its relative addresses (style, scripts,
API, the body's script), its live stream comes through, STOP works with no token, an action asks for one and works with it, the body mounts, the
Observatory's 3D page loads from the same address, and neither page logs an error or fails a request.

The whole stack is behind a prefix-stripping proxy at /lab/ (the operator's rule of 2026-12-16: every web path is relative, so an app works under any
mount): a request outside /lab/ is a 404 the proxy lists, and none may be made. Mission Control alone is also put at /mc/ and its page loaded there.

Runs in the viewer's environment (see test_page.py): make test-mission-control-pages"""

import atexit
import hashlib
import json
import os
import shutil
import struct
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import DUCK_REGISTRATION, FAKE_FILE, check, copy_checks, finish, installation_file
from pageboot import boot
from prefix_proxy import PrefixProxy

from observatory.server import make_server
from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import installation, modelrecord
from runfile.profile import merge_variant
from runfile.profilestore import Store as ProfileStore
from runfile.catalog import Catalog

tmp = Path(tempfile.mkdtemp(prefix="mc-one-origin-"))
atexit.register(shutil.rmtree, tmp, True)
SHOTS = Path(os.environ.get("MISSION_CONTROL_SHOTS", Path.home() / ".cache" / "robotics-lab-tests"))
SHOTS.mkdir(parents=True, exist_ok=True)


END = """() => { const at = (q) => { const r = document.querySelector('.ui-topbar ' + q).getBoundingClientRect(); return [Math.round(innerWidth - r.right), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; };
  const s = document.querySelector('.ui-topbar .stops'); return {commands: at('.ui-cmd'), theme: at('[data-slot=theme] button'), stop: s && Math.round(innerWidth - s.getBoundingClientRect().right)}; }"""   # where the bar ends


def box_stl(sx, sy, sz) -> bytes:
    v = [(x, y, z) for x in (-sx / 2, sx / 2) for y in (-sy / 2, sy / 2) for z in (0.0, sz)]
    faces = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    out = bytearray(80) + struct.pack("<I", len(faces))
    for f in faces:
        out += struct.pack("<3f", 0, 0, 0) + b"".join(struct.pack("<3f", *v[i]) for i in f) + struct.pack("<H", 0)
    return bytes(out)


reg = tmp / "duck-folder"
(reg / "meshes").mkdir(parents=True)
shutil.copy(DUCK_REGISTRATION, reg / "registration.json")
copy_checks(DUCK_REGISTRATION, reg)
shutil.copy(DUCK_REGISTRATION.parent / "profile.json", reg / "profile.json")
(reg / "robot.urdf").write_text("""<robot name="standin">
  <link name="trunk"><visual><geometry><mesh filename="meshes/trunk.stl"/></geometry></visual></link>
  <link name="thigh"><visual><geometry><mesh filename="meshes/thigh.stl"/></geometry></visual></link>
  <joint name="left_hip_pitch" type="revolute"><parent link="trunk"/><child link="thigh"/><origin xyz="0 0 0.1" rpy="0 0 0"/><axis xyz="0 1 0"/>
    <limit lower="-1.5" upper="1.5"/></joint>
</robot>""")
(reg / "robot.json").write_text('{"label": "Stand-in", "stand_z": 0.05}')
(reg / "meshes" / "trunk.stl").write_bytes(box_stl(0.12, 0.12, 0.1))
(reg / "meshes" / "thigh.stl").write_bytes(box_stl(0.03, 0.03, 0.15))
os.environ[installation.ENV] = str(installation_file(tmp / "installation.json", {"duck": {"variant": "sim", "registration": str(reg / "registration.json"), "profile": str(tmp / "inst-state" / "profiles" / "duck")}}, state=str(tmp / "inst-state"), models=str(tmp / "models")))
(tmp / "models").mkdir()

STORE = ProfileStore(tmp / "inst-state" / "profiles")
STORE.seed("duck", reg / "profile.json")
mc = MissionControl([RobotConfig({"id": "duck-1", "robot": "duck", "variant": "sim", "adapter": {"type": "fake"}}), RobotConfig(FAKE_FILE)], state_dir=tmp / "state")
_, TOKEN = mc.tokens.create("page")
_, APPROVER = mc.tokens.create_approver("operator")
control = serve(mc, "127.0.0.1", 0, require_tokens="actions")
threading.Thread(target=control.serve_forever, daemon=True).start()
mc.start()
os.environ["OBSERVATORY_CONTROL"] = f"http://127.0.0.1:{control.server_address[1]}"
cat = Catalog(tmp / "data", index=tmp / "index.sqlite")
obs = make_server(cat, "127.0.0.1", 0, follow=False)
threading.Thread(target=obs.serve_forever, daemon=True).start()
proxy = PrefixProxy(f"http://127.0.0.1:{obs.server_address[1]}", "/lab")
alone = PrefixProxy(os.environ["OBSERVATORY_CONTROL"], "/mc")
BASE = proxy.base


def raw(method, path, body=None, token=None):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(), method=method,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


# --- the API through the Observatory's address, token for actions only ------------------------------------------------
st, b = raw("GET", "/control/api/v1/robots")
check("a read through /control needs no token", st == 200 and {r["id"] for r in b["robots"]} == {"duck-1", "fake-1"}, (st, b))
st, b = raw("POST", "/control/api/v1/robots/fake-1/lock", {})
check("an action through /control needs one: 401, Mission Control's own error", st == 401 and b["error"]["code"] == "unauthorized", (st, b))
st, b = raw("POST", "/control/api/v1/robots/fake-1/lock", {}, token=TOKEN)
check("with the token it works, and the lease is the token's client's", st == 200 and mc.get_robot("fake-1")["lock"]["holder"] == "page", (st, b))
raw("DELETE", "/control/api/v1/robots/fake-1/lock", {"session": b["lock"]["session"]}, token=TOKEN)
check("STOP needs none", raw("POST", "/control/api/v1/stop")[0] == 200)
check("the Observatory's own API stays its own: /api/v1/health there is the catalog's, /control/api/v1/health Mission Control's",
      "runs" in raw("GET", "/api/v1/health")[1] and raw("GET", "/control/api/v1/health")[1].get("service") == "mission-control")

# a trained model for the duck, and the project whose winner it is, as the Workshop answers it (invented numbers)
SHA = hashlib.sha256(b"a trained model").hexdigest()
RULES = json.loads((reg / "profile.json").read_text())
PROJECT = {"id": "p-duck", "title": "The duck finds a way round", "kind": "policy", "robot": "duck", "baseline": {"used": "Today's rules"}, "conclusion": {"outcome": "winner", "winner": "a2", "reason": "It passes more rooms and touches nothing."},
           "attempts": [{"id": "a1", "label": "First", "refs": [], "scores": []}, {"id": "a2", "label": "Wider turns", "refs": [{"type": "model", "id": SHA}],
                         "scores": [{"set": "rooms", "passes": 34, "scenes": 40, "runs_per_scene": 1, "contacts": 0}]}],
           "baseline_scores": [{"set": "rooms", "passes": 22, "scenes": 40, "runs_per_scene": 1, "contacts": 3}],
           "decisions": [{"set": "rooms", "attempt": "a2", "verdict": "better", "words": "Better than what is used today: 34 of 40 against 22.", "p": 0.002, "level": 0.05}]}


def bring_model():
    (tmp / "models" / f"{SHA}.onnx").write_bytes(b"a trained model")
    modelrecord.record_path(tmp / "models", SHA).write_text(json.dumps(modelrecord.for_model(SHA, "duck", "local_controller", "Mjlab-Nav-MicroDuck", 0.02, 0.12)))
    sim = {**RULES["variants"]["sim"], "plugins": {**merge_variant(RULES, "sim")["plugins"], "local_controller": f"learned@{SHA[:8]}"},
           "models": {"local_controller": {"sha256": SHA, "options": {"lateral": False, "floor": False, "pivot": False}}}}
    n = max(STORE.versions("duck")) + 1
    STORE.path("duck", n).write_text(json.dumps({**RULES, "variants": {**RULES["variants"], "sim": sim}}))
    return STORE, n


errors, requests = [], []
with sync_playwright() as p:
    browser = launch(p)
    ctx = browser.new_context(viewport={"width": 390, "height": 800}, color_scheme="dark")
    page = ctx.new_page()
    page.set_default_timeout(8000)
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.on("console", lambda m: errors.append("console: " + m.text) if m.type in ("error", "warning") and "GL Driver Message" not in m.text else None)
    page.on("response", lambda r: errors.append(f"http {r.status}: {r.url}") if r.status >= 400 else None)
    page.on("requestfailed", lambda r: errors.append(f"failed: {r.url}") if "/events" not in r.url else None)
    page.on("request", lambda r: requests.append(r.url))

    def wait(js, timeout=8000):
        try:
            page.wait_for_function(js, timeout=timeout)
        except Exception:
            check(f"waited for {js[:90]}", False, "timed out")

    try:
        boot(page, BASE + "/control/", "window.__mc && window.__mc.ready")
        wait("document.querySelector('#robot-fake-1')?.getAttribute('data-online') === 'true'")
        check("Mission Control's page loads from the Observatory's address, its robots live over the stream that came through the proxy",
              page.url == BASE + "/control/" and page.locator("#robot-fake-1").get_attribute("data-online") == "true", page.url)
        check("its style and scripts came from /control/web/ and the library from /control/lib/ (the Observatory forwards it to Mission Control's own)",
              BASE + "/control/web/app.js" in requests and BASE + "/control/web/style.css" in requests and BASE + "/control/lib/tokens.css" in requests
              and BASE + "/control/api/v1/events" in "".join(u.split("?")[0] for u in requests), [u for u in requests if "control" in u][:6])
        links = page.evaluate("""() => ({brand: document.querySelector('header [data-slot=brand] a.ui-brand')?.getAttribute('href'),
            nav: [...document.querySelectorAll('header .ui-switcher a')].map((a) => [a.textContent, a.getAttribute('href'), a.getAttribute('aria-current')])})""")
        check("behind the Observatory the brand link goes to its /control/ and the app switcher's links to the three apps, all under the prefix, this one current",
              links["brand"] == "/lab/control/" and links["nav"] == [["Observatory", "/lab/", None], ["Mission Control", "/lab/control/", "page"], ["Workshop", "/lab/workshop/", None]], links)
        check("the tokens of the one library reached the page (a coloured background, not the browser's white)",
              page.evaluate("getComputedStyle(document.body).backgroundColor") != "rgba(0, 0, 0, 0)")
        page.click("#stop-all")
        page.wait_for_timeout(300)
        check("STOP ALL works with no token, and asks for none", page.locator("#tokenbox").is_hidden())
        refused = page.evaluate("api('POST', '/robots/fake-1/lock', {}).then(() => 'worked', (e) => e.code)")
        check("an action with no token is refused and the page asks for the token", refused == "unauthorized" and page.locator("#token").is_visible(), refused)
        errors[:] = [e for e in errors if "401" not in e]       # the refusal is what was asked for: the browser logs it as a failed resource
        page.fill("#token", TOKEN)
        page.click("#token-set")
        worked = page.evaluate("api('POST', '/robots/fake-1/lock', {}).then((j) => j.ok, (e) => e.code)")
        check("with the token entered the action works", worked is True and page.locator("#tokenbox").is_hidden(), worked)

        boot(page, BASE + "/control/#robot/duck-1/body", "!document.getElementById('robot-page').hidden && !!window.__mc.body", timeout=20000)
        wait("window.__mc.body?.state()?.drawn === 2", 20000)
        check("the robot page's body mounts under /control/: its script, the description and the meshes through the proxy, two parts drawn",
              page.locator("#rp-body canvas").count() == 1 and BASE + "/control/web/bodyview.js" in requests
              and any("/control/api/v1/robots/duck-1/meshes/" in u for u in requests), [u for u in requests if "mesh" in u or "bodyview" in u][:4])
        page.screenshot(path=str(SHOTS / "mc-one-origin-control.png"), full_page=True)

        # --- a project's winner is put on the simulated duck, and taken off again (RFC-0059 step P4)
        served = {"project": PROJECT}
        OWN = f"http://127.0.0.1:{obs.server_address[1]}"      # the Observatory's own address: the press is taken from its page only, and the /lab/ proxy above rewrites the Host
        page.route("**/workshop/api/v1/projects/*", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(served["project"])))
        offer = lambda: page.inner_text("#winner-offer")      # noqa: E731
        def opened(attempt="a2"):
            page.goto("about:blank")
            boot(page, OWN + f"/control/#model/p-duck/{attempt}", "window.__mc && window.__mc.ready")
            wait("document.querySelector('#winner-offer .tr-top')")
        opened()
        check("a project's link opens the panel at its winner: the project, both results in words and numbers, and the Workshop's sentence", page.is_visible("#winners-body") and all(x in offer() for x in
              (PROJECT["title"], "Wider turns", "34 of 40", "22 of 40", "touched nothing", "touched something 3 times", "Better than today", PROJECT["decisions"][0]["words"])), offer())
        check("with the model not on this machine it says how to bring it in, and there is nothing to press", page.is_visible("[data-winner-need=duck-1]") and SHA in offer() and page.locator("[data-action=promote]").count() == 0, offer())
        store, version = bring_model()
        page.click("[data-action=winners-again]")
        wait("document.querySelector('[data-winner-put=duck-1]')")
        check("once it is there the same page offers the press, says what the duck runs now, and the reason is the project's", "runs its rules now" in offer() and page.input_value("#wnr-duck-1") == PROJECT["conclusion"]["reason"], offer())
        page.screenshot(path=str(SHOTS / "mc-winner-offer-phone.png"), full_page=True)
        errors[:] = []
        page.click("[data-action=promote]")
        check("with no approval token nothing is sent and the page asks for it", "Enter your approval token first" in offer() and store.current("duck") == 1 and errors == [], offer()[-200:])
        page.fill("#wnk-duck-1", TOKEN)
        page.click("[data-action=promote]")
        wait("document.querySelector('[data-winner-refused]')?.textContent.includes('only an approval token')")
        check("an ordinary token is refused in words, is not kept in the field, and the duck keeps its rules", page.input_value("#wnk-duck-1") == "" and store.current("duck") == 1, offer()[-200:])
        errors[:] = [e for e in errors if "403" not in e]       # the refusal is what was asked for
        page.fill("#wnr-duck-1", "It goes round what the rules stop at")
        page.fill("#wnk-duck-1", APPROVER)
        page.click("[data-action=promote]")
        page.wait_for_function("document.querySelector('[data-winner-on=duck-1], [data-winner-refused]')")
        check("the approval token is taken: nothing is refused", page.locator("[data-winner-refused]").count() == 0, page.locator("[data-winner-refused]").all_inner_texts())
        wait("document.querySelector('[data-winner-on=duck-1]')")
        rec = raw("GET", "/control/api/v1/robots/duck-1/promotions")[1]["promotions"][0]
        check("the press puts it on: the version is current, and the record has the token's name, the reason as typed, the project, the attempt and the numbers shown", store.current("duck") == version and rec["client"] == "operator"
              and rec["reason"] == "It goes round what the rules stop at" and (rec["project"], rec["attempt"]) == ("p-duck", "a2") and (rec["comparison"]["passes"], rec["comparison"]["baseline_passes"], rec["comparison"]["contacts"]) == (34, 22, 0), rec)
        card = page.locator("[data-winner-robot=duck-1]")
        check("the robot's own card says a trained model is on it, since when and why", "Trained model" in card.inner_text() and "It goes round" in card.inner_text(), card.inner_text())
        check("the approver token is in no storage and no address", page.evaluate("(t) => !JSON.stringify([{...localStorage}, {...sessionStorage}]).includes(t)", APPROVER) and not any(APPROVER in u for u in requests) and APPROVER not in page.url)
        wide = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
        check("nothing goes past the side on a phone", wide[0] <= wide[1], wide)
        page.screenshot(path=str(SHOTS / "mc-winner-on-phone.png"), full_page=True)
        page.click("[data-winner-back=duck-1] button")
        check("going back needs a reason first", store.current("duck") == version and "Say why" in page.inner_text("#toast"), page.inner_text("#toast"))
        page.fill("#wnb-duck-1", "It hesitates at doors")
        page.click("[data-winner-back=duck-1] button")
        page.wait_for_selector("#token", state="visible")
        check("this server wants its access token for an action, so the page asks for it, and what was typed stays", store.current("duck") == version and page.input_value("#wnb-duck-1") == "It hesitates at doors", page.input_value("#wnb-duck-1"))
        errors[:] = [e for e in errors if "401" not in e]
        page.fill("#token", TOKEN)
        page.click("#token-set")
        page.wait_for_selector("#tokenbox", state="hidden")
        page.click("[data-winner-back=duck-1] button")
        wait("document.querySelector('[data-winner-robot=duck-1]')?.dataset.model === ''")
        check("one press and the duck runs its rules again, with both steps in its history", store.current("duck") == 1 and [x["kind"] for x in raw("GET", "/control/api/v1/robots/duck-1/promotions")[1]["promotions"]] == ["back", "promote"], store.current("duck"))
        page.click("[data-winner-history=duck-1] summary")
        check("the history says who, why and the numbers", all(x in card.inner_text() for x in ("Went back", "It hesitates at doors", "34 of 40 passed on rooms, against 22")), card.inner_text())
        page.set_viewport_size({"width": 1280, "height": 900})
        page.screenshot(path=str(SHOTS / "mc-winner-desktop.png"), full_page=True)
        page.set_viewport_size({"width": 390, "height": 800})
        page.evaluate("location.hash = '#model/p-duck/a1'")
        wait("document.querySelector('#winner-offer')?.dataset.attempt === 'a1' && !!document.querySelector('#winner-offer .tr-top')")
        check("a link followed on the open page changes the card", "not a1" in offer(), offer())
        for why, attempt, over in (("not the winner", "a1", {}), ("not finished", "a2", {"conclusion": None}), ("no deciding result", "a2", {"decisions": []}), ("no model named", "a2", {"attempts": [PROJECT["attempts"][0], {**PROJECT["attempts"][1], "refs": []}]})):
            served["project"] = {**PROJECT, **over}
            opened(attempt)
            check(f"must fail: a link to an attempt that is {why} says why, and there is nothing to press", page.is_visible("#winner-offer [data-winner-why]") and page.locator("[data-action=promote]").count() == 0, offer())
        served["project"] = PROJECT
        page.goto("about:blank")
        boot(page, BASE + "/control/#model/p-duck/a2", "window.__mc && window.__mc.ready")
        wait("document.querySelector('[data-winner-put=duck-1]')")
        errors[:] = []
        page.fill("#wnk-duck-1", APPROVER)
        page.click("[data-action=promote]")
        wait("document.querySelector('[data-winner-refused]')")
        said = page.inner_text("[data-winner-refused]")
        check("must fail: from an address that is not the Observatory's own the press is refused in words that do not blame the token, and the duck keeps its rules", "own page" in said and "Enter it again" not in said and store.current("duck") == 1, said)
        errors[:] = [e for e in errors if "403" not in e]
        page.unroute("**/workshop/api/v1/projects/*")

        was = page.viewport_size
        for width, edge, size in ((1440, 16, 32), (390, 12, 44)):
            page.set_viewport_size({"width": width, "height": 900})
            boot(page, BASE + "/control/", "window.__mc && window.__mc.ready")
            here = page.evaluate(END)
            page.evaluate("document.fonts.ready.then(() => null)")        # left while a font is still on its way, that request would be cut short
            page.goto(BASE + "/web/three/")
            page.wait_for_load_state("networkidle")
            there = page.evaluate(END)
            right = lambda bar: [[bar[k][0], *bar[k][2:]] for k in ("commands", "theme")]
            check(f"at {width} px the bar ends the same in both apps: Commands, then the theme, {size} px tall and {edge} px from the edge", right(here) == right(there) and right(here)[1] == [edge, size, size], (here, there))
            check(f"at {width} px only Mission Control has STOP: before them on a desktop, at the bottom of a phone", there["stop"] is None and (here["stop"] > here["commands"][0] + here["commands"][2] if width > 700 else here["stop"] == 0), (here, there))
        page.set_viewport_size(was)
        page.goto(BASE + "/web/three/")
        page.wait_for_load_state("networkidle")
        check("the Observatory's own page loads from the same address", page.url.startswith(BASE + "/web/three/") and page.title().strip() != "", (page.url, page.title()))
        left = [e for e in errors if not (e.startswith("failed:") and e.endswith(".woff2"))]      # a font still loading when the page went on is cut short, not failed; one that is missing is an `http 404`
        check("no script error, no console error and no failed request, on either page", left == [], left)
        page.screenshot(path=str(SHOTS / "mc-one-origin-observatory.png"))
        boot(page, BASE + "/control", "window.__mc && window.__mc.ready")
        check("/control with no slash lands on the page at /control/", page.url == BASE + "/control/", page.url)

        boot(page, alone.base + "/", "window.__mc && window.__mc.ready")
        wait("document.querySelector('#robot-fake-1')?.getAttribute('data-online') === 'true'")
        own = page.evaluate("""() => ({brand: document.querySelector('header [data-slot=brand] a.ui-brand')?.getAttribute('href'),
            nav: [...document.querySelectorAll('header [data-slot=nav] a')].map((a) => a.textContent)})""")
        check("Mission Control on its own under /mc/: its page, library and stream by their own mount, its brand link its own root, no Observatory link in its nav",
              own["brand"] == "/mc/" and "Observatory" not in own["nav"] and alone.base + "/lib/tokens.css" in requests, own)
        check("no request left either mount (a path that assumes the root)", proxy.escaped == [] and alone.escaped == [], (proxy.escaped[:6], alone.escaped[:6]))
        later = [e for e in errors if not (e.startswith("failed:") and e.endswith(".woff2"))]      # a font still loading when the page went on is cut short, not failed (the first check, before the move, has none)
        check("no script error, no console error and no failed request on any page of either mount", later == [], later)
    finally:
        browser.close()

obs.shutdown()
control.shutdown()
mc.close()
finish("test_one_origin_page")
