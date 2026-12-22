"""The run's sensor channels in the run page (VIEWER-PLATFORM-PLAN step 5b; RFC-0042's amendment of 2026-12-22, A3), in headless Chromium: a Workshop
recording (make_stand_fixture.py, a bench run with sensor records only) opens on the Sensors pane, the one sensor viewer (libs/web/viewer) reading it
through the seek API; the page's time moves the viewer's playhead; a robot run without sensor channels shows no Sensors button and fetches none of
the viewer. Run: cd apps/observatory && uv run python tests/test_sensors_pages.py"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, run_record, serve, tick
from make_stand_fixture import FINISHED, LIVE, make_stand_fixture
from observatory.shots import launch
from runfile import keys, mcapio

check = Checks("SENSORS PAGES")
SCENE = {"id": "empty-floor", "name": "Empty floor", "kind": "test", "bounds": [-1, 3, -1.5, 1.5], "boxes": [], "hazards": []}
ROBOT_RUN = "duck/empty-floor/plain1"


def opened(page, key: str, scene: str) -> None:
    boot(page, f"{page.base}/web/three/#scene={scene}&run={key}&view=top", "window.miniview !== undefined", 30000)
    page.wait_for_function("window.__ready === true", timeout=60000)
    page.wait_for_function(f"window.miniview.state().run === {key!r}", timeout=30000)


with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    got = make_stand_fixture(data)
    cat = catalog(data)
    cat.put_scene(SCENE)
    rec = mcapio.Recorder(keys.run_dir(data, ROBOT_RUN), run_record(ROBOT_RUN, started_at_ns=1_800_000_000 * 10**9))
    for r in [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})] + [tick(round(1.0 + 0.1 * k, 3), 0.05 * k, depth=[]) for k in range(10)] + [(2.5, "end", {"verdict": "timeout"})]:
        rec.add(*r)
    rec.close()
    httpd, base = serve(cat, follow=True)
    try:
        with sync_playwright() as p:
            b = launch(p)
            for key in (FINISHED, LIVE):
                page = b.new_context(viewport={"width": 1440, "height": 900}, color_scheme="dark").new_page()
                page.base = base
                errs = []
                page.on("pageerror", lambda e: errs.append(str(e)[:200]))
                page.on("console", lambda m: m.type == "error" and errs.append(m.text[:200]))
                page.on("requestfailed", lambda r: errs.append("failed " + r.url[-90:]))
                opened(page, key, "unmapped")
                page.wait_for_function("window.miniview.sensors().counters?.depthUploads > 0", timeout=30000)
                s = page.evaluate("window.miniview.sensors()")
                check(f"{key}: a bench run opens on the Sensors pane, the button pressed, the viewer drawing its depth from the seek API",
                      s["on"] and page.evaluate("!document.getElementById('sensorPane').hidden && document.getElementById('sensorsBtn').getAttribute('aria-pressed') === 'true'")
                      and s["counters"]["depthUploads"] > 0, s)
                page.wait_for_function("window.miniview.sensors().counters?.colorUploads > 0", timeout=15000)
                check(f"{key}: the viewer draws the colour channel too (the fixture's frames are a real JPEG)", page.evaluate("window.miniview.sensors().counters.colorUploads") > 0)
                check(f"{key}: the pane lists the run's eight sensor channels, the camera's and the phone's", len(s["channels"]) == 8
                      and "/oak/depth" in s["channels"] and "/iphone/imu" in s["channels"], s["channels"])
                check(f"{key}: the viewer's header names the unit from the run's parts", "Luxonis OAK-D" in page.inner_text("#sensorPane"))
                check(f"{key}: the viewer shows no Play or slider of its own: the page's transport is the one clock",
                      page.evaluate("[...document.querySelectorAll('#sensorPane .vw-transport')].every((t) => t.hidden || !t.offsetParent)"))
                if key == FINISHED:
                    page.evaluate("window.miniview.setTime(0.6)")
                    page.wait_for_function("Math.abs(window.miniview.sensors().position - 600) < 1", timeout=10000)
                    check("the page's time moves the viewer's playhead (0.6 s -> 600 ms from the file's start)", abs(page.evaluate("window.miniview.sensors().position") - 600) < 1,
                          page.evaluate("window.miniview.sensors().position"))
                    page.click("#sensorsBtn")
                    check("the Sensors button hides the pane and the map is the view again", page.evaluate("document.getElementById('sensorPane').hidden && !window.miniview.sensors().on"))
                    page.click("#sensorsBtn")
                    check("and shows it again", page.evaluate("!document.getElementById('sensorPane').hidden && window.miniview.sensors().on"))
                rows = page.evaluate("(() => { document.querySelector('[data-id=\"sec.senses\"]')?.click(); return [...document.querySelectorAll('#tree .row.chan')].map((r) => r.textContent.trim()); })()")
                check(f"{key}: the Layers tree lists the run's sensor channels under Senses, one row each", len(rows) == 8 and any("/oak/depth" in r for r in rows), rows)
                if key == FINISHED:
                    page.click("#sensorsBtn")
                    page.wait_for_function("!window.miniview.sensors().on")
                    page.click("#tree .row.chan >> nth=0")
                    page.wait_for_function("window.miniview.sensors().on", timeout=10000)
                    check("clicking a channel's row shows the Sensors pane and the properties say what the row is",
                          page.evaluate("!document.getElementById('sensorPane').hidden") and "Sensors pane" in page.inner_text("#props"))
                check(f"{key}: no console error, no page error, no failed request", not errs, errs)
                page.context.close()

            page = b.new_context(viewport={"width": 1440, "height": 900}, color_scheme="dark").new_page()
            page.base = base
            viewer_reqs = []
            page.on("request", lambda r: "/lib/viewer/" in r.url and viewer_reqs.append(r.url))
            opened(page, ROBOT_RUN, "empty-floor")
            page.wait_for_timeout(800)
            check("a robot run without sensor channels has no Sensor channels group in the Layers tree", page.locator("#tree .row.chan").count() == 0 and page.locator('[data-id="g.channels"]').count() == 0)
            check("a robot run without sensor channels has no Sensors button and fetches none of the viewer",
                  page.evaluate("document.getElementById('sensorsBtn').hidden && document.getElementById('sensorPane').hidden") and not viewer_reqs, viewer_reqs)
            page.context.close()
            b.close()
    finally:
        httpd.shutdown()
        got["recorder"].close()

check.done()
