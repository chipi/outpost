"""The debrief page of a search for several things, in headless Chromium: the headline says what it found, each find is a card (its small picture where
Mission Control kept one, else its colour) with its room and time, what is missing comes from Mission Control's goal run and the page says so, the timeline
has a mark for each find; without Mission Control the page says only what the run says, and asks it nothing.
Run: cd apps/observatory && uv run python tests/test_debrief_finds_pages.py"""

import base64
import json
import os
import shutil
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import T0_NS, Checks, catalog, run_record, serve, tick
from observatory.shots import launch
from runfile import keys, mcapio

check = Checks("DEBRIEF FINDS PAGES")
REPO = Path(__file__).resolve().parents[3]
KEY = "ev3-base-oak/apartment/three"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
ASKED = []
RUN = {"id": 7, "run_key": KEY, "site": "apartment", "site_id": "apartment", "state": "not_found",
       "reason": "no green_cube found; looked from 13 places and saw 94% of the floor that can be seen",
       "result": {"found": [{"object": {"id": "obj-1", "kind": "yellow_cube"}}, {"object": {"id": "obj-2", "kind": "red_cube"}}], "missing": ["green_cube"], "seen_share": 0.939}}


class Control(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        ASKED.append(self.path)
        path, _, q = self.path.partition("?")
        body, kind = b"", "application/json"
        if path == "/api/v1/goal-runs":
            body = json.dumps({"ok": True, "runs": [RUN] if q == "run=" + KEY.replace("/", "%2F") else [], "more": False}).encode()
        elif path == "/api/v1/sites/apartment/objects":
            body = json.dumps({"ok": True, "objects": [{"id": "obj-1", "picture": "a" * 64}, {"id": "obj-2", "picture": None}]}).encode()
        elif path == "/api/v1/sites/apartment/objects/obj-1/picture":
            body, kind = PNG, "image/png"
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def box(i, kind, x, y):
    return {"id": f"{kind}_{i}", "kind": kind, "x": x, "y": y, "n": 3, "confirmed": True, "first_t": 1.0, "last_t": 2.0}


def stood(t, o):
    return (t, "event", {"kind": "found", "text": "found", "notable": True, "t_src": t, "raw": {"object": o, "status": "reached", "why": None},
                         "decision": {"rule": "found", "reason": "went", "values": {"status": "reached", "object": o["id"]}}})


LOOK = """() => { const t = (id) => document.getElementById(id).textContent; return { head: t('headline'), note: t('note'), missing: t('missing'), gone: document.getElementById('missing').hidden,
  finds: [...document.querySelectorAll('.db-find')].map((li) => [li.querySelector('b').textContent, li.querySelector('a > span:last-child').textContent, !!li.querySelector('img')?.naturalWidth]),
  marks: [...document.querySelectorAll('.db-tick')].map((a) => [a.getAttribute('aria-label'), parseFloat(a.style.left)]), pins: document.querySelectorAll('.floor .floor-thing').length,
  wide: document.documentElement.scrollWidth > innerWidth }; }"""

up = ThreadingHTTPServer(("127.0.0.1", 0), Control)
up.daemon_threads = True
threading.Thread(target=up.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    (data / "scenes" / "apartment").mkdir(parents=True)
    shutil.copy(REPO / "scenes" / "apartment" / "scene.json", data / "scenes" / "apartment" / "scene.json")
    rooms = json.loads((data / "scenes" / "apartment" / "scene.json").read_text())["rooms"]
    mid = lambda r: ((r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2)
    y, r = box(1, "yellow_cube", *mid(rooms[0])), box(1, "red_cube", *mid(rooms[1]))
    rec = mcapio.Recorder(keys.run_dir(data, KEY), run_record(KEY, started_at_ns=T0_NS, kind="goal-run", goal_run={"id": 7, "name": "Find all the boxes.", "kind": "go_to_object"}))
    recs = [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})] + [tick(i * 0.05, i * 0.005, truth=[i * 0.005, 0.0, 0.0]) for i in range(1, 401)]
    recs += [(3.0, "objects", {"objects": [y]}), (9.0, "objects", {"objects": [y, r]}), stood(5.0, y), stood(10.0, r), (20.5, "end", {"verdict": "not_found"})]
    for q in sorted(recs, key=lambda q: q[0]):
        rec.add(*q)
    rec.close()
    httpd, base = serve(catalog(data), follow=True)
    try:
        with sync_playwright() as p:
            b = launch(p)

            def look(width, height=900):
                page, errs = b.new_page(viewport={"width": width, "height": height}), []
                page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: errs.append(str(e)))
                page.goto(f"{base}/debrief/{KEY}")
                page.wait_for_function("window.__debrief && window.__debrief.ready", timeout=60000)
                page.wait_for_function("[...document.querySelectorAll('.db-find img')].every((i) => i.complete)", timeout=20000)
                return page, page.evaluate(LOOK), errs

            os.environ.pop("OBSERVATORY_CONTROL", None)
            page, st, errs = look(1440)
            check("with no Mission Control: what it found, its colours, nothing said of what is missing, and nothing asked", st["head"] == "Found 2 boxes: yellow and red." and st["gone"]
                  and [f[2] for f in st["finds"]] == [False, False] and "Mission Control" not in st["note"] and ASKED == [] and errs == [], (st, ASKED, errs))
            page.close()
            os.environ["OBSERVATORY_CONTROL"] = f"http://127.0.0.1:{up.server_address[1]}"
            page, st, errs = look(1440)
            name = lambda q: q["name"][0].upper() + q["name"][1:]
            check("a card for each find: its name, its room and its time, and its picture where one was kept", st["finds"] == [["Yellow box", f"{name(rooms[0])} · 0:05", True], ["Red box", f"{name(rooms[1])} · 0:10", False]], st["finds"])
            check("what is missing, from how many places it looked and how much it saw, and whose record that is", st["missing"] == "No green box. It looked from 13 places and saw 94% of the floor."
                  and "Mission Control's record" in st["note"], (st["missing"], st["note"]))
            check("the timeline has a mark for each find, in its place, and the floor plan a thing for each", [m[0] for m in st["marks"]] == ["Yellow box at 0:05: open in Run", "Red box at 0:10: open in Run"]
                  and abs(st["marks"][1][1] - 2 * st["marks"][0][1]) < 1 and st["pins"] == 2, st)
            check("nothing is picked at first, so the whole floor shows; Escape puts the evidence away", page.evaluate("document.getElementById('evidence').hidden") is True)
            page.click(".db-claim >> visible=true")
            opened = page.evaluate("!document.getElementById('evidence').hidden")
            page.keyboard.press("Escape")
            check("... a picked sentence opens it and Escape closes it", opened and page.evaluate("document.getElementById('evidence').hidden && !document.querySelector('.db-claim[aria-pressed=\"true\"]')"))
            check("no page error", errs == [], errs)
            page.close()
            page, st, errs = look(390, 844)
            page.click(".db-claim >> visible=true")
            box_ = page.evaluate("(() => { const r = document.getElementById('evidence').getBoundingClientRect(); return [r.left >= 0, r.right <= innerWidth, r.bottom <= innerHeight, r.height > 40]; })()")
            check("on a phone it fits, and the evidence opens on the screen", not st["wide"] and all(box_) and errs == [], (st["wide"], box_, errs))
            b.close()
    finally:
        httpd.shutdown()
        up.shutdown()

check.done()
