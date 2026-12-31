"""The viewer's standalone page in headless Chromium (ADR-0042 decision 10, VIEWER-PLATFORM-PLAN step 5a): a reader over the fake device
(depth and colour, three frames of depth never delivered) and `outpost-sensor view` on free ports, both started as programs; the page opened
and checked: the panels draw, the stats and the header come from the source, and the DRAW RULES hold (one upload per image frame, never a draw
per pixel; the point cloud's geometry made once and updated in place; a frame the page is too slow for is dropped, not queued).

Run with the Observatory's venv (it has Playwright) after `uv sync` in libs/sensor, which this needs for the reader's venv:
  cd apps/observatory && uv run --frozen python ../../libs/sensor/tests/test_viewer_page.py
Not a unittest module: the sensor's own `unittest discover` finds nothing here. `make test-viewer-pages` runs it."""

import ast
import http.client
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seek_stub  # noqa: E402  (the stand-in for the Observatory's seek API, in this folder)

SENSOR = Path(__file__).resolve().parents[1]
VENV_BIN = SENSOR / ".venv" / "bin"
failures = []
RANGES = []  # (method, Range header, URL) of every request for a recording


def opening_count(reader, t0):
    """How many messages the file source emits when it opens: the latest of each channel within 250 ms, and for the calibration channel (a message for each image
    stream) the latest four (viewer/mcap.js CALIBRATIONS_PER_SEEK)."""
    seen = {}
    for _, ch, m in reader.iter_messages():
        if (m.log_time - t0) / 1e6 <= 250:
            seen[ch.topic] = seen.get(ch.topic, 0) + 1
    return sum(min(n, 4 if topic.endswith("/calibration") else 1) for topic, n in seen.items())


def until_recorded(seam, seconds, timeout=15.0):
    """Wait until the reader's own recording clock says `seconds`, not for a sleep that may be shorter than the recording's start-up."""
    deadline = time.monotonic() + timeout
    while seam.call("record.status").get("elapsed_s", 0) < seconds:
        if time.monotonic() > deadline:
            raise AssertionError(f"the recording was not {seconds} s long after {timeout} s")
        time.sleep(0.05)


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def launch(p):
    """The Observatory's way to a Chromium (apps/observatory/src/observatory/shots.py), restated: outpost_sensor's tests may not import an app."""
    path = os.environ.get("OBSERVATORY_CHROMIUM", "").strip()
    if not path and os.environ.get("CI", "").lower() != "true" and Path("/usr/bin/chromium").exists():
        path = "/usr/bin/chromium"
    return p.chromium.launch(executable_path=path or None, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--no-sandbox"])


def start(argv, wait_for):
    """A program of the sensor's venv, started with its own PID, read until it has printed every line in `wait_for`."""
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    seen = {}
    deadline = time.monotonic() + 30
    while len(seen) < len(wait_for):
        if time.monotonic() > deadline or (line := proc.stdout.readline()) == "":
            proc.kill()
            raise RuntimeError(f"{argv}: did not print {wait_for}; got {seen}")
        for key in wait_for:
            if line.startswith(key):
                seen[key] = line[len(key):].strip()
    return proc, seen


# counts what an image draw could cost: instrumented before the page's own scripts run
INSTRUMENT = """
(() => {
  const calls = { putImageData: 0, fillRect: 0, drawImage: 0, texImage2D: 0, texSubImage2D: 0, strokeRect: 0, fillText: 0 };
  window.__calls = calls;
  window.__texts = [];   // what the overlay wrote, in order: the labels
  const wrap = (proto, name) => { const f = proto && proto[name]; if (f) proto[name] = function (...a) { calls[name]++; if (name === 'fillText' && window.__texts.length < 400) window.__texts.push(a[0]); return f.apply(this, a); }; };
  for (const n of ['putImageData', 'fillRect', 'drawImage', 'strokeRect', 'fillText']) wrap(CanvasRenderingContext2D.prototype, n);
  for (const n of ['texImage2D', 'texSubImage2D']) { wrap(WebGLRenderingContext.prototype, n); wrap(WebGL2RenderingContext.prototype, n); }
})();
"""

SAMPLE = """() => ({ calls: { ...window.__calls }, counters: { ...window.viewer.counters }, geometry: window.viewer.debug.cloudGeometryId })"""


def main():
    from playwright.sync_api import sync_playwright

    procs = []
    every = Path(tempfile.mkdtemp(prefix="viewer-every-", dir=os.environ.get("TMPDIR")))
    recordings = Path(tempfile.mkdtemp(prefix="viewer-recordings-", dir=os.environ.get("TMPDIR")))
    det_recordings = Path(tempfile.mkdtemp(prefix="viewer-detections-", dir=os.environ.get("TMPDIR")))
    try:
        reader, seen = start([str(VENV_BIN / "python"), str(SENSOR / "tests" / "serve_fake_drops.py"), str(recordings), "noinference"], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(reader)
        # a second reader whose camera runs a model and whose detections stream is on, with its own recordings folder and its own `view`
        det_reader, dseen = start([str(VENV_BIN / "python"), str(SENSOR / "tests" / "serve_fake_drops.py"), str(det_recordings), "detections"], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(det_reader)
        det_view, dv = start([str(VENV_BIN / "outpost-sensor"), "view", "--port", "0", "--ws", dseen["browser face: "], "--control", dseen["control seam: "], "--recordings", dseen["recordings: "]], ["viewer: "])
        procs.append(det_view)
        ws, control = seen["browser face: "], seen["control seam: "]
        view, v = start([str(VENV_BIN / "outpost-sensor"), "view", "--port", "0", "--ws", ws, "--control", control, "--recordings", seen["recordings: "]], ["viewer: "])
        procs.append(view)
        view_only, vo = start([str(VENV_BIN / "outpost-sensor"), "view", "--port", "0", "--ws", ws], ["viewer: "])
        procs.append(view_only)
        url, url_only = v["viewer: "], vo["viewer: "]
        print("reader", ws, control, "page", url, "view only", url_only)

        with sync_playwright() as p:
            browser = launch(p)
            try:
                page_checks(browser, url, url_only)
                shell_checks(browser, url)
                replay_checks(browser, url, control, recordings, seen["recordings: "])
                prefix_checks(browser, url, recordings, seen["recordings: "])
                detection_checks(browser, dv["viewer: "], dseen["control seam: "], det_recordings)
                run_checks(browser, dseen["control seam: "], det_recordings, every)
                order_checks(browser, url, control)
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
        shutil.rmtree(det_recordings, ignore_errors=True)
        shutil.rmtree(every, ignore_errors=True)


def open_page(browser, url, scheme="dark"):
    ctx = browser.new_context(viewport={"width": 1100, "height": 900}, color_scheme=scheme)
    ctx.add_init_script(INSTRUMENT)
    page = ctx.new_page()
    problems = []
    page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
    page.on("console", lambda m: m.type == "error" and problems.append(f"console: {m.text}"))
    page.on("requestfailed", lambda r: problems.append(f"failed: {r.url}"))
    page.on("response", lambda r: r.status >= 400 and problems.append(f"{r.status}: {r.url}"))
    rpcs = []
    page.on("request", lambda r: r.url.endswith("/rpc") and rpcs.append(r.post_data))
    page.on("request", lambda r: ".mcap" in r.url and "?recording=" not in r.url and RANGES.append((r.method, r.headers.get("range"), r.url)))
    page.goto(url)
    return ctx, page, problems, rpcs


def shell_checks(browser, url):
    """E5: the page is dressed as the Workshop's pages are: the shared head (tokens, fonts, ui), a top bar with a brand and the theme switch in its slot, the
    shared theme key rl.theme (read before the page paints) and the shared font size, in both themes and at 390 px."""
    for scheme in ("dark", "light"):
        ctx, page, problems, rpcs = open_page(browser, url, scheme)
        page.wait_for_selector("#theme")
        page.wait_for_function("(t) => document.querySelector('#theme').textContent === t", arg="Dark" if scheme == "light" else "Light")  # the page's script has wired the switch
        sheets = page.evaluate("[...document.querySelectorAll('link[rel=stylesheet]')].map(l => new URL(l.href).pathname.split('/').pop())")
        check(f"{scheme}: the page's head links the shared tokens, fonts and ui sheets, as the Workshop's pages do (the viewer adds its own once it mounts)", sheets[:3] == ["tokens.css", "fonts.css", "ui.css"], sheets)
        bar = page.evaluate("""(() => { const h = document.querySelector('header.top.ui-topbar'); return h && { brand: h.querySelector('[data-slot=brand] a.ui-brand').textContent,
            theme: !!h.querySelector('[data-slot=theme] button#theme'), nav: !!h.querySelector('[data-slot=nav]') }; })()""")
        check(f"{scheme}: a top bar with the brand and the theme switch in its slot", bool(bar) and bar["brand"] == "outpost-sensor" and bar["theme"] and bar["nav"], bar)
        sizes = page.evaluate("[getComputedStyle(document.body).fontSize, getComputedStyle(document.querySelector('.ui-topbar')).fontSize, getComputedStyle(document.documentElement).getPropertyValue('--fs-base')]")
        check(f"{scheme}: the page's text is the token's size, not a size of its own", sizes[0] == sizes[1] == sizes[2].strip(), sizes)
        check(f"{scheme}: the switch is the Workshop's: a plain button saying what it will switch to, with no aria-pressed",
              page.get_attribute("#theme", "aria-pressed") is None and page.inner_text("#theme") == ("Dark" if scheme == "light" else "Light"), page.inner_text("#theme"))
        if scheme == "dark":
            page.wait_for_function("window.viewer")  # mounted: the page is at rest, so a second page is not a navigation away from a load in flight
            page.click("#theme")
            flipped = page.evaluate("[document.documentElement.dataset.theme, localStorage.getItem('rl.theme')]")
            again = ctx.new_page()
            again.goto(url)
            again.wait_for_selector("#theme")
            kept = again.evaluate("document.documentElement.dataset.theme")
            check("dark: the switch keeps the theme under the shared key rl.theme, and a new page opens in it, set before it paints", flipped == ["light", "light"] and kept == "light", [flipped, kept])
            again.close()
        check(f"{scheme}: the page has no console error or failed request", not problems, problems)
        ctx.close()
    ctx = browser.new_context(viewport={"width": 390, "height": 800})
    page = ctx.new_page()
    page.goto(url)
    page.wait_for_selector("#theme")
    page.wait_for_selector('.vw-panel[data-topic="/cam/depth"] canvas', timeout=30000)
    page.evaluate("document.fonts.ready.then(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))")
    w = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
    check("390 px: the page does not scroll sideways and the top bar is on screen", w[0] <= w[1] and page.evaluate("document.querySelector('#theme').getBoundingClientRect().right") <= w[1], w)
    ctx.close()


class PrefixProxy(http.server.ThreadingHTTPServer):
    """`PREFIX/x` forwarded to `view` as `/x`, with the Host it accepts as its own; a request outside PREFIX is answered 404 and written down in `outside`."""
    daemon_threads = True

    def __init__(self, upstream, prefix):
        self.upstream, self.prefix, self.outside = upstream, prefix, []
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def handle_one(self):
                path = self.path
                if not (path == outer.prefix or path.startswith(outer.prefix + "/")):
                    outer.outside.append(path)
                    body = b"outside the prefix"
                    self.send_response(404)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                headers = {k: v for k, v in self.headers.items() if k.lower() in ("range", "content-type", "accept")}
                headers["Host"] = f"127.0.0.1:{outer.upstream}"
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) if self.command == "POST" else None
                conn = http.client.HTTPConnection("127.0.0.1", outer.upstream, timeout=30)
                conn.request(self.command, path[len(outer.prefix):] or "/", body=body, headers=headers)
                r = conn.getresponse()
                data = r.read()
                conn.close()
                self.send_response(r.status)
                for k in ("Content-Type", "Content-Range", "Accept-Ranges", "X-Log-Time-Ns", "X-Publish-Time-Ns", "X-Index"):
                    if r.getheader(k):
                        self.send_header(k, r.getheader(k))
                if r.status != 204:
                    self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if r.status != 204:
                    self.wfile.write(data)

            def handle_quietly(self):
                try:
                    self.handle_one()
                except (BrokenPipeError, ConnectionResetError):
                    pass

            do_GET = do_POST = handle_quietly

        super().__init__(("127.0.0.1", 0), H)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def base(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


def prefix_checks(browser, url, recordings, recordings_url):
    """C4: `view` behind a prefix-stripping proxy at /sensor-view/: the live page (config, rpc, every library file and the import map's vendored bundles) and a
    recording replayed (ranged reads of the reader's own recordings address, the MCAP reader): no request of the page's origin goes to a path outside the prefix,
    none fails, no console error."""
    proxy = PrefixProxy(int(url.rstrip("/").rsplit(":", 1)[1]), "/sensor-view")
    try:
        (recording,) = sorted(recordings.glob("*.mcap"))[:1]
        for label, target in (("live", proxy.base + "/sensor-view/"), ("recorded", f"{proxy.base}/sensor-view/?recording={recording.name}")):
            ctx = browser.new_context(viewport={"width": 1100, "height": 900})
            page = ctx.new_page()
            problems, requested, to_reader = [], [], []
            page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
            page.on("console", lambda m: m.type == "error" and problems.append(f"console: {m.text}"))
            page.on("requestfailed", lambda r: problems.append(f"failed: {r.url}"))
            page.on("response", lambda r: r.status >= 400 and problems.append(f"{r.status}: {r.url}"))
            page.on("request", lambda r: requested.append(urllib.parse.urlsplit(r.url)) if r.url.startswith(proxy.base) else None)
            page.on("request", lambda r: to_reader.append((r.method, r.url)) if r.url.startswith(recordings_url) else None)
            page.goto(target)
            if label == "live":
                page.wait_for_selector('.vw-panel[data-topic="/cam/depth"] canvas', timeout=30000)
                page.wait_for_function("window.viewer.counters.depthUploads > 2 && window.viewer.counters.cloudUpdates > 1", timeout=30000)
                page.wait_for_function("window.viewer.stats && window.viewer.stats.streams.depth", timeout=30000)
                page.fill("#vw-region-x0", "30"); page.fill("#vw-region-y0", "10"); page.fill("#vw-region-x1", "62"); page.fill("#vw-region-y1", "46")
                page.click("text=Set region")
                page.wait_for_function("document.querySelector('.vw-region-stat')", timeout=15000)
            else:
                page.wait_for_function("window.viewer && window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
                page.click('[data-action="play"]')
                page.wait_for_function("window.viewer.player.position > 300", timeout=15000)
            page.evaluate("document.fonts.ready.then(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))")
            paths = sorted({u.path for u in requested})
            check(f"behind /sensor-view/ ({label}): no request left the prefix", not proxy.outside and all(u.path.startswith("/sensor-view") for u in requested), [proxy.outside, paths[:6]])
            want = ("/sensor-view/config.json", "/sensor-view/lib/viewer/viewer.js") + (("/sensor-view/rpc",) if label == "live" else ())
            check(f"behind /sensor-view/ ({label}): the page asked for its config, its library and " + ("the control proxy" if label == "live" else "the recording by range, from the reader and not through the prefix"),
                  all(w in paths for w in want) and any("/lib/vendor/npm/" in p for p in paths)
                  and (label == "live" or (to_reader and all(m in ("GET", "OPTIONS") and u.startswith(recordings_url + recording.name) for m, u in to_reader) and not any("recordings" in p or ".mcap" in p for p in paths))),
                  (paths, to_reader[:3]))
            check(f"behind /sensor-view/ ({label}): no console error, no failed request, no 4xx", not problems, problems)
            ctx.close()
    finally:
        proxy.shutdown()
        proxy.server_close()


def page_checks(browser, url, url_only):
    ctx, page, problems, rpcs = open_page(browser, url)
    # ---- the panels draw, from what the source advertised
    page.wait_for_selector('.vw-panel[data-topic="/cam/depth"] canvas', timeout=30000)
    page.wait_for_selector('.vw-panel[data-topic="/cam/color"] canvas', timeout=30000)
    page.wait_for_function("window.viewer.counters.cloudUpdates > 3", timeout=30000)
    page.wait_for_function("window.viewer.stats && window.viewer.stats.streams.depth && window.viewer.stats.streams.depth.rate_hz > 0", timeout=30000)
    check("panels are the two images, the cloud and the stats, none named for a maker",
          page.evaluate("[...document.querySelectorAll('.vw-panel')].map(s => s.getAttribute('aria-label'))") ==
          ["Depth /cam/depth", "Colour /cam/color", "Point cloud (from depth and the calibration)", "Stats"],
          page.evaluate("[...document.querySelectorAll('.vw-panel')].map(s => s.getAttribute('aria-label'))"))

    check("a source with no detections channel has no overlay, no confidence control and no note", page.locator(".vw-overlay").count() == 0
          and page.locator(".vw-det").count() == 0 and page.locator(".vw-notes li").count() == 0)

    stats_js = """(sel) => { const c = document.querySelector(sel); const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        const seen = new Set(); let opaque = 0, black = 0; for (let i = 0; i < d.length; i += 4) { if (d[i + 3]) { opaque++; if (!d[i] && !d[i + 1] && !d[i + 2]) black++; seen.add((d[i] << 16) | (d[i + 1] << 8) | d[i + 2]); } }
        return { w: c.width, h: c.height, opaque, black, colours: seen.size }; }"""
    depth = page.evaluate(stats_js, '[data-topic="/cam/depth"] canvas')
    colour = page.evaluate(stats_js, '[data-topic="/cam/color"] canvas')
    check("the depth canvas is the image's size, drawn: the wall in the ramp, the 16 x 16 hole opaque black (R14), several colours",
          depth["w"] == 64 and depth["h"] == 48 and depth["opaque"] == 64 * 48 and depth["black"] == 256 and depth["colours"] > 1, depth)
    check("the colour canvas is drawn with many colours", colour["w"] == 64 and colour["opaque"] == 64 * 48 and colour["colours"] > 50, colour)
    cloud = page.evaluate("""() => { const c = window.viewer.debug.cloud, r = c.renderer; r.render(c.scene, c.camera);
        const t = document.createElement('canvas'); t.width = r.domElement.width; t.height = r.domElement.height;
        const x = t.getContext('2d'); x.drawImage(r.domElement, 0, 0); const d = x.getImageData(0, 0, t.width, t.height).data;
        const bg = [d[0], d[1], d[2]]; let diff = 0; for (let i = 0; i < d.length; i += 4) if (d[i] !== bg[0] || d[i + 1] !== bg[1] || d[i + 2] !== bg[2]) diff++;
        return { points: c.count, diff, w: t.width, h: t.height }; }""")
    check("the point cloud has points and draws pixels that are not the background", cloud["points"] > 500 and cloud["diff"] > 100, cloud)

    # ---- stats and header from the source
    depth_row = page.inner_text('.vw-stat[data-stream="depth"]')
    check("the stats show a rate above zero and the three frames never delivered", "drops" in depth_row and "3 drops" in depth_row and " Hz" in depth_row, depth_row)
    check("the colour stream has no drops", "0 drops" in page.inner_text('.vw-stat[data-stream="color"]'))
    rate = page.evaluate("window.viewer.stats.streams.depth.rate_hz")
    check("the depth rate is near the fake's 30 Hz", 10 < rate < 40, rate)
    header = page.inner_text(".vw-device")
    check("the header shows the fake's identity, firmware, link and calibration hash",
          all(s in header for s in ("Fake FakeCam", "serial FAKE0001", "firmware 1.0.0", "sdk fake-1", "link USB 3.2", "calibration ")), header)
    sha = page.get_attribute('.vw-kv[data-k="calibration"]', "title")
    check("the calibration hash is the whole sha256 in the tooltip", sha is not None and len(sha) == 64, sha)
    check("the link says live", page.inner_text(".vw-link") == "live")

    # ---- the draw rules
    a = page.evaluate(SAMPLE)
    page.wait_for_function("(a) => window.viewer.counters.images >= a.images + 12 && window.viewer.counters.cloudUpdates >= a.cloudUpdates + 6", arg=a["counters"], timeout=20000)
    b = page.evaluate(SAMPLE)
    d_images = b["counters"]["images"] - a["counters"]["images"]
    d_put, d_draw = b["calls"]["putImageData"] - a["calls"]["putImageData"], b["calls"]["drawImage"] - a["calls"]["drawImage"]
    d_depth, d_colour = b["counters"]["depthUploads"] - a["counters"]["depthUploads"], b["counters"]["colorUploads"] - a["counters"]["colorUploads"]
    check("images keep arriving", d_images >= 5, d_images)
    check("exactly one putImageData per depth frame (3072 pixels, so never per pixel)", d_put == d_depth > 0, f"{d_put} calls for {d_depth} depth frames")
    check("exactly one drawImage per colour frame drawn: the browser decodes the JPEG, the page does not touch its pixels", d_draw == d_colour > 0 and d_put + d_draw == d_images, f"{d_draw} calls for {d_colour} colour frames, {d_images} images")
    check("no fillRect, ever", b["calls"]["fillRect"] == 0, b["calls"])
    check("no texture upload for the image panels or the cloud, before or since",
          b["calls"]["texImage2D"] == a["calls"]["texImage2D"] and b["calls"]["texSubImage2D"] == a["calls"]["texSubImage2D"], (a["calls"], b["calls"]))
    check("the cloud's geometry was made once and is the same one", b["counters"]["cloudGeometries"] == 1 and a["geometry"] == b["geometry"] != None, (a["geometry"], b["geometry"]))
    check("the cloud is updated in place: updates grow", b["counters"]["cloudUpdates"] - a["counters"]["cloudUpdates"] >= 5)
    same = page.evaluate("""() => { const g = window.viewer.debug.cloud.geometry, arr = g.attributes.position.array; window.__arr = arr; return arr.length; }""")
    page.wait_for_function("(n) => window.viewer.counters.cloudUpdates >= n + 3", arg=page.evaluate("window.viewer.counters.cloudUpdates"), timeout=20000)
    check("the position buffer is the same array object after more frames, and fixed in size",
          page.evaluate("() => window.viewer.debug.cloud.geometry.attributes.position.array === window.__arr") and same == 20000 * 3, same)

    # latest wins: the main thread is busy for 600 ms; the frames that arrive meanwhile replace each other and are not queued
    before = page.evaluate(SAMPLE)
    page.evaluate("() => { const t = performance.now(); while (performance.now() - t < 600); }")
    page.wait_for_function("(n) => window.viewer.counters.replaced > n", arg=before["counters"]["replaced"], timeout=20000)
    after = page.evaluate(SAMPLE)
    d_rep = after["counters"]["replaced"] - before["counters"]["replaced"]
    d_img = after["counters"]["images"] - before["counters"]["images"]
    d_put, d_draw = after["calls"]["putImageData"] - before["calls"]["putImageData"], after["calls"]["drawImage"] - before["calls"]["drawImage"]
    check("frames the page was too slow for were replaced, not queued", d_rep > 0, d_rep)
    check("and still one upload (a depth putImageData) or one drawImage (a colour frame) per image drawn", d_put + d_draw == d_img, f"{d_put} uploads and {d_draw} draws for {d_img} images")
    shown = page.inner_text(".vw-page-stat")
    check("the page says how many it dropped", "dropped" in shown, shown)

    # ---- the range control repaints the same image with one upload
    before = page.evaluate(SAMPLE)
    page.fill("input#vw-far-0", "1200")
    page.evaluate("document.querySelector('input#vw-far-0').dispatchEvent(new Event('input', {bubbles: true}))")
    after = page.evaluate(SAMPLE)
    check("the range control repaints with one upload each", after["calls"]["putImageData"] - before["calls"]["putImageData"] >= 1
          and after["calls"]["fillRect"] == 0, (before["calls"], after["calls"]))
    check("its readout follows", "1200 mm" in page.inner_text(".vw-range"), page.inner_text(".vw-range"))

    # ---- a region: dragged on the depth image, sent over the control seam, answered in the stats
    box = page.locator('[data-topic="/cam/depth"] canvas').bounding_box()
    sx, sy = box["x"] + box["width"] * 30 / 64, box["y"] + box["height"] * 30 / 48
    ex, ey = box["x"] + box["width"] * 50 / 64, box["y"] + box["height"] * 40 / 48
    page.mouse.move(sx, sy)
    page.mouse.down()
    page.mouse.move(ex, ey, steps=4)
    page.mouse.up()
    page.wait_for_selector(".vw-region-stat", timeout=15000)
    row = page.inner_text(".vw-region-stat")
    check("the region's depth comes from the source: the wall at 1000 mm", "depth 1000" in row or "depth 999" in row or "depth 1001" in row, row)
    check("the region's valid share is 100 % (the hole is elsewhere)", "valid 100 %" in row, row)
    check("the region fields show it and the control seam saw it", page.input_value("#vw-region-x0") == "30" and any("stats.region" in (r or "") for r in rpcs), rpcs[-2:])
    page.fill("#vw-region-x0", "8"); page.fill("#vw-region-y0", "8"); page.fill("#vw-region-x1", "24"); page.fill("#vw-region-y1", "24")
    page.click("text=Set region")
    page.wait_for_function("document.querySelector('.vw-region-stat') && document.querySelector('.vw-region-stat').textContent.includes('valid 0 %')", timeout=15000)
    check("typed into the form (the keyboard's way), the hole reads valid 0 %", True)
    reg = page.evaluate("window.viewer.region")
    check("the page may read this connection's region as the reader measured it (valid share, mean, spread), and not another's", bool(reg) and (reg["x0"], reg["x1"], reg["fill"]) == (8, 24, 0), reg)
    seen = page.evaluate("new Promise((ok) => { const off = window.viewer.onStats((m) => { off(); ok(Object.keys(m.streams)); }); })")
    check("onStats calls back with each stats message the reader sends, until it is told to stop", "depth" in seen, seen)

    # ---- a held depth frame: copied, drawn beside the live one with the live range, one upload each time it is drawn
    page.evaluate("window.heldFrame = window.viewer.hold()")
    check("hold copies the depth frame on show and draws it beside the live one", page.evaluate("window.heldFrame") == {"topic": "/cam/depth", "width": 64, "height": 48}
          and page.locator('[data-topic="/cam/depth"] .vw-held-stage canvas').count() == 1 and page.evaluate("window.viewer.held.width") == 64)
    page.wait_for_timeout(1200)
    held_n = page.evaluate("window.viewer.counters.heldUploads")
    check("the held frame is drawn once while live frames keep arriving", held_n == 1 and page.evaluate("window.viewer.counters.depthUploads") > 5, held_n)
    page.click("#theme")
    page.wait_for_function("window.viewer.counters.heldUploads === 2", timeout=5000)
    check("a theme change draws the held frame once more, with the new colours", page.evaluate("window.viewer.counters.heldUploads") == 2)
    page.click("#theme")
    page.evaluate("window.viewer.release()")
    check("release removes the held frame and holding twice keeps one", page.locator(".vw-held-stage").count() == 0 and page.evaluate("window.viewer.held") is None
          and page.evaluate("(() => { window.viewer.hold(); window.viewer.hold(); const n = document.querySelectorAll('.vw-held-stage').length; window.viewer.release(); return n; })()") == 1)
    page.click("text=Clear region")
    page.wait_for_function("!document.querySelector('.vw-region-stat')", timeout=15000)
    check("clearing the region removes its stats", True)

    # ---- accessibility: buttons are buttons, focus is visible
    check("the theme switch and the region buttons are real buttons", page.evaluate(
        "['#theme', ...[...document.querySelectorAll('.vw-region-form button')].map((_, i) => `.vw-region-form button:nth-of-type(${i + 1})`)].every(s => document.querySelector(s).tagName === 'BUTTON')"))
    page.locator("#vw-near-0").focus()
    page.keyboard.press("Shift+Tab")
    focus = page.evaluate("() => { const e = document.activeElement, s = getComputedStyle(e); return { id: e.id, visible: e.matches(':focus-visible'), outline: s.outlineStyle, width: s.outlineWidth }; }")
    check("Shift+Tab from the first range lands on the theme button with a visible focus ring", focus["id"] == "theme" and focus["visible"] and focus["outline"] == "solid" and focus["width"] == "2px", focus)
    page.keyboard.press("Tab")
    focus = page.evaluate("() => { const e = document.activeElement, s = getComputedStyle(e); return { cls: e.type, visible: e.matches(':focus-visible'), outline: s.outlineStyle }; }")
    check("Tab goes on to the range input, ringed", focus["cls"] == "range" and focus["visible"] and focus["outline"] == "solid", focus)

    # ---- both themes, from tokens
    dark_bg = page.evaluate("getComputedStyle(document.querySelector('.vw-panel')).backgroundColor")
    page.click("#theme")
    page.wait_for_function("document.documentElement.dataset.theme === 'light'")
    page.wait_for_function("window.viewer.counters.images > 0")
    light_bg = page.evaluate("getComputedStyle(document.querySelector('.vw-panel')).backgroundColor")
    check("the light theme changes the panel's colour through the tokens", dark_bg != light_bg, (dark_bg, light_bg))
    d2 = page.evaluate(stats_js, '[data-topic="/cam/depth"] canvas')
    check("depth still draws in light", d2["opaque"] > 0 and d2["colours"] > 1, d2)
    page.screenshot(path=os.path.join(os.environ.get("TMPDIR", "."), "viewer-light.png"))
    check("no page error, console error, failed or 4xx request (the import map reached every vendored file)", not problems, problems)
    ctx.close()

    # ---- without a control address the page is view only
    ctx, page, problems, rpcs = open_page(browser, url_only, scheme="light")
    page.wait_for_selector('.vw-panel[data-topic="/cam/depth"] canvas', timeout=30000)
    page.wait_for_function("window.viewer.stats && window.viewer.stats.streams.depth", timeout=30000)
    check("view only: the header says so, and there is no region form",
          page.inner_text(".vw-device") == "view only" and page.locator(".vw-region-form").count() == 0, page.inner_text(".vw-device"))
    page.mouse.move(100, 300)
    box = page.locator('[data-topic="/cam/depth"] canvas').bounding_box()
    page.mouse.move(box["x"] + 20, box["y"] + 20); page.mouse.down(); page.mouse.move(box["x"] + 60, box["y"] + 60, steps=3); page.mouse.up()
    time.sleep(0.8)
    check("view only: dragging on the image sends nothing to a control seam", rpcs == [] and page.locator(".vw-region-stat").count() == 0, rpcs)
    check("view only: the stats still come from the source", "Hz" in page.inner_text('.vw-stat[data-stream="depth"]'))
    check("view only: no page error", not problems, problems)
    ctx.close()


class Seam:
    """A line client of the reader's control seam: the page cannot record (its proxy never passes record.*), so the test does, as the Workshop would."""

    def __init__(self, address):
        host, port = address.rsplit(":", 1)
        self.sock = socket.create_connection((host, int(port)), timeout=10)
        self.file = self.sock.makefile("rwb")
        self.n = 0

    def call(self, method, **params):
        self.n += 1
        self.file.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}).encode() + b"\n")
        self.file.flush()
        reply = json.loads(self.file.readline())
        assert "error" not in reply, reply
        return reply["result"]

    def close(self):
        self.file.close()
        self.sock.close()


def order_checks(browser, url, control):
    """Panels are made when a channel's first message arrives; the colour stream alone first, then the depth, makes the colour panel first on every run
    (the order of the two once changed between runs and failed the panel check, 2026-12-16): the viewer must still lay out depth before colour."""
    seam = Seam(control)
    seam.call("controller.acquire")
    seam.call("streams.start", names=["color"])
    ctx, page, problems, _ = open_page(browser, url)
    page.wait_for_selector('.vw-panel[data-topic="/cam/color"] canvas', timeout=30000)
    seam.call("streams.start", names=["depth", "color"])
    page.wait_for_selector('.vw-panel[data-topic="/cam/depth"] canvas', timeout=30000)
    order = page.evaluate("[...document.querySelectorAll('.vw-panels > .vw-panel')].map(s => s.dataset.topic)")
    check("depth comes before colour however the first messages arrive", order[:2] == ["/cam/depth", "/cam/color"], order)
    # the first depth panel's range controls are near-0 and far-0 whichever panel came first: they were numbered by every panel made before, so a
    # colour frame that came first made them -1 and a test filling #vw-far-0 timed out (CI run 50080592909, 2026-12-17)
    ids = page.evaluate("[...document.querySelectorAll('.vw-panel[data-topic=\"/cam/depth\"] .vw-range input')].map((i) => i.id)")
    check("the first depth panel's range controls are vw-near-0 and vw-far-0 even when colour arrived first", ids == ["vw-near-0", "vw-far-0"], ids)
    check("the reordered page has no console error or failed request", not problems, problems)
    ctx.close()
    seam.call("controller.release")
    seam.close()


def replay_checks(browser, url, control, recordings, recordings_url):
    """V5a: a recording made by the reader (3 s of the fake, decimated), checked with the `mcap` package (an independent reader), then replayed by
    the viewer's file source reading the reader's own recordings address (`outpost-sensor view` only tells the page where): it draws, plays, seeks, ends, writes
    nothing, and obeys the draw rules."""
    from mcap.reader import make_reader

    seam = Seam(control)
    seam.call("controller.acquire")
    started = seam.call("record.start", streams=["depth", "color"], note="a wall at 1 m", decimate_hz=5)
    until_recorded(seam, 3.0)
    seam.call("record.stop")
    seam.close()
    (path,) = recordings.glob("cam-*.mcap")
    with open(path, "rb") as f:
        reader = make_reader(f)
        summary = reader.get_summary()
        topics = {c.topic: summary.statistics.channel_message_counts[c.id] for c in summary.channels.values()}
        meta = {m.name: m.metadata for m in reader.iter_metadata()}
        t0 = summary.statistics.message_start_time
        span = (summary.statistics.message_end_time - t0) / 1e9
        # opening shows the latest frame of each channel within 250 ms of the start; playing then sends every later message once
        total = opening_count(reader, t0) + sum(1 for _, _, m in reader.iter_messages() if (m.log_time - t0) / 1e6 > 250)
    check("the file opens with the mcap package: depth, colour, calibration and stats channels", set(topics) == {"/cam/depth", "/cam/color", "/cam/calibration", "/cam/stats"}, topics)
    # bounded by the file's own span, not by the 3.2 s asked for: a loaded machine records longer or makes fewer fake frames (this check failed once
    # under load, 2026-12-16, its counts not kept); every frame at 30 Hz would still be about six times the upper bound
    want = span * 5
    check("decimated to about 5 a second, not every 30 Hz frame", all(want / 2 <= topics[t] <= want + 2 for t in ("/cam/depth", "/cam/color")), (topics, round(span, 2)))
    check("the metadata carries the unit, the link, the calibration, the settings and the note",
          meta["outpost.recording"]["unit.serial"] == "FAKE0001" and meta["outpost.recording"]["note"] == "a wall at 1 m" and len(meta["outpost.recording"]["calibration.sha256"]) == 64
          and "fake.noise_mm" in meta["outpost.recording"]["settings"] and meta["outpost.recording.end"]["reason"] == "stopped", meta)

    ctx, page, problems, rpcs = open_page(browser, f"{url}?recording={path.name}")  # the file is the reader's: the page asks its recordings address, cross-origin
    page.wait_for_selector('.vw-panel[data-topic="/cam/depth"] canvas', timeout=30000)
    page.wait_for_selector('.vw-panel[data-topic="/cam/color"] canvas', timeout=30000)
    page.wait_for_function("window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
    page.wait_for_function("window.viewer.counters.cloudUpdates > 0", timeout=30000)
    check("a recorded source: both images drawn at once from the first frames, the link says recorded", page.inner_text(".vw-link") == "recorded", page.inner_text(".vw-link"))
    duration = page.evaluate("window.viewer.player.duration")
    check("the duration is the file's own, from its summary", abs(duration / 1000 - span) < 0.01, (duration, span))
    header = page.inner_text(".vw-device")
    check("the header is the recording's: unit, firmware, link, calibration hash, settings and the note",
          all(s in header for s in ("Fake FakeCam", "serial FAKE0001", "firmware 1.0.0", "sdk fake-1", "host ", "link USB 3.2", "calibration ", "fake.noise_mm", "note: a wall at 1 m", "5.0 Hz")), header)
    check("the transport: a play button and a position slider ending at the duration", page.inner_text('[data-action="play"]') == "Play"
          and int(page.get_attribute(".vw-position", "max")) == int(-(-duration // 1)), page.get_attribute(".vw-position", "max"))
    check("no region form and no control request in a recording", page.locator(".vw-region-form").count() == 0 and rpcs == [])

    # ---- play to the end: every message of the file is received, once
    page.click('[data-action="play"]')
    page.wait_for_function("window.viewer.player.playing", timeout=5000)
    check("playing: the button says Pause and the link says playing", page.inner_text('[data-action="play"]') == "Pause" and page.inner_text(".vw-link") == "playing")
    page.wait_for_function("window.viewer.player.position > 800", timeout=10000)
    check("the position moves at the pace of the recording", 0 < page.evaluate("window.viewer.player.position") < duration)
    page.wait_for_function("!window.viewer.player.playing && window.viewer.player.position >= window.viewer.player.duration - 1", timeout=20000)
    page.wait_for_function("document.querySelector('.vw-link').textContent === 'ended'")
    # one evaluate for both, as in detection_checks: a draw queued before the end ran between two reads once (28 against 26, 2026-12-16)
    c, calls = page.evaluate("[{ ...window.viewer.counters }, { ...window.__calls }]")
    check("played to the end, every message after the first 250 ms arrived once, and the opening gave the latest of each channel (latest wins may replace a drawn one, never drop a received one)",
          c["received"] == total, (c["received"], total))
    # from both streams, however many latest wins kept (the same machine dependence as the detections' count)
    check("images were drawn from both streams and nothing failed to decode", c["depthUploads"] > 0 and c["colorUploads"] > 0 and c["decodeErrors"] == 0, c)
    check("the position slider is at the end and the readout says so", int(page.input_value(".vw-position")) >= int(duration) - 1 and f"{duration / 1000:.1f} / {duration / 1000:.1f} s" in page.inner_text(".vw-time"), page.inner_text(".vw-time"))
    check("the draw rules hold on a recording: one upload per image drawn, no fillRect", calls["putImageData"] == c["depthUploads"] and calls["drawImage"] == c["colorUploads"] and calls["fillRect"] == 0, (calls, c))
    check("the cloud's geometry was made once", c["cloudGeometries"] == 1, c)

    # ---- seek: the slider shows the frames at that position, paused
    before = page.evaluate("({ ...window.viewer.counters })")
    page.evaluate("(v) => { const s = document.querySelector('.vw-position'); s.value = v; s.dispatchEvent(new Event('input', { bubbles: true })); }", int(duration / 2))
    page.wait_for_function("(b) => window.viewer.counters.received > b && Math.abs(window.viewer.player.position - %d) < 2" % int(duration / 2), arg=before["received"], timeout=10000)
    page.wait_for_function("(b) => window.viewer.counters.images > b", arg=before["images"], timeout=10000)
    check("a seek to the middle shows the frames there and the transport stays paused", not page.evaluate("window.viewer.player.playing") and page.inner_text(".vw-link") == "recorded")
    page.evaluate("window.viewer.player.seek(0)")
    page.wait_for_function("window.viewer.player.position < 1")
    page.click('[data-action="play"]')
    page.wait_for_function("window.viewer.player.position > 400", timeout=10000)
    page.click('[data-action="play"]')
    check("pause stops the playhead", not page.evaluate("window.viewer.player.playing") and page.inner_text('[data-action="play"]') == "Play")
    held = page.evaluate("window.viewer.player.position")
    time.sleep(0.5)
    check("and it stays where it was", page.evaluate("window.viewer.player.position") == held)
    check("a replay has no console error, failed or 4xx request", not problems, problems)
    check("the page asked the reader for byte ranges with GET only, and nothing went to view's own origin",
          RANGES and all(m == "GET" and r and r.startswith("bytes=") and u.startswith(recordings_url + path.name) for m, r, u in RANGES) and not any(u.startswith(url) for _, _, u in RANGES),
          (RANGES[:3], url))
    ctx.close()

    # ---- view has no recordings route: it forwards nothing, not even a name the reader has
    base = url.rstrip("/")
    names = [p.name for p in recordings.glob("*")]
    for method, path_, code in (("GET", "/recordings/nope.mcap", 404), ("GET", "/recordings/..%2Fx.mcap", 404), ("GET", f"/recordings/{path.name}", 404), ("POST", f"/recordings/{path.name}", 404)):
        req = urllib.request.Request(base + path_, method=method, data=b"{}" if method == "POST" else None)
        try:
            got = urllib.request.urlopen(req).status
        except urllib.error.HTTPError as e:
            got = e.code
        check(f"{method} {path_} is {code}", got == code, got)
    check("nothing was written to the recordings folder by the page or the server", [p.name for p in recordings.glob("*")] == names == [path.name], names)
    check("record.start was answered by the reader, not the page", started["recording"] is True)


def detection_checks(browser, url, control, recordings):
    """V7: a reader whose camera runs a model (the fake's, named by the sha256 of a committed file) and `view` over it. The page draws the boxes
    on ONE overlay canvas over the colour image, once per detections message; its confidence floor only hides boxes in the page; a recording keeps
    the boxes and the model, and replays them."""
    from mcap.reader import make_reader

    ctx, page, problems, rpcs = open_page(browser, url)
    page.wait_for_selector('.vw-panel[data-topic="/cam/color"] canvas.vw-overlay', timeout=30000)
    page.wait_for_function("window.viewer.counters.detections > 5 && window.viewer.counters.overlayDraws > 5", timeout=30000)
    check("the overlay is one canvas on the colour panel and the depth panel has none",
          page.locator('[data-topic="/cam/color"] canvas.vw-overlay').count() == 1 and page.locator('[data-topic="/cam/depth"] .vw-overlay').count() == 0)
    check("the confidence control is there, from the advertised channel, and it is a range from 0 to 1", page.get_attribute(".vw-det input", "max") == "1" and page.get_attribute(".vw-det input", "step") == "0.05")
    check("the detections channel (foxglove.ImageAnnotations) is drawn by the page, not left as a 'not drawn' note", page.locator(".vw-notes li").count() == 0,
          page.inner_text(".vw-notes"))
    ov = page.evaluate("window.viewer.debug.overlay")
    check("three boxes arrived, all shown at a floor of 0, and the model's sha256 is the channel's metadata", (ov["total"], ov["shown"], ov["min"]) == (3, 3, 0) and len(ov["sha256"] or "") == 64, ov)
    pixels = page.evaluate("""() => { const c = document.querySelector('.vw-overlay'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i]) n++; return { n, w: c.width, h: c.height }; }""")
    check("the overlay has pixels of the boxes and is at the display's size, not the image's 64 x 48", 100 < pixels["n"] < pixels["w"] * pixels["h"] / 2 and pixels["w"] > 64, pixels)
    texts = page.evaluate("window.__texts.slice(0, 3)")
    check("each box's label is its class and confidence, and its distance where depth has a reading",
          texts[0].startswith("block 0.9") and texts[0].endswith(" \u00b7 1.00 m") and texts[1] == "disc 0.55" and texts[2].startswith("block 0.30"), texts)
    summary, sha_title = page.inner_text(".vw-det-summary"), page.get_attribute(".vw-det-summary", "title")
    check("the model is named by its checksum on the page, the full one on demand", "fake-detector" in summary and sha_title.startswith("model sha256 ") and len(sha_title.split()[-1]) == 64
          and sha_title.split()[-1][:12] in summary, (summary, sha_title))

    # ---- one draw per detections message, one stroke per shown box, no node per box, no per-pixel draw
    sample = """() => ({ c: { ...window.viewer.counters }, calls: { ...window.__calls }, nodes: document.querySelectorAll('[data-topic="/cam/color"] *').length,
        stage: document.querySelector('[data-topic="/cam/color"] .vw-stage').children.length })"""
    a = page.evaluate(sample)
    time.sleep(1.5)
    b = page.evaluate(sample)
    d_det, d_draw = b["c"]["detections"] - a["c"]["detections"], b["c"]["overlayDraws"] - a["c"]["overlayDraws"]
    check("detections keep arriving", d_det >= 5, d_det)
    check("exactly one overlay draw per detections message", d_draw == d_det, f"{d_draw} draws for {d_det} messages")
    check("one strokeRect per box shown and one label per box: 3 boxes a draw, not a draw per pixel",
          b["calls"]["strokeRect"] - a["calls"]["strokeRect"] == 3 * d_draw == b["c"]["overlayBoxes"] - a["c"]["overlayBoxes"] and b["calls"]["fillText"] - a["calls"]["fillText"] == 3 * d_draw,
          (a["calls"], b["calls"]))
    check("no DOM node for a box: the colour panel has the same nodes before and after, and its stage holds the two canvases", a["nodes"] == b["nodes"] and b["stage"] == 2, (a["nodes"], b["nodes"], b["stage"]))
    check("the images are still one upload each, and no fillRect", b["calls"]["fillRect"] == 0 and b["calls"]["putImageData"] == b["c"]["depthUploads"] and b["calls"]["drawImage"] == b["c"]["colorUploads"], (b["calls"], b["c"]))

    # ---- the page's floor hides boxes in the page and changes nothing on the device
    r = page.evaluate("""() => { const c0 = { ...window.viewer.counters }, i = document.querySelector('.vw-det input');
        i.value = '0.6'; i.dispatchEvent(new Event('input', { bubbles: true }));
        return { before: c0, after: { ...window.viewer.counters }, overlay: { ...window.viewer.debug.overlay } }; }""")
    check("moving the floor to 0.6 redraws once, from the message it has, and shows only the confident block",
          r["after"]["overlayDraws"] - r["before"]["overlayDraws"] == 1 and r["after"]["detections"] == r["before"]["detections"] and (r["overlay"]["total"], r["overlay"]["shown"]) == (3, 1), r)
    check("its readout follows", page.inner_text(".vw-det output") == "0.60" and page.inner_text(".vw-det-summary").startswith("1 of 3 boxes shown"), page.inner_text(".vw-det-summary"))
    time.sleep(0.6)
    ov = page.evaluate("window.viewer.debug.overlay")
    check("later messages are drawn at the page's floor", (ov["shown"], ov["min"]) == (1, 0.6), ov)
    check("the page asked the device for nothing: no settings request, no controller", not any("settings" in (x or "") or "acquire" in (x or "") for x in rpcs), rpcs)
    check("no page error, console error, failed or 4xx request", not problems, problems)
    ctx.close()

    # ---- a recording keeps the boxes and the model (in the channel's metadata and the header), and the viewer replays them
    seam = Seam(control)
    seam.call("controller.acquire")
    seam.call("record.start", streams=["color", "detections"], note="boxes", decimate_hz=10)
    until_recorded(seam, 3.0)
    seam.call("record.stop")
    seam.close()
    (path,) = recordings.glob("cam-*.mcap")
    with open(path, "rb") as f:
        reader = make_reader(f)
        summary = reader.get_summary()
        schemas = {c.topic: summary.schemas[c.schema_id].name for c in summary.channels.values()}
        counts = {c.topic: summary.statistics.channel_message_counts[c.id] for c in summary.channels.values()}
        meta = {m.name: m.metadata for m in reader.iter_metadata()}
        t0 = summary.statistics.message_start_time
        span = (summary.statistics.message_end_time - t0) / 1e9
        shas = {c.metadata["model.sha256"] for c in summary.channels.values() if c.topic == "/cam/detections"}
        total = opening_count(reader, t0) + sum(1 for _, _, m in reader.iter_messages() if (m.log_time - t0) / 1e6 > 250)
    check("the file has the colour, the boxes as foxglove.ImageAnnotations on /cam/detections, and the stats: no outpost.Detections and no /cam/annotations",
          schemas == {"/cam/color": "foxglove.CompressedImage", "/cam/detections": "foxglove.ImageAnnotations", "/cam/stats": "outpost.SensorStats",
                      "/cam/calibration": "foxglove.CameraCalibration"}, schemas)
    want = span * 10   # as for the depth above: the file's own span
    check("detections decimated like any stream, at 10 a second", want / 2 <= counts["/cam/detections"] <= want + 2,
          (counts, round(span, 2)))
    check("the detections channel's metadata and the header name the model by the same sha256", len(shas) == 1 and shas == {meta["outpost.recording"]["model.sha256"]} and len(next(iter(shas))) == 64, (shas, meta["outpost.recording"].get("model.sha256")))

    ctx, page, problems, rpcs = open_page(browser, f"{url}?recording={path.name}")
    page.wait_for_function("window.viewer && window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
    page.wait_for_selector('.vw-panel[data-topic="/cam/color"] canvas.vw-overlay', timeout=30000)
    page.wait_for_function("window.viewer.counters.overlayDraws > 0", timeout=30000)
    check("a replay shows the boxes from the opening frame, paused, with the model's checksum in the summary", page.inner_text(".vw-link") == "recorded" and next(iter(shas))[:12] in page.inner_text(".vw-det-summary"),
          page.inner_text(".vw-det-summary"))
    page.click('[data-action="play"]')
    page.wait_for_function("!window.viewer.player.playing && window.viewer.player.position >= window.viewer.player.duration - 1", timeout=20000)
    # the counters and the canvas calls in one evaluate, as in replay_checks; and latest wins may replace boxes as it replaces images, so how many
    # sets are drawn depends on the machine (7 under load once, 2026-12-16, against a "more than 10" this check had): each drawn set once is the rule
    c, calls = page.evaluate("[{ ...window.viewer.counters }, { ...window.__calls }]")
    check("played to the end: every message arrived once, the boxes drawn once each, and nothing failed to decode",
          c["received"] == total and c["detections"] >= 1 and c["overlayDraws"] == c["detections"] and c["decodeErrors"] == 0, (c, total))
    check("a replay's draw rules hold: one upload per image, one stroke per box, no fillRect", calls["drawImage"] == c["colorUploads"] and calls["putImageData"] == 0 and calls["fillRect"] == 0 and calls["strokeRect"] == c["overlayBoxes"], (calls, c))
    page.evaluate("window.viewer.player.seek(0)")
    page.wait_for_function("window.viewer.player.position < 1")
    page.evaluate("() => { const i = document.querySelector('.vw-det input'); i.value = '0.95'; i.dispatchEvent(new Event('input', { bubbles: true })); }")
    check("the floor works on a recording too: at 0.95 no box is shown", page.evaluate("window.viewer.debug.overlay.shown") == 0 and page.inner_text(".vw-det-summary").startswith("0 of 3 boxes shown"), page.inner_text(".vw-det-summary"))
    check("a replay has no console error, failed or 4xx request, and sent no control request", not problems and rpcs == [], (problems, rpcs))
    ctx.close()


# ---- the run source (step 5a's third source): a run read through the Observatory's seek API, against the stand-in in seek_stub.py. The real path is the robotics lab's
# (step 5b); the API here is the one agreed with it on 2026-12-17.

PIXELS = """(sel) => { const c = document.querySelector(sel); const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
    const seen = new Set(); let opaque = 0; for (let i = 0; i < d.length; i += 4) { if (d[i + 3]) { opaque++; seen.add((d[i] << 16) | (d[i + 1] << 8) | d[i + 2]); } }
    return { w: c.width, h: c.height, opaque, colours: seen.size }; }"""
# animation frames, counted: the run source hands over at most one message of a stream for each
RAF_COUNT = "(() => { window.__raf = 0; const f = window.requestAnimationFrame.bind(window); window.requestAnimationFrame = (cb) => f((t) => { window.__raf++; cb(t); }); })();"


def file_logs(path):
    """The log times of each topic of an MCAP and the file's first and last message time, read with the `mcap` package: independent of the stub that serves the file."""
    from mcap.reader import make_reader

    out = {}
    with open(path, "rb") as f:
        reader = make_reader(f)
        stats = reader.get_summary().statistics
        for _, channel, message in reader.iter_messages():
            out.setdefault(channel.topic, []).append(message.log_time)
    return out, stats.message_start_time, stats.message_end_time


def with_gap(path, out, at_s=1.0, tail_s=0.8, longer_s=2.0):
    """The recording's first `at_s` and its last `tail_s`, `longer_s` further apart than they were: what a reader that stood still while it recorded leaves (main's run 52936664074)."""
    from mcap.reader import make_reader
    from mcap.writer import Writer

    with open(path, "rb") as f, open(out, "wb") as g:
        reader, writer = make_reader(f), Writer(g)
        writer.start()
        stats, schemas, channels = reader.get_summary().statistics, {}, {}
        for schema, channel, m in reader.iter_messages():
            early = m.log_time - stats.message_start_time <= at_s * 1e9
            if not early and stats.message_end_time - m.log_time > tail_s * 1e9:
                continue
            if schema.id not in schemas:
                schemas[schema.id] = writer.register_schema(schema.name, schema.encoding, schema.data)
            if channel.id not in channels:
                channels[channel.id] = writer.register_channel(channel.topic, channel.message_encoding, schemas[schema.id], dict(channel.metadata))
            later = 0 if early else int(longer_s * 1e9)
            writer.add_message(channels[channel.id], m.log_time + later, m.data, m.publish_time + later, m.sequence)
        for m in reader.iter_metadata():
            writer.add_metadata(m.name, dict(m.metadata))
        writer.finish()
    return out


def longest_gap_s(path):
    times = sorted(t for logs in file_logs(path)[0].values() for t in logs)
    return max(b - a for a, b in zip(times, times[1:])) / 1e9


def streams_table():
    """runfile.sensors.STREAMS, read as text: outpost_sensor may not import runfile (check_boundaries)."""
    tree = ast.parse((Path(__file__).resolve().parents[2] / "runfile" / "src" / "runfile" / "sensors.py").read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "STREAMS":
            return ast.literal_eval(node.value)
    raise AssertionError("runfile/sensors.py has no STREAMS")


def undelivered(reqs):
    """The answers of a seek or an open that the page holds back, not yet handed over: the one that ended each stream's walk through the messages tied at a log time (the
    message after the tie, kept for Play). It is the last request of the stream, an after_index one, and a 200."""
    last = {}
    for r in reqs:
        last[r["topic"]] = r
    return sum(r["after_index"] is not None and r["status"] == 200 for r in last.values())


class RunPage:
    """A page of the stub (or of a proxy before it). The API answers 204 when there is nothing (a 204 logs nothing in the console), so any console error, any 4xx and any
    failed request is a problem."""

    def __init__(self, browser, url):
        self.ctx = browser.new_context(viewport={"width": 1100, "height": 900})
        self.ctx.add_init_script(INSTRUMENT)
        self.ctx.add_init_script(RAF_COUNT)
        self.page = page = self.ctx.new_page()
        self.problems, self.requested = [], []

        page.on("pageerror", lambda e: self.problems.append(f"pageerror: {e}"))
        page.on("console", lambda m: m.type == "error" and self.problems.append(f"console: {m.text}"))
        page.on("requestfailed", lambda r: self.problems.append(f"failed: {r.url}"))
        page.on("response", lambda r: r.status >= 400 and self.problems.append(f"{r.status}: {r.url}"))
        page.on("request", lambda r: self.requested.append((r.method, r.url)))
        page.goto(url)

    def link(self, text, timeout=30000):
        self.page.wait_for_function("(t) => document.querySelector('.vw-link').textContent === t", arg=text, timeout=timeout)

    def settle(self, timeout=20):
        """The counters once nothing more arrives or is drawn: every message received was drawn or replaced by a later one, twice in a row 200 ms apart."""
        deadline, prev = time.monotonic() + timeout, None
        while time.monotonic() < deadline:
            c = self.page.evaluate("({ ...window.viewer.counters })")
            if c["received"] > 0 and c["received"] == c["drawn"] + c["replaced"] + c["decodeErrors"] and c == prev:
                return c
            prev = c
            time.sleep(0.2)
        raise AssertionError(f"the page did not settle: {prev}")


def run_checks(browser, control, det_recordings, every):
    """The run source against the seek API's stand-in: a run of the reader's own recording (depth, colour, detections, with their calibration and stats), opened, seeked,
    played, behind a path prefix and while still being written, and a run with a message on every stream the run format names."""
    seam = Seam(control)
    seam.call("controller.acquire")
    before = set(det_recordings.glob("cam-*.mcap"))
    seam.call("record.start", streams=["depth", "color", "detections"], note="a run through the seek API", decimate_hz=5)
    until_recorded(seam, 3.0)
    seam.call("record.stop")
    seam.close()
    (path,) = set(det_recordings.glob("cam-*.mcap")) - before
    if (gap := longest_gap_s(path)) > 1.0:
        print(f"NOTE the fake camera's recording holds nothing for {gap:.2f} s: the reader stood still while it recorded")
    table = streams_table()
    written = every / "every-stream.mcap"
    subprocess.run([str(VENV_BIN / "python"), str(SENSOR / "tests" / "write_every_stream.py"), str(written), json.dumps(table)], check=True, capture_output=True, text=True)

    stub = seek_stub.Stub()
    try:
        stub.add("workshop/bench/replay", path)
        stub.add("workshop/bench/growing", path, live=True, step_s=1.0, delay_s=0.3)
        gapped = with_gap(path, every / "gapped.mcap")
        stub.add("workshop/bench/gapped", gapped, live=True, step_s=1.0, delay_s=0.3)
        stub.add("workshop/bench/every", written)
        stub.add("workshop/bench/noparts", path, parts=[])
        stub.add("workshop/bench/early", path, lead_ns=1_040_000_000)
        run_open_seek_checks(browser, stub, "workshop/bench/replay", path)
        run_play_checks(browser, stub, "workshop/bench/replay", path)
        run_prefix_checks(browser, stub, "workshop/bench/replay")
        run_live_checks(browser, stub, "workshop/bench/growing", path)
        run_live_checks(browser, stub, "workshop/bench/gapped", gapped)
        run_every_checks(browser, stub, "workshop/bench/every", table)
        run_noparts_checks(browser, stub, "workshop/bench/noparts")
        run_early_start_checks(browser, stub, "workshop/bench/early", path)
    finally:
        stub.shutdown()
        stub.server_close()


def run_open_seek_checks(browser, stub, key, path):
    logs, start, end = file_logs(path)
    span = (end - start) / 1e6
    mark = len(stub.log)
    o = RunPage(browser, f"{stub.base}/?run={key}")
    page = o.page
    for sel in ('.vw-panel[data-topic="/cam/depth"] canvas', '.vw-panel[data-topic="/cam/color"] canvas.vw-overlay'):
        page.wait_for_selector(sel, timeout=30000)
    page.wait_for_function("window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
    o.link("recorded")
    c = o.settle()
    since = stub.log[mark:]
    msgs = [r for r in since if r["kind"] == "message"]
    check("run source: opens at the playhead, paused: both images and the boxes drawn, the link says recorded", c["depthUploads"] > 0 and c["colorUploads"] > 0 and c["overlayDraws"] > 0, c)
    header = page.inner_text(".vw-device")
    check("run source: the header names the run and its stream count", f"run {key}" in header and "5 streams" in header, header)
    part = stub.runs[key].parts[0]
    check("run source: the stub's part has the step 2 field names: program, device (maker, model, serial), link, calibration_sha256, settings_sha256, rate_hz",
          {"program", "device", "link", "calibration_sha256", "settings_sha256", "rate_hz"} <= set(part) and {"maker", "model", "serial"} <= set(part["device"]), part)
    sha = page.get_attribute('.vw-kv[data-k="calibration"]', "title")
    check("run source: the header shows the unit, link and calibration hash from the run's parts (the whole hash in the tooltip)",
          all(x in header for x in (f"{part['device']['maker']} {part['device']['model']}", f"serial {part['device']['serial']}", f"link USB {part['link']}", f"calibration {part['calibration_sha256'][:12]}"))
          and sha == part["calibration_sha256"] and len(sha) == 64, (header, sha))
    first_topic = next(t for t in logs if logs[t][0] == start)
    with urllib.request.urlopen(f"{stub.base}/api/v1/runs/{key}/stream?topic={urllib.parse.quote(first_topic)}&t={start}") as r:
        exposed = r.headers.get("Access-Control-Expose-Headers", "")
        check("run source: a stream answer exposes X-Log-Time-Ns, X-Publish-Time-Ns and X-Index, and carries X-Index (0 for the first message)", exposed == "X-Log-Time-Ns, X-Publish-Time-Ns, X-Index" and r.headers.get("X-Index") == "0", (exposed, r.headers.get("X-Index")))
    # a t outside [start_ns, end_ns] as the Observatory answers it (620cc92d): before the first message none (204), after the last the last (the first of its ties)
    with urllib.request.urlopen(f"{stub.base}/api/v1/runs/{key}/stream?topic={urllib.parse.quote(first_topic)}&t={start - 1}") as r:
        before = r.status
    with urllib.request.urlopen(f"{stub.base}/api/v1/runs/{key}/stream?topic={urllib.parse.quote(first_topic)}&t={start + 10**15}") as r:
        after_end = (r.status, r.headers.get("X-Log-Time-Ns"), r.headers.get("X-Index"))
    times = logs[first_topic]
    check("run source: a t before the first message is 204, and after the last it is the last message (as the Observatory's seek path)",
          before == 204 and after_end == (200, str(times[-1]), str(times.index(times[-1]))), (before, after_end, times[-1]))
    check("run source: the duration is the API's start_ns to end_ns", abs(page.evaluate("window.viewer.player.duration") - span) < 1e-6, (page.evaluate("window.viewer.player.duration"), span))
    first = {}
    for r in msgs:
        first.setdefault(r["topic"], r)
    check("run source: opening asks each of the five drawn streams, at t = start_ns exactly (an epoch ns is beyond 2^53: it is not rounded)",
          set(first) == set(logs) and all(r["t"] == start and not r["after"] for r in first.values()), {t: (r["t"] - start, r["after"]) for t, r in first.items()})
    check("run source: every request of the page went to the API or to the page's own files, none with a Range header and none for a .mcap",
          all(r["kind"] in ("page", "lib", "listing", "message") for r in since) and not any(r["range"] or ".mcap" in r["path"] for r in since), [r["path"] for r in since if r["kind"] == "other"][:3])
    check("run source: the API's own paths only: /streams once, /stream?topic= for the rest", sum(r["kind"] == "listing" for r in since) == 1
          and all(r["path"].startswith(f"/api/v1/runs/{key}/stream") for r in since if r["kind"] in ("listing", "message")), [r["path"] for r in since if r["kind"] == "listing"])
    depth, colour = page.evaluate(PIXELS, '[data-topic="/cam/depth"] canvas'), page.evaluate(PIXELS, '[data-topic="/cam/color"] canvas')
    check("run source: depth and colour are drawn at their size, from the bytes the API sent", depth["w"] == 64 and depth["opaque"] == 64 * 48 and depth["colours"] > 1
          and colour["w"] == 64 and colour["opaque"] == 64 * 48 and colour["colours"] > 50, (depth, colour))
    ov = page.evaluate("window.viewer.debug.overlay")
    check("run source: the detections overlay is drawn, with the model's checksum from the stream's metadata", ov is not None and ov["total"] == 3 and len(ov["sha256"] or "") == 64, ov)
    check("run source: nothing is listed as not drawn", page.locator(".vw-notes li").count() == 0, page.inner_text(".vw-notes"))
    n200 = sum(r["status"] == 200 for r in msgs) - undelivered(msgs)
    check("run source: received equals the 200 answers less the ones held for Play (a message is received once), and each was drawn or replaced by a later one",
          c["received"] == n200, (c["received"], n200))
    check("run source: every answer carries X-Index, and the page reads every message tied at the log time it was given: each stream is asked after_index=its index until the time changes",
          all(r["index"] is not None for r in msgs if r["status"] == 200) and all(r["after_index"] is not None for r in msgs if r["after_index"] is not None and r["status"] in (200, 204)),
          [(r["topic"], r["index"], r["after_index"], r["status"]) for r in msgs])

    # ---- seek: the slider to the middle asks each drawn stream for its message at or before the playhead
    mid = int(span / 2)
    t_mid = start + mid * 10**6
    mark = len(stub.log)
    page.evaluate("(v) => { const s = document.querySelector('.vw-position'); s.value = v; s.dispatchEvent(new Event('input', { bubbles: true })); }", mid)
    page.wait_for_function("(m) => Math.abs(window.viewer.player.position - m) < 2", arg=mid, timeout=10000)
    o.link("recorded")
    c2 = o.settle()
    seek = [r for r in stub.log[mark:] if r["kind"] == "message"]
    plain = [t for t in logs if not t.endswith("/calibration")]
    one = {t: [r for r in seek if r["topic"] == t] for t in logs}
    check("run source: a seek asks each drawn stream at the playhead, t exact, once without after_index; the message at or before t is the stream's own",
          all(one[t][0]["t"] == t_mid and not one[t][0]["after"] and one[t][0]["after_index"] is None for t in logs) and not any(r["after"] for r in seek)
          and all(sum(r["after_index"] is None for r in one[t]) == 1 for t in logs), {t: len(v) for t, v in one.items()})
    check("run source: and the message each answer holds is the file's latest at or before t",
          all(one[t][0]["log"] == max(x for x in logs[t] if x <= t_mid) for t in logs), {t: (one[t][0]["log"] - t_mid) for t in logs})
    # the walk through a tie: after_index = the index of the answer before, while the log time stays the same; the answer that changes it (or a 204) ends it
    walks = {t: [r for r in one[t] if r["status"] == 200] for t in logs}
    ok = all(all(one[t][k + 1]["after_index"] == one[t][k]["index"] for k in range(len(one[t]) - 1)) and one[t][-1]["after_index"] is not None
             and (one[t][-1]["status"] == 204 or one[t][-1]["log"] != one[t][0]["log"]) and all(r["log"] == one[t][0]["log"] for r in one[t][:-1]) for t in logs)
    check("run source: each stream's walk: after_index is the index of the answer before, and it ends on the first answer with another log time or on a 204", ok,
          {t: [(r["index"], r["after_index"], r["status"]) for r in one[t]] for t in logs})
    cal = one["/cam/calibration"]
    tied = logs["/cam/calibration"].count(one["/cam/calibration"][0]["log"])
    check("run source: every calibration of the tick is reachable: the file has %d messages at the log time the seek landed on and the walk answers all %d, at their indexes in order" % (tied, tied),
          tied >= 1 and [r["index"] for r in cal[:tied]] == list(range(cal[0]["index"], cal[0]["index"] + tied)) and all(r["log"] == cal[0]["log"] for r in cal[:tied]),
          [(r["index"], r["log"] - cal[0]["log"], r["status"]) for r in cal])
    n200 = sum(r["status"] == 200 for r in seek) - undelivered(seek)
    check("run source: the transport stays paused after the seek, and what arrived was received once", not page.evaluate("window.viewer.player.playing") and c2["received"] - c["received"] == n200,
          (c2["received"] - c["received"], n200))
    calls_seek = page.evaluate("window.viewer.counters.cloudUpdates")
    check("run source: the point cloud draws from the depth stream's calibration, found among the calibrations of the tick", calls_seek > 0 and page.evaluate("window.viewer.debug.cloud.count") > 500,
          page.evaluate("({ ...window.viewer.counters })"))

    # ---- pause: the playhead stops where it was, and play goes on to the end
    page.click('[data-action="play"]')
    page.wait_for_function("(m) => window.viewer.player.position > m + 400", arg=mid, timeout=10000)
    page.click('[data-action="play"]')
    held = page.evaluate("window.viewer.player.position")
    time.sleep(0.5)
    check("run source: pause stops the playhead where it was", not page.evaluate("window.viewer.player.playing") and page.evaluate("window.viewer.player.position") == held
          and page.inner_text('[data-action="play"]') == "Play", held)
    page.click('[data-action="play"]')
    o.link("ended", timeout=30000)
    c3 = o.settle()
    calls = page.evaluate("({ ...window.__calls })")
    check("run source: played to the end: the link says ended, the slider and the readout are at the end", int(page.input_value(".vw-position")) >= int(span) - 1
          and f"{span / 1000:.1f} / {span / 1000:.1f} s" in page.inner_text(".vw-time"), page.inner_text(".vw-time"))
    check("run source: the draw rules hold on a run: one putImageData for each depth image, one drawImage for each colour image, no fillRect, one stroke for each box, nothing failed to decode",
          calls["putImageData"] == c3["depthUploads"] and calls["drawImage"] == c3["colorUploads"] and calls["fillRect"] == 0 and calls["strokeRect"] == c3["overlayBoxes"] and c3["decodeErrors"] == 0, (calls, c3))
    check("run source: latest wins and the page says so: every message received was drawn or replaced", c3["received"] == c3["drawn"] + c3["replaced"], c3)
    check("run source: the cloud's geometry was made at most once", c3["cloudGeometries"] <= 1, c3)
    none = sum(r["status"] == 204 for r in stub.log[mark:] if r["kind"] == "message")
    check("run source: no page error, console error, 4xx or failed request, with %d 'none' answers (204) on the way: a 204 logs nothing" % none, not o.problems and none > 0, (o.problems, none))
    o.ctx.close()


def run_play_checks(browser, stub, key, path):
    """Open at a playhead in the middle, play to the end uninterrupted: each stream is stepped with after=1 from the last message it handed over, in order, once."""
    logs, start, end = file_logs(path)
    span = (end - start) / 1e6
    mid = int(span / 2)
    t_mid = start + mid * 10**6
    mark = len(stub.log)
    o = RunPage(browser, f"{stub.base}/?run={key}&t={mid}")
    page = o.page
    page.wait_for_function("window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
    o.link("recorded")
    o.settle()
    opening = [r for r in stub.log[mark:] if r["kind"] == "message"]
    check("run source: opened at a playhead (t=%d ms): the position is it, and each stream asked at t exactly" % mid, abs(page.evaluate("window.viewer.player.position") - mid) < 1
          and all(r["t"] == t_mid and not r["after"] for r in opening if r["after_index"] is None and not r["topic"].endswith("calibration")) and len({r["topic"] for r in opening}) == len(logs),
          [(r["topic"], r["t"] - t_mid) for r in opening])
    mark = len(stub.log)
    raf0 = page.evaluate("window.__raf")
    page.click('[data-action="play"]')
    o.link("ended", timeout=30000)
    raf1 = page.evaluate("window.__raf")
    c = o.settle()
    played = [r for r in stub.log[mark:] if r["kind"] == "message"]
    ok, detail = True, {}
    for topic, times in logs.items():
        seq = [r for r in opening + played if r["topic"] == topic]
        mine = [r for r in played if r["topic"] == topic]
        answers = [r for r in seq if r["status"] == 200]
        want = list(range(answers[0]["index"], len(times)))   # every message from the first the page was given to the last, each once
        prev, linked = None, True
        for r in seq:
            if r["after_index"] is not None:
                linked &= prev is not None and r["after_index"] == prev["index"] and r["t"] == prev["log"]
            if r["status"] == 200:
                prev = r
        ends = [r for r in mine if r["status"] == 204]
        ok &= [r["index"] for r in answers] == want and linked and len(ends) == 1 and mine[-1]["status"] == 204 and all(r["after_index"] is not None for r in mine)
        detail[topic] = (len(answers), len(want), linked, len(ends))
    check("run source: played from the middle, each stream was stepped with after_index = the index of the answer before: every message from the first given to the last, in index order, once, ending on one 204", ok, detail)
    cal = logs["/cam/calibration"]
    cal_got = [r for r in opening + played if r["topic"] == "/cam/calibration" and r["status"] == 200]
    check("every calibration of a tick is reachable: the file has %d calibrations at %d log times; from the first the page was given, it was served each one, none skipped"
          % (len(cal), len(set(cal))), len(cal) > len(set(cal)) > 0 and [r["index"] for r in cal_got] == list(range(cal_got[0]["index"], len(cal))), (len(cal), len(cal_got)))
    n200 = sum(r["status"] == 200 for r in opening + played)
    check("run source: received equals the answers the API sent (nothing dropped or doubled), and the playhead ended at the run's end", c["received"] == n200 and abs(page.evaluate("window.viewer.player.position") - span) < 1e-6, (c["received"], n200))
    most = max(sum(r["status"] == 200 and r["topic"] == t for r in played) for t in logs)
    check("run source: never faster than the page draws: no stream had more messages than animation frames", most <= raf1 - raf0, (most, raf1 - raf0))
    check("run source: no page error, console error or failed request", not o.problems, o.problems)
    o.ctx.close()


def run_early_start_checks(browser, stub, key, path):
    """A run that began before its first sensor message (start_ns is the run's, as the real Observatory's): opened at playhead 0 the page draws the first sensor frame."""
    logs, _, _ = file_logs(path)
    lead = (min(v[0] for v in logs.values()) - stub.runs[key].start) / 1e6
    o = RunPage(browser, f"{stub.base}/?run={key}")
    o.page.wait_for_function("window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
    o.link("recorded")
    try:
        c = o.settle()
    except AssertionError:   # nothing arrived: the check below says so
        c = o.page.evaluate("({ ...window.viewer.counters })")
    pos = o.page.evaluate("window.viewer.player.position")
    check("run source: a run whose first sensor message is %.0f ms after start_ns, opened at playhead 0, draws depth (beyond opening's 250 ms slack)" % lead,
          lead > 250 and c["received"] > 0 and c["depthUploads"] > 0, (lead, c))
    check("run source: and the playhead is the first sensor message's offset from start_ns, paused", abs(pos - lead) < 1 and not o.page.evaluate("window.viewer.player.playing"), (pos, lead))
    check("run source: and no console error or failed request", not o.problems, o.problems)
    o.ctx.close()


def run_noparts_checks(browser, stub, key):
    """A run whose record has no parts: the header is what it was before parts, the key and the stream count."""
    o = RunPage(browser, f"{stub.base}/?run={key}")
    o.page.wait_for_function("window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
    o.link("recorded")
    header = o.page.inner_text(".vw-device")
    check("run source: a run with no parts has the header of the key and the stream count, no unit, link or calibration", f"run {key}" in header and "5 streams" in header
          and not any(x in header for x in ("serial", "link", "calibration")), header)
    check("run source: and no console error or failed request", not o.problems, o.problems)
    o.ctx.close()


def run_prefix_checks(browser, stub, key):
    """The run source behind a prefix-stripping proxy: the API is reached by a path relative to the page, so nothing leaves the prefix."""
    proxy = PrefixProxy(stub.server_address[1], "/run-view")
    try:
        mark = len(stub.log)
        o = RunPage(browser, f"{proxy.base}/run-view/?run={key}")
        page = o.page
        page.wait_for_function("window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
        o.link("recorded")
        page.click('[data-action="play"]')
        page.wait_for_function("window.viewer.player.position > 500", timeout=15000)
        paths = sorted({urllib.parse.urlsplit(u).path for _, u in o.requested})
        api = [p for p in paths if "/api/v1/runs/" in p]
        check("behind /run-view/ (run): no request left the prefix, and the page asked its library and the API through it",
              not proxy.outside and all(p.startswith("/run-view/") for p in paths) and any("/lib/viewer/seek.js" in p for p in paths)
              and all(p.startswith(f"/run-view/api/v1/runs/{key}/stream") for p in api) and len(api) >= 2, (proxy.outside, paths[:8]))
        check("behind /run-view/ (run): the run drew through it, and the seek API's headers came through the proxy", page.evaluate("window.viewer.counters.depthUploads") > 0
              and page.evaluate("window.viewer.counters.colorUploads") > 0, page.evaluate("({ ...window.viewer.counters })"))
        check("behind /run-view/ (run): no console error, no failed request, no 4xx (a 'none' is a 204)", not o.problems, o.problems)
        check("behind /run-view/ (run): no byte range, no .mcap", not any(r["range"] or ".mcap" in r["path"] for r in stub.log[mark:]))
        o.ctx.close()
    finally:
        proxy.shutdown()
        proxy.server_close()


def run_live_checks(browser, stub, key, path):
    """A run still being written: /streams says live and its end_ns is the latest record, which grows with each read (the stub reveals a second of the file for each);
    the viewer reads /streams again, extends the duration and the slider, and waits at the end rather than stop until the answer says the run is finished."""
    logs, start, end = file_logs(path)
    span = (end - start) / 1e6
    mark = len(stub.log)
    o = RunPage(browser, f"{stub.base}/?run={key}")
    page = o.page
    page.wait_for_function("window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
    o.link("recorded")
    d0 = page.evaluate("window.viewer.player.duration")
    check("live run: opened with the end the first read gave, which is not the file's end, and the header says it is still being written",
          page.evaluate("window.viewer.player.live") is True and d0 < span - 500 and "still being written" in page.inner_text(".vw-device"), (d0, span))
    page.evaluate("""() => { window.__sample = () => { const p = window.viewer.player;
        window.__samples.push({ d: p.duration, pos: p.position, live: p.live, playing: p.playing, link: document.querySelector('.vw-link').textContent, max: +document.querySelector('.vw-position').max }); };
        window.__samples = []; setInterval(window.__sample, 40); }""")
    page.click('[data-action="play"]')
    o.link("ended", timeout=40000)
    # one more sample at 'ended': the last read's longer end and 'ended' can come within one frame, between two 40 ms samples, so the last sample
    # could still hold the end before it (seen once: 2999.64 against the file's 3000.17 ms, with the stub's last answer right)
    samples = page.evaluate("(() => { window.__sample(); return window.__samples; })()")
    c = o.settle()
    reads = [r for r in stub.log[mark:] if r["kind"] == "listing"]
    check("live run: /streams was read again: more than twice, with the end growing and the last answer 'live: false'",
          len(reads) >= 3 and len({r["end_ns"] for r in reads}) >= 3 and reads[-1]["live"] is False and all(r["live"] for r in reads[:-1]), [(r["end_ns"] - start, r["live"]) for r in reads])
    durations = [s["d"] for s in samples]
    check("live run: the duration only grew, to the file's span, and the slider's maximum followed it", durations == sorted(durations) and abs(durations[-1] - span) < 1e-6 and durations[0] < durations[-1]
          and samples[-1]["max"] >= int(span) and samples[0]["max"] < samples[-1]["max"], (durations[0], durations[-1], span))
    waited = [s for s in samples if s["live"] and s["playing"] and s["pos"] >= s["d"] - 1e-6]
    check("live run: the playhead reached the end of what was written while the run was live and stayed playing, not ended", len(waited) >= 1 and all(s["link"] == "playing" for s in waited), len(waited))
    check("live run: 'ended' was never said while the run was live", all(not s["live"] for s in samples if s["link"] == "ended"))
    got = {t: sorted({r["log"] for r in stub.log[mark:] if r["kind"] == "message" and r["topic"] == t and r["status"] == 200}) for t in logs}
    check("live run: every message of the finished run reached the page, whatever the end was when it was asked",
          all(got[t] == sorted(set(logs[t])) for t in logs) and c["received"] == sum(1 for r in stub.log[mark:] if r["kind"] == "message" and r["status"] == 200),
          {t: (len(got[t]), len(set(logs[t]))) for t in logs})
    cal_idx = sorted({r["index"] for r in stub.log[mark:] if r["kind"] == "message" and r["topic"] == "/cam/calibration" and r["status"] == 200})
    check("live run: every calibration of the finished run was reached, by index (ties walked, none skipped)", cal_idx == list(range(len(logs["/cam/calibration"]))), (len(cal_idx), len(logs["/cam/calibration"])))
    check("live run: no page error or failed request", not o.problems, o.problems)
    o.ctx.close()


def run_every_checks(browser, stub, key, table):
    """C2's viewer side and the viewer test for every sensor channel the run format names: a message on each stream of runfile.sensors.STREAMS, each drawn or listed
    under 'Channels not drawn', none throwing, and a stream the page does not draw never asked for."""
    expect = {   # stream -> what shows it: a selector of what is drawn, or the text its note holds (the schema, or the image encoding)
        "depth": ('[data-topic="/cam/depth"] canvas', None), "color": ('[data-topic="/cam/color"] canvas', None), "calibration": ('.vw-panel[aria-label^="Point cloud"]', None),
        "detections": ('.vw-overlay', None), "stats": ('.vw-stat[data-stream="depth"]', None),
        "infra1": (None, "mono8"), "infra2": (None, "mono8"), "video": (None, "foxglove.CompressedVideo"), "points": (None, "foxglove.PointCloud"), "scan": ('[data-topic="/cam/scan"] canvas.vw-scan', None),
        # the phone's (runfile 2026-12-22): its imu, pose and status have panels; its depth confidence is a mono8 RawImage, refused by its encoding like infra1
        "imu": ('[data-topic="/cam/imu"] .vw-imu-rows', None), "pose": ('[data-topic="/cam/pose"] canvas.vw-pose', None),
        "phone_status": ('[data-topic="/cam/phone_status"] .vw-phone-rows', None), "depth_confidence": (None, "mono8"),
        # a call to a model (RFC-0052): written by the perception process and the model proxy, never by a reader; no panel
        "calls": (None, "outpost.ModelCall"), "answers": (None, "outpost.PerceptionAnswer")}
    check("every stream of runfile.sensors.STREAMS is accounted for, drawn or not drawn (a new stream fails here until it is decided)", set(expect) == set(table), sorted(set(expect) ^ set(table)))
    mark = len(stub.log)
    o = RunPage(browser, f"{stub.base}/?run={key}")
    page = o.page
    page.wait_for_function("window.viewer.player && window.viewer.player.duration > 0", timeout=30000)
    o.link("recorded")
    page.wait_for_function("window.viewer.debug.cloud && window.viewer.counters.cloudUpdates > 0", timeout=30000)
    c = o.settle()
    notes = page.evaluate("[...document.querySelectorAll('.vw-notes li')].map(l => l.textContent)")
    for stream, (selector, reason) in expect.items():
        topic = f"/cam/{stream}"
        if selector:
            check(f"every stream: {stream} ({table[stream]}) is drawn", page.locator(selector).count() >= 1 and not any(n.startswith(topic + ":") for n in notes), (selector, notes))
        else:
            check(f"every stream: {stream} ({table[stream]}) is listed under 'Channels not drawn' with {reason}", any(n.startswith(topic + ":") and reason in n for n in notes), notes)
    asked = {r["topic"] for r in stub.log[mark:] if r["kind"] == "message"}
    check("every stream: only the streams the page draws were asked for (infra1, infra2 and depth_confidence are RawImages: asked, and refused by their encoding); video and points never",
          asked == {f"/cam/{s}" for s, (sel, _) in expect.items() if sel} | {"/cam/infra1", "/cam/infra2", "/cam/depth_confidence"}, sorted(asked))
    check("every stream: nothing threw: no page error, no decode or draw failure, no 4xx", c["decodeErrors"] == 0 and not o.problems and not any("failed" in n for n in notes), (c["decodeErrors"], o.problems, notes))
    stats_row = page.inner_text('.vw-stat[data-stream="depth"]')
    check("every stream: the stats are shown as recorded (the fixture's 10.0 Hz and its frame count), not recomputed", "10.0 Hz" in stats_row and "1 frames" in stats_row, stats_row)
    bad = page.evaluate("import('./lib/viewer/viewer.js').then((m) => { const e = []; for (const k of ['a/b', 'a/b/c/d', 'A/b/c', 'a/b/../c', '']) { try { m.run('api/v1', k); e.push('accepted ' + k); } catch (x) { e.push(x.message); } } return e; })")
    check("a run key is three parts of [a-z0-9_-]: any other is refused where the source is made", all("robot/scene/run" in m for m in bad), bad)
    shapes = page.evaluate("""import('./lib/viewer/viewer.js').then((m) => ({
        none: m.live('ws://h/'), text: m.live('ws://h/', 'abc'), opts: m.live('ws://h/', { token: 'abc' }), empty: m.live('ws://h/', {}),
        rec: m.recorded('http://h/a.mcap'), recTok: m.recorded('http://h/a.mcap', { token: 'abc' }) }))""")
    check("the remote entrance's token is opt-in: live(url) and recorded(url) carry none, live(url, 'abc') as before and live(url, {token}) and recorded(url, {token}) carry it",
          shapes == {"none": {"kind": "live", "url": "ws://h/"}, "text": {"kind": "live", "url": "ws://h/", "token": "abc"}, "opts": {"kind": "live", "url": "ws://h/", "token": "abc"},
                     "empty": {"kind": "live", "url": "ws://h/"}, "rec": {"kind": "recorded", "url": "http://h/a.mcap"}, "recTok": {"kind": "recorded", "url": "http://h/a.mcap", "token": "abc"}}, shapes)
    refusal = page.evaluate("""import('./lib/viewer/foxglove.js').then(async (m) => {
        const wait = (ms) => new Promise((r) => setTimeout(r, ms));
        const run = async (token, answer, openFirst) => {
          const urls = [], states = [], probes = [];
          class FakeWS {   // the browser's view of a refused opening: it never opens and closes at once, the same as a dropped network
            constructor(url) { urls.push(url); this.protocol = ''; setTimeout(() => { if (openFirst) this.onopen && this.onopen({}); setTimeout(() => this.onclose && this.onclose({ code: 1006, reason: '' }), 5); }, 5); }
            close() {} send() {}
          }
          const c = m.connect('ws://h:1/', { token, WebSocketImpl: FakeWS, onState: (s) => states.push(s),
            fetchImpl: async (u) => { probes.push(u); if (answer === 'throw') throw new TypeError('network'); return { ok: true, json: async () => ({ token: answer }) }; } });
          await wait(1000);
          c.close();
          return { sockets: urls.length, probes, states };
        };
        return { refused: await run('bad', 'refused', false), down: await run('good', 'accepted', false), dropped: await run('good', 'accepted', true), nonet: await run('good', 'throw', false) };
    })""")
    r = refusal
    check("a refused token is not retried: one socket, one probe at the gate with probe=token, state 'refused' and no 'closed' (no reconnect attempt within 1 s)",
          r["refused"]["sockets"] == 1 and len(r["refused"]["probes"]) == 1 and "probe=token" in r["refused"]["probes"][0] and r["refused"]["probes"][0].startswith("http://h:1/")
          and r["refused"]["states"].count("refused") == 1 and "closed" not in r["refused"]["states"], r)
    check("a connection that never opened and was not refused (the gate says accepted, or does not answer) still reconnects, as before",
          r["down"]["sockets"] >= 2 and "refused" not in r["down"]["states"] and r["nonet"]["sockets"] >= 2 and "refused" not in r["nonet"]["states"], r)
    check("a connection that opened and dropped reconnects without asking the gate", r["dropped"]["sockets"] >= 2 and r["dropped"]["probes"] == [], r)
    o.ctx.close()


if __name__ == "__main__":
    main()
    print("FAILED: " + ", ".join(failures) if failures else "ALL PASS")
    sys.exit(1 if failures else 0)
