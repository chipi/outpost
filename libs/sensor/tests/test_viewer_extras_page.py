"""The viewer's opt-in extras in headless Chromium (libs/web/viewer/CONTRACT.md "The viewer's extras", built 2026-12-22): `mount(el, {source, views, overlays})`. A reader over the
fake device with its detections stream on, and `outpost-sensor view` over it, both started as programs; the standalone page's own viewer is destroyed and a second one mounted by
the test with the options. Checked: the view switch (one image panel at a time), Wipe composited from the existing canvases, Side by side at one size, the overlay toggles (drawing
only: nothing is sent to the reader), the DRAW RULES unchanged (one upload per image, no fillRect, one cloud geometry), the default (no options) unchanged, no console error.

Run with the Observatory's venv (it has Playwright) after `uv sync` in libs/sensor, like test_viewer_page.py:
  cd apps/observatory && uv run --frozen python ../../libs/sensor/tests/test_viewer_extras_page.py
Not a unittest module. `make test-viewer-pages` runs it."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_viewer_page import SENSOR, VENV_BIN, check, failures, launch, open_page, start  # noqa: E402

MOUNT = """async ([opts, withControls]) => {
  const m = await import('./lib/viewer/viewer.js');
  const cfg = await (await fetch('config.json')).json();
  if (window.viewer) window.viewer.destroy();
  document.getElementById('app').replaceChildren();
  window.viewer = m.mount(document.getElementById('app'), { source: m.live(cfg.ws), ...(withControls ? { controls: { url: 'rpc' } } : {}), ...opts });
}"""

VISIBLE = """(sel) => { const e = document.querySelector(sel); return !!e && e.getBoundingClientRect().width > 0 && getComputedStyle(e).display !== 'none'; }"""
RECT = """(sel) => { const r = document.querySelector(sel).getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; }"""
SAMPLE = """() => ({ calls: { ...window.__calls }, c: { ...window.viewer.counters } })"""

COLOUR, DEPTH, CLOUD = '[data-topic="/cam/color"]', '[data-topic="/cam/depth"]', '[data-topic="points"]'


def settle(page, ms=700):
    page.evaluate("(ms) => new Promise((r) => setTimeout(r, ms))", ms)


def mounted(browser, url, opts, controls=False):
    ctx, page, problems, rpcs = open_page(browser, url)
    page.wait_for_function("window.viewer", timeout=30000)
    # the page's own viewer asks the reader for its header (device.identity, device.link, calibration.read) after it mounts; under load those
    # requests can leave after the re-mount below, and a check that counts the reader calls of what follows would count them: wait for the header
    page.wait_for_function("(() => { const d = document.querySelector('.vw-device'); return !!d && d.textContent !== ''; })()", timeout=30000)
    page.evaluate(MOUNT, [opts, controls])
    rpcs.clear()
    page.wait_for_selector(f"{COLOUR} canvas", state="attached", timeout=30000)
    page.wait_for_selector(f"{DEPTH} canvas", state="attached", timeout=30000)
    page.wait_for_function("window.viewer.counters.cloudUpdates > 1 && window.viewer.counters.overlayDraws > 1", timeout=30000)
    return ctx, page, problems, rpcs


def rules_held(page, label, before):
    """The draw rules over the window since `before`: one putImageData for each depth upload, one drawImage for each colour upload, no fillRect, one cloud geometry."""
    after = page.evaluate(SAMPLE)
    d = {k: after["calls"][k] - before["calls"][k] for k in after["calls"]}
    c = {k: after["c"][k] - before["c"][k] for k in ("depthUploads", "colorUploads")}
    check(f"{label}: one putImageData for each depth upload and one drawImage for each colour upload, and uploads happened",
          d["putImageData"] == c["depthUploads"] > 0 and d["drawImage"] == c["colorUploads"] > 0, (d, c))
    check(f"{label}: no fillRect, and one cloud geometry", after["calls"]["fillRect"] == 0 and after["c"]["cloudGeometries"] == 1, (after["calls"]["fillRect"], after["c"]["cloudGeometries"]))
    return after


def default_checks(browser, url):
    ctx, page, problems, rpcs = mounted(browser, url, {})
    check("default: no view bar, no view on the viewer, every image panel shown",
          page.locator(".vw-viewbar").count() == 0 and page.evaluate("document.querySelector('.vw').dataset.view") is None
          and all(page.evaluate(VISIBLE, s) for s in (COLOUR, DEPTH, CLOUD)) and page.evaluate("window.viewer.view") == "all")
    check("default: no overlay button, no grid canvas, no compose panel", page.locator(".vw-ov-btn, .vw-gridov, .vw-compose").count() == 0)
    check("default: the device header, the panel titles, the Stats panel, the depth range and the confidence floor are all in the panels, as before",
          all(page.evaluate(VISIBLE, s) for s in (".vw-header", ".vw-panel > h3", ".vw-stats", "#vw-near-0", ".vw-det")) and page.locator(".vw-fold-btn").count() == 0)
    page.wait_for_function("window.viewer.stats && window.viewer.stats.streams.depth && window.viewer.stats.streams.depth.min_mm > 0", timeout=30000)
    check("default: no readouts and no nearest canvas, whatever the stats carry", page.locator("[data-readout], .vw-nearov").count() == 0)
    a = page.evaluate(SAMPLE)
    settle(page, 1500)
    b = page.evaluate(SAMPLE)
    check("default: overlayDraws equals detections over a window, as before the extras (no draw from a resize or a view)",
          b["c"]["overlayDraws"] - a["c"]["overlayDraws"] == b["c"]["detections"] - a["c"]["detections"] > 0, (a["c"], b["c"]))
    rules_held(page, "default", a)
    check("default: no console error or failed request", not problems, problems)
    ctx.close()


def views_checks(browser, url):
    ctx, page, problems, rpcs = mounted(browser, url, {"views": True})
    labels = page.evaluate("[...document.querySelectorAll('.vw-viewbar [data-view-button]')].map(b => b.textContent)")
    check("views: the switch is Colour, Depth, Point cloud, Wipe, Side by side", labels == ["Colour", "Depth", "Point cloud", "Wipe", "Side by side"], labels)
    pressed = page.evaluate("[...document.querySelectorAll('[data-view-button][aria-pressed=true]')].map(b => b.dataset.viewButton)")
    check("views: opens on Colour, the only image panel shown", pressed == ["colour"] and page.evaluate(VISIBLE, COLOUR) and not page.evaluate(VISIBLE, DEPTH) and not page.evaluate(VISIBLE, CLOUD), pressed)
    check("views: the stats are not an image panel and stay", page.evaluate(VISIBLE, ".vw-stats"))
    before = page.evaluate(SAMPLE)
    for name, shown, hidden in (("depth", DEPTH, (COLOUR, CLOUD)), ("cloud", CLOUD, (COLOUR, DEPTH)), ("colour", COLOUR, (DEPTH, CLOUD))):
        page.click(f'[data-view-button="{name}"]')
        page.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
        check(f"views: {name} shows that panel only", page.evaluate(VISIBLE, shown) and not any(page.evaluate(VISIBLE, h) for h in hidden)
              and page.evaluate("window.viewer.view") == name and page.get_attribute(f'[data-view-button="{name}"]', "aria-pressed") == "true")
    settle(page, 500)
    # the cloud was hidden and shown again: it must draw (a hidden ResizeObserver size of 0 must not leave it blank) from its one geometry
    page.click('[data-view-button="cloud"]')
    page.wait_for_function("(n) => window.viewer.counters.cloudUpdates > n", arg=page.evaluate("window.viewer.counters.cloudUpdates"), timeout=15000)
    cloud = page.evaluate("document.querySelector('[data-topic=points] canvas').getBoundingClientRect().width")
    check("views: the point cloud, shown again, has its width", cloud > 100, cloud)
    page.click('[data-view-button="colour"]')
    rules_held(page, "views", before)
    check("views: the switch sent nothing to the reader", not rpcs, rpcs)
    check("views: no console error or failed request", not problems, problems)
    ctx.close()


def wipe_checks(browser, url):
    ctx, page, problems, rpcs = mounted(browser, url, {"views": True})
    page.evaluate("""() => { window.__colour = document.querySelector('[data-topic="/cam/color"] canvas.vw-canvas'); window.__depth = document.querySelector('[data-topic="/cam/depth"] canvas.vw-canvas');
        window.__nCanvas = document.querySelectorAll('.vw canvas').length; }""")
    before = page.evaluate(SAMPLE)
    page.click('[data-view-button="wipe"]')
    page.wait_for_selector(".vw-compose[data-mode=wipe] .vw-wipe-line")
    settle(page, 200)
    same = page.evaluate("""() => { const s = document.querySelector('.vw-compose-stage'); return { colour: s.contains(window.__colour), depth: s.contains(window.__depth),
        canvases: document.querySelectorAll('.vw canvas').length === window.__nCanvas }; }""")
    check("wipe: composites the existing canvases (the same two nodes, moved; no canvas added)", same == {"colour": True, "depth": True, "canvases": True}, same)
    c, d = page.evaluate(RECT, ".vw-compose-stage .vw-canvas:not(.vw-overlay)"), page.evaluate("(() => { const r = window.__depth.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; })()")
    cr = page.evaluate("(() => { const r = window.__colour.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; })()")
    check("wipe: depth lies over colour at the same place and size", all(abs(cr[k] - d[k]) < 1.5 for k in cr) and cr["w"] > 100, (cr, d))
    line = page.evaluate(RECT, ".vw-wipe-line")
    check("wipe: the divider starts in the middle", page.evaluate("window.viewer.wipe") == 50 and abs(line["x"] + line["w"] / 2 - (cr["x"] + cr["w"] / 2)) < 2, (line, cr))
    left = page.evaluate("([x, y]) => document.elementFromPoint(x, y) === window.__colour", [cr["x"] + cr["w"] * 0.25, cr["y"] + cr["h"] / 2])
    right = page.evaluate("([x, y]) => document.elementFromPoint(x, y) === window.__depth", [cr["x"] + cr["w"] * 0.75, cr["y"] + cr["h"] / 2])
    check("wipe: colour is what shows left of the divider and depth right of it", left and right, (left, right))
    # drag the divider to a quarter
    page.mouse.move(line["x"] + line["w"] / 2, cr["y"] + cr["h"] / 2)
    page.mouse.down()
    page.mouse.move(cr["x"] + cr["w"] * 0.25, cr["y"] + cr["h"] / 2, steps=6)
    page.mouse.up()
    w = page.evaluate("window.viewer.wipe")
    check("wipe: dragging the divider moves it (a quarter of the width, give or take a pixel)", 22 < w < 28, w)
    now_depth = page.evaluate("([x, y]) => document.elementFromPoint(x, y) === window.__depth", [cr["x"] + cr["w"] * 0.4, cr["y"] + cr["h"] / 2])
    check("wipe: depth now shows from the divider, so at 40 %", now_depth)
    page.focus(".vw-wipe-line")
    page.keyboard.press("ArrowRight")
    k = page.evaluate("window.viewer.wipe")
    check("wipe: the divider is a slider the keyboard moves (ArrowRight adds 5)", abs(k - (w + 5)) < 0.5 and page.get_attribute(".vw-wipe-line", "role") == "slider"
          and abs(float(page.get_attribute(".vw-wipe-line", "aria-valuenow")) - k) < 0.5, (w, k))
    # region on depth still works through the clip: the depth canvas takes the pointer where it shows
    rules_held(page, "wipe", before)
    page.click('[data-view-button="depth"]')
    back = page.evaluate("""() => ({ depth: document.querySelector('[data-topic="/cam/depth"] .vw-pair').contains(window.__depth.parentElement), colour: document.querySelector('[data-topic="/cam/color"]').contains(window.__colour),
        compose: document.querySelectorAll('.vw-compose').length, canvases: document.querySelectorAll('.vw canvas').length === window.__nCanvas })""")
    check("wipe: leaving it puts both canvases back in their own panels and removes the compose panel", back == {"depth": True, "colour": True, "compose": 0, "canvases": True}, back)
    check("wipe: no console error or failed request", not problems, problems)
    ctx.close()


def sbs_checks(browser, url):
    ctx, page, problems, rpcs = mounted(browser, url, {"views": True})
    before = page.evaluate(SAMPLE)
    page.click('[data-view-button="sbs"]')
    page.wait_for_selector(".vw-compose[data-mode=sbs]")
    settle(page, 300)
    c, d = page.evaluate(RECT, ".vw-compose-stage .vw-stage:nth-child(1) canvas.vw-canvas"), page.evaluate(RECT, ".vw-compose-stage .vw-stage:nth-child(2) canvas.vw-canvas")
    check("side by side: colour and depth are the same size (within a pixel), on one row, colour left", abs(c["w"] - d["w"]) < 1.5 and abs(c["h"] - d["h"]) < 1.5 and c["w"] > 100
          and abs(c["y"] - d["y"]) < 1.5 and d["x"] >= c["x"] + c["w"] - 1.5, (c, d))
    page.set_viewport_size({"width": 700, "height": 900})
    settle(page, 300)
    c2, d2 = page.evaluate(RECT, ".vw-compose-stage .vw-stage:nth-child(1) canvas.vw-canvas"), page.evaluate(RECT, ".vw-compose-stage .vw-stage:nth-child(2) canvas.vw-canvas")
    check("side by side: still one size after the page is resized", abs(c2["w"] - d2["w"]) < 1.5 and abs(c2["h"] - d2["h"]) < 1.5 and c2["w"] < c["w"], (c2, d2))
    box = page.evaluate("document.querySelector('.vw-compose-stage').children.length")
    check("side by side: the compose stage holds the two stages and no divider", box == 2 and page.locator(".vw-wipe-line").count() == 0, box)
    ov = page.evaluate("(() => { const o = document.querySelector('.vw-compose-stage .vw-overlay'), s = o.parentElement.getBoundingClientRect(); return [o.width > 0, Math.abs(o.getBoundingClientRect().width - s.width) < 1.5]; })()")
    check("side by side: the boxes' canvas follows the colour stage to its new size", ov == [True, True], ov)
    rules_held(page, "side by side", before)
    check("side by side: no console error or failed request", not problems, problems)
    ctx.close()


NEAR_STATE = """() => { const s = window.viewer.stats.streams.depth, row = document.querySelector('[data-readout=nearest]'), w = document.querySelector('[data-topic="/cam/depth"] canvas.vw-canvas').width;
  return { text: row && row.textContent, min_mm: s.min_mm, min_x: s.min_x, min_y: s.min_y, w }; }"""
BEST_STATE = """() => { const row = document.querySelector('[data-readout=best]'), o = window.viewer.debug.overlay; return { text: row && row.textContent, labels: o && o.labels }; }"""
MARK_STATE = """() => { const s = window.viewer.stats.streams.depth, c = document.querySelector('[data-topic="/cam/depth"] canvas.vw-nearov'), w = document.querySelector('[data-topic="/cam/depth"] canvas.vw-canvas');
  if (!c || c.hidden) return { shown: false };
  const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0;
  for (let i = 3; i < d.length; i += 4) if (d[i]) n++;
  const cx = Math.round((s.min_x + 0.5) / w.width * c.width), cy = Math.round((s.min_y + 0.5) / w.height * c.height);
  let at = 0;
  for (let y = cy - 2; y <= cy + 2; y++) for (let x = cx - 2; x <= cx + 2; x++) if (x >= 0 && y >= 0 && x < c.width && y < c.height && d[(y * c.width + x) * 4 + 3]) at++;
  return { shown: true, n, area: c.width * c.height, at, stage: c.parentElement.classList.contains('vw-stage') }; }"""


def readout_checks(page, rpcs):
    """The reader's nearest and best box, drawn as received (libs/web/viewer/CONTRACT.md "The readouts")."""
    page.wait_for_function("window.viewer.stats && window.viewer.stats.streams.depth && window.viewer.stats.streams.depth.min_mm !== undefined && document.querySelector('[data-readout=nearest]')", timeout=30000)
    st = page.evaluate(NEAR_STATE)
    side = "left" if st["min_x"] < st["w"] / 3 else "centre" if st["min_x"] < 2 * st["w"] / 3 else "right"
    check("readouts: the nearest reads the reader's min_mm in metres and where min_x is across the image", st["text"] == f"nearest {st['min_mm'] / 1000:.2f} m, {side}", st)
    page.wait_for_function("document.querySelector('[data-readout=best]') && window.viewer.debug.overlay", timeout=30000)
    b = page.evaluate(BEST_STATE)
    confs = [float(t.split(" ")[1]) for t in b["labels"]]
    check("readouts: the best box is the first box's label as received, and it is the highest confidence", b["text"] == f"best box {b['labels'][0]}" and confs[0] == max(confs) and len(confs) == 3, b)
    check("readouts: no mark on the depth image while Nearest is off", page.evaluate(MARK_STATE)["shown"] is False)
    sent = len(rpcs)
    page.evaluate("window.viewer.setOverlay('nearest', true)")
    page.wait_for_function("(() => { const c = document.querySelector('[data-topic=\"/cam/depth\"] canvas.vw-nearov'); return c && !c.hidden && c.width > 0; })()")
    m = page.evaluate(MARK_STATE)
    check("readouts: Nearest marks the pixel on the depth stage: one canvas, a few lines, at the reader's min_x, min_y", m["shown"] and m["stage"] and 0 < m["n"] < m["area"] / 8 and m["at"] > 0, m)
    page.evaluate("window.viewer.setOverlay('nearest', false)")
    check("readouts: Nearest off takes the mark away", page.evaluate(MARK_STATE)["shown"] is False)
    check("readouts: the nearest toggle sent nothing to the reader", len(rpcs) == sent, (sent, len(rpcs)))


def overlay_checks(browser, url):
    ctx, page, problems, rpcs = mounted(browser, url, {"overlays": True}, controls=True)
    btn = ".vw-ov-btn"
    check("overlays: a button, closed, that names its popover", page.get_attribute(btn, "aria-expanded") == "false" and page.get_attribute(btn, "aria-haspopup") == "true"
          and not page.evaluate(VISIBLE, ".vw-pop"))
    page.click(btn)
    names = page.evaluate("[...document.querySelectorAll('.vw-pop label')].map(l => [l.textContent.trim(), l.querySelector('input').checked])")
    check("overlays: Boxes, Labels, Grid, Region and Nearest, the first, second and fourth on", names == [["Boxes", True], ["Labels", True], ["Grid", False], ["Region", True], ["Nearest", False]]
          and page.get_attribute(btn, "aria-expanded") == "true", names)
    page.keyboard.press("Escape")
    check("overlays: Escape closes it", page.get_attribute(btn, "aria-expanded") == "false" and not page.evaluate(VISIBLE, ".vw-pop"))
    page.click(btn)
    before = page.evaluate(SAMPLE)

    def window_delta(ms=1200):
        a = page.evaluate(SAMPLE)
        settle(page, ms)
        b = page.evaluate(SAMPLE)
        return {k: b["calls"][k] - a["calls"][k] for k in ("strokeRect", "fillText")} | {"det": b["c"]["detections"] - a["c"]["detections"], "boxes": b["c"]["overlayBoxes"] - a["c"]["overlayBoxes"]}

    d = window_delta()
    check("overlays: with all on, one strokeRect and one label for each box drawn", d["det"] > 0 and d["strokeRect"] == d["fillText"] == d["boxes"] > 0, d)
    page.uncheck('.vw-pop >> text=Boxes')
    d = window_delta()
    check("overlays: Boxes off draws no outline and the labels stay, detections still arrive", d["strokeRect"] == 0 and d["fillText"] > 0 and d["det"] > 0, d)
    page.check('.vw-pop >> text=Boxes')
    page.uncheck('.vw-pop >> text=Labels')
    d = window_delta()
    check("overlays: Labels off draws no label and the outlines stay", d["fillText"] == 0 and d["strokeRect"] > 0, d)
    page.check('.vw-pop >> text=Labels')
    check("overlays: the toggles change drawing and not the data: the page's floor and the boxes counted are as before",
          page.evaluate("window.viewer.debug.overlay.total") == 3 and page.evaluate("window.viewer.overlays") == {"boxes": True, "labels": True, "grid": False, "region": True, "nearest": False})
    readout_checks(page, rpcs)
    check("overlays: no grid canvas until Grid is turned on", page.locator(".vw-gridov:not([hidden])").count() == 0)
    page.check('.vw-pop >> text=Grid')
    page.wait_for_selector('[data-topic="/cam/color"] canvas.vw-gridov:not([hidden])')
    grid = page.evaluate("""() => { const c = document.querySelector('canvas.vw-gridov'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0;
        for (let i = 3; i < d.length; i += 4) if (d[i]) n++; return { n, w: c.width, h: c.height, over: c.parentElement.classList.contains('vw-stage') }; }""")
    check("overlays: Grid is one canvas on the colour stage with lines drawn on it (a few lines, not the picture)", grid["over"] and 50 < grid["n"] < grid["w"] * grid["h"] / 4, grid)
    page.uncheck('.vw-pop >> text=Grid')
    check("overlays: Grid off hides it", not page.evaluate(VISIBLE, "canvas.vw-gridov"))
    # the region: set one with the form, then hide it with the toggle: the reader is not told
    page.fill("#vw-region-x0", "30"); page.fill("#vw-region-y0", "10"); page.fill("#vw-region-x1", "62"); page.fill("#vw-region-y1", "46")
    page.click("text=Set region")
    page.wait_for_function("document.querySelector('.vw-region-stat')", timeout=15000)
    sent = len(rpcs)
    check("overlays: the region box shows", page.evaluate(VISIBLE, ".vw-region"))
    page.click(btn)   # the click on Set region closed the popover
    page.uncheck('.vw-pop >> text=Region')
    check("overlays: Region off hides the box and the reader's region is still set (its stats row stays)", not page.evaluate(VISIBLE, ".vw-region") and page.locator(".vw-region-stat").count() == 1)
    page.check('.vw-pop >> text=Region')
    check("overlays: Region on shows it again", page.evaluate(VISIBLE, ".vw-region"))
    check("overlays: no toggle sent anything to the reader", len(rpcs) == sent, (sent, len(rpcs)))
    page.click("h1")
    check("overlays: a click outside closes the popover", page.get_attribute(btn, "aria-expanded") == "false")
    page.evaluate("window.viewer.setOverlay('grid', true)")
    check("overlays: setOverlay is the same as the checkbox", page.evaluate("window.viewer.overlays.grid") is True and page.locator('.vw-pop input[data-ov=grid]:checked').count() == 1)
    rules_held(page, "overlays", before)
    check("overlays: no console error or failed request", not problems, problems)
    ctx.close()

    # a source's own initial overlays
    ctx, page, problems, rpcs = mounted(browser, url, {"overlays": {"grid": True, "labels": False}})
    check("overlays: an object gives the initial state", page.evaluate("window.viewer.overlays") == {"boxes": True, "labels": False, "grid": True, "region": True, "nearest": False}
          and page.locator('.vw-pop input[data-ov=labels]:checked').count() == 0)
    check("overlays: no console error", not problems, problems)
    ctx.close()


def chrome_checks(browser, url):
    """`chrome: false` (a page that draws its own title, identity and numbers): no device header, no panel titles, a hidden Stats panel that still holds the readouts, the depth range and
    the region form in a "Depth controls" popover, the confidence floor in the Overlays popover. Every control keeps working. With the option off (the default) the viewer is as it was."""
    ctx, page, problems, rpcs = mounted(browser, url, {"views": True, "overlays": True, "chrome": False}, controls=True)
    page.wait_for_function("window.viewer.stats && window.viewer.stats.streams.depth && document.querySelector('[data-readout=nearest]') && window.viewer.debug.overlay", timeout=30000)
    check("chrome off: no device header and no identity asked of the reader", page.locator(".vw-header, .vw-device").count() == 0
          and not any("device.identity" in (r or "") for r in rpcs), [r for r in rpcs if r and "identity" in r])
    check("chrome off: no panel title is shown", page.evaluate("[...document.querySelectorAll('.vw-panel > h3')].filter(h => h.getBoundingClientRect().width > 0).length") == 0)
    check("chrome off: the Stats panel is hidden and still holds the readouts for the page to place",
          not page.evaluate(VISIBLE, ".vw-stats") and page.locator(".vw-stats [data-readout=nearest]").count() == 1 and page.locator(".vw-stats [data-readout=best]").count() == 1)
    check("chrome off: the depth range, the region form and the confidence floor are not stacked under the frame",
          not any(page.evaluate(VISIBLE, s) for s in ("#vw-near-0", "#vw-far-0", "#vw-region-x0", ".vw-region-form", ".vw-det", ".vw-det-summary")))
    btn = ".vw-fold-btn"
    check("chrome off: a Depth controls button, closed, names its popover", page.get_attribute(btn, "aria-expanded") == "false" and page.get_attribute(btn, "aria-haspopup") == "true"
          and page.inner_text(btn) == "Depth controls" and not page.evaluate(VISIBLE, ".vw-fold-pop"))
    page.click(btn)
    check("chrome off: Depth controls opens the near and far sliders, the region fields and Set and Clear region",
          all(page.evaluate(VISIBLE, s) for s in ("#vw-near-0", "#vw-far-0", "#vw-region-x0", "#vw-region-y1", ".vw-region-form")) and page.get_attribute(btn, "aria-expanded") == "true")
    page.evaluate("(() => { const i = document.querySelector('#vw-far-0'); i.value = 2000; i.dispatchEvent(new Event('input', { bubbles: true })); })()")
    check("chrome off: the far slider still sets the colour range", page.evaluate("document.querySelector('#vw-far-0').nextElementSibling.textContent") == "2000 mm")
    page.fill("#vw-region-x0", "30"); page.fill("#vw-region-y0", "10"); page.fill("#vw-region-x1", "62"); page.fill("#vw-region-y1", "46")
    page.click("text=Set region")
    page.wait_for_function("document.querySelector('.vw-region-stat')", timeout=15000)
    check("chrome off: Set region sends the region and the reader answers with its numbers", page.evaluate("window.viewer.region") is not None)
    page.keyboard.press("Escape")
    check("chrome off: Escape closes Depth controls", page.get_attribute(btn, "aria-expanded") == "false" and not page.evaluate(VISIBLE, ".vw-fold-pop"))
    page.click(".vw-ov-btn")
    page.wait_for_function("(() => { const s = document.querySelector('.vw-pop .vw-det-summary'); return !!s && s.textContent.includes('boxes shown'); })()", timeout=15000)
    check("chrome off: the confidence floor and the boxes shown are in the Overlays popover, with the five switches",
          page.evaluate(VISIBLE, ".vw-pop #vw-det-min") and "boxes shown" in page.inner_text(".vw-pop .vw-det-summary")
          and page.evaluate("[...document.querySelectorAll('.vw-pop label:has(input[data-ov])')].map(l => l.textContent.trim())") == ["Boxes", "Labels", "Grid", "Region", "Nearest"])
    page.evaluate("(() => { const i = document.querySelector('#vw-det-min'); i.value = 0.9; i.dispatchEvent(new Event('input', { bubbles: true })); })()")
    check("chrome off: the confidence floor still hides boxes in the page", page.evaluate("window.viewer.debug.overlay.min") == 0.9 and page.evaluate("window.viewer.debug.overlay.shown") < 3)
    check("chrome off: no console error or failed request", not problems, problems)
    ctx.close()

    ctx, page, problems, rpcs = mounted(browser, url, {"chrome": False}, controls=True)
    check("chrome off without views or overlays has no tool bar to hold the controls, so the viewer is as it was",
          page.locator(".vw-header").count() == 1 and page.locator(".vw-fold-btn").count() == 0 and page.evaluate(VISIBLE, "#vw-near-0") and page.evaluate(VISIBLE, ".vw-stats"))
    ctx.close()


RAMP = """(i) => { const css = getComputedStyle(document.documentElement), st = [];
  for (let k = 1; k <= 9; k++) { const v = parseInt(/^#([0-9a-f]{6})/i.exec(css.getPropertyValue('--ramp-seq-' + k).trim())[1], 16); st.push([v >> 16, (v >> 8) & 255, v & 255]); }
  const p = (i / 255) * 8, a = Math.min(Math.floor(p), 7), f = p - a; return st[a].map((x, c) => Math.round(x + (st[a + 1][c] - x) * f)); }"""
PIXEL = """([x, y]) => { const c = document.querySelector('[data-topic="/cam/depth"] canvas'); return [...c.getContext('2d').getImageData(x, y, 1, 1).data].slice(0, 3); }"""
HOVER = """(([x, y]) => { const c = document.querySelector('[data-topic="/cam/depth"] canvas'), r = c.getBoundingClientRect();
  c.dispatchEvent(new PointerEvent('pointermove', { clientX: r.left + (x + 0.5) / c.width * r.width, clientY: r.top + (y + 0.5) / c.height * r.height, bubbles: true }));
  return document.querySelector('[data-topic="/cam/depth"] .vw-readout').innerText; })"""


def error_within_rounding(shown_e, shown_z, e1m):
    """Whether a readout's error (shown to 0.1 mm) is e1m * Z^2 for some Z that rounds to the shown Z (shown to 0.01 m): the bounds come from the shown numbers, not from a fixed tolerance."""
    lo, hi = e1m * (shown_z - 0.005) ** 2, e1m * (shown_z + 0.005) ** 2
    return lo - 0.05 - 1e-9 <= shown_e <= hi + 0.05 + 1e-9


def wall_mm(page):
    """The depth the fake's flat wall reads near pixel (40, 30): the readout of the viewer as it is by default, one reading to compare the scale's colours and numbers with."""
    return int(re.search(r": (\d+) mm", page.evaluate(HOVER, [40, 30])).group(1))


def scale_checks(browser, url):
    """`depthScale` and `depthError` (CONTRACT.md "The depth scale", "The depth error"): off by default; the colours spaced by 1 / distance between the limits with the pixels outside them shaded
    and no number read there; the legend with its ticks at 1 / distance; a near limit alone; the readout's error lines, labelled; the disparity error control. The default stays as it was."""
    ctx, page, problems, rpcs = mounted(browser, url, {"views": True, "overlays": True, "chrome": False}, controls=True)
    page.wait_for_function("window.viewer.stats && window.viewer.stats.streams.depth", timeout=30000)
    page.click('[data-view-button="depth"]')
    page.wait_for_function("window.viewer.counters.depthUploads > 1", timeout=15000)
    check("depth scale: off by default, no legend and the readout as before",
          page.evaluate("window.viewer.depthScale") is None and page.evaluate("window.viewer.depthError") is None and page.locator(".vw-scale, .vw-err-ctl").count() == 0
          and re.fullmatch(r"x \d+, y \d+: \d+ mm", page.evaluate(HOVER, [40, 30]).strip()) is not None)
    z = wall_mm(page)
    check("depth scale: the fake's wall is about a metre (the checks below are made around it)", 900 <= z <= 1100, z)
    before = page.evaluate(SAMPLE)
    page.evaluate("window.viewer.setDepthScale({ mode: 'inverse', near_m: 0.8, far_m: 12 })")
    page.wait_for_function("window.viewer.counters.depthUploads > 0 && document.querySelector('.vw-scale')", timeout=15000)
    settle(page, 400)
    rgb = page.evaluate(PIXEL, [40, 30])
    idx = int((1 - (1 / z - 1 / 12000) / (1 / 800 - 1 / 12000)) * 255)   # the wall's noise is 2 mm, which moves the index by about 0.2 a millimetre: a window of 3 holds a reading of 1 m +- 14 mm
    check("depth scale: a pixel in range is coloured by 1 / distance between the limits (0.8 m to 12 m): the ramp's colour at 255 * (1 - (1/Z - 1/far) / (1/near - 1/far))",
          rgb in ([page.evaluate(RAMP, i) for i in range(idx - 3, idx + 4)]), [rgb, z, idx])
    check("depth scale: spaced by 1 / distance, not by distance (a wall at 1 m of a linear 0.8 to 12 m scale is at index 4; spaced by 1 / distance it is at 54)", 40 < idx < 70, idx)
    check("depth scale: the hole (no reading) is still black", page.evaluate(PIXEL, [10, 10]) == [0, 0, 0])
    text = page.evaluate(HOVER, [40, 30]).replace("\n", " ").strip()
    check("depth scale: the readout of a pixel in range is its distance with no error line when no error model is given", re.fullmatch(r"x 40, y 30 [01]\.\d\d m", text) is not None, text)
    legend = page.evaluate("""(() => { const l = document.querySelector('.vw-scale'); return { near: l.dataset.near, far: l.dataset.far, ticks: [...l.querySelectorAll('.vw-scale-tick')].map(t => [+t.dataset.z, parseFloat(t.style.left)]),
        ends: [l.querySelector('[data-k=near]').textContent, l.querySelector('[data-k=far]').textContent], caps: l.querySelectorAll('.vw-scale-cap').length, box: l.getBoundingClientRect().toJSON(), stage: l.parentElement.getBoundingClientRect().toJSON() }; })()""")
    check("depth scale: the legend names the limits (0.8 m, 12 m) and has a hatched cap beyond each", legend["near"] == "0.8" and legend["far"] == "12" and legend["ends"] == ["0.8 m", "12 m"] and legend["caps"] == 2, legend)
    check("depth scale: the legend's ticks are at 1 / distance along the bar (1 m, 2 m), not at equal steps",
          legend["ticks"] and all(abs(l - 100 * (1 / 0.8 - 1 / zz) / (1 / 0.8 - 1 / 12)) < 0.2 for zz, l in legend["ticks"]) and {1, 2} <= {t[0] for t in legend["ticks"]}, legend["ticks"])
    check("depth scale: the legend is inside the frame", legend["box"]["x"] >= legend["stage"]["x"] and legend["box"]["right"] <= legend["stage"]["right"] + 1 and legend["box"]["bottom"] <= legend["stage"]["bottom"], legend)

    page.evaluate("window.viewer.setDepthScale({ mode: 'inverse', near_m: 1.5, far_m: 12 })")
    settle(page, 400)
    a, b = page.evaluate(PIXEL, [40, 30]), page.evaluate(PIXEL, [44, 30])
    shades = page.evaluate("""(() => { const css = getComputedStyle(document.documentElement), h = (n) => { const v = parseInt(/^#([0-9a-f]{6})/i.exec(css.getPropertyValue(n).trim())[1], 16); return [v >> 16, (v >> 8) & 255, v & 255]; }; return [h('--surface-3'), h('--text-3')]; })()""")
    check("depth scale: a pixel nearer than the near limit is shaded (a hatch of the surface and the muted text colours), not coloured", a in shades and b in shades, [a, b, shades])
    text = page.evaluate(HOVER, [40, 30]).replace("\n", " ")
    check("depth scale: the readout of a shaded pixel says nearer than 1.5 m, shaded, and gives no distance", "nearer than 1.50 m: shaded, no reading" in text and not re.search(r"\d\.\d\d m", text.replace("1.50 m", "")), text)
    page.evaluate("window.viewer.setDepthScale({ mode: 'inverse', near_m: 0.3, far_m: 0.9 })")
    settle(page, 400)
    text = page.evaluate(HOVER, [40, 30]).replace("\n", " ")
    check("depth scale: a pixel beyond the far limit is shaded too, and the readout says beyond 0.9 m with no distance", page.evaluate(PIXEL, [40, 30]) in shades and "beyond 0.90 m: shaded, no reading" in text and not re.search(r"\d\.\d\d m", text.replace("0.90 m", "")), text)

    page.evaluate("window.viewer.setDepthScale({ mode: 'inverse', near_m: 0.175, far_m: null })")
    settle(page, 400)
    rgb = page.evaluate(PIXEL, [40, 30])
    idx = int((1 - (0.175 * 1000 / z)) * 255)
    legend = page.evaluate("""(() => { const l = document.querySelector('.vw-scale'); return { far: l.dataset.far, caps: l.querySelectorAll('.vw-scale-cap').length, end: l.querySelector('[data-k=far]').textContent,
        ticks: [...l.querySelectorAll('.vw-scale-tick')].map(t => [+t.dataset.z, parseFloat(t.style.left)]) }; })()""")
    check("depth scale: with a near limit only (no far_m) the colours run from the limit outward by 1 / distance and nothing is shaded far away",
          rgb in [page.evaluate(RAMP, i) for i in range(idx - 3, idx + 4)] and page.evaluate("window.viewer.depthScale.far_m") is None, [rgb, idx])
    check("depth scale: a near limit only has one hatched cap, says there is no far limit and draws its ticks at 1 - near / distance",
          legend["far"] == "none" and legend["caps"] == 1 and legend["end"] == "no far limit" and legend["ticks"] and all(abs(l - 100 * (1 - 0.175 / zz)) < 0.2 for zz, l in legend["ticks"]), legend)
    page.evaluate("window.viewer.setDepthScale({ mode: 'linear', near_m: 1 })")
    check("depth scale: a value that is not an inverse scale is no scale (off, legend gone)", page.evaluate("window.viewer.depthScale") is None and page.locator(".vw-scale").count() == 0)

    page.evaluate("window.viewer.setDepthScale({ mode: 'inverse', near_m: 0.8, far_m: 12 })")
    page.evaluate("""window.__dd = []; window.viewer.setDepthError({ dd_px: 0.125, label: 'assumed', models: [{ label: 'nominal', error_at_1m_mm: 3.854 }, { label: 'calibrated', error_at_1m_mm: 3.5 }],
        onDd: async (v) => { window.__dd.push(v); window.viewer.setDepthError({ dd_px: v, label: 'assumed', models: [{ label: 'nominal', error_at_1m_mm: 3.854 * v / 0.125 }] }); } })""")
    settle(page, 300)
    lines = page.evaluate(HOVER, [40, 30]).split("\n")
    z = wall_mm_scaled = float(re.search(r"(\d\.\d\d) m", lines[1]).group(1))
    check("depth error: the readout is the distance and the error of each model, labelled: 'N.NN m \u00b1 E mm nominal', then 'calibrated', then the disparity error, assumed",
          re.fullmatch(r"\d\.\d\d m \u00b1 \d+\.\d mm nominal", lines[1]) and re.fullmatch(r"\d\.\d\d m \u00b1 \d+\.\d mm calibrated", lines[2]) and lines[3] == "dd 0.125 px assumed", lines)
    got = float(re.search(r"\u00b1 ([\d.]+) mm nominal", lines[1]).group(1))
    check("depth error: the number is the API's error at 1 m times the distance squared (3.854 mm at 1 m)", error_within_rounding(got, z, 3.854), [got, z])
    page.click(".vw-fold-btn")
    page.wait_for_selector(".vw-fold-pop .vw-err-ctl input", state="visible")
    check("depth error: Depth controls has the disparity error, 0.125 px, labelled assumed",
          page.input_value(".vw-err-ctl input") == "0.125" and "assumed" in page.inner_text(".vw-err-ctl") and page.get_attribute(".vw-err-ctl input", "type") == "number")
    page.fill(".vw-err-ctl input", "0.25")
    page.dispatch_event(".vw-err-ctl input", "change")
    page.wait_for_function("window.__dd.length === 1", timeout=5000)      # the page's request has come, carrying the new dd
    lines = page.evaluate(HOVER, [40, 30]).split("\n")
    for _ in range(50):      # the viewer's answer to the page's call (setDepthError) is an end state: the readout's last line names the new dd
        if lines[-1] == "dd 0.25 px assumed":
            break
        settle(page, 100)
        lines = page.evaluate(HOVER, [40, 30]).split("\n")
    got2 = float(re.search(r"\u00b1 ([\d.]+) mm nominal", lines[1]).group(1))
    z2 = float(re.search(r"(\d\.\d\d) m", lines[1]).group(1))   # the wall's noise moves the depth between two hovers: the error is compared at its own shown distance
    check("depth error: changing it asks the page (0.25) once, and the readout's error is the new API answer (7.708 mm at 1 m) times the shown distance squared, within the display rounding",
          page.evaluate("window.__dd") == [0.25] and error_within_rounding(got2, z2, 3.854 * 0.25 / 0.125) and lines[-1] == "dd 0.25 px assumed" and len(lines) == 3, [page.evaluate("window.__dd"), lines])
    page.keyboard.press("Escape")
    page.evaluate("window.viewer.setDepthError(null); window.viewer.setDepthScale(null)")
    check("depth error: cleared, the readout is as it was and the control and legend are gone",
          re.fullmatch(r"x \d+, y \d+: \d+ mm", page.evaluate(HOVER, [40, 30]).strip()) is not None and page.locator(".vw-scale").count() == 0 and not page.evaluate(VISIBLE, ".vw-err-ctl"))
    rules_held(page, "depth scale", before)
    check("depth scale: no console error or failed request", not problems, problems)
    ctx.close()

    ctx, page, problems, rpcs = mounted(browser, url, {"views": True, "chrome": False, "depthScale": {"mode": "inverse", "near_m": 0.8, "far_m": 12}}, controls=True)
    page.wait_for_selector(".vw-scale", state="attached", timeout=15000)
    check("depth scale: the mount option draws it from the first frame", page.evaluate("window.viewer.depthScale.near_m") == 0.8 and page.locator(".vw-scale").count() == 1)
    check("depth scale: no console error or failed request (mount option)", not problems, problems)
    ctx.close()


def ruler_checks(browser, url):
    """`setRuler` (CONTRACT.md "The ruler"): off by default; two clicks on the colour image give the page the two points in the image's own pixels and the image's size, drawn as a line with a
    cross at each end; a third click starts again; cleared, the overlay and the cursor are gone and a click does nothing. The default colour panel is as it was."""
    ctx, page, problems, rpcs = mounted(browser, url, {"views": True, "overlays": True, "chrome": False}, controls=True)
    page.click('[data-view-button="colour"]')
    settle(page, 300)
    check("ruler: off by default: no ruler, no overlay, and a click on the colour image does nothing", page.evaluate("window.viewer.ruler") is None and page.locator(".vw-rulerov").count() == 0)
    size = page.evaluate("(() => { const c = document.querySelector('[data-topic=\"/cam/color\"] canvas.vw-canvas'); return [c.width, c.height]; })()")
    page.evaluate("""window.__picked = []; window.viewer.setRuler({ onPoints: (p) => window.__picked.push(p) })""")
    check("ruler: set, the panel has an overlay and says how to use it (the cursor is a cross)", page.locator(f"{COLOUR} .vw-rulerov").count() == 1
          and page.evaluate("getComputedStyle(document.querySelector('[data-topic=\"/cam/color\"] .vw-stage')).cursor") == "crosshair" and page.evaluate("window.viewer.ruler.points.length") == 0)

    def at(fx, fy):
        r = page.evaluate("(() => { const r = document.querySelector('[data-topic=\"/cam/color\"] canvas.vw-canvas').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
        page.mouse.click(r[0] + fx * r[2], r[1] + fy * r[3])
        return fx * size[0], fy * size[1]

    ax, ay = at(0.25, 0.5)
    first = page.evaluate("window.viewer.ruler")
    check("ruler: the first click is one point, in the image's own pixels, and the page has not been called yet",
          len(first["points"]) == 1 and abs(first["points"][0]["x"] - ax) < 0.6 and abs(first["points"][0]["y"] - ay) < 0.6 and page.evaluate("window.__picked.length") == 0, first)
    bx, by = at(0.75, 0.5)
    got = page.evaluate("window.__picked")
    check("ruler: the second click gives the page both points and the image's size, once", len(got) == 1 and (got[0]["width"], got[0]["height"]) == tuple(size)
          and abs(got[0]["x1"] - ax) < 0.6 and abs(got[0]["y1"] - ay) < 0.6 and abs(got[0]["x2"] - bx) < 0.6 and abs(got[0]["y2"] - by) < 0.6, got)
    line = page.evaluate("""(() => { const s = document.querySelector('[data-topic="/cam/color"] .vw-rulerov'), l = s.querySelector('line'); return { vb: s.getAttribute('viewBox'), x1: +l.getAttribute('x1'), x2: +l.getAttribute('x2'),
        y1: +l.getAttribute('y1'), crosses: s.querySelectorAll('path').length }; })()""")
    check("ruler: a line between the two points is drawn in the image's own coordinates, with a cross at each end", line["vb"] == f"0 0 {size[0]} {size[1]}" and abs(line["x1"] - ax) < 0.6 and abs(line["x2"] - bx) < 0.6 and line["crosses"] == 2, line)
    at(0.5, 0.25)
    third = page.evaluate("window.viewer.ruler")
    check("ruler: a third click starts again: one point, the page is not called again", len(third["points"]) == 1 and page.evaluate("window.__picked.length") == 1 and page.locator(f"{COLOUR} .vw-rulerov line").count() == 0, third)
    page.evaluate("window.viewer.setRuler(null)")
    at(0.1, 0.1)
    check("ruler: cleared, the overlay and the cursor are gone and a click does nothing", page.evaluate("window.viewer.ruler") is None and page.locator(".vw-rulerov").count() == 0 and page.evaluate("window.__picked.length") == 1
          and page.evaluate("getComputedStyle(document.querySelector('[data-topic=\"/cam/color\"] .vw-stage')).cursor") != "crosshair")
    page.evaluate("window.viewer.setRuler({ onPoints: 'x' })")
    check("ruler: a value with no function to call is no ruler", page.evaluate("window.viewer.ruler") is None)
    check("ruler: no console error or failed request", not problems, problems)
    ctx.close()


def detection_extras_checks(browser, url):
    """`detectionHistory`, `modelPicture` and `pixelFootprint` (CONTRACT.md "The detection history, the model picture and the pixel footprint"): all opt-in. The reader has `model_input` running too."""
    ctx, page, problems, rpcs = mounted(browser, url, {})
    check("default: no detection history, no model picture, no footprint option, and no readout on the colour image",
          page.evaluate("[window.viewer.detections(), window.viewer.modelPictureCanvas(), window.viewer.pixelFootprint]") == [None, None, None] and page.locator("[data-readout=footprint]").count() == 0)
    page.wait_for_function("window.viewer.debug.panels.includes('/cam/color')", timeout=30000)
    page.wait_for_function("window.viewer.debug.panels.includes('/cam/model_input')", timeout=30000)
    settle(page, 800)
    topics = page.evaluate("[...document.querySelectorAll('.vw-panel[data-topic]')].map((p) => p.dataset.topic)")
    notes = page.evaluate("[...document.querySelectorAll('.vw-notes li')].map((n) => n.textContent)")
    check("default: the network's input picture is a panel of its own, as it was before `modelPicture`, with no note about it, and no canvas is kept for a page",
          "/cam/model_input" in topics and not any("model_input" in n for n in notes) and page.evaluate("[window.viewer.counters.modelPictures, window.viewer.modelPictureCanvas()]") == [0, None], [topics, notes])
    check("default: the colour image is still the one panel the boxes are over", page.evaluate("window.viewer.debug.overlay && window.viewer.debug.overlay.total") > 0 and topics.count("/cam/color") == 1, topics)
    check("default: no console error or failed request", not problems, problems)
    ctx.close()

    ctx, page, problems, rpcs = mounted(browser, url, {"views": True, "overlays": True, "chrome": False, "detectionHistory": {"seconds": 5}, "modelPicture": True})
    page.wait_for_function("window.viewer.counters.modelPictures > 1 && window.viewer.detections().history.length > 3", timeout=30000)
    got = page.evaluate("window.viewer.detections()")
    check("detections: the latest boxes carry class, confidence, distance and corners in the image's pixels, whatever the confidence floor",
          got["width"] == 64 and got["height"] == 48 and {b["label"] for b in got["boxes"]} >= {"block", "disc"}
          and all(0 <= b["confidence"] <= 1 and b["x1"] > b["x0"] and b["y1"] > b["y0"] and b["x1"] <= 64 for b in got["boxes"]), got["boxes"])
    check("detections: the history is a time and the boxes of each message, oldest first, inside the window",
          all(a[0] <= b[0] for a, b in zip(got["history"], got["history"][1:])) and got["clock"] - got["history"][0][0] <= 5.5 and all(isinstance(b["label"], str) for _, bs in got["history"] for b in bs))
    pic = page.evaluate("(() => { const c = window.viewer.modelPictureCanvas(); return c && [c.width, c.height]; })()")
    check("model picture: the network's input is a canvas of its own size, 48 x 36, and not a panel", pic == [48, 36] and "/cam/model_input" not in page.evaluate("[...document.querySelectorAll('.vw-panel[data-topic]')].map((p) => p.dataset.topic)"), pic)
    notes = page.evaluate("[...document.querySelectorAll('.vw-notes li')].map((n) => n.textContent)")
    check("model picture: with the option the note says the picture is on the page's own canvas, not a panel", any("/cam/model_input" in n and "modelPicture" in n for n in notes), notes)
    check("model picture: the colour image is still the one the boxes are over", page.evaluate("window.viewer.debug.overlay.total") > 0 and page.locator(f"{COLOUR} canvas.vw-canvas").count() == 1)
    check("detections: no console error or failed request", not problems, problems)
    ctx.close()

    ctx, page, problems, rpcs = mounted(browser, url, {"views": True, "overlays": True, "chrome": False})
    page.click('[data-view-button="colour"]')
    settle(page, 300)
    page.evaluate("window.viewer.setPixelFootprint({ mm_per_m: 2.0, f_text: 'f 58 px', f_label: 'measured', fallback_m: 2.0, fallback_label: 'assumed' })")
    check("footprint: set, the colour panel has a readout and the viewer says what it was given", page.locator(f"{COLOUR} [data-readout=footprint]").count() == 1
          and page.evaluate("window.viewer.pixelFootprint") == {"mm_per_m": 2.0, "fallback_m": 2.0})

    def hover(x, y):
        return page.evaluate("""([x, y]) => { const c = document.querySelector('[data-topic="/cam/color"] canvas.vw-canvas'), r = c.getBoundingClientRect();
            c.dispatchEvent(new PointerEvent('pointermove', { clientX: r.left + (x + 0.5) / c.width * r.width, clientY: r.top + (y + 0.5) / c.height * r.height, bubbles: true }));
            return document.querySelector('[data-topic="/cam/color"] [data-readout=footprint]').innerText; }""", [x, y]).split("\n")
    wall = hover(40, 30)
    check("footprint: over a pixel with a depth the footprint is the API's number of mm per metre times that depth, and the line says the depth is the cursor's and measured",
          re.fullmatch(r"this pixel covers (\d\.\d\d) mm at [01]\.\d\d m", wall[1]) and abs(float(wall[1].split()[3]) - 2.0 * float(wall[1].split()[6]) ) < 0.05 and "depth under the cursor, measured" in wall[2] and wall[3] == "f 58 px measured", wall)
    hole = hover(16, 16)
    check("footprint: over the hole (no depth) the distance is the one the page set and the line says so (assumed), 4.00 mm at 2.00 m",
          hole[1] == "this pixel covers 4.00 mm at 2.00 m" and "no depth here: the distance you set, assumed" in hole[2], hole)
    page.evaluate("window.viewer.setPixelFootprint({ mm_per_m: 2.0 })")
    check("footprint: with no fallback distance a pixel with no depth says so and gives no number", hover(16, 16)[1] == "no depth here and no distance set")
    page.evaluate("window.viewer.setPixelFootprint(null)")
    check("footprint: cleared, the readout is gone and the option reads null", page.locator("[data-readout=footprint]").count() == 0 and page.evaluate("window.viewer.pixelFootprint") is None)
    page.evaluate("window.viewer.setPixelFootprint({ mm_per_m: 'x' })")
    check("footprint: a value that is no number above 0 is no footprint", page.evaluate("window.viewer.pixelFootprint") is None and page.locator("[data-readout=footprint]").count() == 0)
    check("footprint: no console error or failed request", not problems, problems)
    ctx.close()


def depth_image_checks(browser, url):
    """`depthImage()` (CONTRACT.md "The depth image and a box's own position"): the latest depth frame as a copy, its size and its millimetres, null before one has come. The reader is the fake's, 64 x 48, a wall at 1000 mm and a hole of 0."""
    ctx, page, problems, rpcs = mounted(browser, url, {"views": True})
    page.wait_for_function("window.viewer.depthImage() !== null", timeout=30000)
    d = page.evaluate("(() => { const d = window.viewer.depthImage(); return { topic: d.topic, width: d.width, height: d.height, n: d.u16.length, type: d.u16.constructor.name, hole: d.u16[16 * d.width + 16], wall: d.u16[40 * d.width + 40], zeros: d.u16.filter((v) => v === 0).length }; })()")
    check("depthImage: the latest depth frame, contiguous, 64 x 48 uint16 samples of its own topic", (d["topic"], d["width"], d["height"], d["n"], d["type"]) == ("/cam/depth", 64, 48, 64 * 48, "Uint16Array"), d)
    check("depthImage: millimetres with 0 for no reading: the hole is 0 and the wall is near 1000", d["hole"] == 0 and 900 < d["wall"] < 1100 and d["zeros"] > 0, d)
    check("depthImage: a copy (changing it does not change the next one)", page.evaluate("(() => { const a = window.viewer.depthImage(); a.u16.fill(7); return window.viewer.depthImage().u16.some((v) => v !== 7); })()"))
    check("depthImage: no console error or failed request", not problems, problems)
    ctx.close()
    ctx, page, problems, rpcs = mounted(browser, url, {"detectionHistory": {"seconds": 5}})
    page.wait_for_function("window.viewer.detections().seen", timeout=30000)
    boxes = page.evaluate("window.viewer.detections().boxes")
    check("detections: a box with no position in its label has x_m, y_m and z_m null", boxes and all(b["x_m"] is None and b["y_m"] is None and b["z_m"] is None for b in boxes), boxes)
    ctx.close()


def spatial_checks(browser, url):
    """A reader whose detector gives each box its position (the fake's `spatial` flag): the label text carries it, `detections()` reads it back, and the picture's label does not show it."""
    ctx, page, problems, rpcs = mounted(browser, url, {"views": True, "overlays": True, "chrome": False, "detectionHistory": {"seconds": 5}})
    page.wait_for_function("window.viewer.detections().seen && window.viewer.detections().boxes.length > 0", timeout=30000)
    settle(page, 500)
    boxes = page.evaluate("window.viewer.detections().boxes")
    with_d = [b for b in boxes if b["distance_m"] is not None]
    check("spatial: a box with a distance has its position, in metres, z the distance", with_d and all(isinstance(b["x_m"], (int, float)) and isinstance(b["y_m"], (int, float)) and b["z_m"] == b["distance_m"] for b in with_d), boxes)
    check("spatial: the hole's box has a label with no distance and no position", all(b["x_m"] is None for b in boxes if b["distance_m"] is None), boxes)
    labels = page.evaluate("window.viewer.debug.overlay.labels")
    check("spatial: the reader's label text holds the position (the page reads it back from there)", any(re.search(r" x -?\d+\.\d{3} y -?\d+\.\d{3} z \d+\.\d{3} m$", t) for t in labels), labels)
    check("spatial: the label's confidence still reads (the floor and the class are not disturbed by the position)", all(b["confidence"] is not None and b["label"] in ("block", "disc") for b in boxes), boxes)
    check("spatial: no console error or failed request", not problems, problems)
    ctx.close()


def main():
    from playwright.sync_api import sync_playwright

    procs = []
    recordings = Path(tempfile.mkdtemp(prefix="viewer-extras-", dir=os.environ.get("TMPDIR")))
    try:
        reader, seen = start([str(VENV_BIN / "python"), str(SENSOR / "tests" / "serve_fake_drops.py"), str(recordings), "detections", "modelinput"], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(reader)
        view, v = start([str(VENV_BIN / "outpost-sensor"), "view", "--port", "0", "--ws", seen["browser face: "], "--control", seen["control seam: "], "--recordings", seen["recordings: "]], ["viewer: "])
        procs.append(view)
        url = v["viewer: "]
        (recordings / "spatial").mkdir()
        spatial, ss = start([str(VENV_BIN / "python"), str(SENSOR / "tests" / "serve_fake_drops.py"), str(recordings / "spatial"), "detections", "spatial"], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(spatial)
        sview, sv = start([str(VENV_BIN / "outpost-sensor"), "view", "--port", "0", "--ws", ss["browser face: "], "--control", ss["control seam: "], "--recordings", ss["recordings: "]], ["viewer: "])
        procs.append(sview)
        print("reader", seen["browser face: "], "page", url)
        with sync_playwright() as p:
            browser = launch(p)
            try:
                default_checks(browser, url)
                views_checks(browser, url)
                wipe_checks(browser, url)
                sbs_checks(browser, url)
                overlay_checks(browser, url)
                chrome_checks(browser, url)
                scale_checks(browser, url)
                ruler_checks(browser, url)
                detection_extras_checks(browser, url)
                depth_image_checks(browser, url)
                spatial_checks(browser, sv["viewer: "])
            finally:
                browser.close()
    finally:
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
        shutil.rmtree(recordings, ignore_errors=True)


if __name__ == "__main__":
    main()
    print("FAILED: " + ", ".join(failures) if failures else "ALL PASS")
    sys.exit(1 if failures else 0)
