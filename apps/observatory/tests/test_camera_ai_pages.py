"""The debrief page's Camera AI pane (the slow loop, RFC-0053) in headless Chromium, at 390 px (a phone), dark and light: a scored run shows the API's numbers and who answered, in words
and with no pass or fail; a run the camera AI was off for says why; a run whose profile has a perception sensor and no score says why there is none; a damaged record says so; a robot
with no camera AI has no pane. The words are the API's (GET .../perception): the page writes none of its own; no horizontal scroll.
Run: cd apps/observatory && uv run python tests/test_camera_ai_pages.py"""

import json
import shutil
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, catalog, get, import_fixture, serve
from observatory.shots import launch

check = Checks("CAMERA AI PAGES")
REPO = Path(__file__).resolve().parents[3]
FIX = json.loads((Path(__file__).resolve().parent / "fixtures" / "camera_ai" / "runner-rehearsal.json").read_text())

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    (data / "scenes" / "apartment").mkdir(parents=True)
    shutil.copy(REPO / "scenes" / "apartment" / "scene.json", data / "scenes" / "apartment" / "scene.json")
    runs = {}
    for name, robot, runner in (
            ("scored", "ev3-base-oak", FIX),
            ("split", "ev3-base-oak", {**FIX, "perception_check": {**FIX["perception_check"], "false_detections": 3, "false_why": {"poor_position": 2, "wrong_object": 1, "unexplained": 0}}}),
            ("standin", "ev3-base-oak", {**FIX, "perception_check": {**FIX["perception_check"], "remote": "stand-in"}}),
            ("off", "ev3-base-oak", {"key": "x", "perception": {"state": "off", "reason": "the installation has no `gateway` block"}}),
            ("missing", "ev3-base-oak", None),
            ("damaged", "ev3-base-oak", "{not json"),
            ("plain", "duck", None)):
        folder = import_fixture(data, name, robot=robot)
        if isinstance(runner, str):
            (folder / "runner.json").write_text(runner)
        elif runner is not None:
            (folder / "runner.json").write_text(json.dumps(runner))
        runs[name] = f"{robot}/apartment/{name}"
    cat = catalog(data)
    httpd, base = serve(cat, follow=True)
    try:
        api = {n: get(base, f"/api/v1/runs/{k}/perception")[1] for n, k in runs.items()}
        with sync_playwright() as p:
            b = launch(p)
            for scheme in ("dark", "light"):
                for name, k in runs.items():
                    tag = f"{name} 390 {scheme}"
                    page = b.new_page(viewport={"width": 390, "height": 844}, color_scheme=scheme)
                    errs = []
                    page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
                    page.on("pageerror", lambda e: errs.append(str(e)))
                    page.goto(f"{base}/debrief/{k}")
                    page.wait_for_function("window.__debrief && window.__debrief.ready", timeout=60000)
                    st = page.evaluate("""() => { const pane = document.getElementById('camai'), cs = pane && getComputedStyle(pane);
                        return { shown: !!pane && !pane.hidden && cs.display !== 'none', line: pane ? document.getElementById('camailine').textContent : '', state: pane && pane.dataset.state,
                                 rows: pane ? [...document.querySelectorAll('#camaikv dt')].map((dt) => [dt.textContent, dt.nextElementSibling.textContent]) : [],
                                 hscroll: document.documentElement.scrollWidth > innerWidth, text: pane ? pane.textContent : '', theme: document.documentElement.dataset.theme }; }""")
                    a = api[name]
                    check(f"{tag}: no console error or page error", errs == [], errs[:3])
                    check(f"{tag}: no horizontal scroll on a phone", not st["hscroll"] and st["theme"] == scheme, st["hscroll"])
                    if name == "plain":
                        check(f"{tag}: a robot with no camera AI has no pane", a["state"] == "none" and a["expected"] is False and not st["shown"], (a, st["shown"]))
                        continue
                    check(f"{tag}: the pane is there and its state is the API's ({a['state']})", st["shown"] and st["state"] == a["state"], st)
                    if a["state"] == "scored":
                        s = a["score"]
                        want = [["Asks", f"{s['asks']} ({s['answers']} answered)"], ["Found", str(s["found"])], ["Matched", str(s["matched"])], ["Wrong", "3 (2 right object, poor position; 1 wrong object)" if name == "split" else str(s["wrong"])], ["Missed", str(s["missed"])],
                                ["Median error", f"{s['median_error_m']:.2f} m"], ["Largest error", f"{s['largest_error_m']:.2f} m"], ["Answers from", a["answered_by"]["words"]]]
                        check(f"{tag}: the numbers and who answered are the API's, in words", st["rows"] == want, st["rows"])
                        check(f"{tag}: the pane says the check sets no threshold, and has no pass or fail word",
                              "no threshold" in st["line"] and not any(w in st["text"].lower() for w in ("passed", "failed", " pass", " fail")), st["line"])
                        if name == "standin":
                            check(f"{tag}: a stand-in says so", ("Answers from", "stand-in, no AI model used") in [tuple(r) for r in st["rows"]], st["rows"])
                        else:
                            check(f"{tag}: an older `live` record says a model call was made, not a real AI model",
                                  st["rows"][-1][1].startswith("a model call was made") and "real AI model" not in st["rows"][-1][1].replace("whether a real AI model", ""), st["rows"][-1])
                    else:
                        check(f"{tag}: the words are the API's reason ({a['state']}), no numbers", a["reason"] in st["line"] and st["rows"] == [], (st["line"], st["rows"]))
                    page.close()
            b.close()
    finally:
        httpd.shutdown()

check.done()
