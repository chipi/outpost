"""The viewer's IMU and pose panels in headless Chromium (ADR-0042 decision 8 and its amendment of 2026-12-20, libs/web/viewer/CONTRACT.md "The IMU panel" and "The pose panel"):
a stub that publishes outpost.Imu on /phone/imu and foxglove.PoseInFrame on /phone/pose (serve_imu_pose_stub.py: the reader's own channel classes over the Foxglove SDK's server)
and `outpost-sensor view` on free ports, both started as programs. The panels are checked from what the page draws and says: a known turn rate and acceleration are plotted at
the height they belong, the values and units are read out, the magnetic field and the orientation (as roll, pitch and yaw) are given or "not given", the pose's trail moves and its
heading is the direction of travel, a channel that never publishes a pose (or stops) says "no pose: tracking not normal or no data", a theme switch draws both again, the
layout's order, and the DRAW RULES (a path and a stroke for each series, never a DOM node or a draw for each sample).

Run with the Observatory's venv (it has Playwright) after `uv sync` in libs/sensor, like test_viewer_page.py:
  cd apps/observatory && uv run --frozen python ../../libs/sensor/tests/test_viewer_imu_pose_page.py
Not a unittest module. `make test-viewer-pages` runs it after test_viewer_scan_page.py."""

import math
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_viewer_page as base  # noqa: E402  (the page test's helpers: launch, start, open_page, check, INSTRUMENT)

from test_viewer_page import SENSOR, VENV_BIN, check, failures, launch, open_page, start  # noqa: E402

STUB = str(SENSOR / "tests" / "serve_imu_pose_stub.py")
MIN_PLOT_H = 160
NO_POSE = "no pose: tracking not normal or no data"

# the fill, stroke and fillText calls the panels make: the draw rules count them
CALLS = """
(() => {
  const n = { fill: 0, stroke: 0, fillRect: 0, strokeRect: 0 };
  window.__plotCalls = n;
  for (const name of Object.keys(n)) { const f = CanvasRenderingContext2D.prototype[name]; CanvasRenderingContext2D.prototype[name] = function (...a) { n[name]++; return f.apply(this, a); }; }
})();
"""

# how many pixels of the token's colour (as the page resolves it now) lie in the box x, y, w, h of the canvas that `sel` names
INK = """([sel, token, x, y, w, h]) => {
  const probe = document.createElement('span'); probe.style.color = getComputedStyle(document.documentElement).getPropertyValue(token).trim(); document.body.append(probe);
  const [R, G, B] = getComputedStyle(probe).color.match(/\\d+/g).map(Number); probe.remove();
  const c = document.querySelector(sel), d = c.getContext('2d').getImageData(Math.max(0, Math.round(x)), Math.max(0, Math.round(y)), w, h).data;
  let hits = 0;
  for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 200 && Math.abs(d[i] - R) < 12 && Math.abs(d[i + 1] - G) < 12 && Math.abs(d[i + 2] - B) < 12) hits++;
  return hits;
}"""
TURN = '.vw-panel[data-topic="/phone/imu"] canvas[data-plot=turn]'
ACCEL = '.vw-panel[data-topic="/phone/imu"] canvas[data-plot=accel]'
# the pose's debug state and the pixels at its positions, read in ONE page turn: the canvas and `debug.pose` are of the same draw. Read apart, a pose arriving between the
# two moved the trail and the box sampled held none of its ink (main went red on it)
POSE_INK = f"""([sel, dot, trail]) => {{
  const ink = {INK}, d = window.viewer.debug.pose;
  return {{ d, here: ink([sel, dot, d.at[0] - 4, d.at[1] - 4, 9, 9]), start: trail ? ink([sel, trail, d.from[0] - 5, d.from[1] - 5, 11, 11]) : null }};
}}"""
POSE = '.vw-panel[data-topic="/phone/pose"] canvas.vw-pose'


def band(page, sel, token, value, scale):
    """Pixels of the series' colour in a band of rows around the height `value` is plotted at, across the right part of the plot (the newest second or two of a window that has filled that far)."""
    g = page.evaluate("window.viewer.debug.imu.plot")   # the plot is as wide as its panel: width, height and the legend's headroom come from the page
    mid = g["h"] / 2
    k = (mid - g["top"]) / scale
    return page.evaluate(INK, [sel, token, g["w"] * 0.6, mid - value * k - 3, g["w"] * 0.3, 7])


def row(page, name):
    return page.inner_text(f'.vw-panel[data-topic="/phone/imu"] [data-k={name}]')


def wait_imu(page, n=5):
    page.wait_for_function(f"window.viewer && window.viewer.counters.imuDraws >= {n}", timeout=30000)


def wait_samples(page, n=120):
    page.wait_for_function(f"window.viewer && window.viewer.debug.imu && window.viewer.debug.imu.samples >= {n}", timeout=30000)


def wait_pose(page, n=5):
    page.wait_for_function(f"window.viewer && window.viewer.counters.poseDraws >= {n}", timeout=30000)


def new_page(browser, url, scheme="dark"):
    ctx = browser.new_context(viewport={"width": 1100, "height": 1100}, color_scheme=scheme)
    ctx.add_init_script(base.INSTRUMENT)
    ctx.add_init_script(CALLS)
    page = ctx.new_page()
    problems = []
    page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
    page.on("console", lambda m: m.type == "error" and problems.append(f"console: {m.text}"))
    page.on("requestfailed", lambda r: problems.append(f"failed: {r.url}"))
    page.goto(url)
    return ctx, page, problems


def imu_checks(browser, url):
    ctx, page, problems = new_page(browser, url)
    wait_imu(page)
    wait_pose(page)
    wait_samples(page)
    d = page.evaluate("window.viewer.debug.imu")
    check("the IMU panel is made from the channel's schema (outpost.Imu): two canvases, a turn rate plot and an acceleration plot",
          page.locator('.vw-panel[data-topic="/phone/imu"] canvas').count() == 2 and page.locator(TURN).count() == 1 and page.locator(ACCEL).count() == 1, d)
    ch = page.evaluate("[...document.querySelectorAll('.vw-panel[data-topic=\"/phone/imu\"] canvas')].map(c => c.height)")
    check(f"each IMU plot is at least {MIN_PLOT_H} canvas pixels high (the 150 it was, shrunk to a panel's width, was unreadable)", all(h >= MIN_PLOT_H for h in ch), ch)
    check("the channels are not listed under 'Channels not drawn'", page.locator(".vw-notes li").count() == 0, page.inner_text(".vw-notes"))
    check("the values are the stub's: turn rate, acceleration and field, read from the protobuf", d["turn"] == [0.5, -0.25, 1.0] and d["accel"] == [0.1, 0.2, 9.81] and d["mag"] == [20.0, -5.0, 40.0], d)
    check("the readout names each value with its unit", "turn rate x 0.500, y -0.250, z 1.000 rad/s" in row(page, "turn") and "acceleration x 0.100, y 0.200, z 9.810 m/s²" in row(page, "accel")
          and "magnetic field x 20.0, y -5.0, z 40.0 µT" in row(page, "mag"), [row(page, n) for n in ("turn", "accel", "mag")])
    o = d["orientation"]
    deg = math.degrees
    check("the orientation is given as roll, pitch and yaw in degrees (the stub's 0.1, 0.2, 0.3 rad)", o is not None and all(abs(o[k] - deg(v)) < 0.01 for k, v in zip(("roll", "pitch", "yaw"), (0.1, 0.2, 0.3))), o)
    check("the orientation row says it in degrees", "roll 5.7, pitch 11.5, yaw 17.2 deg" in row(page, "orientation"), row(page, "orientation"))
    check("the frame is the message's", d["frame"] == "phone_imu" and "frame phone_imu" in row(page, "frame"), d["frame"])

    # a known turn rate appears where it belongs: the plot's scale is 1 rad/s (1.0 rounded up), zero in the middle, +1 near the top. x is 0.5, y -0.25, z 1.0.
    check("the plot's scale is the next of 1, 2, 5 times a power of ten above the largest value (1 rad/s; 10 m/s²)", d["scales"] == [1, 10], d["scales"])
    z, x, y = band(page, TURN, "--ramp-cat-3", 1.0, 1), band(page, TURN, "--ramp-cat-1", 0.5, 1), band(page, TURN, "--ramp-cat-2", -0.25, 1)
    check("turn rate: z (1.0 rad/s) is drawn at the top line, x (0.5) halfway up and y (-0.25) a quarter below zero, each in its own axis colour", z > 100 and x > 100 and y > 100, (x, y, z))
    check("turn rate: the series are not where they are not (x is not at 1.0, z not at 0.5)", band(page, TURN, "--ramp-cat-1", 1.0, 1) == 0 and band(page, TURN, "--ramp-cat-3", 0.5, 1) == 0,
          (band(page, TURN, "--ramp-cat-1", 1.0, 1), band(page, TURN, "--ramp-cat-3", 0.5, 1)))
    az = band(page, ACCEL, "--ramp-cat-3", 9.81, 10)
    check("acceleration: z (9.81 m/s², gravity) is drawn just under the +10 line of its own scale", az > 100, az)
    labels = page.evaluate("window.__texts")
    check("the scale is labelled with its unit", {"+1 rad/s", "-1 rad/s", "+10 m/s²", "-10 m/s²"} <= set(labels), sorted(set(labels))[:12])

    # rolling: the window is the last 5 s of the device's clock, so the samples are bounded and the plot keeps being drawn
    a = page.evaluate("({ ...window.__plotCalls, imu: window.viewer.counters.imuDraws, pose: window.viewer.counters.poseDraws, nodes: document.querySelectorAll('.vw-panel[data-topic=\"/phone/imu\"] *, .vw-panel[data-topic=\"/phone/pose\"] *').length })")
    time.sleep(1.5)
    b = page.evaluate("({ ...window.__plotCalls, imu: window.viewer.counters.imuDraws, pose: window.viewer.counters.poseDraws, nodes: document.querySelectorAll('.vw-panel[data-topic=\"/phone/imu\"] *, .vw-panel[data-topic=\"/phone/pose\"] *').length, samples: window.viewer.debug.imu.samples })")
    di, dp = b["imu"] - a["imu"], b["pose"] - a["pose"]
    check("draw rules: samples keep arriving and are drawn (latest wins: the page may drop some)", di >= 3 and dp >= 1, (a, b))
    check("draw rules: the window holds at most 5 s of samples (50 a second)", 0 < b["samples"] <= 5 * 50 + 2, b["samples"])
    check("draw rules: eight strokes for each IMU draw (two plots: the grid and three series) and four for each pose draw (grid, trail, origin, heading); one fill, the position, for each pose draw",
          (b["stroke"] - a["stroke"], b["fill"] - a["fill"]) == (8 * di + 4 * dp, dp), (a, b))
    check("draw rules: no fillRect or strokeRect, and the panels have the same DOM nodes after the samples as before: none for a sample", b["fillRect"] == a["fillRect"] and b["strokeRect"] == a["strokeRect"] and b["nodes"] == a["nodes"], (a, b))

    # both themes: a theme switch draws both panels again with the other theme's tokens
    before = page.evaluate("[window.viewer.counters.imuDraws, window.viewer.counters.poseDraws]")
    page.evaluate("document.documentElement.dataset.theme = 'light'")
    page.wait_for_function("(n) => window.viewer.counters.imuDraws > n[0] && window.viewer.counters.poseDraws > n[1]", arg=before)
    check("light: the turn rate is drawn again in the other theme's axis colours", band(page, TURN, "--ramp-cat-3", 1.0, 1) > 100 and band(page, TURN, "--ramp-cat-1", 0.5, 1) > 100,
          (band(page, TURN, "--ramp-cat-3", 1.0, 1), band(page, TURN, "--ramp-cat-1", 0.5, 1)))
    shot = page.evaluate(POSE_INK, [POSE, "--data-plan", None])
    dd = shot["d"]
    check("light: the pose's position is drawn again in the other theme's colour", shot["here"] > 5, dd["at"])
    check("no console error, page error or failed request", not problems, problems)
    ctx.close()


def pose_checks(browser, url):
    ctx, page, problems = new_page(browser, url)
    wait_pose(page)
    d = page.evaluate("window.viewer.debug.pose")
    check("the pose panel is made from the channel's schema (foxglove.PoseInFrame): one square canvas", page.locator(POSE).count() == 1
          and page.evaluate("(() => { const c = document.querySelector('canvas.vw-pose'); return c.width === c.height; })()"), d)
    check("the frame is the message's, in the device's own world", d["frame"] == "phone_world" and "frame phone_world" in page.inner_text('.vw-panel[data-topic="/phone/pose"] [data-k=frame]'), d["frame"])
    tracking = page.inner_text('.vw-panel[data-topic="/phone/pose"] [data-k=tracking]')
    check("the tracking metadata is shown: the states that exist and that only normal poses are published", "normal, limited, not_available" in tracking and "only normal poses are published" in tracking, tracking)
    check("with a pose arriving, the status says tracking is normal and not 'no pose'", page.inner_text('.vw-panel[data-topic="/phone/pose"] output').startswith("pose: tracking normal"), page.inner_text('.vw-panel[data-topic="/phone/pose"] output'))
    # the stub's pose is (sin a, 0, cos a - 1) with the camera looking along the direction of travel (cos a, -sin a) in x and z: the heading is from -z, clockwise from above
    x, z = d["position"][0], d["position"][2]
    want = math.degrees(math.atan2(z + 1, x))
    diff = (d["heading"] - want + 180) % 360 - 180
    check("the heading is the direction of travel (the camera's -z axis on the floor plan)", abs(diff) < 0.5, (d["heading"], want))
    check("the position is on the stub's circle (x, z), height 0", abs(x * x + (z + 1) ** 2 - 1) < 1e-6 and d["position"][1] == 0, d["position"])
    check("the readout says the position in metres and the heading in degrees", "position x" in page.inner_text('.vw-panel[data-topic="/phone/pose"] [data-k=position]') and "deg" in page.inner_text('.vw-panel[data-topic="/phone/pose"] [data-k=position]'),
          page.inner_text('.vw-panel[data-topic="/phone/pose"] [data-k=position]'))
    shot = page.evaluate(POSE_INK, [POSE, "--data-plan", "--accent"])
    here, start_ink, d = shot["here"], shot["start"], shot["d"]   # the position and the trail's start of the draw the pixels are of
    check("the current position is drawn where the page says (a dot) and the trail's first position carries the trail's ink", here > 20 and start_ink > 0, (here, start_ink, d["at"], d["from"]))
    time.sleep(1.5)
    e = page.evaluate("window.viewer.debug.pose")
    moved = math.hypot(e["position"][0] - d["position"][0], e["position"][2] - d["position"][2])
    check("the trail moves: more positions, and the position has moved on the circle", e["points"] > d["points"] and moved > 0.05, (d["points"], e["points"], moved))
    ink = page.evaluate(INK, [POSE, "--accent", 0, 0, 640, 640])
    check("the trail is ink on the canvas (a path, not a dot)", ink > 50, ink)
    check("no console error", not problems, problems)
    ctx.close()


def late_mount_checks(browser):
    """The viewer is mounted after the page's load (its module graph and config.json are fetched first), and under load that is later than a wait's first poll: a wait reads a
    page whose `window.viewer` is not there yet, and Playwright does not retry a wait that throws. Every wait that can come first on a page says `window.viewer &&` first."""
    ctx = browser.new_context()
    page = ctx.new_page()
    page.set_content("<script>setTimeout(() => { window.viewer = { debug: { imu: { samples: 500 } } }; }, 600)</script>")
    try:
        wait_samples(page)
        ok = True
    except Exception as e:  # noqa: BLE001
        ok = str(e).splitlines()[0]
    check("a wait on the IMU's samples that starts before the viewer is mounted waits, and does not throw", ok is True, ok)
    ctx.close()


def not_given_checks(browser, url, stub):
    """A device with no orientation and no magnetic field (the iPhone's IMU with neither): drawn all the same, the two rows saying so; and a pose channel that stops says so."""
    ctx, page, problems = new_page(browser, url)
    wait_samples(page)
    d = page.evaluate("window.viewer.debug.imu")
    check("no orientation: orientation_covariance[0] = -1 reads as 'not given', not as zeros", d["orientation"] is None and row(page, "orientation") == "orientation: not given", (d["orientation"], row(page, "orientation")))
    check("no magnetic field: 'not given'", d["mag"] is None and row(page, "mag") == "magnetic field: not given", row(page, "mag"))
    check("the rest is drawn all the same", d["turn"] == [0.5, -0.25, 1.0] and band(page, TURN, "--ramp-cat-3", 1.0, 1) > 100, d)
    page.wait_for_selector('.vw-panel[data-topic="/phone/pose"] output[data-stale=false]', timeout=15000)
    check("a pose arrives at first: no 'no pose'", NO_POSE not in page.inner_text('.vw-panel[data-topic="/phone/pose"] output'), page.inner_text('.vw-panel[data-topic="/phone/pose"] output'))
    # the stub stops publishing poses (SIGUSR1): the panel says so within the stale limit (2 s) and the poll (0.5 s)
    stub.send_signal(signal.SIGUSR1)
    page.wait_for_function("(t) => document.querySelector('.vw-panel[data-topic=\"/phone/pose\"] output').textContent === t", arg=NO_POSE, timeout=15000)
    check("when no pose has arrived for a while the panel says 'no pose: tracking not normal or no data'", page.get_attribute('.vw-panel[data-topic="/phone/pose"] output', "data-stale") == "true", page.inner_text('.vw-panel[data-topic="/phone/pose"] output'))
    check("the last trail stays on the canvas (it is the last one, said to be stale)", page.evaluate(INK, [POSE, "--accent", 0, 0, 640, 640]) > 20, "")
    check("no console error", not problems, problems)
    ctx.close()


def nopose_checks(browser, url):
    """A channel that never publishes (a phone whose tracking is never normal): the panel is made from the advertisement and says why there is nothing."""
    ctx, page, problems = new_page(browser, url)
    wait_imu(page, 2)
    page.wait_for_selector('.vw-panel[data-topic="/phone/pose"]', timeout=15000)
    time.sleep(0.5)
    text = page.inner_text('.vw-panel[data-topic="/phone/pose"] output')
    check("a pose channel that has never published has a panel, and it says 'no pose: tracking not normal or no data'", text == NO_POSE, text)
    check("it still names the states and which are published", "only normal poses are published" in page.inner_text('.vw-panel[data-topic="/phone/pose"] [data-k=tracking]'), page.inner_text('.vw-panel[data-topic="/phone/pose"] [data-k=tracking]'))
    check("nothing is drawn as a position: the counters say no pose came", page.evaluate("window.viewer.counters.poses") == 0 and page.evaluate("window.viewer.counters.poseDraws") == 0, page.evaluate("window.viewer.counters"))
    check("no console error", not problems, problems)
    ctx.close()


PHONE = '.vw-panel[data-topic="/phone/phone_status"]'


def phone_text(page, k):
    return page.inner_text(f"{PHONE} [data-k={k}]")


def phone_checks(browser, url):
    """The phone's status card (ADR-0042's amendment of 2026-12-20, the fourth channel): drawn from outpost.PhoneStatus, no plot, every value with its unit."""
    ctx, page, problems = new_page(browser, url)
    page.wait_for_function("window.viewer && window.viewer.counters.phoneStatuses >= 2", timeout=30000)
    d = page.evaluate("window.viewer.debug.phone")
    check("the Phone card is made from the channel's schema (outpost.PhoneStatus): no canvas, no plot", page.locator(PHONE).count() == 1 and page.locator(f"{PHONE} canvas").count() == 0, d)
    check("the card reads out the thermal state, the battery as a percentage, charging and the app's CPU", phone_text(page, "thermal") == "thermal state: fair" and phone_text(page, "battery") == "battery: 50 %"
          and phone_text(page, "charging") == "charging: yes" and phone_text(page, "cpu") == "app CPU: 120.5 % of one core", [phone_text(page, k) for k in ("thermal", "battery", "charging", "cpu")])
    check("each stream the phone sends has its measured rate and its drops", phone_text(page, "stream-imu") == "imu: 50.0 Hz, 0 dropped" and phone_text(page, "stream-pose") == "pose: 9.5 Hz, 3 dropped",
          [phone_text(page, "stream-imu"), phone_text(page, "stream-pose")])
    check("the pose's tracking state is read out, with no reason when there is none", phone_text(page, "tracking") == "tracking: normal", phone_text(page, "tracking"))
    check("the debug state carries the values the card shows", d["thermal"] == "fair" and d["battery"] == 0.5 and d["charging"] is True and d["cpu"] == 120.5 and d["streams"] == ["imu", "pose"], d)
    check("the frame is the message's", d["frame"] == "phone_phone", d["frame"])
    before = page.evaluate("document.querySelectorAll('.vw-panel[data-topic=\"/phone/phone_status\"] *').length")
    time.sleep(1.5)
    after = page.evaluate("document.querySelectorAll('.vw-panel[data-topic=\"/phone/phone_status\"] *').length")
    check("draw rules: more statuses come and the card has the same DOM nodes after them", after == before and page.evaluate("window.viewer.counters.phoneStatuses") >= 3, (before, after))
    check("no console error, page error or failed request", not problems, problems)
    ctx.close()


def phone_bare_checks(browser, url):
    """A phone that gives no battery and no charging state, whose thermal state is serious and whose pose is limited: 'not given', never a zero."""
    ctx, page, problems = new_page(browser, url)
    page.wait_for_function("window.viewer && window.viewer.counters.phoneStatuses >= 1", timeout=30000)
    d = page.evaluate("window.viewer.debug.phone")
    check("an absent battery and charging state read 'not given', not 0 % or 'no'", phone_text(page, "battery") == "battery: not given" and phone_text(page, "charging") == "charging: not given"
          and d["battery"] is None and d["charging"] is None, (phone_text(page, "battery"), phone_text(page, "charging"), d))
    check("a thermal state of serious is marked as one that throttles", phone_text(page, "thermal") == "thermal state: serious" and page.get_attribute(f"{PHONE} [data-k=thermal]", "data-level") == "warn",
          (phone_text(page, "thermal"), page.get_attribute(f"{PHONE} [data-k=thermal]", "data-level")))
    check("a limited pose shows its state and reason (the pose channel withholds it, the status keeps it)", phone_text(page, "tracking") == "tracking: limited (excessive_motion)", phone_text(page, "tracking"))
    check("no console error", not problems, problems)
    ctx.close()


def order_checks(browser, url):
    """The layout is the same whichever channel came first: the stub's pose is advertised first, the IMU's first sample comes next, the images and the scan a second later."""
    ctx, page, problems = new_page(browser, url)
    wait_imu(page, 1)
    page.wait_for_selector('.vw-panel[data-topic="/lidar/depth"] canvas', timeout=30000)
    page.wait_for_selector('.vw-panel[data-topic="/lidar/color"] canvas', timeout=30000)
    page.wait_for_selector('.vw-panel[data-topic="/lidar/scan"] canvas', timeout=30000)
    order = page.evaluate("[...document.querySelectorAll('.vw-panels > .vw-panel')].map((s) => s.dataset.topic)")
    page.wait_for_selector('.vw-panel[data-topic="/phone/phone_status"]', timeout=30000)
    order = page.evaluate("[...document.querySelectorAll('.vw-panels > .vw-panel')].map((s) => s.dataset.topic)")
    check("the panels are depth, colour, scan, imu, pose, phone, though the pose and the IMU came first", order == ["/lidar/depth", "/lidar/color", "/lidar/scan", "/phone/imu", "/phone/pose", "/phone/phone_status"], order)
    check("no console error", not problems, problems)
    ctx.close()


def main():
    from playwright.sync_api import sync_playwright

    procs = []
    try:
        views, stubs = {}, {}
        for label, flags in (("plain", []), ("notgiven", ["noorient", "nomag", "posestops"]), ("nopose", ["nopose"]), ("others", ["others", "phone"]), ("phone", ["phone"]), ("phonebare", ["phonebare"])):
            stub, seen = start([str(VENV_BIN / "python"), STUB, *flags], ["browser face: "])
            procs.append(stub)
            stubs[label] = stub
            view, v = start([str(VENV_BIN / "outpost-sensor"), "view", "--port", "0", "--ws", seen["browser face: "]], ["viewer: "])
            procs.append(view)
            views[label] = v["viewer: "]
        with sync_playwright() as p:
            browser = launch(p)
            try:
                late_mount_checks(browser)
                pose_checks(browser, views["plain"])
                imu_checks(browser, views["plain"])
                not_given_checks(browser, views["notgiven"], stubs["notgiven"])
                nopose_checks(browser, views["nopose"])
                order_checks(browser, views["others"])
                phone_checks(browser, views["phone"])
                phone_bare_checks(browser, views["phonebare"])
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
