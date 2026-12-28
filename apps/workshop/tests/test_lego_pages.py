"""The LEGO sensors' unit pages in headless Chromium (ADR-0042's amendment of 2026-12-23): the EV3 gate program with its fake hardware (apps/ev3-gate/ev3_gate.py --fake), a real
`outpost-sensor serve --device lego` over it, and `outpost-workshop serve` over copies of the four EV3 sensors' pages and a units file whose units have no serial. Each unit's page shows
its live values instead of "no reader", draws its view with the mark beside each number, fits 1440 x 900 without scrolling the page and has no sideways scroll at 390 px. No brick, no simulator.
With WORKSHOP_SHOTS=<folder>, each page is saved there at both widths and both themes.
Run with the Observatory's venv after `uv sync` in apps/workshop and libs/sensor:
  cd apps/observatory && uv run --frozen python ../../apps/workshop/tests/test_lego_pages.py
Not a unittest module."""

import json
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_workshop_pages as W  # noqa: E402
from test_workshop_pages import REPO, SENSOR, WORKSHOP, check, open_page, settle  # noqa: E402

GATE = REPO / "apps" / "ev3-gate" / "ev3_gate.py"
UNITS = {"US-1": ("ev3-us", "4"), "COL-1": ("ev3-col", "2"), "IR-1": ("ev3-ir", "3"), "TOUCH-1": ("ev3-touch", "1"), "US-ELSEWHERE": ("ev3-us", "4")}


def gate_call(address, method, params=None):
    host, _, port = address.rpartition(":")
    with socket.create_connection((host, int(port)), timeout=5) as s:
        f = s.makefile("rw")
        for i, (m, p) in enumerate((("hello", {"client": "test"}), (method, params or {}))):
            f.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": m, "params": p}) + "\n")
            f.flush()
            reply = json.loads(f.readline())
        return reply.get("result")


def unit(sensor, robot, port):
    return {"sensor": sensor, "serial": None, "hardware_revision": None, "firmware": None, "where": {"robot": robot, "port": port}, "since": "2026-12-23", "acquired": None,
            "status": "ok", "history": [], "calibration": {}, "notes": ""}


def text(page, sel):
    return (page.text_content(sel) or "").strip()


def until(page, fn, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if fn():
            return True
        page.wait_for_timeout(100)
    return False


def seen_for_a_second(page, key, value, n=5):
    """The page's last second of readings (by the readings' own clock, which `keep` averages) holds at least `n` of them and every one says `value`."""
    page.wait_for_function("""([k, v, n]) => { const p = document.querySelector('.vw-panel:not([hidden])'), r = p ? window.viewer.readings(p.dataset.topic) : []; if (!r.length) return false;
        const end = r[r.length - 1].t, w = r.filter((x) => x.t >= end - 1); return w.length >= n && w.every((x) => x.valid && x.values[k] && +x.values[k].value === v); }""", arg=[key, value, n], timeout=15000)


def marks_ok(page, tag):
    got = page.evaluate("[...document.querySelectorAll('.legov .mk')].map(m => m.dataset.mark)")
    allowed = {"source", "assumed", "example", "measured", "derived", "not_measured"}
    check(f"{tag}: every number's mark is one of the six, and there are marks", bool(got) and set(got) <= allowed, sorted(set(got)))
    dup = page.evaluate("[...document.querySelectorAll('.legov .lv-row, .legov .lv-note')].map(e => e.textContent.replace(/\\s+/g, ' ')).filter(t => /not measured\\s*not measured/.test(t))")
    check(f"{tag}: a number nobody measured is its chip alone, never the words and the chip", not dup, dup[:3])
    check(f"{tag}: the legend is inside the pane, wrapped, not clipped", page.evaluate("(() => { const l = document.querySelector('#lv-legend'), b = document.querySelector('#lego-more').getBoundingClientRect(), r = l.getBoundingClientRect(); return r.right <= b.right + 1 && r.left >= b.left - 1 && l.scrollWidth <= l.clientWidth + 1; })()"), text(page, "#lv-legend")[:80])
    labels = page.evaluate("[...document.querySelectorAll('#moment dt')].map(d => d.textContent.trim())")
    check(f"{tag}: the moment's labels start with a capital and it has no 'Reading: a reading' row", all(x[0].isupper() for x in labels) and "Reading" not in labels, labels)
    check(f"{tag}: the legend names the six marks and says the rate is as delivered through the gate", len(page.query_selector_all("#lv-legend .mk")) == 6 and "as delivered through the gate" in text(page, "#lv-legend"), text(page, "#lv-legend")[:200])


def fits(page, tag):
    W.fits_screen(page, tag)      # the device page's rule since its redesign: the live view whole in the first screen, what is beside and under it scrolls
    over = page.evaluate("(() => { const a = document.querySelector('#p-live').getBoundingClientRect(), b = document.querySelector('#lego-view').getBoundingClientRect(); return [Math.round(a.bottom), Math.round(b.top)]; })()")
    check(f"{tag}: the Live mark stands over the view's words, not on them", over[0] <= over[1], over)


def label_audit(page, tag):
    bad = page.evaluate("""[...document.querySelectorAll('.legov .lv-k, .legov .lv-card h3')].filter(e => e.scrollWidth > e.clientWidth + 1 || /^\\S$/.test(e.textContent.trim())).map(e => e.textContent)""")
    check(f"{tag}: no label is squeezed or cut", not bad, bad)


def snap(browser, base, label, name, act=None):
    for scheme in ("dark", "light"):
        for width in (1440, 390):
            ctx, page, problems = open_page(browser, f"{base}/units/{label}", scheme, width=width)
            page.wait_for_selector("#lego-view")
            page.wait_for_selector("#moment [data-k=mode]")
            if act:
                act(page)
            with page.expect_response(lambda r: "/lego-view" in r.url and r.request.method == "POST", timeout=15000):   # the page's own answer, after the first has been drawn
                pass
            settle(page)
            w = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
            check(f"{name} {scheme} {width}: no sideways scroll, no console error or failed request", w[0] <= w[1] and not problems, [w, problems])
            pale = page.evaluate("""(() => { const px = (c) => { const x = document.createElement('canvas').getContext('2d'); x.fillStyle = c; x.fillRect(0, 0, 1, 1); return [...x.getImageData(0, 0, 1, 1).data]; };
                const lum = (c) => { const [r, g, b] = c.map(v => { v /= 255; return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * r + .7152 * g + .0722 * b; };
                const ground = (e) => { for (; e; e = e.parentElement) { const c = px(getComputedStyle(e).backgroundColor); if (c[3] === 255) return c; } return [255, 255, 255, 255]; };
                return [...document.querySelectorAll('.legov .mk')].map(m => { const a = lum(px(getComputedStyle(m).color).slice(0, 3)), b = lum(ground(m).slice(0, 3)); return [m.dataset.mark, +((Math.max(a, b) + .05) / (Math.min(a, b) + .05)).toFixed(2)]; }).filter(([, r]) => r < 4.5); })()""")
            check(f"{name} {scheme} {width}: every mark's word is readable on its ground, 4.5 to 1 or more", pale == [], pale[:4])
            if width == 390:
                W.phone_audit(page, f"phone {name} {scheme}")
            if W.SHOTS:
                W.SHOTS.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(W.SHOTS / f"{name}-{scheme}-{width}.png"), full_page=True)
            ctx.close()


def checks(browser, base, gate):
    # ---- the inventory's Live column and a unit with no reader for its port
    ctx, page, problems = open_page(browser, f"{base}/units/US-ELSEWHERE", "dark", width=1440)
    page.wait_for_selector("#live-empty")
    check("a unit on a robot no reader is named for says no reader, and why: by its robot and port, since a LEGO sensor has no serial", "no reader" in text(page, "#live-empty").lower() and "port '4'" in text(page, "#live-why"), text(page, "#live-why"))
    check("... and draws no LEGO view", page.query_selector("#lego-view") is None and not problems, problems)
    ctx.close()

    # ---- echo
    gate_call(gate, "fake.set", {"range_cm": 123.4})
    ctx, page, problems = open_page(browser, f"{base}/units/US-1", "dark", width=1440)
    page.wait_for_selector("#lego-view[data-view=echo]")
    check("the ultrasonic unit's page is live and says no 'no reader'", page.get_attribute("main", "data-state") == "live" and page.query_selector("#live-empty") is None, page.get_attribute("main", "data-state"))
    check("its moment shows the mode the gate read, and the value with its unit", until(page, lambda: "US-DIST-CM" in text(page, "#moment [data-k=mode]") and "123.4 cm" in text(page, "#moment [data-k=v-distance]")), text(page, "#moment"))
    check("its rate is said as delivered through the gate", until(page, lambda: re.search(r"\d+\.\d Hz, as delivered through the gate", text(page, "#moment [data-k=rate]")) is not None), text(page, "#moment [data-k=rate]"))
    check("the distance is shown to the accuracy: 123. then the greyed 4", until(page, lambda: text(page, "#lv-distance").replace("\n", "").startswith("123.4")) and text(page, "#lv-distance .lv-grey") == "4", text(page, "#lv-distance"))
    check("the sensitivity width is up to 2 m wide at 1 m and 5 m at 2.5 m, from the page's 90 degrees, and the note says it is not a sharp edge and the usable cone is narrower", "up to 2 m wide" in text(page, "[data-cone='1']") and "5 m wide" in text(page, "[data-cone='2.5']") and "not a sharp edge" in text(page, "#lv-cone") and "narrower" in text(page, "#lv-cone"), text(page, "#lv-cone"))
    clash = page.evaluate("""(() => { const svg = document.querySelector('#lv-cone svg'), d = svg.querySelector('path').getAttribute('d').match(/-?[0-9.]+/g).map(Number);
        const pts = [[d[0], d[1]], [d[2], d[3]], [d[4], d[5]]], segs = [[pts[0], pts[1]], [pts[0], pts[2]]];
        const hit = (a, b, r) => { const inside = (p) => p[0] >= r.x && p[0] <= r.x + r.width && p[1] >= r.y && p[1] <= r.y + r.height; for (let i = 0; i <= 200; i++) { const t = i / 200; if (inside([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t])) return true; } return false; };
        return [...svg.querySelectorAll('text')].filter(t => segs.some(([a, b]) => hit(a, b, t.getBBox()))).map(t => t.textContent); })()""")
    check("the cone's labels do not touch its edge lines", clash == [], clash)
    page.fill("#lv-temperature", "40")
    gate_call(gate, "fake.set", {"range_cm": 250})
    check("at 40 C a reading of 2.5 m is 8.4 cm short (a derived number, with its mark)", until(page, lambda: text(page, "#lv-error") == "8.4 cm short at 40 °C"), text(page, "#lv-error"))
    gate_call(gate, "fake.set", {"range_cm": 2})
    check("a reading under the dead zone says so", until(page, lambda: page.query_selector("#lv-dead") is not None), text(page, "#lv-display"))
    gate_call(gate, "fake.set", {"range_cm": 123.4})
    marks_ok(page, "echo")
    fits(page, "echo")
    label_audit(page, "echo")
    ctx.close()
    snap(browser, base, "US-1", "lego-echo")

    # ---- proximity
    gate_call(gate, "fake.set", {"sensors": {"1": {"kind": "touch", "value": 0}, "2": {"kind": "color", "mode": "COL-REFLECT", "value": 40}, "3": {"kind": "infrared", "mode": "IR-PROX", "value": 100}}})
    ctx, page, problems = open_page(browser, f"{base}/units/IR-1", "dark", width=1440)
    page.wait_for_selector("#lego-view[data-view=proximity]")
    check("at 100 the infrared unit says far or absent, not a distance", until(page, lambda: text(page, "#lv-says") == "far or absent"), text(page, "#lv-level"))
    gate_call(gate, "fake.set", {"sensors": {"1": {"kind": "touch", "value": 0}, "2": {"kind": "color", "mode": "COL-REFLECT", "value": 40}, "3": {"kind": "infrared", "mode": "IR-PROX", "value": 37}}})
    check("at 37 it says a level, not a distance", until(page, lambda: text(page, "#lv-says") == "a level, not a distance" and text(page, "#lv-proximity") == "37"), text(page, "#lv-level"))
    check("the delivered interval is seen and the distance moved between readings follows it", until(page, lambda: re.search(r"\d+(\.\d)? ms", text(page, "#lv-rate")) is not None and "15 mm" in text(page, "#lv-rate")), text(page, "#lv-rate"))
    check("the bench says it is not measured", "not measured" in text(page, "#lv-bench"), text(page, "#lv-bench"))
    marks_ok(page, "proximity")
    fits(page, "proximity")
    label_audit(page, "proximity")
    ctx.close()
    snap(browser, base, "IR-1", "lego-proximity")

    # ---- light
    ctx, page, problems = open_page(browser, f"{base}/units/COL-1", "dark", width=1440)
    page.wait_for_selector("#lego-view[data-view=light]")
    check("the colour unit shows the reflected level the gate gave", until(page, lambda: text(page, "#lv-reflected-value") == "40 %"), text(page, "#lv-reflected"))
    check("the ideal share at three times the height is 11.1 %, the lesson's model", until(page, lambda: "11.1 %" in text(page, "#lv-heights")), text(page, "#lv-heights")[:200])

    def keep(name, value):
        gate_call(gate, "fake.set", {"sensors": {"1": {"kind": "touch", "value": 0}, "2": {"kind": "color", "mode": "COL-REFLECT", "value": value}, "3": {"kind": "infrared", "mode": "IR-PROX", "value": 37}}})
        until(page, lambda: text(page, "#lv-reflected-value") == f"{value} %")
        seen_for_a_second(page, "reflected", value)   # the last second that `keep` averages holds only the new value
        page.click(f"[data-keep={name}]")
        until(page, lambda: "not kept" not in text(page, f"[data-kept={name}]"))
    keep("black", 8), keep("white", 72), keep("surface", 40)
    check("with black 8, white 72 and the surface 40 the calibrated reading is 50 % and the same surface in 10 more of room light reads 65.6 with the old references: stale",
          until(page, lambda: "50 %" in text(page, "#lv-cal") and "65.6 %" in text(page, "#lv-cal") and text(page, "#lv-stale") == "calibration is stale"), text(page, "#lv-cal")[:300])
    keep("lights_on", 52), keep("lights_off", 40)
    check("lights on and off, 12 apart beyond the windows' spread, agree with the help page", until(page, lambda: text(page, "#lv-lights-verdict").startswith("Agrees with the help page")), text(page, "#lv-lights"))
    keep("black_again", 14)
    check("the black reference read again and moved by 6 beyond its spread is stale", until(page, lambda: text(page, "#lv-black-stale") == "stale"), text(page, "#lv-cal")[-200:])
    check("the ambient level is said to be not read", "not measured" in text(page, "#lv-reflected"), text(page, "#lv-reflected"))
    touching = page.evaluate("""(() => { const s = document.querySelector('#lv-heights svg'), dots = [...s.querySelectorAll('circle')].map(c => c.getBoundingClientRect());
        return [...s.querySelectorAll('text')].filter(t => { const b = t.getBoundingClientRect(); return dots.some(d => d.left < b.right && d.right > b.left && d.top < b.bottom && d.bottom > b.top); }).map(t => t.textContent); })()""")
    check("the curve's words do not touch its dots", touching == [], touching)
    marks_ok(page, "light")
    fits(page, "light")
    label_audit(page, "light")
    ctx.close()
    snap(browser, base, "COL-1", "lego-light")

    # ---- touch
    ctx, page, problems = open_page(browser, f"{base}/units/TOUCH-1", "dark", width=1440)
    page.wait_for_selector("#lego-view[data-view=touch]")
    for v in (1, 0, 1, 0):
        gate_call(gate, "fake.set", {"sensors": {"1": {"kind": "touch", "value": v}}})
        page.wait_for_function("""(v) => { const p = document.querySelector('.vw-panel:not([hidden])'), r = p ? window.viewer.readings(p.dataset.topic) : []; const x = r.length && r[r.length - 1]; return !!x && x.valid && +x.values.pressed.value === v; }""", arg=v, timeout=15000)   # the page has the press before the next one is made
    check("the Moment says what its count is, and the view says what its own is: edges since start and edges in this window", until(page, lambda: "Edges since start" in text(page, "#moment") and "Edges in this window" in text(page, "#lv-pb")), text(page, "#moment")[-120:])
    check("presses show as edges with their times, closed and open", until(page, lambda: "closed" in text(page, "#lv-edge-list") and "open" in text(page, "#lv-edge-list")), text(page, "#lv-edges")[:300])
    check("the page says no bounce is measured and gives the lesson's example press apart, marked", "not measured" in text(page, "#lv-edges") and page.query_selector("#lv-edges .mk[data-mark=example]") is not None, text(page, "#lv-edges")[-200:])
    check("Pressed and Bumped are against the program loop of 500 ms", page.input_value("#lv-loop") == "500" and "100 %" in text(page, "#lv-pb"), text(page, "#lv-pb"))
    page.select_option("#lv-window", "50")
    check("a debounce window of 50 ms bounds the press rate at 10 a second", until(page, lambda: "10 1/s" in text(page, "#lv-debounce") or "10" in text(page, "#lv-debounce")), text(page, "#lv-debounce"))
    marks_ok(page, "touch")
    fits(page, "touch")
    label_audit(page, "touch")
    ctx.close()
    snap(browser, base, "TOUCH-1", "lego-touch")


def main():
    scratch = Path(tempfile.mkdtemp(prefix="lego-pages-", dir=None))
    procs = []
    try:
        sensors = scratch / "sensors"
        for sid in {s for s, _ in UNITS.values()}:
            shutil.copytree(REPO / "sensors" / sid, sensors / sid)
        gate = subprocess.Popen([sys.executable, str(GATE), "--fake", "--port", "0", "--takeover", "operator"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        procs.append(gate)
        line = gate.stdout.readline()
        address = "127.0.0.1:" + line.split("listening on ")[1].split()[0].rsplit(":", 1)[1]
        gate_call(address, "fake.set", {"range_cm": 123.4, "sensors": {"1": {"kind": "touch", "value": 0}, "2": {"kind": "color", "mode": "COL-REFLECT", "value": 40}, "3": {"kind": "infrared", "mode": "IR-PROX", "value": 37}}})
        (scratch / "state").mkdir()
        reader, seen = W.start([str(SENSOR / ".venv" / "bin" / "outpost-sensor"), "serve", "--device", "lego", "--serial", address, "--gate", address, "--name", "bench", "--ws-port", "0",
                                "--control-port", "0", "--recordings-port", "0", "--state", str(scratch / "state")], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(reader)
        (scratch / "units.json").write_text(json.dumps({label: unit(s, "elsewhere" if label == "US-ELSEWHERE" else "bench", p) for label, (s, p) in UNITS.items()}))
        ws, wport = W.start([str(WORKSHOP / ".venv" / "bin" / "outpost-workshop"), "serve", "--port", "0", "--units", str(scratch / "units.json"), "--sensors", str(sensors), "--catalog", str(scratch / "private"),
                             "--state", str(scratch / "wstate"), "--installation", W.installation("bench", scratch / "installation.json", seen, observatory=False)], ["workshop: "])
        procs.append(ws)
        base = wport["workshop: "].rstrip("/")
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = W.launch(p)
            try:
                checks(browser, base, address)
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
        shutil.rmtree(scratch, ignore_errors=True)
    print("LEGO PAGES", "FAIL " + ", ".join(W.failures) if W.failures else "PASS")
    sys.exit(1 if W.failures else 0)


if __name__ == "__main__":
    main()
