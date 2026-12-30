"""The camera panel on the robot's page (VIEWER-PLATFORM-PLAN step 6, ADR-0042 decision 5), in headless Chromium: the sensor viewer, view only, for a reader the
host service's status names (a fake host service over HTTP, as test_environments_page.py has it). No reader and no simulator is started here: the reader's address is a
WebSocket the page's browser is handed a stand-in for (Playwright's `route_web_socket`), so what the viewer sends is read, not guessed.

What it checks: no reader, an unchanged page (no panel); a reader, a closed panel, and the viewer, three.js and the reader's address untouched until the panel is opened;
open, the viewer mounts view only (no control or recordings address in any answer, the page's data or its markup; nothing sent to a control seam); a contract other than 1
says why and draws nothing; a page that is not on loopback says the view is available on this machine only.

Runs in the viewer's environment (see test_page.py): make test-mission-control-pages"""

import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]

from playwright.sync_api import sync_playwright

from common import Clock, check, finish, robot_file
from pageboot import boot

from observatory.shots import launch
from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.environments import Environments, robot_configs
from mission_control.robots import RobotConfig
from runfile import installation

tmp = Path(tempfile.mkdtemp(prefix="campage-"))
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
WS, CONTROL, RECORDINGS, RECDIR = "ws://127.0.0.1:41701", "127.0.0.1:41702", "http://127.0.0.1:41703/", "/state/host/nxt-mujoco/reader/recordings"
DEVICE = {"maker": "Luxonis", "model": "OAK-D Pro", "serial": "14442C10D1"}


def say(sensors=None, state="up"):
    HOST["status"][NXT] = {"state": state, "environment": "mujoco", **({"sensors": sensors} if sensors else {})}
    HOST["rows"][(NXT, "mujoco")] = {"robot": NXT, "environment": "mujoco", "up": state == "up", "host": URL, "gate": "127.0.0.1:1", "referee": "127.0.0.1:2",
                                     **({"sensors": sensors} if sensors else {})}


def reader(contract=1):
    return {NXT: {NXT: {"name": NXT, "ws": WS, "control": CONTROL, "recordings": RECORDINGS, "recordings_dir": RECDIR, "device": DEVICE, "contract": contract}}}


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
srv2 = serve(mc, "127.0.0.2", PORT)       # the same server, by a name that is not on the list of loopback names (the whole 127/8 is this machine's loopback)
threading.Thread(target=srv2.serve_forever, daemon=True).start()
mc.start()

errors, failed = [], []
with sync_playwright() as p:
    browser = launch(p)

    def session(host="127.0.0.1"):
        """A fresh page on `host`, with what it asked for, what the viewer's socket was sent, and what it said, kept."""
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, color_scheme="dark")
        page = ctx.new_page()
        page.set_default_timeout(15000)
        s = {"page": page, "ctx": ctx, "requests": [], "bodies": [], "sockets": [], "sent": []}
        page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        page.on("console", lambda m: errors.append(f"console {m.type}: {m.text}") if m.type in ("error", "warning") and "GL Driver Message" not in m.text else None)
        page.on("requestfailed", lambda r: failed.append(f"failed: {r.url} {r.failure}") if not (r.url.endswith("/api/v1/events") and "ERR_ABORTED" in str(r.failure)) else None)
        page.on("response", lambda r: failed.append(f"http {r.status}: {r.url}") if r.status >= 400 and "favicon" not in r.url else None)
        page.on("request", lambda r: s["requests"].append(r.url))

        def stand_in(ws):
            s["sockets"].append(ws.url)
            ws.on_message(lambda m: s["sent"].append(m))
        page.route_web_socket("**/*", stand_in)
        page.on("response", lambda r: s["bodies"].append(r.text()) if "/api/v1/robots/" in r.url and r.ok else None)
        boot(page, f"http://{host}:{PORT}/#robot/{NXT}/checks", "window.__mc && window.__mc.ready")
        page.wait_for_function(f"!!document.getElementById('rp-title') && document.getElementById('rp-title').textContent.includes('{NXT}')")
        page.wait_for_function(f"window.__mc.S.robots.some((r) => r.id === '{NXT}' && r.environment_state === '{HOST['status'][NXT]['state']}')")
        return s

    def asked(s, part):
        return [u for u in s["requests"] if part in u]

    # ---- no reader: the page is as it was
    s = session()
    page = s["page"]
    page.wait_for_timeout(600)
    check("no reader: no camera panel", page.locator("#rp-camera").is_hidden() and page.locator("#rp-camera [data-viewer]").count() == 0, page.locator("#rp-camera").count())
    check("... and nothing of the viewer, three.js or a socket is asked for", not asked(s, "/lib/viewer/") and not asked(s, "three") and not s["sockets"], s["sockets"])
    ids = page.evaluate("[...document.querySelectorAll('#robot-page [id]')].map((e) => e.id).filter((i) => i !== 'rp-camera' && !i.startsWith('rp-camera-'))")
    check("... the robot's page has the cards it had", all(i in ids for i in ("rp-readiness", "rp-parts", "rp-body-card")), ids[:6])
    s["ctx"].close()

    # ---- a reader: a closed panel, and nothing loaded
    say(reader())
    s = session()
    page = s["page"]
    page.wait_for_selector("#rp-camera:not([hidden])")
    check("a reader: the camera panel is there, closed, and names the camera", page.locator("#rp-camera-head").get_attribute("aria-expanded") == "false"
          and "Luxonis OAK-D Pro" in page.locator("#rp-camera").inner_text(), page.locator("#rp-camera").inner_text()[:200])
    page.wait_for_timeout(600)
    check("lazy: the viewer's module, three.js and the reader's socket are not touched until the panel is opened",
          not asked(s, "/lib/viewer/") and not asked(s, "three") and not asked(s, "/vendor/") and not s["sockets"] and page.locator("[data-viewer]").count() == 0,
          [u for u in s["requests"] if "/lib/" in u][:12])
    page.click("#rp-camera-head")
    page.wait_for_selector("#rp-camera [data-viewer]")
    page.wait_for_function("document.querySelector('#rp-camera [data-viewer] .vw-link')")
    page.wait_for_timeout(500)
    check("opened: the viewer's module is requested (three.js follows when a depth frame needs it: the viewer's own rule)", bool(asked(s, "/lib/viewer/viewer.js")) and bool(asked(s, "/lib/vendor/npm/@foxglove/ws-protocol")),
          [u for u in s["requests"] if "/lib/" in u][:12])
    check("... it connects to the reader's ws address, the one the status gave", [u.rstrip("/") for u in s["sockets"]] == [WS], s["sockets"])
    check("... and is view only: no header from the device, nothing sent to a control seam",
          page.locator("#rp-camera [data-viewer] .vw-device").inner_text() == "view only" and not asked(s, "/rpc") and not asked(s, "recordings") and not asked(s, ":41702")
          and not asked(s, ":41703"), (page.locator("#rp-camera .vw-device").inner_text(), [u for u in s["requests"] if "rpc" in u]))
    data = json.dumps(page.evaluate("window.__mc.S")) + page.evaluate("document.documentElement.outerHTML") + " ".join(s["bodies"])
    check("... and no control address, recordings address or recordings folder is anywhere in the page's data, its markup or Mission Control's answers",
          not any(x in data for x in (CONTROL, RECORDINGS, RECDIR, '"control": "127', "recordings_dir")), [x for x in (CONTROL, RECORDINGS, RECDIR) if x in data])
    check("... the viewer sent no message to the reader's socket (it only listens; a subscription is the protocol's, not a setting)",
          not any(("set" in str(m).lower() or "param" in str(m).lower() or "rpc" in str(m).lower()) for m in s["sent"]), s["sent"][:3])
    page.click("#rp-camera-head")
    check("the panel closes again", page.locator("#rp-camera-head").get_attribute("aria-expanded") == "false" and page.locator("#rp-camera-body").is_hidden())
    page.set_viewport_size({"width": 390, "height": 800})
    check("at phone width the page does not scroll sideways", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))
    s["ctx"].close()

    # ---- a contract other than 1: it says why, and draws nothing
    say(reader(contract=2))
    s = session()
    page = s["page"]
    page.wait_for_selector("#rp-camera:not([hidden])")
    page.click("#rp-camera-head")
    page.wait_for_function("document.querySelector('#rp-camera-body').textContent.includes('contract')")
    text = page.locator("#rp-camera-body").inner_text()
    check("a contract other than 1: the panel says which and why, and draws nothing", "contract 2" in text and "contract 1" in text and page.locator("[data-viewer]").count() == 0, text)
    check("... and loads no viewer and opens no socket", not asked(s, "/lib/viewer/") and not s["sockets"], (asked(s, "/lib/viewer/"), s["sockets"]))
    s["ctx"].close()

    # ---- a reader that failed to start: the robot is up, the card says so with the reason, and nothing is mounted or opened
    say({NXT: {NXT: {"name": NXT, "state": "failed", "reason": "outpost-sensor exited 1: no device"}}})
    s = session()
    page = s["page"]
    page.wait_for_selector("#rp-camera:not([hidden])")
    page.click("#rp-camera-head")
    page.wait_for_function("document.querySelector('#rp-camera-body').textContent.includes('no device')")
    text = page.locator("#rp-camera-body").inner_text()
    check("a failed reader: the panel says it failed and why, draws nothing, and loads no viewer and opens no socket", "failed" in text and "outpost-sensor exited 1: no device" in text
          and page.locator("[data-viewer]").count() == 0 and not asked(s, "/lib/viewer/") and not s["sockets"], (text, s["sockets"]))
    s["ctx"].close()

    # ---- the unit behind the reader (RFC-0042 W3): a read-only line per reader, with no Workshop base no link; with one, a link to the Workshop's unit page
    UNIT = {"label": "OAK-1", "serial": "1844301021", "model": "Luxonis OAK-D Lite", "page": "oak-d-lite"}
    LINE = "OAK-1 \u00b7 serial 1844301021 \u00b7 Luxonis OAK-D Lite"
    rows = reader()
    rows[NXT][NXT]["unit"] = UNIT
    say(rows)
    s = session()
    page = s["page"]
    page.wait_for_selector("#rp-camera:not([hidden])")
    page.wait_for_selector("#rp-camera-units .cam-unit")
    check("a reader with a unit: a read-only line names it (label, serial, model), with the panel closed", page.locator("#rp-camera-units .cam-unit").inner_text().strip() == LINE
          and page.locator("#rp-camera-head").get_attribute("aria-expanded") == "false", page.locator("#rp-camera-units").inner_text())
    check("... and with no Workshop named there is no link and no control in it", page.locator("#rp-camera-units a").count() == 0 and page.locator("#rp-camera-units button, #rp-camera-units input").count() == 0,
          page.locator("#rp-camera-units").inner_html())
    page.set_viewport_size({"width": 390, "height": 800})
    check("the unit's line does not make the page scroll sideways at phone width", page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]"))
    s["ctx"].close()

    rows[NXT][NXT]["unit"] = {"label": "OAK-2", "serial": None, "model": None, "page": "oak-d-lite"}
    say(rows)
    s = session()
    page = s["page"]
    page.wait_for_selector("#rp-camera-units .cam-unit")
    check("a unit with no model shows the page's id, and one with no serial says so", page.locator("#rp-camera-units .cam-unit").inner_text().strip() == "OAK-2 \u00b7 no serial \u00b7 oak-d-lite",
          page.locator("#rp-camera-units").inner_text())
    s["ctx"].close()

    say({NXT: {NXT: {"name": NXT, "state": "failed", "reason": "outpost-sensor exited 1: no device", "unit": UNIT}}})
    s = session()
    page = s["page"]
    page.wait_for_selector("#rp-camera-units .cam-unit")
    check("a failed reader that carries its unit shows the line too", page.locator("#rp-camera-units .cam-unit").inner_text().strip() == LINE, page.locator("#rp-camera-units").inner_text())
    s["ctx"].close()

    say(reader())
    s = session()
    page = s["page"]
    page.wait_for_selector("#rp-camera:not([hidden])")
    page.wait_for_timeout(300)
    check("a reader with no unit: no line", page.locator("#rp-camera-units .cam-unit").count() == 0, page.locator("#rp-camera-units").inner_html())
    s["ctx"].close()

    WORKSHOP = "http://127.0.0.1:9"
    base_doc = json.loads(path.read_text())
    path.write_text(json.dumps({**base_doc, "observatory": WORKSHOP}))        # the installation names the Observatory, whose workshop/ is the Workshop (libs/web/brand.js APPS)
    say(rows)
    rows[NXT][NXT]["unit"] = UNIT
    say(rows)
    s = session()
    page = s["page"]
    page.wait_for_selector("#rp-camera-units .cam-unit a")
    check("with a Workshop base the line links to the Workshop's unit page, built on that base and never a host of the page's own",
          page.locator("#rp-camera-units .cam-unit a").get_attribute("href") == f"{WORKSHOP}/workshop/units/OAK-1" and page.locator("#rp-camera-units .cam-unit").inner_text().strip().startswith(LINE), page.locator("#rp-camera-units").inner_html())
    s["ctx"].close()
    path.write_text(json.dumps(base_doc))

    # ---- a page that is not on loopback
    say(reader())
    s = session("127.0.0.2")
    page = s["page"]
    page.wait_for_selector("#rp-camera:not([hidden])")
    page.click("#rp-camera-head")
    page.wait_for_function("document.querySelector('#rp-camera-body').textContent.includes('this machine only')")
    check("off loopback: the panel says the camera's view is available on this machine only", "The camera's view is available on this machine only." in page.locator("#rp-camera-body").inner_text(),
          page.locator("#rp-camera-body").inner_text())
    check("... and loads no viewer and opens no socket", not asked(s, "/lib/viewer/") and not s["sockets"] and page.locator("[data-viewer]").count() == 0, (asked(s, "/lib/viewer/"), s["sockets"]))
    s["ctx"].close()
    browser.close()

check("no console error or warning, no script error, in the whole session", not errors, errors[:6])
check("no request failed and no response was 4xx or 5xx", not failed, failed[:6])
srv.shutdown()
srv2.shutdown()
mc.close()
fake.shutdown()
shutil.rmtree(tmp, True)
finish("test_camera_page")
