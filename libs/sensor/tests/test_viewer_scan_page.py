"""The viewer's 2D scan panel in headless Chromium (ADR-0042 decision 8, libs/web/viewer/CONTRACT.md "The scan panel"): a stub that publishes foxglove.LaserScan on
/lidar/scan (serve_scan_stub.py: the Foxglove SDK's own server, no reader and no driver) and `outpost-sensor view` on free ports, both started as programs. The panel is
checked from what the page draws and counts: the points on the side of the sensor REP-103 puts them (a block at +y, the left, is drawn left of the centre, and nothing is
drawn on the right where the reading is +inf), REP-117's special values counted and not drawn, the ring scale and the view-range control, the limits from the channel's
metadata, the layout's order against the order the channels came in, and the DRAW RULES (one path and one fill per scan, never a fillRect or a node per point).

Run with the Observatory's venv (it has Playwright) after `uv sync` in libs/sensor, like test_viewer_page.py:
  cd apps/observatory && uv run --frozen python ../../libs/sensor/tests/test_viewer_scan_page.py
Not a unittest module. `make test-viewer-pages` runs it after test_viewer_page.py."""

import math
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_viewer_page as base  # noqa: E402  (the page test's helpers: launch, start, open_page, check, INSTRUMENT)
from scan_scene import Scene  # noqa: E402

from test_viewer_page import SENSOR, VENV_BIN, check, failures, launch, open_page, start  # noqa: E402

BEAMS, MIN_M, MAX_M = 360, 0.05, 12.0
C, MARGIN = 320, 34   # the canvas is 640 px a side, 34 px of margin (viewer.js SCAN_PX, SCAN_MARGIN_PX)
STUB = str(SENSOR / "tests" / "serve_scan_stub.py")

# the fill, stroke and rect calls the scan panel makes: the draw rules count them
CALLS = """
(() => {
  const n = { fill: 0, stroke: 0, rect: 0, arc: 0 };
  window.__scanCalls = n;
  for (const name of Object.keys(n)) { const f = CanvasRenderingContext2D.prototype[name]; CanvasRenderingContext2D.prototype[name] = function (...a) { n[name]++; return f.apply(this, a); }; }
})();
"""

# is there a pixel of the accent colour within `r` pixels of (x, y)? The accent is read from the page's own token, so the test follows the theme.
INK = """([x, y, r]) => {
  const probe = document.createElement('span'); probe.style.color = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(); document.body.append(probe);
  const [R, G, B] = getComputedStyle(probe).color.match(/\\d+/g).map(Number); probe.remove();
  const c = document.querySelector('canvas.vw-scan'), d = c.getContext('2d').getImageData(Math.round(x - r), Math.round(y - r), 2 * r + 1, 2 * r + 1).data;
  let hits = 0;
  for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 200 && Math.abs(d[i] - R) < 12 && Math.abs(d[i + 1] - G) < 12 && Math.abs(d[i + 2] - B) < 12) hits++;
  return hits;
}"""


def expected():
    """What the stub's scan holds, counted from the same Scene: (finite, +inf, -inf, NaN) beams."""
    scene, counts = Scene(), {"finite": 0, "far": 0, "near": 0, "invalid": 0}
    for i in range(BEAMS):
        r = scene.range_at(-math.pi + i * 2 * math.pi / BEAMS)
        counts["invalid" if r == 0 else "near" if r < MIN_M else "far" if r > MAX_M else "finite"] += 1
    return counts




def wait_scan(page, n=3):
    page.wait_for_function(f"window.viewer && window.viewer.counters.scanDraws >= {n}", timeout=30000)


def scan_checks(browser, url):
    ctx = browser.new_context(viewport={"width": 1100, "height": 900}, color_scheme="dark")
    ctx.add_init_script(base.INSTRUMENT)
    ctx.add_init_script(CALLS)
    page = ctx.new_page()
    problems = []
    page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
    page.on("console", lambda m: m.type == "error" and problems.append(f"console: {m.text}"))
    page.on("requestfailed", lambda r: problems.append(f"failed: {r.url}"))
    page.goto(url)
    wait_scan(page)
    want = expected()
    d = page.evaluate("window.viewer.debug.scan")
    check("the scan panel is made from the channel's schema (foxglove.LaserScan), its canvas square", page.locator('.vw-panel[data-topic="/lidar/scan"] canvas.vw-scan').count() == 1
          and page.evaluate("(() => { const c = document.querySelector('canvas.vw-scan'); return c.width === c.height; })()"), d)
    check("the channel is not listed under 'Channels not drawn'", page.locator(".vw-notes li").count() == 0, page.inner_text(".vw-notes"))
    check("REP-117's special values are counted and not drawn: +inf beyond the maximum, -inf nearer than the minimum, NaN invalid",
          (d["beams"], d["beyond"], d["near"], d["invalid"]) == (BEAMS, want["far"], want["near"], want["invalid"]) and d["drawn"] + d["outside"] == want["finite"], (d, want))
    check("the limits are the channel's metadata (the message has no field for them)", (d["min"], d["max"]) == (MIN_M, MAX_M) and page.get_attribute('.vw-panel[data-topic="/lidar/scan"] input[type=range]', "max") == "12", d)
    text = page.inner_text('.vw-panel[data-topic="/lidar/scan"] output.vw-readout')
    check("the readout says what the scan holds", f"{BEAMS} beams" in text and f"{want['invalid']} invalid" in text and "limits 0.05 to 12 m" in text, text)

    # the first scan sets the view to the next half metre out from the farthest finite reading (the 2 m wall); a ring is drawn every 0.5 m
    check("the view fits the first scan (the wall at 2 m) and the rings are 0.5 m apart", d["view"] == 2.0 and d["rings"] == [0.5, 1.0, 1.5, 2.0], (d["view"], d["rings"]))
    k = (C - MARGIN) / d["view"]
    left = page.evaluate(INK, [C - 0.8 * k, C - 6, 8])   # the block: 0.8 m at the bearing +90 degrees, which is +y: left of the centre, level with it
    right = page.evaluate(INK, [C + 0.8 * k, C - 6, 8])
    check("the block 0.8 m to the left (+y) is drawn left of the sensor, as REP-103 has it", left > 0, left)
    check("nothing is drawn on the right, where the reading is +inf", right == 0, right)
    diag = page.evaluate(INK, [C - 1.414 * k, C - 1.414 * k, 6])  # the wall at bearing +45: forward (up) and left
    mirror = page.evaluate(INK, [C + 1.414 * k, C - 1.414 * k, 6])  # the wall at bearing -45: forward and right
    check("the 2 m wall is drawn on both sides, forward (up the page)", diag > 0 and mirror > 0, (diag, mirror))
    gap = page.evaluate(INK, [C, C - 2 * k, 2])   # straight ahead the reading is -inf (0.03 m, nearer than the minimum): the wall has a gap there
    beside = page.evaluate(INK, [C - 2 * math.sin(math.radians(8)) * k, C - 2 * math.cos(math.radians(8)) * k, 3])
    check("the reading nearer than the minimum (-inf, straight ahead) is not drawn: a gap in the wall, which is drawn 8 degrees to its left", gap == 0 and beside > 0, (gap, beside))

    # the draw rules: one path and one fill for the points, one more for the sensor, one stroke for the rings, never a fillRect, a strokeRect or a node per point
    nodes = page.evaluate("document.querySelectorAll('.vw-panel[data-topic=\"/lidar/scan\"] *').length")
    a = page.evaluate("({ ...window.__scanCalls, scans: window.viewer.counters.scanDraws, calls: { ...window.__calls } })")
    time.sleep(1.2)
    b = page.evaluate("({ ...window.__scanCalls, scans: window.viewer.counters.scanDraws, calls: { ...window.__calls } })")
    scans = b["scans"] - a["scans"]
    check("draw rules: scans keep arriving and are drawn (latest wins: the page may drop some)", scans >= 3, (a["scans"], b["scans"]))
    check("draw rules: two fills (the points, the sensor) and one stroke (the rings) for each scan drawn", (b["fill"] - a["fill"], b["stroke"] - a["stroke"]) == (2 * scans, scans), (a, b))
    check("draw rules: a rect for each point drawn, in the one path, and no fillRect, strokeRect or putImageData", b["rect"] - a["rect"] == d["drawn"] * scans
          and all(b["calls"][n] - a["calls"][n] == 0 for n in ("fillRect", "strokeRect", "putImageData", "drawImage")), (b["rect"] - a["rect"], d["drawn"] * scans, b["calls"]))
    check("draw rules: the panel has the same DOM nodes after the scans as before: none for a point or a ring",
          page.evaluate("document.querySelectorAll('.vw-panel[data-topic=\"/lidar/scan\"] *').length") == nodes, nodes)

    # the view range
    page.evaluate("(() => { const i = document.querySelector('.vw-panel[data-topic=\"/lidar/scan\"] input[type=range]'); i.value = 5; i.dispatchEvent(new Event('input', { bubbles: true })); })()")
    page.wait_for_function("window.viewer.debug.scan.view === 5")
    d5 = page.evaluate("window.viewer.debug.scan")
    check("the view-range control sets the scale and the rings follow (1 m apart at 5 m)", d5["rings"] == [1.0, 2.0, 3.0, 4.0, 5.0], d5["rings"])
    check("the control's value is the page's: the next scans do not move it", (time.sleep(0.3), page.evaluate("window.viewer.debug.scan.view"))[1] == 5, d5["view"])
    labels = page.evaluate("window.__texts.filter((t) => /^\\d+(\\.\\d+)? m$/.test(t))")
    check("the rings are labelled in metres", {"1 m", "5 m", "0.5 m"} <= set(labels), sorted(set(labels)))

    # both themes: a theme switch draws the last scan again, with the other theme's tokens
    before = page.evaluate("window.viewer.counters.scanDraws")
    page.evaluate("document.documentElement.dataset.theme = 'light'")
    page.wait_for_function("(n) => window.viewer.counters.scanDraws > n", arg=before)
    check("light: the scan is drawn again in the other theme", page.evaluate(INK, [C - 0.8 * ((C - MARGIN) / 5), C - 6, 8]) > 0, page.evaluate("window.viewer.debug.scan.view"))
    check("no console error, page error or failed request", not problems, problems)
    ctx.close()


PROBE = """([x, y, r, token]) => {
  const probe = document.createElement('span'); probe.style.color = getComputedStyle(document.documentElement).getPropertyValue(token).trim(); document.body.append(probe);
  const [R, G, B] = getComputedStyle(probe).color.match(/\\d+/g).map(Number); probe.remove();
  const c = document.querySelector('canvas.vw-scan'), d = c.getContext('2d').getImageData(Math.round(x - r), Math.round(y - r), 2 * r + 1, 2 * r + 1).data;
  let hits = 0;
  for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 200 && Math.abs(d[i] - R) < 14 && Math.abs(d[i + 1] - G) < 14 && Math.abs(d[i + 2] - B) < 14) hits++;
  return hits;
}"""


def set_view(page, js, n=2):
    """Gives the viewer a scan view and waits for the next scans to be drawn with it."""
    before = page.evaluate("window.viewer.counters.scanDraws")
    page.evaluate(f"window.viewer.setScanView({js})")
    page.wait_for_function(f"window.viewer.counters.scanDraws >= {before + n}", timeout=15000)


def scan_view_checks(browser, url):
    """`setScanView` (CONTRACT.md "The scan view"): off by default and the panel is drawn as it was; the rings labelled with the gap between neighbouring points at that ring (the API's gap at 1 m times
    the ring's radius), the blind range as a dead circle with an inset at a 0.25 m view, and a bar on each point (the range accuracy along the beam, the spacing between samples across it), each by its own switch; one more stroke for each bar
    set and no rect, node or fillRect for a point."""
    ctx = browser.new_context(viewport={"width": 1100, "height": 900}, color_scheme="dark")
    ctx.add_init_script(base.INSTRUMENT)
    ctx.add_init_script(CALLS)
    page = ctx.new_page()
    problems = []
    page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
    page.on("console", lambda m: m.type == "error" and problems.append(f"console: {m.text}"))
    page.on("requestfailed", lambda r: problems.append(f"failed: {r.url}"))
    page.goto(url)
    wait_scan(page)
    d = page.evaluate("window.viewer.debug.scan")
    check("scan view: off by default (no scan view, ring labels are the metres alone, no inset)",
          page.evaluate("window.viewer.scanView") is None and d["ringLabels"] == ["0.5 m", "1 m", "1.5 m", "2 m"] and d["blind"] is None and d["bars"] == 0, d)

    gap = 12.566536
    set_view(page, f"{{ gap_at_1m_mm: {gap}, rings: true }}")
    d = page.evaluate("window.viewer.debug.scan")
    check("scan view rings: each ring is labelled with the gap there, the API's gap at 1 m times the ring's radius (6.3, 13, 19 and 25 mm at 0.5, 1, 1.5 and 2 m)",
          d["ringLabels"] == ["0.5 m \u00b7 6.3 mm", "1 m \u00b7 13 mm", "1.5 m \u00b7 19 mm", "2 m \u00b7 25 mm"] and "2 m \u00b7 25 mm" in page.evaluate("window.__texts"), d["ringLabels"])
    check("scan view rings: the readout says the gaps are between neighbouring points and what the step is from", "neighbouring points" in page.inner_text('.vw-panel[data-topic="/lidar/scan"] output.vw-readout'))
    page.evaluate("(() => { const i = document.querySelector('.vw-panel[data-topic=\"/lidar/scan\"] input[type=range]'); i.value = 5; i.dispatchEvent(new Event('input', { bubbles: true })); })()")
    page.wait_for_function("window.viewer.debug.scan.view === 5")
    check("scan view rings: the labels follow the view range (1 m apart at 5 m, 63 mm at 5 m)", page.evaluate("window.viewer.debug.scan.ringLabels")[-1] == "5 m \u00b7 63 mm", page.evaluate("window.viewer.debug.scan.ringLabels"))
    page.evaluate("window.viewer.setScanView({ gap_at_1m_mm: 12.566536, rings: false })")
    page.wait_for_function("window.viewer.debug.scan.ringLabels[0] === '1 m'", timeout=10000)
    check("scan view rings: switched off by its own flag the labels are the metres alone again", page.evaluate("window.viewer.debug.scan.ringLabels")[-1] == "5 m")

    # the blind range: a dead circle at the centre, true to scale, 3 px at least, and an inset at 0.25 m
    page.evaluate("(() => { const i = document.querySelector('.vw-panel[data-topic=\"/lidar/scan\"] input[type=range]'); i.value = 1; i.dispatchEvent(new Event('input', { bubbles: true })); })()")
    page.wait_for_function("window.viewer.debug.scan.view === 1")
    set_view(page, "{ blind_m: 0.05, blind: true }")
    d = page.evaluate("window.viewer.debug.scan")
    k = (C - MARGIN) / 1
    check("scan view blind: a dead circle of the blind range's radius at the centre (0.05 m at 286 px a metre is 14 px), and an inset at a 0.25 m view",
          d["blind"] is not None and abs(d["blind"]["radius_px"] - 0.05 * k) < 0.01 and d["blind"]["inset_view_m"] == 0.25 and d["blind"]["inset"] is True, d["blind"])
    check("scan view blind: the circle is drawn in the error colour at the centre", page.evaluate(PROBE, [C, C + 0.05 * k - 2, 1, "--status-error"]) > 0 or page.evaluate(PROBE, [C + 0.05 * k, C, 1, "--status-error"]) > 0)
    inset = page.evaluate("""(() => { const c = document.querySelector('canvas.vw-scan'), x = c.getContext('2d'); return { box: window.viewer.debug.scan.blind.box, a: x.getImageData(window.viewer.debug.scan.blind.box.x + 4, window.viewer.debug.scan.blind.box.y + 4, 1, 1).data[3],
        outside: x.getImageData(window.viewer.debug.scan.blind.box.x - 4, window.viewer.debug.scan.blind.box.y + 4, 1, 1).data[3] }; })()""")
    check("scan view blind: the inset is a box in the lower left of the canvas with a background; the pixel outside it is clear", inset["box"]["x"] < 80 and inset["box"]["y"] > 640 - 200 and inset["a"] > 200 and inset["outside"] == 0, inset)
    import math
    bx = inset["box"]
    corner = math.hypot(bx["x"] + bx["w"] - 320, bx["y"] - 320)   # the box's corner nearest the centre of the plot
    check(f"scan view blind: the inset is small ({bx['w']} px) and sits in the corner outside the outermost ring (its inner corner {corner:.0f} px from the centre, the ring at {320 - 34}): it covers no point of the scan",
          bx["w"] <= 110 and corner >= 320 - 34, [bx, corner])
    check("scan view blind: the inset says '5 cm' and '0.25 m view'", {"5 cm", "0.25 m view"} <= set(page.evaluate("window.__texts")), sorted(set(page.evaluate("window.__texts")))[:20])
    page.evaluate("window.viewer.setScanView({ blind_m: 0.001, blind: true })")
    page.wait_for_function("window.viewer.debug.scan.blind && window.viewer.debug.scan.blind.radius_px >= 3", timeout=10000)
    check("scan view blind: a circle too small to see is drawn 3 px at least, and the inset is where its true size is", page.evaluate("window.viewer.debug.scan.blind.radius_px") == 3)

    # error bars
    page.evaluate("window.viewer.setScanView(null)")
    set_view(page, "{ gap_at_1m_mm: 200, along_mm: 30, along: true, spacing: false }")
    d = page.evaluate("window.viewer.debug.scan")
    check("scan view bars: along the beam only: one bar for each point drawn", d["bars"] == d["drawn"] and d["drawn"] >= 7, d)
    # the block's beam straight left (bearing +90, 0.8 m): the along bar runs from 0.77 m to 0.83 m, 8.6 px each side of the point at 286 px a metre, outward along the beam (left)
    at = page.evaluate(PROBE, [C - 0.8 * k - 7, C, 1, "--data-plan"])
    check("scan view bars: the along-beam bar is drawn in the plan colour, 30 mm each side of the point along the beam (7 px past the point where the dot is 2)", at > 0, at)
    check("scan view bars: no spacing bar when it is switched off", page.evaluate(PROBE, [C - 0.8 * k, C - 15, 1, "--data-obstacle"]) == 0)
    set_view(page, "{ gap_at_1m_mm: 200, along_mm: 30, along: true, spacing: true }")
    # across the beam, the spacing bar: half the gap, the API's gap at 1 m times the range over two: 200 mm at 1 m, 160 mm at 0.8 m, 80 mm each side = 23 px
    check("scan view bars: across the beam is half the gap at that range (80 mm at 0.8 m, with 200 mm at 1 m: 23 px each side, perpendicular to the beam)",
          page.evaluate(PROBE, [C - 0.8 * k, C - 15, 1, "--data-obstacle"]) > 0 and page.evaluate(PROBE, [C - 0.8 * k, C + 15, 1, "--data-obstacle"]) > 0)
    page.evaluate("window.viewer.setScanView({ gap_at_1m_mm: 200, along: true, spacing: true })")
    page.wait_for_function("window.viewer.debug.scan.bars > 0 && window.viewer.debug.scan.barKinds.join() === 'spacing'", timeout=10000)
    check("scan view bars: a bar is not drawn for a value the page did not give (no along_mm: the spacing bar only)", page.evaluate("window.viewer.debug.scan.barKinds") == ["spacing"])

    # the draw rules with every part on: strokes for the rings and one for each kind of bar, a fill and a stroke for the dead circle and the inset's, never a rect, fillRect or node for a bar
    page.evaluate("window.viewer.setScanView({ gap_at_1m_mm: 12.566536, along_mm: 30, blind_m: 0.05, rings: true, blind: true, along: true, spacing: true })")
    page.wait_for_function("window.viewer.debug.scan.barKinds.length === 2 && window.viewer.debug.scan.blind", timeout=10000)
    nodes = page.evaluate("document.querySelectorAll('.vw-panel[data-topic=\"/lidar/scan\"] *').length")
    a = page.evaluate("({ ...window.__scanCalls, scans: window.viewer.counters.scanDraws, calls: { ...window.__calls } })")
    time.sleep(1.2)
    b = page.evaluate("({ ...window.__scanCalls, scans: window.viewer.counters.scanDraws, calls: { ...window.__calls } })")
    scans, d = b["scans"] - a["scans"], page.evaluate("window.viewer.debug.scan")
    check("scan view draw rules: scans keep arriving", scans >= 3, (a["scans"], b["scans"]))
    check("scan view draw rules: a rect for each point only (the bars are two strokes of one path each) and no fillRect, strokeRect or putImageData", b["rect"] - a["rect"] == d["drawn"] * scans
          and all(b["calls"][n] - a["calls"][n] == 0 for n in ("fillRect", "strokeRect", "putImageData")), (b["rect"] - a["rect"], d["drawn"] * scans, b["calls"]))
    check("scan view draw rules: the same DOM nodes as before: none for a bar, a ring or the inset", page.evaluate("document.querySelectorAll('.vw-panel[data-topic=\"/lidar/scan\"] *').length") == nodes, nodes)
    check("scan view draw rules: a bounded number of strokes for each scan (rings, the dead circle, the inset, two bars: at most 8)", 0 < (b["stroke"] - a["stroke"]) / scans <= 8, (b["stroke"] - a["stroke"], scans))

    page.evaluate("window.viewer.setScanView(null)")
    page.wait_for_function("window.viewer.debug.scan.bars === 0 && window.viewer.debug.scan.blind === null", timeout=10000)
    check("scan view: cleared, the panel is as it was", page.evaluate("window.viewer.scanView") is None)
    page.evaluate("window.viewer.setScanView({ gap_at_1m_mm: -1, along_mm: 'x' })")
    check("scan view: a value that is not a number above 0 is no scan view", page.evaluate("window.viewer.scanView") is None)
    check("scan view: no console error, page error or failed request", not problems, problems)
    ctx.close()

    ctx = browser.new_context(viewport={"width": 1100, "height": 900}, color_scheme="dark")
    ctx.add_init_script(base.INSTRUMENT)
    page = ctx.new_page()
    problems = []
    page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
    page.goto(url)
    wait_scan(page)
    check("scan view: a page that never calls setScanView has no inset and no bar (the draw is the old one)", page.evaluate("window.viewer.debug.scan.bars") == 0 and page.evaluate("window.viewer.debug.scan.blind") is None and not problems, problems)
    ctx.close()


def order_checks(browser, url):
    """The layout is the same whichever channel came first: the stub's scan comes a second before the colour and depth images, and the panels are depth, colour, scan."""
    ctx, page, problems, _ = open_page(browser, url)
    wait_scan(page, 1)
    page.wait_for_selector('.vw-panel[data-topic="/lidar/depth"] canvas', timeout=30000)
    page.wait_for_selector('.vw-panel[data-topic="/lidar/color"] canvas', timeout=30000)
    order = page.evaluate("[...document.querySelectorAll('.vw-panels > .vw-panel')].map((s) => s.dataset.topic)")
    check("the scan panel comes after the depth and colour panels, though its channel came first", order == ["/lidar/depth", "/lidar/color", "/lidar/scan"], order)
    check("no console error", not problems, problems)
    ctx.close()


def no_metadata_checks(browser, url):
    """A scan from a source that gives no limits (a recording from another tool) is drawn all the same, with the control's top at 20 m and no limits in the readout."""
    ctx, page, problems, _ = open_page(browser, url)
    wait_scan(page, 2)
    d = page.evaluate("window.viewer.debug.scan")
    text = page.inner_text('.vw-panel[data-topic="/lidar/scan"] output.vw-readout')
    check("without metadata: drawn, no limits known, the control goes to 20 m", d["drawn"] > 0 and d["min"] is None and d["max"] is None and "limits" not in text
          and page.get_attribute('.vw-panel[data-topic="/lidar/scan"] input[type=range]', "max") == "20", (d, text))
    check("without metadata: no console error", not problems, problems)
    ctx.close()


def main():
    from playwright.sync_api import sync_playwright

    procs = []
    try:
        views = {}
        for label, flags in (("plain", []), ("images", ["images"]), ("nometa", ["nometa"])):
            stub, seen = start([str(VENV_BIN / "python"), STUB, *flags], ["browser face: "])
            procs.append(stub)
            view, v = start([str(VENV_BIN / "outpost-sensor"), "view", "--port", "0", "--ws", seen["browser face: "]], ["viewer: "])
            procs.append(view)
            views[label] = v["viewer: "]
        with sync_playwright() as p:
            browser = launch(p)
            try:
                scan_checks(browser, views["plain"])
                scan_view_checks(browser, views["plain"])
                order_checks(browser, views["images"])
                no_metadata_checks(browser, views["nometa"])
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


if __name__ == "__main__":
    main()
    print("FAILED: " + ", ".join(failures) if failures else "ALL PASS")
    sys.exit(1 if failures else 0)
