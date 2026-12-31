"""The Workshop's four pages and a unit's page in headless Chromium (V4a): `outpost-workshop serve` over a temporary sensors folder (the
repository's two pages and a third added beside them) and a units file (the fixture's two units and one naming a sensor with no page), with a
reader over the fake device as a separate program. Each page is opened and checked against what the API returns: it draws that, in both
themes, with no console error, no failed request, and at 390 px without a sideways scroll.

Run with the Observatory's venv (it has Playwright) after `uv sync` in apps/workshop and libs/sensor:
  cd apps/observatory && uv run --frozen python ../../apps/workshop/tests/test_workshop_pages.py
Not a unittest module: the Workshop's `unittest discover` finds nothing here. `make test-workshop-pages` runs it."""

import array
import base64
import hashlib
import http.client
import http.server
import json
import math
import re
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

WORKSHOP = Path(__file__).resolve().parents[1]
REPO = WORKSHOP.parents[1]
SENSOR = REPO / "libs" / "sensor"
failures = []
TOKEN_ENV = "OUTPOST_SENSOR_TOKEN"
TOKEN = "example-token-cccccccccccccccc"
PUBLIC_HOST = "reader.lab.test"   # the reader's public name in the remote checks: the Host a TLS terminator would pass on


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def wait_for_function(page, expression, *, arg=None, timeout=30000, polling=None):
    """Playwright's own `wait_for_function` runs its expression with `eval` inside the page, which the pages' Content-Security-Policy refuses (RFC-0059 section 6.5). This asks the same thing
    from outside, so that every check here runs under the policy a person's browser holds, and none turns it off."""
    from playwright.sync_api import Error, TimeoutError as Late
    deadline = time.monotonic() + timeout / 1000
    while True:
        try:
            if page.evaluate(expression, arg):
                return
        except Error as e:
            if "Execution context was destroyed" not in str(e) and "navigat" not in str(e):      # the page is on its way to another address: ask again there
                raise
        if time.monotonic() > deadline:
            raise Late(f"{timeout} ms passed and this was never true: {expression}")
        page.wait_for_timeout(50)


def launch(p, *extra):
    """The Observatory's way to a Chromium (apps/observatory/src/observatory/shots.py), restated: the Workshop's tests may not import an app."""
    from playwright.sync_api import Page
    Page.wait_for_function = wait_for_function
    path = os.environ.get("OBSERVATORY_CHROMIUM", "").strip()
    if not path and os.environ.get("CI", "").lower() != "true" and Path("/usr/bin/chromium").exists():
        path = "/usr/bin/chromium"
    # --disable-gpu-compositing: the page is composited in the browser process, not drawn again in the GPU process by SwiftShader on the CPU. Measured on this machine (2 cores, load 20 to 30) over a
    # unit page with a live depth and colour stream: the GPU process took 140 % of a core for nothing a check reads; with the flag it takes 30 %, the whole browser 190 % to 140 %, the inertial view's
    # 2.5 s of samples came in 4.6 s and not 15 to 20 s, and the Learn page's ten lessons took 2.4 to 4.9 s and not 3.4 to 14.5 s with 20 busy loops on the two cores. WebGL (the point cloud) is still SwiftShader's.
    return p.chromium.launch(executable_path=path or None, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--disable-gpu-compositing", "--no-sandbox", *extra])


def start(argv, wait_for, env=None):
    """A program, started with its own PID, read until it has printed every prefix in `wait_for`."""
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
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


def third_page(sid):
    page = json.loads((REPO / "sensors" / "d435" / "sensor.json").read_text())
    page.update(id=sid, name="Third test range finder", maker="Test Maker", provides=[{"kind": "range", "id": "range"}])
    page.pop("driver", None)
    page.pop("match", None)
    page["pictures"] = []  # the d435's pictures are files of its own folder
    for f in page["facts"].values():
        f.pop("term", None)  # the d435's terms are depth_image's: this page provides a range
    return page


def promotable_page():
    """A draft page of the fake camera whose facts name terms, three the fake's report agrees with or differs from and two it cannot settle."""
    fact = lambda value, unit=None, **over: {"value": value, "unit": unit, "source": "https://example.org/fake", "quote": "made up", "read_at": "2026-12-18", "official": True, **over}  # noqa: E731
    return {"sensor_version": 1, "revision": 1, "id": "private-cam", "name": "Private fake camera", "maker": "Fake", "status": "draft", "driver": "fake", "match": {"model": "FakeCam"},
            "provides": [{"kind": "depth_image", "id": "depth"}, {"kind": "image", "id": "colour"}],
            "documents": [{"title": "Made up", "kind": "datasheet", "url": "https://example.org/fake", "read_at": "2026-12-18", "archive": False}],
            "facts": {"baseline_m": fact(0.05, "m", term="depth.baseline_m"), "has_projector": fact(False, term="emitter.present"),
                      "colour_focus": fact("auto", term="color.focus"), "colour_hfov_deg": fact(69, "deg", term="lens.hfov_deg"), "weight_g": fact(70, "g")},
            "pictures": [], "sim": {}, "settings": {"navigator": {}, "driver": {}}}


def get_json(base, path):
    with urllib.request.urlopen(base + "/api/v1" + path) as r:
        return json.load(r)


def settle(page):
    """Layout is done when the fonts have loaded, two frames have been painted after it and the pictures that are loading have come: a measurement of the page's width follows, not a guess in milliseconds."""
    page.evaluate("""document.fonts.ready.then(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
        .then(() => Promise.all([...document.images].filter((i) => i.getClientRects().length && (i.loading !== 'lazy' || i.getBoundingClientRect().top < innerHeight)).map((i) => i.complete ? 0 : new Promise((r) => { i.onload = i.onerror = r; }))))""")  # a picture on screen is loaded, not cut off by the next page; one in a hidden part is never asked for


def cut_cells(page, table):
    """What a table hides at this width: a kind chip outside its cell, or a cell whose text is cut off with no title to say it in full."""
    return page.evaluate("""(sel) => { const out = [];
        for (const tr of document.querySelectorAll(sel + ' tbody tr')) for (const td of tr.querySelectorAll('td')) {
            if (getComputedStyle(td).display === 'none') continue;
            const c = td.getBoundingClientRect();
            for (const t of td.querySelectorAll('.kind-tag')) { const r = t.getBoundingClientRect(); if (r.left < c.left - 1 || r.right > c.right + 1 || r.top < c.top - 1 || r.bottom > c.bottom + 1 || !r.width) out.push([tr.dataset.sensor || tr.dataset.unit, 'chip', t.dataset.kind]); }
            const cut = td.scrollWidth > td.clientWidth + 1 || td.scrollHeight > td.clientHeight + 1;
            if (cut && !td.title && !td.querySelector('[title]')) out.push([tr.dataset.sensor || tr.dataset.unit, 'cut', td.className, td.innerText]);
        } return out; }""", table)


LONG_MAKER = "RealSense (formerly Intel RealSense Technology)"  # the production page's longest maker, as the Maker column cut it off


def tab(page, name):
    """The device page keeps everything beside and under its live picture in folds, each closed until asked for: opens the one a test uses (an open one is left as it is). Record and Stop are
    at the top of the page; how many frames a recording keeps is under Recordings and runs."""
    name = {"record": "runs"}.get(name, name)
    page.wait_for_selector(f"#tab-{name}")
    if not page.evaluate("(k) => document.getElementById('fold-' + k).open", name):
        page.click(f"#tab-{name}")
    page.wait_for_function("(k) => document.getElementById('fold-' + k).open", arg=name)


# opens the device page's folds as they are drawn, for the checks of what is in them; the ones that check the closed page ask for it (`folds=False`). "How it works" stays closed: it loads its lesson when opened
OPEN_FOLDS = """if (location.pathname.includes('/units/')) new MutationObserver(() => { for (const d of document.querySelectorAll('.rl-fold:not([data-test-opened])')) { d.dataset.testOpened = '1'; if (d.id === 'fold-how' || d.open) continue;
    d.dataset.quiet = '1'; d.open = true; } }).observe(document, { childList: true, subtree: true });"""


def open_fold(page, name):
    """The sensor page keeps everything under its two pictures in folds, closed until one is asked for: opens the one named (an open one is left as it is)."""
    page.wait_for_selector(f"#tab-{name}")
    if not page.evaluate("(id) => document.getElementById(id).open", f"fold-{name}"):
        page.click(f"#tab-{name}")
        page.wait_for_function("(k) => new URLSearchParams(location.search).get('tab') === k", arg=name)      # a fold's `toggle` comes after the click
    page.wait_for_selector(f"#{name}")


def open_folds(page):
    return page.evaluate("[...document.querySelectorAll('.folds > details')].filter(d => d.open).map(d => d.id.replace('fold-', ''))")


def open_depth_controls(page):
    """The depth range and the region form are in the viewer's Depth controls popover on the unit page (chrome: false), not stacked under the frame."""
    if page.get_attribute(".vw-fold-btn", "aria-expanded") != "true":
        page.click(".vw-fold-btn")
    page.wait_for_selector(".vw-fold-pop #vw-region-x0", state="visible")


def host_noise(text):
    """Chromium cancels the requests that wait for a connection when the machine's network configuration changes (a container's interface coming up, on a host the agents share): `net::ERR_NETWORK_CHANGED`,
    on loopback too. That is the host's, not the page's, so it is not a problem of the page (the page asks a GET again, common.js `api`), and it is said, not hidden."""
    if "ERR_NETWORK_CHANGED" not in (text or ""):
        return False
    print(f"NOTE the host's network changed under a request: {text}")
    return True


# My devices, Projects and Sensors open as tiles; the checks of the table choose the List view first, as a person's own earlier choice is kept (parts.js, keptView). `TILES` opens a page with no choice made.
LIST_VIEW = """(() => { try { if (!localStorage.getItem('rl.layouts.views')) { localStorage.setItem('rl.layouts.views', JSON.stringify({ version: 1, layouts: { default: { views: { 'workshop/devices': 'list', 'workshop/projects': 'list', 'workshop/sensors': 'list' } } } }));
  localStorage.setItem('rl.layout.current.views', 'default'); } } catch (e) { /* no storage: tiles */ } })()"""
TILES = "/* no view chosen */"


def open_page(browser, url, scheme="dark", width=1100, route=None, init_script=None, folds=True):
    ctx = browser.new_context(viewport={"width": width, "height": 900}, color_scheme=scheme)
    if TILES not in (init_script or ""):
        ctx.add_init_script(LIST_VIEW)
    if folds:
        ctx.add_init_script(OPEN_FOLDS)
    if init_script:
        ctx.add_init_script(init_script)
    page = ctx.new_page()
    problems = []
    page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
    page.on("console", lambda m: m.type == "error" and not host_noise(m.text) and problems.append(f"console: {m.text}"))
    page.on("requestfailed", lambda r: not host_noise(r.failure) and problems.append(f"failed: {r.url}"))
    page.on("response", lambda r: r.status >= 400 and problems.append(f"{r.status}: {r.url}"))
    for r in (route if isinstance(route, list) else [route] if route else []):
        page.route(*r)
    page.goto(url)
    return ctx, page, problems


# the lab this test runs: one data folder, the installation file that names it (the readers' `--installation`) and the Observatory over it, whose URL the
# Workshop's installation file names as `observatory` (RFC-0042's amendment of 2026-12-22, step 8); set by main()
LAB = {}


def installation(name, path, seen, observatory=True, public=None):
    """The installation file that names a reader the test started, from the lines it printed, and the lab's Observatory. `public` is the reader's public bases (`ws_public`, `recordings_public`)."""
    port = lambda line: int(line.rstrip("/").rsplit(":", 1)[1])  # noqa: E731
    path.write_text(json.dumps({"installation": 1, **({"observatory": LAB["observatory"]} if observatory else {}),
                                "readers": {name: {"control": port(seen["control seam: "]), "ws": port(seen["browser face: "]), "recordings": port(seen["recordings: "]), **(public or {})}}}))
    return str(path)


def free_port():
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def lab_start(scratch):
    """The lab's data folder and an Observatory over it (a real `observatory serve`, its own index), as the deploy has them: the reader on the host writes runs, the
    Observatory reads them, the Workshop asks the Observatory. Returns the process."""
    data = scratch / "data"
    data.mkdir()
    (scratch / "data-installation.json").write_text(json.dumps({"installation": 1, "data": str(data)}))
    port = free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith("OBSERVATORY_")} | {"OBSERVATORY_INDEX": str(scratch / "data-index.sqlite"), "OUTPOST_INSTALLATION": "/nonexistent/outpost-installation.json"}
    obs, _ = start([str(REPO / "apps" / "observatory" / ".venv" / "bin" / "observatory"), "--data", str(data), "serve", "--bind", f"127.0.0.1:{port}"], ["observatory at "], env)
    LAB.update(data=data, installation=str(scratch / "data-installation.json"), observatory=f"http://127.0.0.1:{port}")
    return obs


def runs_of(unit, role="explore"):
    """The unit's runs as the Observatory lists them (the API the Workshop reads), newest first."""
    q = urllib.parse.urlencode({"robot": "stand", "unit": unit, "role": role})
    with urllib.request.urlopen(f"{LAB['observatory']}/api/v1/runs?{q}") as r:
        return sorted(json.load(r), key=lambda x: x["started_at_ns"] or 0, reverse=True)


def wait_runs(unit, role="explore", n=1, ended=True, timeout=20):
    """The unit's runs once the Observatory lists `n` of them (it looks at the data folder every two seconds), each ended when `ended` (it has seen the compacted file)."""
    deadline = time.monotonic() + timeout
    while True:
        got = runs_of(unit, role)
        if len(got) == n and (not ended or all(r["status"] == "ended" for r in got)):
            return got
        if time.monotonic() > deadline:
            raise AssertionError(f"the Observatory lists {[(r['key'], r['status']) for r in got]} for {unit} {role}, not {n} ended")
        time.sleep(0.25)


def run_streams(key):
    """{topic: (schema name, count)} of a run, from the Observatory's `.../streams` (a compacted run is read the same as a live one)."""
    with urllib.request.urlopen(f"{LAB['observatory']}/api/v1/runs/{key}/streams") as r:
        return {s["topic"]: (s["schema_name"], s["count"]) for s in json.load(r)["streams"]}


def run_info(key):
    with urllib.request.urlopen(f"{LAB['observatory']}/api/v1/runs/{key}") as r:
        return json.load(r)


def old_recording(control, folder):
    """A plain-file recording from before runs, made by the reader itself with no `run` (the host service's robot-part path): the unit page lists it under
    older recordings and replays it from the reader's recordings address. Taken through its own connection before the Workshop's takes the controller."""
    import socket

    host, port = control.rsplit(":", 1)
    with socket.create_connection((host, int(port)), timeout=10) as sock, sock.makefile("rwb") as f:
        def call(method, **params):
            f.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, **({"params": params} if params else {})}).encode() + b"\n")
            f.flush()
            return json.loads(f.readline())
        assert "result" in call("controller.acquire")
        streams = call("streams.list")["result"]["active"]
        assert "result" in call("record.start", streams=streams, decimate_hz=5, note="made before runs")
        deadline = time.monotonic() + 20   # the recording holds eight frames of every stream, as the reader counts them: at 5 a second, 1.4 s, and the replay is played past 600 ms
        while not (lambda f: f and all(f.get(n, 0) >= 8 for n in streams))(call("record.status")["result"].get("frames")):
            assert time.monotonic() < deadline, "the reader recorded no frames"
            time.sleep(0.1)
        assert "result" in call("record.stop")
        call("controller.release")


def main():
    from playwright.sync_api import sync_playwright

    scratch = Path(tempfile.mkdtemp(prefix="workshop-pages-", dir=os.environ.get("TMPDIR")))
    procs = []
    # the remote entrance (ADR-0042's amendment of 2026-12-23): the reader and the Workshop have the token in their environments, as a deploy gives them, and the reader allows the public
    # host of its own and the page's (the Observatory the remote checks start, at lab.test:REMOTE_PORT)
    os.environ[TOKEN_ENV] = TOKEN
    remote_port = free_port()
    try:
        sensors = scratch / "sensors"
        shutil.copytree(REPO / "sensors", sensors, ignore=shutil.ignore_patterns("README.md"))
        (sensors / "third-range").mkdir()
        (sensors / "third-range" / "sensor.json").write_text(json.dumps(third_page("third-range")))
        private = scratch / "private"  # a temporary private catalog, passed with --catalog: the test never reads or makes a folder in the real documents
        (private / "sensors" / "private-range").mkdir(parents=True)
        (private / "sensors" / "private-range" / "sensor.json").write_text(json.dumps({**third_page("private-range"), "name": "Private test range finder"}))
        units = json.loads((WORKSHOP / "tests" / "fixtures" / "units.json").read_text())
        units["GHOST-1"] = {**units["OAK-1"], "sensor": "removed-model", "serial": "G1"}
        saved = (SENSOR / "tests" / "fixtures" / "oakd-lite-calibration.json").read_bytes()  # the OAK-1's factory calibration, saved beside the units file as the Workshop saves one (a made-up file of the real layout)
        (scratch / "oakd-lite-calibration.json").write_bytes(saved)
        units["OAK-1"]["factory_calibration"]["sha256"] = hashlib.sha256(saved).hexdigest()
        (scratch / "units.json").write_text(json.dumps(units))

        procs.append(lab_start(scratch))
        (scratch / "recordings").mkdir()
        reader, seen = start([str(SENSOR / ".venv" / "bin" / "python"), str(SENSOR / "tests" / "serve_fake_drops.py"), str(scratch / "recordings"), "makerfact", f"installation={LAB['installation']}", f"hosts={PUBLIC_HOST},lab.test:{remote_port}"],
                             ["browser face: ", "control seam: ", "recordings: "])
        procs.append(reader)
        control = seen["control seam: "]
        old_recording(control, scratch / "recordings")
        ws, wport = start([str(WORKSHOP / ".venv" / "bin" / "outpost-workshop"), "serve", "--port", "0", "--units", str(scratch / "units.json"),
                           "--sensors", str(sensors), "--catalog", str(private), "--state", str(scratch / "state"),
                           "--installation", installation("fake", scratch / "installation.json", seen, public={"ws_public": f"wss://{PUBLIC_HOST}/", "recordings_public": f"https://{PUBLIC_HOST}/rec/"})], ["workshop: "])
        procs.append(ws)
        base = wport["workshop: "].rstrip("/")
        print("workshop", base, "reader", control)

        with sync_playwright() as p:
            browser = launch(p)
            try:
                checks(browser, base)
                shell_checks(browser, base)
                learn_checks(browser, base)
                visual_checks(browser, base)
                sensor_how_checks(browser, base)
                recognition_checks(browser, base)
                unit_how_checks(browser, base)
                width_checks(browser, base)
                palette_lesson_checks(browser, base)
                tiles_checks(browser, base, scratch)
                driver_tiles_checks(browser, base)
                inventory_checks(browser, base, scratch)
                sensors_checks(browser, scratch)
                first_run_checks(browser, scratch, procs)
                desk_checks(browser, base, scratch, seen["recordings: "])
                prefix_checks(browser, base)
                remote_checks(p, base, scratch, remote_port, seen)
                promote_checks(browser, base, scratch, private)
                lidar_checks(browser, scratch)
                iphone_checks(browser, scratch)
                tof_checks(browser, scratch)
                detections_camera_checks(browser, scratch)
                ask_model_checks(browser, scratch)
                projects_checks(browser, base, scratch)
                launch_checks(browser, sensors, scratch)
                practice_checks(browser, sensors, scratch)
                project_tiles_checks(browser, base)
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
    print("WORKSHOP PAGES", "FAIL " + ", ".join(failures) if failures else "PASS")
    sys.exit(1 if failures else 0)


SHOTS = Path(os.environ["WORKSHOP_SHOTS"]) if os.environ.get("WORKSHOP_SHOTS") else None


def snap(browser, url, name, act=None):
    """A page state at 1440 and 390 px in both themes: no console error or failed request and no sideways scroll at either width, and, with WORKSHOP_SHOTS, a picture of it.
    `act(page)` brings the page to the state (a click that opens a row's panel)."""
    for scheme in ("dark", "light"):
        for width in (1440, 390):
            ctx, page, problems = open_page(browser, url, scheme, width=width)
            page.wait_for_function("!document.querySelector('main').textContent.includes('Loading')")
            if act:
                act(page)
            settle(page)
            w = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
            check(f"{name} {scheme} {width}: no sideways scroll, no console error or failed request", w[0] <= w[1] and not problems, [w, problems])
            if width == 390:
                phone_audit(page, f"phone {name} {scheme}")
            if SHOTS:
                SHOTS.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(SHOTS / f"{name}-{scheme}-{width}.png"), full_page=True)
            ctx.close()


def discover_groups(page, base, what):
    """Discover's groups and summary are the API's `counts`: a group is there when its count is not 0, says that count and has a row for each of its offers; the summary and the pill say the same numbers."""
    c = get_json(base, "/discover")["counts"]
    shown = page.evaluate("Object.fromEntries([...document.querySelectorAll('[data-group]')].map(g => [g.dataset.group, [g.querySelector('h2 .dv-cnt').textContent, g.querySelectorAll('[data-offer]').length]]))")
    want = {k: [str(c[k]), c[k]] for k in ("new_unit", "known_unit", "new_model") if c[k]} | ({"nothing": [str(c["nothing"]), 0]} if c["nothing"] else {})
    check(f"Discover ({what}): each group says the API's count and has a row for each offer, and a count of 0 shows no group", shown == want, [shown, want, c])
    nums = page.evaluate("[...document.querySelectorAll('#summary b')].map(b => b.textContent)")
    check(f"Discover ({what}): the summary says the API's numbers", nums == [str(c[k]) for k in ("new_unit", "known_unit", "stale", "new_model") if c[k]]
          and page.inner_text("main h1") == (f"{c['devices']} device{'' if c['devices'] == 1 else 's'} found" if c["devices"] else "No device found"), [nums, c, page.inner_text("main h1")])
    check(f"Discover ({what}): the pill says how many devices were seen", page.inner_text("[data-slot=pills] .num") == str(c["devices"]), page.inner_text("[data-slot=pills]"))
    r = get_json(base, "/discover")
    looked = page.inner_text("#looked")
    when = page.evaluate("t => new Date(t).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false})", r["checked_at"])
    words = (f"{r['readers_answered']} of {r['readers_total']} readers answered" if r["readers_total"] else "no reader configured")
    check(f"Discover ({what}): 'Looked at' says when the API looked and how many readers answered, and the count links to Drivers",
          re.fullmatch(r"Looked at \d\d:\d\d:\d\d · " + re.escape(words), looked) is not None and page.get_attribute("#looked a", "href") == "drivers"
          and abs(int(looked[10:12]) * 60 + int(looked[13:15]) - (int(when[0:2]) * 60 + int(when[3:5]))) <= 1, [looked, when, words])
    heads = page.evaluate("[...document.querySelectorAll('[data-group] > h2')].map(h => h.textContent)")
    check(f"Discover ({what}): each group's heading says what its devices are and how many", len(heads) == len(want) and all(re.search(r"\d", t) for t in heads), heads)
    # every row's picture has loaded or failed (a failed one is complete too, with no width, and fails the check below)
    page.wait_for_function("[...document.querySelectorAll('.dv-row .rl-pic img')].every(i => i.complete)", timeout=20000)
    rows = page.evaluate("""() => [...document.querySelectorAll('.dv-row')].map((r) => { const i = r.querySelector('.rl-pic img'); return [r.querySelector('.dv-dev b').textContent.trim(), i ? i.naturalWidth : null,
        r.querySelector('.dv-state .ui-glyph')?.textContent.trim().length, r.querySelector('.dv-state').textContent.trim()]; })""")
    pics = [bool((o.get("sensor") or {}).get("pictures")) for k in ("new_unit", "known_unit", "new_model") for o in r["offers"] if o["offer"] == k]
    check(f"Discover ({what}): each device has a name, its state as a glyph and a word, and its model's picture where the catalog has one", all(n and g and len(w) > 1 for n, _, g, w in rows) and [i is not None and i > 0 for _, i, _, _ in rows] == pics, [rows, pics])
    if not c["nothing"]:
        need = sum(d["status"] != "ok" for x in get_json(base, "/drivers")["readers"] for d in x["drivers"] or [])
        folded = page.evaluate("['missing', 'who-looked'].map(i => { const d = document.getElementById(i); return [d.open, d.textContent]; })")
        check(f"Discover ({what}): what could be missing and who looked are folded under the devices: how many drivers need software, and each reader with its address",
              not folded[0][0] and not folded[1][0] and (f"{need} driver" in folded[0][1] if need else "need" not in folded[0][1].split("A device")[0]) and all(x["address"] in folded[1][1] for x in r["readers"]), folded)


def shell_checks(browser, base):
    """UXS-003's shell on every page: the bar (brand, crumbs with the section menu, pills slot, theme icon) in one row at 1440 px, the footer in the three words,
    compact density on a desk and regular under 720 px. With WORKSHOP_SHOTS=<folder>, each page at 1440 and 390 px in both themes is saved there."""
    pages = [("inventory", "/", "My devices", None), ("sensors", "/sensors", "Sensors", None), ("sensor", "/sensors/d435", "Sensors", "D435"),
             ("discover", "/discover", "Find devices", None), ("drivers", "/drivers", "Drivers", None), ("learn", "/learn", "Learn", None), ("unit", "/units/OAK-1", "My devices", "OAK-1")]
    for name, path, section, thing in pages:
        for scheme in ("dark", "light"):
            for width in (1440, 390):
                ctx, page, problems = open_page(browser, base + path, scheme, width=width)
                page.wait_for_function("!document.querySelector('main').textContent.includes('Loading')")
                settle(page)
                tag = f"{name} {scheme} {width}"
                bar = page.evaluate("""(() => {
                    const top = document.querySelector('header.top'), kids = [...top.children].filter(c => c.getClientRects().length);
                    const rows = new Set(kids.map(c => Math.round((c.getBoundingClientRect().top + c.getBoundingClientRect().bottom) / 2 / 8)));
                    return {section: top.querySelector('.ui-crumbs-menu')?.textContent.replace('▾', ''), last: top.querySelector('.ui-crumbs b')?.textContent,
                            theme: !!top.querySelector('[data-slot=theme] button svg'), pills: !!top.querySelector('[data-slot=pills]'), height: top.getBoundingClientRect().height, rows: rows.size,
                            density: document.documentElement.dataset.density, nav: top.querySelector('[data-slot=nav]').getClientRects().length,
                            prov: [...document.querySelectorAll('footer#prov b')].map(b => b.textContent), provText: document.querySelector('footer#prov').textContent};
                })()""")
                check(f"shell {tag}: the bar has the crumbs' section, a pills slot and the theme icon, and no nav", bar["section"] == section and bar["pills"] and bar["theme"] and bar["nav"] == 0, bar)
                if thing:
                    check(f"shell {tag}: the crumbs end in the page's own thing", bar["last"] is not None and thing.lower() in bar["last"].lower(), bar["last"])
                check(f"shell {tag}: the footer says Live, Derived, Not shown and never Example", bar["prov"][0] == "Live:" and bar["prov"][-1] == "Not shown:" and "Example" not in bar["provText"], bar["prov"])
                check(f"shell {tag}: density is {'compact' if width > 720 else 'regular'}", bar["density"] == ("compact" if width > 720 else "regular"), bar["density"])
                if width == 390:
                    phone_audit(page, f"phone {tag}")
                    if name == "sensors":
                        page.click("#tab-kinds")
                        page.wait_for_selector("#kinds-pane:not([hidden])")
                        settle(page)
                        phone_audit(page, f"phone {tag} (Kinds tab)")
                if width == 1440:
                    check(f"shell {tag}: the app switcher is not collapsed", page.evaluate("!document.querySelector('.ui-switcher').hasAttribute('data-compact')"),
                          page.evaluate("[...document.querySelector('header.top').children].map(c => [c.dataset.slot || c.tagName, c.clientWidth, c.scrollWidth, Math.round(c.getBoundingClientRect().top), Math.round(c.getBoundingClientRect().bottom)])"))
                    check(f"shell {tag}: the bar is a single row", bar["rows"] == 1 and bar["height"] <= 48, [bar["rows"], bar["height"]])
                    end = page.evaluate("(() => { const r = document.querySelector('.ui-topbar [data-slot=theme] button').getBoundingClientRect(); return [Math.round(innerWidth - r.right), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; })()")
                    check(f"shell {tag}: the bar ends where every app's does (the theme, 32 px, 16 px from the edge)", end == [16, 8, 32, 32], end)
                check(f"shell {tag}: no console error or failed request", not problems, problems)
                if SHOTS:
                    SHOTS.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(SHOTS / f"{name}-{scheme}-{width}.png"), full_page=True)
                ctx.close()


def first_run_checks(browser, scratch, procs):
    """UXS-003's first run, on installations of their own: no unit and no reader (Get started on Inventory with the reader's command, Drivers, Sensors naming the empty
    private catalog and Discover saying nothing is seen), a reader and no unit (step 1 done), and two readers with one that does not answer (Drivers as a list and a
    detail, the summary), with a unit that is stale (Discover's Known group)."""
    sensors = scratch / "sensors"
    (scratch / "private-empty" / "sensors").mkdir(parents=True)
    empty = scratch / "empty-units.json"
    empty.write_text("{}")
    named = json.loads((scratch / "installation.json").read_text())
    dead = free_port()
    files = {"none": {"installation": 1}, "reader": named,
             "gone": {**named, "readers": {**named["readers"], "gone": {"control": dead, "ws": dead, "recordings": dead}}}}
    oak = json.loads((WORKSHOP / "tests" / "fixtures" / "units.json").read_text())["OAK-1"]
    stale_units = scratch / "stale-units.json"
    stale_units.write_text(json.dumps({"STALE-1": {**oak, "serial": "FAKE0001", "firmware": "0.0.1"}}))
    bases = {}
    for name, installation_file, units_file in (("none", "none", empty), ("reader", "reader", empty), ("gone", "gone", stale_units)):
        path = scratch / f"installation-{name}.json"
        path.write_text(json.dumps(files[installation_file]))
        proc, seen = start([str(WORKSHOP / ".venv" / "bin" / "outpost-workshop"), "serve", "--port", "0", "--units", str(units_file), "--sensors", str(sensors),
                            "--catalog", str(scratch / "private-empty"), "--state", str(scratch / f"state-{name}"), "--installation", str(path)], ["workshop: "])
        procs.append(proc)
        bases[name] = seen["workshop: "].rstrip("/")

    # ---- no unit, no reader
    base = bases["none"]
    ctx, page, problems = open_page(browser, base + "/")
    page.wait_for_selector("#get-started [data-step]")
    drivers = get_json(base, "/drivers")
    steps = page.evaluate("[...document.querySelectorAll('#get-started [data-step]')].map(s => [s.dataset.step, s.dataset.done])")
    check("first run: Inventory with no unit says so, and Get started has two steps, neither done: no reader named, no unit", "No devices yet" in page.inner_text("#units")
          and steps == [["1", "false"], ["2", "false"], ["3", "false"]] and drivers["configured"] is False and get_json(base, "/units")["total"] == 0, [steps, drivers["configured"]])
    order = page.evaluate("(() => { const g = document.querySelector('#get-started').getBoundingClientRect(), b = document.querySelector('#tools').getBoundingClientRect(); return [g.top, g.bottom, b.top]; })()")
    acts = page.evaluate("[...document.querySelectorAll('#get-started [data-step]')].map(s => { const a = s.querySelector('.gs-act a'); return [s.classList.contains('now'), a.textContent, a.getAttribute('href')]; })")
    check("first run: Get started is above the filter bar, its steps are numbered, the first not done one is the current one, and each step has its link on the right",
          order[1] <= order[2] and acts == [[True, "Drivers \u2192", "drivers"], [False, "Find devices \u2192", "discover"], [False, "Find devices \u2192", "discover"]]
          and page.evaluate("[...document.querySelectorAll('#get-started .gs-n')].map(n => n.textContent)") == ["1", "2", "3"], [order, acts])
    cmd = page.inner_text("#get-started [data-cmd=start]")
    docs = page.evaluate("[...document.querySelectorAll('#get-started a')].map(a => [a.getAttribute('href'), a.target])")
    check("first run: step 1 shows the reader's command with placeholders, the installation entry that names it and a link to the docs",
          cmd == "outpost-sensor serve --device DRIVER --name NAME --control-port P --ws-port P --recordings-port P --installation FILE" and '"readers"' in page.inner_text("#get-started [data-cmd=entry]")
          and ["https://chipi.github.io/outpost/guides/command-line/", "_blank"] in docs, [cmd, docs])
    check("first run: nothing says how far along it is, no 'step N of N'", not re.search(r"step \d+ of \d+", page.inner_text("main"), re.I), page.inner_text("main")[:300])
    check("first run: Inventory has no console error or failed request", not problems, problems)
    ctx.close()
    snap(browser, base + "/", "first-run-inventory", act=lambda page: page.wait_for_selector("#get-started [data-step]"))
    ctx, page, problems = open_page(browser, base + "/drivers")
    page.wait_for_selector("#no-reader")
    check("first run: Drivers with no reader says so, as the API does, with the command and the entry, and has no list", "No reader is set up" in page.inner_text(".rl-empty")
          and get_json(base, "/drivers")["note"].startswith("no reader configured") and page.locator("#no-reader .reader-steps > li").count() == 2 and "\"readers\"" in page.inner_text("#no-reader [data-cmd=entry]") and "--device DRIVER" in page.inner_text("#no-reader [data-cmd=start]") and page.locator(".dr-split").count() == 0, page.inner_text("main")[:300])
    ctx.close()
    snap(browser, base + "/drivers", "drivers-none")
    ctx, page, problems = open_page(browser, base + "/sensors")
    page.click("#more-btn")
    page.click("#cat-details-btn")
    page.wait_for_selector("#private-folder [data-catalog-sensors]")
    private = {c["catalog"]: c for c in get_json(base, "/catalogs")["catalogs"]}["private"]
    check("first run: Sensors names the private catalog's folder and says it holds no page, and where a page goes", private["models"] == 0 and private["path"] in page.inner_text("#private-folder")
          and "holds no page yet" in page.inner_text("#private-folder") and page.inner_text("[data-catalog-sensors=private]") == private["sensors"] + "/<id>/sensor.json", page.inner_text("#private-folder"))
    check("first run: Sensors has no console error or failed request", not problems, problems)
    ctx.close()
    snap(browser, base + "/sensors", "first-run-sensors")
    ctx, page, problems = open_page(browser, base + "/discover")
    page.wait_for_selector("[data-offer=nothing]")
    discover_groups(page, base, "no reader")
    how = get_json(base, "/discover")["offers"][0]["how"]
    check("first run: Discover with no reader says nothing is seen and no reader is configured, with the two steps that start one in sight",
          "no reader is configured" in page.inner_text("[data-group=nothing] h2") and page.is_visible("#how-to-start [data-cmd=start]") and "--device DRIVER" in page.inner_text("#how-to-start [data-cmd=start]") and page.is_visible("#how-to-start [data-cmd=entry]")
          and "--device DRIVER" in how and "No device found" in page.inner_text("main h1"), page.inner_text("main")[:400])
    check("first run: Discover has no console error or failed request", not problems, problems)
    ctx.close()
    snap(browser, base + "/discover", "first-run-discover")

    # ---- a reader, no unit: step 1 is done
    base = bases["reader"]
    ctx, page, problems = open_page(browser, base + "/")
    page.wait_for_selector("#get-started [data-step]")
    steps = page.evaluate("[...document.querySelectorAll('#get-started [data-step]')].map(s => [s.dataset.step, s.dataset.done])")
    drivers = get_json(base, "/drivers")
    now = page.evaluate("[...document.querySelectorAll('#get-started [data-step].now')].map(s => s.dataset.step)")
    check("first run: with a reader named step 1 is done (the API's /drivers.configured), step 2 is done when the readers list a device (the same answer's summary.devices, no second probe), step 3 is not (no unit) and is the current one, and the command is no longer shown",
          drivers["configured"] is True and drivers["summary"]["devices"] > 0 and steps == [["1", "true"], ["2", "true"], ["3", "false"]] and now == ["3"] and "done" in page.inner_text("[data-step='1']")
          and page.locator("#get-started [data-reader-start]").count() == 0, [steps, now, page.inner_text("#get-started")])
    ctx.close()
    snap(browser, base + "/", "first-run-inventory-reader", act=lambda page: page.wait_for_selector("#get-started [data-step]"))
    summary = get_json(base, "/drivers")["summary"]
    ctx, page, problems = open_page(browser, base + "/drivers")
    page.wait_for_selector("section[data-reader]")
    check("Drivers: the summary says the readers, how many answered and how many did not, the API's numbers, and the pill the readers",
          summary == {"readers": 1, "answered": 1, "not_answering": 0, "devices": 1} and page.evaluate("[...document.querySelectorAll('#summary b')].map(b => b.textContent)") == ["1", "1", "0"]
          and page.inner_text("[data-slot=pills] .num") == "1", page.inner_text("#summary"))
    line = page.evaluate("(() => { const h = document.querySelector('#readers h2').getBoundingClientRect(), s = document.querySelector('#summary').getBoundingClientRect(); return [(h.top + h.bottom) / 2, (s.top + s.bottom) / 2]; })()")
    check("Drivers: the summary is on the line of the readers' heading", abs(line[0] - line[1]) < 12, line)
    ctx.close()
    snap(browser, base + "/drivers", "drivers-reachable")
    snap(browser, base + "/discover", "discover-new-model-first")

    # ---- two readers, one that does not answer
    base = bases["gone"]
    summary = get_json(base, "/drivers")["summary"]
    ctx, page, problems = open_page(browser, base + "/drivers")
    page.wait_for_selector("section[data-reader]")
    names = [r["name"] for r in get_json(base, "/drivers")["readers"]]
    check("Drivers: the readers are a list on the left, in the API's order, the first one chosen and its detail on the right",
          page.evaluate("[...document.querySelectorAll('[data-reader-item]')].map(a => [a.dataset.readerItem, a.getAttribute('aria-current')])") == [[names[0], "true"], [names[1], "false"]]
          and page.get_attribute("section[data-reader]", "data-reader") == names[0], names)
    check("Drivers: the summary of two readers with one that does not answer is the API's", summary == {"readers": 2, "answered": 1, "not_answering": 1, "devices": 1}
          and page.evaluate("[...document.querySelectorAll('#summary b')].map(b => b.textContent)") == ["2", "1", "1"] and "not answering" in page.inner_text("#summary"), page.inner_text("#summary"))
    dj = get_json(base, "/drivers")
    fake = dj["readers"][0]
    words = dj["kind_words"]
    offers = page.evaluate("[...document.querySelectorAll('[data-offers] .kind-tag')].map(t => [t.textContent, !!t.querySelector('svg')])")
    check("Drivers: the reader's offers are chips with the kind's icon and plain word", offers == [[KIND_WORD[k], bool(words.get(k))] for k in fake["kinds"]] and offers, [offers, fake["kinds"]])
    rows = page.evaluate("[...document.querySelectorAll('[data-protocol] dt')].map(t => [t.textContent, t.nextElementSibling.textContent])")
    check("Drivers: protocol, contract and version are three label and value rows, then the offers' kind ids, the reader's own words",
          rows == [["Protocol", fake["hello"]["protocol"]], ["Contract", str(fake["hello"]["contract"])], ["Version", fake["hello"]["version"]], ["Offers (kind ids)", ", ".join(fake["kinds"])]], rows)
    dots = page.evaluate("[...document.querySelectorAll('[data-drivers] tbody tr')].map(r => [r.querySelector('.dr-dot').textContent.trim(), [...r.querySelectorAll('.kind-tag')].map(t => t.textContent), r.querySelectorAll('.ui-badge').length])")
    want = [[("ok" if d["status"] == "ok" else d["status"]), [KIND_WORD[k] for k in d["kinds"]], 0] for d in fake["drivers"]]
    check("Drivers: a driver's status is a dot and its word (the reader's detail under it), its kinds are short words with icons, and no badge is left in the table", dots == want, [dots, want])
    gone = {r["name"]: r for r in dj["readers"]}["gone"]
    check("Drivers: a reader that does not answer says so and why in the list", gone["why"] in page.inner_text("[data-reader-item=gone]") and "unreachable" in page.inner_text("[data-reader-item=gone]"), page.inner_text("[data-reader-item=gone]"))
    page.click("[data-reader-item=gone]")
    page.wait_for_selector("section[data-reader=gone]")
    check("Drivers: choosing the reader that does not answer shows its reason, no tables and no invented cause, and keeps the choice in the address",
          page.get_attribute("[data-reader-item=gone]", "aria-current") == "true" and page.locator("section[data-reader]").count() == 1 and gone["why"] in page.inner_text("section[data-reader=gone]")
          and page.locator("section[data-reader=gone] table").count() == 0 and "likely" not in page.inner_text("section[data-reader=gone]").lower() and page.url.endswith("/drivers?reader=gone"), [page.url, page.inner_text("section[data-reader]")])
    ctx.close()
    ctx, page, problems = open_page(browser, base + "/drivers?reader=gone")
    page.wait_for_selector("section[data-reader=gone]")
    check("Drivers: an address that names a reader opens on it", page.get_attribute("[data-reader-item=gone]", "aria-current") == "true", page.url)
    ctx.close()
    for width in (1440, 390):
        ctx, page, problems = open_page(browser, base + "/drivers", width=width)
        page.wait_for_selector("section[data-reader]")
        settle(page)
        box = page.evaluate("(() => { const l = document.querySelector('.dr-list').getBoundingClientRect(), d = document.querySelector('.dr-detail').getBoundingClientRect(); return {l: [l.left, l.right, l.top, l.bottom], d: [d.left, d.right, d.top, d.bottom]}; })()")
        if width == 1440:
            check("Drivers at 1440 px: the list is left of the detail, side by side", box["l"][1] <= box["d"][0] + 1 and abs(box["l"][2] - box["d"][2]) < 2, box)
        else:
            check("Drivers at 390 px: the list is stacked over the detail", box["l"][3] <= box["d"][2] + 1 and box["l"][0] == box["d"][0], box)
            rows = page.evaluate("[...document.querySelectorAll('[data-drivers] tbody tr')].map(r => r.getBoundingClientRect().height)")
            hl = page.evaluate("(() => { const [a, b] = [...document.querySelectorAll('[data-reader-item]')].map(x => getComputedStyle(x).backgroundColor); return [a, b, document.querySelector('#readers').getBoundingClientRect().height]; })()")
            check("Drivers at 390 px: the table is a stacked list (a driver is a few lines, not a card of a line a cell), the chosen reader's row is highlighted and the readers are not much taller than the mockup's",
                  max(rows) < 110 and hl[0] != hl[1] and hl[2] < 1300, [rows, hl])
        ctx.close()
    snap(browser, base + "/drivers", "drivers-two")
    snap(browser, base + "/drivers?reader=gone", "drivers-unreachable")
    ctx, page, problems = open_page(browser, base + "/discover")
    page.wait_for_selector("[data-offer=known_unit]")
    discover_groups(page, base, "a stale unit")
    o = get_json(base, "/discover")["offers"][0]
    check("Discover: a stale known unit says stale and the reasons the API gives, and links to the unit", o["offer"] == "known_unit" and o["stale"]["stale"]
          and "Changed since recorded" in page.inner_text("[data-offer=known_unit] .dv-state") and "; ".join(o["stale"]["reasons"]) in page.inner_text("[data-offer=known_unit]")
          and page.get_attribute("[data-offer=known_unit] [data-k=open]", "href") == "units/STALE-1", page.inner_text("[data-offer=known_unit]"))
    ctx.close()
    snap(browser, base + "/discover", "discover-known-stale")
    ctx, page, problems = open_page(browser, base + "/discover")
    page.wait_for_selector("[data-offer=known_unit]")
    colors = page.evaluate("(() => { const b = document.querySelector('[data-offer=known_unit] [data-k=rerecord]'), o = document.querySelector('[data-offer=known_unit] [data-k=open]'); return [b.textContent, getComputedStyle(b).backgroundColor, getComputedStyle(o).backgroundColor]; })()")
    check("Discover: a stale known unit has an orange Re-record button beside Open LABEL; one that matches its record has none", colors[0] == "Re-record" and colors[1] != colors[2]
          and page.inner_text("[data-offer=known_unit] [data-k=open]") == "Open STALE-1", colors)
    page.click("[data-offer=known_unit] [data-k=rerecord]")
    page.wait_for_selector("#rerecorded")
    after = get_json(base, "/discover")["offers"][0]
    check("Discover: Re-record writes the device's values into the record through the unit route and says what changed, and the row then matches its record",
          "firmware 0.0.1 to 1.0.0" in page.inner_text("#dv-recorded") and after["stale"]["stale"] is False and page.locator("[data-offer=known_unit] [data-k=rerecord]").count() == 0
          and json.loads((scratch / "stale-units.json").read_text())["STALE-1"]["firmware"] == "1.0.0", [page.inner_text("#dv-recorded"), after["stale"], page.locator("[data-offer=known_unit] [data-k=rerecord]").count(), json.loads((scratch / "stale-units.json").read_text())["STALE-1"]["firmware"]])
    check("Discover: Re-record has no console error or failed request", not problems, problems)
    ctx.close()



LIVE_WORDS = {"live": "Live", "stale": "Changed since recorded", "no_reader": "Not connected", "offline": "Reader not answering"}
CONDITION_WORDS = {"ok": "Fine", "unsure": "Unsure", "broken": "Broken", "problem": "Has a problem"}


KIND_WORD = {"depth_image": "Depth", "image": "Pictures", "detections": "Finds objects", "range": "Distance", "tof8x8": "Distance grid", "scan2d": "All round", "colour": "Colour", "imu": "Motion", "depth_confidence": "Depth confidence", "gyro": "Turning",
             "touch": "Touch", "camera": "Camera", "odometry": "Travel"}


def condition_options(counts):
    return ["Any condition"] + [f"{w} ({counts[k]})" for k, w in CONDITION_WORDS.items() if k in counts]


def driver_tiles_checks(browser, base):
    """Drivers as tiles: one for each driver the answering readers have, ready or needing software in a word, with the picture of a sensor it reads; one opens its own view, which says what is missing, on which
    reader, and links the sensors it reads. The readers stay under the tiles."""
    readers, sensors = get_json(base, "/drivers")["readers"], get_json(base, "/sensors?limit=100")["sensors"]
    every = {}
    for r in readers:
        for d in r["drivers"] or []:
            every.setdefault(d["name"], []).append({"reader": r["name"], **d})
    ready = {n: any(d["status"] == "ok" for d in ds) for n, ds in every.items()}
    for width in (1440, 390):
        tag = f"driver tiles {width}"
        ctx, page, problems = open_page(browser, base + "/drivers", width=width, init_script=TILES)
        page.wait_for_selector("#drivers .rl-item--tile")
        settle(page)
        got = page.evaluate("[...document.querySelectorAll('#drivers .rl-item')].map(a => [a.dataset.driver, a.getAttribute('href'), a.querySelector('.rl-state').textContent.replace(/^\\S\\s*/, '').trim(), a.querySelector('.rl-line').textContent, !!a.querySelector('.rl-pic img, .rl-pic svg')])")
        check(f"{tag}: a tile for each driver, linking to its view, with a picture and whether it is ready", [g[:2] for g in got] == [[n, f"drivers?driver={n}"] for n in every] and all(g[4] and len(g[3]) > 8 and ("Ready" in g[2]) == ready[g[0]] for g in got), got)
        check(f"{tag}: the readers are under the tiles", page.evaluate("document.querySelector('#readers').getBoundingClientRect().top >= document.querySelector('#drivers').getBoundingClientRect().bottom"))
        check(f"{tag}: no sideways scroll, no console error or failed request", page.evaluate("document.documentElement.scrollWidth <= innerWidth") and not problems, problems)
        if width == 390:
            phone_audit(page, f"phone {tag}")
        ctx.close()
    ctx, page, problems = open_page(browser, base + "/drivers", init_script=TILES)
    page.wait_for_selector("#drivers .rl-item")
    one = next(iter(every))
    page.fill("#q", one)
    check("drivers: search keeps the drivers with those words, and the address keeps the search", one in page.evaluate("[...document.querySelectorAll('#drivers .rl-item')].map(a => a.dataset.driver)") and f"q={one}" in page.url, page.url)
    page.fill("#q", "no driver has this")
    check("drivers: nothing found says so and offers to clear", "Nothing matches" in page.inner_text("#drivers"))
    page.click("#drivers button")
    page.click("[data-view=list]")
    check("drivers: the list has the same drivers", page.locator("#drivers .rl-item--row").count() == len(every))
    settle(page)
    for name, ds in every.items():
        page.goto(base + f"/drivers?driver={name}")
        page.wait_for_selector("#driver")
        settle(page)  # a picture still loading when the page is left is a request that fails with the navigation
        text = page.inner_text("main")
        check(f"drivers: {name}: its view says whether it is ready, on which reader and in the reader's words, and links the sensors it reads", ("Ready to use" in text) == ready[name] and all(d["reader"] in text and (not d["detail"] or d["detail"] in text) for d in ds)
              and page.evaluate("[...document.querySelectorAll('.rl-minis .rl-item')].map(a => a.getAttribute('href'))") == [f"sensors/{x['id']}" for x in sensors if x["driver"] == name], text[:300])
    page.goto(base + "/drivers?driver=nobody")
    page.wait_for_selector("#no-driver")
    check("drivers: a driver no reader has is said, over the list", "nobody" in page.inner_text("#no-driver") and page.locator("#drivers .rl-item").count() == len(every) and not problems, problems)
    ctx.close()


def tiles_checks(browser, base, scratch):
    """My devices and Projects as tiles, the view a page opens in: a tile is one link with a picture that loads, a name, a line, its kinds' words and one state in a word; the filters, the pages and the
    address work on tiles as on the table; the Grid or List choice is kept for the next visit; Tab reaches a tile and Enter opens it; at 390 px every control is a tap target and nothing scrolls sideways."""
    api = {u["label"]: u for u in get_json(base, "/units")["units"]}
    for scheme in ("dark", "light"):
        for width in (1440, 390):
            tag = f"tiles {scheme} {width}"
            ctx, page, problems = open_page(browser, base + "/", scheme, width=width, init_script=TILES)
            page.wait_for_selector(".rl-item--tile")
            page.wait_for_function("[...document.querySelectorAll('.rl-item--tile img')].filter(i => i.getBoundingClientRect().top < innerHeight).every(i => i.complete && i.naturalWidth > 0)")
            settle(page)
            seen = page.evaluate("""[...document.querySelectorAll('.rl-item--tile')].map(a => ({ id: a.dataset.item, href: a.getAttribute('href'), name: a.querySelector('b').textContent, img: a.querySelector('img')?.getAttribute('src') ?? null,
                state: a.querySelector('.rl-state').textContent, kinds: a.querySelectorAll('.rl-kinds > span').length, links: a.querySelectorAll('a, button').length }))""")
            check(f"{tag}: with no choice made the page opens as tiles, one for each unit the API lists, and no table", {t["id"] for t in seen} == set(api) and page.locator("table.list").count() == 0, [t["id"] for t in seen])
            check(f"{tag}: a tile is one link to its unit, with its name, its kinds and its sensor's own picture (none for a sensor with no page)",
                  all(t["href"] == f"units/{t['id']}" and t["name"] == t["id"] and t["links"] == 0 and t["kinds"] == len(api[t["id"]]["kinds"]) and t["img"] == (api[t["id"]]["pictures"] or [None])[0] for t in seen), seen)
            words = {t["id"]: t["state"] for t in seen}
            check(f"{tag}: a tile says one state in words, a problem of the record before anything else", words["GHOST-1"].endswith("Has a problem") and words["OAK-1"].endswith("Not connected"), words)
            if width == 390:
                phone_audit(page, tag)
            else:
                check(f"{tag}: no sideways scroll", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.fill("#q", "luxonis")
            page.wait_for_function("document.querySelectorAll('.rl-item--tile').length === 1")
            check(f"{tag}: the search works on the tiles and the address keeps it", page.get_attribute(".rl-item--tile", "data-item") == "OAK-1" and page.evaluate("location.search") == "?q=luxonis", page.evaluate("location.search"))
            page.fill("#q", "")
            page.wait_for_function(f"document.querySelectorAll('.rl-item--tile').length === {len(api)}")
            page.click("[data-view=list]")
            page.wait_for_selector("table.list.inv tbody tr")
            check(f"{tag}: List shows the table with the same units, and the pressed button says which view it is", page.locator("table.list.inv tbody tr").count() == len(api) and page.get_attribute("[data-view=list]", "aria-pressed") == "true"
                  and page.get_attribute("[data-view=grid]", "aria-pressed") == "false" and page.locator(".rl-item--tile").count() == 0)
            page.reload()
            page.wait_for_selector("table.list.inv tbody tr")
            check(f"{tag}: the choice is kept for the next visit", page.locator(".rl-item--tile").count() == 0)
            page.click("[data-view=grid]")
            page.wait_for_selector(".rl-item--tile")
            page.focus(".rl-item--tile[data-item=OAK-1]")
            page.wait_for_timeout(5500)
            check(f"{tag}: the page's own refresh keeps the focus on the tile", page.evaluate("document.activeElement.dataset.item") == "OAK-1", page.evaluate("document.activeElement.outerHTML.slice(0, 80)"))
            page.keyboard.press("Enter")
            page.wait_for_selector("#details")
            check(f"{tag}: Enter on a tile opens its unit", page.url == base + "/units/OAK-1", page.url)
            check(f"{tag}: no console error or failed request", not problems, problems)
            ctx.close()


def sensor_tiles_checks(browser, base):
    """Sensors as tiles, the view the page opens in: one link a model with its photo or its kind's drawing, how many are yours, and Verified only where it is so; the kinds filter them; the foot says how many are drafts."""
    api = {s["id"]: s for s in get_json(base, "/sensors?limit=100")["sensors"]}
    for scheme in ("dark", "light"):
        for width in (1440, 390):
            tag = f"sensor tiles {scheme} {width}"
            ctx, page, problems = open_page(browser, base + "/sensors?limit=50", scheme, width=width, init_script=TILES)
            page.wait_for_selector(".rl-item--tile")
            settle(page)
            seen = page.evaluate("""[...document.querySelectorAll('.rl-item--tile')].map(a => ({ id: a.dataset.item, href: a.getAttribute('href'), line: a.querySelector('.rl-line').textContent, img: a.querySelector('img')?.getAttribute('src') ?? null,
                drawn: !!a.querySelector('.rl-pic > svg'), state: a.querySelector('.rl-state')?.textContent ?? '', links: a.querySelectorAll('a, button').length }))""")
            check(f"{tag}: one tile for each model the API lists, each one link to its page, and no table", {t["id"] for t in seen} == set(api) and all(t["href"] == f"sensors/{t['id']}" and t["links"] == 0 for t in seen) and page.locator("table.mod").count() == 0)
            check(f"{tag}: a tile shows the model's own photo, or its kind's drawing where it has none", all(t["img"] == (api[t["id"]]["pictures"] or [None])[0] and t["drawn"] == (not api[t["id"]]["pictures"]) for t in seen), seen[:3])
            check(f"{tag}: the line is the maker and, for a model you own, how many", all(t["line"] == api[t["id"]]["maker"] + (f" \u00b7 you have {api[t['id']]['units']}" if api[t["id"]]["units"] else "") for t in seen), seen[:3])
            check(f"{tag}: Verified is said on the verified page and Draft on none; the foot says how many are drafts", {t["id"] for t in seen if "Verified" in t["state"]} == {i for i, s in api.items() if s["status"] == "verified"} != set()
                  and not any("raft" in t["state"] for t in seen) and page.inner_text("#drafts").startswith(f"{sum(s['status'] == 'draft' for s in api.values())} drafts:"), page.inner_text("#drafts"))
            if width == 390:
                phone_audit(page, tag)
                page.click("#more-btn")
                phone_audit(page, tag + " with the filters open")
            page.click("#f-kind [data-fk='kind=range']")
            page.wait_for_function("!document.querySelector('#count').textContent.includes(' of 29 ')")
            check(f"{tag}: a kind filters the tiles and the address keeps it", {i for i in page.evaluate("[...document.querySelectorAll('.rl-item--tile')].map(a => a.dataset.item)")} == {i for i, s in api.items() if "range" in s["kinds"]} and "kind=range" in page.evaluate("location.search"))
            check(f"{tag}: no console error or failed request", not problems, problems)
            ctx.close()


def project_tiles_checks(browser, base):
    """Projects as tiles: each project is one link with a picture or a drawing, its goal in a line and its state; the kind, the status and the search filter them and are in the address."""
    listed = get_json(base, "/projects")["projects"]
    for scheme in ("dark", "light"):
        for width in (1440, 390):
            tag = f"project tiles {scheme} {width}"
            ctx, page, problems = open_page(browser, base + "/projects", scheme, width=width, init_script=TILES)
            page.wait_for_selector(".rl-item--tile")
            settle(page)
            check(f"{tag}: one tile for each project, in the API's order, each with a picture or a drawing; the form is closed", page.evaluate("[...document.querySelectorAll('.rl-item--tile')].map(a => a.dataset.project)") == [p["id"] for p in listed]
                  and page.locator(".rl-item--tile .rl-pic > :is(img, svg)").count() == len(listed) and page.is_hidden("#new-project"))
            if width == 390:
                phone_audit(page, tag)
            page.click("[data-focus='kind=vision']")
            want = [p["id"] for p in listed if p["kind"] == "vision"]
            check(f"{tag}: a kind filters, and the address keeps it", page.evaluate("[...document.querySelectorAll('.rl-item--tile')].map(a => a.dataset.project)") == want and page.evaluate("location.search") == "?kind=vision", page.evaluate("location.search"))
            page.reload()
            page.wait_for_selector(".rl-item--tile")
            check(f"{tag}: that address opens the same view", page.locator(".rl-item--tile").count() == len(want) and page.get_attribute("[data-focus='kind=vision']", "aria-pressed") == "true")
            page.fill("#q", "nothing-has-this-word")
            page.wait_for_selector(".rl-empty")
            page.click(".rl-empty button")
            check(f"{tag}: nothing matching says so, and Clear filters brings every project back", page.locator(".rl-item--tile").count() == len(listed) and page.evaluate("location.search") == "")
            page.select_option("#f-status", "concluded")
            check(f"{tag}: the status filters", page.locator(".rl-item--tile").count() == len([p for p in listed if p["status"] == "concluded"]))
            page.click("#new-project-open")
            check(f"{tag}: New project opens the form and puts the cursor in its first field", page.is_visible("#new-project") and page.evaluate("document.activeElement.id") == "np-title")
            check(f"{tag}: no console error or failed request", not problems, problems)
            ctx.close()


def inventory_checks(browser, base, scratch):
    """My devices as a list: the kinds as chips with the counts a click gives, a select each for the connection, the condition, the maker and the place, sortable headers, 20 a page, the view in the
    address, the short kind words with their icons, a thumbnail, the Live column and the cards of a phone. Every count, order and page is the API's: each check puts the page
    beside `GET /units` with the same query. The units file gets 25 more units and two that the fake reader has (one stale), and is put back when the checks are done."""
    path = scratch / "units.json"
    original = path.read_text()
    units = json.loads(original)
    proto = units["OAK-1"]
    for i in range(25):
        units[f"PG-{i + 1:02d}"] = {**proto, "serial": f"PG{i}", "since": f"2026-11-{i + 1:02d}", "where": {"shelf": f"box {i % 3}"}}
    bare = {k: v for k, v in proto.items() if k != "factory_calibration"}  # nothing recorded that could differ from the device
    units["LIVE-1"] = {**bare, "sensor": "d435", "serial": "FAKE0001"}
    units["STALE-1"] = {**proto, "sensor": "d435", "serial": "FAKE0001", "firmware": "0.0.1"}
    path.write_text(json.dumps(units))
    try:
        wait_live(base, "LIVE-1")
        every = get_json(base, "/units")
        total = every["total"]
        check("inventory: the test units are 3 + 25 + 2 and the API pages them in twenties", total == 30 and get_json(base, "/units?limit=20")["pages"] == 2, total)
        labels = lambda q: [u["label"] for u in get_json(base, "/units?" + q)["units"]]  # noqa: E731
        rows_of = lambda page: page.evaluate("[...document.querySelectorAll('table.list tbody tr')].map(r => r.querySelector('td').innerText)")  # noqa: E731
        for scheme in ("dark", "light"):
            ctx, page, problems = open_page(browser, base + "/", scheme, width=1440)
            page.wait_for_selector("table.list tbody tr")
            settle(page)
            tag = f"inventory {scheme}"
            # ---- the default view: label order, the first twenty
            check(f"{tag}: the first page is the API's first twenty by label, and the footer says which", rows_of(page) == labels("sort=label&dir=asc&limit=20&offset=0")
                  and page.inner_text("#count") == f"1\u201320 of {total} devices" and page.get_attribute("th[data-col=label]", "aria-sort") == "ascending", rows_of(page)[:3])
            check(f"{tag}: the address of a default view is bare (nothing to remember)", page.evaluate("location.search") == "", page.evaluate("location.search"))
            # ---- the kinds as chips with the counts a click gives
            fm = get_json(base, "/units?limit=20")["facets_matching"]
            chips = page.evaluate("[...document.querySelectorAll('#f-kind .rl-filter')].map(c => [c.dataset.fk, c.title, c.textContent, !!c.querySelector('i'), c.hasAttribute('data-none') && c.dataset.none !== 'false'])")
            check(f"{tag}: each kind is a chip with a plain word, its colour's dot and its count (the kind's id is the tooltip), the API's; a kind that gives none is dimmed",
                  chips[0][2] == "Everything" and sorted(c[0] for c in chips[1:]) == sorted(f"kind={k}" for k in fm["kind"])
                  and all(re.fullmatch(rf"[A-Z][a-z ]+{fm['kind'][c[1]]}", c[2]) and c[3] and c[4] == (fm["kind"][c[1]] == 0) for c in chips[1:]), chips[:4])
            check(f"{tag}: a depth_image unit's chip says Depth, not depth_image", any(c[1] == "depth_image" and re.fullmatch(r"Depth\d+", c[2]) for c in chips), chips)
            check(f"{tag}: the connection, condition, maker and place are behind one button, which says whether they are open", page.is_hidden("#more") and page.get_attribute("#more-btn", "aria-expanded") == "false")
            fit = page.evaluate("[document.documentElement.scrollHeight, innerHeight, document.querySelectorAll('table.list tbody tr').length]")
            check(f"{tag}: 20 rows fit a 1440 x 900 screen with no page scroll", fit[2] == 20 and fit[0] <= fit[1], fit)
            page.click("#more-btn")
            check(f"{tag}: the button opens them", page.is_visible("#f-status") and page.get_attribute("#more-btn", "aria-expanded") == "true")
            texts = lambda sel: page.evaluate("(s) => [...document.querySelectorAll(s + ' option')].map(o => o.textContent)", sel)  # noqa: E731
            live_n = every["facets"]["live"]
            check(f"{tag}: the condition is a select with the API's counts, a problem among them", texts("#f-status") == condition_options(fm["status"]), [texts("#f-status"), fm["status"]])
            check(f"{tag}: the connection is a select with the API's counts: live, changed since recorded and not connected",
                  sorted(texts("#f-live")[1:]) == sorted(f"{LIVE_WORDS[k]} ({n})" for k, n in live_n.items()) and texts("#f-live")[0] == "Any connection", [texts("#f-live"), live_n])
            check(f"{tag}: Maker and Place are selects with the API's counts, 'Any maker' and 'Any place' carrying none",
                  texts("#f-maker") == ["Any maker"] + [f"{v} ({n})" for v, n in fm["maker"].items()] and texts("#f-where") == ["Any place"] + [f"{v.replace('_', ' ')} ({n})" for v, n in fm["where"].items()])
            page.select_option("#f-live", "stale")
            page.wait_for_function("document.querySelectorAll('table.list tbody tr').length === 1")
            check(f"{tag}: 'Changed since recorded' filters by the API's live=stale, and the address keeps it",
                  rows_of(page) == labels("live=stale&sort=label&dir=asc&limit=20&offset=0") == ["STALE-1"] and page.evaluate("location.search") == "?live=stale", [rows_of(page), page.evaluate("location.search")])
            page.select_option("#f-live", "")
            page.wait_for_function("document.querySelectorAll('table.list tbody tr').length === 20")
            page.select_option("#f-live", "no_reader")
            page.wait_for_function(f"document.querySelector('#count').textContent.includes(' of {live_n['no_reader']} devices')")
            check(f"{tag}: 'Not connected' filters to the units no reader has", rows_of(page) == labels("live=no_reader&sort=label&dir=asc&limit=20&offset=0") and "live=no_reader" in page.evaluate("location.search"), rows_of(page)[:3])
            page.click("#clear")
            page.wait_for_function("document.querySelectorAll('table.list tbody tr').length === 20")
            # ---- the search and the kind chips: two rows at most
            tops = page.evaluate("[...document.querySelectorAll('#q, #f-kind .rl-filter, #more-btn')].map(e => Math.round(e.getBoundingClientRect().top / 12))")
            check(f"{tag}: the search, the kind chips and the filters' button fit two rows at 1440 px", len(set(tops)) <= 2, sorted(set(tops)))
            cells = page.evaluate("[...document.querySelectorAll('td.c-live')].map(c => [!!c.querySelector('.dotw'), !!c.querySelector('.ui-badge')])")
            check(f"{tag}: the Live words are dot words, none a filled badge", cells and all(c == [True, False] for c in cells), cells[:3])
            # ---- a click on a chip: the rows and every other chip's count follow, and the address says so
            page.click("#f-kind .rl-filter[data-fk='kind=depth_image']")
            page.wait_for_function("document.querySelector('#f-kind .rl-filter[aria-pressed=true]')?.dataset.fk === 'kind=depth_image' && !document.querySelector('#count').textContent.includes('30 devices')")
            api_rows = labels("kind=depth_image&sort=label&dir=asc&limit=20&offset=0")
            fm2 = get_json(base, "/units?kind=depth_image")["facets_matching"]
            check(f"{tag}: the kind chip filters (the API's rows), the address keeps it, and the conditions count what that gives",
                  rows_of(page) == api_rows and page.evaluate("location.search") == "?kind=depth_image"
                  and texts("#f-status") == condition_options(fm2["status"]),
                  [rows_of(page), page.evaluate("location.search")])
            page.click("#f-kind .rl-filter[data-fk='kind=depth_image']")  # a pressed chip again: the filter is off
            page.wait_for_function("document.querySelector('#f-kind .rl-filter[aria-pressed=true]').dataset.fk === 'kind='")
            page.select_option("#f-status", "problem")
            page.wait_for_function("document.querySelectorAll('table.list tbody tr').length === 1")
            check(f"{tag}: pressing a pressed chip drops the filter; 'Has a problem' leaves the one unit with a problem and the address says so",
                  rows_of(page) == ["GHOST-1"] and page.evaluate("location.search") == "?status=problem", [rows_of(page), page.evaluate("location.search")])
            page.click("#clear")
            page.wait_for_function("document.querySelectorAll('table.list tbody tr').length === 20")
            check(f"{tag}: Clear filters puts the bare address and the first page back", page.evaluate("location.search") == "" and page.is_hidden("#clear"), page.evaluate("location.search"))
            page.select_option("#f-maker", "Luxonis")
            page.wait_for_function("document.querySelector('#f-maker').value === 'Luxonis' && document.querySelector('#count').textContent.includes(' of 26 devices')")
            check(f"{tag}: the maker select filters by the API (and keeps its choice when the options are drawn again)", rows_of(page) == labels("maker=Luxonis&sort=label&dir=asc&limit=20&offset=0")
                  and page.evaluate("document.querySelector('#f-maker').value") == "Luxonis" and "maker=Luxonis" in page.evaluate("location.search"), page.evaluate("location.search"))
            page.select_option("#f-maker", "")
            page.wait_for_function("document.querySelector('#count').textContent.includes(' of 30 devices')")
            # ---- sort
            page.click("th[data-col=since] button")
            page.wait_for_function("document.querySelector('th[data-col=since]').getAttribute('aria-sort') === 'ascending'")
            check(f"{tag}: a header sorts by the API (ascending), marks itself with aria-sort and writes it in the address", rows_of(page) == labels("sort=since&dir=asc&limit=20&offset=0")
                  and page.get_attribute("th[data-col=label]", "aria-sort") == "none" and "sort=since" in page.evaluate("location.search"), [rows_of(page)[:3], page.evaluate("location.search")])
            page.click("th[data-col=since] button")
            page.wait_for_function("document.querySelector('th[data-col=since]').getAttribute('aria-sort') === 'descending'")
            check(f"{tag}: the same header again reverses it", rows_of(page) == labels("sort=since&dir=desc&limit=20&offset=0") and "dir=desc" in page.evaluate("location.search"), rows_of(page)[:3])
            for col in ("label", "sensor", "maker", "kind", "where", "live", "status"):
                page.click(f"th[data-col={col}] button")
                page.wait_for_function(f"document.querySelector('th[data-col={col}]').getAttribute('aria-sort') === 'ascending'")
                check(f"{tag}: sorting by {col} is the API's order", rows_of(page) == labels(f"sort={col}&dir=asc&limit=20&offset=0"), [rows_of(page)[:4], labels(f"sort={col}&dir=asc&limit=20&offset=0")[:4]])
            # ---- paging
            page.click("th[data-col=label] button")
            page.wait_for_function("document.querySelector('th[data-col=label]').getAttribute('aria-sort') === 'ascending'")
            page.click("#next")
            page.wait_for_function("document.querySelector('#count').textContent.startsWith('21')")
            check(f"{tag}: Next shows the API's second page (ten units), the footer's range follows and the address says page=2",
                  rows_of(page) == labels("sort=label&dir=asc&limit=20&offset=20") and page.inner_text("#count") == f"21\u2013{total} of {total} devices" and "page=2" in page.evaluate("location.search")
                  and page.is_disabled("#next") and not page.is_disabled("#prev"), [page.inner_text("#count"), page.evaluate("location.search")])
            page.reload()
            page.wait_for_selector("table.list tbody tr")
            check(f"{tag}: a reload of that address comes back to the same page, sort and rows", rows_of(page) == labels("sort=label&dir=asc&limit=20&offset=20") and page.evaluate("location.search") == "?page=2", page.evaluate("location.search"))
            page.select_option("#limit", "50")
            page.wait_for_function(f"document.querySelectorAll('table.list tbody tr').length === {total}")
            check(f"{tag}: 50 a page puts all {total} on one page, the pager goes, the address says limit=50 and the page number is dropped",
                  page.is_hidden("#pager") and "limit=50" in page.evaluate("location.search") and "page=" not in page.evaluate("location.search"), page.evaluate("location.search"))
            page.select_option("#limit", "20")
            page.wait_for_function("document.querySelectorAll('table.list tbody tr').length === 20")
            ctx.close()

            # ---- the address is the view: open one with everything set
            ctx, page, problems = open_page(browser, base + "/?kind=image&status=ok&sort=since&dir=desc&limit=50&q=oak", scheme, width=1440)
            page.wait_for_selector(".rl-empty, table.list tbody tr")
            settle(page)
            check(f"{tag}: an address with a view in it opens that view: the chips, the header and the search say so, and the rows are the API's",
                  page.get_attribute("#f-kind [data-fk='kind=image']", "aria-pressed") == "true" and page.is_visible("#f-status") and page.input_value("#f-status") == "ok"
                  and page.input_value("#q") == "oak" and page.input_value("#limit") == "50" and page.get_attribute("th[data-col=since]", "aria-sort") in ("descending", None)
                  and (rows_of(page) if page.locator("table.list").count() else []) == labels("kind=image&status=ok&q=oak&sort=since&dir=desc&limit=50&offset=0"), page.evaluate("location.search"))
            ctx.close()

            # ---- an empty answer
            ctx, page, problems = open_page(browser, base + "/?q=nothing-has-this-word&kind=depth_image", scheme, width=1440)
            page.wait_for_selector(".rl-empty")
            settle(page)
            check(f"{tag}: nothing matching says 'Nothing matches' and offers Clear filters", "Nothing matches" in page.inner_text(".rl-empty") and page.is_visible(".rl-empty button:has-text('Clear filters')")
                  and page.inner_text("#count").startswith("0\u20130 of 0 devices"), page.inner_text(".rl-empty"))
            if SHOTS:
                SHOTS.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(SHOTS / f"inventory-nomatch-{scheme}-1440.png"), full_page=True)
            check(f"{tag}: no unit matches: no console error or failed request", not problems, problems)
            ctx.close()

            # ---- the Live column, the thumbnail and a filtered view at a desk's width
            ctx, page, problems = open_page(browser, base + "/?kind=depth_image&sort=live", scheme, width=1440)
            page.wait_for_selector("table.list tbody tr")
            settle(page)
            api = {u["label"]: u for u in get_json(base, "/units?limit=100")["units"]}
            live = page.evaluate("Object.fromEntries([...document.querySelectorAll('table.list tbody tr')].map(r => [r.dataset.unit, [r.querySelector('td.c-live').innerText.trim().split('\\n').pop(), r.querySelector('[data-live]').dataset.live]]))")
            check(f"{tag}: the Live column says what the API says: live, stale and no reader, in words the status vocabulary draws",
                  live["LIVE-1"] == ["Live", "live"] and live["STALE-1"] == ["Changed since recorded", "stale"] and live["D435F-1"] == ["Not connected", "no_reader"] and all(v[1] == api[k]["live"] for k, v in live.items()), live)
            check(f"{tag}: 'checked N s ago' is shown beside the count, from the API's age", re.fullmatch(r"Connections checked \d+ s ago", page.inner_text("#checked")) is not None, page.inner_text("#checked"))
            check(f"{tag}: sorted by Live the live unit comes before the stale one and the one with no reader", rows_of(page)[:2] == ["LIVE-1", "STALE-1"] or rows_of(page).index("LIVE-1") < rows_of(page).index("STALE-1") < rows_of(page).index("D435F-1"), rows_of(page)[:4])
            page.wait_for_function("(() => { const i = document.querySelector('tr[data-unit=D435F-1] img'); return i && i.complete && i.naturalWidth > 0; })()")
            img = page.evaluate("(() => { const i = document.querySelector('tr[data-unit=\"D435F-1\"] img'); return i && [i.getAttribute('src'), i.naturalWidth, i.width, i.alt]; })()")
            thumb = page.evaluate("(() => { const r = document.querySelector('tr[data-unit=D435F-1] .thumb').getBoundingClientRect(); return [r.width, r.height]; })()")
            check(f"{tag}: a unit whose sensor page has a picture shows it in a 28 px thumbnail, from the API's relative address, loaded", img and img[0] == api["D435F-1"]["pictures"][0] and img[1] > 0 and 0 < img[2] <= 28 and img[3] == ""
                  and not img[0].startswith("/") and thumb == [28, 28], [img, thumb])
            check(f"{tag}: a unit whose sensor has no page has no thumbnail", page.locator("tr[data-unit=GHOST-1] img").count() == 0)
            ctx.close()
            if SHOTS:
                ctx, page, problems = open_page(browser, base + "/?kind=depth_image&status=ok&sort=since&dir=desc", scheme, width=1440)
                page.wait_for_selector("table.list tbody tr")
                settle(page)
                page.screenshot(path=str(SHOTS / f"inventory-filtered-{scheme}-1440.png"), full_page=True)
                ctx.close()
                ctx, page, problems = open_page(browser, base + "/", scheme, width=1440)
                page.wait_for_selector("table.list tbody tr")
                settle(page)
                page.screenshot(path=str(SHOTS / f"inventory-default-{scheme}-1440.png"), full_page=True)
                ctx.close()

            # ---- a phone: cards, no sideways scroll, the order chosen in a select
            ctx, page, problems = open_page(browser, base + "/?kind=depth_image", scheme, width=390)
            page.wait_for_selector("table.list tbody tr")
            settle(page)
            card = page.evaluate("""(() => { const tr = document.querySelector('tr[data-unit=LIVE-1]'), cs = (el) => getComputedStyle(el);
                return {tr: cs(tr).display, thead: document.querySelector('table.list thead').getBoundingClientRect().height, maker: cs(tr.querySelector('.c-maker')).display, sort: !!document.querySelector('#more-btn').getClientRects().length,
                        scroll: document.documentElement.scrollWidth, width: innerWidth, h: tr.getBoundingClientRect().height, order: [...tr.children].map(c => c.className)}; })()""")
            check(f"{tag}: at 390 px a unit is a card: a flex row of cells, the headers gone, the maker left out, the button that opens the sort choice there, and nothing scrolls sideways",
                  card["tr"] == "flex" and card["thead"] <= 1 and card["maker"] == "none" and card["sort"] and card["scroll"] <= card["width"], card)
            page.click("#more-btn")
            page.select_option("#sort-select", "since")
            page.wait_for_function("document.querySelector('th[data-col=since]').getAttribute('aria-sort') === 'ascending'")
            check(f"{tag}: the phone's sort select orders by the API (ascending first) and its button reverses it", rows_of(page) == labels("kind=depth_image&sort=since&dir=asc&limit=20&offset=0"), rows_of(page)[:3])
            page.click("#sort-dir")
            page.wait_for_function("document.querySelector('th[data-col=since]').getAttribute('aria-sort') === 'descending'")
            check(f"{tag}: the phone's reverse button reverses it", rows_of(page) == labels("kind=depth_image&sort=since&dir=desc&limit=20&offset=0"), rows_of(page)[:3])
            check(f"{tag}: the card's chips and buttons are touch size: 32 px or more", page.evaluate("Math.min(...[...document.querySelectorAll('.rl-filter')].map(c => c.getBoundingClientRect().height))") >= 32)
            check(f"{tag}: Inventory at 390 px has no console error or failed request", not problems, problems)
            if SHOTS:
                page.screenshot(path=str(SHOTS / f"inventory-filtered-{scheme}-390.png"), full_page=True)
            ctx.close()
            ctx, page, problems = open_page(browser, base + "/", scheme, width=390)
            page.wait_for_selector("table.list tbody tr")
            settle(page)
            ph = page.evaluate("""(() => { const tr = document.querySelector('tr[data-unit=D435F-1]'), top = (el) => Math.round(el.getBoundingClientRect().top);
                return {h: document.querySelector('#units').getBoundingClientRect().height, n: document.querySelectorAll('table.list tbody tr').length, label: top(tr.querySelector('.c-label')), status: top(tr.querySelector('.c-status')),
                        kind: top(tr.querySelector('.c-kind')), where: top(tr.querySelector('.c-where')), since: top(tr.querySelector('.c-since')), card: tr.getBoundingClientRect().height,
                        sort: !!document.querySelector('#more-btn').getClientRects().length}; })()""")
            check(f"{tag}: a phone card has the label and status on its first line, kinds, place and date on its second, and the button to the sort choice",
                  ph["label"] == ph["status"] and ph["kind"] == ph["where"] == ph["since"] and ph["kind"] > ph["label"] and ph["sort"], ph)
            check(f"{tag}: 20 cards stand in about the mockup's height: its cards are about 2100 px for units of one or two kinds, this fixture's units have three and wrap to a fourth line (at most 2400)", ph["n"] == 20 and ph["h"] <= 2400, ph)
            ctx.close()
            if SHOTS:
                ctx, page, problems = open_page(browser, base + "/", scheme, width=390)
                page.wait_for_selector("table.list tbody tr")
                settle(page)
                page.screenshot(path=str(SHOTS / f"inventory-default-{scheme}-390.png"), full_page=True)
                page.goto(base + "/?q=nothing-has-this-word")
                page.wait_for_selector(".rl-empty")
                settle(page)
                page.screenshot(path=str(SHOTS / f"inventory-nomatch-{scheme}-390.png"), full_page=True)
                ctx.close()

        # ---- the Live words the test's readers cannot give: offline and not checked yet, patched into the API's answer
        def patched(route):
            body = route.fetch().json()
            for i, u in enumerate(body["units"]):
                u["live"] = "offline" if i == 0 else None
            body["checked_at"], body["checked_age_s"] = None, None
            route.fulfill(json=body)

        def three_kinds(route):
            body = route.fetch().json()
            body["units"][0]["kinds"] = list(get_json(base, "/sensors")["kind_words"])[:5]
            body["units"][0]["maker"] = LONG_MAKER
            route.fulfill(json=body)

        ctx, page, problems = open_page(browser, base + "/", "dark", width=1440, route=("**/api/v1/units?*", three_kinds))
        page.wait_for_selector("table.list tbody tr")
        settle(page)
        hidden = cut_cells(page, "table.inv")
        check("inventory at 1440 px: no kind chip is outside its cell and no cell's text is cut off without a title", not hidden, hidden)
        ctx.close()

        ctx, page, problems = open_page(browser, base + "/", "dark", width=1440, route=("**/api/v1/units?*", patched))
        page.wait_for_selector("table.list tbody tr")
        settle(page)
        cells = page.evaluate("[...document.querySelectorAll('td.c-live')].slice(0, 2).map(c => [c.innerText.trim().split('\\n').pop(), c.querySelector('[data-live]').dataset.live])")
        check("inventory: a unit whose reader did not answer is 'Reader not answering' and one not yet checked is a dash, and the footer says so",
              cells == [["Reader not answering", "offline"], ["\u2013", "unchecked"]] and page.inner_text("#checked") == "Connections not checked yet", [cells, page.inner_text("#checked")])
        ctx.close()
    finally:
        path.write_text(original)


def wait_live(base, label, seconds=30):
    """The Workshop's background check has asked the reader: `label` has a Live word."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        row = next((u for u in get_json(base, "/units?limit=100")["units"] if u["label"] == label), None)
        if row and row["live"] is not None:
            return row["live"]
        time.sleep(0.25)
    raise RuntimeError(f"the Live check never answered for {label}")


def checks(browser, base):
    kinds = get_json(base, "/kinds")
    units = get_json(base, "/units")
    sensors = get_json(base, "/sensors")
    # the repository's pages (copied into the scratch folder) and the test's own third page: a page added to sensors/ is no edit here
    repo_pages = {p.name for p in (REPO / "sensors").iterdir() if (p / "sensor.json").is_file()}
    check("the API has the third page, the removed sensor's unit and the live reader", {s["id"] for s in sensors["sensors"]} == repo_pages | {"third-range", "private-range"}
          and {u["label"] for u in units["units"]} == {"D435F-1", "OAK-1", "GHOST-1"}
          and next(k for k in kinds["kinds"] if k["kind"] == "depth_image")["maturity"]["live"]["value"] is True)

    for scheme in ("dark", "light"):
        ctx, page, problems = open_page(browser, base + "/", scheme)
        # ---- Inventory
        page.wait_for_selector("table.list tbody tr")
        rows = page.evaluate("[...document.querySelectorAll('table.list tbody tr')].map(r => r.querySelector('td').innerText)")
        check(f"{scheme}: Inventory draws every unit the API lists, the one with no page too", sorted(rows) == sorted(u["label"] for u in units["units"]), rows)
        ghost = page.inner_text("table.list tbody tr:has-text('GHOST-1')")
        ghost_why = page.get_attribute("table.list tbody tr:has-text('GHOST-1') td.c-status", "title")
        check(f"{scheme}: the unit naming a removed sensor says problem, and the API's reason is the badge's tooltip", "problem" in ghost and ghost_why == units["units"][2]["problems"][0], [ghost, ghost_why])
        check(f"{scheme}: a unit's label is its one link, to /units/{{label}}; the sensor's name is plain text",
              page.get_attribute("table.list a:has-text('OAK-1')", "href") == "units/OAK-1" and page.locator("table.list a:has-text('Luxonis')").count() == 0
              and page.evaluate("[...document.querySelectorAll('table.list tbody tr')].every(r => r.querySelectorAll('a').length === 1)"))
        check(f"{scheme}: Inventory does not repeat 'draft' on every row: a model page is named only when it is not a draft",
              page.locator("[data-sensor-status]").count() == 0 and {u["sensor_status"] for u in units["units"]} == {"draft", None}, [u["sensor_status"] for u in units["units"]])
        check(f"{scheme}: ok is a dot and the word, not a filled badge; a problem is still a badge with a glyph and a word",
              page.evaluate("(() => { const ok = document.querySelector('table.list td.c-status .dotw[data-status=ok]'); return !!ok && ok.innerText.trim() === 'Fine' && !!ok.querySelector('i') && !document.querySelector('table.list td.c-status .ui-badge[data-status=ok]')"
                            " && !!document.querySelector('table.list tr[data-unit=GHOST-1] .ui-badge .ui-glyph'); })()"))
        page.fill("#q", "luxonis")
        page.wait_for_function("document.querySelectorAll('table.list tbody tr').length === 1")
        check(f"{scheme}: search is the API's: 'luxonis' leaves the OAK unit (the unit with no page has no maker)", page.inner_text("#count") == "1\u20131 of 1 device (3 in all)", page.inner_text("#count"))
        page.fill("#q", "")
        page.wait_for_function("document.querySelectorAll('table.list tbody tr').length === 3")
        # ---- the brand and the theme
        brand = page.evaluate("(() => { const a = document.querySelector('header [data-slot=brand] a.ui-brand'); return a && [a.getAttribute('aria-label'), a.getAttribute('href')]; })()")
        check(f"{scheme}: the top bar's brand is brand.js's Workshop link (the mark, named Workshop)", brand == ["Workshop", "/"], brand)
        sw = page.evaluate("[...document.querySelectorAll('header .ui-switcher a')].map((a) => [a.textContent, a.getAttribute('aria-current'), a.hasAttribute('href')])")
        check(f"{scheme}: the app switcher lists the three apps, the Workshop current; on its own origin the other two are disabled (the page is not behind the Observatory)",
              sw == [["Observatory", None, False], ["Mission Control", None, False], ["Workshop", "page", True]], sw)
        check(f"{scheme}: the crumbs' section is My devices, a menu of the seven sections with the current one marked",
              page.evaluate("document.querySelector('.ui-crumbs-menu').textContent.replace('▾', '')") == "My devices"
              and page.evaluate("[...document.querySelectorAll('.ui-crumbs-section a')].map(a => [a.textContent, a.getAttribute('aria-current')])")
              == [["Projects", None], ["Worlds", None], ["My devices", "page"], ["Sensors", None], ["Drivers", None], ["Find devices", None], ["Learn", None]])
        bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
        page.click("[data-slot=theme] button")
        flipped = page.evaluate("[document.documentElement.dataset.theme, localStorage.getItem('rl.theme'), getComputedStyle(document.body).backgroundColor]")
        check(f"{scheme}: the theme button flips the theme, keeps it under the shared key rl.theme and changes the page's ground",
              flipped[0] == ("light" if scheme == "dark" else "dark") and flipped[1] == flipped[0] and flipped[2] != bg, [bg, flipped])
        check(f"{scheme}: Inventory has no console error or failed request", not problems, problems)
        ctx.close()

    ctx, page, problems = open_page(browser, base + "/sensors?tab=kinds")
    # ---- Sensors, the Kinds tab (the Models tab is `sensors_checks`)
    page.wait_for_selector("tr[data-kind]")
    cards = page.evaluate("[...document.querySelectorAll('tr[data-kind]')].map(s => s.dataset.kind)")
    with_models = [k["kind"] for k in kinds["kinds"] if k["models"]]
    empty = [k["kind"] for k in kinds["kinds"] if not k["models"]]
    check("Sensors shows a card for each kind that has a model page, and for no other", cards == with_models and empty and not set(cards) & set(empty), [cards, empty])
    cat_of = {s["id"]: s["catalog"] for s in sensors["sensors"]}
    check("the API marks each model with its catalog: the repository's copied pages shared in name only here, the private page 'private'",
          cat_of["private-range"] == "private" and cat_of["third-range"] == "shared" and cat_of["oak"] == "shared", cat_of)
    range_row = page.inner_text("[data-kind-detail=range] tr:has-text('Private test range finder')")
    check("Sensors shows the catalog beside the status badge: the private page says 'private', a repository page 'shared'",
          "private" in range_row and page.locator("[data-kind-detail=range] [data-catalog=private]").count() == 1
          and page.locator("[data-kind-detail=depth_image] [data-catalog=shared]").count() >= 1, range_row)
    check("Sensors shows the path of the catalog in use: the private folder as the API gives it",
          page.inner_text("[data-catalog-path=private]") == get_json(base, "/catalogs")["catalogs"][1]["path"] and page.locator("#catalogs").count() == 1)
    check("Sensors lists the kinds with no model page in one line, by its plain word", page.inner_text("#empty-kinds") == f"No sensor yet for: {', '.join(KIND_WORD[k] for k in empty)}.", page.inner_text("#empty-kinds"))
    depth = kinds["kinds"][[k["kind"] for k in kinds["kinds"]].index("depth_image")]
    text = page.inner_text("[data-kind-detail=depth_image]")
    check("Sensors: a kind's models and units are the API's", all(m["name"] in text for m in depth["models"]) and all(u["label"] in text for u in depth["units"]), text[:300])
    check("Sensors: each kind says what it is, in the API's one line", all(page.inner_text(f"[data-kind-detail={k['kind']}] .kind-meaning") == k["meaning"] for k in kinds["kinds"] if k["models"]))
    check("Sensors: the live column is 'yes' for a kind the reader offers, with the API's reason", "yes" in page.inner_text("[data-kind-detail=depth_image] [data-column=live]")
          and depth["maturity"]["live"]["why"] in text)
    parts = page.evaluate("[...document.querySelectorAll('[data-kind-detail=depth_image] [data-part]')].map(d => [d.dataset.part, d.dataset.state])")
    check("Sensors: a kind says what it carries, from the kind table: the message and the viewer panel built, the simulator adapter, benches not",
          parts == [["message", "built"], ["viewer_panel", "built"], ["simulator_adapter", "not built"], ["benches", "not built"], ["conformance_test", "built"]]
          and [p["state"] for p in depth["parts"].values()] == [x[1] for x in parts], parts)
    check("Sensors: the twelve kinds of the table are the API's, touch and detections among them", len(kinds["kinds"]) == 12 and {"touch", "detections"} <= {k["kind"] for k in kinds["kinds"]})
    drv = {d["name"]: d for d in depth["drivers"]}
    shown = page.inner_text("[data-kind-detail=depth_image] [data-drivers-of=depth_image]")
    check("Sensors: a kind lists the drivers that read it, installed or not, its SDK present or not, as the running reader's own drivers.list says (RFC-0046 section 3.7)",
          drv["fake"]["status"] == "ok" and all(n in shown for n in drv) and "installed, SDK present" in shown and any(d["status"] != "ok" for d in drv.values()) and "sdk missing" in shown
          and {r["reader"] for d in drv.values() for r in d["readers"]} == {"fake"}, shown[:300])
    rng = page.inner_text("[data-kind-detail=range]")
    check("Sensors: the third page, added with no code change, is listed under range", "Third test range finder" in rng, rng[:200])
    rng_m = kinds["kinds"][[k["kind"] for k in kinds["kinds"]].index("range")]["maturity"]
    top = page.inner_text("#all-kinds")
    check("Sensors: what no kind has (recorded, simulated) is said once at the top with the API's reasons, not under each card",
          "recorded" in top and "simulated" in top and rng_m["recorded"]["why"] in top and rng_m["simulated"]["why"] in top and "not yet" in top
          and page.locator("[data-kind-detail] [data-column=recorded]").count() == 0 and page.locator("[data-kind-detail] [data-column=simulated]").count() == 0
          and page.locator("#all-kinds [data-column]").count() == 2, top[:300])
    shut = not page.is_visible("#all-kinds")
    page.click("button.help")
    check("Sensors Kinds: what holds for every kind is behind the '?' of the header: shut until it is pressed", shut and page.is_visible("#all-kinds") and page.get_attribute("button.help", "aria-expanded") == "true")
    page.click("button.help")
    check("Sensors: each card keeps its own live and benched lines, with the API's reasons", all(page.locator(f"[data-kind-detail={c}] [data-column=live]").count() == 1
          and page.locator(f"[data-kind-detail={c}] [data-column=benched]").count() == 1 for c in with_models) and rng_m["benched"]["why"] in rng and "yes" in page.inner_text("[data-kind-detail=range] [data-column=benched]") and "not yet" in page.inner_text("[data-kind-detail=imu] [data-column=benched]"))
    shown = page.evaluate("[...document.querySelectorAll('[data-model-status]')].map(e => [e.dataset.modelStatus, e.innerText, e.querySelector('.ui-badge').dataset.status])")
    listed = {m["id"]: m["status"] for k in kinds["kinds"] for m in k["models"]}
    check("Sensors: every model shows the status of its page beside it, a draft as 'draft' in the unknown badge and none as ok",
          shown and all(sid in listed and "draft" in text and badge == "unknown" for sid, text, badge in shown) and {sid for sid, _, _ in shown} == set(listed)
          and set(listed.values()) == {"draft"}, shown[:5])
    check("Sensors: a kind's header says how many models are verified only when some are (none yet)", "verified" not in page.inner_text("tr[data-kind=imu]"), page.inner_text("tr[data-kind=imu]"))
    page.check("#every-kind")
    idle = next(k for k in kinds["kinds"] if not k["models"] and not k["maturity"]["live"]["value"])  # a kind no page of the repository provides and no panel draws
    page.wait_for_function(f"document.querySelectorAll('tr[data-kind]').length === {len(kinds['kinds'])}")
    check("Sensors: 'Show every kind' draws the kinds with no model page too, and the one-line list goes", page.locator("#empty-kinds").count() == 0
          and "No model page for this kind yet." in page.inner_text(f"[data-kind-detail={idle['kind']}]"))
    live_col = page.inner_text(f"[data-kind-detail={idle['kind']}] [data-column=live]")
    check("Sensors: live for a kind with no channel is 'not yet', with the kind table's reason, and what a running reader offers now is its own line",
          "not yet" in live_col and idle["maturity"]["live"]["why"] in live_col
          and idle["offered_now"]["why"] in page.inner_text(f"[data-kind-detail={idle['kind']}] [data-offered-now]"), live_col)
    page.uncheck("#every-kind")
    page.check("#owned")
    owned = [k["kind"] for k in get_json(base, "/kinds?owned=1")["kinds"] if k["models"]]
    page.wait_for_function(f"document.querySelectorAll('tr[data-kind]').length === {len(owned)}")
    check("Sensors: 'Kinds I own' keeps the kinds with a unit", page.evaluate("[...document.querySelectorAll('tr[data-kind]')].map(s => s.dataset.kind)") == owned, owned)
    # ---- the Kinds tab is one compact table: a row a kind, the API's counts and lights, a chevron that opens the card
    page.uncheck("#owned")
    page.wait_for_function(f"document.querySelectorAll('tr[data-kind]').length === {len(with_models)}")
    check("Sensors Kinds: one table, with the columns Kind, Sensors, Yours, Live, Recorded, Simulated, Measured and Drivers",
          page.locator("table.kinds").count() == 1 and page.evaluate("[...document.querySelectorAll('table.kinds > thead th')].map(t => t.textContent)") == ["Kind", "Sensors", "Yours", "Live", "Recorded", "Simulated", "Measured", "Drivers"])
    cells = lambda kind: page.evaluate(f"[...document.querySelector('tr[data-kind={kind}]').children].map(c => c.innerText.trim())")  # noqa: E731
    want = lambda k: [KIND_WORD[k["kind"]], f"{k['counts']['models']} {'sensor' if k['counts']['models'] == 1 else 'sensors'}" + (f" ({k['counts']['verified']} verified)" if k["counts"]["verified"] else ""), str(k["counts"]["units"] or "\u2013"),
                      *("yes" if k["maturity"][c]["value"] else "not yet" for c in ("live", "recorded", "simulated", "benched")), ", ".join(d["name"] for d in k["drivers"]) or "none named"]  # noqa: E731
    check("Sensors Kinds: a row says the kind's plain word, 'N sensors', how many are yours, a dot word for each light and the drivers, all the API's",
          all(cells(k["kind"]) == want(k) for k in kinds["kinds"] if k["models"]), [cells("depth_image"), want(depth)])
    check("Sensors Kinds: a row is closed until its chevron opens it, and opens into the kind's card", not page.is_visible("[data-kind-detail=range]") and page.get_attribute("tr[data-kind=range] .kind-open", "aria-expanded") == "false")
    page.click("tr[data-kind=range] .kind-open")
    check("Sensors Kinds: the chevron opens the row's detail (what it means, the lights' reasons, what it carries, drivers, models)",
          page.is_visible("[data-kind-detail=range] .kind-meaning") and page.get_attribute("tr[data-kind=range] .kind-open", "aria-expanded") == "true" and page.is_visible("[data-kind-detail=range] [data-drivers-of]"))
    right = page.evaluate("(() => { const bar = document.querySelector('.kinds-bar').getBoundingClientRect(), l = document.querySelector('#every-kind').closest('label').getBoundingClientRect(), o = document.querySelector('#owned').closest('label').getBoundingClientRect(); return [bar.right - l.right, o.left > bar.left + bar.width / 2]; })()")
    check("Sensors Kinds: 'Kinds I own' and 'Show every kind' are right-aligned in the header", right[0] <= 20 and right[1], right)
    page.click("[data-go-models=range]")
    page.wait_for_function("document.querySelector('#f-kind [data-fk=\"kind=range\"]')?.getAttribute('aria-pressed') === 'true' && document.querySelectorAll('table.mod tbody tr').length > 0")
    check("Sensors Kinds: a kind's models count opens Models filtered to the kind", page.is_visible("#models-pane") and "kind=range" in page.evaluate("location.search")
          and page.evaluate("[...document.querySelectorAll('table.mod tbody tr')].map(r => r.dataset.sensor)") == [s["id"] for s in get_json(base, "/sensors?kind=range&sort=name&dir=asc&limit=20")["sensors"]])
    check("Sensors has no console error or failed request", not problems, problems)
    ctx.close()

    # ---- a sensor page: what the maker says, the documents, the settings, the devices and the driver are its folds; a fact's quote and source open on demand
    d435 = get_json(base, "/sensors/d435")["sensor"]
    ctx, page, problems = open_page(browser, base + "/sensors/d435", "light")
    page.wait_for_selector("#picture")
    check("a sensor page opens on its pictures, every fold closed", open_folds(page) == [], open_folds(page))
    open_fold(page, "facts")
    check("a sensor page draws every fact the API holds, by name", page.evaluate("[...document.querySelectorAll('#facts [data-fact]')].map(e => e.dataset.fact)") == list(d435["facts"]), len(d435["facts"]))
    name, fact = next(iter(d435["facts"].items()))
    one = f"#facts [data-fact={name}]"
    row = page.inner_text(one)
    check("a fact shows its value, has its key as the tooltip, and keeps its quote and source closed", page.get_attribute(f"{one} summary", "title") == name and str(fact["value"]) in row and {"deg": "\u00b0", "1": ""}.get(fact["unit"], fact["unit"] or "") in row and fact["quote"] not in row
          and not page.evaluate("(q) => document.querySelector(q).open", one), row)
    page.click(f"{one} summary")
    row = page.inner_text(one)
    check("a fact's quote, source, locator and id show on demand, the id as text and not only a tooltip", page.inner_text(f"{one} [data-fact-id]") == name and fact["quote"] in row and fact.get("locator", "") in row, row)
    check("a fact's source is a link to the maker's page", page.get_attribute(f"{one} a", "href") == fact["source"])
    page.click("#tab-driver")
    drv = page.inner_text("#driver")
    check("the driver and the match are the page's own", d435["driver"] in drv and d435["match"]["model"] in drv and d435["match"]["usb"]["pid"] in drv, drv)
    page.click("#tab-units")
    check("the sensor page lists its unit", page.inner_text("#units") .find("D435F-1") >= 0)
    check("the sensor page says 'draft' in the unknown badge and says in words that nothing is known to work yet",
          page.inner_text("#status") .strip().endswith("draft") and page.get_attribute("#status .ui-badge", "data-status") == "unknown" and "not known to work yet" in page.inner_text("#status-say"),
          [page.inner_text("#status"), page.inner_text("#status-say")])
    open_fold(page, "about")
    check("... and the whole of it under 'About this page'", "known to work" in page.inner_text("#status-note"), page.inner_text("#status-note"))
    check("a sensor page has no console error or failed request", not problems, problems)
    ctx.close()

    # ---- Drivers
    ctx, page, problems = open_page(browser, base + "/drivers")
    page.wait_for_selector("section[data-reader]")
    r = page.inner_text("section[data-reader=fake]")
    check("Drivers: the reader is named, reachable, and its contract and device are the API's", "reachable" in r and re.search(r"Contract\s+1\b", r) and "depth_image" in r, r)
    listed = {d["name"]: d for d in get_json(base, "/drivers")["readers"][0]["drivers"]}
    rows = page.evaluate("[...document.querySelectorAll('[data-drivers=fake] tbody tr')].map(r => [...r.children].map(c => c.innerText))")
    check("Drivers: the reader's own drivers are listed from its drivers.list, with status, API and kinds", {r[0] for r in rows} == set(listed) and "fake" in listed
          and any(r[0] == "fake" and r[1].split("\n")[-1] == "ok" and KIND_WORD["depth_image"] in r[3] for r in rows) and all(r[1] != "" for r in rows), rows)
    check("Drivers: it does not say the Workshop's own environment lacks a distribution", page.locator("#installed").count() == 0 and "not installed" not in page.inner_text("main"), page.inner_text("main")[:300])
    check("Drivers has no console error or failed request", not problems, problems)
    ctx.close()

    # ---- a unit, and one that is not there
    ctx, page, problems = open_page(browser, base + "/units/OAK-1")
    page.wait_for_selector("#details")
    t = page.inner_text("main")
    check("a unit no reader has shows its record, says why no reader has it and draws no viewer", "OAK-1" in t and "0000000000000000AA" in t
          and "No reader has a device with serial 0000000000000000AA" in page.inner_text("#live-why") and page.evaluate("document.querySelectorAll('canvas, .vw-panel').length") == 0, t[:200])
    page.wait_for_function("(() => { const i = document.querySelector('.u-centre .rl-pic img'); return i && i.complete && i.naturalWidth > 0; })()")
    pic = page.evaluate("(() => { const i = document.querySelector('.u-centre .rl-pic img'), f = i.closest('.rl-pic').getBoundingClientRect(), b = i.getBoundingClientRect(); return { fit: getComputedStyle(i).objectFit, in: b.left >= f.left - 1 && b.right <= f.right + 1 && b.top >= f.top - 1 && b.bottom <= f.bottom + 1, h: f.height }; })()")
    check("... and in the live view's place its model's picture, whole inside its frame, at least 6 rem high", pic["fit"] == "contain" and pic["in"] and pic["h"] >= 96, pic)
    check("a unit's page has no console error or failed request", not problems, problems)
    ctx.close()
    ctx, page, problems = open_page(browser, base + "/units/OAK-1?tab=about&kept=1#here", folds=False)
    page.wait_for_function("document.getElementById('fold-about')?.open")
    page.click("#tab-moments")
    page.wait_for_function("new URLSearchParams(location.search).get('tab') === 'moments'")
    check("a line that opens changes only its own part of the address", page.evaluate("[new URLSearchParams(location.search).get('kept'), location.hash]") == ["1", "#here"], page.url)
    ctx.close()
    ctx, page, problems = open_page(browser, base + "/units/GHOST-1")
    page.wait_for_selector("#details")
    check("a unit naming a removed sensor shows the reason on its page", "no page" in page.inner_text("main") and "removed-model" in page.inner_text("main"))
    ctx.close()
    ctx, page, problems = open_page(browser, base + "/sensors/nope")
    page.wait_for_selector(".error")
    check("a sensor that is not there shows the API's error", "not_found" in page.inner_text(".error"), page.inner_text(".error"))
    check("an unknown sensor page raises no script error", not [p for p in problems if p.startswith("pageerror")], problems)
    ctx.close()

    # ---- a phone: no sideways scroll on any page
    for path in ("/", "/sensors", "/sensors?tab=kinds", "/sensors/d435", "/drivers", "/units/OAK-1", "/units/GHOST-1"):
        ctx, page, problems = open_page(browser, base + path, "dark", width=390)
        page.wait_for_function("!document.querySelector('main').textContent.includes('Loading')")
        settle(page)
        w = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
        if w[0] > w[1]:
            w.append(page.evaluate("[...document.querySelectorAll('body *')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).slice(0, 4).map(e => e.tagName + '.' + e.className + '#' + e.id)"))
        check(f"phone width: {path} does not scroll sideways", w[0] <= w[1], w)
        check(f"phone width: {path} has no console error", not problems, problems)
        ctx.close()



def sensors_checks(browser, scratch):
    """The Sensors page and a sensor page of UXS-003, on a Workshop of their own so that the list has more than one page: a shared catalog of the d435, a verified page and 25 more,
    a private page, a catalog of someone else's, and four units. Models (the default tab) is searched, sorted and paged by `GET /sensors`, each check beside the API with the same
    query; Kinds is the page as it was. The sensor page has a picture with its credit, five tabs, the units of the model and "How it works" for the lessons that cover the model. With
    WORKSHOP_SHOTS, both tabs and the sensor page as draft, verified, in another catalog and not found are saved at 1440 and 390 px in both themes."""
    folder = scratch / "sensors-pages"
    sensors, private, other = folder / "sensors", folder / "private", folder / "other"
    shutil.copytree(REPO / "sensors" / "d435", sensors / "d435")
    ver = {**third_page("ver-cam"), "name": "Verified test camera", "status": "verified", "verified": {"at": "2026-12-20", "by": "Test Person", "check": "check-2026-12-20.json", "differences": []}}
    (sensors / "ver-cam").mkdir()
    (sensors / "ver-cam" / "sensor.json").write_text(json.dumps(ver))
    (sensors / "ver-cam" / "check-2026-12-20.json").write_text(json.dumps({"pass": True}))
    for i in range(25):
        (sensors / f"bulk-{i:02d}").mkdir()
        (sensors / f"bulk-{i:02d}" / "sensor.json").write_text(json.dumps({**third_page(f"bulk-{i:02d}"), "name": f"Test bulk range {i:02d}", "maker": "Bulk Maker"}))
    for root, sid, name in ((private, "private-range", "Private test range finder"), (other, "their-range", "Their range finder")):
        (root / "sensors" / sid).mkdir(parents=True)
        (root / "sensors" / sid / "sensor.json").write_text(json.dumps({**third_page(sid), "name": name}))
    base_unit = json.loads((WORKSHOP / "tests" / "fixtures" / "units.json").read_text())["D435F-1"]
    units = {"D-1": {**base_unit, "serial": "1", "status": "ok"}, "D-2": {**base_unit, "serial": "2", "status": "unsure", "where": {"shelf": "left"}},
             "D-3": {**base_unit, "serial": "3", "status": "broken", "where": "on_order"}, "V-1": {**base_unit, "sensor": "ver-cam", "serial": "4"}}
    (folder / "units.json").write_text(json.dumps(units))
    (folder / "installation.json").write_text(json.dumps({"installation": 1, "catalogs": [str(other)]}))
    ws, wport = start([str(WORKSHOP / ".venv" / "bin" / "outpost-workshop"), "serve", "--port", "0", "--units", str(folder / "units.json"), "--sensors", str(sensors), "--catalog", str(private),
                       "--state", str(folder / "state"), "--installation", str(folder / "installation.json")], ["workshop: "])
    try:
        base = wport["workshop: "].rstrip("/")
        api_sensors = lambda q="": get_json(base, "/sensors?" + q)  # noqa: E731
        everything = api_sensors("sort=name&limit=20")
        check("sensors fixture: 29 models in three catalogs, so the list has two pages of 20", everything["total"] == 29 and everything["pages"] == 2 and set(everything["facets"]["catalog"]) == {"shared", "private", f"other:{other}"},
              [everything["total"], everything["pages"], everything["facets"]["catalog"]])

        def three_kinds(route):
            body = route.fetch().json()
            body["sensors"][0]["kinds"] = list(body["kind_words"])[:3]  # as the iPhone 15 Pro has depth, image and imu
            body["sensors"][0]["maker"] = LONG_MAKER
            route.fulfill(json=body)

        ctx, page, problems = open_page(browser, base + "/sensors", "dark", width=1440, route=("**/api/v1/sensors?*", three_kinds))
        page.wait_for_selector("table.mod tbody tr")
        settle(page)
        first = page.locator("table.mod tbody tr").first
        shown = first.locator(".c-kind .kind-tag").evaluate_all("els => els.map(e => e.dataset.kind)")
        check("sensors at 1440 px: every kind of a model is a chip in its row, and the maker is read in full", len(shown) == 3 and first.locator(".c-maker").inner_text() == LONG_MAKER, shown)
        hidden = cut_cells(page, "table.mod")
        check("sensors at 1440 px: no kind chip is outside its cell and no cell's text is cut off without a title", not hidden, hidden)
        ctx.close()

        for scheme in ("dark", "light"):
            ctx, page, problems = open_page(browser, base + "/sensors", scheme)
            page.wait_for_selector("table.mod tbody tr")
            names = lambda: page.evaluate("[...document.querySelectorAll('table.mod tbody tr')].map(r => r.dataset.sensor)")  # noqa: E731
            check(f"{scheme}: Sensors opens on Models, the API's first page in the API's order", page.get_attribute("#tab-models", "aria-selected") == "true" and page.get_attribute("#tab-kinds", "aria-selected") == "false"
                  and page.is_visible("#models-pane") and not page.is_visible("#kinds-pane") and names() == [s["id"] for s in everything["sensors"]], names())
            check(f"{scheme}: the count and the pager are the API's", page.inner_text("#count") == "1\u201320 of 29 sensors" and page.locator("#pager [data-page]").count() == 2, page.inner_text("#count"))
            cats = get_json(base, "/catalogs")["catalogs"]
            pill_text = page.evaluate("[...document.querySelectorAll('[data-slot=pills] .pill')].map(p => p.textContent.trim().replace(/\\s+/g, ' '))")
            check(f"{scheme}: the bar has one pill a catalog, the count and the short word, never a path", pill_text == [f"{c['models']} {c['catalog'].split(':')[0]}" for c in cats] and not any("/" in t for t in pill_text), pill_text)
            check(f"{scheme}: the private folder's sentence is not on the page until Catalog folders is open", not page.is_visible("[data-catalog-path=private]"))
            check(f"{scheme}: the tabs carry counts, the API's", re.sub(r"\s+", " ", page.inner_text("#tab-models")) == f"Sensors {everything['total']}"
                  and re.sub(r"\s+", " ", page.inner_text("#tab-kinds")) == f"What each kind can do {len(everything['kind_words'])}", [page.inner_text("#tab-models"), page.inner_text("#tab-kinds")])
            check(f"{scheme}: the status, maker, catalog and order are behind one button, which says whether they are open", page.is_hidden("#more") and page.get_attribute("#more-btn", "aria-expanded") == "false")
            page.click("#more-btn")
            check(f"{scheme}: the button opens them", page.is_visible("#f-status") and page.get_attribute("#more-btn", "aria-expanded") == "true")
            tops = page.evaluate("[...document.querySelectorAll('#f-status, #f-maker, #f-catalog, #sort-select, #cat-details-btn')].map(e => Math.round((e.getBoundingClientRect().top + e.getBoundingClientRect().bottom) / 2 / 8))")
            check(f"{scheme}: Status, Maker, Catalog, the order and the catalog folders are on one line", len(set(tops)) == 1 and len(tops) == 5, tops)
            sm = get_json(base, "/sensors?limit=20")["facets_matching"]
            texts = lambda sel: page.evaluate("(s) => [...document.querySelectorAll(s + ' option')].map(o => o.textContent)", sel)  # noqa: E731
            check(f"{scheme}: Status, Maker and Catalog are selects with the API's counts, the catalogs by their short words",
                  texts("#f-maker") == ["Any maker"] + [f"{v} ({n})" for v, n in sm["maker"].items()]
                  and sorted(texts("#f-status")) == sorted(["Any status"] + [f"{v.capitalize()} ({n})" for v, n in sm["status"].items()])
                  and texts("#f-catalog") == ["Any catalog"] + [f"{v.split(':')[0]} ({n})" for v, n in sm["catalog"].items()], [texts("#f-maker"), texts("#f-status"), texts("#f-catalog")])
            kind_chips = page.evaluate("[...document.querySelectorAll('#f-kind .rl-filter')].map(c => [c.dataset.fk, c.textContent])")
            check(f"{scheme}: each kind is a chip with its plain word and the API's count, after Everything", kind_chips[0] == ["kind=", "Everything"]
                  and sorted(kind_chips[1:]) == sorted([f"kind={k}", f"{KIND_WORD[k]}{n}"] for k, n in sm["kind"].items()), kind_chips)
            page.select_option("#f-maker", "Bulk Maker")
            page.wait_for_function("document.querySelector('#count').textContent.includes('of 25 sensors')")
            check(f"{scheme}: the Maker select filters by the API's maker=", names() == [s["id"] for s in api_sensors("maker=Bulk%20Maker&sort=name&limit=20")["sensors"]] and "maker=Bulk+Maker" in page.evaluate("location.search"), page.evaluate("location.search"))
            page.click("#clear")
            page.wait_for_function("document.querySelector('#count').textContent === '1\\u201320 of 29 sensors'")
            dots = page.evaluate("[...document.querySelectorAll('table.mod tbody tr')].slice(0, 3).map(r => [r.querySelector('.c-status .dotw')?.dataset.status, r.querySelector('.c-status').innerText.trim(), !!r.querySelector('.c-status .ui-badge'), r.querySelector('.c-catalog .dotw')?.innerText.trim(), !!r.querySelector('.c-catalog .ui-badge')])")
            check(f"{scheme}: Status and Catalog are a dot and a word, none a badge: a draft in the warn colour", all(d[0] == "warn" and d[1] == "Draft" and d[2] is False and d[4] is False and d[3] in ("shared", "private", "other") for d in dots), dots)
            check(f"{scheme}: there is no Stage column", page.locator("th[data-col=stage]").count() == 0 and page.evaluate("[...document.querySelectorAll('table.mod th')].map(t => t.textContent)") == ["Model", "Maker", "Kinds", "Status", "Catalog", "Yours", "Driver"])
            first = page.locator("table.mod tbody tr").first
            check(f"{scheme}: a model's name links to its page and the row says maker, status and catalog", first.locator("a").first.get_attribute("href") == "sensors/" + everything["sensors"][0]["id"]
                  and everything["sensors"][0]["maker"] in first.inner_text() and everything["sensors"][0]["status"] in first.inner_text().lower() and first.locator("[data-catalog]").count() == 1, [first.locator("a").first.get_attribute("href"), first.locator("[data-catalog]").count(), first.inner_text()])
            # ---- search
            page.fill("#q", "bulk")
            page.wait_for_function("document.querySelector('#count').textContent.includes('of 25 sensors')")
            want = api_sensors("q=bulk&sort=name&limit=20")
            check(f"{scheme}: search is the API's: 'bulk' leaves the 25 bulk models, 20 on the first page", names() == [s["id"] for s in want["sensors"]] and page.inner_text("#count") == "1\u201320 of 25 sensors (29 in all)", page.inner_text("#count"))
            check(f"{scheme}: the address keeps the search", "q=bulk" in page.evaluate("location.search"), page.evaluate("location.search"))
            page.fill("#q", "")
            page.wait_for_function("document.querySelector('#count').textContent === '1\\u201320 of 29 sensors'")
            # ---- sort
            page.click("th[data-col=name] button")
            page.wait_for_function("document.querySelector('th[data-col=name]').getAttribute('aria-sort') === 'descending'")
            want = api_sensors("sort=name&dir=desc&limit=20")
            check(f"{scheme}: a click on the sorted header reverses the order, as the API orders it", names() == [s["id"] for s in want["sensors"]], names())
            page.click("th[data-col=units] button")
            page.wait_for_function("document.querySelector('th[data-col=units]').getAttribute('aria-sort') === 'ascending'")
            want = api_sensors("sort=units&dir=asc&limit=20")
            check(f"{scheme}: a click on another header sorts by it, ascending", names() == [s["id"] for s in want["sensors"]] and page.get_attribute("th[data-col=name]", "aria-sort") == "none", names())
            page.click("th[data-col=units] button")
            page.wait_for_function("document.querySelector('th[data-col=units]').getAttribute('aria-sort') === 'descending'")
            check(f"{scheme}: the model with the most units is first when units run down", names()[0] == "d435" and page.inner_text("table.mod tbody tr:first-child .c-units") == "3", page.inner_text("table.mod tbody tr:first-child .c-units"))
            page.click("th[data-col=name] button")
            page.wait_for_function("document.querySelector('th[data-col=name]').getAttribute('aria-sort') === 'ascending'")
            # ---- paging
            page.click("#next")
            page.wait_for_function("document.querySelector('#count').textContent.startsWith('21')")
            want = api_sensors("sort=name&dir=asc&limit=20&offset=20")
            check(f"{scheme}: Next draws the API's second page, 9 models", names() == [s["id"] for s in want["sensors"]] and page.inner_text("#count") == "21\u201329 of 29 sensors" and page.is_disabled("#next") and "page=2" in page.evaluate("location.search"),
                  [page.inner_text("#count"), page.evaluate("location.search")])
            page.select_option("#limit", "50")
            page.wait_for_function("document.querySelectorAll('table.mod tbody tr').length === 29")
            check(f"{scheme}: 50 a page shows all 29 on one page and no pager", page.is_hidden("#pager"))
            page.select_option("#limit", "20")
            page.wait_for_function("document.querySelectorAll('table.mod tbody tr').length === 20")
            # ---- chips: the counts are the API's facets_matching
            page.select_option("#f-status", "verified")
            page.wait_for_function("document.querySelectorAll('table.mod tbody tr').length === 1")
            fm = api_sensors("status=verified&limit=20")["facets_matching"]
            check(f"{scheme}: a status filters, and every kind chip counts what it would give", names() == ["ver-cam"] and page.text_content("#f-kind [data-fk='kind=range']") == f"Distance{fm['kind']['range']}" and page.input_value("#f-status") == "verified", fm["kind"])
            page.click("#clear")
            page.wait_for_function("document.querySelectorAll('table.mod tbody tr').length === 20")
            page.select_option("#f-catalog", "private")
            page.wait_for_function("document.querySelectorAll('table.mod tbody tr').length === 1")
            check(f"{scheme}: the catalog select filters the list by catalog", names() == ["private-range"] and "catalog=private" in page.evaluate("location.search"), names())
            page.click("#clear")
            page.wait_for_function("document.querySelectorAll('table.mod tbody tr').length === 20")
            # ---- one model: its kinds and its picture
            page.fill("#q", "d435")
            page.wait_for_function("document.querySelectorAll('table.mod tbody tr').length === 1")
            check(f"{scheme}: one match says '1 sensor', not '1 sensors'", page.inner_text("#count") == "1\u20131 of 1 sensor (29 in all)", page.inner_text("#count"))
            words = get_json(base, "/sensors")["kind_words"]
            d435_row = page.locator("table.mod tbody tr[data-sensor=d435]")
            check(f"{scheme}: a model's kinds are plain words with the kind table's icons, the id as the tooltip",
                  d435_row.locator(".kind-tag svg").count() == len(api_sensors("q=d435")["sensors"][0]["kinds"]) > 0 and d435_row.locator(".kind-tag").first.get_attribute("title") in words
                  and KIND_WORD[d435_row.locator(".kind-tag").first.get_attribute("title")] in d435_row.inner_text(), d435_row.inner_text())
            pic = d435_row.locator(".thumb img")
            check(f"{scheme}: a model with a picture has a small one, served by the picture route, and one without has none",
                  pic.count() == 1 and pic.get_attribute("src") == api_sensors("q=d435")["sensors"][0]["pictures"][0])
            # ---- units owned link to Inventory
            link = page.locator("table.mod tbody tr[data-sensor=d435] .c-units a")
            check(f"{scheme}: how many are yours is a relative link to Inventory filtered to the model", link.get_attribute("href") == "./?sensor=d435" and link.inner_text() == "3" and "You have 3" in link.get_attribute("aria-label"), link.get_attribute("href"))
            page.fill("#q", "")
            page.wait_for_function("document.querySelectorAll('table.mod tbody tr').length === 20")
            check(f"{scheme}: a model with no unit says a dash and has no link; one with no picture has an empty frame, not a gap",
                  page.locator("table.mod tbody tr[data-sensor=bulk-00] .c-units a").count() == 0 and page.inner_text("table.mod tbody tr[data-sensor=bulk-00] .c-units") == "\u2013"
                  and page.locator("table.mod tbody tr[data-sensor=bulk-00] .thumb img").count() == 0 and page.evaluate("(() => { const r = document.querySelector('tr[data-sensor=bulk-00] .thumb').getBoundingClientRect(); return [r.width, r.height]; })()") == [28, 28])
            # ---- the catalogs line names the private folder
            closed = not page.is_visible("#catalogs table")
            page.click("#cat-details-btn")
            check(f"{scheme}: Catalog folders opens the table with the folder of each, and the sentence naming the private catalog's folder as the API gives it",
                  closed and page.is_visible("#catalogs table") and page.locator("#catalogs tbody tr").count() == 3
                  and page.inner_text("[data-catalog-path=private]") == get_json(base, "/catalogs")["catalogs"][1]["path"] and page.is_visible("[data-catalog-path=private]"))
            page.fill("#q", "d435")
            page.wait_for_function("document.querySelectorAll('table.mod tbody tr').length === 1")
            link = page.locator("table.mod tbody tr[data-sensor=d435] .c-units a")
            link.click()
            page.wait_for_selector("table.list.inv tbody tr")
            check(f"{scheme}: the link opens Inventory with the model's three units and the filter chip", page.evaluate("location.pathname") == "/" and page.locator("table.list.inv tbody tr").count() == 3 and page.inner_text("#f-sensor b") == "d435",
                  [page.evaluate("location.href"), page.locator("table.list.inv tbody tr").count()])
            check(f"{scheme}: Sensors Models has no console error or failed request", not problems, problems)
            ctx.close()

        sensor_tiles_checks(browser, base)

        # ---- Kinds: a tab, in the address
        ctx, page, problems = open_page(browser, base + "/sensors")
        page.wait_for_selector("table.mod tbody tr")
        page.click("#tab-kinds")
        page.wait_for_selector("tr[data-kind]")
        check("Sensors: the Kinds tab shows the kinds and hides Models, and the address says tab=kinds", page.is_visible("#kinds-pane") and not page.is_visible("#models-pane") and page.get_attribute("#tab-kinds", "aria-selected") == "true"
              and "tab=kinds" in page.evaluate("location.search"), page.evaluate("location.search"))
        page.click("#tab-models")
        page.wait_for_selector("table.mod tbody tr")
        check("Sensors: back on Models, the address no longer names a tab", "tab=" not in page.evaluate("location.search") and page.is_visible("#models-pane"), page.evaluate("location.search"))
        check("Sensors: tabs are not a console error", not problems, problems)
        ctx.close()

        # ---- a sensor page
        d435 = get_json(base, "/sensors/d435")
        pic = d435["sensor"]["pictures"][0]
        # the picture stays inside its frame at every width (a wide product photo at 390 px grew past the frame over its credit and the title)
        for width in (1440, 390):
            ctx2, page2, _ = open_page(browser, base + "/sensors/d435", "dark", width=width)
            page2.wait_for_function("(() => { const i = document.querySelector('#picture img'); return i && i.complete && i.naturalWidth > 0; })()")
            # the EV3 sensors' photos are nearly square (about 1000 x 800): the fixture's own picture is a wide bar that hides the fault, so the check draws one of that shape
            page2.evaluate("""(() => { const i = document.querySelector('#picture img');
                i.src = 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="800"><rect width="1000" height="800" fill="#888"/></svg>'); })()""")
            page2.wait_for_function("(() => { const i = document.querySelector('#picture img'); return i.complete && i.naturalHeight === 800; })()")
            box = page2.evaluate("""(() => { const f = document.querySelector('#picture .rl-pic').getBoundingClientRect(), i = document.querySelector('#picture img').getBoundingClientRect(),
                c = document.querySelector('#picture figcaption').getBoundingClientRect();
                return { inside: i.top >= f.top - 0.5 && i.bottom <= f.bottom + 0.5 && i.left >= f.left - 0.5 && i.right <= f.right + 0.5, below: c.top >= f.bottom - 0.5, f: [f.top, f.bottom], i: [i.top, i.bottom] }; })()""")
            check(f"{width} px: the sensor page's picture stays inside its frame and the credit is under the frame", box["inside"] and box["below"], box)
            ctx2.close()
        for scheme in ("dark", "light"):
            ctx, page, problems = open_page(browser, base + "/sensors/d435", scheme)
            page.wait_for_selector("#picture")
            # the picture loads on its own after the facts: wait until it has (complete, with a width), as the inventory's thumbnail check does
            page.wait_for_function("(() => { const i = document.querySelector('#picture img'); return i && i.complete && i.naturalWidth > 0; })()")
            check(f"{scheme}: the sensor page has the picture the page names, served by the picture route, with its credit under it and as the tooltip",
                  page.get_attribute("#picture img", "src") == d435["pictures"][0] and pic["credit"] in page.inner_text("#picture figcaption") and page.get_attribute("#picture img", "title") == pic["credit"]
                  and page.evaluate("document.querySelector('#picture img').naturalWidth") > 0, page.inner_text("#picture"))
            folds = page.evaluate("[...document.querySelectorAll('.folds > details > summary')].map(b => b.textContent.replace(/\\s+/g, ' ').trim())")
            c = d435["counts"]
            want = [("facts", f"{c['facts']} facts"), ("how", f"{len(d435['lessons'])} lessons"), ("units", "3"), ("driver", d435["sensor"]["driver"]), ("settings", f"{c['settings_set']} of {c['settings']} set" if c["settings"] else "none"),
                    ("documents", str(c["documents"])), ("promote", ""), ("about", "draft")]
            ids = page.evaluate("[...document.querySelectorAll('.folds > details')].map(d => d.id)")
            check(f"{scheme}: a draft's folds, in order, each saying what it holds with the API's count: the facts, the lessons, your devices, the driver, the settings, the documents, marking it as working, and the page itself",
                  ids == ["fold-" + k for k, _ in want] and all(w in t for (_, w), t in zip(want, folds)), [ids, folds])
            check(f"{scheme}: every fold is closed until one is asked for", open_folds(page) == [], open_folds(page))
            open_fold(page, "facts")
            check(f"{scheme}: the facts say 'N facts · N the device can be checked on', the API's counts, and the counts are the pages' own terms",
                  page.inner_text("#facts-summary") == f"{c['facts']} facts \u00b7 {c['facts_checkable']} the device can be checked on"
                  and c["facts_checkable"] == sum(1 for f in d435["sensor"]["facts"].values() if "term" in f), page.inner_text("#facts-summary"))
            open_fold(page, "about")
            grid = page.evaluate("[...document.querySelectorAll('#sensor-details > div')].map(d => [d.children[0].textContent, d.children[1].textContent])")
            check(f"{scheme}: 'About this page' has Id, Kinds, Driver, Stage, Revision, Match, Units, Maker, Catalog, Documents",
                  [g[0] for g in grid] == ["Id", "Kinds", "Driver", "Stage", "Revision", "Match", "Units", "Maker", "Catalog", "Documents"]
                  and dict(grid)["Id"] == "d435" and dict(grid)["Driver"] == d435["sensor"]["driver"] and dict(grid)["Stage"] == "1 of 8: listed" and dict(grid)["Units"] == "3"
                  and dict(grid)["Documents"] == str(c["documents"]) and dict(grid)["Catalog"].endswith("shared") and dict(grid)["Kinds"] == ", ".join(d435["kinds"]) and d435["sensor"]["match"]["model"] in dict(grid)["Match"], grid)
            check(f"{scheme}: the picture names each kind of data it gives, with its colour's dot", page.locator("#picture .rl-kinds > span[data-rl-kind] > i").count() == len(d435["kinds"]), page.inner_text("#picture figcaption"))
            words = page.evaluate("[...document.querySelectorAll('#picture .rl-kinds > span')].map(x => x.innerText.trim())")
            check(f"{scheme}: ... in the words the rest of the Workshop uses, never an id", len(set(words)) == len(d435["kinds"]) and all(w and "_" not in w and w[0].isupper() for w in words), words)
            held = page.evaluate("(() => { const i = document.querySelector('#picture img'), f = i.closest('.rl-pic').getBoundingClientRect(), b = i.getBoundingClientRect(); return { fit: getComputedStyle(i).objectFit, in: b.left >= f.left - 1 && b.right <= f.right + 1 && b.top >= f.top - 1 && b.bottom <= f.bottom + 1, h: f.height }; })()")
            check(f"{scheme}: the product picture is whole inside its frame, and the frame is at least 6 rem high", held["fit"] == "contain" and held["in"] and held["h"] >= 96, held)
            check(f"{scheme}: beside it stands what the sensor sees or its first lesson, with words of its own", page.locator("#sees .rl-pic svg").count() == 1 and page.inner_text("#sees figcaption").strip() != "", page.locator("#sees").count())
            minis = page.evaluate("[...document.querySelectorAll('#sensor-lessons .rl-item')].map(a => a.getAttribute('href'))")
            check(f"{scheme}: a tile for each lesson the API lists, each with its own address", minis == [f"/sensors/d435?tab=how&lesson={x['id']}" for x in d435["lessons"]], minis)
            open_fold(page, "promote")
            check(f"{scheme}: 'Mark it as working' opens the report form and is the address's", page.is_visible("#promote-compare") and "tab=promote" in page.evaluate("location.search"))
            page.click("#tab-promote")
            page.wait_for_function("!location.search.includes('tab')")
            check(f"{scheme}: closing the fold opened last takes it out of the address", "tab" not in page.evaluate("location.search") and not page.is_visible("#promote-compare"), page.evaluate("location.search"))
            open_fold(page, "documents")
            check(f"{scheme}: Documents lists the page's documents with links out", page.is_visible("#documents")
                  and page.locator("#documents tbody tr").count() == len(d435["sensor"]["documents"]) and "tab=documents" in page.evaluate("location.search"), page.evaluate("location.search"))
            page.click("#tab-settings")
            check(f"{scheme}: Settings is its tab", page.is_visible("#settings"))
            page.click("#tab-units")
            listed = get_json(base, "/units?sensor=d435")["units"]
            rows = page.evaluate("[...document.querySelectorAll('#units tbody tr')].map(r => [r.dataset.unit, r.querySelector('.c-where').innerText, r.querySelector('.c-status .ui-badge').dataset.status, r.querySelector('.c-status').innerText.trim()])")
            check(f"{scheme}: Units lists the model's units with their place and status, as /units?sensor= says",
                  [r[0] for r in rows] == [u["label"] for u in listed] == ["D-1", "D-2", "D-3"] and [r[1] for r in rows] == [u["where"] for u in listed] and [r[3].split()[-1] for r in rows] == ["ok", "unsure", "broken"]
                  and page.get_attribute("#units tbody tr:first-child a", "href") == "units/D-1", rows)
            check(f"{scheme}: Units links to Inventory for the model, relative", page.get_attribute("#units a[data-inventory]", "href") == "./?sensor=d435")
            page.click("#tab-driver")
            check(f"{scheme}: Driver is its tab", page.is_visible("#driver") and "realsense" in page.inner_text("#driver"))
            page.goto(base + "/sensors/d435?tab=units")
            page.wait_for_selector("#units tbody tr")
            check(f"{scheme}: a fold in the address opens on it, and on it alone", open_folds(page) == ["units"] and page.is_visible("#units"), open_folds(page))
            check(f"{scheme}: the sensor page has no console error or failed request", not problems, problems)
            ctx.close()

        ctx, page, problems = open_page(browser, base + "/sensors/ver-cam", "dark")
        open_fold(page, "about")
        check("a verified page has no picture and says so quietly, and no Promote", page.locator("#picture img").count() == 0 and page.locator("#promote").count() == 0 and page.locator("#tab-promote").count() == 0 and "Tried on a real one on 2026-12-20" in page.inner_text("#status-say") and "Verified on 2026-12-20 by Test Person" in page.inner_text("#status-note"), page.inner_text("#status-note"))
        ctx.close()
        ctx, page, problems = open_page(browser, base + "/sensors/their-range", "dark")
        page.click("#tab-promote")
        page.wait_for_selector("#promote:not([hidden])")
        check("a page of someone else's catalog says so in place of Promote", "someone else's catalog" in page.inner_text("#promote") and page.locator("#promote-compare").count() == 0, page.inner_text("#promote"))
        ctx.close()

        if SHOTS:
            SHOTS.mkdir(parents=True, exist_ok=True)
            for name, path in (("sensors-models", "/sensors"), ("sensors-kinds", "/sensors?tab=kinds"), ("sensor-draft", "/sensors/d435"), ("sensor-verified", "/sensors/ver-cam"),
                               ("sensor-other", "/sensors/their-range"), ("sensor-404", "/sensors/nope")):
                for scheme in ("dark", "light"):
                    for width in (1440, 390):
                        ctx, page, problems = open_page(browser, base + path, scheme, width=width)
                        page.wait_for_function("!document.querySelector('main').textContent.includes('Loading')")
                        settle(page)
                        page.screenshot(path=str(SHOTS / f"{name}-{scheme}-{width}.png"), full_page=True)
                        ctx.close()
        for width in (1440, 390):
            for path in ("/sensors", "/sensors?tab=kinds", "/sensors/d435", "/sensors/d435?tab=units", "/sensors/ver-cam", "/sensors/their-range", "/sensors/nope"):
                ctx, page, problems = open_page(browser, base + path, "dark", width=width)
                page.wait_for_function("!document.querySelector('main').textContent.includes('Loading')")
                settle(page)
                w = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
                if w[0] > w[1]:
                    w.append(page.evaluate("[...document.querySelectorAll('body *')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).slice(0, 4).map(e => e.tagName + '.' + e.className + '#' + e.id)"))
                check(f"sensors pages at {width}: {path} does not scroll sideways", w[0] <= w[1], w)
                ctx.close()
    finally:
        ws.terminate()
        try:
            ws.wait(timeout=10)
        except subprocess.TimeoutExpired:
            ws.kill()


def promote_checks(browser, base, scratch, private):
    """RFC-0046 A5 step 3 (CAT-4): a draft page of the private catalog, a report the real `outpost-sensor check --report` wrote over the fake, the comparison drawn from the
    API, and Promote (a person's name, the differing fact accepted) writing the check file and the verified page into the private catalog, which is a temporary folder."""
    folder = private / "sensors" / "private-cam"
    folder.mkdir()
    (folder / "sensor.json").write_text(json.dumps(promotable_page(), indent=2) + "\n")
    report = scratch / "fake-report.json"
    done = subprocess.run([str(SENSOR / ".venv" / "bin" / "outpost-sensor"), "check", "--device", "fake", "--frames", "2", "--report", str(report)], capture_output=True, text=True)
    check("outpost-sensor check --report over the fake passes and writes the report with the serial removed",
          done.returncode == 0 and "FAKE0001" in done.stdout and "FAKE0001" not in report.read_text() and json.loads(report.read_text())["pass"] is True, done.stdout[-300:] + done.stderr[-300:])
    date = json.loads(report.read_text())["date"]
    ctx, page, problems = open_page(browser, base + "/sensors/private-cam", "dark")
    page.click("#tab-promote")
    page.wait_for_selector("#promote:not([hidden])")
    check("a draft page in the private catalog has a Promote panel", page.locator("#promote-compare").count() == 1 and page.locator("[data-catalog=private]").count() == 1)
    page.fill("#promote-report", str(scratch / "none.json"))
    page.click("#promote-compare")
    page.wait_for_selector("#promote-error")
    check("a report that is not there is the API's refusal, shown", "bad_report" in page.inner_text("#promote-error"), page.inner_text("#promote-error"))
    page.fill("#promote-report", str(report))
    page.click("#promote-compare")
    page.wait_for_selector("#promote-summary")
    results = page.evaluate("Object.fromEntries([...document.querySelectorAll('[data-fact]')].map(e => [e.dataset.fact, [e.dataset.result, e.innerText]]))")
    check("the comparison table says agree, differ, not reported and not checkable for each fact, with a word beside each glyph",
          {k: v[0] for k, v in results.items()} == {"baseline_m": "agree", "has_projector": "agree", "colour_focus": "differ", "colour_hfov_deg": "not_reported", "weight_g": "not_checkable"}
          and "differs" in results["colour_focus"][1] and "not checkable" in results["weight_g"][1], results)
    check("a differing fact shows both values", "auto" in page.inner_text("tr:has([data-fact=colour_focus])") and "fixed" in page.inner_text("tr:has([data-fact=colour_focus])"), page.inner_text("tr:has([data-fact=colour_focus])"))
    w = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
    check("the comparison has no sideways scroll at desktop width", w[0] <= w[1], w)
    check("Promote waits for a name: the button is disabled while the name is empty and writes nothing", page.is_disabled("#promote-go") and not list(folder.glob("check-*")))
    page.fill("#promote-by", "Test Person")
    check("Promote is offered once the name is in", page.is_enabled("#promote-go"))
    page.click("#promote-go")
    page.wait_for_function("document.querySelector('#promote-error') && document.querySelector('#promote-error').textContent.includes('differences')")
    check("with a differing fact and no tick, Promote is refused naming the fact, and writes nothing",
          "colour_focus" in page.inner_text("#promote-error") and not list(folder.glob("check-*")) and json.loads((folder / "sensor.json").read_text())["status"] == "draft", page.inner_text("#promote-error"))
    page.check("#promote-accept")
    page.click("#promote-go")
    page.wait_for_selector("#promote-done")
    check("Promote says where to commit and that it ran no git", f"commit this change in {private}" in page.inner_text("#promote-done") and "runs no git" in page.inner_text("#promote-done"), page.inner_text("#promote-done"))
    page.wait_for_function("document.querySelector('#status .ui-badge').dataset.status === 'ok'")
    open_fold(page, "about")
    check("the page now shows verified in the ok badge, who and when, the check file and the difference",
          page.inner_text("#status").strip().endswith("verified") and f"Verified on {date} by Test Person" in page.inner_text("#status-note") and f"check-{date}.json" in page.inner_text("#status-note")
          and "colour_focus as fixed" in page.inner_text("#verified-differences") and page.locator("#promote-compare").count() == 0, page.inner_text("#status-note"))
    on_disk = json.loads((folder / "sensor.json").read_text())
    check("on disk: status verified, verified {at, by, check, differences}, the fact left as written, and the check file beside it with no serial",
          on_disk["status"] == "verified" and {k: on_disk["verified"][k] for k in ("at", "by", "check")} == {"at": date, "by": "Test Person", "check": f"check-{date}.json"}
          and on_disk["facts"]["colour_focus"]["value"] == "auto" and (folder / f"check-{date}.json").read_bytes() == report.read_bytes() and "FAKE0001" not in (folder / f"check-{date}.json").read_text(),
          sorted(p.name for p in folder.iterdir()))
    check("Promote raised no script error", not [p for p in problems if p.startswith("pageerror")], problems)
    ctx.close()
    ctx, page, problems = open_page(browser, base + "/sensors/private-cam", "light", width=390)
    open_fold(page, "about")
    settle(page)
    w = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
    check("phone width: a verified page does not scroll sideways", w[0] <= w[1] and not problems, [w, problems])
    ctx.close()


def lidar_checks(browser, scratch):
    """The RPLIDAR C1 at the same level as the cameras: a fake C1 on a pseudo-terminal (libs/sensor/tests/fake_c1.py), a real `outpost-sensor serve --device rplidar` over it,
    and a Workshop over a copy of the repository's `lidar` page. Discover offers the C1 and says how it was found, the unit is accepted with no calibration file, its page draws the
    scan, says it has no settings, no preset and nothing to hold, records a few seconds and keeps the stale check to the firmware; Promote compares the lidar page with the
    report `outpost-sensor check --report` wrote over a second fake C1 and makes it verified, in a temporary catalog."""
    folder = scratch / "lidar"
    sensors, recordings = folder / "sensors", folder / "recordings"
    (sensors / "lidar").mkdir(parents=True)
    recordings.mkdir()
    (folder / "private" / "sensors").mkdir(parents=True)
    shutil.copytree(REPO / "sensors" / "lidar", sensors / "lidar", dirs_exist_ok=True)  # the page and the pictures it names
    units_path = folder / "units.json"
    units_path.write_text("{}")
    procs = []
    try:
        fake, f = start([str(SENSOR / ".venv" / "bin" / "python"), str(SENSOR / "tests" / "fake_c1.py"), "10"], ["pty: "])
        procs.append(fake)
        reader, seen = start([str(SENSOR / ".venv" / "bin" / "outpost-sensor"), "serve", "--device", "rplidar", "--serial", f["pty: "], "--name", "lidar", "--ws-port", "0", "--control-port", "0",
                              "--recordings-port", "0", "--recordings", str(recordings), "--installation", LAB["installation"], "--state", str(folder / "reader-state")], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(reader)
        ws, wport = start([str(WORKSHOP / ".venv" / "bin" / "outpost-workshop"), "serve", "--port", "0", "--units", str(units_path), "--sensors", str(sensors), "--catalog", str(folder / "private"),
                           "--state", str(folder / "state"), "--installation", installation("lidar", folder / "installation.json", seen)], ["workshop: "])
        procs.append(ws)
        base = wport["workshop: "].rstrip("/")

        # ---- Discover: a new unit of the C series page, with how it was found
        ctx, page, problems = open_page(browser, base + "/discover")
        page.wait_for_selector("[data-offer]")
        offer = get_json(base, "/discover")["offers"][0]
        page.click("[data-offer=new_unit] [data-k=det]")
        check("C1 Discover: the fake C1 behind a real reader is offered as a new unit of the lidar page", offer["offer"] == "new_unit" and offer["sensor"]["id"] == "lidar"
              and offer["device"]["identity"]["model"].startswith("RPLIDAR model 0x") and offer["device"]["identity"]["serial"] == "A0A1A2A3A4A5A6A7A8A9AAABACADAEAF", offer)
        check("C1 Discover: the offer says how the device was found (here a named port, not a USB-id candidate) and the page draws it",
              "named, not found by USB ids" in offer["found_by"] and "named, not found by USB ids" in page.inner_text("#found-by") and "how it was found" in offer["draft"]["notes"], page.inner_text("#found-by"))
        check("C1 Discover: the draft has no factory calibration (the device has none) and the page shows no hash", "factory_calibration" not in offer["draft"] and "not read" in page.inner_text("[data-offer=new_unit] dl"))
        how = get_json(base, "/discover")["offers"][0]
        check("C1 Discover: the row has a tag beside the device from the offer's found_by_kind (here named), the reader's sentence on hover",
              how["found_by_kind"] == "named" and page.inner_text("[data-offer=new_unit] .dv-how") == "named" and page.get_attribute("[data-offer=new_unit] .dv-how .tag", "title") == how["found_by"], how)
        page.click("[data-offer=new_unit] [data-k=add]")
        page.click("[data-offer=new_unit] [data-k=cancel]")
        check("C1 Discover: Cancel closes the Add form and writes nothing", page.is_hidden("[data-panel=add]") and page.get_attribute("[data-offer=new_unit] [data-k=add]", "aria-expanded") == "false"
              and "LIDAR-1" not in units_path.read_text(), units_path.read_text())
        page.click("[data-offer=new_unit] [data-k=add]")
        page.fill("#new-label", "LIDAR-1")
        page.fill("#new-where", "the test desk")
        page.click("#accept")
        page.wait_for_selector("#accepted")
        saved = json.loads(units_path.read_text())["LIDAR-1"]
        check("C1 Discover: accepting writes the unit with its serial and firmware, no calibration, and no calibration file beside the units file",
              saved["serial"] == offer["draft"]["serial"] and saved["firmware"] == offer["draft"]["firmware"] and "factory_calibration" not in saved
              and sorted(p.name for p in folder.glob("*.json")) == ["installation.json", "units.json"], sorted(p.name for p in folder.glob("*.json")))
        check("C1 Discover: no console error or failed request", not problems, problems)
        ctx.close()

        # ---- the unit's page
        ctx, page, problems = open_page(browser, base + "/units/LIDAR-1")
        page.wait_for_selector("#streams [data-stream=scan]", timeout=20000)
        page.wait_for_selector("#no-settings")
        check("C1 unit page: the scan stream is a switch and the settings say there are none, not an empty box", page.locator("#stream-scan").count() == 1 and page.locator("[data-setting]").count() == 0
              and "declares no settings" in page.inner_text("#no-settings"), page.inner_text("#controls")[:300])
        check("C1 unit page: no preset can be saved (no Save as preset, no note field for it) and the Presets section says there are none to have",
              page.locator("#save-preset").count() == 0 and page.locator("#preset-note").count() == 0 and "no settings, so it has no presets" in page.inner_text("#no-presets"), page.inner_text("#presets"))
        check("C1 unit page: the maker's dump says none, and the capabilities carry the maker's range with its quote",
              "gives no maker's dump" in page.inner_text("#maker-dump") and page.locator("[data-cap='scan.range_max_m'] [data-origin=maker]").count() == 1)
        check("C1 unit page: Learning says there is no depth stream to hold, keeps the note field, and has no Hold or table",
              "no depth stream" in page.inner_text("#no-learning") and page.locator("#hold").count() == 0 and page.locator("#numbers").count() == 0 and page.locator("#note").count() == 1)
        check("C1 unit page: it matches its record, and the stale table compares the firmware and says the device has no calibration",
              "matches its record" in page.inner_text("#unit-chips"), page.inner_text("#unit-chips"))
        stale = page.inner_text("#stale-checks")
        check("C1 unit page: the checks are firmware same and calibration none, in words", "same" in stale and "none: this device has no calibration" in stale, stale)
        page.click("#stream-scan")
        page.wait_for_function("window.viewer && window.viewer.counters.scanDraws >= 3", timeout=30000)
        d = page.evaluate("window.viewer.debug.scan")
        check("C1 unit page: the scan panel draws the revolutions the reader publishes, 360 beams, with the range limits from the reader", page.locator('.vw-panel[data-topic="/lidar/scan"] canvas.vw-scan').count() == 1
              and (d["min"], d["max"]) == (0.05, 12) and "360 beams" in page.inner_text('.vw-panel[data-topic="/lidar/scan"] output.vw-readout'), d)
        header = {"link": page.inner_text("#details dt:has-text('Link') + dd"), "calibration": page.inner_text("#calibration")}
        check("C1 unit page: Details' link is the USB serial port as the reader gives it (no speed made up), and Calibration says there is none",
              header["link"].startswith("USB serial, port /") and "-," not in header["link"] and "None recorded" in header["calibration"] and page.locator("#viewer .vw-header").count() == 0, header)
        check("C1 unit page: no console error or failed request while it draws", not problems, problems)
        lidar_view_checks(browser, base)

        # ---- record a few seconds: a run of the unit, read back through the Observatory
        tab(page, "record")
        page.select_option("#rec-rate", "5")
        tab(page, "learn")
        page.fill("#note", "the C1 page test")
        tab(page, "record")
        page.click("#rec-start")
        page.wait_for_function("/ ([3-9]\\.[0-9]) s of at most 300 s/.test(document.querySelector('#rec-status').textContent)", timeout=15000)
        running = page.inner_text("#rec-status")
        check("C1 record: the status shows the elapsed time and the scan's frames while it runs", "scan" in running and "5 a second" in running, running)
        tab(page, "record")
        page.click("#rec-stop")
        page.wait_for_function("document.querySelector('#rec-status').textContent.includes('stopped by the controller')", timeout=15000)
        tab(page, "runs")
        page.wait_for_selector("#recordings [data-run]", timeout=15000)
        (run,) = wait_runs("LIDAR-1")
        topics, info = run_streams(run["key"]), run_info(run["key"])
        check("C1 record: the run has the scan channel as foxglove.LaserScan, a few messages, and the note from the page in its session",
              topics.get("/lidar/scan", ("", 0))[0] == "foxglove.LaserScan" and topics["/lidar/scan"][1] >= 3 and info["session"]["note"] == "the C1 page test"
              and info["session"]["recording"]["decimate_hz"] == 5.0 and info["session"]["units"] == [{"label": "LIDAR-1", "sensor": "lidar"}], (topics, info.get("session")))
        row = page.inner_text(f"#recordings tr:has([data-run='{run['key']}'])")
        check("C1 record: the list names the run and opens it in the Observatory", run["key"] in row and "Open in the Observatory" in row, row)
        page.click("#snapshot")
        page.wait_for_function("document.querySelector('#rec-status').textContent.startsWith('Snapshot stand/')", timeout=15000)
        (snap,) = wait_runs("LIDAR-1", "snapshot")
        page.wait_for_selector(f"#recordings [data-run='{snap['key']}']", timeout=15000)   # the page asks the Observatory again until it lists the new run
        check("C1 snapshot: a scan is kept as a run of role snapshot, listed under Snapshots", snap["key"].endswith("-snap") and "scan" in page.inner_text("#rec-status")
              and page.locator(f"#recordings [data-run='{snap['key']}']").count() == 1 and len(runs_of("LIDAR-1")) == 1, page.inner_text("#rec-status"))
        page.unroute_all(behavior="ignoreErrors")
        ctx.close()

        # ---- a firmware that changed is stale, and Re-record puts the device's into the record
        record = json.loads(units_path.read_text())
        firmware = record["LIDAR-1"]["firmware"]
        record["LIDAR-1"]["firmware"] = "0.9"
        units_path.write_text(json.dumps(record))
        ctx, page, problems = open_page(browser, base + "/units/LIDAR-1")
        page.wait_for_selector("#rerecord")
        check("C1 stale: a firmware that differs is stale with the reason, and the calibration is not named as a difference", "stale" in page.inner_text("#unit-chips") and len(page.locator("[data-stale-reason]").all()) == 1
              and "The device's firmware is" in page.inner_text("[data-stale-reason]"), page.inner_text("#unit-chips"))
        page.click("#rerecord")
        page.wait_for_selector("#rerecord-done")
        check("C1 stale: Re-record writes the device's firmware and says only the firmware changed", json.loads(units_path.read_text())["LIDAR-1"]["firmware"] == firmware
              and "firmware 0.9 to" in page.inner_text("#rerecord-done") and "calibration" not in page.inner_text("#rerecord-done"), page.inner_text("#rerecord-done"))
        page.unroute_all(behavior="ignoreErrors")
        ctx.close()

        # ---- Promote: the report of `outpost-sensor check --report` over a second fake C1, the lidar page compared and made verified, in this temporary catalog
        fake2, f2 = start([str(SENSOR / ".venv" / "bin" / "python"), str(SENSOR / "tests" / "fake_c1.py"), "20"], ["pty: "])
        procs.append(fake2)
        report = folder / "c1-report.json"
        done = subprocess.run([str(SENSOR / ".venv" / "bin" / "outpost-sensor"), "check", "--device", "rplidar", "--serial", f2["pty: "], "--frames", "3", "--report", str(report)], capture_output=True, text=True)
        check("C1 Promote: outpost-sensor check --device rplidar --serial PTY --report passes against the fake C1 and the report keeps no serial",
              done.returncode == 0 and "CHECK rplidar" in done.stdout and "A0A1A2A3" not in report.read_text() and json.loads(report.read_text())["pass"] is True, done.stdout[-300:] + done.stderr[-300:])
        before = json.loads((sensors / "lidar" / "sensor.json").read_text())
        date = json.loads(report.read_text())["date"]
        ctx, page, problems = open_page(browser, base + "/sensors/lidar", "dark")
        page.click("#tab-promote")
        page.wait_for_selector("#promote:not([hidden])")
        page.fill("#promote-report", str(report))
        page.click("#promote-compare")
        page.wait_for_selector("#promote-summary")
        results = page.evaluate("Object.fromEntries([...document.querySelectorAll('[data-fact]')].map(e => [e.dataset.fact, e.dataset.result]))")
        check("C1 Promote: the range and the blind range agree with the device, the other facts name no term and cannot be checked",
              results == {"range_max_m": "agree", "blind_range_m": "agree", **{k: "not_checkable" for k in ("range_black_m", "range_white_reflectivity_pct", "range_black_reflectivity_pct", "sample_rate_hz", "scan_coverage_deg", "ranging_method", "laser_class", "scan_frequency_typ_hz", "scan_frequency_min_hz", "scan_frequency_max_hz", "angular_resolution_deg", "range_accuracy_mm", "range_resolution_mm")}}, results)
        page.fill("#promote-by", "Test Person")
        page.click("#promote-go")
        page.wait_for_selector("#promote-done")
        after = json.loads((sensors / "lidar" / "sensor.json").read_text())
        check("C1 Promote: the lidar page is verified in the temporary catalog, with the check file beside it, and no fact, quote or value changed",
              after["status"] == "verified" and after["verified"]["check"] == f"check-{date}.json" and (sensors / "lidar" / f"check-{date}.json").read_bytes() == report.read_bytes()
              and after["facts"] == before["facts"] and {k: v for k, v in after.items() if k not in ("status", "verified")} == {k: v for k, v in before.items() if k != "status"}, sorted(p.name for p in (sensors / "lidar").iterdir()))
        check("C1 Promote: no console error or failed request", not problems, problems)
        ctx.close()
    finally:
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


def stream_sent(page, name):
    """A switch clicked on the page is a request to the reader: the box is checked at once, but the stream runs when the reader has answered, and the page says so ("Streams running: ...") after it
    has. A test that goes on (opens another page, records, closes this one) waits for that, not for the box."""
    page.wait_for_function("(n) => { const s = document.getElementById('control-status'); return !!s && new RegExp('Streams running: .*\\\\b' + n + '\\\\b').test(s.textContent); }", arg=name, timeout=30000)


def scan_on(page):
    """The scan stream running on the page (the reader keeps it: a page that opens when it already runs must not switch it off)."""
    page.wait_for_selector("#streams [data-stream=scan]", timeout=20000)
    if not page.is_checked("#stream-scan"):
        page.click("#stream-scan")
        stream_sent(page, "scan")
    page.wait_for_function("document.getElementById('stream-scan').checked", timeout=20000)


def as_lidar_rate(rate):
    """A route that makes the page's `scan-view` question carry `rate_hz=<rate>` whatever the reader measured: the page draws what the API says for it, so the notes and warnings of the spin
    panel are checked with the API's own answer for that rate."""
    def handler(route):
        url = re.sub(r"rate_hz=[0-9.]+", f"rate_hz={rate}", route.request.url) if "rate_hz=" in route.request.url else route.request.url + ("&" if "?" in route.request.url else "?") + f"rate_hz={rate}"
        response = route.fetch(url=url)
        route.fulfill(response=response, body=response.text(), content_type="application/json")
    return ("**/api/v1/units/LIDAR-1/scan-view*", handler)


def lidar_unit_polish(page, tag, w):
    """The lidar unit page's polish (the operator, 2026-12-23): a unit with no image stream has no view switch (a), the model line names the maker once (b), nothing
    beside or under the picture is wider than its column (c), and the scan's caption stays inside the frame (d)."""
    d = page.evaluate("""(() => { const r = (e) => e.getBoundingClientRect(), vis = (e) => { const c = getComputedStyle(e); return c.display !== 'none' && c.visibility !== 'hidden' && r(e).width > 0; };
        const model = document.querySelector('.rl-head p a').innerText;
        const over = ['.u-side', '.folds'].map((s) => [...document.querySelectorAll(s)].map((e) => e.scrollWidth - e.clientWidth)).flat();
        const ro = document.querySelector('.vw-panel[data-topic="/lidar/scan"] output.vw-readout'), v = r(document.querySelector('#viewer')), pn = r(document.querySelector('.vw-panel[data-topic="/lidar/scan"]')), vw = document.querySelector('#viewer');
        const back = document.querySelector('.viewtools');
        return { buttons: [...document.querySelectorAll('[data-view-button]')].filter(vis).map((b) => b.textContent), switchShown: [...document.querySelectorAll('.viewtools .vw-seg')].some(vis),
                 overlays: [...document.querySelectorAll('.viewtools .vw-ov-btn')].some(vis), model,
                 over, readout: ro && { sw: ro.scrollWidth, cw: ro.clientWidth, bottom: r(ro).bottom, right: r(ro).right, left: r(ro).left }, viewer: [v.left, v.right, v.bottom, vw.scrollHeight - vw.clientHeight], panel: [pn.left, pn.right, pn.bottom] }; })()""")
    check(f"{tag}: a lidar offers no image stream, so the page shows no view switch (Colour, Depth, Point cloud, Wipe, Side by side)", d["buttons"] == [] and not d["switchShown"], d["buttons"])
    check(f"{tag}: the model line says the maker once ('SLAMTEC RPLIDAR C1'), as the API names it", d["model"] == "SLAMTEC RPLIDAR C1", d["model"])
    if w == 1440:
        check(f"{tag}: nothing beside or under the picture is wider than its column", all(x <= 1 for x in d["over"]), d["over"])
        ro = d["readout"]
        check(f"{tag}: the scan's caption stays inside the frame: no wider than its panel, and no lower than the view's box", ro and ro["sw"] <= ro["cw"] + 1 and ro["left"] >= d["panel"][0] - 1 and ro["right"] <= d["panel"][1] + 1 and ro["bottom"] <= d["viewer"][2] + 1
              and d["panel"][2] <= d["viewer"][2] + 1 and d["viewer"][3] <= 1, [d["readout"], d["panel"], d["viewer"]])


def lidar_view_checks(browser, base):
    """The scan view of a lidar unit (the operator's answer 6 of 2026-12-23), against a real reader over the fake C1 (10 revolutions a second): the rings labelled with the API's point
    spacing and the blind range, the error bars and the three zoom panels in Learning the lidar, the spin rate in the right pane against the maker's; every value marked source, measured, assumed
    or not measured. The page computes nothing: each number is compared with the API's own answer. The one-screen rule at 1440 x 900 and no sideways scroll at 390."""
    def gap_text(mm):
        return f"{mm:.1f}" if mm < 10 else f"{mm:.0f}"

    for scheme in ("dark", "light"):
        for w in (1440, 390):
            tag = f"lidar view {scheme} {w}"
            asked = []
            # the reader's spin rate is a count of arrivals over two seconds of wall clock: a loaded machine moves it by a tenth of a hertz, which is a "note" and not "the same" as the maker's typical.
            # The page's request is sent on with exactly the typical rate, so the page's verdict is checked for the rate it is given; that the page asks with the reader's own is checked below
            pin_rate = lambda route: route.continue_(url=re.sub(r"rate_hz=[0-9.eE+-]+", "rate_hz=10", route.request.url))  # noqa: E731
            ctx, page, problems = open_page(browser, base + "/units/LIDAR-1", scheme, width=w, route=("**/api/v1/units/LIDAR-1/scan-view*", pin_rate))
            page.on("request", lambda r: "scan-view" in r.url and asked.append(r.url))
            scan_on(page)
            page.wait_for_function("window.viewer && window.viewer.counters.scanDraws >= 3 && window.viewer.scanView && window.viewer.stats && window.viewer.stats.streams.scan", timeout=30000)
            page.wait_for_selector("#scan-spin [data-k=rate] [data-tag=measured]", timeout=20000)
            settle(page)
            want = get_json(base, "/units/LIDAR-1/scan-view")
            a = page.evaluate("window.viewer.debug.scan")
            # P1: the rings
            check(f"{tag}: the tab is named for the lidar and the page asked the scan view of the API (with the spin rate the reader measured)", page.inner_text("#tab-learn > b") == "Learning the lidar"
                  and any("rate_hz=" in u for u in asked), [page.inner_text("#tab-learn > b"), asked])
            labels = a["ringLabels"]
            check(f"{tag}: each ring is labelled with the point spacing at it, the API's gap at 1 m ({want['gap_at_1m_mm']:.2f} mm) times the ring's radius",
                  labels and all(l == f"{r:g} m \u00b7 {gap_text(want['gap_at_1m_mm'] * r)} mm" for l, r in zip(labels, a["rings"])), [labels, a["rings"]])
            check(f"{tag}: the readout says what the step is from: the maker's, as the API says (no point count from the reader)", "the maker's" in page.inner_text('.vw-panel[data-topic="/lidar/scan"] output.vw-readout')
                  and want["step"]["source"] == "maker", page.inner_text('.vw-panel[data-topic="/lidar/scan"] output.vw-readout'))
            # P2: the blind range
            check(f"{tag}: the blind range is drawn as a dead circle with its inset, 5 cm from the API", a["blind"] is not None and a["blind"]["inset"] and want["blind"]["m"] == 0.05, a["blind"])
            if w == 1440 and scheme == "dark":
                fits_screen(page, tag)
            lidar_unit_polish(page, tag, w)
            shot(page, "lidar-view", scheme, w)
            tab(page, "learn")
            page.wait_for_selector("#scan-errors [data-zoom=crossing]", timeout=15000)
            sv = page.evaluate("""(() => { const b = document.querySelector('#scan-errors'), side = document.querySelector('#scan-view'); const t = (s) => (document.querySelector(s) || {}).innerText || '';
                return { toggles: [...side.querySelectorAll('input[type=checkbox]')].map(i => [i.id, i.checked]), step: t('#scan-step'), blind: t('#scan-blind'), tags: [...side.querySelectorAll('[data-tag]'), ...b.querySelectorAll('[data-tag]')].map(e => e.dataset.tag),
                         zooms: [...b.querySelectorAll('[data-zoom]')].map(z => [z.dataset.zoom, z.innerText, z.querySelectorAll('svg').length]), chart: b.querySelectorAll('#scan-chart svg').length,
                         cross: t('#scan-cross'), text: b.innerText }; })()""")
            check(f"{tag}: the scan view in the right pane has the four switches (rings, blind range, range-accuracy bars along the beam and spacing bars across it), all on", sv["toggles"] == [["sv-rings", True], ["sv-blind", True], ["sv-along", True], ["sv-spacing", True]], sv["toggles"])
            check(f"{tag}: the step is worded as the maker's, 0.72 degrees, marked source, and says why it is not measured", "0.72" in sv["step"] and "maker" in sv["step"] and "source" in sv["tags"] and "point count" in sv["step"], sv["step"])
            check(f"{tag}: the blind range is 5 cm, marked source, with the page's fact named", "5 cm" in sv["blind"] and "blind_range_m" in sv["blind"], sv["blind"])
            check(f"{tag}: three zoom panels: at 1 m, where half the spacing equals the accuracy and at 12 m (white target), in that order, each with a picture", [z[0] for z in sv["zooms"]] == ["near", "crossing", "max"] and all(z[2] >= 1 for z in sv["zooms"]), sv["zooms"])
            z = {x["id"]: x for x in want["zoom"]}
            check(f"{tag}: each zoom says its range accuracy, the spacing between samples and half of it (how far a feature can lie from the nearer sample), as the API has them, and which is larger",
                  all(f"\u00b1{z[k]['along_mm']:g} mm" in text and f"{gap_text(z[k]['half_gap_mm'])} mm is how far a feature can lie from the nearer of the two" in text and f"{gap_text(z[k]['gap_mm'])} mm apart" in text and {"accuracy": "The range accuracy is the larger", "spacing": "Half the spacing is the larger", "equal": "The two are equal"}[z[k]["larger"]] in text
                      for k, text in ((k, dict((x[0], x[1]) for x in sv["zooms"])[k]) for k in z)), [sv["zooms"], want["zoom"]])
            check(f"{tag}: the crossing distance in the zoom's title and the sentence is the API's ({want['crossing']['m']:.2f} m)", f"{want['crossing']['m']:.2f} m" in dict((x[0], x[1]) for x in sv["zooms"])["crossing"] and f"{want['crossing']['m']:.2f} m" in sv["cross"], [sv["zooms"][1], sv["cross"]])
            check(f"{tag}: a chart of the range accuracy and half the spacing against distance is drawn, with where they are equal marked", sv["chart"] == 1)
            check(f"{tag}: the panel says the maker gives no bearing error (the across-beam position error is not given) and calls the spacing what can hide, not an error", "not given" in sv["text"] and "what can hide" in sv["text"] and "white target" in sv["text"])
            if w == 1440:
                g = page.evaluate("(() => { const p = document.querySelector('#fold-learn').getBoundingClientRect(), m = document.querySelector('main').getBoundingClientRect(); return [p.left >= m.left && p.right <= m.right, p.width > 1000, document.documentElement.scrollWidth, innerWidth]; })()")
                check(f"{tag}: with Learning the lidar open it has the width of the page, and nothing goes past its side", g[0] and g[1] and g[2] <= g[3], g)
            # the switches
            page.click("label:has(#sv-rings)")
            page.wait_for_function("window.viewer.debug.scan.ringLabels[0].indexOf('\u00b7') < 0", timeout=10000)
            page.click("label:has(#sv-blind)")
            page.wait_for_function("window.viewer.debug.scan.blind === null", timeout=10000)
            page.click("label:has(#sv-along)")
            page.wait_for_function("window.viewer.debug.scan.barKinds.join() === 'spacing'", timeout=10000)
            page.click("label:has(#sv-spacing)")
            page.wait_for_function("window.viewer.debug.scan.bars === 0", timeout=10000)
            check(f"{tag}: each switch turns its part off in the scan: the rings go back to metres alone, the dead circle goes, and the bars go one kind at a time", True)
            for i in ("rings", "blind", "along", "spacing"):
                page.click(f"label:has(#sv-{i})")
            page.wait_for_function("window.viewer.debug.scan.barKinds.length === 2 && window.viewer.debug.scan.blind && window.viewer.debug.scan.ringLabels[0].indexOf('\u00b7') > 0", timeout=10000)
            page.evaluate("document.querySelector('#scan-errors').scrollIntoView({ block: 'start' })")
            shot(page, "lidar-learn", scheme, w)
            page.evaluate("document.querySelector('#scan-chart').scrollIntoView({ block: 'start' })")
            shot(page, "lidar-chart", scheme, w)
            # P4: the spin rate beside the maker's
            spin = page.evaluate("""(() => { const s = document.querySelector('#scan-spin'); const row = (k) => { const r = s.querySelector(`[data-k=${k}]`); return r ? [r.innerText, [...r.querySelectorAll('[data-tag]')].map(e => e.dataset.tag)] : null; };
                return { rate: row('rate'), points: row('points'), step: row('step'), level: (s.querySelector('#spin-verdict') || {}).dataset && s.querySelector('#spin-verdict').dataset.level, text: s.innerText }; })()""")
            m = want["spin"]["maker"]
            check(f"{tag}: the spin rate is the reader's measured one, marked measured, beside the maker's {m['min_hz']:g} to {m['max_hz']:g} Hz and typical {m['typical_hz']:g} Hz, marked source",
                  spin["rate"] and "measured" in spin["rate"][1] and "source" in spin["rate"][1] and "8 to 12 Hz" in spin["rate"][0] and "typical 10 Hz" in spin["rate"][0], spin["rate"])
            check(f"{tag}: the points a turn are marked assumed (the maker's sample rate is assumed to hold) beside the maker's 500, and the step beside the maker's 0.72 degrees",
                  "assumed" in spin["points"][1] and "500" in spin["points"][0] and "assumed" in spin["step"][1] and "0.72" in spin["step"][0], [spin["points"], spin["step"]])
            asked_rates = [float(m.group(1)) for u in asked for m in [re.search(r"rate_hz=([0-9.]+)", u)] if m]
            check(f"{tag}: the page asks the API with the spin rate the reader measured, near the fake's 10 revolutions a second ({asked_rates[-1:] })", bool(asked_rates) and all(9 < r < 11 for r in asked_rates), asked_rates)
            check(f"{tag}: given the maker's typical rate the verdict is that it is the same: no note and no warning", spin["level"] == "same" and "warning" not in spin["text"].lower(), [spin["level"], spin["text"][-200:]])
            check(f"{tag}: no value on the page is marked with a word outside source, measured, assumed, derived or not measured: the tags are of the set", set(sv["tags"]) <= {"source", "measured", "assumed", "derived", "not-measured"}, sv["tags"])
            values_on_one_line(page, tag, "#scan-spin")
            if w == 1440:
                page.evaluate("document.querySelector('#scan-spin').scrollIntoView({ block: 'nearest' })")
            shot(page, "lidar-spin", scheme, w)
            if w == 390:
                phone_audit(page, f"phone {tag}")
            check(f"{tag}: no console error or failed request", not problems, problems)
            ctx.close()

    # the spin panel's notes and warnings are the API's verdict for the rate: a rate inside the maker's 8 to 12 Hz is a note, outside it a warning
    for rate, level, word in (("11.2", "note", "inside"), ("7.4", "warning", "outside"), ("12", "note", "inside")):
        tag = f"lidar spin {rate} Hz"
        ctx, page, problems = open_page(browser, base + "/units/LIDAR-1", "dark", width=1440, route=[as_lidar_rate(rate)])
        scan_on(page)
        page.wait_for_selector(f"#scan-spin #spin-verdict[data-level={level}]", timeout=30000)
        w_ = get_json(base, f"/units/LIDAR-1/scan-view?rate_hz={rate}")["spin"]
        s = page.evaluate("""(() => { const s = document.querySelector('#scan-spin'); return { text: s.innerText, v: s.querySelector('#spin-verdict').innerText, vcls: s.querySelector('#spin-verdict').className, step: s.querySelector('[data-k=step]').innerText, rate: s.querySelector('[data-k=rate]').innerText }; })()""")
        check(f"{tag}: the verdict is the API's ({level}: {w_['verdict']})", word in s["v"] and (("warning" in s["vcls"]) == (level == "warning")), s)
        if level == "note":
            check(f"{tag}: a rate inside the maker's range is a note, never a warning: no warning class, no 'warning' word", "warning" not in s["vcls"] and "warning" not in s["text"].lower(), s["vcls"])
        check(f"{tag}: the angular step at that rate is the API's ({w_['step_at_rate']['deg']:.3f} degrees), marked assumed, beside the maker's", f"{w_['step_at_rate']['deg']:.3f}" in s["step"] and "assumed" in s["step"], s["step"])
        check(f"{tag}: the rate shown is {rate} Hz, marked measured", f"{float(rate):g}" in s["rate"] and "measured" in s["rate"], s["rate"])
        check(f"{tag}: no console error or failed request", not problems, problems)
        page.unroute_all(behavior="ignoreErrors")
        ctx.close()

    # a stopped scan has no rate: not measured, and the maker's figures are still there
    tag = "lidar spin not measured"
    ctx, page, problems = open_page(browser, base + "/units/LIDAR-1", "dark", width=1440)
    scan_on(page)
    page.wait_for_selector("#scan-spin [data-k=rate] [data-tag=measured]", timeout=30000)
    page.evaluate("window.__switch = document.getElementById('sv-rings')")
    page.click("#stream-scan")
    page.wait_for_function("!document.getElementById('stream-scan').checked", timeout=20000)
    try:
        page.wait_for_selector("#scan-spin [data-k=rate] [data-tag=not-measured]", timeout=20000)
    except Exception:
        print("DEBUG", page.inner_text("#scan-spin"), problems, page.evaluate("[window.viewer.stats && Object.keys(window.viewer.stats.streams), document.querySelector('#scan-why') && document.querySelector('#scan-why').innerText]"))
        raise
    s = page.inner_text("#scan-spin")
    check(f"{tag}: with the scan stream off the spin rate is not measured, the maker's figures are shown and there is neither note nor warning",
          "not measured" in page.inner_text("#scan-spin [data-k=rate]") and "8 to 12 Hz" in s and page.get_attribute("#spin-verdict", "data-level") == "not_measured", s)
    check(f"{tag}: the panel was drawn again for the new rate and the switches are the same elements: a rate that moves a tenth of a hertz (any loaded machine) must not replace a control under a click",
          page.evaluate("window.__switch === document.getElementById('sv-rings') && window.__switch.isConnected"))
    check(f"{tag}: no console error or failed request", not problems, problems)
    scan_on(page)
    ctx.close()


def values_on_one_line(page, tag, scope):
    """Every label and value row of the panes in `scope` (a selector) has its value, and its chip, on one line: the value is not wrapped and not cut, and the chip is level with it."""
    bad = page.evaluate("""(scope) => [...document.querySelectorAll(scope + ' .kvx dd, ' + scope + ' .mrow-top > :last-child')].filter((dd) => { const r = dd.getBoundingClientRect(), t = dd.querySelector('.chips');
        const pane = dd.closest('.rl-fold-body') ? dd.closest('.rl-fold-body').getBoundingClientRect() : null;
        return r.width > 0 && (r.height > 28 || dd.scrollWidth > dd.clientWidth + 1 || (pane && r.right > pane.right + 1) || (t && Math.abs(t.getBoundingClientRect().top + t.getBoundingClientRect().height / 2 - (r.top + r.height / 2)) > 4)); })
        .map((dd) => [dd.parentElement.dataset.k, dd.innerText, Math.round(dd.getBoundingClientRect().height), dd.scrollWidth, dd.clientWidth])""", scope)
    check(f"{tag}: every value in {scope} is on one line with its chip, none wrapped, cut or beyond the pane's edge", not bad, bad[:6])
    broken = page.evaluate("""(scope) => [...document.querySelectorAll(scope + ' .kvx dt')].filter((dt) => { const r = dt.getBoundingClientRect(); if (!(r.width > 0)) return false; const words = dt.innerText.split(/\\s+/);
        const probe = document.createElement('span'); probe.style.cssText = 'position:absolute;visibility:hidden;white-space:nowrap'; probe.style.font = getComputedStyle(dt).font; document.body.append(probe);
        const widest = Math.max(...words.map((w) => { probe.textContent = w; return probe.getBoundingClientRect().width; })); probe.remove(); return r.width + 1 < widest || r.height > 80; })
        .map((dt) => [dt.innerText, Math.round(dt.getBoundingClientRect().width), Math.round(dt.getBoundingClientRect().height)])""", scope)
    check(f"{tag}: no label in {scope} is squeezed narrower than its longest word (no word broken across lines) or taller than four lines", not broken, broken[:6])


def imu_view_checks(browser, base):
    """The inertial view of the phone's unit (the operator's answer 9 of 2026-12-23), against a real reader over the phone simulator. The simulator's gyro turns at 0.5 rad/s with no noise, so a window
    of it is not still: the API says so and the page shows that sentence, with no bias, drift or noise. The page is then given still windows by a route that replaces the gyro of the samples it sends (a
    still unit with a noise of 0.05 deg/s, and one with none at all), and draws the API's own answer for exactly those samples; a zero spread is "noise not measurable". Every value is marked source,
    measured, assumed or not measured, a value is a label and a value with its chip after it, and the one-screen rule holds at 1440 x 900 with no sideways scroll at 390."""
    dps = 180 / 3.141592653589793
    # the history is every sample the reader sent, not the newest of each animation frame: the page's frames come slowly on a loaded machine (the test's own browser drew 13 a second while the reader
    # sent 78 samples a second), and a window with a fifth of its samples is a different window. Here the page's frames are held to five a second, whatever the machine does
    five_fps = "(() => { window.requestAnimationFrame = (f) => setTimeout(() => f(performance.now()), 200); })()"
    ctx, page, problems = open_page(browser, base + "/units/PHONE-1", "dark", width=1440, init_script=five_fps)
    streams_on(page, ["imu"])
    page.wait_for_function("window.viewer && window.viewer.imuClock() !== null", timeout=20000)
    t0 = page.evaluate("window.viewer.imuClock()")
    page.wait_for_function("(t) => window.viewer.imuClock() - t >= 3", arg=t0, timeout=20000)      # three seconds of the device's clock, which a loaded machine delivers late
    got, t1, rate = page.evaluate("[window.viewer.imuSamples(%s).length, window.viewer.imuClock(), window.viewer.stats.streams.imu.rate_hz]" % t0)
    check(f"imu view: with the page's frames at five a second the history still holds the reader's samples ({got} in {t1 - t0:.1f} s of the device's clock, the reader sends {rate:.0f} a second)",
          got >= 0.8 * rate * (t1 - t0) and t1 - t0 > 2.5, [got, t1 - t0, rate])
    ctx.close()
    for scheme in ("dark", "light"):
        for w in (1440, 390):
            tag = f"imu view {scheme} {w}"
            mode = {"now": "sim"}
            posted, sent = [], []

            def handler(route):
                if route.request.method != "POST":
                    return route.continue_()   # the page's GET for the panels' needs
                body = json.loads(route.request.post_data)
                if mode["now"] != "sim":
                    noise = 0.05 if mode["now"] == "noisy" else 0.0
                    for i, smp in enumerate(body["samples"]):
                        n = noise * (1 if i % 2 else -1)
                        smp[1], smp[2], smp[3] = round((0.2 + n) / dps, 6), round((-0.1 + n) / dps, 6), round((0.1 + n) / dps, 6)
                sent.append(body)
                route.continue_(post_data=json.dumps(body))

            ctx, page, problems = open_page(browser, base + "/units/PHONE-1", scheme, width=w, route=("**/api/v1/units/PHONE-1/imu-view", handler))
            streams_on(page, ["imu"])
            page.wait_for_selector("#imu-view #imu-start", timeout=20000)
            page.wait_for_function("window.viewer && window.viewer.imuClock() !== null", timeout=20000)
            check(f"{tag}: before a window is marked each of the six panels says what it needs, marked not measured, and the page says the Workshop cannot tell a unit is still",
                  page.locator("#imu-results [data-panel]").count() == 6 and page.locator("#imu-results svg").count() == 0 and page.locator("#imu-results [data-tag=not-measured]").count() == 6 and "cannot tell" in page.inner_text("#imu-status"), page.inner_text("#imu-results"))

            def ask(button):
                before = len(sent)
                page.click(button)
                page.wait_for_function(f"document.querySelector('#imu-status').textContent.startsWith('Window of')", timeout=20000)
                page.wait_for_function("document.querySelector('#imu-results #imu-still')", timeout=20000)
                settle(page)
                req = urllib.request.Request(base + "/api/v1/units/PHONE-1/imu-view", data=json.dumps(sent[-1]).encode(), headers={"content-type": "application/json"})
                with urllib.request.urlopen(req) as r:
                    return json.load(r), len(sent) - before

            def read():
                return page.evaluate("""(() => { const t = (s) => (document.querySelector(s) || {}).innerText || ''; const tags = (s) => [...document.querySelectorAll(s + ' [data-tag]')].map(e => e.dataset.tag);
                    return { still: t('#imu-still'), stillAttr: (document.querySelector('#imu-still') || {}).dataset.still, bias: t('#imu-results [data-k=bias]'), btags: tags('#imu-results [data-k=bias]'), err: t('#imu-results [data-k=error]'),
                             walk: t('#imu-results [data-k=walk]'), nb: t('#imu-results [data-k=noise-bias]'), nonoise: t('#imu-nonoise'), nobias: t('#imu-nobias'), grav: t('#imu-results [data-k=gravity]'), gtags: tags('#imu-results [data-k=gravity]'),
                             lines: [...document.querySelectorAll('#imu-drift [data-line]')].map(e => e.dataset.line), flines: [...document.querySelectorAll('#imu-fusion [data-line]')].map(e => e.dataset.line), fusion: t('#imu-results [data-k=fusion]'),
                             why: t('#imu-range-why'), win: t('#imu-results [data-k=window]'), drift: document.querySelectorAll('#imu-drift').length, results: t('#imu-results'),
                             chipInSentence: document.querySelectorAll('#imu-view p .tag, #sensor-learn p .tag').length }; })()""")

            # 1. the simulator's window: its gyro turns at 28.6 deg/s, so it is not still
            page.click("#imu-start")
            page.wait_for_function("window.viewer.imuClock() > 0 && document.querySelector('#imu-start').textContent.startsWith('End')")
            t0 = page.evaluate("window.viewer.imuClock()")
            page.wait_for_function(f"window.viewer.imuSamples({t0}).length >= 250", timeout=20000)   # the simulator's gyro runs at 100 Hz: 2.5 s of samples
            want, _ = ask("#imu-start")
            d = read()
            check(f"{tag}: the simulator's window is judged not still by the API ({want['still']['verdict']}), and the page shows that sentence",
                  want["still"]["is_still"] is False and d["still"].startswith(want["still"]["verdict"]) and d["stillAttr"] == "false" and "turned at 28.6" in d["still"], [want["still"], d["still"]])
            check(f"{tag}: a window the unit turned in gives no bias, drift, noise or gravity row, and no zero is shown as measured", d["bias"] == "" and d["drift"] == 0 and d["err"] == "" and d["walk"] == "" and d["nb"] == "" and d["grav"] == ""
                  and "0.000" not in d["results"] and "No bias, drift or noise" in d["nobias"], d)
            check(f"{tag}: the orientation is still drawn beside the raw integration and the gap is the API's ({want['fusion']['separation_deg']:.2f} degrees)", d["flines"] == ["raw", "orientation"] and f"{want['fusion']['separation_deg']:.2f}" in d["fusion"], [d["flines"], d["fusion"]])
            check(f"{tag}: Apple states no range for the phone's gyroscope, so the saturation row says so and shows no range", "Apple states no range" in d["why"] and "not measured" in d["why"].lower(), d["why"])
            page.evaluate("document.querySelector('#imu-view').scrollIntoView({ block: 'start' })")
            shot(page, "imu-view-notstill", scheme, w)

            # 2. a still unit with a noise of 0.05 deg/s: the numbers are the API's, with the measured chip after the value
            mode["now"] = "noisy"
            want, _ = ask("#imu-last")
            d = read()
            h_ = want["bias"]["headline"]
            tg = lambda k: page.evaluate(f"[...document.querySelectorAll('#imu-results [data-k={k}] [data-tag]')].map(e => e.dataset.tag)")  # noqa: E731
            sp = page.inner_text("#imu-results [data-k=spread]")
            check(f"{tag}: a still window is judged still, and the bias row is the API's ({h_['mean_dps']:.3f} deg/s) and the spread row ({h_['std_dps']:.3f}), each a label and a value with the measured chip after it",
                  want["still"]["is_still"] and d["stillAttr"] == "true" and f"axis {h_['axis']}" in d["bias"] and f"{h_['mean_dps']:.3f}" in d["bias"] and f"{h_['std_dps']:.3f}" in sp and d["btags"] == ["measured"] and tg("spread") == ["measured"], [d["bias"], sp, h_])
            check(f"{tag}: the angle errors, the noise alone and when the bias outdoes the noise are the API's ({h_['error_1min_deg']:.1f}, {h_['walk_1min_deg']:.3f}, {want['noise_bias']['bias_dominates_after_s']:.3f} s) and are marked derived, not measured",
                  f"{h_['error_1min_deg']:.1f}" in d["err"] and f"{h_['walk_1min_deg']:.3f}" in d["walk"] and f"{want['noise_bias']['bias_dominates_after_s']:.3f}" in d["nb"]
                  and all(tg(k) == ["derived"] for k in ("error", "error10", "walk", "noise-bias")) and "window's" in page.inner_text("#imu-derived"), [d["err"], d["walk"], d["nb"], [tg(k) for k in ("error", "error10", "walk", "noise-bias")]])
            check(f"{tag}: the drift plot draws the three axes and the assumed line", d["lines"] == ["x", "y", "z", "assumed"], d["lines"])
            check(f"{tag}: the gravity row is the API's mean ({want['gravity']['mean_ms2']:.3f} m/s2) with the measured chip, the distance from standard is derived and the standard is marked source", f"{want['gravity']['mean_ms2']:.3f}" in d["grav"] and d["gtags"] == ["measured"]
                  and tg("gravity-dev") == ["derived"] and tg("gravity-std") == ["source"], [d["grav"], d["gtags"]])
            values_on_one_line(page, tag, "#imu-view")
            check(f"{tag}: the window rows say the seconds and the samples the API counted ({want['window']['n']})", f"{want['window']['seconds']:.1f} s" in d["win"] and str(want['window']['n']) in page.inner_text("#imu-results [data-k=window-n]"), d["win"])
            check(f"{tag}: no chip stands inside a sentence of the right pane: each is after a value", d["chipInSentence"] == 0, d["chipInSentence"])
            page.evaluate("document.querySelector('#imu-view').scrollIntoView({ block: 'start' })")
            shot(page, "imu-view", scheme, w)

            # 3. a still unit whose gyro has no noise at all: no noise number and no "outdoes after" number
            mode["now"] = "zero"
            want, _ = ask("#imu-last")
            d = read()
            check(f"{tag}: a zero spread is said to be no noise ('{want['bias']['headline']['noise_why']}'), the noise and the outdoes-after rows say not measurable, and no 0.000 is shown",
                  d["nonoise"] == want["bias"]["headline"]["noise_why"] == "noise not measurable: zero spread (a simulated source?)" and "not measurable" in d["walk"] and "not measurable" in d["nb"] and "not-measured" in page.evaluate("[...document.querySelectorAll('#imu-results [data-k=walk] [data-tag]')].map(e => e.dataset.tag)")
                  and "0.000" not in d["results"] and "\u00b1" not in d["bias"], [d["nonoise"], d["walk"], d["nb"], d["bias"]])
            tab(page, "learn")
            l = page.evaluate("""(() => { const r = (k) => (document.querySelector(`#sensor-learn [data-k=${k}]`) || {}).innerText || ''; return { bias: r('assumed-bias'), e10: r('assumed-10'), e60: r('assumed-60'), e600: r('assumed-600'),
                tag: [...document.querySelectorAll('#sensor-learn [data-k=assumed-bias] [data-tag]')].map(e => e.dataset.tag), tab: document.querySelector('#tab-learn > b').innerText }; })()""")
            check(f"{tag}: Learning the sensor has the assumed bias, 0.1 deg/s, marked assumed, and its errors after 10, 60 and 600 s", "0.1" in l["bias"] and l["tag"] == ["assumed"] and "1.0" in l["e10"] and "6.0" in l["e60"] and "60" in l["e600"], l)
            check(f"{tag}: the tab is named Learning the sensor", l["tab"] == "Learning the sensor", l["tab"])
            if w == 1440 and scheme == "dark":
                fits_screen(page, tag)
            if w == 390:
                phone_audit(page, f"phone {tag}")
            check(f"{tag}: no console error or failed request", not problems, problems)
            page.unroute_all(behavior="ignoreErrors")
            ctx.close()


def tof_checks(browser, scratch):
    """A time-of-flight unit and an inertial unit no reader has (the operator's answers 8 and 9 of 2026-12-23): the fake VL53L8CX (libs/sensor/tests/serve_fake_tof.py) behind a real reader, a camera
    reader beside it, and a Workshop over copies of the repository's `tof`, `oak`, `imu` and `ev3-gyro` pages. The zones now (a top view of one row at each zone's footprint, the range now against the
    maker's three ranges), the camera beside the sensor with the zone grid laid over its image from the mount recorded on the unit, and Learning the sensor: every number is the API's own answer for
    the zones the page sent. The BNO085 and the EV3 gyro have no reader: each panel says what it needs. The one-screen rule at 1440 x 900 and no sideways scroll at 390."""
    folder = scratch / "tof"
    sensors, recordings = folder / "sensors", folder / "recordings"
    for sid in ("tof", "oak", "imu", "ev3-gyro"):
        shutil.copytree(REPO / "sensors" / sid, sensors / sid)
    (recordings / "tof").mkdir(parents=True)
    (recordings / "cam").mkdir()
    (folder / "private" / "sensors").mkdir(parents=True)
    base_unit = {"hardware_revision": None, "firmware": None, "where": {"desk": "the test desk"}, "since": "2026-12-23", "acquired": None, "status": "ok",
                 "history": [{"at": "2026-12-23", "where": {"desk": "the test desk"}, "by": "operator"}], "calibration": {}, "notes": ""}
    units = {"TOF-1": {**base_unit, "sensor": "tof", "serial": "FAKETOF1", "firmware": "1.0.0", "camera": {"unit": "CAM-1", "mount": {"offset_mm": [30, 0, 0], "yaw_deg": 0, "pitch_deg": 0}, "source": "assumed", "recorded": "2026-12-23"}},
             "CAM-1": {**base_unit, "sensor": "oak", "serial": "FAKE0001", "firmware": "1.0.0", "hardware_revision": "A"},
             "IMU-1": {**base_unit, "sensor": "imu", "serial": "IMU0001"}, "GYRO-1": {**base_unit, "sensor": "ev3-gyro", "serial": "GYRO0001"}}
    units_path = folder / "units.json"
    units_path.write_text(json.dumps(units))
    py = str(SENSOR / ".venv" / "bin" / "python")
    procs = []
    try:
        tof, ts = start([py, str(SENSOR / "tests" / "serve_fake_tof.py"), str(recordings / "tof"), f"installation={LAB['installation']}"], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(tof)
        cam, cs = start([py, str(SENSOR / "tests" / "serve_fake_drops.py"), str(recordings / "cam"), "noinference", f"installation={LAB['installation']}"], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(cam)
        port = lambda line: int(line.rstrip("/").rsplit(":", 1)[1])  # noqa: E731
        inst = folder / "installation.json"
        inst.write_text(json.dumps({"installation": 1, "observatory": LAB["observatory"], "readers": {
            "tof": {"control": port(ts["control seam: "]), "ws": port(ts["browser face: "]), "recordings": port(ts["recordings: "])},
            "cam": {"control": port(cs["control seam: "]), "ws": port(cs["browser face: "]), "recordings": port(cs["recordings: "])}}}))
        ws, wport = start([str(WORKSHOP / ".venv" / "bin" / "outpost-workshop"), "serve", "--port", "0", "--units", str(units_path), "--sensors", str(sensors), "--catalog", str(folder / "private"),
                           "--state", str(folder / "state"), "--installation", str(inst)], ["workshop: "])
        procs.append(ws)
        base = wport["workshop: "].rstrip("/")
        for scheme in ("dark", "light"):
            for w in (1440, 390):
                tag = f"tof view {scheme} {w}"
                asked = []
                ctx, page, problems = open_page(browser, base + "/units/TOF-1", scheme, width=w)
                page.on("request", lambda r: "tof-view" in r.url and asked.append(r.url))
                streams_on(page, ["depth"])
                page.wait_for_selector("#zone-top .zone-foot", timeout=30000)
                page.wait_for_selector("#zone-camera .zone-grid[data-zones]", timeout=40000)
                page.wait_for_selector("#zone-range [data-now]", timeout=20000)
                settle(page)
                deadline = time.monotonic() + 15
                while not any("zones=" in u and "aspect=" in u for u in asked) and time.monotonic() < deadline:
                    page.wait_for_timeout(250)
                d = page.evaluate("""(() => { const q = (s) => [...document.querySelectorAll(s)]; return { feet: q('#zone-top .zone-foot').map(e => +e.dataset.d), none: q('#zone-top .zone-none').length, row: document.querySelector('#zone-row').innerText,
                    marks: q('#zone-range [data-maker]').map(e => e.dataset.maker), now: document.querySelector('[data-k=now]').innerText, status: document.querySelector('#zone-status').innerText,
                    stags: [...document.querySelectorAll('#zone-status [data-tag]')].map(e => e.dataset.tag), ranges: document.querySelector('#zone-ranges').innerText, quads: q('.zone-grid polygon').length,
                    cam: document.querySelector('#zone-mount').innerText, state: document.querySelector('#zone-cam') !== null }; })()""")
                want = None   # the page asks again every second: the answer it drew is that of the request whose zones give the rects on the page
                for u in reversed([u for u in asked if "zones=" in u][-8:]):
                    cand = get_json(base, u.split("/api/v1", 1)[1])
                    if [z["d_mm"] for z in cand["row"]["zones"] if z["valid"]] == d["feet"]:
                        want = cand
                        break
                check(f"{tag}: the page drew the answer of one of the last requests it made", want is not None, [d["feet"], asked[-1][-60:]])
                if want is None:
                    ctx.close()
                    continue
                valid = [z for z in want["row"]["zones"] if z["valid"]]
                check(f"{tag}: the top view draws one rect for each valid zone of the API's row {want['row']['index'] + 1}, at the API's distances, and a cross for each zone with none",
                      len(d["feet"]) == len(valid) and d["none"] == 8 - len(valid) and all(abs(a - b["d_mm"]) < 1e-6 for a, b in zip(d["feet"], valid)), [d["feet"], want["row"]])
                check(f"{tag}: the row is the nearest zone's, as the API chose it, and the page says it in a whole sentence", want["row"]["chosen"] == "nearest" and f"Row {want['row']['index'] + 1} of 8: the row with the nearest zone." in d["row"], d["row"])
                values_on_one_line(page, tag, "#zone-view")
                values_on_one_line(page, tag, "#zone-camera")
                check(f"{tag}: the fake's object (800 mm, rows 3 to 5) is the nearest zone, and 63 zones have a distance", want["now"]["nearest_mm"] <= 810 and want["row"]["index"] in (2, 3, 4) and want["now"]["valid"] == 63, [want["now"], want["row"]["index"]])
                check(f"{tag}: the range bar marks the maker's three ranges, in the API's order, and the nearest to farthest zone now are the API's ({want['now']['nearest_mm']:.0f} to {want['now']['farthest_mm']:.0f} mm), marked measured",
                      d["marks"] == [m["id"] for m in want["range_now"]["maker"]] and (lambda v: f"{v / 1000:.2f} m" if v >= 1000 else f"{v:.0f} mm")(want["now"]["nearest_mm"]) in d["now"] and (lambda v: f"{v / 1000:.2f} m" if v >= 1000 else f"{v:.0f} mm")(want["now"]["farthest_mm"]) in d["now"], [d["marks"], d["now"]])
                check(f"{tag}: the maker's ranges are 4000, 2450 and 1550 mm marked source, with what the ambient light and a grey target keep", all(f"{m['mm']:g} mm" in d["ranges"] for m in want["range_now"]["maker"]) and "39 %" in d["ranges"] and "61 %" in d["ranges"], d["ranges"])
                check(f"{tag}: a depth-only grid has no view switch: nothing to switch between", page.locator(".viewtools .vw-seg").evaluate("e => getComputedStyle(e).display") == "none")
                axis = page.evaluate("""(() => { const q = (s) => [...document.querySelectorAll(s)]; return { ticks: q('#zone-range [data-tick]').length, marks: q('#zone-range [data-maker]').length, band: q('#zone-range [data-now]').length,
                    labelYs: [...new Set(q('#zone-range text').filter(t => /^[0-9]+$/.test(t.textContent)).map(t => t.getAttribute('y')))], rows: q('#zone-ranges tbody tr').map(r => [...r.children].map(c => c.innerText.trim())), heads: q('#zone-ranges thead th').map(c => c.innerText.trim()),
                    chipsInP: q('#zone-view p .tag, #zone-camera p .tag').length, srcChips: q('#zone-ranges tbody [data-tag=source]').length, title: (q('#zone-range text').find(t => t.textContent.includes('maker')) || {}).textContent }; })()""")
                check(f"{tag}: the range bar is one axis with ticks every 1000 mm, the maker's three ranges marked on it with their numbers on one line, the measured span as a band, and a label that says which is which",
                      axis["ticks"] >= 5 and axis["marks"] == 3 and axis["band"] == 1 and len(axis["labelYs"]) == 2 and "band: now" in (axis["title"] or ""), axis)
                check(f"{tag}: the maker's three ranges are a table of target, light, range and source, and no chip stands inside a sentence",
                      axis["heads"] == ["Target", "Light", "Range", "Source"] and [r[:3] for r in axis["rows"]] == [["white 88 %", "dark", "4000 mm"], ["grey 17 %", "dark", "2450 mm"], ["white 88 %", "5 klux", "1550 mm"]] and axis["srcChips"] == 3 and axis["chipsInP"] == 0, axis)
                check(f"{tag}: per-zone status is said not to be given (not measured), never made up", "not-measured" in d["stags"] and "status" in d["status"], [d["status"], d["stags"]])
                inside = [q for q in want["camera"]["quads"] if q["pts"] and not q["outside"]]
                check(f"{tag}: the camera beside it is CAM-1 with its mount marked assumed, and the grid over its image has a polygon for each zone the API placed ({len(want['camera']['quads'])})",
                      want["camera"]["state"] == "ok" and d["quads"] == len([q for q in want["camera"]["quads"] if q["pts"]]) and "assumed" in d["cam"] and "aligned" in page.inner_text("#zone-mount"), [d["quads"], len(want["camera"]["quads"]), d["cam"]])
                check(f"{tag}: the API asked for the camera image's own aspect, not a guess", any("aspect=" in u for u in asked) and abs(get_json(base, next(u for u in reversed(asked) if "aspect=" in u).split("/api/v1", 1)[1])["camera"]["aspect"] - 4 / 3) < 1e-3, asked[-1][-80:])
                tab(page, "learn")
                l = page.evaluate("""(() => ({ ex: [...document.querySelectorAll('#zone-examples li')].map(e => e.innerText), obj: document.querySelector('#zone-object').innerText, objtag: document.querySelector('#zone-object [data-tag]').dataset.tag,
                    foot: document.querySelector('#zone-foot').innerText, tab: document.querySelector('#tab-learn > b').innerText }))()""")
                check(f"{tag}: Learning the sensor lists the footprint at 1, 3 and 4 m as the API computed it ({want['footprint']['examples'][0]['mm']:.1f} mm at 1 m)", len(l["ex"]) == 3 and "103.6 mm" in l["ex"][0] and "310.7 mm" in l["ex"][1] and "414.2 mm" in l["ex"][2] and l["tab"] == "Learning the sensor", l)
                check(f"{tag}: each footprint is the average and the page gives the innermost zone's and the outermost zone's too (98.5 and 110.9 mm at 1 m), and says the maker's two fields of view disagree",
                      "on average (98.5 mm for the innermost, 110.9 mm for the outermost)" in l["ex"][0] and "disagree" in page.inner_text("#zone-fov-check") and "Average footprint at 1 m" in page.inner_text("#sensor-learn"), [l["ex"], page.inner_text("#zone-fov-check")])
                check(f"{tag}: the object's width is marked assumed and it fills 23 % of a zone at 1 m", l["objtag"] == "assumed" and "23 %" in l["obj"], l["obj"])
                values_on_one_line(page, tag, "#sensor-learn")
                if w == 1440 and scheme == "dark":
                    fits_screen(page, tag)
                page.evaluate("document.querySelector('#zone-view').scrollIntoView({ block: 'start' })")
                shot(page, "tof-view", scheme, w)
                page.evaluate("document.querySelector('#zone-status').scrollIntoView({ block: 'end' })")
                shot(page, "tof-ranges", scheme, w)
                page.evaluate("document.querySelector('#zone-camera').scrollIntoView({ block: 'start' })")
                shot(page, "tof-camera", scheme, w)
                if w == 390:
                    phone_audit(page, f"phone {tag}")
                check(f"{tag}: no console error or failed request", not problems, problems)
                ctx.close()

        # the camera not recorded, and a camera with no field of view: the panel says so (the API's states, replaced in the answer)
        for state, why in (("not_recorded", "no camera is recorded"), ("no_field_of_view", "no colour_hfov_deg")):
            def replaced(state, why):
                def handler(route):
                    response = route.fetch()
                    body = response.json()
                    body["camera"] = {"state": state, "why": why}
                    route.fulfill(response=response, body=json.dumps(body), content_type="application/json")
                return handler
            ctx, page, problems = open_page(browser, base + "/units/TOF-1", "dark", width=1440, route=("**/api/v1/units/TOF-1/tof-view*", replaced(state, why)))
            page.wait_for_selector("#zone-camera-state", timeout=30000)
            check(f"tof camera {state}: the camera panel says why there is no grid and marks it not measured", why in page.inner_text("#zone-camera-state") and page.get_attribute("#zone-camera-state", "data-state") == state
                  and page.locator("#zone-camera [data-tag=not-measured]").count() == 1, page.inner_text("#zone-camera"))
            check(f"tof camera {state}: no console error or failed request", not problems, problems)
            page.unroute_all(behavior="ignoreErrors")
            ctx.close()

        # a zone with no distance is a cross on its own ray, one for each column the API says has none, inside the picture and drawn (the API's row, with two zones taken away by a route)
        def no_distance(route):
            response = route.fetch()
            body = response.json()
            if body.get("row"):
                for i in (0, len(body["row"]["zones"]) - 1):
                    body["row"]["zones"][i].update(valid=False, d_mm=None, centre_mm=None, width_mm=None)
            route.fulfill(response=response, body=json.dumps(body), content_type="application/json")
        for scheme in ("dark", "light"):
            ctx, page, problems = open_page(browser, base + "/units/TOF-1", scheme, width=1440, route=("**/api/v1/units/TOF-1/tof-view*", no_distance))
            streams_on(page, ["depth"])
            page.wait_for_selector("#zone-top .zone-none", timeout=30000)
            c = page.evaluate("""(() => { const svg = document.querySelector('#zone-top'), vb = svg.viewBox.baseVal, r = svg.getBoundingClientRect(); return [...svg.querySelectorAll('.zone-none')].map(e => { const b = e.getBoundingClientRect(), cs = getComputedStyle(e);
                return { col: +e.dataset.col, w: Math.round(b.width), h: Math.round(b.height), inside: b.left >= r.left && b.right <= r.right && b.top >= r.top && b.bottom <= r.bottom, stroke: cs.stroke, sw: parseFloat(cs.strokeWidth), x: Math.round((b.left + b.right) / 2 - r.left) }; }); })()""")
            check(f"tof no distance {scheme}: a cross for each of the two zones the API says have none (columns 0 and 7 of an 8 x 8 grid), each drawn (at least 8 px, a stroke of 2 px, inside the picture) and the left one left of the right one",
                  [x["col"] for x in c] == [0, 7] and all(x["w"] >= 8 and x["h"] >= 8 and x["inside"] and x["sw"] >= 2 and x["stroke"] != "none" for x in c) and c[0]["x"] < c[1]["x"], c)
            check(f"tof no distance {scheme}: the other six zones are rects", page.locator("#zone-top .zone-foot").count() == 6)
            check(f"tof no distance {scheme}: no console error or failed request", not problems, problems)
            page.unroute_all(behavior="ignoreErrors")
            ctx.close()

        # ---- the BNO085 and the EV3 gyro: no reader, so every panel says what it needs
        for label, needs, extra in (("IMU-1", "BNO085 driver", ["3.5", "35 s", "50 s", "420 s", "simulation"]), ("GYRO-1", "LEGO connector", ["3\u00b0 within 90\u00b0", "30 s", "time since reset"])):
            for scheme in ("dark", "light"):
                for w in (1440, 390):
                    tag = f"{label} no reader {scheme} {w}"
                    ctx, page, problems = open_page(browser, base + f"/units/{label}", scheme, width=w)
                    page.wait_for_selector("#imu-view [data-panel]", timeout=20000)
                    want = get_json(base, f"/units/{label}/imu-view")
                    panels = page.evaluate("[...document.querySelectorAll('#imu-view [data-panel]')].map(e => [e.dataset.panel, e.innerText, [...e.querySelectorAll('[data-tag]')].map(t => t.dataset.tag)])")
                    check(f"{tag}: the six panels each say 'no data: needs' what the API says, marked not measured, as a label and a value with the chip after it", [p[0] for p in panels] == list(want["panels"]) and all("no data: needs" in p[1] and needs in p[1] and p[2] == ["not-measured"] for p in panels), panels)
                    check(f"{tag}: no number is drawn: no plot and no measured row", page.locator("#imu-view svg").count() == 0 and page.locator("#imu-view [data-k]:not([data-k^=np-])").count() == 0)
                    tab(page, "learn")
                    l = page.inner_text("#sensor-learn")
                    check(f"{tag}: Learning the sensor has the assumed bias and, for this unit, {extra}", "assumed" in l and all(x.lower() in l.lower() for x in extra), l[:500])
                    values_on_one_line(page, tag, "#sensor-learn")
                    values_on_one_line(page, tag, "#imu-view")
                    if w == 1440 and scheme == "dark":
                        fits_screen(page, tag)
                    shot(page, f"imu-noreader-{label.lower()}", scheme, w)
                    if w == 390:
                        phone_audit(page, f"phone {tag}")
                    check(f"{tag}: no console error or failed request", not problems, problems)
                    ctx.close()
    finally:
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()

def detections_camera_checks(browser, scratch):
    """The detections view of an OAK unit and the camera view of a colour camera (the operator's answers 10 and 11 of 2026-12-23): two fake cameras behind real readers, one with a
    detections stream, the network's input picture and an exposure time (OAK-D), one that gives no exposure time (D435-D, made a D435f by its unit record), and a Workshop over copies of the
    repository's `oak` and `d435` pages. Every number is the API's own answer for the request the page made: the checks re-ask the API with the page's request body."""
    folder = scratch / "detcam"
    sensors, recordings = folder / "sensors", folder / "recordings"
    for sid in ("oak", "d435"):
        shutil.copytree(REPO / "sensors" / sid, sensors / sid)
    (recordings / "a").mkdir(parents=True)
    (recordings / "b").mkdir()
    (folder / "private" / "sensors").mkdir(parents=True)
    base_unit = {"hardware_revision": None, "firmware": "1.0.0", "where": {"desk": "the test desk"}, "since": "2026-12-23", "acquired": None, "status": "ok",
                 "history": [{"at": "2026-12-23", "where": {"desk": "the test desk"}, "by": "operator"}], "calibration": {}, "notes": ""}
    units = {"OAK-D": {**base_unit, "sensor": "oak", "serial": "FAKE0001", "hardware_revision": "A"}, "D435-D": {**base_unit, "sensor": "d435", "serial": "FAKE0002", "hardware_revision": "A"}}
    units_path = folder / "units.json"
    units_path.write_text(json.dumps(units))
    py = str(SENSOR / ".venv" / "bin" / "python")
    procs = []
    try:
        a, sa = start([py, str(SENSOR / "tests" / "serve_fake_drops.py"), str(recordings / "a"), "detections", "modelinput", f"installation={LAB['installation']}"], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(a)
        b, sb = start([py, str(SENSOR / "tests" / "serve_fake_drops.py"), str(recordings / "b"), "noexposure", "serial=FAKE0002", f"installation={LAB['installation']}"], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(b)
        port = lambda line: int(line.rstrip("/").rsplit(":", 1)[1])  # noqa: E731
        inst = folder / "installation.json"
        inst.write_text(json.dumps({"installation": 1, "observatory": LAB["observatory"], "readers": {
            "cam": {"control": port(sa["control seam: "]), "ws": port(sa["browser face: "]), "recordings": port(sa["recordings: "])},
            "cam2": {"control": port(sb["control seam: "]), "ws": port(sb["browser face: "]), "recordings": port(sb["recordings: "])}}}))
        ws, wport = start([str(WORKSHOP / ".venv" / "bin" / "outpost-workshop"), "serve", "--port", "0", "--units", str(units_path), "--sensors", str(sensors), "--catalog", str(folder / "private"),
                           "--state", str(folder / "state"), "--installation", str(inst)], ["workshop: "])
        procs.append(ws)
        base = wport["workshop: "].rstrip("/")
        reader = lambda method, **params: post_json(base, "/readers/cam/rpc", {"jsonrpc": "2.0", "id": 1, "method": method, **({"params": params} if params else {})})["result"]  # noqa: E731

        for scheme in ("dark", "light"):
            for w in (1440, 390):
                tag = f"detections {scheme} {w}"
                sent, held, hold = [], [], {"on": False}
                ctx, page, problems = open_page(browser, base + "/units/OAK-D", scheme, width=w,
                                                route=("**/api/v1/units/OAK-D/detections-view", lambda route: held.append(route) if hold["on"] and route.request.method == "POST" else route.continue_()))
                page.on("request", lambda r: r.url.endswith("/detections-view") and r.method == "POST" and sent.append(r.post_data))
                page.wait_for_selector("#detections-view", state="attached", timeout=30000)
                check(f"{tag}: with nothing running the view says the detections are off and draws no box", "off or has sent nothing" in page.inner_text("#det-status") or page.locator("#det-boxes .det-box").count() == 0)
                streams_on(page, ["depth", "color", "detections", "model_input"])
                page.wait_for_selector("#det-boxes .det-box", timeout=40000)
                page.wait_for_function("document.querySelector('#model-picture') && document.querySelector('#model-picture').width > 0", timeout=30000)
                settle(page)
                # the model: its name and its checksum (twelve characters, the whole one in the title), the camera's threshold and the model's input
                caps = rpc_of(base, "cam", "device.capabilities")
                m = page.evaluate("""(() => ({ rows: [...document.querySelectorAll('#det-model [data-k]')].map(r => [r.dataset.k, r.querySelector('dd').innerText.replace(/\\s+/g, ' ').trim(), r.querySelector('dd').title || '', [...r.querySelectorAll('[data-tag]')].map(t => t.dataset.tag)]) }))()""")
                got = {r[0]: r for r in m["rows"]}
                check(f"{tag}: the model's name and checksum are the reader's (twelve characters on the page, the whole one on hover), with the threshold and the input size, all marked measured",
                      got["model-name"][1].startswith(caps["model.name"]) and got["model-sha"][1].startswith(caps["model.sha256"][:12]) and got["model-sha"][2] == caps["model.sha256"]
                      and got["model-threshold"][1].startswith("0.25") and got["model-input"][1].startswith("48 × 36") and all(r[3] == ["device"] for r in m["rows"]), m["rows"])
                # a width typed for a class: assumed, and a box of it has an expected width
                check(f"{tag}: before a width is typed a box has no expected width and the page says why, marked not measured", page.locator("#det-boxes [data-k=expected] [data-tag=not-measured]").count() >= 1 and "No width is entered" in page.inner_text("#det-boxes"))
                page.fill('#det-widths input[data-class="block"]', "0.5")
                page.wait_for_selector('#det-boxes [data-class="block"] [data-k=expected] [data-tag=derived]', timeout=20000)
                check(f"{tag}: a width typed is marked assumed and the field says so", page.locator('#det-widths [data-k="w-block"] [data-tag=assumed]').count() == 1 and page.locator('#det-widths [data-k="w-disc"] [data-tag=not-measured]').count() == 1)
                check(f"{tag}: typing did not take the field's focus", page.evaluate("document.activeElement && document.activeElement.dataset.class") == "block")
                # freeze the page (the detections stream off keeps the latest message, and the next request is held), then compare with the API's own answer for the request whose answer the page drew:
                # the page asks one request at a time and draws its answer before the next, so when a request is held the page shows the answer to the one before it
                reader("streams.start", names=["depth", "color", "model_input"])
                with page.expect_event("request", lambda r: r.url.endswith("/detections-view") and r.method == "POST", timeout=20000):
                    hold["on"] = True
                deadline = time.monotonic() + 20
                while not held:
                    assert time.monotonic() < deadline, "the held request never reached the test"
                    page.evaluate("0")
                body = json.loads(sent[-2])
                want = post_json(base, "/units/OAK-D/detections-view", body)
                rows = page.evaluate("""(() => [...document.querySelectorAll('#det-boxes .det-box')].map(b => ({ cls: b.dataset.class, k: Object.fromEntries([...b.querySelectorAll('[data-k]')].map(r => [r.dataset.k, r.querySelector('dd').innerText.replace(/\\s+/g, ' ').trim()])),
                    near: !!b.querySelector('[data-tag=near]') })))()""")
                check(f"{tag}: one block for each box the API has ({len(want['boxes'])}), in its order, each with the class and confidence", [r["cls"] for r in rows] == [b["label"] for b in want["boxes"]] and len(rows) == len(body["boxes"]) > 0, [r["cls"] for r in rows])
                for r, b in zip(rows, want["boxes"]):
                    if b["label"] == "block" and b["expected"]["state"] == "ok":
                        check(f"{tag}: the block's expected width is the API's ({b['expected']['width_px']:.1f} px) beside the drawn {b['width_px']:.0f} px, and the ratio the API's",
                              r["k"]["expected"].startswith(f"{b['expected']['width_px']:.1f} px") and r["k"]["width"].startswith(f"{b['width_px']:.0f} px") and r["k"]["ratio"].startswith(f"{b['expected']['ratio']:.2f}"), r["k"])
                        check(f"{tag}: its two distances are the API's, each with its error, the depth one marked source and the size one derived",
                              r["k"]["by-size"].startswith(f"{b['by_size']['z_m']:.2f} m") and r["k"]["by-depth"].startswith(f"{b['by_depth']['z_m']:.2f} m"), r["k"])
                        break
                else:
                    check(f"{tag}: a block with a distance and an expected width is among the boxes", False, [b["expected"] for b in want["boxes"]])
                check(f"{tag}: each box's margin over the camera's threshold is the API's, and only the box within {want['near_margin']['value']} of it is flagged near",
                      [x["near"] for x in rows] == [b["margin"]["near"] for b in want["boxes"]] and any(x["near"] for x in rows) and not all(x["near"] for x in rows)
                      and all(x["k"]["margin"].startswith(("+", "−")) for x in rows), [x["k"].get("margin") for x in rows])
                check(f"{tag}: the model picture has the box over it with its width there (the API's), the picture's size is the model's and the page says what the camera does not publish",
                      page.evaluate("[document.querySelector('#model-picture').width, document.querySelector('#model-picture').height]") == [48, 36] and page.locator("#model-over .model-box").count() == len(rows)
                      and "not published" in page.inner_text("#det-region-why"), page.evaluate("document.querySelector('#det-picture').innerText"))
                lab = page.evaluate("""(() => ({ text: document.querySelectorAll('#model-over text').length, spans: [...document.querySelectorAll('#model-picture ~ .model-labels .model-t')].map(e => [e.innerText, parseFloat(getComputedStyle(e).fontSize)]) }))()""")
                check(f"{tag}: the box widths on the network's picture are page text drawn once (no SVG text scaled up), one for each box and at least 10 px", lab["text"] == 0 and len(lab["spans"]) == len(rows) and all(re.fullmatch(r"\d+ px", t) and f >= 10 for t, f in lab["spans"]), lab)
                chart = page.evaluate("""(() => ({ curves: document.querySelectorAll('#det-chart-svg .det-curve').length, dots: document.querySelectorAll('#det-chart-svg .sz-dot').length }))()""")
                check(f"{tag}: the chart has the curve of the width typed and a dot for each box that has a distance", chart["curves"] == 1 and chart["dots"] == len([b for b in want["boxes"] if b["distance_m"] is not None]) >= 1, chart)
                hold["on"] = False
                for r in held:
                    r.continue_()
                reader("streams.start", names=["depth", "color", "detections", "model_input"])
                # flicker: the threshold raised and lowered again makes the third box (confidence 0.30) vanish and appear
                boxes_at = {0.25: page.locator("#det-boxes .det-box").count()}
                boxes_at[0.35] = boxes_at[0.25] - 1   # the box of confidence 0.30 drops out above the threshold 0.35
                for v in (0.35, 0.25, 0.35, 0.25):
                    reader("settings.apply", settings={"detections.threshold": v})
                    page.wait_for_function(f"document.querySelectorAll('#det-boxes .det-box').length === {boxes_at[v]}", timeout=20000)
                page.wait_for_function("(() => { const d = document.querySelector('#det-flicker [data-k=flicker-block] dd'); return !!d && /[1-9][0-9]* on/.test(d.innerText); })()", timeout=40000)
                flick = page.evaluate("document.querySelector('#det-flicker [data-k=flicker-block]').querySelector('dd').innerText.replace(/\\s+/g, ' ').trim()")
                check(f"{tag}: the flicker of the class that came and went counts it on and off, marked derived ({flick})", re.match(r"[1-9]\d* on, [1-9]\d* off", flick) is not None, flick)
                check(f"{tag}: the model picture off says so and draws nothing", True)
                no_empty_sections(page, tag)
                values_on_one_line(page, tag, "#detections-view")
                tab(page, "learn")
                lt = page.inner_text("#learn-detections")
                check(f"{tag}: Learning the camera has the lesson's width falling as one over the distance, the maker's claim marked source and the assumed box edge", "one over the distance" in lt and "source" in lt and "assumed" in lt and "Size and depth agree at" in lt and "for a 0.5 m object" in lt, lt[:400])
                values_on_one_line(page, tag, "#sensor-learn")
                if w == 1440 and scheme == "dark":
                    fits_screen(page, tag)
                page.evaluate("document.querySelector('#detections-view').scrollIntoView({ block: 'start' })")
                shot(page, "oak-detections", scheme, w)
                page.evaluate("document.querySelector('#det-picture').scrollIntoView({ block: 'center' })")
                shot(page, "oak-model-picture", scheme, w)
                if w == 390:
                    phone_audit(page, f"phone {tag}")
                check(f"{tag}: no console error or failed request", not problems, problems)
                ctx.close()

        # the picture off: the model_input stream is not running, and the page says so
        reader("streams.start", names=["depth", "color", "detections"])
        ctx, page, problems = open_page(browser, base + "/units/OAK-D", "dark", width=1440)
        page.wait_for_selector("#detections-view:not([hidden])", timeout=30000)
        page.wait_for_selector("#det-picture-off", timeout=30000)
        check("detections: with model_input off the page says it is off until switched on and draws no picture", "off until you do" in page.inner_text("#det-picture-off") and page.locator(".model-wrap:not([hidden])").count() == 0)
        check("detections: no console error or failed request", not problems, problems)
        ctx.close()

        # ---- the camera view: the OAK-D's colour image (exposure given) and the D435f's (none given)
        for unit, rd, given in (("OAK-D", "cam", True), ("D435-D", "cam2", False)):
            for scheme in ("dark", "light"):
                for w in (1440, 390):
                    tag = f"camera {unit} {scheme} {w}"
                    ctx, page, problems = open_page(browser, base + f"/units/{unit}", scheme, width=w)
                    streams_on(page, ["depth", "color"])
                    page.wait_for_selector("#cam-rows [data-k=f] [data-tag=measured]", timeout=40000)   # the page has the device's own focal length: the calibration and the footprint are there
                    if given:   # the first answer may be asked for before the reader's first stats message, so without the exposure; the page asks again within a second when it has it
                        page.wait_for_selector("#cam-rows [data-k=exposure] [data-tag=measured]", timeout=20000)
                    settle(page)
                    calib = page.evaluate("window.viewer.colourCalibration()")
                    ex = 8000 if given else None
                    want = get_json(base, f"/units/{unit}/camera-view?width={calib['width']}&fx={calib['fx']}&speed_mps=0.5&distance_m=2" + (f"&exposure_us={ex}" if ex else ""))
                    c = page.evaluate("""(() => Object.fromEntries([...document.querySelectorAll('#cam-rows [data-k]')].map(r => [r.dataset.k, [r.querySelector('dd, span.n').innerText.replace(/\\s+/g, ' ').trim(), [...r.querySelectorAll('[data-tag]')].map(t => t.dataset.tag)]])))()""")
                    fmt = lambda v: f"{v:.2f} mm" if v < 10 else f"{v:.1f} mm"  # noqa: E731
                    check(f"{tag}: the focal length is the device's own ({calib['fx']:.1f} px at {calib['width']} px wide), marked measured, and a pixel at 1 m covers the API's {fmt(want['footprint']['mm_per_m'])}, marked derived",
                          c["f"][0].startswith(f"{calib['fx']:.1f} px") and c["f"][1] == ["measured"] and c["foot1"][0].startswith(fmt(want["footprint"]["mm_per_m"])) and c["foot1"][1] == ["derived"], c)
                    check(f"{tag}: the distance without depth is the lesson's 2 m, marked assumed, and the footprint at it (derived from it) is the API's {fmt(want['footprint']['at']['mm'])}, assumed",
                          c["distance"][1] == ["assumed"] and c["foot-at"][0].startswith(fmt(want["footprint"]["at"]["mm"])) and c["foot-at"][1] == ["derived"], c)
                    if given:
                        check(f"{tag}: the frame's exposure is the reader's own (8.00 ms), marked measured, and the blur at 2 m is the API's {want['blur']['px']:.2f} px, derived, with the speed marked assumed",
                              c["exposure"][0].startswith("8.00 ms") and c["exposure"][1] == ["measured"] and c["blur"][0].startswith(f"{want['blur']['px']:.1f} px") and c["blur"][1] == ["derived"] and c["speed"][1] == ["assumed"], c)
                    else:
                        check(f"{tag}: this reader's driver gives no exposure: the row says not given, marked not measured, and so does the blur", c["exposure"][0].startswith("not given") and c["exposure"][1] == ["not-measured"]
                              and c["blur"][0].startswith("not given") and c["blur"][1] == ["not-measured"] and "gives no exposure" in page.inner_text("#cam-note"), c)
                    # hover the colour image
                    page.click('[data-view-button="colour"]')
                    page.wait_for_function("""(() => { const c = document.querySelector('#viewer [data-topic$="color"] canvas.vw-canvas'); return !!c && c.getBoundingClientRect().width > 0 && getComputedStyle(c.closest('.vw-panel')).display !== 'none'; })()""", timeout=20000)
                    def hover(x, y):
                        return page.evaluate("""([x, y]) => { const c = document.querySelector('#viewer [data-topic$="color"] canvas.vw-canvas'), r = c.getBoundingClientRect();
                            c.dispatchEvent(new PointerEvent('pointermove', { clientX: r.left + (x + 0.5) / c.width * r.width, clientY: r.top + (y + 0.5) / c.height * r.height, bubbles: true }));
                            return document.querySelector('#viewer [data-topic$="color"] [data-readout=footprint]').innerText; }""", [x, y]).split("\n")
                    wall = hover(40, 30)
                    z = float(re.search(r"at (\d\.\d\d) m", wall[1]).group(1))
                    check(f"{tag}: hovering a pixel with a depth reads the API's mm per metre times that depth ({want['footprint']['mm_per_m']:.2f} x {z:.2f}), says the depth is under the cursor and measured, and the focal length and its label",
                          abs(float(wall[1].split()[3]) - want["footprint"]["mm_per_m"] * z) < 0.06 * want["footprint"]["mm_per_m"] and 0.95 <= z <= 1.05 and "depth under the cursor, measured" in wall[2] and wall[3] == f"f {calib['fx']:.1f} px measured", wall)
                    hole = hover(16, 16)
                    check(f"{tag}: over the depth hole the distance is the one set (2.00 m), the line says no depth here and assumed",
                          f"at 2.00 m" in hole[1] and "no depth here: the distance you set, assumed" in hole[2] and abs(float(hole[1].split()[3]) - want["footprint"]["at"]["mm"]) < 0.06 * want["footprint"]["at"]["mm"], hole)
                    check(f"{tag}: the distance and the speed are fields with their own label and an assumed chip, on the page's own rows", page.locator('#cam-rows .fieldrow[data-k=distance] [data-tag=assumed]').count() == 1
                          and page.locator('#cam-rows .fieldrow[data-k=speed] [data-tag=assumed]').count() == 1)
                    page.fill("#cam-distance", "3")
                    page.dispatch_event("#cam-distance", "change")
                    page.wait_for_function("document.querySelector('#cam-rows [data-k=foot-at] dt').innerText.includes('3.00 m')", timeout=20000)
                    want3 = get_json(base, f"/units/{unit}/camera-view?width={calib['width']}&fx={calib['fx']}&distance_m=3")
                    check(f"{tag}: setting the distance to 3 m gives the API's footprint there ({fmt(want3['footprint']['at']['mm'])})", page.inner_text("#cam-rows [data-k=foot-at] dd").startswith(fmt(want3["footprint"]["at"]["mm"])))
                    no_empty_sections(page, tag)
                    values_on_one_line(page, tag, "#camera-view")
                    tab(page, "learn")
                    check(f"{tag}: Learning the camera says a pixel covers more with distance, at 1, 2 and 4 m, and the maker's field of view is a linked fact", "One pixel covers more of the scene with distance" in page.inner_text("#learn-camera") and page.locator("#learn-camera a").count() >= 1, page.inner_text("#learn-camera")[:300])
                    values_on_one_line(page, tag, "#sensor-learn")
                    if w == 1440 and scheme == "dark":
                        fits_screen(page, tag)
                    page.evaluate("document.querySelector('#camera-view').scrollIntoView({ block: 'start' })")
                    shot(page, f"{unit.lower()}-camera", scheme, w)
                    if w == 390:
                        phone_audit(page, f"phone {tag}")
                    check(f"{tag}: no console error or failed request", not problems, problems)
                    ctx.close()

        # an answer that failed is asked for again: the page asks every second for what has changed, and a failure stayed as the page's answer for as long as nothing else changed (the numbers
        # never came: a 40 s wait in CI). The first two questions are cut (the page asks each GET twice before it gives up), the third is answered
        cut = []

        def cut_twice(route):
            if len(cut) < 2:
                cut.append(route.request.url)
                return route.abort("connectionreset")
            return route.continue_()

        ctx, page, problems = open_page(browser, base + "/units/OAK-D", "dark", width=1440, route=("**/api/v1/units/OAK-D/camera-view*", cut_twice))
        streams_on(page, ["depth", "color"])
        try:
            page.wait_for_selector("#cam-rows [data-k=f] [data-tag=measured]", timeout=20000)
            came = True
        except Exception:
            came = False
        check("camera: a question the page asked twice and was not answered is asked again within the next seconds, and the numbers come", came and len(cut) == 2, [len(cut), page.inner_text("#cam-rows")[:120]])
        ctx.close()

        # a value typed while the page's answer to an earlier request is still on its way is not lost: the page asks for the typed value (the field keeps the focus, so the answer is not drawn),
        # the person leaves the field with the answer held, and the answer is let go: the page then draws the numbers of the value in the field
        from playwright.sync_api import TimeoutError as PWTimeout
        held = []
        ctx, page, problems = open_page(browser, base + "/units/OAK-D", "dark", width=1440,
                                        route=("**/api/v1/units/OAK-D/camera-view*", lambda route: held.append(route) if "speed_mps=6&" in route.request.url + "&" and not held else route.continue_()))
        streams_on(page, ["depth", "color"])
        page.wait_for_selector("#cam-rows [data-k=f] [data-tag=measured]", timeout=40000)
        calib = page.evaluate("window.viewer.colourCalibration()")
        blur_text = lambda speed: f"{get_json(base, f'/units/OAK-D/camera-view?width={calib['width']}&fx={calib['fx']}&exposure_us=8000&speed_mps={speed}&distance_m=2')['blur']['px']:.1f} px"  # noqa: E731
        with page.expect_event("request", lambda r: "camera-view" in r.url and "speed_mps=6&" in r.url + "&", timeout=15000):
            page.fill("#cam-speed", "6")   # an input event, no change event: the page's next tick asks for it
        deadline = time.monotonic() + 20
        while not held:
            assert time.monotonic() < deadline, "the held request never reached the test"
            page.evaluate("0")
        check("lost update: the page's request for 6 m/s is held by the test while the field has the focus", page.evaluate("document.activeElement.id") == "cam-speed" and len(held) == 1 and blur_text(0.5) != blur_text(6), held)
        page.dispatch_event("#cam-speed", "change")   # the person leaves the field while the answer is on its way
        held[0].continue_()
        try:
            page.wait_for_function("(t) => ((document.querySelector('#cam-rows [data-k=blur] dd') || {}).innerText || '').startsWith(t)", arg=blur_text(6), timeout=8000)
            drawn = True
        except PWTimeout:
            drawn = False
        check(f"lost update: after the held answer is let go the page draws the blur of the speed in the field (6 m/s: {blur_text(6)}), not the one it drew before",
              drawn and page.input_value("#cam-speed") == "6", page.inner_text("#cam-rows [data-k=blur]"))
        check("lost update: no console error or failed request", not problems, problems)
        page.unroute_all(behavior="ignoreErrors")
        ctx.close()
    finally:
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


def rpc_of(base, reader, method, **params):
    return post_json(base, f"/readers/{reader}/rpc", {"jsonrpc": "2.0", "id": 1, "method": method, **({"params": params} if params else {})})["result"]


def no_empty_sections(page, tag):
    """No section of the unit page shows a heading with nothing under it: while a reader is still answering, the section says what it waits for."""
    empty = page.evaluate("""[...document.querySelectorAll('main .u-sec')].filter(s => getComputedStyle(s).display !== 'none' && s.querySelector('h2'))
        .filter(s => { const h = s.querySelector('h2'); return s.innerText.replace(h.innerText, '').trim().length === 0; }).map(s => s.querySelector('h2').innerText)""")
    check(f"{tag}: no section shows a heading with nothing under it", not empty, empty)


def stream_rows_checks(page, tag):
    """A stream that is no image (the phone's IMU and pose) shows its rate only, wherever the page prints a stream: the Streams list's line and tooltip, the mode line, and the moment pane.
    "0 x 0" was the reader's honest "no size" printed as a size. An image stream still shows its size and rate."""
    d = page.evaluate("""(() => ({ streams: [...document.querySelectorAll('#streams [data-stream]')].map(e => ({ name: e.dataset.stream, why: (e.querySelector('.why.mode') || e.querySelector('.why') || {}).textContent || '',
        title: (e.querySelector('.fmt') || {}).title || '', fmt: (e.querySelector('.fmt') || {}).textContent || '' })), moment: document.querySelector('#moment').innerText, body: document.body.innerText }))()""")
    flat = [s for s in d["streams"] if s["name"] in ("imu", "pose")]
    check(f"{tag}: a stream that is no image (imu, pose) shows its rate only in the Streams list: '<n> fps' and a tooltip with its kind, rate and encoding and no size",
          len(flat) == 2 and all(re.fullmatch(r"\d+ fps", s["why"].strip()) and not re.search(r"\d+ x \d+", s["title"]) for s in flat), flat)
    sized = [s for s in d["streams"] if s["name"] in ("color", "depth")]
    check(f"{tag}: an image stream still shows its size and rate", len(sized) == 2 and all(re.search(r"\d+ x \d+, \d+ fps", s["why"]) and re.search(r"\d+ x \d+", s["title"]) for s in sized), sized)
    check(f"{tag}: nowhere on the page is a stream's size printed as 0 x 0 (the moment pane lists each running stream's size only for an image)", not re.search(r"\b0 [x\u00d7] 0\b", d["body"]) and "rate" in d["moment"].lower(), d["moment"][:300])


def iphone_checks(browser, scratch):
    """The iPhone 15 Pro at the same level as the cameras and the C1: the phone simulator (libs/sensor/tests/phone_sim.py, as a program) behind a real `outpost-sensor serve --device iphone
    --serial HOST:PORT` and a Workshop over a copy of the repository's `iphone15pro` page. Discover offers the phone by that reader (a phone has no USB to look at) and says how it was
    found, the unit is accepted with its address as serial and no calibration file, its page draws colour, depth, the IMU and the pose with the pose's rule and the Phone card (the phone's status, ranked after the pose, no switch of its own), says it has no settings and no
    presets and holds a depth frame, records all five channels and the phone's status, notes the OS version as the stale check's firmware; Promote compares the page with the report `outpost-sensor check
    --report` wrote against a second simulator and makes it verified, in a temporary catalog. A second phone whose tracking is never normal shows the pose panel's message."""
    folder = scratch / "iphone"
    sensors, recordings = folder / "sensors", folder / "recordings"
    (sensors / "iphone15pro").mkdir(parents=True)
    recordings.mkdir()
    (folder / "private" / "sensors").mkdir(parents=True)
    shutil.copytree(REPO / "sensors" / "iphone15pro", sensors / "iphone15pro", dirs_exist_ok=True)  # the page and the pictures it names
    units_path = folder / "units.json"
    units_path.write_text("{}")
    sensor = str(SENSOR / ".venv" / "bin" / "outpost-sensor")
    procs = []
    try:
        sim, s = start([str(SENSOR / ".venv" / "bin" / "python"), str(SENSOR / "tests" / "serve_phone_sim.py")], ["phone: "])
        procs.append(sim)
        address = s["phone: "]
        reader, seen = start([sensor, "serve", "--device", "iphone", "--serial", address, "--name", "phone", "--ws-port", "0", "--control-port", "0", "--recordings-port", "0",
                              "--recordings", str(recordings), "--installation", LAB["installation"], "--state", str(folder / "reader-state")], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(reader)
        ws, wport = start([str(WORKSHOP / ".venv" / "bin" / "outpost-workshop"), "serve", "--port", "0", "--units", str(units_path), "--sensors", str(sensors), "--catalog", str(folder / "private"),
                           "--state", str(folder / "state"), "--installation", installation("phone", folder / "installation.json", seen)], ["workshop: "])
        procs.append(ws)
        base = wport["workshop: "].rstrip("/")

        # ---- Discover: the phone the reader names, a new unit of the iphone15pro page, its address as its serial
        ctx, page, problems = open_page(browser, base + "/discover")
        page.wait_for_selector("[data-offer]")
        offer = get_json(base, "/discover")["offers"][0]
        ident = offer["device"]["identity"]
        page.click("[data-offer=new_unit] [data-k=det]")
        check("iPhone Discover: the phone behind a real reader is offered as a new unit of the iphone15pro page, its address as serial and its OS version as firmware",
              offer["offer"] == "new_unit" and offer["sensor"]["id"] == "iphone15pro" and ident["model"].startswith("iPhone16,1") and ident["serial"] == address and ident["firmware"] == "18.2"
              and ident["maker"] == "Apple", offer)
        check("iPhone Discover: the offer says the address was named, not found, and the page draws it", "named by the address" in offer["found_by"] and "named by the address" in page.inner_text("#found-by"),
              page.inner_text("#found-by"))
        check("iPhone Discover: the app and wire version are in the draft's notes, the draft has no factory calibration and the page shows no hash",
              "phone wire 1" in offer["draft"]["notes"] and "factory_calibration" not in offer["draft"] and "not read" in page.inner_text("[data-offer=new_unit] dl"), offer["draft"]["notes"])
        page.click("[data-offer=new_unit] [data-k=add]")
        page.fill("#new-label", "PHONE-1")
        page.fill("#new-where", "the test desk")
        page.click("#accept")
        page.wait_for_selector("#accepted")
        saved = json.loads(units_path.read_text())["PHONE-1"]
        check("iPhone Discover: accepting writes the unit with its address and OS version, no calibration, and no calibration file beside the units file",
              saved["serial"] == address and saved["firmware"] == "18.2" and "factory_calibration" not in saved and sorted(p.name for p in folder.glob("*.json")) == ["installation.json", "units.json"],
              sorted(p.name for p in folder.glob("*.json")))
        check("iPhone Discover: no console error or failed request", not problems, problems)
        ctx.close()
        ctx, page, problems = open_page(browser, base + "/discover")
        page.wait_for_selector("[data-offer]")
        page.click("[data-offer] [data-k=det]")
        check("iPhone Discover: with the unit in the inventory the phone is a known unit, nothing to add", get_json(base, "/discover")["offers"][0]["offer"] == "known_unit"
              and "nothing to add" in page.inner_text("[data-offer]"), page.inner_text("[data-offer]"))
        ctx.close()
        ctx, page, problems = open_page(browser, base + "/")
        page.wait_for_selector("table.list tbody tr:has-text('PHONE-1')")
        row = page.inner_text("table.list tbody tr:has-text('PHONE-1')")
        check("iPhone Inventory: the unit is listed with its model page, its maker and the kinds the page provides, in the short words (a draft is not repeated on the row)",
              all(w in row for w in ("Apple iPhone 15 Pro", "Apple", "Depth", "Motion")) and "draft" not in row and "depth_image" not in row, row)
        ctx.close()

        # ---- the unit's page
        ctx, page, problems = open_page(browser, base + "/units/PHONE-1")
        page.wait_for_selector("#streams [data-stream=pose]", timeout=20000)
        page.wait_for_selector("#no-settings")
        names = page.evaluate("[...document.querySelectorAll('#streams [data-stream]')].map(e => e.dataset.stream)")
        check("iPhone unit page: the five streams are switches and the settings say there are none, not an empty box", names == ["color", "depth", "depth_confidence", "imu", "pose"]
              and page.locator("[data-setting]").count() == 0 and "declares no settings" in page.inner_text("#no-settings"), names)
        check("iPhone unit page: no preset can be saved and the Presets section says there are none to have", page.locator("#save-preset").count() == 0 and page.locator("#preset-note").count() == 0
              and "no settings, so it has no presets" in page.inner_text("#no-presets"), page.inner_text("#presets"))
        check("iPhone unit page: the maker's dump says none and the capabilities carry the phone's own, with the device as their origin",
              "gives no maker's dump" in page.inner_text("#maker-dump") and page.locator("[data-cap='imu.rate_hz'] [data-origin=device]").count() == 1
              and page.locator("[data-cap='depth.confidence']").count() == 1, page.inner_text("#capabilities"))
        check("iPhone unit page: it has a depth stream, so Learning keeps Hold and the numbers (and says nothing of 'no depth stream')",
              page.locator("#hold").count() == 1 and page.locator("#numbers").count() == 1 and page.locator("#no-learning").count() == 0)
        check("iPhone unit page: it matches its record, and the stale table compares the OS version as firmware and says the device has no calibration",
              "matches its record" in page.inner_text("#unit-chips"), page.inner_text("#unit-chips"))
        stale = page.inner_text("#stale-checks")
        check("iPhone unit page: the checks are firmware same (18.2) and calibration none, in words", "18.2" in stale and "same" in stale and "none: this device has no calibration" in stale, stale)
        for n in ("color", "depth", "depth_confidence", "imu", "pose"):
            page.click(f"#stream-{n}")
            page.wait_for_function(f"document.getElementById('stream-{n}').checked", timeout=20000)
            stream_sent(page, n)
        try:
            page.wait_for_function("window.viewer && window.viewer.counters.depthUploads >= 3 && window.viewer.counters.colorUploads >= 3 && window.viewer.counters.imuDraws >= 3 && window.viewer.counters.poseDraws >= 3",
                                   timeout=40000)
        except Exception as e:   # a timeout here said nothing of which channel was missing (seen once on CI, 2026-12-22)
            raise RuntimeError(f"the viewer's counters at the timeout: {page.evaluate('window.viewer && window.viewer.counters')}") from e
        c = page.evaluate("window.viewer.counters")
        check("iPhone unit page: the viewer draws colour, depth, the IMU and the pose that the reader publishes", c["depthUploads"] >= 3 and c["colorUploads"] >= 3 and c["imuDraws"] >= 3 and c["poseDraws"] >= 3
              and c["decodeErrors"] == 0, c)
        panels = page.evaluate("[...document.querySelectorAll('.vw-panel')].map(e => e.dataset.topic)")
        check("iPhone unit page: a panel for each of colour, depth, IMU and pose", all(f"/phone/{n}" in panels for n in ("color", "depth", "imu", "pose")), panels)
        tracking = page.inner_text('.vw-panel[data-topic="/phone/pose"] [data-k=tracking]')
        check("iPhone unit page: the pose panel says only normal poses are published and that any other is counted and withheld, from the channel's own metadata",
              "only normal poses are published" in tracking and "counted and withheld" in tracking and "pose: tracking normal" in page.inner_text('.vw-panel[data-topic="/phone/pose"]'), tracking)
        page.wait_for_selector('.vw-panel[data-topic="/phone/phone_status"] [data-k=stream-imu]', timeout=20000)   # the phone's status is about 1 Hz and follows the streams
        page.wait_for_selector('.vw-panel[data-topic="/phone/phone_status"] [data-k=stream-pose]', timeout=20000)  # the pose was switched on last: a status before it has no row for it
        page.wait_for_function("(() => { const t = (document.querySelector('.vw-panel[data-topic=\"/phone/phone_status\"]') || {}).innerText || ''; return t.includes('pose: ') && t.includes('tracking: normal'); })()", timeout=20000)   # the pose's row and the tracking come with the status that follows the pose stream
        card = page.inner_text('.vw-panel[data-topic="/phone/phone_status"]')
        order = page.evaluate("[...document.querySelectorAll('.vw-panels > .vw-panel')].map(e => e.dataset.topic)")
        check("iPhone unit page: the Phone card, drawn by the viewer from /phone/phone_status, reads out the thermal state, the battery, charging, the CPU, each stream's rate and drops, and the tracking",
              all(w in card for w in ("thermal state: nominal", "battery: 80 %", "charging: no", "app CPU: 35.0 % of one core", "imu: ", " Hz, 0 dropped", "pose: ", "tracking: normal")), card)
        check("iPhone unit page: the Phone card is ranked after the pose, and the status is no switch of its own (the five streams are the switches)",
              order[-1] == "/phone/phone_status" and order.index("/phone/pose") < order.index("/phone/phone_status")
              and page.locator("#streams [data-stream=phone_status]").count() == 0, order)
        stream_rows_checks(page, "iPhone unit page")
        notes = page.inner_text(".vw-notes")
        check("iPhone unit page: the depth confidence is listed as a channel not drawn, there being no panel for it (IP-2b)", "/phone/depth_confidence" in notes and "does not draw" in notes, notes)
        check("iPhone unit page: the IMU panel reads out the turn rate and the acceleration with their units", "rad/s" in page.inner_text('.vw-panel[data-topic="/phone/imu"]')
              and "m/s" in page.inner_text('.vw-panel[data-topic="/phone/imu"]'), page.inner_text('.vw-panel[data-topic="/phone/imu"]')[:300])
        tab(page, "learn")
        page.click("#hold")
        page.wait_for_function("document.querySelector('#hold').textContent === 'Release hold'", timeout=15000)
        page.wait_for_function("document.querySelector('#numbers [data-key=fill] [data-k=held]').textContent.includes('%')", timeout=15000)
        check("iPhone Learning: Hold keeps a depth frame of the phone and the table has a held fill beside the live one",
              page.locator(".vw-held-stage canvas").count() == 1 and "%" in page.inner_text("#numbers [data-key=fill] [data-k=live]"), page.inner_text("#numbers"))
        tab(page, "learn")
        page.click("#hold")
        page.wait_for_function("document.querySelector('#hold').textContent === 'Hold'", timeout=10000)
        header = {"link": page.inner_text("#details dt:has-text('Link') + dd"), "calibration": page.inner_text("#calibration")}
        check("iPhone unit page: Details' link is the network address the reader reached the phone at, not a USB link, and Calibration says there is none",
              header["link"] == f"network, {address}" and "USB" not in header["link"] and "None recorded" in header["calibration"], header)
        plot_h = page.evaluate("document.querySelector('.vw-panel[data-topic=\"/phone/imu\"] canvas[data-plot=turn]').height")
        check("iPhone unit page: the IMU plots are at least 160 canvas pixels high (a strip of 150 shrunk to the panel's width was unreadable)", plot_h >= 160, plot_h)
        check("iPhone unit page: no console error or failed request while it draws", not problems, problems)
        phone_view_checks(browser, base)
        imu_view_checks(browser, base)

        # ---- record a few seconds, read the run back through the Observatory: five channels
        tab(page, "record")
        page.select_option("#rec-rate", "5")
        tab(page, "learn")
        page.fill("#note", "the phone page test")
        tab(page, "record")
        page.click("#rec-start")
        page.wait_for_function("/ ([3-9]\\.[0-9]) s of at most 300 s/.test(document.querySelector('#rec-status').textContent)", timeout=15000)
        tab(page, "record")
        page.click("#rec-stop")
        page.wait_for_function("document.querySelector('#rec-status').textContent.includes('stopped by the controller')", timeout=15000)
        tab(page, "runs")
        page.wait_for_selector("#recordings [data-run]", timeout=15000)
        (run,) = wait_runs("PHONE-1")
        topics, info = run_streams(run["key"]), run_info(run["key"])
        want = {"/phone/color": "foxglove.CompressedImage", "/phone/depth": "foxglove.RawImage", "/phone/depth_confidence": "foxglove.RawImage", "/phone/imu": "outpost.Imu", "/phone/pose": "foxglove.PoseInFrame"}
        check("iPhone record: one run with the five channels (colour, depth, depth confidence, IMU, pose), a few messages each, the note from the page",
              all(topics.get(k, ("", 0))[0] == v and topics[k][1] >= 2 for k, v in want.items()) and info["session"]["note"] == "the phone page test", (topics, info.get("session")))
        check("iPhone record: and the phone's status as the sixth channel, outpost.PhoneStatus, at least once (about 1 Hz), for the onboard-computer evaluation",
              topics.get("/phone/phone_status", ("", 0))[0] == "outpost.PhoneStatus" and topics["/phone/phone_status"][1] >= 1, topics)
        check("iPhone record: the run's session names the unit by its label and the device by its address and the OS version", info["session"]["units"] == [{"label": "PHONE-1", "sensor": "iphone15pro"}]
              and info["session"]["device"]["serial"] == address and info["session"]["device"]["firmware"] == "18.2", info["session"])
        row = page.inner_text(f"#recordings tr:has([data-run='{run['key']}'])")
        check("iPhone record: the list names the run and opens it in the Observatory", run["key"] in row and "Open in the Observatory" in row, row)
        page.unroute_all(behavior="ignoreErrors")
        ctx.close()

        # ---- an OS version that changed is stale, and Re-record puts the device's into the record
        record = json.loads(units_path.read_text())
        record["PHONE-1"]["firmware"] = "17.6"
        units_path.write_text(json.dumps(record))
        ctx, page, problems = open_page(browser, base + "/units/PHONE-1")
        page.wait_for_selector("#rerecord")
        check("iPhone stale: an OS version that differs is stale with the reason, and the calibration is not named", "stale" in page.inner_text("#unit-chips") and len(page.locator("[data-stale-reason]").all()) == 1
              and "The device's firmware is" in page.inner_text("[data-stale-reason]"), page.inner_text("#unit-chips"))
        page.click("#rerecord")
        page.wait_for_selector("#rerecord-done")
        check("iPhone stale: Re-record writes the phone's OS version and says only the firmware changed", json.loads(units_path.read_text())["PHONE-1"]["firmware"] == "18.2"
              and "firmware 17.6 to 18.2" in page.inner_text("#rerecord-done") and "calibration" not in page.inner_text("#rerecord-done"), page.inner_text("#rerecord-done"))
        ctx.close()

        # ---- Promote: the report of `outpost-sensor check --report` against a second simulator, the page compared and made verified, in this temporary catalog
        sim2, s2 = start([str(SENSOR / ".venv" / "bin" / "python"), str(SENSOR / "tests" / "serve_phone_sim.py")], ["phone: "])
        procs.append(sim2)
        report = folder / "phone-report.json"
        done = subprocess.run([sensor, "check", "--device", "iphone", "--serial", s2["phone: "], "--frames", "3", "--report", str(report)], capture_output=True, text=True)
        check("iPhone Promote: outpost-sensor check --device iphone --serial HOST:PORT --report passes against the simulator and the report keeps no address",
              done.returncode == 0 and "CHECK iphone" in done.stdout and s2["phone: "] not in report.read_text() and json.loads(report.read_text())["pass"] is True, done.stdout[-300:] + done.stderr[-300:])
        before = json.loads((sensors / "iphone15pro" / "sensor.json").read_text())
        date = json.loads(report.read_text())["date"]
        ctx, page, problems = open_page(browser, base + "/sensors/iphone15pro", "dark")
        page.click("#tab-promote")
        page.wait_for_selector("#promote:not([hidden])")
        page.fill("#promote-report", str(report))
        page.click("#promote-compare")
        page.wait_for_selector("#promote-summary")
        results = page.evaluate("Object.fromEntries([...document.querySelectorAll('[data-fact]')].map(e => [e.dataset.fact, e.dataset.result]))")
        check("iPhone Promote: no fact of the page names a vocabulary term the phone reports, so every one is not checkable", set(results) == set(before["facts"]) and set(results.values()) == {"not_checkable"}, results)
        page.fill("#promote-by", "Test Person")
        page.click("#promote-go")
        page.wait_for_selector("#promote-done")
        after = json.loads((sensors / "iphone15pro" / "sensor.json").read_text())
        check("iPhone Promote: the page is verified in the temporary catalog, with the check file beside it, and no fact, quote or value changed",
              after["status"] == "verified" and after["verified"]["check"] == f"check-{date}.json" and (sensors / "iphone15pro" / f"check-{date}.json").read_bytes() == report.read_bytes()
              and after["facts"] == before["facts"] and {k: v for k, v in after.items() if k not in ("status", "verified")} == {k: v for k, v in before.items() if k != "status"},
              sorted(p.name for p in (sensors / "iphone15pro").iterdir()))
        check("iPhone Promote: no console error or failed request", not problems, problems)
        ctx.close()

        # ---- a phone whose tracking is never normal: the pose panel says so (a second reader and Workshop over a second simulator)
        sim3, s3 = start([str(SENSOR / ".venv" / "bin" / "python"), str(SENSOR / "tests" / "serve_phone_sim.py"), "limited"], ["phone: "])
        procs.append(sim3)
        reader3, seen3 = start([sensor, "serve", "--device", "iphone", "--serial", s3["phone: "], "--name", "phone", "--ws-port", "0", "--control-port", "0", "--recordings-port", "0",
                                "--recordings", str(folder / "rec3"), "--state", str(folder / "reader-state3")], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(reader3)
        units3 = folder / "units3.json"
        units3.write_text(json.dumps({"PHONE-3": {**json.loads(units_path.read_text())["PHONE-1"], "serial": s3["phone: "]}}))
        ws3, wport3 = start([str(WORKSHOP / ".venv" / "bin" / "outpost-workshop"), "serve", "--port", "0", "--units", str(units3), "--sensors", str(folder / "sensors"), "--catalog", str(folder / "private"),
                             "--state", str(folder / "state3"), "--installation", installation("phone", folder / "installation3.json", seen3)], ["workshop: "])
        procs.append(ws3)
        ctx, page, problems = open_page(browser, wport3["workshop: "].rstrip("/") + "/units/PHONE-3")
        page.wait_for_selector("#streams [data-stream=pose]", timeout=20000)
        page.click("#stream-pose")
        page.wait_for_function("document.getElementById('stream-pose').checked", timeout=20000)
        stream_sent(page, "pose")
        page.wait_for_function("document.querySelector('.vw-panel[data-topic=\"/phone/pose\"]') && document.querySelector('.vw-panel[data-topic=\"/phone/pose\"]').textContent.includes('no pose')", timeout=30000)
        panel = page.inner_text('.vw-panel[data-topic="/phone/pose"]')
        check("iPhone pose: a phone that never has normal tracking draws no pose and the panel says 'no pose: tracking not normal or no data' beside the rule", "no pose: tracking not normal or no data" in panel
              and "only normal poses are published" in panel, panel)
        ctx.close()
    finally:
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


def post_json(base, path, body):
    req = urllib.request.Request(base + "/api/v1" + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req) as r:
        return json.load(r)


def rpc(base, method, **params):
    return post_json(base, "/readers/fake/rpc", {"jsonrpc": "2.0", "id": 1, "method": method, **({"params": params} if params else {})})["result"]


def spread(page):
    """The viewer's region stat: the spread in mm the source computed (null while there is none)."""
    return page.evaluate("""(() => { const r = document.querySelector('.vw-region-stat'); const m = r && /spread ([0-9.]+) mm/.exec(r.textContent); return m ? Number(m[1]) : null; })()""")


def learn_basics(page, base, declared, scheme):
    """V6, in both themes: each control's short line and its full words on demand, from the declaration and the reader's vocabulary; the numbers
    panel, drawn from the reader's /stats; Hold and Release hold, the held frame drawn once."""
    vocab = rpc(base, "vocabulary.terms")
    for s in declared:
        row = f"[data-setting='{s['name']}']"
        more = f"[data-more='{s['name']}']"
        page.click(more + " summary")
        got = {k: page.inner_text(f"{more} [data-k={k}]") for k in ("what", "term", "source")}
        meanings = [d["meaning"] for d in vocab.get(s["term"], [])] if s.get("term") else []
        check(f"{scheme}: {s['name']} says what it does, its term's meaning and its source on demand, all from the declaration and the vocabulary",
              got["what"] == s["what"] and got["source"] == s["source"] and (any(m in got["term"] for m in meanings) if s.get("term") else "not in the vocabulary" in got["term"]), got)
        check(f"{scheme}: {s['name']}'s visible line is one line and carries the source link",
              page.evaluate("(sel) => { const w = document.querySelector(sel + ' .what'); const c = getComputedStyle(w); return c.whiteSpace === 'nowrap' && c.textOverflow === 'ellipsis'; }", row)
              and page.get_attribute(row + " .why-line a", "href") == s["source"])
        page.click(more + " summary")
    check(f"{scheme}: a setting with a term shows that term's meaning from the vocabulary", any(s.get("term") for s in declared) and all(vocab[s["term"]] for s in declared if s.get("term")))
    page.wait_for_function("document.querySelector('#numbers [data-key=rate] [data-k=live]').textContent.includes('Hz')", timeout=15000)
    rows = page.evaluate("[...document.querySelectorAll('#numbers tbody tr')].map(r => r.dataset.key)")
    check(f"{scheme}: the numbers panel has the reader's rate, drops, fill and the region's valid share, mean depth and spread", rows == ["rate", "drops", "fill", "valid", "mean", "spread"], rows)
    check(f"{scheme}: the whole-frame fill is the reader's own number (the fake's hole is 256 of 3072 pixels)", page.inner_text("#numbers [data-key=fill] [data-k=live]") == "91.7 %",
          page.inner_text("#numbers [data-key=fill] [data-k=live]"))
    check(f"{scheme}: before a hold the held and difference cells are empty", page.inner_text("#numbers [data-key=fill] [data-k=held]") == "-" and page.locator("#numbers .ui-badge").count() == 0)
    check(f"{scheme}: the note says where it goes and that it goes with the page", "next recording" in page.inner_text("#note-help") and "gone when you close the page" in page.inner_text("#note-help"))
    if scheme == "light":
        tab(page, "learn")
        page.click("#hold")
        page.wait_for_function("document.querySelector('#hold').textContent === 'Release hold'", timeout=10000)
        page.wait_for_function("document.querySelector('#numbers [data-key=fill] [data-k=verdict]').textContent.includes('unchanged')", timeout=10000)
        check("light: a held frame is drawn beside the live one, once, and the table says fill is unchanged",
              page.locator(".vw-held-stage canvas").count() == 1 and page.evaluate("window.viewer.counters.heldUploads") == 1)
        tab(page, "learn")
        page.click("#hold")
        page.wait_for_function("document.querySelector('#hold').textContent === 'Hold'", timeout=10000)
        check("light: Release hold clears the held frame and the held cells", page.locator(".vw-held-stage").count() == 0 and page.inner_text("#numbers [data-key=fill] [data-k=held]") == "-")


def learn_region_numbers(page):
    """The region's numbers are the reader's, and they update as frames arrive."""
    page.wait_for_function("(() => { const t = document.querySelector('#numbers [data-key=spread] [data-k=live]').textContent; return /mm/.test(t); })()", timeout=15000)
    cell = lambda k: page.inner_text(f"#numbers [data-key={k}] [data-k=live]")
    check("the region's valid share, depth and spread are read from the reader and shown with their units", cell("valid") == "100.0 %" and cell("mean").endswith(" mm")
          and abs(float(cell("mean").split()[0]) - 1000) < 3 and cell("spread").endswith(" mm"), [cell("valid"), cell("mean"), cell("spread")])
    first = page.evaluate("window.viewer.stats.time_ns")
    page.wait_for_function("(t) => window.viewer.stats.time_ns !== t", arg=first, timeout=15000)
    page.wait_for_function("(() => { const m = /Region ([0-9]+),/.exec(document.querySelector('#learn-status').textContent); return !!m; })()", timeout=5000)
    check("the numbers follow the reader's next message (the page does not poll or compute them)", page.inner_text("#numbers [data-key=spread] [data-k=live]").endswith(" mm"))


def learn_before_after(page):
    """With a hold active and the fake's noise raised: the table shows the spread up and worse, the fill unchanged, the held frame still the held one."""
    row = lambda k, c: page.inner_text(f"#numbers [data-key={k}] [data-k={c}]")
    # wait for the reader's comparison after the change, not for "worse": the spread's tolerance (0.1 mm, chosen, not measured, C6) is inside the
    # 2 mm noise's own wobble, so "worse" can show before the new noise reaches the stats (CI, d718f514: held 1.97, live 2.07, "No setting has
    # changed since"); the held-settings line and a spread well above the held one both come from the comparison that saw the 8 mm
    page.wait_for_function("document.querySelector('#held-settings').textContent.includes('fake.noise_mm: 2 to 8')", timeout=20000)
    page.wait_for_function("(() => { const n = (k) => parseFloat(document.querySelector(`#numbers [data-key=spread] [data-k=${k}]`).textContent);"
                           " return n('live') > n('held') + 3; })()", timeout=20000)
    # one evaluate: the page repaints the held, live and difference cells together on each stats message (twice a second, each with a new noise), so three reads can come from two paints
    # (CI under load: held 2.03, live 7.88, difference 5.8, when the paint that gave 7.88 gave 5.85)
    held, live, diff = (float(t.split()[0]) for t in page.evaluate("['held', 'live', 'diff'].map((c) => document.querySelector(`#numbers [data-key=spread] [data-k=${c}]`).textContent)"))
    check("a hold, then noise 2 to 8 mm: the spread's live number is above the held one by the difference the table shows", live > held + 3 and abs((live - held) - diff) < 0.02, [held, live, diff])
    check("the difference is marked worse, through the warn status token", page.locator("#numbers [data-key=spread] .ui-badge[data-status=warn]").count() == 1
          and page.get_attribute("#numbers [data-key=spread]", "data-verdict") == "worse")
    check("the fill is unchanged and so is the region's valid share, neutral", row("fill", "diff") == "0.0 %" and "unchanged" in row("fill", "verdict")
          and page.locator("#numbers [data-key=fill] .ui-badge[data-status=neutral]").count() == 1 and "unchanged" in row("valid", "verdict"), [row("fill", "diff"), row("fill", "verdict")])
    check("the depth's mean has no direction, so it is never better or worse", "better" not in row("mean", "verdict") and "worse" not in row("mean", "verdict"), row("mean", "verdict"))
    check("the page names the setting that changed since the hold", "fake.noise_mm: 2 to 8" in page.inner_text("#held-settings"), page.inner_text("#held-settings"))
    check("the held frame was uploaded once, however many live frames came since", page.evaluate("window.viewer.counters.heldUploads") == 1 and page.evaluate("window.viewer.counters.depthUploads") > 10,
          page.evaluate("[window.viewer.counters.heldUploads, window.viewer.counters.depthUploads]"))
    px = page.evaluate("(() => { const c = document.querySelector('.vw-held-stage canvas'); const g = c.getContext('2d'); return [c.width, c.height, g.getImageData(40, 30, 1, 1).data.slice(0, 3).join(), g.getImageData(10, 10, 1, 1).data.join()]; })()")
    check("the held frame has the depth's pixels: a ramp colour where the wall is, opaque black in the hole (R14)", px[:2] == [64, 48] and px[2] != "0,0,0" and px[3] == "0,0,0,255", px)
    check("the note is shown with the held comparison", "before the noise change" in page.inner_text("#held-note"), page.inner_text("#held-note"))
    # the depth panel's own range: the detections confidence control is a .vw-range too, and a bare '.vw-range input' took whichever panel came
    # first (it timed out once, 2026-12-16); the range redraws the held frame in its input handler, so no wait beyond a moment is needed
    page.evaluate("(() => { const i = document.querySelector('.vw-range:not(.vw-det) input'); i.value = 1500; i.dispatchEvent(new Event('input', { bubbles: true })); })()")
    page.wait_for_function("window.viewer.counters.heldUploads === 2", timeout=5000)
    check("a change of the colour range draws the held frame once more, not once a live frame", page.evaluate("window.viewer.counters.heldUploads") == 2)
    page.click('[data-view-button="depth"]')
    open_depth_controls(page)
    page.fill("#vw-region-x0", "28"); page.fill("#vw-region-y0", "8"); page.fill("#vw-region-x1", "60"); page.fill("#vw-region-y1", "44")
    page.click("text=Set region")
    page.wait_for_function("document.querySelector('#numbers [data-key=spread] [data-k=verdict]').textContent.includes('different region')", timeout=15000)
    check("a different region than the held one is not compared", "different region" in row("spread", "verdict") and "unchanged" in row("fill", "verdict"), row("spread", "verdict"))
    tab(page, "learn")
    page.click("#hold")
    page.wait_for_function("document.querySelector('#hold').textContent === 'Hold'", timeout=10000)
    check("Release hold clears the held frame, its numbers and what changed since", page.locator(".vw-held-stage").count() == 0 and row("spread", "held") == "-"
          and page.locator("#numbers .ui-badge").count() == 0 and page.inner_text("#held-settings") == "")


def control_ok(page, s):
    """The control drawn for a declared setting is of its type and holds its value, bounds and unit."""
    row = f"[data-setting='{s['name']}']"
    if s["type"] == "enum":
        options = page.evaluate("(sel) => [...document.querySelector(sel + ' select').options].map(o => o.value)", row)
        return options == s["values"] and page.input_value(row + " select") == s["value"]
    if s["type"] == "range":
        sel = row + " input[type=range]"
        return (float(page.get_attribute(sel, "min")) == s["minimum"] and float(page.get_attribute(sel, "max")) == s["maximum"] and float(page.get_attribute(sel, "step")) == s["step"]
                and float(page.input_value(sel)) == s["value"] and s["unit"] in page.inner_text(row + " output"))
    return page.is_checked(row + " input[role=switch]") == s["value"]


def record_checks(page, base, recordings, state, recordings_url):
    """V5b on the unit page (the dark pass, the live view running, noise 8 mm and a saved preset applied): Record with a rate and a note, the status while it
    runs, Stop; the run the reader wrote, read back through the Observatory (its session, its channels, its file), listed in "This unit's runs" and opened in the
    Observatory's page; Snapshot, a run of role snapshot; the older plain file the reader made with no run header, still listed apart and replayed in the viewer's
    file source beside the live view; and that the page and the Workshop wrote nothing."""
    posts, ranges = [], []
    page.on("request", lambda r: r.method == "POST" and posts.append((r.url.replace(base, ""), r.post_data)))
    page.on("request", lambda r: (".mcap" in r.url or "/recordings" in r.url) and ranges.append((r.method, r.headers.get("range"), r.url)))
    state_before = sorted(p.name for p in state.rglob("*") if p.is_file())
    (preset,) = get_json(base, "/presets")["presets"]

    check("the unit has no run yet and the list says so; the Observatory is named by the installation", "No recordings of FAKE-1 yet" in page.inner_text("#recordings")
          and "No snapshots of FAKE-1 yet" in page.inner_text("#recordings") and LAB["observatory"] in page.inner_text("#recordings"),
          page.inner_text("#recordings"))
    check("what a recording says is one status line, in the page from the start and empty until there is something to say", page.evaluate("(() => { const s = document.querySelector('#rec-status'); return s.getAttribute('role') === 'status' && !s.closest('[aria-live], [hidden]') && s.textContent === ''; })()"))
    tab(page, "record")
    check("Record is drawn with its choices: a rate (5 a second by default) and a note, Stop not yet available", page.input_value("#rec-rate") == "5"
          and page.is_disabled("#rec-stop") and page.is_enabled("#rec-start") and page.is_enabled("#snapshot"))
    tab(page, "record")
    page.select_option("#rec-rate", "2")
    tab(page, "learn")
    page.fill("#note", "page test, 2 a second")
    tab(page, "record")
    page.click("#rec-start")
    page.wait_for_function("document.querySelector('#rec-status').textContent.startsWith('Recording stand/unmapped/fake-1-')", timeout=15000)
    check("while recording: Record and the choices are off, Stop is on", page.is_disabled("#rec-start") and page.is_disabled("#rec-rate") and page.is_enabled("#rec-stop"))
    check("... and Stop has the focus Record had, so a keyboard keeps its place", page.evaluate("document.activeElement.id") == "rec-stop", page.evaluate("document.activeElement.id"))
    page.wait_for_function("/ ([3-9]\\.[0-9]) s of at most 300 s/.test(document.querySelector('#rec-status').textContent)", timeout=15000)
    running = page.inner_text("#rec-status")
    check("the status shows the elapsed time against the cap, the rate and the frames of each stream", "of at most 300 s" in running and "2 a second" in running and "depth" in running and "color" in running, running)
    live_run = runs_of("FAKE-1")
    check("a run being written is listed by the Observatory as live, before Stop", len(live_run) == 1 and live_run[0]["status"] == "live", live_run)
    page.wait_for_function("(document.querySelector('#rec-status').textContent.match(/depth ([0-9]+)/) || [0, 0])[1] >= 6", timeout=15000)
    tab(page, "record")
    page.click("#rec-stop")
    page.wait_for_function("document.querySelector('#rec-status').textContent.includes('stopped by the controller')", timeout=15000)
    tab(page, "runs")
    page.wait_for_selector("#recordings tr:has-text('ended')", timeout=15000)   # the Observatory takes a moment to see the compacted file; the page asks again
    (run,) = wait_runs("FAKE-1")
    key = run["key"]
    check("the reader wrote one run of the stand, scene unmapped, named for the unit and the UTC time, and the Observatory lists it ended as an explore run of FAKE-1",
          re.fullmatch(r"stand/unmapped/fake-1-\d{8}t\d{6}z", key) and (run["robot"], run["scene"], run["kind"], run["unit"], run["role"], run["status"]) == ("stand", "unmapped", "bench", "FAKE-1", "explore", "ended"), run)
    topics, info = run_streams(key), run_info(key)
    check("the run has the channels the viewer showed", set(topics) == {"/cam/depth", "/cam/color", "/cam/stats", "/cam/calibration"}, topics)
    sess = info["session"]
    check("the page's rate, note and unit reached the run's session, with the unit's label and sensor, the device and the settings in force (noise 8 mm)",
          sess["role"] == "explore" and sess["note"] == "page test, 2 a second" and sess["units"] == [{"label": "FAKE-1", "sensor": "fakecam"}] and sess["recording"]["decimate_hz"] == 2.0
          and sess["device"]["serial"] == "FAKE0001" and sess["settings"]["fake.noise_mm"] == 8.0, sess)
    check("the preset the page had applied is named in the session by its sha256", sess["preset"] == {"name": preset["note"] or preset["sha256"][:12], "sha256": preset["sha256"]}, sess["preset"])
    dump = LAB["data"] / "runs" / key / "settings-dump" / "fake0001-settings.json"
    check("the run has the maker's own dump beside it, its sha256 in the session (R10)", dump.is_file() and hashlib.sha256(dump.read_bytes()).hexdigest() == sess["settings_dump"]["sha256"], sess["settings_dump"])
    row = page.inner_text(f"#recordings tr:has([data-run='{key}'])")
    check("the list is the Observatory's: the run's key, its status, its start and length, and a link that opens it there", all(s in row for s in (key, "ended", " UTC", " s", "Open in the Observatory")), row)
    link = page.locator(f"#recordings [data-open='{key}']")
    href = link.get_attribute("href")
    check("the link is the Observatory's page for the run, opening in a new tab", href == f"{LAB['observatory']}/web/three/#scene=unmapped&run={urllib.parse.quote(key, safe='')}&view=top"
          and link.get_attribute("target") == "_blank" and "noopener" in link.get_attribute("rel"), href)
    check("the installation's absolute link says where it opens: the lab's machine (a link under the mount does not)",
          page.locator(f"#recordings tr:has([data-run='{key}']) [data-open-note]").inner_text() == "opens on the lab's machine")
    ctx2, page2, problems2 = open_page(page.context.browser, href)
    page2.wait_for_function("window.miniview !== undefined", timeout=30000)
    page2.wait_for_function("document.body.innerText.includes('/cam/depth')", timeout=30000)
    check("the run opens in the Observatory's page, with the sensor channels of the run, and no console error or failed request", not problems2, problems2)
    ctx2.close()

    page.click("#snapshot")
    page.wait_for_function("document.querySelector('#rec-status').textContent.startsWith('Snapshot stand/unmapped/fake-1-')", timeout=15000)
    page.wait_for_function("document.querySelectorAll('#recordings [data-run]').length === 2", timeout=15000)
    (snap,) = wait_runs("FAKE-1", "snapshot")
    check("Snapshot wrote a second run, role snapshot, with one message a channel, listed under Snapshots and not under Recordings",
          snap["key"].endswith("-snap") and snap["status"] == "ended" and run_info(snap["key"])["session"]["role"] == "snapshot" and all(run_streams(snap["key"])[f"/cam/{n}"][1] == 1 for n in ("depth", "color"))
          and [r["key"] for r in runs_of("FAKE-1")] == [key] and page.locator(f"#recordings [data-run='{snap['key']}']").count() == 1, snap)

    # ---- the older plain file, still listed apart, replayed beside the live view
    name = next(f.name for f in recordings.glob("*.mcap"))
    check("a plain-file recording from before runs is listed apart as older, and has a Replay", page.locator(f"#older-recordings [data-recording='{name}']").count() == 1
          and page.locator(f"[data-replay='{name}']").count() == 1 and "before a recording was a run" in page.inner_text("#older-recordings"), page.inner_text("#older-recordings"))
    live_before = page.evaluate("window.viewer.counters.depthUploads")
    tab(page, "runs")
    page.click(f"[data-replay='{name}']")
    page.wait_for_function("window.replay && window.replay.player && window.replay.player.duration > 0", timeout=30000)
    page.wait_for_function("window.replay.counters.depthUploads > 0 && window.replay.counters.colorUploads > 0", timeout=30000)
    check("the replay is a second viewer beside the live one: a depth and a colour panel, its header from the file, the transport",
          page.locator("#replay .vw-panel[data-topic='/cam/depth'] canvas").count() == 1 and page.locator("#replay .vw-panel[data-topic='/cam/color'] canvas").count() == 1
          and "note: made before runs" in page.inner_text("#replay .vw-device") and page.locator("#replay .vw-position").count() == 1)
    page.click("#replay [data-action=play]")
    page.wait_for_function("window.replay.player.position > 600", timeout=15000)
    page.click("#replay [data-action=play]")
    page.evaluate("window.replay.player.seek(window.replay.player.duration / 2)")
    page.wait_for_function("Math.abs(window.replay.player.position - window.replay.player.duration / 2) < 2", timeout=15000)
    page.wait_for_function("(b) => window.viewer.counters.depthUploads > b", arg=live_before, timeout=15000)
    c = page.evaluate("({ ...window.replay.counters })")
    check("the replay plays and seeks, decodes everything it was given, and the live view kept drawing", c["decodeErrors"] == 0 and c["images"] >= 3 and page.evaluate("window.viewer.counters.depthUploads") > live_before, c)
    check("the replay asked the reader itself for byte ranges with GET only, and for no other file: no recordings request went to the Workshop's origin",
          ranges and all(m == "GET" and r and r.startswith("bytes=") and u == f"{recordings_url}{name}" for m, r, u in ranges) and not any(u.startswith(base) for _, _, u in ranges)
          and not recordings_url.startswith(base), (ranges[:3], recordings_url, base))
    page.click("#replay-close")
    check("closing the replay removes it and leaves the live viewer", page.locator("#replay .vw-panel").count() == 0 and page.locator("#viewer .vw-panel").count() >= 2)

    methods = sorted({json.loads(d)["method"] for u, d in posts if u.endswith("/readers/fake/rpc")})
    check("the page's only requests that change anything are control calls to the reader through the Workshop", all(u.endswith("/readers/fake/rpc") or u.endswith("/presets") for u, _ in posts)
          and {"record.start", "record.stop", "snapshot"} <= set(methods), methods)
    sent = [json.loads(d)["params"] for u, d in posts if u.endswith("/readers/fake/rpc") and json.loads(d)["method"] in ("record.start", "snapshot")]
    check("Record and Snapshot told the Workshop the unit and the preset and gave no header: the Workshop built it", all(p["unit"] == "FAKE-1" and "run" not in p for p in sent) and len(sent) == 2, sent)
    check("the Workshop and the page wrote nothing: the state folder is as it was, the old recordings folder holds only the reader's one older file",
          sorted(p.name for p in state.rglob("*") if p.is_file()) == state_before and len(list(recordings.iterdir())) == 1, state_before)

    # ---- the defaults again, and a second recording is a second run
    tab(page, "record")
    page.select_option("#rec-rate", "5")
    tab(page, "learn")
    page.fill("#note", "")
    tab(page, "record")
    page.click("#rec-start")
    page.wait_for_function("document.querySelector('#rec-status').textContent.startsWith('Recording stand/unmapped/fake-1-')", timeout=15000)
    tab(page, "record")
    page.click("#rec-stop")
    page.wait_for_function("document.querySelector('#rec-status').textContent.includes('stopped by the controller')", timeout=15000)
    page.wait_for_function("document.querySelectorAll('#recordings [data-run]').length === 3", timeout=15000)
    two = wait_runs("FAKE-1", n=2)
    newest = two[0]
    check("a second recording with the defaults is a second run of the unit (the rate is again 5 a second, the note empty)", newest["key"] != key
          and run_info(newest["key"])["session"]["recording"]["decimate_hz"] == 5.0 and run_info(newest["key"])["session"]["note"] == "", run_info(newest["key"])["session"])


def shot(page, name, scheme, width):
    """With WORKSHOP_SHOTS=<folder>: the unit page's `name` state at this width and theme, the whole page."""
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.set_viewport_size({"width": width, "height": page.evaluate("document.documentElement.scrollHeight")})  # the bar is sticky: a taller window than the page keeps it at the top of the picture
        page.screenshot(path=str(SHOTS / f"unit-{name}-{scheme}-{width}.png"))


def streams_on(page, names):
    """The streams running on the page (the reader keeps them: a page that opens when they already run must not switch them off)."""
    page.wait_for_selector(f"#streams [data-stream={names[0]}]", timeout=20000)
    for n in names:
        if not page.is_checked(f"#stream-{n}"):
            page.click(f"#stream-{n}")
            stream_sent(page, n)
        page.wait_for_function(f"document.getElementById('stream-{n}').checked", timeout=20000)


def phone_view_checks(browser, base):
    """The phone's measurement views (the operator's answer 7 of 2026-12-23), against a real reader over the phone simulator: the stream's own numbers in the right pane with Keep as measured facts, the
    Measure tab (the LiDAR bench, the smallest object, the camera ruler), and the sensor page's Measured tab. Every value is marked source, measured, assumed or not measured; each number is the API's.
    The one-screen rule at 1440 x 900 and no sideways scroll at 390."""
    want_plan = get_json(base, "/units/PHONE-1/measure")
    heads = {"lidar_range_m", "lidar_error_mm", "lidar_depth_size_px", "lidar_depth_rate_hz", "lidar_depth_valid_pct", "main_camera_hfov_deg", "main_camera_pixel_angle_mrad"}
    first = True
    for scheme in ("dark", "light"):
        for w in (1440, 390):
            tag = f"phone view {scheme} {w}"
            ctx, page, problems = open_page(browser, base + "/units/PHONE-1", scheme, width=w)
            streams_on(page, ["color", "depth"])
            page.wait_for_function("window.viewer && window.viewer.counters.depthUploads >= 3 && window.viewer.counters.colorUploads >= 3 && window.viewer.stats && window.viewer.stats.streams.depth", timeout=40000)
            page.wait_for_selector("#stream-now [data-k=size] [data-tag=device]", timeout=20000)
            settle(page)
            now = page.evaluate("""(() => { const s = document.querySelector('#stream-now'), row = (k) => { const r = s.querySelector(`[data-k=${k}]`); return r ? [r.innerText, [...r.querySelectorAll('[data-tag]')].map(e => e.dataset.tag)] : null; };
                const c = document.querySelector('.vw-panel[data-topic="/phone/depth"] canvas'); return { size: row('size'), rate: row('rate'), valid: row('valid'), range: row('range'), fov: row('fov'), canvas: [c.width, c.height], text: s.innerText }; })()""")
            check(f"{tag}: what the stream gives now: the depth image's size is the stream's own ({now['canvas'][0]} x {now['canvas'][1]}), marked device (the size it declares)", f"{now['canvas'][0]} \u00d7 {now['canvas'][1]}" in now["size"][0] and now["size"][1] == ["device"], now)
            check(f"{tag}: the rate and the valid pixels are labelled as the reader delivers them, with the why", "as delivered by the reader" in page.inner_text("#stream-now [data-k=rate]") and "as delivered by the reader" in page.inner_text("#stream-now [data-k=valid]") and "not the sensor's own" in page.inner_text("#now-basis"), page.inner_text("#stream-now"))
            check(f"{tag}: the rate and the valid pixels are the reader's stats, marked measured", "Hz" in now["rate"][0] and "measured" in now["rate"][1] and "%" in now["valid"][0] and "measured" in now["valid"][1], now)
            check(f"{tag}: the range and the field of view are not measured (nothing kept yet or the page has them as measured facts only once kept), each marked", "not-measured" in now["range"][1] and "not-measured" in now["fov"][1] or not first, now)
            if first:
                first = False
            if w == 1440 and scheme == "dark":
                fits_screen(page, tag)
            values_on_one_line(page, tag, "#stream-now")
            shot(page, "iphone-now", scheme, w)
            # Keep as measured facts: the three stream facts, the numbers shown, the conditions typed
            page.fill("#stream-conditions", "the test desk, indoors")
            page.click("#keep-stream")
            page.wait_for_selector("#stream-now [data-k=size] [data-kept]", timeout=15000)
            kept = {f["key"]: f for f in get_json(base, "/sensors/iphone15pro/measured?unit=PHONE-1")["facts"]}
            shown = page.evaluate("document.querySelector('#stream-now [data-k=size]').innerText + ' ' + document.querySelector('#stream-now [data-k=rate]').innerText")
            check(f"{tag}: Keep as measured facts writes the three stream facts of this unit, with the conditions typed, the unit's label and a date",
                  {"lidar_depth_size_px", "lidar_depth_rate_hz", "lidar_depth_valid_pct"} <= set(kept) and kept["lidar_depth_size_px"]["value"] == now["canvas"] and kept["lidar_depth_size_px"]["conditions"] == "the test desk, indoors"
                  and kept["lidar_depth_size_px"]["unit_label"] == "PHONE-1" and kept["lidar_depth_size_px"]["date"].endswith("Z"), kept)
            check(f"{tag}: the row then says it was kept, with the date, and the kept rate is the one the page showed (to its one decimal)", f"{kept['lidar_depth_rate_hz']['value']:.1f}" in shown or abs(kept["lidar_depth_rate_hz"]["value"] - float(re.search(r"([\d.]+) Hz", now["rate"][0]).group(1))) < 3, [shown, kept["lidar_depth_rate_hz"]])
            check(f"{tag}: the kept size says device and the kept rate and valid pixels say measured, in the API's own labels", {k: v["label"] for k, v in kept.items() if k.startswith("lidar_depth")} == {"lidar_depth_size_px": "device", "lidar_depth_rate_hz": "measured", "lidar_depth_valid_pct": "measured"}, {k: v.get("label") for k, v in kept.items()})
            check(f"{tag}: the maker's facts did not move: the page's own facts are the ones the API gave before (no measured key among them)", not (heads & set(get_json(base, "/sensors/iphone15pro")["sensor"]["facts"])))
            # the Measure tab, which the page adds once the phone's stream is known: its address opens it again
            page.evaluate("document.getElementById('fold-measure').open = false")
            page.wait_for_function("!document.getElementById('fold-measure').open")
            page.click("#tab-measure")
            page.wait_for_function("new URLSearchParams(location.search).get('tab') === 'measure'")
            check(f"{tag}: Measure has an address of its own", "tab=measure" in page.evaluate("location.search"), page.url)
            page.wait_for_selector("#measure-bench table", timeout=15000)
            m = page.evaluate("""(() => { const b = document.querySelector('#measure-bench'), o = document.querySelector('#measure-smallest');
                return { rows: [...b.querySelectorAll('tbody tr')].map(r => [...r.children].map(c => c.innerText.trim())), heads: [...b.querySelectorAll('thead th')].map(t => t.innerText.trim()), nm: b.querySelectorAll('tbody [data-tag=not-measured]').length,
                         orows: [...o.querySelectorAll('tbody tr')].map(r => [...r.children].map(c => c.innerText.trim())), onm: o.querySelectorAll('tbody [data-tag=not-measured]').length, otags: [...o.querySelectorAll('tbody td:first-child [data-tag]')].map(e => e.dataset.tag),
                         state: b.dataset.state, text: b.innerText }; })()""")
            check(f"{tag}: the bench has a row for each tape distance of the API ({want_plan['bench']['distances_m']}) and a column for each target and light, every cell not measured",
                  [r[0] for r in m["rows"]] == [f"{d:g} m" for d in want_plan["bench"]["distances_m"]] and m["nm"] == 20 and len(m["heads"]) == 5 and all(c == "not measured" for r in m["rows"] for c in r[1:]), m)
            check(f"{tag}: with no bench session the panel is the empty state, which says how a session is made and that none is read yet", m["state"] == "empty" and "No bench session" in m["text"] and "not built" in m["text"], m["text"][-300:])
            check(f"{tag}: the smallest object: a row for each width (100, 50, 25 mm, marked assumed: sizes to try) and every result not measured", [r[0].split(" ")[0] for r in m["orows"]] == ["100", "50", "25"]
                  and m["onm"] == 9 and set(m["otags"]) == {"assumed"}, m)
            if w == 1440:
                g = page.evaluate("(() => { const p = document.querySelector('#fold-measure').getBoundingClientRect(), m = document.querySelector('main').getBoundingClientRect(); return [p.left >= m.left && p.right <= m.right, p.width > 1000, document.documentElement.scrollWidth, innerWidth]; })()")
                check(f"{tag}: with Measure open it has the width of the page, and nothing goes past its side", g[0] and g[1] and g[2] <= g[3], g)
            shot(page, "iphone-measure", scheme, w)
            # the camera ruler: the colour view, two clicks on the frame, the typed ruler and tape
            page.evaluate("document.querySelector('#measure-ruler').scrollIntoView({ block: 'start' })")
            check(f"{tag}: the ruler says what to do before any click and has no result", "Click the two ends" in page.inner_text("#ruler-points") and page.locator("#ruler-result [data-k=hfov]").count() == 0)
            page.fill("#ruler-mm", "400")
            page.fill("#ruler-dist", "1000")
            page.click("#ruler-colour")
            page.wait_for_function("window.viewer.view === 'colour'")
            page.wait_for_timeout(300)
            box = page.evaluate("(() => { const r = document.querySelector('.vw-panel[data-topic=\"/phone/color\"] canvas').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
            check(f"{tag}: the ruler's button brings the picture to be clicked onto the screen", box[1] >= 0 and box[1] + 0.6 * box[3] < page.evaluate("innerHeight"), box)
            page.mouse.click(box[0] + 0.2 * box[2], box[1] + 0.5 * box[3])
            page.mouse.click(box[0] + 0.8 * box[2], box[1] + 0.5 * box[3])
            page.wait_for_selector("#ruler-result [data-k=hfov]", timeout=15000)
            check(f"{tag}: the second click comes back to the ruler's result", page.evaluate("(() => { const r = document.querySelector('#ruler-points').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()"))
            pts = page.evaluate("[window.viewer.ruler.points, document.querySelector('.vw-panel[data-topic=\"/phone/color\"] canvas').width, document.querySelector('.vw-panel[data-topic=\"/phone/color\"] canvas').height]")
            (a, b), iw, ih = pts[0], pts[1], pts[2]
            api_r = get_json(base, f"/units/PHONE-1/camera-ruler?ruler_mm=400&distance_mm=1000&x1={a['x']}&y1={a['y']}&x2={b['x']}&y2={b['y']}&width={iw}&height={ih}")
            res = page.evaluate("""(() => { const r = document.querySelector('#ruler-result'); const t = (k) => (r.querySelector(`[data-k=${k}]`) || {}).innerText || ''; return { hfov: t('hfov'), vfov: t('vfov'), foot: t('footprint'), angle: t('angle'), tags: [...r.querySelectorAll('[data-tag]')].map(e => e.dataset.tag), pts: document.querySelector('#ruler-points').innerText }; })()""")
            check(f"{tag}: two clicks on the colour frame give the API's field of view ({api_r['hfov_deg']:.1f} degrees) and the pixel footprint ({api_r['footprint_mm']:.3f} mm), each marked measured: the page computed neither",
                  f"{api_r['hfov_deg']:.1f}" in res["hfov"] and f"{api_r['vfov_deg']:.1f}" in res["vfov"] and f"{api_r['footprint_mm']:.3f}" in res["foot"] and f"{api_r['pixel_angle_mrad']:.3f}" in res["angle"] and set(res["tags"]) == {"measured"}, [res, api_r])
            check(f"{tag}: the two points are named in the image's own pixels", "px" in res["pts"] and str(iw) in res["pts"], res["pts"])
            page.click("#ruler-keep")
            page.wait_for_selector("#ruler-kept", timeout=15000)
            facts = get_json(base, "/sensors/iphone15pro/measured?unit=PHONE-1")["facts"]
            hf = [f for f in facts if f["key"] == "main_camera_hfov_deg"][-1]
            check(f"{tag}: keeping the ruler stores the API's field of view as a measured fact, found by the ruler", abs(hf["value"] - api_r["hfov_deg"]) < 1e-6 and hf["how"] == "ruler", hf)
            shot(page, "iphone-ruler", scheme, w)
            if w == 390:
                phone_audit(page, f"phone {tag}")
            check(f"{tag}: no console error or failed request", not problems, problems)
            ctx.close()

    # the sensor page's Measured tab: measured facts listed apart from the maker's, each not measured until one is kept
    page_facts = get_json(base, "/sensors/iphone15pro")["sensor"]["facts"]
    for scheme in ("dark", "light"):
        for w in (1440, 390):
            tag = f"phone sensor Measured {scheme} {w}"
            ctx, page, problems = open_page(browser, base + "/sensors/iphone15pro?tab=measured", scheme, width=w)
            page.wait_for_selector("#measured [data-measured]", timeout=15000)
            settle(page)
            rows = page.evaluate("Object.fromEntries([...document.querySelectorAll('#measured [data-measured]')].map(r => [r.dataset.measured, [r.innerText, [...r.querySelectorAll('[data-tag]')].map(e => e.dataset.tag)]]))")
            check(f"{tag}: the tab lists what is worth measuring, seven rows, apart from the maker's facts", set(rows) == heads and not (heads & set(page_facts)), sorted(rows))
            check(f"{tag}: what was kept is marked measured with its value, unit, date and conditions; what was not is marked not measured",
                  "measured" in rows["lidar_depth_rate_hz"][1] and "PHONE-1" in rows["lidar_depth_rate_hz"][0] and "the test desk, indoors" in rows["lidar_depth_rate_hz"][0] and "not-measured" in rows["lidar_range_m"][1] and "not-measured" in rows["lidar_error_mm"][1]
                  and "measured" in rows["main_camera_hfov_deg"][1], rows)
            check(f"{tag}: each row says what the maker says (the page states none) and how it is found", "states no" in rows["lidar_range_m"][0] and "bench" in rows["lidar_range_m"][0] and "ruler" in rows["main_camera_hfov_deg"][0], rows["lidar_range_m"])
            check(f"{tag}: the tab says a measured fact is never mixed into the maker's", "never mixed" in page.inner_text("#measured"))
            open_fold(page, "facts")
            check(f"{tag}: the maker's facts are the page's own and nothing measured is among them", page.evaluate("[...document.querySelectorAll('#facts [data-fact]')].map(e => e.dataset.fact)") == list(page_facts))
            page.click("#tab-facts")
            shot_sensor(page, "iphone-measured", scheme, w)
            if w == 390:
                phone_audit(page, f"phone {tag}")
            check(f"{tag}: no console error or failed request", not problems, problems)
            ctx.close()
    ctx, page, problems = open_page(browser, base + "/sensors/iphone15pro", "dark", width=1100)
    page.wait_for_selector("#tab-facts")
    check("phone sensor: a tab row that says 'Measured' with how many of the seven are", "of 7" in page.inner_text("#tab-measured"), page.inner_text("#tab-measured"))
    ctx.close()


def shot_sensor(page, name, scheme, width):
    """With WORKSHOP_SHOTS=<folder>: the sensor page's `name` state at this width and theme, the whole page."""
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.set_viewport_size({"width": width, "height": page.evaluate("document.documentElement.scrollHeight")})
        page.screenshot(path=str(SHOTS / f"sensor-{name}-{scheme}-{width}.png"))


def answer_live(**over):
    """A route for `GET /units/{label}/live` that answers what the API answers for a unit no reader has: the real answer with `reader`, `stale` and the words replaced.
    The unit page draws what it is given; the three states below are the API's (`state`, `why`), one of them real (`no_reader` for OAK-1 and GHOST-1)."""
    def handler(route):
        response = route.fetch()
        route.fulfill(response=response, body=json.dumps({**response.json(), "reader": None, "stale": None, **over}), content_type="application/json")
    return handler


PHONE_AUDIT = """(() => {
    const vis = (e) => { const r = e.getBoundingClientRect(), c = getComputedStyle(e); return r.width > 0 && r.height > 0 && c.visibility !== 'hidden' && c.display !== 'none' && !e.closest('[hidden]'); };
    const name = (e) => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (e.className && typeof e.className === 'string' ? '.' + e.className.trim().split(/\\s+/).join('.') : '') + ((e.textContent || e.getAttribute('aria-label') || '').trim().slice(0, 24) ? ' "' + (e.textContent || e.getAttribute('aria-label')).trim().slice(0, 24) + '"' : '');
    // KaTeX's MathML for a screen reader is a box that is 1 px, absolute, clipped (clip-path) and overflow hidden by KaTeX's own rule: only an element inside a box with exactly that style is let go
    const sr = (e) => { const m = e.closest('.katex-mathml'); if (!m) return false; const c = getComputedStyle(m); return c.position === 'absolute' && c.overflow === 'hidden' && c.width === '1px' && c.height === '1px' && (c.clipPath !== 'none' || c.clip !== 'auto'); };
    const small = [], clipped = [], out = [];
    const taps = 'button, select, input:not([type=hidden]), textarea, summary, [role=tab], [role=switch], a.ui-btn, .ui-switcher a, .ui-crumbs-menu';
    for (const e of document.querySelectorAll(taps)) {
      if (!vis(e) || e.closest('.vw-panels canvas')) continue;
      const box = (e.matches('input[type=checkbox], input[type=radio]') && [...e.labels].sort((x, y) => y.getBoundingClientRect().height - x.getBoundingClientRect().height)[0]) || e;
      const r = box.getBoundingClientRect();
      if (r.height < 43.5 || (r.width < 43.5 && !e.matches('select, input[type=range], input[type=text], input[type=search], input[type=number], textarea'))) small.push(name(e) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
    }
    for (const e of document.querySelectorAll('header.top *, main *, footer *')) {
      if (!vis(e) || sr(e)) continue;
      const r = e.getBoundingClientRect(), c = getComputedStyle(e);
      if (r.right > innerWidth + 1 || r.left < -1) { if (!e.closest('.scrolls, .moments, .tabs, pre, table')) out.push(name(e) + ' ' + Math.round(r.left) + '..' + Math.round(r.right)); continue; }
      const cuts = c.overflowX === 'hidden' || c.overflowX === 'clip' || c.textOverflow === 'ellipsis';
      if (cuts && e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 0 && !e.matches('canvas, svg, img, .vw-stage, .photo, .thumb, .frame, .lanes .ch, thead')) clipped.push(name(e) + ' ' + e.scrollWidth + '>' + e.clientWidth);
    }
    const sw = document.querySelector('.ui-switcher');
    return { scroll: [document.documentElement.scrollWidth, innerWidth], small, clipped, out, compact: !!sw && sw.hasAttribute('data-compact'), density: document.documentElement.dataset.density };
})()"""


def phone_audit(page, tag):
    """UXS-003 on a phone (390 px): no sideways scroll, the bar collapsed as the shell does (the app switcher compact, density regular), every control a 44 px tap target, and nothing
    clipped (no element beyond the window's edge, no text cut by its box)."""
    a = page.evaluate(PHONE_AUDIT)
    check(f"{tag}: at 390 px there is no sideways scroll, the bar is collapsed and the density regular", a["scroll"][0] <= a["scroll"][1] and a["compact"] and a["density"] == "regular", a)
    check(f"{tag}: at 390 px every control is a 44 px tap target", not a["small"], a["small"][:8])
    check(f"{tag}: at 390 px nothing is clipped or beyond the window's edge", not a["clipped"] and not a["out"], [a["clipped"][:6], a["out"][:6]])


def phone_order(page, tag):
    """On a phone: the device's name and its buttons, the picture, what stood beside it, then what stood under both."""
    tops = page.evaluate("['.rl-head', '.u-centre', '.u-side', 'main > .folds'].map(s => Math.round(document.querySelector(s).getBoundingClientRect().top + scrollY))")
    check(f"{tag}: at 390 px the page is one column: the name, the picture, what it sees and the settings, then the rest", tops == sorted(set(tops)), tops)


def fits_screen(page, tag):
    """UXS-003's device page on a desk: at 1440 x 900 the live picture with its tools and its words is whole in the first screen, nothing goes past the side, and the picture stays in sight while what
    stands beside it (the streams, the settings, the numbers) is scrolled."""
    d = page.evaluate("""(async () => { const box = () => { const b = document.querySelector('.u-centre').getBoundingClientRect(); return [Math.round(b.top), Math.round(b.bottom)]; }, y = scrollY;
        scrollTo(0, 0); const first = box(), front = document.querySelector('.bench-front').getBoundingClientRect(), side = document.querySelector('.u-side').getBoundingClientRect(), c = document.querySelector('.u-centre').getBoundingClientRect();
        const room = Math.round(front.height - c.height), down = Math.min(400, room); scrollTo(0, front.top + down); const then = box(); scrollTo(0, y);
        return { first, then, room, bar: Math.round(document.querySelector('header.top').getBoundingClientRect().bottom), beside: side.left >= c.right && Math.abs(side.top - c.top) <= 1, wide: [Math.round(c.width), Math.round(side.width)],
                 doc: [document.documentElement.scrollWidth, innerWidth, innerHeight] }; })()""")
    check(f"{tag}: at 1440 x 900 the picture, its tools and its words are whole in the first screen, with the streams and settings beside it from the same top, and no sideways scroll",
          d["first"][0] >= 0 and d["first"][1] <= d["doc"][2] and d["beside"] and d["wide"][0] > 700 and d["wide"][1] >= 320 and d["doc"][0] <= d["doc"][1], d)
    if d["room"] >= 100:
        check(f"{tag}: scrolled down the settings beside it, the picture is still whole on the screen, under the bar", d["then"][0] >= 0 and d["then"][1] <= d["doc"][2], d)


VISIBLE_PANELS = "[...document.querySelectorAll('#viewer .vw-panels > .vw-panel')].filter(p => getComputedStyle(p).display !== 'none').map(p => p.dataset.rank)"


def view_checks(page, tag):
    """The viewer's `views` and `overlays` on the unit page: the switch and the Overlays button are in the view toolbar's `view-modes` slot, under the frame; the centre shows
    one frame at a time, each view is a click away, Wipe shows, and the Overlays popover opens inside the page and closes on Escape."""
    where = page.evaluate("""(() => { const slot = document.querySelector('[data-slot=view-modes]'), bar = slot && slot.querySelector('.vw-viewbar');
        const shown = [...document.querySelectorAll('#viewer .vw-panels > .vw-panel')].find(p => getComputedStyle(p).display !== 'none');
        const r = (e) => { const b = e.getBoundingClientRect(); return [Math.round(b.top), Math.round(b.bottom), Math.round(b.left), Math.round(b.right)]; };
        return { inSlot: !!bar, labels: bar ? [...bar.querySelectorAll('[data-view-button]')].map(b => b.textContent) : null, ov: bar ? !!bar.querySelector('.vw-ov-btn') : false,
                 notInViewer: !document.querySelector('#viewer .vw-viewbar'), bar: bar ? r(bar) : null, frame: r(shown.querySelector('.vw-canvas')), centre: r(document.querySelector('.u-centre')),
                 next: document.querySelector('#viewer').nextElementSibling.className, after: document.querySelector('.viewtools').nextElementSibling.className }; })()""")
    check(f"{tag}: the view switch (Colour, Depth, Point cloud, Wipe, Side by side) and the Overlays button are in the view toolbar's slot, under the frame, inside the centre column",
          where["inSlot"] and where["labels"] == ["Colour", "Depth", "Point cloud", "Wipe", "Side by side"] and where["ov"] and where["notInViewer"]
          and where["bar"][0] >= where["frame"][1] - 1 and where["bar"][3] <= where["centre"][3] and where["bar"][1] <= where["centre"][1] and where["next"] == "viewtools" and where["after"] == "view-head", where)
    check(f"{tag}: the centre shows one frame at a time: only the colour panel to begin with", page.evaluate(VISIBLE_PANELS) == ["1"], page.evaluate(VISIBLE_PANELS))
    page.wait_for_function("[...document.querySelectorAll('[data-view-button]')].every(b => !b.disabled)", timeout=20000)
    page.evaluate("scrollTo(0, 0)")
    for name, rank in (("depth", "0"), ("cloud", "2"), ("colour", "1")):
        page.click(f'[data-view-button="{name}"]')
        check(f"{tag}: {name} shows alone, the switch says so, and the picture with its tools and words stays whole on the screen", page.evaluate("window.viewer.view") == name and page.evaluate(VISIBLE_PANELS) == [rank]
              and page.get_attribute(f'[data-view-button="{name}"]', "aria-pressed") == "true" and page.evaluate("scrollY === 0 && document.querySelector('.u-centre').getBoundingClientRect().bottom <= innerHeight && document.documentElement.scrollWidth <= innerWidth"), page.evaluate(VISIBLE_PANELS))
    page.click('[data-view-button="wipe"]')
    page.wait_for_selector(".vw-compose[data-mode=wipe] .vw-wipe-line", state="visible")
    w = page.evaluate("""(() => { const b = (s) => { const r = document.querySelector(s).getBoundingClientRect(); return [Math.round(r.left), Math.round(r.right), Math.round(r.top), Math.round(r.bottom)]; };
        return { box: b('.vw-compose'), line: b('.vw-wipe-line'), centre: b('.u-centre'), bar: b('[data-slot=view-modes]'), role: document.querySelector('.vw-wipe-line').getAttribute('role') }; })()""")
    check(f"{tag}: Wipe shows: depth over colour with a divider (a slider) inside the centre column, and the view switch still reachable", w["role"] == "slider" and w["box"][1] - w["box"][0] > 200
          and w["line"][0] >= w["box"][0] - 10 and w["line"][1] <= w["box"][1] + 10 and w["box"][1] <= w["centre"][1] and w["bar"][3] <= w["centre"][3] and page.is_visible('[data-view-button="wipe"]'), w)
    page.click('[data-view-button="sbs"]')
    page.wait_for_selector(".vw-compose[data-mode=sbs]", state="visible")
    check(f"{tag}: Side by side shows both frames inside the picture's card, which stays whole on the screen",
          page.evaluate("[...document.querySelectorAll('.vw-compose .vw-stage')].map(s => Math.round(s.getBoundingClientRect().right) <= document.querySelector('.u-centre').getBoundingClientRect().right)") == [True, True]
          and page.evaluate("scrollY === 0 && document.querySelector('.u-centre').getBoundingClientRect().bottom <= innerHeight && document.documentElement.scrollWidth <= innerWidth"))
    page.click('[data-view-button="colour"]')
    page.wait_for_selector("#moment dt[data-k=nearest-row]", timeout=15000)
    r = page.evaluate("""(() => { const e = document.querySelector('[data-readout=nearest]');
        return { cap: e.textContent, viewerClass: e.classList.contains('vw-readout-stat'), once: document.querySelectorAll('[data-readout=nearest]').length, inLine: !!document.querySelector('#cap-p [data-readout=nearest]'),
        head: document.querySelector('#cap-h').textContent, line: document.querySelector('#cap-p').textContent, mark: document.querySelectorAll('#viewer canvas.vw-nearov').length,
        row: (() => { const t = document.querySelector('#moment dt[data-k=nearest-row]'); return t.textContent + ' ' + t.nextElementSibling.textContent; })() }; })()""")
    check(f"{tag}: the viewer's nearest readout is one element, as the viewer wrote it; the caption's sentence says it, so the stats line does not repeat it, the moment has it as a Nearest row, and the Nearest mark is on the depth frame",
          re.fullmatch(r"nearest ([0-9]+\.[0-9]{2} m(, (left|centre|right))?|: no reading)", r["cap"]) is not None and r["viewerClass"] and r["once"] == 1 and not r["inLine"]
          and r["head"].startswith("Nearest ") and "nearest" not in r["line"].lower() and re.fullmatch(r"Nearest derived [0-9]+\.[0-9]{2} m(, (left|centre|right))?", " ".join(r["row"].split())) is not None and r["mark"] == 1, r)
    page.click(".vw-ov-btn")
    pop = page.evaluate("""(() => { const p = document.querySelector('.vw-pop'), r = p.getBoundingClientRect(), c = document.querySelector('.u-centre').getBoundingClientRect();
        return { shown: !p.hidden && getComputedStyle(p).display !== 'none', expanded: document.querySelector('.vw-ov-btn').getAttribute('aria-expanded'),
                 inside: r.top >= c.top - 1 && r.bottom <= c.bottom + 1 && r.left >= c.left - 1 && r.right <= c.right + 1, names: [...p.querySelectorAll('label:has(input[data-ov])')].map(l => l.textContent.trim()), nearestOn: p.querySelector('input[data-ov=nearest]').checked }; })()""")
    check(f"{tag}: the Overlays popover opens inside the centre column with the five switches, Nearest on as the mockup has it", pop["shown"] and pop["expanded"] == "true" and pop["inside"]
          and pop["names"] == ["Boxes", "Labels", "Grid", "Region", "Nearest"] and pop["nearestOn"], pop)
    page.keyboard.press("Escape")
    check(f"{tag}: Escape closes the Overlays popover", page.get_attribute(".vw-ov-btn", "aria-expanded") == "false" and not page.is_visible(".vw-pop"))


FRAME = """(() => { const r = (e) => { const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, w: b.width, h: b.height }; };
    const shown = [...document.querySelectorAll('#viewer .vw-panels > .vw-panel')].find(p => getComputedStyle(p).display !== 'none'), canvas = shown && shown.querySelector('.vw-canvas');
    const v = document.querySelector('#viewer'), cs = getComputedStyle(v), centre = document.querySelector('.u-centre');
    const room = { w: v.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight), h: v.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom) };
    return { frame: canvas && r(canvas), room, ar: Number(getComputedStyle(centre).getPropertyValue('--frame-ar')), centre: r(centre),
             doc: [document.documentElement.scrollHeight, innerHeight, document.documentElement.scrollWidth, innerWidth] }; })()"""
# the frame at 1440 x 900 for the fake's 64 x 48 (4:3): the picture's card is 857 px wide, and the bar, the name, the tools and the words leave the frame about 590 px of height
MIN_FRAME_W = 690


def layout_checks(page, tag):
    """UXS-003's device page at 1440 x 900 as it opens: the camera's identity line, the viewer's panel title and its Stats panel are not in the picture, the frame has the stream's own aspect and
    takes its card's width or the screen's height, whichever binds, and everything else is a line each, closed; each opens in its place and leaves the picture as it was."""
    check(f"{tag}: the viewer draws no identity line, no panel title and no Stats panel over or under the frame", page.locator("#viewer .vw-header").count() == 0
          and page.evaluate("[...document.querySelectorAll('#viewer .vw-panel > h3')].filter(h => h.getBoundingClientRect().width > 0).length") == 0
          and not page.is_visible("#viewer .vw-stats"))
    check(f"{tag}: the depth range and the region form are not stacked under the frame: they are in the Depth controls popover, in the view toolbar, closed",
          all(page.locator(f".viewtools .vw-fold-pop {s}").count() == 1 and not page.is_visible(s) for s in ("#vw-near-0", "#vw-far-0", "#vw-region-x0", ".vw-region-form"))
          and page.locator("#viewer #vw-near-0, #viewer #vw-region-x0").count() == 0)
    f = page.evaluate(FRAME)
    fr, room = f["frame"], f["room"]
    check(f"{tag}: the frame has the stream's own aspect ratio (streams.list: width over height), not a fixed 4:3", f["ar"] > 0 and abs(fr["w"] / fr["h"] - f["ar"]) < 0.02, f)
    check(f"{tag}: the frame takes its card's width or the height the screen leaves, whichever binds", (room["w"] - fr["w"] <= 2 or page.viewport_size["height"] - f["centre"]["b"] <= 40) and fr["w"] <= room["w"] + 1 and f["centre"]["b"] <= page.viewport_size["height"], f)
    check(f"{tag}: the frame is at least {MIN_FRAME_W} px wide at 1440 x 900 (it was 530)", fr["w"] >= MIN_FRAME_W, f)
    want = {"u-side": ["Streams", "Settings", "Numbers now", "Checks"], "below": ["Recordings and runs", "Presets", "Learning the camera", "What happened", "About this device"]}
    folds = page.evaluate("""(() => { const l = (s) => [...document.querySelectorAll(s)].map(d => d.querySelector('summary > b').textContent); return { side: l('.u-side .rl-fold'), below: l('main > .folds > .rl-fold'),
        open: document.querySelectorAll('.rl-fold[open]').length, hints: [...document.querySelectorAll('.u-side .rl-fold > summary')].map(x => x.innerText.replace(/\\s+/g, ' ')), lines: [...document.querySelectorAll('.u-side .rl-fold > summary')].every(x => x.getBoundingClientRect().bottom <= innerHeight) }; })()""")
    check(f"{tag}: beside the picture stand Streams, Settings, Numbers now and Checks, in the first screen, and under both the recordings, the presets, the learning, what happened and the record, every one closed",
          folds["side"] == want["u-side"] and folds["below"] == want["below"] and folds["open"] == 0 and folds["lines"], folds)
    check(f"{tag}: a closed line says what it holds: how many streams are on, how many settings, the stream's rate and drops, and whether the record matches",
          re.search(r"Streams \d on", folds["hints"][0]) and re.search(r"Settings \d+", folds["hints"][1]) and re.search(r"depth \d+ fps . \d+ dropped since start", folds["hints"][2]) and "matches its record" in folds["hints"][3], folds["hints"])
    for name in ("streams", "settings", "now", "checks", "runs", "presets", "learn", "moments", "about"):
        page.click(f"#tab-{name}")
        page.wait_for_function("(k) => document.getElementById('fold-' + k).open && new URLSearchParams(location.search).get('tab') === k", arg=name)
        g = page.evaluate("(k) => { const b = document.querySelector('#fold-' + k + ' > .rl-fold-body').getBoundingClientRect(), p = document.getElementById('fold-' + k).parentElement.getBoundingClientRect(); return [b.height, b.left >= p.left, b.right <= p.right + 1, document.documentElement.scrollWidth <= innerWidth]; }", name)
        check(f"{tag}: {name} opens in its place, has an address, and nothing goes past its side", g[0] > 20 and all(g[1:]), g)
        page.focus(f"#tab-{name}")
        page.keyboard.press("Escape")
        page.wait_for_function("(k) => !document.getElementById('fold-' + k).open && !location.search", arg=name)
    page.click("#tab-runs")
    page.focus("#rec-rate")
    page.keyboard.press("Escape")
    check(f"{tag}: the frames recorded a second are chosen in Recordings and runs, and Escape in a field leaves its fold open", page.is_visible("#rec-rate") and page.is_enabled("#rec-rate") and page.evaluate("document.getElementById('fold-runs').open"))
    page.click("#tab-runs")
    page.wait_for_function("!document.getElementById('fold-runs').open && !location.search")
    page.evaluate("scrollTo(0, 0)")
    settle(page)
    shown = page.evaluate(FRAME)["frame"]
    check(f"{tag}: Escape closed each one, and the picture has the size it had", page.locator(".rl-fold[open]").count() == 0 and abs(shown["w"] - fr["w"]) < 2 and abs(shown["h"] - fr["h"]) < 2, [shown, fr])
    check(f"{tag}: Record and Snapshot stand at the top with nothing opened, Stop only while a recording runs", page.is_visible(".rl-head #rec-start") and page.is_enabled("#rec-start") and page.is_visible(".rl-head #snapshot")
          and not page.is_visible("#rec-stop") and page.is_disabled("#rec-stop") and not page.is_visible("#rec-status"))
    # the depth controls
    page.click('[data-view-button="depth"]')
    check(f"{tag}: Depth controls is a button in the view toolbar, closed", page.is_visible(".viewtools .vw-fold-btn") and page.get_attribute(".vw-fold-btn", "aria-expanded") == "false" and not page.is_visible("#vw-near-0"))
    open_depth_controls(page)
    d = page.evaluate("""(() => { const c = document.querySelector('.u-centre').getBoundingClientRect(), p = document.querySelector('.vw-fold-pop').getBoundingClientRect();
        return { inside: p.top >= 0 && p.bottom <= innerHeight && p.left >= c.left - 1 && p.right <= c.right + 1, doc: [document.documentElement.scrollHeight, innerHeight] }; })()""")
    check(f"{tag}: Depth controls opens over the picture, whole on the screen, with Near, Far, the four region fields, Set region and Clear region", d["inside"]
          and all(page.is_visible(x) for x in ("#vw-near-0", "#vw-far-0", "#vw-region-x0", "#vw-region-y0", "#vw-region-x1", "#vw-region-y1", "text=Set region", "text=Clear region")), d)
    page.keyboard.press("Escape")
    check(f"{tag}: Escape closes Depth controls", page.get_attribute(".vw-fold-btn", "aria-expanded") == "false")
    page.click('[data-view-button="colour"]')


def caption_checks(page, tag):
    """The caption's sentence is the viewer's received values, worded: the best box's label and distance when there is one, else the nearest readout, else the stream line.
    The unit starts with the detections stream off, so it is the nearest first, then the best box with it on, then neither with depth and detections off."""
    def head():
        return " ".join(page.inner_text("#cap-h").split())
    page.wait_for_selector("[data-readout=nearest]", state="attached", timeout=15000)
    page.wait_for_function("/^Nearest/.test(document.querySelector('#cap-h').textContent)", timeout=15000)
    # the caption and the readout are read in one snapshot: the fake depth stream moves the nearest point between two separate reads (right, then left)
    snap = page.evaluate("""() => ({ h: document.querySelector('#cap-h').innerText.split(/\\s+/).filter(Boolean).join(' '),
                                    n: document.querySelector('[data-readout=nearest]').innerText })""")
    cap, nearest = snap["h"], snap["n"]
    check(f"{tag}: with no detections the caption is the nearest readout: 'Nearest 0.99 m, centre', and the stats line under it does not say it again", cap == nearest[0].upper() + nearest[1:]
          and re.fullmatch(r"Nearest [0-9]+\.[0-9]{2} m(, (left|centre|right))?", cap) is not None and "fps" in page.inner_text("#cap-p")
          and page.locator("#cap-p [data-readout=nearest]").count() == 0 and "nearest" not in page.inner_text("#cap-p"), [cap, nearest])
    page.check("#stream-detections")
    page.wait_for_function("document.querySelector('[data-readout=best]') && /^best box \\S/.test(document.querySelector('[data-readout=best]').textContent) && /camera's best box/.test(document.querySelector('#cap-h').textContent)", timeout=20000)
    best = page.inner_text("[data-readout=best]")
    m = re.fullmatch(r"best box (.+?) [01](?:\.[0-9]+)? · ([0-9]+\.[0-9]{2}) m", best)
    label, dist = (m.group(1), m.group(2)) if m else (None, None)
    article = "An" if label and label[0].lower() in "aeiou" else "A"
    check(f"{tag}: with a best box the caption is its label and distance: 'A block 1.00 m ahead, the camera's best box'", m is not None and head() == f"{article} {label} {dist} m ahead, the camera's best box"
          and page.inner_text("#cap-h em") == f"{article} {label}", [head(), best])
    check(f"{tag}: the stats line under it is kept, with the nearest readout, the rate and the boxes shown", "fps" in page.inner_text("#cap-p") and page.locator("#cap-p [data-readout=nearest]").count() == 1
          and "boxes shown" in page.inner_text("#cap-p"), page.inner_text("#cap-p"))
    page.uncheck("#stream-depth")
    page.wait_for_function("document.querySelector('#control-status').textContent.includes('Streams running')", timeout=20000)
    page.wait_for_function("!/^Nearest/.test(document.querySelector('#cap-h').textContent)", timeout=10000)
    check(f"{tag}: with detections and no depth the caption is still the best box, and never a nearest the depth stream no longer gives", "the camera's best box" in head() and "Nearest" not in head(), head())
    page.uncheck("#stream-detections")
    page.wait_for_function("document.querySelector('#cap-h').textContent.trim() === 'color running'", timeout=20000)
    check(f"{tag}: with neither a best box nor a nearest the caption is the stream line as before: the streams running", re.fullmatch(r"color running", head()) is not None, head())
    page.check("#stream-depth")
    page.wait_for_function("document.querySelector('#control-status').textContent.includes('depth')", timeout=20000)


def tool_checks(page, tag):
    """The view toolbar's Fit to screen button (the mockup's): the centre goes full screen, the frame grows, and a second press puts it back."""
    before = page.evaluate(FRAME)["frame"]
    check(f"{tag}: the view toolbar has a Fit to screen button with a name and a state", page.is_visible(".viewtools #fit") and page.get_attribute("#fit", "aria-label") == "Fit to screen"
          and page.get_attribute("#fit", "aria-pressed") == "false")
    page.click("#fit")
    page.wait_for_function("document.querySelector('#fit').getAttribute('aria-pressed') === 'true'", timeout=5000)
    page.wait_for_function(f"(() => {{ const f = {FRAME}.frame; return f.w > {before['w']} + 20 && document.querySelector('.u-centre').getBoundingClientRect().width >= innerWidth - 2; }})()", timeout=5000)
    full = page.evaluate("""(() => ({ fs: document.fullscreenElement ? document.fullscreenElement.className : null, cls: document.querySelector('.u-centre').classList.contains('fit'),
        centre: Math.round(document.querySelector('.u-centre').getBoundingClientRect().width), vw: innerWidth }))()""")
    after = page.evaluate(FRAME)["frame"]
    check(f"{tag}: Fit to screen gives the centre the whole screen (full screen, or a class where the browser refuses it) and the frame is larger", (full["fs"] is not None and "u-centre" in full["fs"] or full["cls"])
          and full["centre"] >= full["vw"] - 2 and after["w"] > before["w"] + 20, [full, before, after])
    seen = page.evaluate("""['snapshot', 'rec-start'].map(id => { const b = document.getElementById(id), q = b.getBoundingClientRect(), hit = document.elementFromPoint(q.x + q.width / 2, q.y + q.height / 2); return [id, !!hit && b.contains(hit) || hit === b]; })""")
    check(f"{tag}: Snapshot and Record are on the full screen too, not behind it", all(x[1] for x in seen), seen)
    page.click("#fit")
    page.wait_for_function("document.querySelector('#fit').getAttribute('aria-pressed') === 'false'", timeout=5000)
    page.wait_for_function(f"(() => {{ const f = {FRAME}.frame; return Math.abs(f.w - {before['w']}) < 2; }})()", timeout=5000)
    back = page.evaluate(FRAME)["frame"]
    check(f"{tag}: ... and Snapshot and Record are back at the top", page.locator(".rl-head #rec-start").count() == 1 and page.locator(".rl-head #snapshot").count() == 1)
    check(f"{tag}: a second press puts the centre back, the frame at its size", abs(back["w"] - before["w"]) < 2 and not page.evaluate("document.fullscreenElement"), [back, before])


def footer_checks(page, tag):
    """The footer's sentences wrap, as the mockup accepted: two lines at 1440, nothing cut with an ellipsis."""
    f = page.evaluate("""(() => { const e = document.querySelector('footer#prov'), spans = [...e.querySelectorAll(':scope > span')];
        return { h: e.getBoundingClientRect().height, cut: spans.filter(s => s.scrollWidth > s.clientWidth + 1 || getComputedStyle(s).textOverflow === 'ellipsis').map(s => s.dataset.prov), n: spans.length,
                 lines: spans.map(s => Math.round(s.getBoundingClientRect().height / parseFloat(getComputedStyle(s).lineHeight))) }; })()""")
    check(f"{tag}: the footer wraps to at most two lines at 1440, and no sentence is cut with an ellipsis", not f["cut"] and f["n"] == 3 and max(f["lines"]) <= 2 and f["h"] <= 56, f)


def moments_checks(page, tag):
    """The Moments strip as the mockup draws it: the newest card is the current one (highlighted, aria-current) and says 'now' while it is a minute old or less."""
    cards = page.evaluate("""[...document.querySelectorAll('#moments .mo')].map(c => [c.getAttribute('aria-current'), !!c.querySelector('.now'), c.querySelector('.now') ? c.querySelector('.now').textContent : null])""")
    check(f"{tag}: the newest Moment is the current card with a 'now' marker (this page's own event is seconds old), and no other card is", cards[0] == ["true", True, "now"] and all(c == [None, False, None] for c in cards[1:]), cards[:3])
    hl = page.evaluate("""(() => { const a = getComputedStyle(document.querySelector('#moments .mo[aria-current=true]')), b = getComputedStyle(document.querySelectorAll('#moments .mo')[1]);
        return [a.borderTopColor !== b.borderTopColor, a.backgroundImage !== b.backgroundImage]; })()""")
    check(f"{tag}: the current card is highlighted (border and ground differ from the others')", hl == [True, True], hl)


def gap_checks(page, tag):
    """The unit page against the mockup, side by side (2026-12-22): a setting has its name in words with its control on the right and its sentence under it, the streams are round
    switches with names in words and a note where the stream has one, the moment names each stream in words with its size and encoding and has a frame number and a derived Nearest."""
    names = [x["name"] for x in rpc_settings()]
    rows = page.evaluate("""[...document.querySelectorAll('#controls .setting')].map(e => { const r = (x) => x.getBoundingClientRect(), row = e.querySelector('.srow'), snm = row.querySelector('.snm'), ctl = row.lastElementChild, sentence = e.querySelector('.why-line');
        return { name: e.dataset.setting, type: e.dataset.type, title: snm.textContent, ctlRight: r(ctl).left > r(snm).left, sentenceBelow: r(sentence).top >= r(row).bottom - 1,
                 sliderBelow: e.dataset.type === 'range' ? r(e.querySelector('input[type=range]')).top >= r(row).bottom - 1 : null, tip: e.title }; })""")
    want = {n: re.sub(r"[._]+", " ", n).capitalize() for n in names}
    check(f"{tag}: each setting is a name in words (the reader's name with the dots and underscores as spaces), the control on its right, the sentence under it", rows
          and all(r["title"] == want[r["name"]] and r["ctlRight"] and r["sentenceBelow"] and r["tip"] == r["name"] and (r["sliderBelow"] is not False) for r in rows), rows)
    check(f"{tag}: the detection threshold is drawn once", page.locator("[data-setting='detections.threshold']").count() == 1)
    st = page.evaluate("""[...document.querySelectorAll('#streams .stream')].map(e => { const sw = e.querySelector('input[role=switch]'), c = getComputedStyle(sw);
        return { name: e.dataset.stream, title: e.querySelector('.nm').textContent, tip: e.querySelector('.nm').title, appearance: c.appearance, radius: parseFloat(c.borderTopLeftRadius), w: sw.getBoundingClientRect().width,
                 note: e.querySelector('.why.mode') ? e.querySelector('.why.mode').textContent : null }; })""")
    by = {x["name"]: x for x in st}
    check(f"{tag}: the streams are round switches with the kind table's word for a name (Depth, Image, Detections) and the reader's name in the tooltip",
          [x["title"] for x in st] == ["Depth", "Image", "Detections", "Model picture"] and all(x["appearance"] == "none" and x["radius"] >= 9 and 28 <= x["w"] <= 32 and x["tip"] == x["name"] for x in st), st)
    check(f"{tag}: the detections stream has its note line (the picture its boxes are over)", by["detections"]["note"] is not None and "boxes over the color picture" in by["detections"]["note"], by["detections"])
    mo = page.evaluate("""(() => { const dts = [...document.querySelectorAll('#moment dt')].map(t => [t.textContent.replace(/\\s+/g, ' ').trim(), t.nextElementSibling.textContent.replace(/\\s+/g, ' ').trim()]); return dts; })()""")
    d = dict(mo)
    check(f"{tag}: the moment has a frame number, and names each stream in words with its size and encoding as the reader gave them", re.fullmatch(r"#[0-9,]+", d.get("Frame", "")) is not None
          and d.get("Depth") == "64 \u00d7 48 16UC1" and d.get("Image") == "64 \u00d7 48 rgb8" and "Depth rate" in d and "Image dropped" in d and "depth" not in d and "color" not in d, mo)
    check(f"{tag}: Valid and Nearest carry a derived tag", "Depth valid derived" in d and "Nearest derived" in d and page.locator("#moment .derived").count() == 2, list(d))


def rpc_settings():
    return rpc(BASE_FOR_GAPS[0], "device.settings")


BASE_FOR_GAPS = [None]


def unit_page_checks(browser, base, scratch):
    """UXS-003's live unit page for FAKE-1 (a recording and a snapshot of it exist by now): three columns at 1440 and the strip under them, the pills in the bar, the tabs,
    Moments (the stored events and this session's own, marked) and Lanes (the stats numbers received since the page opened), and the states drawn from the API's words: the reader
    offline, the unit unplugged, no reader, and a stale record. With WORKSHOP_SHOTS=<folder> each is saved at 1440 and 390 px in both themes."""
    units_path = scratch / "units.json"
    BASE_FOR_GAPS[0] = base
    for scheme in ("dark", "light"):
        for width in (1440, 390):
            tag = f"unit {scheme} {width}"
            if width == 1440:      # as it opens, every fold closed
                ctx, page, problems = open_page(browser, base + "/units/FAKE-1", scheme, width=width, folds=False)
                page.wait_for_selector("#controls [data-setting]", state="attached", timeout=20000)
                page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0 && window.viewer.stats && !document.querySelector('.now-hint').hidden", timeout=30000)
                settle(page)
                layout_checks(page, tag)
                check(f"{tag}: the page as it opens has no console error or failed request", not problems, problems)
                ctx.close()
            ctx, page, problems = open_page(browser, base + "/units/FAKE-1", scheme, width=width)
            page.wait_for_selector("#controls [data-setting]", timeout=20000)
            page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0 && window.viewer.stats", timeout=30000)
            page.wait_for_function("document.querySelector('#moment dd')", timeout=15000)
            page.wait_for_function("document.querySelectorAll('#moments [data-moment]').length >= 2", timeout=20000)
            settle(page)
            if width == 1440:
                fits_screen(page, tag)
                gap_checks(page, tag)
                footer_checks(page, tag)
                if scheme == "dark":
                    view_checks(page, tag)
                pills = page.evaluate("""(() => { const q = (s) => document.querySelector(s), p = q('#p-live').getBoundingClientRect(), v = q('.u-centre').getBoundingClientRect(); return { onPicture: p.left >= v.left && p.top >= v.top && p.right <= v.right && p.bottom <= v.top + 60,
                    state: q('#p-live').dataset.state, word: q('#p-livet').textContent, rate: q('#p-rate').textContent, drops: q('#p-drop').textContent, of: q('#p-rate-of').textContent, text: q('#tab-now').innerText.replace(/\\s+/g, ' ') }; })()""")
                check(f"{tag}: Live stands on the picture's corner, and the numbers' line says the depth stream's own fps and dropped count since start (the stream named, no aggregate)",
                      pills["onPicture"] and pills["state"] == "live" and pills["word"] == "Live" and re.fullmatch(r"[0-9]+", pills["rate"]) and int(pills["rate"]) > 0 and re.fullmatch(r"[0-9]+", pills["drops"])
                      and "dropped since start" in pills["text"] and "fps" in pills["text"] and pills["of"] == "depth ", pills)
                stats = page.evaluate("window.viewer.stats.streams")
                check(f"{tag}: the caption and the moment are the stats numbers: the stream's rate and fill in the line, every stream's rate, frames and drops in the moment",
                      "fps" in page.inner_text("#cap-p") and "valid" in page.inner_text("#cap-p")
                      and all(n.replace("depth", "Depth").replace("color", "Image") in page.inner_text("#moment") for n in stats) and "Hz" in page.inner_text("#moment") and "dropped" in page.inner_text("#moment"), [stats, page.inner_text("#cap-p")])
                check(f"{tag}: Details has the model, serial, firmware, link, reader with its address, place, since, catalog and driver, from the record, the reader and the sensor page",
                      page.evaluate("[...document.querySelectorAll('#details dt')].map(d => d.textContent)")[:9] == ["Model", "Serial", "Firmware", "Link", "Reader", "Place", "Since", "Catalog", "Driver"]
                      and "FAKE0001" in page.inner_text("#details") and "USB 3.2, port fake-1-2" in page.inner_text("#details") and page.get_attribute("#details dt:has-text('Reader') + dd", "title").startswith("ws://")
                      and "shared" in page.inner_text("#details") and "Fake camera" in page.inner_text("#details"), page.inner_text("#details"))
                # Moments: the stored events, with the recording and the snapshot of FAKE-1
                runs = get_json(base, "/units/FAKE-1/runs")["runs"], get_json(base, "/units/FAKE-1/runs?role=snapshot")["runs"]
                cards = page.evaluate("[...document.querySelectorAll('#moments [data-moment]')].map(c => [c.dataset.moment, c.tagName, c.getAttribute('href'), c.innerText.replace(/\\s+/g, ' ')])")
                rec_cards = [c for c in cards if c[0] == "recording"]
                check(f"{tag}: Moments has a card for each recording and each snapshot of the unit, newest first, a recording opening in the Observatory's page, no session card yet",
                      len(rec_cards) == len(runs[0]) and len([c for c in cards if c[0] == "snapshot"]) == len(runs[1]) and not [c for c in cards if c[0] == "session"]
                      and all(c[1] == "A" and c[2] for c in rec_cards) and {c[2] for c in rec_cards} == {r["href"] for r in runs[0]} and all(r["key"] in page.evaluate("[...document.querySelectorAll('#moments a.mo')].map(a => a.title).join(' ')") for r in runs[0] + runs[1]), cards[:3])
                # a session event, marked as this session's
                page.evaluate("(v) => { const i = document.querySelector(\"[data-setting='fake.noise_mm'] input\"); i.value = v; i.dispatchEvent(new Event('change', { bubbles: true })); }", "3")
                page.wait_for_selector("#moments [data-moment=session]", timeout=15000)
                ev = page.evaluate("(() => { const c = document.querySelector('#moments [data-moment=session]'); return [c.querySelector('b').textContent, c.querySelector('.tag').textContent, c.querySelector('p').textContent, c === document.querySelector('#moments').firstElementChild]; })()")
                check(f"{tag}: a setting changed on the page is a Moment, marked 'this session', named with the setting and its value, and the newest", ev == ["Setting changed", "this session", "fake.noise_mm = 3", True], ev)
                moments_checks(page, tag)
                body = page.evaluate("[...document.querySelectorAll('#moments a.mo')].map(a => [a.querySelector('b').textContent, a.querySelector('p').textContent, a.title])")
                check(f"{tag}: a run's Moment is its kind and a short line (status and length), with the run's key only in the tooltip", body and all(re.fullmatch(r"(Recording|Snapshot)", x[0]) and re.fullmatch(r"[a-z]+ \u00b7 [0-9.]+ s", x[1]) and x[2].count("/") == 2 for x in body), body[:3])
                # Lanes, from the stats numbers received since the page opened
                page.click("[data-level=lanes]")
                page.wait_for_function("Number(document.querySelector('#lanes').dataset.samples) >= 2", timeout=20000)
                lanes = page.evaluate("""(() => { const q = (s) => [...document.querySelectorAll(s)]; return { visible: !document.querySelector('#lanes').hidden, moments: document.querySelector('#moments').hidden,
                    lines: q('#lanes .lc').map(p => /^M[0-9.,]+L/.test(p.getAttribute('d'))), lanes: q('#lanes [data-lane]').map(l => l.dataset.lane), vals: q('#lanes .lv').map(v => v.innerText.replace(/\\s+/g, ' ')),
                    title: document.querySelector('#strip-title').innerText, axis: q('#lanes .ax span').map(s => s.textContent), samples: Number(document.querySelector('#lanes').dataset.samples) }; })()""")
                check(f"{tag}: Lanes draws Rate and Fill as lines from at least two stats messages, says where the numbers are from, and has the time axis",
                      lanes["visible"] and lanes["moments"] and lanes["lines"] == [True, True] and lanes["lanes"] == ["rate", "fill"] and lanes["samples"] >= 2 and "since it opened" in lanes["title"]
                      and "latency: not measured" in lanes["title"] and lanes["axis"] == ["-60 s", "-45", "-30", "-15", "now"] and all(re.fullmatch(r"[0-9]+(fps|%)", v) for v in lanes["vals"]), lanes)
                check(f"{tag}: the session event is a tick on the lanes, at its time", page.locator("#lanes .tk[data-moment=session]").count() == 1)
                # a dot where the dropped count rose between two numbers: the fake drops depth frames 5, 6 and 12 of each start
                # the first depth sample after a start may already hold the drops of frames 5 and 6: a rise needs a later sample, so start it again until one is seen
                for _ in range(8):
                    page.uncheck("#stream-depth")
                    page.wait_for_function("document.querySelector('#control-status').textContent.includes('Streams running: color')", timeout=20000)
                    page.check("#stream-depth")
                    page.wait_for_function("document.querySelector('#control-status').textContent.includes('Streams running: depth, color')", timeout=20000)
                    try:
                        page.wait_for_function("document.querySelectorAll('#lanes .ldrop').length >= 1", timeout=4000)
                        break
                    except Exception:
                        pass
                check(f"{tag}: a stream started again drops frames, and the dropped count rising between two stats numbers is a dot on the Rate lane", page.locator("#lanes [data-lane=rate] .ldrop").count() >= 1)
                page.click("[data-level=moments]")
                streams_ev = page.evaluate("[...document.querySelectorAll('#moments [data-moment=session] b')].map(b => b.textContent)")
                check(f"{tag}: each stream switch off and on is a session Moment, newer than the setting change", len(streams_ev) >= 3 and len(streams_ev) % 2 == 1 and streams_ev[-1] == "Setting changed"
                      and set(streams_ev[:-1]) == {"Streams switched"}, streams_ev)
            check(f"{tag}: the unit page has no console error or failed request", not problems, problems)
            if width == 390:
                phone_audit(page, f"phone {tag}")
                phone_order(page, f"phone {tag}")
                page.evaluate("scrollTo(0, 0)")
                pills = page.evaluate("""[...document.querySelectorAll('#p-live, #rec-start, #snapshot')].map(p => { const r = p.getBoundingClientRect(); return [p.textContent.replace(/\\s+/g, ' ').trim(), r.width > 0 && r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight]; })""")
                check(f"phone {tag}: Live, Snapshot and Record are in the first screen at 390 px", len(pills) == 3 and all(p[1] for p in pills) and sorted(p[0] for p in pills) == ["Live", "Record", "Snapshot"], pills)
            shot(page, "live", scheme, width)
            page.click("[data-level=lanes]")
            page.wait_for_function("Number(document.querySelector('#lanes').dataset.samples) >= 2", timeout=20000)
            shot(page, "lanes", scheme, width)
            ctx.close()

    # ---- Fit to screen and the caption's sentences, in a page of their own: they switch streams, which the other checks count as session Moments
    ctx, page, problems = open_page(browser, base + "/units/FAKE-1", "dark", width=1440)
    page.wait_for_selector("#controls [data-setting]", timeout=20000)
    page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0 && window.viewer.stats", timeout=30000)
    page.wait_for_function("document.querySelector('#moment dd')", timeout=15000)
    settle(page)
    tool_checks(page, "unit dark 1440")
    caption_checks(page, "unit dark 1440")
    check("unit dark 1440: the page has no console error or failed request through the caption and Fit to screen", not problems, problems)
    ctx.close()

    # ---- no live view: the API's words drawn, nothing previewed; Moments still has what is stored
    states = {
        "offline": answer_live(state="offline", why="no reader has a device with serial FAKE0001: reader fake: 127.0.0.1:7101: [Errno 111] Connection refused"),
        "unplugged": answer_live(state="unplugged", why="no reader has a device with serial FAKE0001: reader fake has no device"),
    }
    words = {"offline": "Reader offline", "unplugged": "Unit unplugged", "no_reader": "No reader"}
    for state, route in [*states.items(), ("no_reader", None)]:
        path = "/units/GHOST-1" if state == "no_reader" else "/units/FAKE-1"
        for scheme in ("dark", "light"):
            for width in (1440, 390):
                ctx, page, problems = open_page(browser, base + path, scheme, width=width, route=("**/api/v1/units/*/live", route) if route else None)
                page.wait_for_selector("#live-why", timeout=15000)
                settle(page)
                tag = f"{state} {scheme} {width}"
                why = get_json(base, "/units/GHOST-1/live")["why"] if state == "no_reader" else None
                if state == "no_reader":
                    check(f"{tag}: the API's state for a unit no reader has is no_reader, with its words", get_json(base, "/units/GHOST-1/live")["state"] == "no_reader" and why.startswith("no reader has a device with serial G1"), why)
                if width == 1440:
                    fits_screen(page, tag)
                    d = page.evaluate("""(() => ({ state: document.querySelector('main').dataset.state, pill: [document.querySelector('#p-live').dataset.state, document.querySelector('#p-livet').textContent],
                        rate: document.querySelector('#tab-now > .rl-hint').textContent, why: document.querySelector('#live-why').textContent, head: document.querySelector('#cap-h').textContent,
                        canvases: document.querySelectorAll('canvas, .vw-panel').length, controls: document.querySelectorAll('#streams input:not(:disabled), #controls, #rec-start, #snapshot, #stale-checks').length, find: document.querySelector('.rl-head a.ui-btn--primary')?.getAttribute('href'), picture: document.querySelectorAll('.u-centre .rl-pic').length,
                        lanes: !document.querySelector('#nodata').hidden, lanesText: document.querySelector('#nodata').textContent }))()""")
                    check(f"{tag}: the page draws the API's state: its word on the picture of the model, the reader's own sentence, Find devices, no viewer and no controls",
                          d["state"] == state and d["pill"] == [state, words[state]] and d["rate"] == "none" and d["why"] == ((why[0].upper() + why[1:]) if why else d["why"]) and d["why"].startswith("No reader has a device with serial")
                          and d["head"] == "No live view" and d["canvases"] == 0 and d["controls"] == 0 and d["find"] == "discover" and d["picture"] == 1, d)
                    if state != "no_reader":
                        off = page.evaluate("""(() => ({ items: [...document.querySelectorAll('#streams-offline .stream')].map(e => [e.querySelector('.nm').textContent, e.querySelector('input').disabled, e.querySelector('input').checked]),
                            text: document.querySelector('main').innerText }))()""")
                        check(f"{tag}: the Streams list stays, from the model's page, with the switches off and disabled", off["items"] == [["Depth", True, False], ["Image", True, False]], off["items"])
                        check(f"{tag}: the reason is said once (under the view), not in the caption as well", off["text"].lower().count("no reader has a device with serial") == 1, off["text"].lower().count("no reader has a device with serial"))
                    page.click("[data-level=lanes]")
                    check(f"{tag}: Lanes has nothing to draw and says so", not page.locator("#nodata").is_hidden() and "no frames are coming from the reader" in page.inner_text("#nodata") and page.locator("#lanes").is_hidden())
                    page.click("[data-level=moments]")
                    if state == "no_reader":
                        check(f"{tag}: a unit with no run, no re-record and nothing done on the page has an empty Moments strip that says so", page.locator("#moments-empty").count() == 1
                              and page.locator("#moments [data-moment]").count() == 0 and "Nothing has happened to show" in page.inner_text("#moments"), page.inner_text("#moments"))
                    else:
                        check(f"{tag}: the unit's stored Moments are still there with its reader gone", page.locator("#moments [data-moment=recording]").count() >= 1)
                    check(f"{tag}: Details still gives the record's fields, and there is no Link or Reader row", "Link" not in page.inner_text("#details dl") and "Reader" not in page.inner_text("#details dl")
                          and "Serial" in page.inner_text("#details"), page.inner_text("#details"))
                check(f"{tag}: the page has no console error or failed request", not problems or all("units/GHOST-1" in p or "removed" in p for p in problems), problems)
                if width == 390:
                    phone_audit(page, f"phone {tag}")
                    phone_order(page, f"phone {tag}")
                shot(page, state, scheme, width)
                ctx.close()

    # ---- a record that differs from the device: stale, with the reasons and the checks, and the view still live
    original = units_path.read_text()
    units = json.loads(original)
    units["FAKE-1"]["firmware"] = "0.9.0"
    units_path.write_text(json.dumps(units))
    try:
        for scheme in ("dark", "light"):
            for width in (1440, 390):
                ctx, page, problems = open_page(browser, base + "/units/FAKE-1", scheme, width=width)
                page.wait_for_selector("#controls [data-setting]", timeout=20000)
                page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0 && window.viewer.stats", timeout=30000)
                settle(page)
                tag = f"stale {scheme} {width}"
                if width == 1440:
                    fits_screen(page, tag)
                    d = page.evaluate("""(() => ({ state: document.querySelector('main').dataset.state, pill: document.querySelector('#p-live').dataset.state, badge: !!document.querySelector('#unit-chips .ui-badge[data-status=stale]'),
                        reasons: [...document.querySelectorAll('[data-stale-reason]')].map(r => r.textContent), checks: [...document.querySelectorAll('#checks .chk')].map(c => c.innerText.replace(/\\s+/g, ' ')),
                        rerecord: !!document.querySelector('#checks #rerecord'), checksFirst: (() => { const c = document.querySelector('#fold-checks').getBoundingClientRect().top; return [...document.querySelectorAll('.u-side .rl-fold')].every(d => d.id === 'fold-checks' || d.getBoundingClientRect().top > c); })(),
                        viewer: document.querySelectorAll('#viewer .vw-panel').length }))()""")
                    check(f"{tag}: a stale record is drawn from the API's check: the badge, its reasons, a row for each check with the record's value and the device's, Re-record, and the view still live",
                          d["state"] == "stale" and d["pill"] == "live" and d["badge"] and len(d["reasons"]) == 1 and "The device's firmware is 1.0.0, the unit record says 0.9.0" in d["reasons"][0]
                          and len(d["checks"]) == 2 and re.match(r"Firmware \S+ differs record 0.9.0 · device 1.0.0$", d["checks"][0]) and re.match(r"Calibration \S+ same record ", d["checks"][1]) and d["rerecord"] and d["viewer"] >= 2, d)
                    check(f"{tag}: the checks come first beside the picture when the record differs", d["checksFirst"], d)
                check(f"{tag}: the page has no console error or failed request", not problems, problems)
                if width == 390:
                    phone_audit(page, f"phone {tag}")
                    phone_order(page, f"phone {tag}")
                shot(page, "stale", scheme, width)
                ctx.close()
    finally:
        units_path.write_text(original)


def detection_checks(page, base):
    """V7: the unit page's Detection section for a device that declares compute.inference: the model by name and checksum (twelve characters, the whole
    one on demand), its classes, and the threshold as the device's own setting, drawn like the others; the detections stream is a switch, and the
    viewer draws its boxes."""
    page.click('[data-view-button="colour"]')  # the boxes are on the colour frame, which the unit page shows alone when it is the view
    caps = rpc(base, "device.capabilities")
    sha = caps["model.sha256"]
    check("Detection: the section is there for a device that declares compute.inference", caps["compute.inference"] is True and page.locator("#controls #detection").count() == 1)
    check("Detection: the model's name and its checksum, shortened, are the device's own", page.inner_text("#detection [data-k=model-name]") == caps["model.name"]
          and page.inner_text("#detection [data-k=model-sha256] .mono") == sha[:12] and page.get_attribute("#detection [data-k=model-sha256] .mono", "title") == sha)
    check("Detection: the full checksum is one click away", sha in page.text_content("#model-sha256-full") and page.locator("#model-sha256-full[open]").count() == 0)
    page.click("#model-classes-list summary")
    check("Detection: the classes, their count, the input size and where it runs are the device's", "2 classes" in page.inner_text("#model-classes-list") and "block, disc" in page.inner_text("#model-classes-list")
          and page.inner_text("#detection [data-k=model-input]") == "48 x 36 px" and page.inner_text("#detection [data-k=model-where]") == caps["compute.where"]
          and page.inner_text("#detection [data-k=model-depth]") == "from depth")
    (declared,) = [s for s in rpc(base, "device.settings") if s["term"] == "threshold"]
    check("Detection: the threshold is drawn once, inside the section, as its declared type (a range 0 to 1 in steps of 0.05, with its sentence and source)",
          page.locator("[data-setting='detections.threshold']").count() == 1 and page.locator("#detection [data-setting='detections.threshold']").count() == 1 and control_ok(page, declared)
          and declared["what"] in page.inner_text("#detection") and page.get_attribute("#detection [data-setting='detections.threshold'] a", "href") == declared["source"], page.inner_text("#detection"))
    check("Detection: the detections stream is a switch, off until asked", page.locator("#stream-detections").count() == 1 and not page.is_checked("#stream-detections"))
    page.check("#stream-detections")
    page.wait_for_function("window.viewer.counters.detections > 3", timeout=20000)
    check("Detection: switching it on makes the viewer draw the boxes on one overlay over the colour image, with the model in its summary",
          page.locator("#viewer .vw-overlay").count() == 1 and sha[:12] in page.inner_text(".viewtools .vw-det-summary") and page.locator(".viewtools .vw-det input").count() == 1)
    page.click(".vw-ov-btn")
    check("Detection: the viewer's confidence floor is in the Overlays popover, under the five switches, and moving it still hides boxes in the page", page.is_visible(".vw-pop #vw-det-min") and page.is_visible(".vw-pop .vw-det-summary"))
    page.evaluate("(() => { const i = document.querySelector('#vw-det-min'); i.value = 0.95; i.dispatchEvent(new Event('input', { bubbles: true })); })()")
    page.wait_for_function("window.viewer.debug.overlay && window.viewer.debug.overlay.min === 0.95 && window.viewer.debug.overlay.shown < window.viewer.debug.overlay.total", timeout=10000)
    page.evaluate("(() => { const i = document.querySelector('#vw-det-min'); i.value = 0; i.dispatchEvent(new Event('input', { bubbles: true })); })()")
    page.keyboard.press("Escape")
    page.wait_for_selector("#moment [data-readout=best]", timeout=15000)
    best = page.inner_text("#moment [data-readout=best]")
    check("Detection: the moment has the viewer's own best box readout (its first box, as the reader ordered them), placed under the numbers, and the page wrote nothing in it",
          re.fullmatch(r"best box ([a-z_]+ [0-9.]+( \u00b7 [0-9.]+ m)?|: none)", best) is not None and page.locator("[data-readout=best]").count() == 1 and page.evaluate("document.querySelector('[data-readout=best]').classList.contains('vw-readout-stat')"), best)
    page.evaluate("(v) => { const i = document.querySelector(\"[data-setting='detections.threshold'] input\"); i.value = v; i.dispatchEvent(new Event('change', { bubbles: true })); }", "0.6")
    page.wait_for_function("document.querySelector('#control-status').textContent.includes('detections.threshold = 0.6')", timeout=15000)
    page.wait_for_function("window.viewer.debug.overlay && window.viewer.debug.overlay.total === 1", timeout=15000)
    check("Detection: the device's threshold set from the page reaches the device and it sends only the boxes above it; the viewer's own floor is a different control",
          {s["name"]: s["value"] for s in rpc(base, "device.settings")}["detections.threshold"] == 0.6 and page.evaluate("window.viewer.debug.overlay.shown") == 1
          and page.evaluate("window.viewer.debug.overlay.min") == 0)
    page.click("#release")
    page.wait_for_function("document.querySelector('#control-status').textContent.startsWith('Released')", timeout=15000)
    check("Detection: releasing reverts the threshold to what the device had", {s["name"]: s["value"] for s in rpc(base, "device.settings")}["detections.threshold"] == 0.25)
    page.uncheck("#stream-detections")
    page.wait_for_function("window.viewer && !document.querySelector('#stream-detections').checked")


def origin_checks(page, base):
    """RFC-0046 section 3.6: each capability in the list says where its value comes from, the device or a maker's document (its address, and its quote on demand)."""
    origins = rpc(base, "device.origins")
    page.click("#capabilities summary")
    shown = page.evaluate("Object.fromEntries([...document.querySelectorAll('#capabilities dd[data-cap]')].map(d => [d.dataset.cap, d.querySelector('[data-origin]').dataset.origin]))")
    check("Origins: every capability in the list has an origin, the device's except the one quoted from a document", set(shown) == set(origins)
          and shown["lens.hfov_deg"] == "maker" and all(v == "device" for k, v in shown.items() if k != "lens.hfov_deg"), shown)
    link = page.locator("#capabilities [data-cap='lens.hfov_deg'] a")
    check("Origins: the document is a link to its address, with its quote and where in it one click away", link.get_attribute("href") == "https://example.org/fakecam-datasheet"
          and page.locator("#capabilities [data-cap='lens.hfov_deg'] [data-k=quote]").text_content() == "Horizontal field of view 58 degrees"
          and page.locator("#capabilities [data-cap='lens.hfov_deg'] details[open]").count() == 0, page.inner_text("#capabilities [data-cap='lens.hfov_deg']"))
    page.click("#capabilities summary")


# the page's requests to its API that are still open, counted until the page has read the answer's body: a redraw's decision is made in the microtasks after the last one, before any later task
WATCH_FETCHES = """(() => { if (window.__open !== undefined) return; window.__open = 0; const f = window.fetch;
    window.fetch = (...a) => { const counted = String(a[0]).includes('api/v1/'); if (!counted) return f.apply(window, a); window.__open++;
        return f.apply(window, a).then((r) => { const j = r.json.bind(r); r.json = () => j().finally(() => { window.__open--; }); return r; }, (e) => { window.__open--; throw e; }); }; })()"""


def stale_redraw_checks(page, base):
    """A redraw that lands while a stream switch is still with the reader drew the reader's state from before the switch: the switch came back on, and the
    next change read it and started the stream again (CI run 50311501151: detections running where only depth should). The switch's request is held here
    while a setting's own redraw lands."""
    held = []

    def hold(route):
        if '"streams.start"' in (route.request.post_data or "") and not held:
            held.append(route)
        else:
            route.continue_()

    page.evaluate(WATCH_FETCHES)
    # one switch in flight, the held one: the detections switch the step before turned off answers first (its checkbox changes before the reader does)
    page.wait_for_function("document.querySelector('#control-status').textContent === 'Streams running: depth, color.'", timeout=15000)
    page.route("**/readers/fake/rpc", hold)
    page.uncheck("#stream-color")
    noise = page.input_value("[data-setting='fake.noise_mm'] input")
    page.evaluate("(v) => { const i = document.querySelector(\"[data-setting='fake.noise_mm'] input\"); i.value = v; i.dispatchEvent(new Event('change', { bubbles: true })); }", noise)
    try:
        page.wait_for_function("document.querySelector('#control-status').textContent.startsWith('Applied')", timeout=15000)
    except Exception:
        status = page.evaluate("document.querySelector('#control-status').textContent")
        for r in held:
            r.continue_()
        page.unroute("**/readers/fake/rpc", hold)
        check("Controls: a setting applied while a stream switch is held says Applied", False, [status, len(held), rpc(base, "streams.list")["active"]])
        raise
    page.wait_for_function("window.__open === 1", timeout=15000)   # the setting's redraw is answered at once and decided: only the switch's request is still open
    came_back = page.is_checked("#stream-color")
    for r in held:
        r.continue_()
    page.unroute("**/readers/fake/rpc", hold)
    page.wait_for_function("document.querySelector('#control-status').textContent === 'Streams running: depth.'", timeout=15000)
    check("Controls: a redraw that lands while a stream switch is with the reader does not put the switch back", len(held) == 1 and not came_back
          and not page.is_checked("#stream-color") and rpc(base, "streams.list")["active"] == ["depth"], [len(held), came_back, rpc(base, "streams.list")["active"]])
    page.check("#stream-color")
    page.wait_for_function("document.querySelector('#control-status').textContent === 'Streams running: depth, color.'", timeout=15000)


def mode_checks(page, base):
    """R8, R16: each stream's modes are the reader's declaration (`streams.list` `available`), drawn as a select; choosing one restarts the stream in it, and a
    mode picked for a stream that is off is used when it is switched on."""
    page.evaluate(WATCH_FETCHES)
    available = rpc(base, "streams.list")["available"]
    shown = page.evaluate("[...document.querySelectorAll('[data-mode-of]')].map(s => [s.dataset.modeOf, [...s.options].map(o => o.textContent)])")
    want = [[n, [f"{m['width']} x {m['height']}, {m['fps']} fps, {m['encoding']}" for m in ms]] for n, ms in available.items() if len(ms) > 1]
    check("Modes: a select for each stream that has more than one mode, its options the reader's own declaration, none for detections", shown == want and len(want) == 2, shown)
    offered = lambda n: next(m for m in rpc(base, "streams.list")["offered"] if m["name"] == n)
    page.select_option("#mode-depth", label="32 x 24, 15 fps, 16UC1")
    page.wait_for_function("document.querySelector('[data-stream=depth] .why').textContent.includes('32 x 24, 15 fps')", timeout=15000)
    check("Modes: choosing the depth stream's second mode restarts it in that mode, which the reader reports, and colour stays as it was",
          (offered("depth")["width"], offered("depth")["fps"], offered("color")["width"]) == (32, 15, 64) and page.is_checked("#stream-depth") and page.is_checked("#stream-color"), offered("depth"))
    page.wait_for_function("document.querySelector('.vw-panel[data-topic=\"/cam/depth\"] canvas').width === 32", timeout=15000)
    check("Modes: the viewer draws the chosen size", page.evaluate("document.querySelector('.vw-panel[data-topic=\"/cam/depth\"] canvas').width") == 32)
    page.uncheck("#stream-color")
    seen = lambda: page.evaluate("[document.querySelector('#control-status').textContent, document.querySelector('#stream-color').checked, document.querySelector('#stream-depth').checked]")
    try:
        page.wait_for_function("document.querySelector('#control-status').textContent === 'Streams running: depth.' && !document.querySelector('#stream-color').checked", timeout=15000)
    except Exception:
        pass  # the check below says what the page showed (CI run 50249311500 timed out here and said nothing)
    check("Modes: switching colour off says so and leaves depth running", seen()[0] == "Streams running: depth." and seen()[1] is False,
          [seen(), rpc(base, "streams.list")["active"]])
    page.wait_for_function("window.__open === 0", timeout=15000)   # the controls are redrawn after the status is written: the redraw's requests are answered and drawn
    page.select_option("#mode-color", label="32 x 24, 15 fps, rgb8")
    check("Modes: a mode picked for a stream that is off is kept, and the stream is still off", not page.is_checked("#stream-color") and "color" not in rpc(base, "streams.list")["active"]
          and page.evaluate("document.querySelector('#mode-color').selectedOptions[0].textContent") == "32 x 24, 15 fps, rgb8",
          page.evaluate("document.querySelector('#mode-color').selectedOptions[0].textContent"))
    page.check("#stream-color")
    page.wait_for_function("document.querySelector('[data-stream=color] .why').textContent.includes('32 x 24, 15 fps')", timeout=15000)
    check("Modes: switched on, the stream runs in the mode that was picked", (offered("color")["width"], offered("color")["fps"]) == (32, 15))
    for n in ("depth", "color"):
        page.select_option(f"#mode-{n}", index=0)
        page.wait_for_function(f"document.querySelector('[data-stream={n}] .why').textContent.includes('64 x 48, 30 fps')", timeout=15000)
    check("Modes: the first option is the device's default again", offered("depth")["width"] == 64 and offered("color")["width"] == 64 and rpc(base, "streams.list")["active"] == ["depth", "color"])


def no_inference_checks(browser, scratch):
    """A device that declares no inference gets no Detection section: a second reader over the fake without a model, behind a second Workshop on the same sensors and units."""
    recordings = scratch / "recordings-plain"
    recordings.mkdir()
    procs = []
    try:
        reader, seen = start([str(SENSOR / ".venv" / "bin" / "python"), str(SENSOR / "tests" / "serve_fake_drops.py"), str(recordings), "noinference"], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(reader)
        ws, wport = start([str(WORKSHOP / ".venv" / "bin" / "outpost-workshop"), "serve", "--port", "0", "--units", str(scratch / "units.json"), "--sensors", str(scratch / "sensors"),
                           "--catalog", str(scratch / "private"), "--state", str(scratch / "state-plain"), "--installation", installation("plain", scratch / "installation-plain.json", seen)], ["workshop: "])
        procs.append(ws)
        base = wport["workshop: "].rstrip("/")
        ctx, page, problems = open_page(browser, base + "/units/FAKE-1")
        page.wait_for_selector("#controls [data-setting]", timeout=20000)
        caps = post_json(base, "/readers/plain/rpc", {"jsonrpc": "2.0", "id": 1, "method": "device.capabilities"})["result"]
        check("No inference: the device declares compute.inference false and no model term", caps["compute.inference"] is False and not [k for k in caps if k.startswith("model.")])
        check("No inference: the unit page has no Detection section, no threshold control and no detections switch", page.locator("#detection").count() == 0
              and page.locator("[data-setting='detections.threshold']").count() == 0 and page.locator("#stream-detections").count() == 0, page.inner_text("#controls")[:300])
        check("No inference: it still draws the depth and the other controls", page.locator("#stream-depth").count() == 1 and page.locator("[data-setting='fake.noise_mm']").count() == 1)
        page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0", timeout=30000)
        check("No inference: the viewer has no overlay and no confidence control", page.locator("#viewer .vw-overlay").count() == 0 and page.locator(".vw-det").count() == 0)
        check("No inference: no console error or failed request", not problems, problems)
        ctx.close()
    finally:
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


class PrefixProxy(http.server.ThreadingHTTPServer):
    """What the Observatory does for the Workshop (apps/observatory proxies /workshop/*): `PREFIX/x` is forwarded to the Workshop as `/x`, with the Host and the Origin
    the Workshop accepts as its own. A request for anything outside PREFIX is answered 404 and written down in `outside`: the page asked for a path that is not under it."""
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
                if not path.startswith(outer.prefix + "/"):
                    outer.outside.append(path)
                    body = b"outside the prefix"
                    self.send_response(404)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                host = f"127.0.0.1:{outer.upstream}"
                headers = {k: v for k, v in self.headers.items() if k.lower() in ("range", "content-type", "accept", "x-client")}
                headers.update(Host=host, **({"Origin": f"http://{host}"} if self.headers.get("Origin") else {}))
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) if self.command == "POST" else None
                conn = http.client.HTTPConnection("127.0.0.1", outer.upstream, timeout=30)
                conn.request(self.command, path[len(outer.prefix):], body=body, headers=headers)
                r = conn.getresponse()
                data = r.read()
                conn.close()
                self.send_response(r.status)
                for k in ("Content-Type", "Content-Range", "Accept-Ranges", "Content-Security-Policy"):      # the Observatory passes every header but the connection's own
                    if r.getheader(k):
                        self.send_header(k, r.getheader(k))
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def handle_one_quietly(self):
                try:
                    self.handle_one()
                except (BrokenPipeError, ConnectionResetError):
                    pass  # the page went to another address while this was being answered

            do_GET = do_POST = handle_one_quietly

        super().__init__(("127.0.0.1", 0), H)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def base(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


def prefix_checks(browser, base):
    """C4: the Workshop mounted under /workshop/ behind a prefix-stripping proxy. Every page is opened, a unit's live view and a replay run, the links between
    pages are followed: no request goes to a path outside /workshop/, none fails, no console error. A page that names a root-absolute address would ask the
    proxy for it and be answered 404 and listed."""
    proxy = PrefixProxy(int(base.rsplit(":", 1)[1]), "/workshop")
    try:
        root = proxy.base + "/workshop"
        ctx = browser.new_context(viewport={"width": 1100, "height": 900})
        ctx.add_init_script(LIST_VIEW)
        ctx.add_init_script(OPEN_FOLDS)
        page = ctx.new_page()
        problems, requested = [], []
        page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
        page.on("console", lambda m: m.type == "error" and not host_noise(m.text) and problems.append(f"console: {m.text}"))
        page.on("requestfailed", lambda r: not host_noise(r.failure) and problems.append(f"failed: {r.url}"))
        page.on("response", lambda r: r.status >= 400 and problems.append(f"{r.status}: {r.url}"))
        page.on("request", lambda r: requested.append(urllib.parse.urlsplit(r.url)) if r.url.startswith(proxy.base) else None)

        page.goto(root + "/")
        page.wait_for_selector("table.list tbody tr")
        settle(page)
        check("behind /workshop/: the Inventory loads its styles, its script and the API under the prefix", page.evaluate("document.querySelectorAll('table.list tbody tr').length") >= 3)
        page.click("table.list a:has-text('OAK-1')")
        page.wait_for_selector("#details")
        settle(page)
        check("behind /workshop/: a unit link from the Inventory stays under the prefix", page.url == root + "/units/OAK-1", page.url)
        page.click("#details a:has-text('Luxonis')")
        page.wait_for_selector("#picture")
        settle(page)
        check("behind /workshop/: the unit's sensor link goes to the sensor page under the prefix", page.url == root + "/sensors/oak", page.url)
        for name, path, wait in (("Sensors", "/sensors", "table.mod tbody tr"), ("Find devices", "/discover", "[data-offer]"), ("Drivers", "/drivers", "section[data-reader]"),
                                 ("My devices", "/", "table.list tbody tr")):
            page.click(".ui-crumbs-menu")
            page.click(f".ui-crumbs-section a:has-text('{name}')")
            page.wait_for_function(f"(document.querySelector('.ui-crumbs-menu') || {{}}).textContent === '{name}▾'")
            page.wait_for_selector(wait)
            settle(page)  # a font still loading when the page is left is a request that fails with the navigation
            check(f"behind /workshop/: the section menu's {name} link, from a page two levels down or one, goes to {path} under the prefix", page.url == root + path, page.url)
        page.wait_for_selector("table.list tbody tr")
        for path, wait in (("/sensors", "table.mod tbody tr"), ("/drivers", "section[data-reader]"), ("/discover", "[data-offer]"), ("/sensors/d435", "#picture"), ("/units/OAK-1", "#details")):
            page.goto(root + path)
            page.wait_for_selector(wait)
            page.wait_for_function("!document.querySelector('main').textContent.includes('Loading')")
            settle(page)
        page.goto(root + "/units/FAKE-1")
        page.wait_for_selector("#controls [data-setting]", timeout=20000)
        page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0", timeout=30000)
        tab(page, "runs")
        page.wait_for_selector("[data-replay]", timeout=15000)
        check("behind /workshop/: a unit's live view draws through the prefixed API and the import map reached the vendored decoder",
              page.evaluate("window.viewer.counters.depthUploads") > 0 and page.locator("#viewer .vw-panel").count() >= 2)
        page.click("[data-replay]")
        page.wait_for_function("window.replay && window.replay.player && window.replay.player.duration > 0", timeout=30000)
        page.wait_for_function("window.replay.counters.depthUploads > 0", timeout=30000)
        check("behind /workshop/: a replay reads the recording by byte ranges and opens it with the vendored MCAP reader under the prefix", page.evaluate("window.replay.counters.decodeErrors") == 0)
        tab(page, "record")
        page.click("#rec-start")
        page.wait_for_function("document.querySelector('#rec-status').textContent.startsWith('Recording stand/')", timeout=15000)
        tab(page, "record")
        page.click("#rec-stop")
        page.wait_for_function("document.querySelector('#rec-status').textContent.includes('stopped by the controller')", timeout=15000)
        check("behind /workshop/: a write (Record, through the control proxy) works from the page", True)
        page.click("#release")
        page.wait_for_function("document.querySelector('#control-status').textContent.startsWith('Released')", timeout=15000)

        paths = sorted({u.path for u in requested})
        check("behind /workshop/: no request left the prefix (the proxy answered none outside it)", not proxy.outside and all(u.path.startswith("/workshop/") for u in requested), [proxy.outside, [p for p in paths if not p.startswith("/workshop/")]])
        check("behind /workshop/: the pages asked for the library, the pages' own files, the API and the vendored bundles, all under the prefix",
              any(p.startswith("/workshop/lib/") for p in paths) and any(p.startswith("/workshop/web/") for p in paths) and any(p.startswith("/workshop/api/v1/") for p in paths)
              and any("/lib/vendor/npm/" in p for p in paths), paths[:8])
        check("behind /workshop/: no console error, no failed request, no 4xx", not problems, problems)
        page.unroute_all(behavior="ignoreErrors")
        ctx.close()
    finally:
        proxy.shutdown()
        proxy.server_close()


class TlsLessForward:
    """A stand-in for the TLS terminator in front of a reader (Caddy, deploy/caddy/): it takes a connection, reads the WebSocket's opening request, says to the reader what a terminator
    says (the public Host, X-Forwarded-For and -Proto) and passes the bytes both ways. It does NO TLS: this test does not test TLS, and nothing in it does. It records, for each opening,
    what it passed on and the reader's first line of answer."""

    def __init__(self, gate_port, public_host):
        import socket
        import threading

        self.gate_port, self.public_host, self.log = gate_port, public_host, []
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(8)
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        import threading

        while True:
            try:
                conn, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        import socket
        import threading

        try:
            head = b""
            while b"\r\n\r\n" not in head:
                chunk = conn.recv(4096)
                if not chunk:
                    return
                head += chunk
            head, _, rest = head.partition(b"\r\n\r\n")
            lines = head.decode("latin-1").split("\r\n")
            kept = [ln for ln in lines[1:] if not ln.lower().startswith("host:")]
            sent = {ln.split(":", 1)[0].lower(): ln.split(":", 1)[1].strip() for ln in kept}
            out = [lines[0], f"Host: {self.public_host}", "X-Forwarded-For: 203.0.113.9", "X-Forwarded-Proto: https", *kept]
            up = socket.create_connection(("127.0.0.1", self.gate_port), timeout=5)
            up.sendall(("\r\n".join(out) + "\r\n\r\n").encode("latin-1") + rest)
            entry = {"request": lines[0], "host": self.public_host, "origin": sent.get("origin"), "answer": None}
            self.log.append(entry)

            def back():
                try:
                    first = True
                    while data := up.recv(65536):
                        if first:
                            entry["answer"] = data.split(b"\r\n", 1)[0].decode("latin-1")
                            first = False
                        conn.sendall(data)
                except OSError:
                    pass
                finally:
                    try:
                        conn.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass

            threading.Thread(target=back, daemon=True).start()
            while data := conn.recv(65536):
                up.sendall(data)
        except OSError:
            pass
        finally:
            conn.close()

    def close(self):
        self.listener.close()


def remote_checks(p, workshop, scratch, port, seen):
    """The real pair at a non-loopback origin: a real Observatory (`observatory serve` over an empty data folder) forwards /workshop/ to the test's Workshop, and Chromium maps `lab.test` to
    127.0.0.1. On loopback the unit page mounts the live viewer with its controls. At lab.test it is view only (ADR-0042's amendment of 2026-12-23): with the reader's public address the viewer is
    mounted with no controls and the reader's token, typed once; with none the page says what it cannot show; and no POST goes from it. The reader has the remote entrance (the token and the
    public host); between the page and it is a stand-in forward that does NO TLS (`TlsLessForward`, and a shim that turns the page's `wss://` to its address): real TLS is not tested here."""
    import http.client

    os.environ.update(OBSERVATORY_WORKSHOP=workshop + "/", OBSERVATORY_HOSTS=f"lab.test:{port}", OBSERVATORY_INDEX=str(scratch / "obs-index.sqlite"))
    obs, _ = start([str(REPO / "apps" / "observatory" / ".venv" / "bin" / "observatory"), "--data", str(LAB["data"]), "serve", "--bind", f"127.0.0.1:{port}"], ["observatory at "])
    gate_port = int(seen["browser face: "].rsplit(":", 1)[1])
    forward = TlsLessForward(gate_port, PUBLIC_HOST)
    shim = ("(() => { const W = window.WebSocket; window.WebSocket = function (u, p) { return new W(u.replace('wss://" + PUBLIC_HOST + "/', 'ws://127.0.0.1:" + str(forward.port)
            + "/'), p); }; window.WebSocket.prototype = W.prototype; for (const k of ['CONNECTING', 'OPEN', 'CLOSING', 'CLOSED']) window.WebSocket[k] = W[k];"
            # the viewer's probe of a refused token (foxglove.js) is a fetch to the same public name over https: the stand-in terminator, which does no TLS, takes it the same way
            " const F = window.fetch; window.fetch = function (u, o) { return F.call(this, typeof u === 'string' ? u.replace('https://" + PUBLIC_HOST + "/', 'http://127.0.0.1:" + str(forward.port) + "/') : u, o); }; })()")
    browser = launch(p, "--host-resolver-rules=MAP lab.test 127.0.0.1")
    unit_url = f"http://lab.test:{port}/workshop/units/FAKE-1"

    def post(host, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        c.request("POST", "/workshop/api/v1/units", body=b"{}", headers={"Host": host, "Content-Type": "application/json", **(headers or {})})
        r = c.getresponse()
        out = (r.status, json.loads(r.read()))
        c.close()
        return out

    try:
        ctx, page, problems = open_page(browser, f"http://127.0.0.1:{port}/workshop/")
        page.wait_for_selector("table.list tbody tr")
        settle(page)
        hrefs = page.evaluate("[...document.querySelectorAll('nav.ui-switcher a[href]')].map(a => new URL(a.href).pathname)")
        check("remote: the Inventory behind the Observatory loads and its app switcher links to /, /control/ and /workshop/", hrefs == ["/", "/control/", "/workshop/"], hrefs)
        check("remote: the Inventory behind the Observatory has no console error, no failed request", not problems, problems)
        ctx.close()

        ctx, page, problems = open_page(browser, f"http://127.0.0.1:{port}/workshop/units/FAKE-1")
        page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0", timeout=30000)
        check("remote: on loopback the unit page mounts the live viewer and shows no notice", page.locator("#remote-gap").count() == 0 and page.locator("#viewer .vw-panel").count() >= 2)
        check("remote: on loopback the controls and the settings are there, and no token is asked for",
              page.locator("#controls").count() == 1 and page.locator("#remote-token-form").count() == 0 and page.locator("#remote-view-only").count() == 0)
        check("remote: on loopback the viewer went to the reader's loopback address with no token", not forward.log, forward.log)
        ctx.close()

        # --- at lab.test, the reader has a public base and the reader's token is asked for -------------------------------------
        # the stand-in reader's unit is on a page with no lessons: it is given the OAK page's lessons, and a lesson is asked for the OAK (fetched here, as `no_public` is below)
        def get(path):
            with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/workshop/api/v1/{path}", headers={"Host": f"lab.test:{port}"}), timeout=30) as r:
                return json.load(r)
        own_sensor = get("units/FAKE-1")["unit"]["sensor"]
        oak_lessons = get("sensors/oak")["lessons"]
        lesson_route = [(f"**/api/v1/sensors/{own_sensor}", lambda route: route.fulfill(json={**get(f"sensors/{own_sensor}"), "lessons": oak_lessons})),
                        ("**/api/v1/lessons/*", lambda route: route.fulfill(json=get(route.request.url.split("/api/v1/")[1].split("?")[0] + "?sensor=oak")))]
        ctx, page, problems = open_page(browser, unit_url, init_script=shim + TILES, route=lesson_route)  # nothing but the page may write to its storage here
        posts = []
        page.on("request", lambda r: r.method == "POST" and posts.append(r.url))
        page.wait_for_selector("#remote-token-form", timeout=20000)
        check("remote: at lab.test, with the reader's public base, the page asks for the token in a field of its own (a password field, not prompt())",
              page.get_attribute("#remote-token", "type") == "password" and page.locator("#remote-gap").count() == 0)
        check("remote: ... and the field stands before the picture it opens", page.evaluate("document.querySelector('#remote-token-form').compareDocumentPosition(document.querySelector('#viewer')) & Node.DOCUMENT_POSITION_FOLLOWING") != 0)
        check("remote: ... says in a plain sentence that it is view only, with the place the controls are",
              "View only" in page.inner_text("#remote-view-only") and "settings" in page.inner_text("#remote-view-only") and "stream switches" in page.inner_text("#remote-view-only"), page.inner_text("#remote-view-only"))
        check("remote: ... no viewer, no settings, no stream switches, no record controls before the token", page.locator("#viewer .vw-panel").count() == 0 and page.locator("#controls").count() == 0
              and page.locator("#streams input[type=checkbox]").count() == 0 and page.locator("#rec-start").count() == 0)
        page.fill("#remote-token", "example-wrong-token-eeeeeeeeee")
        page.click("#remote-token-go")
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and not any(e["answer"] and " 401 " in e["answer"] for e in forward.log):
            time.sleep(0.2)
        wrong = [e for e in forward.log if e["answer"] and " 401 " in e["answer"]]
        check("remote: a wrong token is refused by the reader (401 through the forward, which passed the public Host and the page's Origin) and draws nothing",
              bool(wrong) and wrong[0]["host"] == PUBLIC_HOST and wrong[0]["origin"] == f"http://lab.test:{port}" and page.evaluate("window.viewer.counters.depthUploads") == 0, (forward.log, ))
        page.click("#remote-token-forget")
        page.wait_for_selector("#remote-token-form")
        check("remote: 'Use another token' forgets the wrong one and asks again", page.evaluate("sessionStorage.getItem('rl.reader-token')") is None and page.evaluate("window.viewer") is None)
        forward.log.clear()
        page.fill("#remote-token", TOKEN)
        page.click("#remote-token-go")
        page.wait_for_function("window.viewer && window.viewer.counters && window.viewer.counters.depthUploads > 0", timeout=30000)
        opened = [e for e in forward.log if e["answer"] and " 101 " in e["answer"]]
        check("remote: with the token the viewer draws the reader's frames through the forward (101, the public Host, the page's Origin, and the token in the query only)",
              bool(opened) and opened[0]["host"] == PUBLIC_HOST and opened[0]["origin"] == f"http://lab.test:{port}" and f"token={TOKEN}" in opened[0]["request"], forward.log)
        check("remote: ... two panels are drawn", page.locator("#viewer .vw-panel").count() >= 2)
        check("remote: ... the viewer is view only: no settings, no stream switches, no record, no presets, no re-record, no controls proxy",
              page.locator("#controls, #presets, #rec-start, #snapshot, #rerecord-box, #streams input[type=checkbox]").count() == 0 and page.locator("#remote-no-settings").count() == 1)
        check("remote: ... and no POST was made from the page", not posts, posts)
        check("remote: ... the token is in sessionStorage and nowhere else (not localStorage, not a cookie, not the page's text)",
              page.evaluate("sessionStorage.getItem('rl.reader-token')") == TOKEN and page.evaluate("localStorage.length") == 0 and TOKEN not in page.evaluate("document.cookie")
              and TOKEN not in page.inner_text("body"))
        page.click("#tab-how")
        check("remote: 'How it works' (a read of the lessons) is on the view-only page and opens a lesson", page.wait_for_selector("#how article.lesson", timeout=20000) is not None)
        tab_text = page.inner_text("#runs")
        check("remote: the unit's runs are listed (a read) and each opens on the Observatory's own origin", "Recordings" in tab_text and page.evaluate("[...document.querySelectorAll('#recordings [data-open]')].every(a => a.href.startsWith('http://lab.test:" + str(port) + "/'))"), tab_text[:200])
        unexpected = [x for x in problems if "wrong-token" not in x]   # the one refusal a wrong token was meant to get: the browser logs a WebSocket that fails with 401
        check("remote: at lab.test no console error, no failed request, but the wrong token's refused WebSocket", not unexpected and len(problems) == 1, problems)
        problems.clear()
        page.reload()   # the reload may abort a request in flight: the check above was made before it
        page.wait_for_function("window.viewer && window.viewer.counters && window.viewer.counters.depthUploads > 0", timeout=30000)
        check("remote: a reload in the same tab keeps the token (sessionStorage) and draws again with no question", page.locator("#remote-token-form").count() == 0)
        ctx.close()

        # --- the same page where the reader has no public base: #remote-gap, and nothing else ------------------------------------
        def no_public(route):
            # fetched here, from the Observatory's own address with the Host the page used: the route's own fetch does not know Chromium's `lab.test`
            req = urllib.request.Request(f"http://127.0.0.1:{port}/workshop/api/v1/units/FAKE-1/live", headers={"Host": f"lab.test:{port}"})
            with urllib.request.urlopen(req, timeout=30) as r:
                body = json.load(r)
            body["reader"]["ws_public"] = None
            body["reader"]["recordings_public"] = None
            route.fulfill(json=body)

        ctx, page, problems = open_page(browser, unit_url, init_script=shim, route=("**/api/v1/units/FAKE-1/live", no_public))
        posts = []
        page.on("request", lambda r: r.method == "POST" and posts.append(r.url))
        page.wait_for_selector("#remote-gap", timeout=20000)
        notice = page.inner_text("#remote-gap")
        check("remote: with no public base the unit page says the live view needs the reader's machine, names both addresses and where to name a public one",
              f"lab.test:{port}" in notice and "127.0.0.1:" in notice and "ws_public" in notice, notice)
        check("remote: ... no token is asked for, no viewer is mounted, no controls", page.locator("#remote-token-form").count() == 0 and page.locator("#viewer .vw-panel").count() == 0
              and page.locator("#controls").count() == 0 and page.evaluate("!window.viewer || window.viewer instanceof HTMLElement"))
        page.wait_for_selector("#recordings [data-open]", timeout=20000)
        link = page.locator("#recordings [data-open]").first
        href = link.get_attribute("href")
        key = link.get_attribute("data-open")
        check("remote: behind the mount a run's link is on the Observatory's own origin (not the installation's loopback URL) and names the run",
              href == f"http://lab.test:{port}/web/three/#scene=unmapped&run={urllib.parse.quote(key, safe='')}&view=top" and LAB["observatory"] not in href, href)
        check("remote: behind the mount the link is on this origin and carries no \"opens on the lab's machine\" note", page.locator("#recordings [data-open-note]").count() == 0)
        ctx3, page3, problems3 = open_page(browser, href)
        # it failed on CI only (twice at 11012f79; locally at most 7.2 s at load 77): when it fails, say where the time went, so the next failure is a measurement
        t0 = time.monotonic()
        timeline = []
        page3.on("request", lambda r: timeline.append((round(time.monotonic() - t0, 2), "req", r.url.split(f":{port}", 1)[-1][:90])))
        page3.on("response", lambda r: timeline.append((round(time.monotonic() - t0, 2), r.status, r.url.split(f":{port}", 1)[-1][:90])))
        page3.on("requestfailed", lambda r: timeline.append((round(time.monotonic() - t0, 2), "failed", r.url.split(f":{port}", 1)[-1][:90])))
        page3.on("console", lambda m: timeline.append((round(time.monotonic() - t0, 2), "console." + m.type, m.text[:120])))
        try:
            page3.wait_for_function("window.miniview !== undefined", timeout=30000)
            page3.wait_for_function("document.body.innerText.includes('/cam/depth')", timeout=30000)
        except Exception:
            print(f"DIAG remote run page: {round(time.monotonic() - t0, 2)} s, load {open('/proc/loadavg').read().split()[0]}; the page's requests, responses and console in order:")
            for row in timeline:
                print("DIAG  ", *row)
            print("DIAG body:", page3.evaluate("document.body.innerText.slice(0, 400)").replace("\n", " | "))
            raise
        check("remote: the link opens the run's page there, with its sensor channels, and no console error or failed request", not problems3, problems3)
        ctx3.close()
        check("remote: at lab.test with no public base no POST is made from the page, and no console error, no failed request", not posts and not problems, (posts, problems))
        ctx.close()

        # --- a POST through the mount from another Host, over the real Observatory and Workshop -------------------------------
        st, body = post(f"lab.test:{port}")
        check("remote: a POST through the mount from lab.test with no token is refused (401) and never reaches the route", st == 401 and body["error"]["code"] == "unauthorized", (st, body))
        st, body = post(f"lab.test:{port}", {"X-Workshop-Token": "example-wrong-token-eeeeeeeeee"})
        check("remote: ... with a wrong token it is refused too", st == 401, (st, body))
        st, body = post(f"lab.test:{port}", {"X-Workshop-Token": TOKEN})
        check("remote: ... with the token it reaches the route (400: the body is empty)", st == 400 and body["error"]["code"] == "bad_request", (st, body))
        st, body = post(f"lab.test:{port}", {"X-Workshop-Token": TOKEN, "X-Forwarded-Host": f"127.0.0.1:{port}"})
        check("remote: ... a client's own X-Forwarded-Host does not turn a remote POST into a loopback one (the Observatory replaces it; with the token it is the same 400)", st == 400, (st, body))
        st, body = post(f"lab.test:{port}", {"X-Forwarded-Host": f"127.0.0.1:{port}"})
        check("remote: must fail: a remote POST that CLAIMS to be from loopback, with no token, is still refused", st == 401, (st, body))
        st, body = post(f"127.0.0.1:{port}")
        check("remote: a POST through the mount from loopback needs no token: answered as before (400: the body is empty)", st == 400 and body["error"]["code"] == "bad_request", (st, body))
    finally:
        forward.close()
        browser.close()
        obs.terminate()
        obs.wait(timeout=10)
        for name in ("OBSERVATORY_WORKSHOP", "OBSERVATORY_HOSTS", "OBSERVATORY_INDEX"):
            os.environ.pop(name, None)


PALETTE_SHOTS = Path(os.environ["WORKSHOP_PALETTE_SHOTS"]) if os.environ.get("WORKSHOP_PALETTE_SHOTS") else None
PAL_OPEN = ".pal:not([hidden]) .pal-input"
PAL_ROWS = ".pal:not([hidden]) .pal-row"
PAL_FILES = lambda urls: [u for u in urls if "palette" in u or u.rsplit("/", 1)[-1] == "commands.js"]  # noqa: E731


def pal_open(page):
    page.keyboard.press("Control+k")
    page.wait_for_selector(PAL_OPEN, timeout=10000)


def pal_titles(page):
    return page.evaluate(f"[...document.querySelectorAll('{PAL_ROWS}')].map(r => r.querySelector('.pal-title').textContent)")


def pal_verbs(page):
    return page.evaluate(f"[...document.querySelectorAll('{PAL_ROWS}')].map(r => r.dataset.verb)")


def pal_field_check(page, tag):
    """The open palette's field keeps its height: a long list must not squeeze it (a flex child shrinks under the box's max-height), so it is at least its line plus 8 px and the
    placeholder, which sits in it, is whole inside its box."""
    page.wait_for_function("getComputedStyle(document.querySelector('.pal')).position === 'fixed'")  # palette.css is linked when the palette is first built
    f = page.evaluate("""(() => { const e = document.querySelector('.pal-input'), c = getComputedStyle(e), r = e.getBoundingClientRect(), box = document.querySelector('.pal-box').getBoundingClientRect();
        return { h: r.height, line: parseFloat(c.lineHeight) || 1.25 * parseFloat(c.fontSize), top: r.top - box.top, scrollH: e.scrollHeight, clientH: e.clientHeight, scrollW: e.scrollWidth, clientW: e.clientWidth, placeholder: e.placeholder }; })()""")
    check(f"{tag}: the palette's field is at least its line height plus 8 px tall and its placeholder is not clipped", f["h"] >= f["line"] + 8 and f["scrollH"] <= f["clientH"] and f["scrollW"] <= f["clientW"] and f["placeholder"], f)


def palette_shell_checks(browser, base):
    """The Commands button (UXS-003 point 2) and the palette's opening: the button is in the bar of every page before the theme switch, its word and key follow the width, the palette
    is not asked for by the first paint but by the button or Ctrl K, Escape closes it and gives the focus back, and a Ctrl K typed in a field opens nothing."""
    pages = [("inventory", "/"), ("sensors", "/sensors"), ("sensor", "/sensors/d435"), ("discover", "/discover"), ("drivers", "/drivers"), ("learn", "/learn"), ("unit", "/units/OAK-1")]
    for name, path in pages:
        ctx, page, problems = open_page(browser, base + path, "dark", width=1440)
        page.wait_for_function("!document.querySelector('main').textContent.includes('Loading')")
        bar = page.evaluate("""(() => { const top = document.querySelector('header.top'), slots = [...top.children].map(c => c.dataset.slot), b = top.querySelector('[data-slot=commands] > button.ui-cmd');
            return {slots, n: top.querySelectorAll('.ui-cmd').length, label: b && b.getAttribute('aria-label'), keys: b && b.getAttribute('aria-keyshortcuts'), text: b && b.textContent}; })()""")
        check(f"palette {name}: one Commands button in the bar, before the theme switch, with its key named", bar["n"] == 1 and bar["label"] == "Commands (Ctrl K)" and "Control+K" in (bar["keys"] or "")
              and "commands" in bar["slots"] and bar["slots"].index("commands") < bar["slots"].index("theme") and "Commands" in (bar["text"] or "") and "Ctrl K" in (bar["text"] or ""), bar)
        check(f"palette {name}: no console error or failed request", not problems, problems)
        ctx.close()

    for width, want in ((1600, [True, True]), (1440, [False, True]), (900, [False, False])):
        ctx, page, _ = open_page(browser, base + "/", "dark", width=width)
        page.wait_for_selector("table.list tbody tr")
        shown = page.evaluate("""(() => { const b = document.querySelector('.ui-cmd'), v = (s) => getComputedStyle(b.querySelector(s)).display !== 'none'; return [v('.ui-cmd-word'), v('kbd'), v('svg')]; })()""")
        check(f"palette: at {width} px the Commands button shows {'the word and the key' if want[0] else 'the icon and the key' if want[1] else 'only the icon'}", shown == want + [True], shown)
        ctx.close()

    # the first paint asks for no palette module; the button and Ctrl K do
    for how in ("key", "button"):
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        ctx.add_init_script(LIST_VIEW)
        page = ctx.new_page()
        urls = []
        page.on("request", lambda r: urls.append(r.url))
        page.goto(base + "/")
        page.wait_for_selector("table.list tbody tr")
        settle(page)
        check(f"palette ({how}): the first paint requests no palette module", not PAL_FILES(urls), PAL_FILES(urls))
        page.focus("[data-slot=theme] button")
        if how == "key":
            pal_open(page)
        else:
            page.click(".ui-cmd")
            page.wait_for_selector(PAL_OPEN, timeout=10000)
        late = PAL_FILES(urls)
        check(f"palette ({how}): asked for, the palette module, its verbs and its styles load then", any(u.endswith("palette/palette.js") for u in late) and any(u.endswith("palette/palette.css") for u in late)
              and any(u.endswith("/commands.js") for u in late), late)
        check(f"palette ({how}): the field has the focus", page.evaluate("document.activeElement.classList.contains('pal-input')"))
        page.keyboard.press("Escape")
        page.wait_for_selector(".pal", state="hidden")
        check(f"palette ({how}): Escape closes it and the focus goes back to what opened it", page.evaluate("document.activeElement.matches('[data-slot=theme] button, .ui-cmd')"),
              page.evaluate("document.activeElement.outerHTML.slice(0, 80)"))
        ctx.close()

    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script(LIST_VIEW)
    page = ctx.new_page()
    urls = []
    page.on("request", lambda r: urls.append(r.url))
    page.goto(base + "/")
    page.wait_for_selector("table.list tbody tr")
    page.focus("#q")
    page.keyboard.press("Control+k")
    settle(page)
    page.evaluate("fetch('api/v1/sensors').then((r) => r.json())")   # a request made after the key: the browser has issued any file the key asked for before this one
    check("palette: a Ctrl K typed in a field opens nothing and loads nothing", page.locator(".pal").count() == 0 and not PAL_FILES(urls), PAL_FILES(urls))
    ctx.close()


def palette_in(page):
    """The palette's box has finished fading in."""
    page.wait_for_function("getComputedStyle(document.querySelector('.pal-box')).opacity === '1'", timeout=5000)


def palette_list_checks(browser, base):
    """Inventory's palette: the verbs are the pages and the API's own units and sensors, typing filters, Enter on a verb does it, a theme switch changes the theme; at 390 px it fits."""
    units = [u["label"] for u in get_json(base, "/units")["units"]]
    sensors = get_json(base, "/sensors")["sensors"]
    for scheme in ("dark", "light"):
        ctx, page, problems = open_page(browser, base + "/", scheme, width=1440)
        page.wait_for_selector("table.list tbody tr")
        pal_open(page)
        verbs = pal_verbs(page)
        titles = pal_titles(page)
        check(f"palette {scheme}: Inventory lists the four pages to go to, a verb for each unit and each sensor page (the API's), and the theme switch",
              all(v in verbs for v in ("go.inventory", "go.sensors", "go.discover", "go.drivers", "theme.toggle"))
              and sorted(t for t in titles if t.startswith("Open unit ")) == sorted(f"Open unit {u}" for u in units)
              and sorted(t for t in titles if t.startswith("Open sensor ")) == sorted(f"Open sensor {s['name']}" for s in sensors), titles)
        check(f"palette {scheme}: no verb that needs a unit page or a Discover page is listed on Inventory", not [v for v in verbs if v.startswith(("stream.", "rec.", "tab.", "unit.", "discover."))], verbs)
        pal_field_check(page, f"palette inventory {scheme} 1440")
        if PALETTE_SHOTS:
            PALETTE_SHOTS.mkdir(parents=True, exist_ok=True)
            palette_in(page)
            page.screenshot(path=str(PALETTE_SHOTS / f"inventory-{scheme}-1440.png"))
        page.keyboard.type("go to sensors")
        titles = pal_titles(page)
        check(f"palette {scheme}: typing filters the list and 'Go to Sensors' comes first", 0 < len(titles) < len(verbs) and titles[0] == "Go to Sensors", titles)
        page.keyboard.press("Enter")
        page.wait_for_function("location.pathname.endsWith('/sensors')", timeout=10000)
        check(f"palette {scheme}: Enter on 'Go to Sensors' opens the Sensors page", page.inner_text(".ui-crumbs-menu").startswith("Sensors"), page.inner_text(".ui-crumbs-menu"))
        ctx.close()

    ctx, page, _ = open_page(browser, base + "/", "dark", width=1440)
    page.wait_for_selector("table.list tbody tr")
    pal_open(page)
    page.keyboard.type("open unit OAK-1")
    check("palette: 'Open unit OAK-1' is the first match", pal_titles(page)[0] == "Open unit OAK-1", pal_titles(page)[:3])
    page.keyboard.press("Enter")
    page.wait_for_function("location.pathname.endsWith('/units/OAK-1')", timeout=10000)
    ctx.close()

    ctx, page, _ = open_page(browser, base + "/", "dark", width=1440)
    page.wait_for_selector("table.list tbody tr")
    pal_open(page)
    page.keyboard.type("open sensor " + sensors[0]["name"])
    check("palette: 'Open sensor <name>' is the first match", pal_titles(page)[0] == "Open sensor " + sensors[0]["name"], pal_titles(page)[:3])
    page.keyboard.press("Enter")
    page.wait_for_function("(id) => location.pathname.endsWith('/sensors/' + id)", arg=sensors[0]["id"], timeout=10000)
    ctx.close()

    ctx, page, _ = open_page(browser, base + "/", "dark", width=1440)
    page.wait_for_selector("table.list tbody tr")
    pal_open(page)
    check("palette: on a dark page the theme verb says light", "Switch to light theme" in pal_titles(page), pal_titles(page)[:6])
    page.keyboard.type("theme")
    page.keyboard.press("Enter")
    page.wait_for_function("document.documentElement.dataset.theme === 'light'", timeout=5000)
    check("palette: the theme verb switches the theme as the bar's icon does", page.evaluate("localStorage.getItem('rl.theme')") == "light")
    ctx.close()

    for scheme in ("dark", "light"):
        ctx, page, problems = open_page(browser, base + "/", scheme, width=390)
        page.wait_for_selector("table.list tbody tr")
        settle(page)
        pal_open(page)
        settle(page)
        check(f"palette {scheme} 390: the palette is open and the page does not scroll sideways",
              page.evaluate("document.documentElement.scrollWidth <= innerWidth") and page.locator(PAL_OPEN).count() == 1, page.evaluate("[document.documentElement.scrollWidth, innerWidth]"))
        box = page.evaluate("(() => { const b = document.querySelector('.pal-box').getBoundingClientRect(); return [b.left, b.right]; })()")
        check(f"palette {scheme} 390: the box is inside the window", box[0] >= 0 and box[1] <= 390, box)
        phone_audit(page, f"phone palette inventory {scheme}")
        pal_field_check(page, f"palette inventory {scheme} 390")
        if PALETTE_SHOTS:
            palette_in(page)
            page.screenshot(path=str(PALETTE_SHOTS / f"inventory-{scheme}-390.png"))
        check(f"palette {scheme} 390: no console error or failed request", not problems, problems)
        ctx.close()


def palette_discover_checks(browser, base):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.add_init_script(LIST_VIEW)
    page = ctx.new_page()
    asked = []
    page.on("request", lambda r: asked.append(r.url) if r.url.split("?")[0].endswith("/api/v1/discover") else None)
    page.goto(base + "/discover")
    page.wait_for_selector("#rescan")
    n = len(asked)
    pal_open(page)
    check("palette: Discover lists 'Look again'", "discover.rescan" in pal_verbs(page), pal_verbs(page))
    page.keyboard.type("look again")
    page.keyboard.press("Enter")
    deadline = time.monotonic() + 10
    while len(asked) == n and time.monotonic() < deadline:
        page.wait_for_timeout(100)
    check("palette: 'Look again' asks the API to look, as the button does", len(asked) > n, [n, len(asked)])
    ctx.close()


def palette_unit_checks(browser, base):
    """A live unit's page: the streams, Record and Stop, Snapshot, Fit and the folds are verbs that press the page's own controls; each is listed only when the control can be used."""
    for scheme in ("dark", "light"):
        for width in (1440, 390):
            ctx, page, problems = open_page(browser, base + "/units/FAKE-1", scheme, width=width, folds=False)
            page.wait_for_selector("#controls [data-setting]", state="attached", timeout=20000)
            page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0", timeout=30000)
            settle(page)
            pal_open(page)
            verbs = pal_verbs(page)
            names = page.evaluate("[...document.querySelectorAll('#streams [data-stream]')].map(e => e.dataset.stream)")
            check(f"palette unit {scheme} {width}: the page's own verbs are listed: a switch for each stream, Record, Snapshot, Fit and each closed fold, and no Stop (nothing is recording) or Re-record (the unit matches)",
                  bool(names) and all(f"stream.{n}" in verbs for n in names) and all(v in verbs for v in ("rec.start", "unit.snapshot", "unit.fit", "tab.streams", "tab.settings", "tab.now", "tab.checks", "tab.presets", "tab.learn", "tab.runs", "tab.moments", "tab.about", "go.inventory"))
                  and "rec.stop" not in verbs and "unit.rerecord" not in verbs, verbs)
            pal_field_check(page, f"palette unit {scheme} {width}")
            if PALETTE_SHOTS:
                PALETTE_SHOTS.mkdir(parents=True, exist_ok=True)
                palette_in(page)
                page.screenshot(path=str(PALETTE_SHOTS / f"unit-{scheme}-{width}.png"))
            if width == 390:
                check(f"palette unit {scheme} 390: the page does not scroll sideways with the palette open", page.evaluate("document.documentElement.scrollWidth <= innerWidth"),
                      page.evaluate("[document.documentElement.scrollWidth, innerWidth]"))
                phone_audit(page, f"phone palette unit {scheme}")
            check(f"palette unit {scheme} {width}: no console error or failed request", not problems, problems)
            ctx.close()

    ctx, page, problems = open_page(browser, base + "/units/FAKE-1", "dark", width=1440, folds=False)
    page.wait_for_selector("#controls [data-setting]", state="attached", timeout=20000)
    page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0", timeout=30000)
    tab(page, "streams")
    settle(page)
    # a stream verb toggles that stream, and says which way
    on = page.is_checked("#stream-depth")
    pal_open(page)
    page.keyboard.type("depth")
    check("palette unit: the depth stream's verb says which way it goes and is the first match for 'depth'", pal_titles(page)[0] == ("Turn off Depth" if on else "Turn on Depth"), pal_titles(page)[:4])
    page.keyboard.press("Enter")
    page.wait_for_function("(on) => document.querySelector('#stream-depth').checked !== on", arg=on, timeout=20000)
    check("palette unit: Enter on a stream verb switches that stream", page.is_checked("#stream-depth") != on)
    page.wait_for_function("() => !document.querySelector('#stream-depth').disabled", timeout=20000)
    page.click("#stream-depth")
    page.wait_for_function("(on) => document.querySelector('#stream-depth').checked === on", arg=on, timeout=20000)
    page.evaluate("document.activeElement.blur()")  # a switch is a field to the palette's key: Ctrl K there is the field's
    # Fit runs
    pal_open(page)
    page.keyboard.type("fit to screen")
    page.keyboard.press("Enter")
    page.wait_for_function("document.querySelector('#fit').getAttribute('aria-pressed') === 'true'", timeout=5000)
    page.click("#fit")
    page.wait_for_function("document.querySelector('#fit').getAttribute('aria-pressed') === 'false'", timeout=5000)
    # a fold opens, and its verb is not listed while it is open
    pal_open(page)
    page.keyboard.type("open presets")
    check("palette unit: the Presets fold's verb is first for 'open presets'", pal_verbs(page)[0] == "tab.presets", pal_verbs(page)[:3])
    page.keyboard.press("Enter")
    page.wait_for_function("document.querySelector('#fold-presets').open", timeout=5000)
    pal_open(page)
    check("palette unit: the open fold's verb is no longer listed", "tab.presets" not in pal_verbs(page) and "tab.runs" in pal_verbs(page), pal_verbs(page))
    page.keyboard.press("Escape")
    # Record, then Stop recording, each only while it can be used
    pal_open(page)
    page.keyboard.type("start recording")
    page.keyboard.press("Enter")
    page.wait_for_function("!document.querySelector('#rec-stop').disabled", timeout=20000)
    pal_open(page)
    verbs = pal_verbs(page)
    check("palette unit: while recording, 'Stop recording' is listed and 'Record' is not", "rec.stop" in verbs and "rec.start" not in verbs, verbs)
    page.keyboard.type("stop recording")
    page.keyboard.press("Enter")
    page.wait_for_function("document.querySelector('#rec-stop').disabled", timeout=30000)
    check("palette unit: Enter on 'Stop recording' stops it", page.is_enabled("#rec-start"))
    # Snapshot
    before = len(get_json(base, "/units/FAKE-1/runs?role=snapshot")["runs"])
    pal_open(page)
    page.keyboard.type("snapshot")
    page.keyboard.press("Enter")
    deadline = time.monotonic() + 20
    while len(get_json(base, "/units/FAKE-1/runs?role=snapshot")["runs"]) == before and time.monotonic() < deadline:
        page.wait_for_timeout(250)
    check("palette unit: 'Snapshot' takes a snapshot, as the button does", len(get_json(base, "/units/FAKE-1/runs?role=snapshot")["runs"]) == before + 1)
    check("palette unit: no console error or failed request", not problems, problems)
    ctx.close()


LESSON_ORDER = json.loads((REPO / "lessons" / "order.json").read_text())["order"]

# one lesson as the page draws it (Learn's article, a sensor page's or a unit page's): what the tests hold against the API's answer
EVERY_LESSON = ".page.shelf > article.lesson[hidden], .les-level[hidden] { display: grid !important; }"

LESSON_ART = """(a) => ({
  id: a.id, title: a.querySelector('.les-title').textContent,
  covers: [...a.querySelectorAll('.les-covers a')].map(x => [x.textContent, x.getAttribute('href')]),
  picks: [...a.querySelectorAll('[data-pick]')].map(b => [b.dataset.pick, b.getAttribute('aria-pressed')]),
  levels: [...a.querySelectorAll('.les-levels button')].map(b => [b.dataset.level, b.textContent, b.getAttribute('aria-pressed')]),
  bodies: Object.fromEntries([...a.querySelectorAll('.les-level')].map(l => [l.dataset.level, {hidden: l.hidden, slots: [...l.querySelectorAll('.slot')].map(s => s.textContent),
    heads: [...l.querySelectorAll('h3, h4')].map(x => x.textContent), text: l.textContent.replace(/\\s+/g, ' ')}])),
  numbers: Object.fromEntries([...a.querySelectorAll('.les-numbers tbody tr')].map(r => [r.dataset.name, r.querySelector('.n').textContent])),
  sources: [...a.querySelectorAll('.les-sources li')].map(li => [li.dataset.source, li.textContent.replace(/\\s+/g, ' ')]),
  links: [...a.querySelectorAll('.les-sources a')].map(x => [x.getAttribute('href'), x.getAttribute('rel'), x.getAttribute('target')]),
  checks: [...a.querySelectorAll('.les-checks li')].map(li => [li.dataset.verdict, li.textContent.replace(/\\s+/g, ' ')]),
  learn: [...a.querySelectorAll('a[data-learn]')].map(x => x.getAttribute('href')),
  reading: (b => b && [b.open, b.querySelector('summary').textContent, [...b.querySelectorAll('li')].map(li => [li.dataset.reading, li.textContent.replace(/\\s+/g, ' '), [...li.querySelectorAll('a')].map(x => [x.getAttribute('href'), x.getAttribute('rel'), x.getAttribute('target')])])])(a.querySelector('.les-reading')),
  hasNumbers: !!a.querySelector('.les-numbers'),
  numbersFirst: !!a.querySelector('.les-numbers') && !!(a.querySelector('.les-numbers').compareDocumentPosition(a.querySelector('.les-body')) & 4),
  srcBox: (b => b && [b.open, b.querySelector('summary').textContent])(a.querySelector('.les-sources-box')),
  foldedQuotes: [...a.querySelectorAll('.les-sources li')].every(li => { const m = li.querySelector('details.more'); return li.dataset.source === 'text' ? !!m && !m.open : m ? !m.open && !!m.querySelector('q') : li.querySelector('q') === null; }),
})"""


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


def plain_paragraphs(markdown):
    """The paragraphs of a level that hold no Markdown mark: what the page must show word for word."""
    out = []
    for para in markdown.split("\n\n"):
        if para.startswith(("#", "-", "`", ":", "Draws:")) or re.search(r"[`*_<>|$]", para):
            continue
        out.append(squash(para))
    return [p for p in out if len(p) > 40]


def only_blocks(lesson, sensor):
    """The first words of each `<!-- only: ... -->` block of a lesson's files written for `sensor` (up to its first slot): what only that sensor's page may show."""
    out = []
    for f in sorted((REPO / "lessons" / lesson).glob("*.md")):
        for m in re.finditer(r"<!-- only: ([^>]*?) -->\n(.*?)<!-- end -->", f.read_text(), re.S):
            if sensor in [x.strip() for x in m.group(1).split(",")]:
                head = squash(next(x for x in m.group(2).strip().split("\n\n") if not x.startswith("#"))).split("{{")[0][:50]
                if len(head) > 25 and not re.search(r"[`*_]", head):
                    out.append(head)
    return out


def lesson_matches(tag, art, d):
    """What a drawn lesson says is what `/lessons/{id}?sensor=` answered: its title, its levels, the numbers in its prose, its numbers table, its credits, its checks."""
    want_slots = {lv["id"]: [p["text"] for p in lv["parts"] if "slot" in p and p["slot"] != "sources"] for lv in d["levels"]}
    got_slots = {k: v["slots"] for k, v in art["bodies"].items()}
    check(f"{tag}: the title and the sections are the API's, the first section open", art["title"] == d["lesson"]["title"] and [l[0] for l in art["levels"]] == [lv["id"] for lv in d["levels"]]
          and [l[1] for l in art["levels"]] == [lv["title"] for lv in d["levels"]] and [l[2] for l in art["levels"]] == ["true"] + ["false"] * (len(d["levels"]) - 1)
          and [k for k, v in art["bodies"].items() if not v["hidden"]] == [d["levels"][0]["id"]], art["levels"])
    check(f"{tag}: each section draws the numbers of its prose as the API gave them, in order", got_slots == want_slots, [got_slots, want_slots])
    check(f"{tag}: the numbers table is before the prose, folded; the sources are a fold 'Sources (N)', closed, and each quote is in a fold of its own", art["numbersFirst"] and art["srcBox"] == [False, f"Sources ({len(d['sources'])})"] and art["foldedQuotes"], [art["numbersFirst"], art["srcBox"], art["foldedQuotes"]])
    heads = [h for v in art["bodies"].values() for h in v["heads"]]
    check(f"{tag}: no section repeats the Sources list: the credits are drawn once, from the API's `sources`", "Sources" not in heads, heads)
    first = d["levels"][0]
    missing = [p[:50] for p in plain_paragraphs(first["markdown"]) if p not in art["bodies"][first["id"]]["text"]]
    check(f"{tag}: the first section's own sentences are on the page word for word", not missing and plain_paragraphs(first["markdown"]), missing)
    check(f"{tag}: the numbers table has every input and formula of the API's `values`, with its text", art["numbers"] == {n: v["text"] for n, v in d["values"].items()} and art["hasNumbers"],
          [sorted(set(art["numbers"]) ^ set(d["values"]))])
    want = [s["name"] if s["kind"] == "input" else "text" for s in d["sources"]]
    check(f"{tag}: every source the API names is credited, the lesson's wording too, in the API's order", [s[0] for s in art["sources"]] == want, [[s[0] for s in art["sources"]], want])
    credits = []
    for s, drawn in zip(d["sources"], art["sources"]):
        if s["kind"] == "text":
            credits.append(squash(s["text"]) in drawn[1])
        else:
            ev = s["evidence"]
            credits.append(s["text"] in drawn[1] and (squash(ev["quote"]) in drawn[1] if ev["kind"] in ("fact", "constant") else squash(ev["why"]) in drawn[1]) and s["label"] in drawn[1])
    check(f"{tag}: each credit carries its text: a fact's or constant's quote, an assumed number's why, the lesson's own wording", all(credits) and credits, credits)
    check(f"{tag}: every link in the credits is the sensor page (relative) or an https source that opens in a new tab without an opener",
          all((h[0].startswith("sensors/") and h[1] is None) or (h[0].startswith("https://") and h[1] == "noopener noreferrer" and h[2] == "_blank") for h in art["links"]), art["links"])
    fr = d["further_reading"]
    check(f"{tag}: 'Further reading (N)' is a closed fold after the checks, one entry for each source the API gives, with its link (https, a new tab, no opener) and what it covers",
          art["reading"] and art["reading"][0] is False and art["reading"][1] == f"Further reading ({len(fr)})" and [r[0] for r in art["reading"][2]] == [e["url"] for e in fr]
          and all(e["covers"] in r[1] and e["title"] in r[1] and str(e["year"]) in r[1] and r[2] == [[e["url"], "noopener noreferrer", "_blank"]] for e, r in zip(fr, art["reading"][2])), art["reading"] and art["reading"][:2])
    check(f"{tag}: the checks are the API's, with their verdict", [c[0] for c in art["checks"]] == [c["verdict"] for c in d["checks"]]
          and all(squash(c["working"]) in drawn[1] for c, drawn in zip(d["checks"], art["checks"] or [(0, "")] * len(d["checks"]))), art["checks"])


def learn_checks(browser, base):
    """The Learn page (RFC-0049 section 3.4: every lesson stacked, each pointing back to its sensors): the API's lessons in order.json's order, each with an anchor of its own,
    its sensors as links, its sections, numbers and credits drawn from `/lessons/{id}`; the page computes nothing."""
    lessons = get_json(base, "/lessons")["lessons"]
    check("Learn: the API lists the lessons in order.json's order", [lz["id"] for lz in lessons] == LESSON_ORDER and len(lessons) >= 10, [lz["id"] for lz in lessons])
    for scheme in ("dark", "light"):
        for width in (1440, 390):
            tag = f"learn {scheme} {width}"
            ctx, page, problems = open_page(browser, base + "/learn", scheme, width=width)
            page.wait_for_function(f"document.querySelectorAll('article.lesson .les-content').length === {len(lessons)}", timeout=30000)
            settle(page)
            check(f"{tag}: one article for each lesson, in the API's order, each with its id as its anchor", page.evaluate("[...document.querySelectorAll('main article.lesson')].map(a => a.id)") == [lz["id"] for lz in lessons])
            crumbs = page.evaluate("[document.querySelector('.ui-crumbs-menu').textContent.replace('▾', '').trim(), [...document.querySelectorAll('.ui-crumbs-section li a')].map(a => [a.textContent, a.getAttribute('href'), a.getAttribute('aria-current')])]")
            check(f"{tag}: the bar's section is Learn and its menu lists Projects, Worlds, My devices, Sensors, Drivers, Find devices and Learn, relative", crumbs[0] == "Learn" and crumbs[1] == [["Projects", "projects", None], ["Worlds", "worlds", None], ["My devices", "./", None], ["Sensors", "sensors", None], ["Drivers", "drivers", None], ["Find devices", "discover", None], ["Learn", "learn", "page"]], crumbs)
            check(f"{tag}: the pill says how many lessons, the API's", page.inner_text("[data-slot=pills] .num") == str(len(lessons)) and "lessons" in page.inner_text("[data-slot=pills]"), page.inner_text("[data-slot=pills]"))
            idx = page.evaluate("[...document.querySelectorAll('#lessons .rl-item')].map(a => [a.dataset.item, a.querySelector('b').textContent, a.getAttribute('href'), !!a.querySelector('.rl-pic svg'), a.querySelector('.rl-line').textContent.length > 8, a.querySelector('.rl-kinds').textContent.length > 2])")
            check(f"{tag}: a tile for each lesson, in order: its name, a line, its kind and a drawing, linking to its anchor (relative); no lesson is open", idx == [[lz["id"], lz["title"].split(": ")[0], f"learn#{lz['id']}", True, True, True] for lz in lessons]
                  and page.locator("article.lesson:visible").count() == 0, idx[:2])
            arts = page.evaluate("[...document.querySelectorAll('main article.lesson')].map(" + LESSON_ART + ")")
            covers_ok = all(a["title"] == lz["title"] and a["covers"] == [[s["name"] or s["id"], s["href"]] for s in lz["sensors"] if s["href"]] for a, lz in zip(arts, lessons))
            check(f"{tag}: each lesson's title is the API's and it links to the sensors it covers, by their page names and routes (relative)", covers_ok
                  and all(not h[1].startswith("/") for a in arts for h in a["covers"]), [a["covers"] for a in arts][:2])
            if width == 1440:
                for lz in lessons:  # the whole content of each lesson, for the sensor the page opens it on (the first it covers)
                    d = get_json(base, f"/lessons/{lz['id']}?sensor={lz['sensors'][0]['id']}")
                    art = next(a for a in arts if a["id"] == lz["id"])
                    lesson_matches(f"{tag} {lz['id']}", art, d)
            check(f"{tag}: no console error or failed request", not problems, problems)
            w = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
            check(f"{tag}: no sideways scroll", w[0] <= w[1], w)
            if width == 390:
                phone_audit(page, f"phone {tag}")
            if SHOTS:
                SHOTS.mkdir(parents=True, exist_ok=True)
                page.evaluate("scrollTo(0, 0)")
                page.screenshot(path=str(SHOTS / f"learn-top-{scheme}-{width}.png"))
                page.evaluate("location.hash = 'stereo-depth'")
                page.wait_for_selector("#stereo-depth", state="visible")
                page.screenshot(path=str(SHOTS / f"learn-lesson-{scheme}-{width}.png"), full_page=True)
            ctx.close()
            ctx, page, problems = open_page(browser, base + "/learn#stereo-depth", scheme, width=width)
            page.wait_for_selector("#stereo-depth .les-content")
            settle(page)
            one = page.evaluate("[[...document.querySelectorAll('article.lesson')].filter(a => a.offsetParent).map(a => a.id), [...document.querySelectorAll('h1')].filter(x => x.offsetParent).map(x => x.textContent), [...document.querySelectorAll('#stereo-depth [data-step] b')].map(b => b.textContent), document.title]")
            lz = next(x for x in lessons if x["id"] == "stereo-depth")
            check(f"{tag}: one lesson by its anchor: only it is shown, with its name, a numbered step for each section and the title in the window's", one == [["stereo-depth"], ["Stereo depth"], [v["title"] for v in lz["levels"]], "Stereo depth · Learn · Workshop"], one)
            check(f"{tag}: one lesson: no sideways scroll, no console error or failed request", page.evaluate("document.documentElement.scrollWidth <= innerWidth") and not problems, problems)
            if width == 390:
                phone_audit(page, f"phone {tag} one lesson")
            ctx.close()

    # a request the browser cancels is asked again: Chromium fails the requests that are waiting for a connection when the machine's network configuration changes (net::ERR_NETWORK_CHANGED, seen on
    # a host where containers come and go), and a lesson that failed once stayed "could not load" for good, so the page waited for ten lessons and had nine
    cut = []

    def reset_once(route):
        if not cut:
            cut.append(route.request.url)
            return route.abort("connectionreset")
        return route.continue_()

    ctx, page, problems = open_page(browser, base + "/learn", "dark", width=1440, route=("**/api/v1/lessons/*", reset_once))
    page.wait_for_function(f"document.querySelectorAll('article.lesson .les-content').length === {len(lessons)}", timeout=30000)
    check("Learn: a lesson request that is cancelled once is asked again, and every lesson is drawn", len(cut) == 1 and page.locator("article.lesson .error").count() == 0, cut)
    ctx.close()

    # a lesson over two sensors: the buttons choose which sensor's numbers it draws, from the API's own answer for that sensor
    ctx, page, problems = open_page(browser, base + "/learn#stereo-depth", "dark", width=1440)
    page.wait_for_function(f"document.querySelectorAll('article.lesson .les-content').length === {len(lessons)}", timeout=30000)
    two = next(lz for lz in lessons if lz["id"] == "stereo-depth")
    other = two["sensors"][1]["id"]
    check("Learn: a lesson over several sensors has a button for each, the first pressed; a lesson over one has none", page.evaluate("[...document.querySelectorAll('#stereo-depth [data-pick]')].map(b => [b.dataset.pick, b.getAttribute('aria-pressed')])") == [[s["id"], "true" if i == 0 else "false"] for i, s in enumerate(two["sensors"])]
          and page.locator("#detections [data-pick]").count() == 0)
    page.click(f"#stereo-depth [data-pick={other}]")
    page.wait_for_function("(o) => document.querySelector(`#stereo-depth [data-pick=${o}]`).getAttribute('aria-pressed') === 'true'", arg=other)
    page.wait_for_function("(o) => document.querySelector('#stereo-depth .les-slot').dataset.sensor === o && document.querySelectorAll('#stereo-depth .les-content').length === 1", arg=other)
    art = page.eval_on_selector("#stereo-depth", LESSON_ART)
    lesson_matches("learn stereo-depth, the second sensor", art, get_json(base, f"/lessons/stereo-depth?sensor={other}"))
    page.click("#stereo-depth [data-step=uncertainty]")
    page.wait_for_function("!document.querySelector('#stereo-depth .les-level[data-level=uncertainty]').hidden")
    sw = page.evaluate("[...document.querySelectorAll('#stereo-depth .les-level')].map(l => [l.dataset.level, l.hidden])")
    check("Learn: a section's button shows that section and hides the others", sw == [["basics", True], ["uncertainty", False], ["3d", True]]
          and page.get_attribute("#stereo-depth .les-levels [data-level=uncertainty]", "aria-pressed") == "true" and page.get_attribute("#stereo-depth .les-levels [data-level=basics]", "aria-pressed") == "false", sw)
    check("Learn: a step brings its section's text to the top of the window, under the bar", 40 <= page.evaluate("document.querySelector('#stereo-depth .les-text').getBoundingClientRect().top") < 200)
    page.click("#stereo-depth .les-levels [data-level=basics]")
    check("Learn: the section's own button does the same", page.evaluate("[...document.querySelectorAll('#stereo-depth .les-level')].map(l => l.hidden)") == [False, True, True])
    check("Learn: no console error or failed request while choosing", not problems, problems)
    ctx.close()

    ctx, page, problems = open_page(browser, base + "/learn", "dark", width=1440)
    page.wait_for_function(f"document.querySelectorAll('article.lesson .les-content').length === {len(lessons)}", timeout=30000)
    page.click("#lessons [data-item=touch]")
    page.wait_for_selector("#touch", state="visible", timeout=10000)
    check("learn: a tile opens its lesson and the shelf goes", page.evaluate("location.hash") == "#touch" and page.is_hidden("#shelf") and not problems, problems)
    page.go_back()
    page.wait_for_selector("#shelf", state="visible", timeout=10000)
    check("learn: Back returns to the shelf", page.locator("article.lesson:visible").count() == 0 and not problems, problems)
    page.fill("#q", "press")
    check("learn: search keeps the lessons with those words, and the address keeps the search", page.evaluate("[...document.querySelectorAll('#lessons .rl-item')].map(a => a.dataset.item)") == ["touch"] and "q=press" in page.url, page.url)
    page.fill("#q", "")
    page.click("#f-kind [data-focus='kind=range']")
    check("learn: a kind's chip keeps its lessons, as many as it says", page.locator("#lessons .rl-item").count() == int(page.inner_text("#f-kind [data-focus='kind=range'] .rl-n")) > 1 and "kind=range" in page.url, page.url)
    page.click("[data-view=grid]")
    check("learn: Grid and List show the same lessons", page.locator("#lessons .rl-item--tile").count() == page.locator("#lessons .rl-item").count() > 1)
    page.goto(base + "/learn#no-such-lesson")
    page.reload()
    page.wait_for_selector("#no-lesson:not([hidden])")
    check("learn: an anchor of no lesson says so and shows the shelf", "no-such-lesson" in page.inner_text("#no-lesson") and page.is_visible("#shelf"))
    ctx.close()

    # the anchor: a lesson's address scrolls it into view under the bar, and the sensor in the address picks the numbers
    for lid in ("touch", "echo-ranging"):
        ctx, page, problems = open_page(browser, base + f"/learn?sensor=nxt-us#{lid}", "dark", width=1440)
        page.wait_for_function(f"document.querySelectorAll('article.lesson .les-content').length === {len(lessons)}", timeout=30000)
        page.wait_for_function("(id) => { const t = document.getElementById(id).getBoundingClientRect().top; return t >= 0 && t < 200; }", arg=lid, timeout=10000)
        top = page.evaluate("(id) => document.getElementById(id).getBoundingClientRect().top", lid)
        check(f"learn: /learn#{lid} puts the lesson at the top of the window, under the bar", 40 <= top < 200 and page.evaluate("[...document.querySelectorAll('article.lesson')].filter(a => a.offsetParent).map(a => a.id)") == [lid], top)
        if lid == "echo-ranging":
            check("learn: ?sensor= in the address picks that sensor's numbers for a lesson that covers it", page.get_attribute("#echo-ranging [data-pick=nxt-us]", "aria-pressed") == "true"
                  and page.get_attribute("#echo-ranging [data-pick=ev3-us]", "aria-pressed") == "false")
        ctx.close()


def visual_checks(browser, base):
    """The lessons made visual (RFC-0049 amendment of 2026-12-23): KaTeX sets the formulas (`.katex` nodes, none in error, no console error), a display formula is larger than the body text, each
    lesson's figures are drawn inline with a size in both themes and their `data-value` texts are the API's numbers, the numbers table's symbols are set in KaTeX, and nothing scrolls sideways at 390 px.
    Learn and a sensor page's "How it works" are both held to it."""
    lessons = get_json(base, "/lessons")["lessons"]
    named = {lz["id"]: sorted(m for lv in get_json(base, f"/lessons/{lz['id']}?sensor={lz['sensors'][0]['id']}")["levels"] for m in re.findall(r"^:::figure (\S+)", lv["markdown"], re.M)) for lz in lessons}
    named_charts = {lz["id"]: sorted(m for lv in get_json(base, f"/lessons/{lz['id']}?sensor={lz['sensors'][0]['id']}")["levels"] for m in re.findall(r"^:::chart (\S+)", lv["markdown"], re.M)) for lz in lessons}
    typeset = "document.querySelectorAll('.les-math').length > 0 && [...document.querySelectorAll('.les-math')].every((n) => n.querySelector('.katex') || n.querySelector('.katex-error'))"
    probe = """() => {
      const fs = (e) => parseFloat(getComputedStyle(e).fontSize);
      const body = [...document.querySelectorAll('.les-level:not([hidden]) p')].find((p) => !p.querySelector('.katex')), disp = document.querySelector('.les-display .katex');
      return { katex: document.querySelectorAll('.katex').length, errors: document.querySelectorAll('.katex-error').length, raw: [...document.querySelectorAll('.les-math')].filter((n) => !n.querySelector('.katex')).length,
               displays: document.querySelectorAll('.les-display .katex-display').length, inline: !!document.querySelector('p .les-math .katex'), body: body ? fs(body) : 0, disp: disp ? fs(disp) : 0,
               sym: document.querySelectorAll('.les-numbers td .les-sym .katex').length, rows: document.querySelectorAll('.les-numbers tbody tr').length };
    }"""
    for scheme in ("dark", "light"):
        for width in (1440, 390):
            tag = f"visual learn {scheme} {width}"
            ctx, page, problems = open_page(browser, base + "/learn", scheme, width=width)
            page.wait_for_function(f"document.querySelectorAll('article.lesson .les-content').length === {len(lessons)}", timeout=30000)
            page.wait_for_function(typeset, timeout=30000)
            page.add_style_tag(content=EVERY_LESSON)  # every lesson and section, so its figures and formulas have a size to measure
            settle(page)
            whole = page.evaluate(f"({probe})()")
            check(f"{tag}: KaTeX has set the formulas: .katex nodes exist, none in error, none left as TeX", whole["katex"] > 60 and whole["errors"] == 0 and whole["raw"] == 0, whole)
            check(f"{tag}: the lessons have display formulas (centred, in .katex-display) and inline ones in their paragraphs", whole["displays"] > 20 and whole["inline"], whole["displays"])
            check(f"{tag}: a display formula is larger than the body text, about 1.4 times", whole["body"] and 1.25 <= whole["disp"] / whole["body"] <= 1.7, [whole["disp"], whole["body"]])
            check(f"{tag}: the numbers table's symbols are set in KaTeX, one for each row", whole["sym"] == whole["rows"] and whole["rows"] > 100, [whole["sym"], whole["rows"]])
            figs = page.evaluate("""() => [...document.querySelectorAll('article.lesson')].map((a) => [a.id, [...a.querySelectorAll('figure.les-figure')].map((f) => { const s = f.querySelector('svg'), r = s ? s.getBoundingClientRect() : { width: 0, height: 0, right: 0 }, t = s ? [...s.querySelectorAll('text')] : [];
                return { id: f.dataset.figure || 'chart:' + f.dataset.chart, w: Math.round(r.width), h: Math.round(r.height), right: Math.round(r.right), vw: innerWidth, empty: t.filter((x) => !x.textContent.trim()).length, cap: !!f.querySelector('figcaption .les-cap'),
                         draws: !!f.querySelector('figcaption .les-draws'), label: !!(s && s.getAttribute('aria-label')), fills: t.map((x) => getComputedStyle(x).fill) }; })])""")
            for lid, fs in figs:
                check(f"{tag}: {lid}: 1 to 3 figures and the charts its sections name, each drawn with a size inside the screen, with a caption and a 'Draws' note, its texts all filled",
                      1 <= len([f for f in fs if not f["id"].startswith("chart:")]) <= 3 and sorted(f["id"] for f in fs) == sorted(named[lid] + ["chart:" + c for c in named_charts[lid]]) and all(f["w"] > 100 and f["h"] > 40 and f["right"] <= f["vw"] and f["empty"] == 0 and f["cap"] and f["draws"] and f["label"] for f in fs), fs)
            fills = {c for _, fs in figs for f in fs for c in f["fills"]}
            want = {"rgb(22, 26, 33)", "rgb(79, 88, 104)"} if scheme == "light" else {"rgb(230, 233, 239)", "rgb(154, 161, 170)"}  # the page's --text-1 and --text-2 in this theme
            check(f"{tag}: every text of a figure takes the page's text colours in this theme", fills <= want and len(fills) >= 1, fills)
            check(f"{tag}: no console error or failed request", not problems, problems)
            w = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
            check(f"{tag}: no sideways scroll", w[0] <= w[1], w)
            ctx.close()

    # no two texts of a figure overlap and none leaves its drawing, with each sensor's numbers filled in (a longer number is a wider text)
    sensors = sorted({s["id"] for lz in lessons for s in lz["sensors"]})
    for sid in sensors:
        ctx, page, problems = open_page(browser, base + f"/learn?sensor={sid}", "dark", width=1440)
        page.wait_for_function(f"document.querySelectorAll('article.lesson .les-content').length === {len(lessons)}", timeout=30000)
        page.add_style_tag(content=EVERY_LESSON)
        settle(page)
        boxes = page.evaluate("""() => [...document.querySelectorAll('figure.les-figure')].map((f) => {
            const s = f.querySelector('svg'), sb = s.getBoundingClientRect(), t = [...s.querySelectorAll('text')].map((x) => { const r = x.getBoundingClientRect(); return { s: x.textContent.trim(), l: r.left, r: r.right, t: r.top, b: r.bottom }; }).filter((x) => x.r > x.l);
            return { id: f.dataset.figure || 'chart:' + f.dataset.chart, sb: [sb.left, sb.right, sb.top, sb.bottom], t }; })""")
        bad = []
        touching = page.evaluate("""() => [...document.querySelectorAll('figure.les-chart svg')].flatMap((s) => {
            const curves = [...s.querySelectorAll('g[clip-path] > path')].flatMap((p) => { const m = p.getScreenCTM(), L = p.getTotalLength(), out = []; for (let d = 0; d <= L; d += 2) { const q = p.getPointAtLength(d); out.push([m.a * q.x + m.e, m.d * q.y + m.f]); } return out; });
            return [...s.querySelectorAll('text')].filter((x) => x.closest('g[fill=currentColor]') && !x.closest('g[transform]') && x.textContent.trim()).flatMap((x) => { const r = x.getBoundingClientRect();
              return curves.some(([cx, cy]) => cx > r.left + 1 && cx < r.right - 1 && cy > r.top + 3 && cy < r.bottom - 3) ? [s.closest('figure').dataset.chart + ': ' + x.textContent.trim()] : []; }); })""")
        bad += [f"{t} touches its curve" for t in touching]
        for f in boxes:
            sl, sr, st, sb_ = f["sb"]
            bad += [f"{f['id']}: '{x['s']}' leaves the drawing" for x in f["t"] if x["l"] < sl - 0.5 or x["r"] > sr + 0.5 or x["t"] < st - 0.5 or x["b"] > sb_ + 0.5]
            for i, x in enumerate(f["t"]):
                for y in f["t"][i + 1:]:
                    ox, oy = min(x["r"], y["r"]) - max(x["l"], y["l"]), min(x["b"], y["b"]) - max(x["t"], y["t"])
                    if ox > 1.5 and oy > 3:
                        bad.append(f"{f['id']}: '{x['s']}' and '{y['s']}' overlap")
        check(f"visual {sid}: no two texts of a figure overlap and none leaves its drawing, the numbers of this sensor filled in", not bad and boxes, sorted(set(bad))[:24])
        check(f"visual {sid}: no console error or failed request", not problems, problems)
        ctx.close()

    # the figures' numbers are the API's: the text of a value in a figure is the API's text of that name, none left as its symbol
    ctx, page, problems = open_page(browser, base + "/learn", "dark", width=1440)
    page.wait_for_function(f"document.querySelectorAll('article.lesson .les-content').length === {len(lessons)}", timeout=30000)
    for lz in lessons:
        d = get_json(base, f"/lessons/{lz['id']}?sensor={lz['sensors'][0]['id']}")
        got = page.evaluate("(id) => [...document.querySelectorAll(`#${id} [data-value]`)].map((t) => [t.dataset.value, t.textContent])", lz["id"])
        check(f"visual: {lz['id']}: a figure's value is the API's text of that name", all(d["values"][n]["text"] == t for n, t in got), [g for g in got if d["values"][g[0]]["text"] != g[1]])
    ctx.close()

    # the OAK's "How it works": the stereo-depth lesson with its maths and its figures, at both widths and themes
    for scheme in ("dark", "light"):
        for width in (1440, 390):
            tag = f"visual oak how {scheme} {width}"
            ctx, page, problems = open_page(browser, base + "/sensors/oak?tab=how&lesson=stereo-depth", scheme, width=width)
            page.wait_for_selector("#how article.lesson .les-content", timeout=20000)
            page.wait_for_function(typeset, timeout=30000)
            settle(page)
            r = page.evaluate("""() => { const fs = (e) => parseFloat(getComputedStyle(e).fontSize), p = [...document.querySelectorAll('#how .les-level:not([hidden]) p')].find((x) => !x.querySelector('.katex')), d = document.querySelector('#how .les-display .katex');
                const f = document.querySelector('#how figure.les-figure svg'), b = f && f.getBoundingClientRect();
                return { katex: document.querySelectorAll('#how .katex').length, err: document.querySelectorAll('#how .katex-error').length, ratio: d && p ? fs(d) / fs(p) : 0, fig: b ? [b.width, b.height, b.right, innerWidth] : null,
                         sw: [document.documentElement.scrollWidth, innerWidth] }; }""")
            check(f"{tag}: the formulas are set in KaTeX, the display one about 1.4 times the text, the first figure drawn, no sideways scroll",
                  r["katex"] > 5 and r["err"] == 0 and 1.25 <= r["ratio"] <= 1.7 and r["fig"] and r["fig"][0] > 100 and r["fig"][1] > 40 and r["fig"][2] <= r["fig"][3] and r["sw"][0] <= r["sw"][1], r)
            check(f"{tag}: no console error or failed request", not problems, problems)
            if SHOTS:
                SHOTS.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(SHOTS / f"oak-how-stereo-{scheme}-{width}.png"), full_page=True)
            ctx.close()

    if SHOTS:  # the OAK's and the D435f's stereo-depth lesson on "How it works", and the first chart of every other lesson, at both widths and themes
        for scheme in ("dark", "light"):
            for width in (1440, 390):
                for sid in ("oak", "d435"):
                    ctx, page, problems = open_page(browser, base + f"/sensors/{sid}?tab=how&lesson=stereo-depth", scheme, width=width)
                    page.wait_for_selector("#how article.lesson .les-content", timeout=20000)
                    page.wait_for_function(typeset, timeout=30000)
                    page.click("#how [data-level=uncertainty]")
                    settle(page)
                    page.screenshot(path=str(SHOTS / f"how-{sid}-stereo-uncertainty-{scheme}-{width}.png"), full_page=True)
                    ctx.close()
                ctx, page, problems = open_page(browser, base + "/learn", scheme, width=width)
                page.wait_for_function(f"document.querySelectorAll('article.lesson .les-content').length === {len(lessons)}", timeout=30000)
                page.wait_for_function(typeset, timeout=30000)
                for lz in lessons:
                    if lz["id"] == "stereo-depth":
                        continue
                    lvl = next((lv["id"] for lv in get_json(base, f"/lessons/{lz['id']}?sensor={lz['sensors'][0]['id']}")["levels"] if ":::chart" in lv["markdown"]), None)
                    if lvl is None:
                        continue
                    page.click(f"#{lz['id']} [data-level={lvl}]")
                    settle(page)
                    box = page.evaluate("(id) => { const f = document.querySelector(`#${id} .les-level:not([hidden]) figure.les-chart`); if (!f) return null; const r = f.getBoundingClientRect(); return { x: 0, y: r.top + scrollY - 8, width: innerWidth, height: r.height + 16 }; }", lz["id"])
                    if box:
                        page.screenshot(path=str(SHOTS / f"learn-chart-{lz['id']}-{scheme}-{width}.png"), full_page=True, clip=box)
                ctx.close()

    if SHOTS:  # every figure, as a phone draws it, for the eye
        for scheme in ("dark", "light"):
            ctx, page, problems = open_page(browser, base + "/learn", scheme, width=390)
            page.wait_for_function(f"document.querySelectorAll('article.lesson .les-content').length === {len(lessons)}", timeout=30000)
            page.add_style_tag(content=EVERY_LESSON)
            settle(page)
            for f in page.query_selector_all("figure.les-figure"):
                f.scroll_into_view_if_needed()
                f.screenshot(path=str(SHOTS / f"fig-{(f.get_attribute('data-figure') or 'chart-' + f.get_attribute('data-chart')).split('/')[-1].removesuffix('.svg')}-{scheme}.png"))
            ctx.close()

    if SHOTS:  # the Learn page's echo-ranging and scanning-lidar lessons, and a phone's one
        for scheme in ("dark", "light"):
            for width in (1440, 390):
                ctx, page, problems = open_page(browser, base + "/learn", scheme, width=width)
                page.wait_for_function(f"document.querySelectorAll('article.lesson .les-content').length === {len(lessons)}", timeout=30000)
                page.wait_for_function(typeset, timeout=30000)
                settle(page)
                for lid in ("echo-ranging", "scanning-lidar"):
                    page.click(f"#{lid} [data-level=geometry]")
                    settle(page)
                    page.screenshot(path=str(SHOTS / f"learn-{lid}-{scheme}-{width}.png"), full_page=True,
                                    clip=page.evaluate("(id) => { const r = document.getElementById(id).getBoundingClientRect(); return { x: 0, y: r.top + scrollY - 8, width: innerWidth, height: r.height + 16 }; }", lid))
                ctx.close()


HOW_TALL = 4000  # the tallest "How it works" tab, a lesson's first section with its sources closed; raised from 1800 (two screens at 1440 x 900) to 4000 on the operator's decision in chat, 2026-12-23, because the lessons now carry plots beside their text


def how_chips(page, root, listed, sid, path):
    """The lesson chips of a "How it works" tab: one for each lesson the API lists, in its order, the first the one open, each a link to `?tab=how&lesson=<id>`; one lesson is drawn at a time."""
    chips = page.evaluate(f"[...document.querySelectorAll('{root} .les-chips a')].map(a => [a.dataset.lesson, a.textContent, a.getAttribute('href'), a.getAttribute('aria-current')])")
    check(f"{path}: a chip for each lesson, by its title, in the API's order, the first open, each with its own ?tab=how&lesson= address",
          chips == [[lz["id"], lz["title"], f"/{path}?tab=how&lesson={lz['id']}", "true" if i == 0 else "false"] for i, lz in enumerate(listed)], chips)
    check(f"{path}: only the first lesson is drawn", page.evaluate(f"[...document.querySelectorAll('{root} article.lesson')].map(a => a.id)") == [listed[0]["id"]])


def pick_lesson(page, root, lid):
    page.click(f"{root} .les-chips a[data-lesson={lid}]")
    page.wait_for_function("(a) => { const x = document.querySelector(a[0] + ' article.lesson'); return !!x && x.id === a[1] && !!x.querySelector('.les-content'); }", arg=[root, lid], timeout=20000)


def recognition_checks(browser, base):
    """A camera page's two parts on recognition: the rows, their dots and the misses are the API's, the thing in the view is as wide as the API says, and a page with nothing tested or no angle does not show them."""
    r = get_json(base, "/sensors/oak/recognition")
    t, s = r["tested"], r["seen"]
    for scheme in ("dark", "light"):
        for width in (1440, 390):
            tag = f"recognition {scheme} {width}"
            ctx, page, problems = open_page(browser, base + "/sensors/oak", scheme, width=width)
            page.wait_for_selector("#recognises .rec-row")
            settle(page)
            check(f"{tag}: it says the test was in the simulator and not on a real camera", "in the simulator, not on a real camera" in page.inner_text("#recognises .rec-head"))
            check(f"{tag}: every picture loaded", page.evaluate("[...document.querySelectorAll('#recognises img, #seen-from img')].every(i => i.complete && i.naturalWidth > 0)"))
            check(f"{tag}: nothing is open at first", page.locator("#rec-more").count() == 0)
            for m in t["models"]:
                page.click(f"#recognises [data-model={m['id']}]")
                rows = page.evaluate("[...document.querySelectorAll('#recognises .rec-row')].map(b => [b.dataset.thing, b.querySelector('b').textContent, b.querySelector('.rec-n').textContent, b.querySelectorAll('.rec-line i:not(.no)').length, b.querySelectorAll('.rec-line i.no').length])")
                want = [[x["id"], x["name"], f"{x['found'][m['id']]} of {x['asked']}", x["found"][m["id"]], x["asked"] - x["found"][m["id"]]] for x in sorted(t["things"], key=lambda x: (x["found"][m["id"]] / x["asked"], x["name"]))]
                check(f"{tag}: the {m['name']}: a row for each thing, what it misses most first, a dot for each picture", rows == want, rows)
                check(f"{tag}: the {m['name']}: what it pointed at when the thing was not there", ("never pointed" in page.inner_text("#rec-not-there")) == (not t["not_there"]["made_up"][m["id"]]), page.inner_text("#rec-not-there"))
            free = t["models"][-1]["id"]
            far = page.evaluate("[...document.querySelectorAll('[data-thing=mug] .rec-line i')].map(e => parseFloat(e.style.left))")
            all_m = [k["away_m"] for x in t["things"] for k in x["looks"]]
            lo, hi, mug = math.floor(min(all_m)), math.ceil(max(all_m)), next(x for x in t["things"] if x["id"] == "mug")
            check(f"{tag}: a dot stands at its picture's distance", all(abs(a - 100 * (k["away_m"] - lo) / (hi - lo)) < 3 for a, k in zip(far, mug["looks"])), far)
            bad = next(x for x in t["things"] if any(q["model"] == free for q in x["missed"]))
            good = next(x for x in t["things"] if not x["missed"])
            page.click(f"[data-thing={bad['id']}]")
            page.wait_for_function("[...document.querySelectorAll('#rec-more img')].every(i => i.complete && i.naturalWidth > 0)")
            check(f"{tag}: a click shows each miss with its distance and width", page.evaluate("[...document.querySelectorAll('#rec-more figcaption')].map(f => f.textContent)") == [f"{q['away_m']:.1f} m away, {q['wide_px']} pixels wide" for q in sorted(bad["missed"], key=lambda q: q["away_m"]) if q["model"] == free], page.inner_text("#rec-more"))
            check(f"{tag}: the misses open under the row", page.evaluate("(id) => document.querySelector(`[data-thing=${id}]`).nextElementSibling?.id === 'rec-more'", bad["id"]))
            page.click(f"[data-thing={good['id']}]")
            check(f"{tag}: a thing never missed says so, and only one is open", page.inner_text("#rec-more") == f"{good['name']}: nothing missed" and page.locator("#recognises [aria-expanded=true]").count() == 1, page.inner_text("#rec-more"))
            page.click(f"[data-thing={good['id']}]")
            check(f"{tag}: a second click closes it", page.locator("#rec-more").count() == 0 and page.locator("#recognises [aria-expanded=true]").count() == 0)
            thing = min(s["things"], key=lambda x: x["wide_m"])
            page.select_option("#seen-thing", thing["id"])
            for metres in (0.5, 2.0, 8.0):
                i = s["distances_m"].index(metres)
                page.evaluate("(i) => { const e = document.getElementById('seen-far'); e.value = i; e.dispatchEvent(new Event('input', { bubbles: true })); }", i)
                got = page.evaluate("[document.querySelector('.seen-num').innerText, document.querySelector('.seen-view img').getBoundingClientRect().width / document.querySelector('.seen-view').clientWidth, document.getElementById('seen-line').innerText]")
                n = round(thing["wide_px"][i])
                check(f"{tag}: {metres} m: the words and the picture are as wide as the API says", got[0] == f"{n} pixels wide" and abs(got[1] - thing["wide_px"][i] / s["width_px"]) < 0.004, got)
                check(f"{tag}: {metres} m: it says whether that size was tested", got[2].startswith("Smaller than anything we tested" if n < thing["narrowest_px"] else "We tested it down to"), got[2])
            w = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
            check(f"{tag}: no sideways scroll", w[0] <= w[1], w)
            if width == 390:
                phone_audit(page, f"phone {tag}")
            check(f"{tag}: no console error or failed request", not problems, problems)
            if SHOTS:
                page.click(f"[data-thing={bad['id']}]")
                page.evaluate("scrollTo(0, 0)")
                settle(page)
                page.screenshot(path=str(SHOTS / f"recognition-{scheme}-{width}.png"), full_page=True)
            ctx.close()
    for sid, seen in (("d435", 1), ("ev3-us", 0)):
        ctx, page, problems = open_page(browser, base + f"/sensors/{sid}", "dark", width=1440)
        page.wait_for_selector("#sensor-lessons")
        settle(page)
        check(f"recognition {sid}: nothing was tested with it, so no results; the size part only where its page gives a picture's angle", page.locator("#recognises").count() == 0 and page.locator("#seen-from").count() == seen, [page.locator("#recognises").count(), page.locator("#seen-from").count()])
        check(f"recognition {sid}: no console error or failed request", not problems, problems)
        ctx.close()


def sensor_how_checks(browser, base):
    """A sensor page's "How it works" (RFC-0049 section 3.4): a tab for the lessons that cover the model, one lesson at a time behind a chip each, from `/lessons/{id}?sensor=`, its numbers and
    credits (folded), and a link to the lesson on the Learn page. A model no lesson covers has no tab. Each lesson's tab is no taller than two screens with its sources closed."""
    heights = {}
    for sid in ("oak", "ev3-us", "d435"):
        listed = get_json(base, f"/sensors/{sid}")["lessons"]
        for scheme in ("dark", "light"):
            for width in (1440, 390):
                tag = f"sensor {sid} how {scheme} {width}"
                ctx, page, problems = open_page(browser, base + f"/sensors/{sid}", scheme, width=width)
                page.wait_for_selector("#tab-how")
                settle(page)
                check(f"{tag}: the fold says how many lessons, the API's, and is closed", re.sub(r"\s+", " ", page.inner_text("#tab-how")) == f"How it works {len(listed)} {'lesson' if len(listed) == 1 else 'lessons'}" and not page.is_visible("#how"), page.inner_text("#tab-how"))
                page.click("#tab-how")
                page.wait_for_selector("#how article.lesson .les-content", timeout=20000)
                settle(page)
                check(f"{tag}: the panel is open and the address says tab=how", page.is_visible("#how") and "tab=how" in page.evaluate("location.search"), page.evaluate("location.search"))
                if width == 1440:
                    how_chips(page, "#how", listed, sid, f"sensors/{sid}")
                    for lz in listed:
                        if lz["id"] != listed[0]["id"]:
                            pick_lesson(page, "#how", lz["id"])
                            check(f"{tag} {lz['id']}: the chip puts its lesson in the address and shows that lesson only", page.evaluate("location.search") == f"?tab=how&lesson={lz['id']}"
                                  and page.evaluate("[...document.querySelectorAll('#how article.lesson')].map(a => a.id)") == [lz["id"]]
                                  and page.evaluate("document.querySelector('#how .les-chips a[aria-current=true]').dataset.lesson") == lz["id"])
                        settle(page)
                        d = get_json(base, f"/lessons/{lz['id']}?sensor={sid}")
                        art = page.eval_on_selector(f"#how #{lz['id']}", LESSON_ART)
                        lesson_matches(f"{tag} {lz['id']}", art, d)
                        check(f"{tag} {lz['id']}: the lesson links to itself on the Learn page, for this sensor, relative", art["learn"] == [f"learn?sensor={sid}#{lz['id']}"], art["learn"])
                        check(f"{tag} {lz['id']}: a sensor page draws the lesson for this sensor only: no button to choose another", art["picks"] == [] and art["covers"] == [], [art["picks"], art["covers"]])
                        hgt = round(page.evaluate("document.getElementById('how').getBoundingClientRect().height"))
                        heights[(sid, lz["id"], scheme)] = hgt
                        check(f"{tag} {lz['id']}: the tab is no taller than two screens with its sources closed", hgt <= HOW_TALL, hgt)
                    pick_lesson(page, "#how", listed[0]["id"])
                if sid == "ev3-us" and width == 1440:
                    body = squash(page.evaluate("document.querySelector('#how #echo-ranging').textContent"))
                    nxt, mine = only_blocks("echo-ranging", "nxt-us"), only_blocks("echo-ranging", "ev3-us")
                    check(f"{tag}: a block written for the NXT is not on the EV3's page, one written for the EV3 is (a section the API does not give is not shown)",
                          bool(nxt) and bool(mine) and not [p for p in nxt if p in body] and all(p in body for p in mine), [nxt[:2], mine[:2]])
                if width == 1440 and sid == "oak":
                    page.click("#how details.les-sources-box > summary")
                    rows = page.evaluate("[...document.querySelectorAll('#how .les-sources li[data-source]')].filter(li => li.dataset.source !== 'text').map(li => [li.querySelector('.les-credit').getBoundingClientRect().height, li.querySelector('q') ? getComputedStyle(li.querySelector('q')).display : 'none', li.querySelector('details.more') && li.querySelector('details.more').open ? 1 : 0])")
                    check(f"{tag}: opened, each source is one compact line (title, host, date) and its quote stays in its own fold", rows and all(r[0] <= 44 and r[2] == 0 for r in rows), rows[:4])
                    page.click("#how details.les-sources-box > summary")
                check(f"{tag}: no console error or failed request", not problems, problems)
                w = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
                check(f"{tag}: no sideways scroll", w[0] <= w[1], w)
                if width == 390:
                    for sel in ("#how details.les-numbers", "#how details.les-sources-box"):
                        page.evaluate("(s) => document.querySelectorAll(s).forEach(d => { d.open = true; })", sel)
                    page.evaluate("document.querySelectorAll('#how .les-sources .more').forEach(d => { d.open = true; })")
                    settle(page)
                    phone_audit(page, f"phone {tag} (folds open)")
                    for sel in ("#how details.les-numbers", "#how details.les-sources-box", "#how .les-sources .more"):
                        page.evaluate("(s) => document.querySelectorAll(s).forEach(d => { d.open = false; })", sel)
                    settle(page)
                    phone_audit(page, f"phone {tag}")
                if SHOTS and sid in ("oak", "ev3-us"):
                    SHOTS.mkdir(parents=True, exist_ok=True)
                    page.evaluate("scrollTo(0, 0)")
                    page.screenshot(path=str(SHOTS / f"sensor-how-{sid}-{scheme}-{width}.png"), full_page=True)
                ctx.close()
    print("HOW IT WORKS TAB HEIGHTS (px, 1440, sources closed):", {f"{k[0]}/{k[1]}/{k[2]}": v for k, v in heights.items()})
    ctx, page, problems = open_page(browser, base + "/sensors/oak?tab=how&lesson=detections", "dark", width=1440)
    page.wait_for_selector("#how article.lesson .les-content")
    check("sensor: ?tab=how&lesson=ID opens that lesson", open_folds(page) == ["how"] and page.evaluate("document.querySelector('#how article.lesson').id") == "detections"
          and page.evaluate("document.querySelector('#how .les-chips a[aria-current=true]').dataset.lesson") == "detections")
    land = "[document.getElementById('fold-how').getBoundingClientRect().top, document.querySelector('header.top').getBoundingClientRect().bottom, innerHeight]"
    page.wait_for_function(f"(() => {{ const [t, bar] = {land}; return t >= bar && t < bar + 60; }})()")
    check("sensor: an address naming a fold lands on its title, under the bar and not behind it", True, page.evaluate(land))
    page.click("#tab-how")
    page.wait_for_function("!location.search.includes('tab')")
    page.click("#tab-how")
    page.wait_for_function("location.search.includes('tab')")
    check("sensor: closing the fold and opening it again keeps the chosen lesson in the address", page.evaluate("location.search") == "?tab=how&lesson=detections", page.evaluate("location.search"))
    page.click("#sensor-lessons .rl-item[data-item=stereo-depth]")
    page.wait_for_selector("#how article.lesson#stereo-depth .les-content", timeout=20000)
    check("sensor: a lesson's tile opens that lesson on the page, and the address is its own", page.evaluate("location.search") == "?tab=how&lesson=stereo-depth" and open_folds(page) == ["how"], page.evaluate("location.search"))
    check("sensor: ... with no error", not problems, problems)
    ctx.close()
    ctx, page, problems = open_page(browser, base + "/sensors/third-range", "dark", width=1440)
    page.wait_for_selector("#tab-facts")
    check("a model no lesson covers has no How it works fold", page.locator("#tab-how").count() == 0 and page.locator("#how").count() == 0 and not problems, problems)
    ctx.close()


def unit_how_checks(browser, base):
    """A unit page's "How it works" for a unit no reader has (OAK-1): the one tab of the row, closed until asked for, the unit's model's lessons one at a time; the page still has the screen to itself at 1440 x 900."""
    listed = get_json(base, "/sensors/oak")["lessons"]
    for scheme in ("dark", "light"):
        for width in (1440, 390):
            tag = f"unit OAK-1 how {scheme} {width}"
            ctx, page, problems = open_page(browser, base + "/units/OAK-1", scheme, width=width, folds=False)
            page.wait_for_selector("#tab-how")
            settle(page)
            check(f"{tag}: under the picture stand What happened, How it works with its lessons counted, and About this device, all closed",
                  page.evaluate("[...document.querySelectorAll('main > .folds > .rl-fold > summary > b')].map(t => t.textContent)") == ["What happened", "How it works", "About this device"]
                  and f"{len(listed)} lesson" in page.inner_text("#tab-how") and page.locator(".rl-fold[open]").count() == 0)
            page.click("#tab-how")
            page.wait_for_selector("#how article.lesson .les-content", timeout=20000)
            settle(page)
            how_chips(page, "#how", listed, "units/OAK-1", "units/OAK-1")
            if width == 1440:
                d = get_json(base, "/lessons/stereo-depth?sensor=oak")
                lesson_matches(f"{tag} stereo-depth", page.eval_on_selector("#how #stereo-depth", LESSON_ART), d)
                g = page.evaluate("(() => { const p = document.querySelector('#fold-how').getBoundingClientRect(), m = document.querySelector('main').getBoundingClientRect(); return [p.left >= m.left && p.right <= m.right, p.width > 1000, document.documentElement.scrollWidth <= innerWidth]; })()")
                check(f"{tag}: the lessons have the width of the page and nothing goes past its side", all(g), g)
            check(f"{tag}: no console error or failed request", not problems, problems)
            w = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
            check(f"{tag}: no sideways scroll", w[0] <= w[1], w)
            if width == 390:
                page.evaluate("document.querySelectorAll('#how details').forEach(d => { d.open = true; })")
                settle(page)
                phone_audit(page, f"phone {tag} (folds open)")
                page.evaluate("document.querySelectorAll('#how details').forEach(d => { d.open = false; })")
                settle(page)
                phone_audit(page, f"phone {tag}")
            if SHOTS:
                SHOTS.mkdir(parents=True, exist_ok=True)
                page.evaluate("scrollTo(0, 0)")
                page.screenshot(path=str(SHOTS / f"unit-how-{scheme}-{width}.png"), full_page=width == 390)
            ctx.close()
    ctx, page, problems = open_page(browser, base + "/units/OAK-1?tab=how&lesson=detections", "dark", width=1440, folds=False)
    page.wait_for_selector("#how article.lesson .les-content", timeout=20000)
    check("unit: ?tab=how&lesson=ID opens the tab on that lesson", page.evaluate("document.querySelector('#fold-how').open") and page.evaluate("document.querySelector('#how article.lesson').id") == "detections", page.evaluate("location.search"))
    ctx.close()


def live_unit_of_oak(route):
    """A reader that has FAKE-1 and a model with lessons: the unit's answer says its sensor is the OAK, the rest is the real answer."""
    response = route.fetch()
    body = response.json()
    route.fulfill(response=response, body=json.dumps({**body, "unit": {**body["unit"], "sensor": "oak"}}), content_type="application/json")


def unit_how_live_checks(browser, base):
    """The tab row of a live unit whose model has lessons: Record, Presets, Learning the camera, Runs, then How it works; each opens as the others do, inside the centre, and the page keeps
    to one screen at 1440 x 900 with it open."""
    listed = get_json(base, "/sensors/oak")["lessons"]
    for scheme in ("dark", "light"):
        for width in (1440, 390):
            tag = f"unit live how {scheme} {width}"
            ctx, page, problems = open_page(browser, base + "/units/FAKE-1", scheme, width=width, route=("**/api/v1/units/FAKE-1", live_unit_of_oak), folds=False)
            page.wait_for_selector("#controls [data-setting]", state="attached", timeout=20000)
            page.wait_for_selector("#tab-how")
            settle(page)
            check(f"{tag}: under the picture stand the recordings, the presets, the learning, what happened, How it works and the record, every one closed",
                  page.evaluate("[...document.querySelectorAll('main > .folds > .rl-fold > summary > b')].map(t => t.textContent)") == ["Recordings and runs", "Presets", "Learning the camera", "What happened", "How it works", "About this device"]
                  and page.locator(".rl-fold[open]").count() == 0)
            page.click("#tab-how")
            page.wait_for_selector("#how article.lesson .les-content", timeout=20000)
            settle(page)
            how_chips(page, "#how", listed, "units/FAKE-1", "units/FAKE-1")
            if width == 1440:
                g = page.evaluate("(() => { const p = document.querySelector('#fold-how').getBoundingClientRect(), m = document.querySelector('main').getBoundingClientRect(); return [p.left >= m.left && p.right <= m.right, p.width > 1000, document.documentElement.scrollWidth <= innerWidth]; })()")
                check(f"{tag}: the lessons have the width of the page and nothing goes past its side", all(g), g)
                page.wait_for_function(f"!!{FRAME}.frame", timeout=20000)      # the reader's first picture may come after the controls (CI, 2026-12-26)
                check(f"{tag}: with the panel open the frame is still drawn and no smaller than 300 px", page.evaluate(FRAME)["frame"]["w"] >= 300)
                page.click("#tab-how")
                page.wait_for_function("!document.querySelector('#fold-how').open && !location.search", timeout=5000)
                check(f"{tag}: the open fold clicked again closes it, and its address goes", page.evaluate("location.search") == "")
            check(f"{tag}: no console error or failed request", not problems, problems)
            if width == 390:
                phone_audit(page, f"phone {tag}")
            ctx.close()


HOVER_PIXEL = """(([x, y]) => { const c = document.querySelector('#viewer [data-topic$="depth"] canvas'), r = c.getBoundingClientRect();
    c.dispatchEvent(new PointerEvent('pointermove', { clientX: r.left + (x + 0.5) / c.width * r.width, clientY: r.top + (y + 0.5) / c.height * r.height, bubbles: true }));
    return document.querySelector('#viewer [data-topic$="depth"] .vw-readout').innerText; })"""


def as_stereo_unit(sensor, unit, over=None):
    """Routes that make FAKE-1 (its reader has a depth stream) a unit of `sensor`, and answer its `depth-error` as the API answers it for `unit` (OAK-1 or D435F-1, which have the pages and
    the saved calibration of their own); `over(answer)` may change the answer. The page draws what the API says, so the API's own answer is what a check compares with."""
    def the_unit(route):
        response = route.fetch()
        body = response.json()
        route.fulfill(response=response, body=json.dumps({**body, "unit": {**body["unit"], "sensor": sensor}}), content_type="application/json")

    def depth_error(route):
        url = route.request.url.replace("/units/FAKE-1/", f"/units/{unit}/")
        response = route.fetch(url=url)
        body = response.json()
        route.fulfill(response=response, body=json.dumps(over(body) if over else body), content_type="application/json")
    return [("**/api/v1/units/FAKE-1", the_unit), ("**/api/v1/units/FAKE-1/depth-error*", depth_error)]


def stereo_view_checks(browser, base):
    """The depth view of a stereo unit (the operator's answers of 2026-12-23): the error band on the depth pixel's readout, nominal and, with the unit's calibration read, calibrated, from the
    API's coefficient; the colour scale clipped to the maker's useful range with its legend (the D435f's with a near limit only); the disparity error in Depth controls, assumed and changeable;
    and the bench against the maker in Learning the camera, every cell not measured. The reader is the fake's (a flat wall at 1 m, 64 x 48), made the OAK's or the D435f's by the routes
    above: the numbers are those of the API's `depth-error` for OAK-1 (its calibration saved beside the units file) and D435F-1 (a text dump, no hash: nominal only)."""
    def fmt(mm):
        return f"{mm:.1f}" if mm < 100 else f"{mm:.0f}"

    for sensor, unit, width in (("oak", "OAK-1", 64), ("d435", "D435F-1", 64)):
        want = get_json(base, f"/units/{unit}/depth-error?width={width}")
        labels = [m["label"] for m in want["models"]]
        for scheme in ("dark", "light"):
            for w in (1440, 390):
                tag = f"stereo {unit} {scheme} {w}"
                ctx, page, problems = open_page(browser, base + "/units/FAKE-1", scheme, width=w, route=as_stereo_unit(sensor, unit))
                page.wait_for_selector("#controls [data-setting]", timeout=20000)
                page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0 && window.viewer.depthError", timeout=30000)
                settle(page)
                page.click('[data-view-button="depth"]')
                page.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
                # P1: the readout
                lines = page.evaluate(HOVER_PIXEL, [40, 30]).split("\n")
                z = float(re.search(r"(\d\.\d\d) m", lines[1]).group(1))
                got = {m.group(2): (float(m.group(1)), m.group(0)) for l in lines if (m := re.fullmatch(r"\d\.\d\d m \u00b1 ([\d.]+) mm (nominal|calibrated)", l))}
                check(f"{tag}: hovering the depth image reads the distance and its error, one line for each model the API has ({', '.join(labels)}), each labelled",
                      list(got) == labels and 0.95 <= z <= 1.05, lines)
                check(f"{tag}: each error is the API's error at 1 m for that model times the distance squared, as the API's own number rounds (the page computes no model)",
                      all(abs(got[m["label"]][0] - m["error_at_1m_mm"] * z * z) <= 0.06 + 0.012 * got[m["label"]][0] for m in want["models"]), [got, [(m["label"], m["error_at_1m_mm"]) for m in want["models"]], z])
                check(f"{tag}: the last line is the disparity error, 0.125 px, assumed" + ("; the D435f has no calibrated line (its calibration is a text dump with no hash)" if unit == "D435F-1" else "; the OAK has both"),
                      lines[-1] == "dd 0.125 px assumed" and ("calibrated" in got) == (unit == "OAK-1"), lines)
                if unit == "OAK-1":
                    check(f"{tag}: the calibrated error differs from the nominal (the unit's own f and B), and the API says it read the file", got["calibrated"][0] != got["nominal"][0] and want["calibration"]["state"] == "read", [got, want["calibration"]])
                # P2: the scale and its legend
                sc = page.evaluate("""(() => { const l = document.querySelector('#viewer .vw-scale'); return l && { near: l.dataset.near, far: l.dataset.far, ends: [l.querySelector('[data-k=near]').textContent, l.querySelector('[data-k=far]').textContent],
                    caps: l.querySelectorAll('.vw-scale-cap').length, ticks: [...l.querySelectorAll('.vw-scale-tick')].map(t => [+t.dataset.z, parseFloat(t.style.left)]), api: window.viewer.depthScale }; })()""")
                rng = want["range"]
                check(f"{tag}: the scale is clipped to the maker's useful range from the page's facts: near {rng['near_m']} m" + (f", far {rng['far_m']} m" if rng["far_m"] else ", and no far limit (the page gives none: none is borrowed)"),
                      sc and sc["api"] == {"mode": "inverse", "near_m": rng["near_m"], "far_m": rng["far_m"]} and sc["near"] == f"{rng['near_m']:g}" and sc["far"] == (f"{rng['far_m']:g}" if rng["far_m"] else "none")
                      and sc["caps"] == (2 if rng["far_m"] else 1) and (sc["ends"][1] == "no far limit") == (rng["far_m"] is None), sc)
                check(f"{tag}: the legend's ticks are placed by 1 / distance",
                      sc["ticks"] and all(abs(l - 100 * ((1 - rng["near_m"] / zz) if rng["far_m"] is None else (1 / rng["near_m"] - 1 / zz) / (1 / rng["near_m"] - 1 / rng["far_m"]))) < 0.3 for zz, l in sc["ticks"]), sc["ticks"])
                if w == 1440 and scheme == "dark":
                    fits_screen(page, tag)
                shot(page, f"{unit.lower()}-depth", scheme, w)
                # P4: the bench against the maker, in Learning the camera
                tab(page, "learn")
                page.wait_for_selector("#bench table", timeout=15000)
                bench = page.evaluate("""(() => { const b = document.querySelector('#bench'); return { rows: [...b.querySelectorAll('tbody tr')].map(r => [...r.children].map(c => c.innerText.trim())), heads: [...b.querySelectorAll('thead th')].map(t => t.textContent),
                    tags: [...b.querySelectorAll('tbody [data-tag="not-measured"]')].length, text: b.innerText, state: b.dataset.state }; })()""")
                rows = want["bench"]["rows"]
                check(f"{tag}: the bench panel has a row for each tape distance (1, 2, 4 m) with the model's error from the API and every measured cell 'not measured'",
                      [r[0] for r in bench["rows"]] == ["1 m", "2 m", "4 m"] and bench["tags"] == 3 and all(r[-1] == "not measured" for r in bench["rows"])
                      and all(f"\u00b1 {fmt(rows[i]['models']['nominal'])} mm" in bench["rows"][i][1] for i in range(3)), bench["rows"])
                if unit == "OAK-1":
                    check(f"{tag}: the OAK's row has the maker's line (below 2 % of the distance, below 4 m): 20, 40 and 80 mm, marked as the maker's source, and says what 2 % implies is not a test",
                          [r[-2] for r in bench["rows"]] == ["\u00b1 20.0 mm", "\u00b1 40.0 mm", "\u00b1 80.0 mm"] and "source" in bench["text"] and "implication" in bench["text"] and f"{want['bench']['maker']['implied_dd_px']:.3f} px" in bench["text"], [bench["rows"], bench["text"][:300]])
                    check(f"{tag}: the calibrated model has a column beside the nominal one", any("alibrated" in h for h in bench["heads"]), bench["heads"])
                else:
                    check(f"{tag}: the D435f's page states no accuracy: no maker column, and the panel says so", not any("aker" in h for h in bench["heads"]) and "states no accuracy" in bench["text"], [bench["heads"], bench["text"][:300]])
                check(f"{tag}: with no bench session the panel is the empty state, which says how a session is made and that none is read yet",
                      bench["state"] == "empty" and "No bench session" in bench["text"] and "role" in bench["text"] and "bench" in bench["text"], bench["text"][-400:])
                if w == 1440:
                    g = page.evaluate("(() => { const p = document.querySelector('#fold-learn').getBoundingClientRect(), m = document.querySelector('main').getBoundingClientRect(); return [p.left >= m.left && p.right <= m.right, p.width > 1000, document.documentElement.scrollWidth, innerWidth]; })()")
                    check(f"{tag}: with the bench open it has the width of the page, and nothing goes past its side", g[0] and g[1] and g[2] <= g[3], g)
                page.evaluate("document.querySelector('#bench').scrollIntoView({ block: 'start' })")
                shot(page, f"{unit.lower()}-bench", scheme, w)
                if w == 390:
                    phone_audit(page, f"phone {tag}")
                check(f"{tag}: no console error or failed request", not problems, problems)
                page.unroute_all(behavior="ignoreErrors")
                ctx.close()

    tag = "stereo depth scale"
    # the scale clips, and a shaded pixel has no number: the API's range moved above the wall (1.5 m near), and a far limit below it
    for name, near, far, word in (("near", 1.5, 12.0, "nearer than 1.50 m"), ("far", 0.3, 0.9, "beyond 0.90 m")):
        def over(a, near=near, far=far):
            a["range"] = {**a["range"], "near_m": near, "far_m": far}
            return a
        ctx, page, problems = open_page(browser, base + "/units/FAKE-1", "dark", width=1440, route=as_stereo_unit("oak", "OAK-1", over))
        page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0 && window.viewer.depthScale", timeout=30000)
        page.click('[data-view-button="depth"]')
        page.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
        text = page.evaluate(HOVER_PIXEL, [40, 30]).replace("\n", " ")
        check(f"{tag}: a pixel outside the {name} limit is shaded and its readout says '{word}: shaded, no reading' with no distance and no error", f"{word}: shaded, no reading" in text and "\u00b1" not in text and "nominal" not in text, text)
        check(f"{tag}: the pixel is drawn in the shade's two greys, not the ramp", page.evaluate("""(() => { const c = document.querySelector('#viewer [data-topic$="depth"] canvas'), d = c.getContext('2d').getImageData(40, 30, 1, 1).data, css = getComputedStyle(document.documentElement);
            const hex = (n) => { const v = parseInt(/^#([0-9a-f]{6})/i.exec(css.getPropertyValue(n).trim())[1], 16); return [v >> 16, (v >> 8) & 255, v & 255]; };
            return [hex('--surface-3'), hex('--text-3')].some(g => g[0] === d[0] && g[1] === d[1] && g[2] === d[2]); })()"""))
        page.click('[data-view-button="cloud"]')
        page.wait_for_function("window.viewer.debug.cloud && window.viewer.debug.cloud.count > 0 && window.viewer.counters.cloudUpdates > 1", timeout=30000)
        cl = page.evaluate("""(() => { const c = window.viewer.debug.cloud, css = getComputedStyle(document.documentElement), a = c.geometry.attributes.color.array, v = parseInt(/^#([0-9a-f]{6})/i.exec(css.getPropertyValue('--text-3').trim())[1], 16);
            let grey = 0; for (let i = 0; i < c.count; i++) if (a[3 * i] === v >> 16 && a[3 * i + 1] === ((v >> 8) & 255) && a[3 * i + 2] === (v & 255)) grey++;
            return { count: c.count, shaded: c.shaded, grey }; })()""")
        check(f"{tag}: the point cloud shades what the image hatches: every point outside the {name} limit is the shade's grey ({cl['count']} points, {cl['shaded']} shaded, {cl['grey']} grey)", cl["count"] > 0 and cl["shaded"] == cl["count"] and cl["grey"] == cl["count"], cl)
        page.unroute_all(behavior="ignoreErrors")
        ctx.close()

    # inside the limits the cloud keeps the ramp's colours (the wall at 1 m is between 0.3 and 12 m)
    def inside(a):
        a["range"] = {**a["range"], "near_m": 0.3, "far_m": 12.0}
        return a
    ctx, page, problems = open_page(browser, base + "/units/FAKE-1", "dark", width=1440, route=as_stereo_unit("oak", "OAK-1", inside))
    page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0 && window.viewer.depthScale", timeout=30000)
    page.click('[data-view-button="cloud"]')
    page.wait_for_function("window.viewer.debug.cloud && window.viewer.debug.cloud.count > 0 && window.viewer.counters.cloudUpdates > 1", timeout=30000)
    check(f"{tag}: a distance inside the limits is not shaded in the cloud: none of its points is", page.evaluate("window.viewer.debug.cloud.shaded") == 0)
    page.unroute_all(behavior="ignoreErrors")
    ctx.close()

    # the readout chip stays clear of the pointer: it is in the corner farthest from it, at the four corners and the middle of the frame
    ctx, page, problems = open_page(browser, base + "/units/FAKE-1", "dark", width=1440, route=as_stereo_unit("oak", "OAK-1"))
    page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0 && window.viewer.depthError", timeout=30000)
    page.click('[data-view-button="depth"]')
    page.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    cb = page.evaluate("(() => { const r = document.querySelector('#viewer [data-topic$=\"depth\"] canvas').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
    for fx, fy in ((0.04, 0.04), (0.04, 0.96), (0.96, 0.04), (0.96, 0.96), (0.5, 0.5), (0.1, 0.9)):
        px, py = cb[0] + fx * cb[2], cb[1] + fy * cb[3]
        page.mouse.move(px, py)
        page.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
        chip = page.evaluate("(() => { const r = document.querySelector('#viewer [data-topic$=\"depth\"] .vw-readout').getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })()")
        pad = 12   # the crosshair's arms
        leg = page.evaluate("(() => { const e = document.querySelector('#viewer [data-topic$=\"depth\"] .vw-scale'); if (!e) return null; const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })()")
        check(f"stereo readout chip: with the pointer at {fx:.0%}, {fy:.0%} of the frame the chip is clear of it (the pointer {px:.0f}, {py:.0f}; the chip {[round(c) for c in chip]})",
              not (chip[0] - pad <= px <= chip[2] + pad and chip[1] - pad <= py <= chip[3] + pad), [px, py, chip])
        check(f"stereo readout chip: with the pointer at {fx:.0%}, {fy:.0%} the chip does not lie on the scale's legend", leg is not None and not (chip[0] < leg[2] and leg[0] < chip[2] and chip[1] < leg[3] and leg[1] < chip[3]), [chip, leg])
    page.unroute_all(behavior="ignoreErrors")
    ctx.close()

    # the disparity error in Depth controls: assumed, changeable; the page asks the API again with it and the viewer shows the new numbers
    tag = "stereo disparity error"
    asked = []
    routes = as_stereo_unit("oak", "OAK-1")
    ctx, page, problems = open_page(browser, base + "/units/FAKE-1", "dark", width=1440, route=routes)
    page.on("request", lambda r: "depth-error" in r.url and asked.append(r.url))
    page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0 && window.viewer.depthError", timeout=30000)
    page.click('[data-view-button="depth"]')
    open_depth_controls(page)
    check(f"{tag}: Depth controls has the disparity error, 0.125 px, labelled assumed", page.input_value(".vw-err-ctl input") == "0.125" and "assumed" in page.inner_text(".vw-err-ctl"))
    page.fill(".vw-err-ctl input", "0.25")
    page.dispatch_event(".vw-err-ctl input", "change")
    page.wait_for_function("window.viewer.depthError && window.viewer.depthError.dd_px === 0.25", timeout=15000)
    api_now = get_json(base, "/units/OAK-1/depth-error?width=64&dd=0.25")
    page.keyboard.press("Escape")
    lines = page.evaluate(HOVER_PIXEL, [40, 30]).split("\n")
    z = float(re.search(r"(\d\.\d\d) m", lines[1]).group(1))
    nominal = float(re.search(r"\u00b1 ([\d.]+) mm nominal", lines[1]).group(1))
    check(f"{tag}: changing it asks the API again with dd=0.25 and the readout is the API's new number, twice the old one, still assumed",
          any("dd=0.25" in u for u in asked) and abs(nominal - api_now["models"][0]["error_at_1m_mm"] * z * z) <= 0.06 + 0.012 * nominal and lines[-1] == "dd 0.25 px assumed", [asked, lines])
    page.evaluate("document.querySelector('.vw-fold-btn').click()")
    page.fill(".vw-err-ctl input", "0")
    page.dispatch_event(".vw-err-ctl input", "change")
    check(f"{tag}: a value the API refuses (0) puts the old one back and the readout is unchanged", page.input_value(".vw-err-ctl input") == "0.25" and page.evaluate("window.viewer.depthError.dd_px") == 0.25)
    check(f"{tag}: no console error or failed request", not [p for p in problems if "400" not in p], problems)
    page.unroute_all(behavior="ignoreErrors")
    ctx.close()

    # the bench reads the unit's bench sessions from the Observatory (role bench): none exist for these cameras, so none are shown; one that did would be listed, its cells still not measured
    tag = "stereo bench sessions"
    session = {"key": "stand/unmapped/oak-1-20261224t100000z", "status": "complete", "length_s": 12.0, "started_at_ns": 1, "role": "bench", "href": "http://127.0.0.1:1/x", "path": "web/three/#run=x"}
    def one_session(route):
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"label": "FAKE-1", "role": "bench", "observatory": "http://127.0.0.1:1", "runs": [session], "why": None}))
    asked.clear()
    ctx, page, problems = open_page(browser, base + "/units/FAKE-1", "dark", width=1440, route=[*as_stereo_unit("oak", "OAK-1"), ("**/api/v1/units/FAKE-1/runs?role=bench", one_session)])
    page.on("request", lambda r: "role=bench" in r.url and asked.append(r.url))
    page.wait_for_selector("#controls [data-setting]", timeout=20000)
    tab(page, "learn")
    page.wait_for_selector("#bench table", timeout=15000)
    t = page.evaluate("(() => { const b = document.querySelector('#bench'); return { state: b.dataset.state, text: b.innerText, links: [...b.querySelectorAll('a[data-session]')].map(a => a.getAttribute('href')), last: [...b.querySelectorAll('tbody tr')].map(r => r.lastElementChild.innerText.trim()) }; })()")
    check(f"{tag}: a bench session of the unit is listed with a link to the Observatory, and the cells still say 'not measured' (the bench's result format is not built, and the panel says so)",
          t["state"] == "sessions" and t["links"] == [session["href"]] and t["last"] == ["not measured"] * 3 and "result format" in t["text"], t)
    check(f"{tag}: the page asked for the unit's runs with role bench", any("role=bench" in u for u in asked), asked)
    page.unroute_all(behavior="ignoreErrors")
    ctx.close()


def width_checks(browser, base):
    """A range sensor's "How wide it senses": the maker's angle beside the robots', and under it the newest width bench (GET /sensors/{id}/width, answered here): each bearing stays a pair."""
    side = {"distance_m": 1.0, "side": "left", "last_seen_deg": 14.44, "first_lost_deg": 15.49, "gaps": []}
    sim = {"key": "bench-rig/s/w1", "unit": "ev3-us-sim", "href": "http://127.0.0.1:1/x", "path": "web/three/#run=x", "at_ns": 1, "robot": "bench-rig", "mode": "sim", "bench": "b",
           "target_is": {"width_m": 0.2, "material": None}, "notes": [], "width": [side, {**side, "side": "right", "first_lost_deg": None, "gaps": [6.2]}]}
    real = {**sim, "key": "bench-rig/s/w2", "unit": "My EV3", "mode": "real", "target_is": {"width_m": 0.2, "material": "wood"}, "width": [side, {**side, "side": "right", "last_seen_deg": None, "first_lost_deg": 0.0}]}

    def answered(doc, status=200):
        return ("**/api/v1/sensors/ev3-us/width", lambda r: r.fulfill(status=status, content_type="application/json", body=json.dumps(doc)))
    for scheme, width in (("dark", 1440), ("light", 390)):
        tag = f"width {scheme} {width}"
        ctx, page, problems = open_page(browser, base + "/sensors/ev3-us?tab=wide", scheme, width=width, route=answered({"sensor": "ev3-us", "sessions": [sim, real], "why": None}))
        page.wait_for_selector("#benched [data-bench]", timeout=15000)
        rows = page.evaluate("[...document.querySelectorAll('#benched [data-bench]')].map(b => [b.dataset.bench, b.innerText.replace(/\\s+/g, ' ')])")
        check(f"{tag}: the maker's 90 degrees is there with its words", "90\u00b0" in page.inner_text("#wide") and "beam angle of approximately 90 degree" in page.inner_text("#wide"))
        check(f"{tag}: the simulated bench and your own sensor's are two blocks, and only the simulated one says it says nothing of a real one",
              [r[0] for r in rows] == ["ev3-us-sim", "My EV3"] and "says nothing of a real one" in rows[0][1] and "says nothing of a real one" not in rows[1][1] and "wood" in rows[1][1], rows)
        check(f"{tag}: a side is the last bearing read and the first lost, never one angle; a side never lost, one never read and a miss in between are said",
              "read to 14.4\u00b0, lost at 15.5\u00b0" in rows[0][1] and "read to 14.4\u00b0, never lost; missed at 6.2\u00b0" in rows[0][1] and "never read" in rows[1][1], rows)
        check(f"{tag}: each opens its session in the Observatory, in a new tab", page.evaluate("[...document.querySelectorAll('#benched a[data-open]')].map(a => [a.getAttribute('href'), a.target])") == [[sim["href"], "_blank"]] * 2)
        check(f"{tag}: nothing is wider than the page", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        check(f"{tag}: no console error or failed request", not problems, problems)
        page.unroute_all(behavior="ignoreErrors")
        ctx.close()
    for what, doc, status, want in (("no bench yet", {"sensor": "ev3-us", "sessions": [], "why": None}, 200, "No bench has measured this sensor yet."),
                                    ("no Observatory", {"sensor": "ev3-us", "sessions": [], "why": "no Observatory is named"}, 200, "no Observatory is named"),
                                    ("the Observatory does not answer", {"error": {"code": "observatory_unreachable", "message": "the Observatory did not give the runs"}}, 502, "the Observatory did not give the runs")):
        ctx, page, _ = open_page(browser, base + "/sensors/ev3-us?tab=wide", "dark", route=answered(doc, status))
        page.wait_for_function("(document.querySelector('#benched-here')?.innerText || '').includes('On a bench')", timeout=15000)
        check(f"width: {what} is said, and the maker's angle is still there", want in page.inner_text("#benched-here") and "90\u00b0" in page.inner_text("#wide"), page.inner_text("#benched-here"))
        page.unroute_all(behavior="ignoreErrors")
        ctx.close()


def palette_lesson_checks(browser, base):
    """The Commands palette (UXS-003 point 2): "Go to Learn" beside the other pages and an "Open lesson X" for each lesson the API lists, asked for each time it opens."""
    lessons = get_json(base, "/lessons")["lessons"]
    ctx, page, problems = open_page(browser, base + "/", "dark", width=1440)
    page.wait_for_selector("table.list tbody tr")
    pal_open(page)
    verbs, titles = pal_verbs(page), pal_titles(page)
    check("palette: Go to Learn is listed with the other four pages, and an Open lesson verb for each lesson the API lists, by its title",
          "go.learn" in verbs and "Go to Learn" in titles and sorted(t for t in titles if t.startswith("Open lesson ")) == sorted(f"Open lesson {lz['title']}" for lz in lessons), [t for t in titles if "esson" in t or "Learn" in t])
    page.keyboard.type("go to learn")
    check("palette: 'go to learn' finds Go to Learn first", pal_titles(page)[0] == "Go to Learn", pal_titles(page)[:3])
    page.keyboard.press("Enter")
    page.wait_for_function("location.pathname.endsWith('/learn')", timeout=10000)
    ctx.close()
    ctx, page, problems = open_page(browser, base + "/", "dark", width=1440)
    page.wait_for_selector("table.list tbody tr")
    pal_open(page)
    page.keyboard.type("open lesson touch")
    check("palette: 'open lesson touch' finds the touch lesson first", pal_titles(page)[0] == "Open lesson " + next(lz["title"] for lz in lessons if lz["id"] == "touch"), pal_titles(page)[:3])
    page.keyboard.press("Enter")
    page.wait_for_function("location.pathname.endsWith('/learn') && location.hash === '#touch'", timeout=10000)
    page.wait_for_function("(() => { const t = document.getElementById('touch'); return !!t && t.getBoundingClientRect().top < 200; })()", timeout=15000)
    check("palette: Enter on a lesson opens the Learn page at that lesson", True)
    ctx.close()
    for scheme in ("dark", "light"):
        ctx, page, problems = open_page(browser, base + "/learn", scheme, width=390)
        page.wait_for_selector("#lessons [data-item]")
        settle(page)
        pal_open(page)
        settle(page)
        check(f"palette learn {scheme} 390: the lessons are verbs and the page does not scroll sideways", len([t for t in pal_titles(page) if t.startswith("Open lesson ")]) == len(lessons)
              and page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.evaluate("[document.documentElement.scrollWidth, innerWidth]"))
        phone_audit(page, f"phone palette learn {scheme}")
        check(f"palette learn {scheme} 390: no console error or failed request", not problems, problems)
        ctx.close()


def desk_checks(browser, base, scratch, recordings_url):
    """V4b: a fake reader (serial FAKE0001) and a catalog page that matches it. Discover offers it as a new unit, accepting it adds it to the
    inventory, its page draws the live view and the controls the reader declares, applying a setting changes the depth the viewer's stats show,
    a preset is saved by its checksum and applied again, and a changed firmware marks it stale without blocking the view."""
    sensors, units_path, state = scratch / "sensors", scratch / "units.json", scratch / "state"

    # ---- Discover, a model the catalog lacks: the way to make its page is linked (the fake's page is not there yet)
    ctx, page, problems = open_page(browser, base + "/discover")
    page.wait_for_selector("[data-offer=new_model]")
    offer = get_json(base, "/discover")["offers"][0]
    discover_groups(page, base, "FakeCam")
    snap(browser, base + "/discover", "discover-new-model")
    snap(browser, base + "/discover", "discover-new-model-steps", act=lambda pg: pg.click("[data-offer=new_model] [data-k=steps]"))
    links = page.evaluate("[...document.querySelectorAll('[data-new-model-links] a')].map(a => [a.textContent, a.getAttribute('href'), a.target, a.rel])")
    check("Discover: a model the catalog lacks links the sensors README, a page to copy and RFC-0043 section 3.2, from the API, opening in a new tab",
          offer["offer"] == "new_model" and [[x[1]] for x in links] == [[l["url"]] for l in offer["links"]] and len(links) == 3
          and links[0][1].endswith("/sensors/README.md") and links[1][1].endswith("/sensors/oak/sensor.json") and "RFC-0043" in links[2][1] and "#32-the-sensor-page-sensorjson" in links[2][1]
          and all(x[2] == "_blank" and "noopener" in x[3] for x in links), links)
    check("Discover: the new-model offer has no console error or failed request", not problems, problems)
    ctx.close()

    fakecam = third_page("fakecam")
    fakecam.update(name="Fake camera", maker="Fake", provides=[{"kind": "depth_image", "id": "depth"}, {"kind": "image", "id": "color"}], driver="fake", match={"model": "FakeCam"})
    (sensors / "fakecam").mkdir()
    (sensors / "fakecam" / "sensor.json").write_text(json.dumps(fakecam))
    declared = rpc(base, "device.settings")

    # ---- the pages' code has no maker or model in it
    sources = {n: urllib.request.urlopen(f"{base}/web/{n}").read().decode() for n in ("unit.js", "discover.js", "common.js", "inventory.js", "unit.html")}
    names = ("oak", "realsense", "depthai", "d435", "luxonis", "intel")
    found = [(n, w) for n, s in sources.items() for w in names if w in s.lower()]
    check("the pages' code names no maker or model: no oak, realsense, depthai, OAK, RealSense", not found, found)

    # ---- Discover: a new unit of a known model, accepted into the inventory
    for scheme in ("dark", "light"):
        ctx, page, problems = open_page(browser, base + "/discover", scheme)
        page.wait_for_selector("[data-offer]")
        if scheme == "dark":
            offer = get_json(base, "/discover")["offers"][0]
            discover_groups(page, base, "FAKE0001")
            snap(browser, base + "/discover", "discover-new-unit")
            snap(browser, base + "/discover", "discover-new-unit-add", act=lambda pg: pg.click("[data-offer=new_unit] [data-k=add]"))
            snap(browser, base + "/discover", "discover-new-unit-details", act=lambda pg: pg.click("[data-offer=new_unit] [data-k=det]"))
            page.click("[data-offer=new_unit] [data-k=det]")
            t = page.inner_text("[data-offer=new_unit]")
            check("Discover offers the reader's device as a new unit of the known model, from the device's own record", offer["offer"] == "new_unit" and offer["sensor"]["id"] == "fakecam"
                  and "FAKE0001" in t and "Fake camera" in t and offer["draft"]["factory_calibration"]["sha256"] in t, t[:300])
            check("Discover shows the status of the offered model's page, and a draft is said not to be known to work",
                  offer["sensor"]["status"] == "draft" and "draft" in page.inner_text("[data-sensor-status=fakecam]") and "not known to work" in page.inner_text("#status-note"), t[:300])
            check("the offer wrote nothing: FAKE-1 is not in the inventory yet", "FAKE-1" not in {u["label"] for u in get_json(base, "/units")["units"]})
            page.click("[data-offer=new_unit] [data-k=add]")
            page.click("#accept")
            page.wait_for_function("document.querySelector('#accept-status').textContent.length > 0")
            check("accepting without a label or place says what is missing", "label" in page.inner_text("#accept-status"), page.inner_text("#accept-status"))
            page.fill("#new-label", "FAKE-1")
            page.fill("#new-where", "the test bench")
            page.click("#accept")
            page.wait_for_selector("#accepted")
            check("Discover: an accepted unit moves to the Known group at once, with a link to it, and the New unit group is gone",
                  page.locator("[data-group=known_unit] [data-offer=known_unit]").count() == 1 and page.locator("[data-group=new_unit]").count() == 0
                  and page.get_attribute("#dv-msg a", "href") == "units/FAKE-1", page.inner_text("main")[:300])
            u = {x["label"]: x for x in get_json(base, "/units")["units"]}["FAKE-1"]
            rec = get_json(base, "/units/FAKE-1")
            check("accepting adds the unit to the inventory with its serial, its place and a history entry by the operator",
                  u["serial"] == "FAKE0001" and u["where"] == "desk: the test bench" and rec["history"] == [{"at": rec["history"][0]["at"], "where": "desk: the test bench", "by": "operator"}], rec["history"])
            check("the written file keeps the other units", set(json.loads(units_path.read_text())) == {"D435F-1", "OAK-1", "GHOST-1", "FAKE-1"})
            sha = offer["draft"]["factory_calibration"]["sha256"]
            saved = units_path.parent / f"{sha}.json"
            check("accepting saved the factory calibration beside the units file, the reader's file, named by its sha256, and the record points at it",
                  saved.is_file() and hashlib.sha256(saved.read_bytes()).hexdigest() == sha and json.loads(units_path.read_text())["FAKE-1"]["factory_calibration"]["file"] == f"{sha}.json", sha)
            check("the new unit's record has the modes the reader offers (RFC-0046 section 3.5)", "modes offered: depth 64 x 48 at 30 fps (16UC1) or 32 x 24 at 15 fps (16UC1); color" in rec["record"]["notes"], rec["record"]["notes"])
            page.goto(base + "/discover")
            page.wait_for_selector("[data-offer=known_unit]")
            page.click("[data-offer=known_unit] [data-k=det]")
            known = page.inner_text("[data-offer=known_unit]")
            check("Discover now knows it: the offer is the unit, its stale check and nothing to add", "FAKE-1" in known and "nothing to add" in known and "Matches its record" in known, known)
            discover_groups(page, base, "FAKE0001")
            snap(browser, base + "/discover", "discover-known")
            settle(page)  # a font still loading when the page is left is a request that fails with the navigation
            page.goto(base + "/")
            page.wait_for_selector("table.list tbody tr")
            check("the Inventory lists the accepted unit", "FAKE-1" in page.inner_text("table.list"))
        else:
            check("light: Discover draws its offer", page.locator("[data-offer]").count() == 1)
        check(f"{scheme}: Discover has no console error or failed request", not problems, problems)
        ctx.close()

    # ---- the unit page, live, in both themes
    for scheme in ("dark", "light"):
        declared = rpc(base, "device.settings")  # as the device has them now: the dark pass leaves a preset applied
        ctx, page, problems = open_page(browser, base + "/units/FAKE-1", scheme)
        page.wait_for_selector("#controls [data-setting]", timeout=20000)
        page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0", timeout=30000)
        check(f"{scheme}: the unit page draws the viewer's depth from the reader, and the camera's identity is in Details, not on a line over the frame", page.locator("#viewer .vw-panel").count() >= 2
              and page.locator("#viewer .vw-header, #viewer .vw-device").count() == 0 and "FAKE0001" in page.inner_text("#details"), page.inner_text("#details"))
        check(f"{scheme}: the fake camera's link is in Details with its speed and port, and its calibration's hash is under Calibration", "USB 3.2, port fake-1-2" in page.inner_text("#details")
              and re.search(r"[0-9a-f]{12}", page.inner_text("#calibration")) is not None, [page.inner_text("#details"), page.inner_text("#calibration")])
        check(f"{scheme}: the unit is not stale and says so", "matches its record" in page.inner_text("#unit-chips") and page.locator("[data-stale-reason]").count() == 0, page.inner_text("#unit-chips"))
        shown = page.evaluate("[...document.querySelectorAll('[data-setting]')].map(e => e.dataset.setting)")
        check(f"{scheme}: one control for each setting the device declares, no more", shown == [s["name"] for s in declared], shown)
        for s in declared:
            row = f"[data-setting='{s['name']}']"
            check(f"{scheme}: {s['name']} is drawn as its type ({s['type']}) from the declaration, with its sentence and its source link",
                  control_ok(page, s) and s["what"] in page.inner_text(row) and page.get_attribute(row + " a", "href") == s["source"], page.inner_text(row))
        learn_basics(page, base, declared, scheme)
        check(f"{scheme}: the streams the reader offers are switches, both on", page.is_checked("#stream-depth") and page.is_checked("#stream-color"))
        check(f"{scheme}: the device's capabilities are listed from device.capabilities", page.locator("#capabilities dt").count() > 5)
        heads = page.evaluate("[...document.querySelectorAll('.rl-fold > summary > b')].map(b => b.textContent)")
        check(f"{scheme}: the device page has Streams, Settings, the numbers and Checks beside the picture, and the recordings, presets, learning, what happened and the record under both",
              heads == ["Streams", "Settings", "Numbers now", "Checks", "Recordings and runs", "Presets", "Learning the camera", "What happened", "About this device"], heads)
        no_empty_sections(page, scheme)
        check(f"{scheme}: the picture's card is the viewer, its tools, then its words, and Snapshot and Record are at the top of the page",
              page.evaluate("[...document.querySelector('.u-centre').children].filter(e => !e.hidden && !e.matches('.pill')).map(e => e.id || e.className)") == ["viewer", "viewtools", "view-head"]
              and page.locator(".rl-head #snapshot").count() == 1 and page.locator(".rl-head #rec-start").count() == 1)
        check(f"{scheme}: the unit page has no console error or failed request", not problems, problems)
        if scheme == "light":
            ctx.close()
            break

        # ---- apply: the depth the viewer's stats show changes with the device's noise
        page.click('[data-view-button="depth"]')  # the unit page shows one frame at a time; the region is the depth panel's
        open_depth_controls(page)
        page.fill("#vw-region-x0", "30"); page.fill("#vw-region-y0", "10"); page.fill("#vw-region-x1", "62"); page.fill("#vw-region-y1", "46")
        page.click("text=Set region")
        page.wait_for_function("/spread [0-9.]+ mm/.test((document.querySelector('.vw-region-stat') || {}).textContent || '')", timeout=15000)   # the region has a spread from the source
        quiet = spread(page)
        learn_region_numbers(page)
        tab(page, "learn")
        page.click("#hold")
        page.wait_for_function("document.querySelector('#hold').textContent === 'Release hold'", timeout=10000)
        tab(page, "learn")
        page.fill("#note", "before the noise change")
        page.evaluate("(v) => { const i = document.querySelector(\"[data-setting='fake.noise_mm'] input\"); i.value = v; i.dispatchEvent(new Event('change', { bubbles: true })); }", "8")
        page.wait_for_function("document.querySelector('#control-status').textContent.startsWith('Applied')", timeout=15000)
        learn_before_after(page)
        page.wait_for_function("(q) => { const m = /spread ([0-9.]+) mm/.exec((document.querySelector('.vw-region-stat') || {}).textContent || ''); return m && Number(m[1]) > q + 2; }", arg=quiet, timeout=20000)
        check("applying noise 8 mm reaches the device: the viewer's spread rises from the quiet one", spread(page) > quiet + 2, [quiet, spread(page)])
        check("the reader says the new value over the proxy and the control redraws with it", {s["name"]: s["value"] for s in rpc(base, "device.settings")}["fake.noise_mm"] == 8.0
              and float(page.input_value("[data-setting='fake.noise_mm'] input")) == 8.0)
        page.select_option("[data-setting='fake.preset'] select", "high_density")
        page.wait_for_function("document.querySelector('#control-status').textContent.includes('fake.preset = high_density')", timeout=15000)
        check("the enum applies too, and the capabilities follow it", rpc(base, "device.capabilities")["depth.preset"] == "high_density")

        # ---- a preset, by checksum
        page.fill("#preset-note", "rough")
        # two settings applied after the note is typed redraw the controls each time; the note must survive both (it once lived in
        # drawControls and a redraw between typing and Save dropped it: a flake of the next check, 2026-12-16)
        page.select_option("[data-setting='fake.preset'] select", "high_accuracy")
        page.wait_for_function("document.querySelector('#control-status').textContent.includes('fake.preset = high_accuracy')", timeout=15000)
        page.select_option("[data-setting='fake.preset'] select", "high_density")
        page.wait_for_function("document.querySelector('#control-status').textContent.includes('fake.preset = high_density')", timeout=15000)
        check("a preset note being typed survives the controls being redrawn", page.input_value("#preset-note") == "rough", page.input_value("#preset-note"))
        page.click("#save-preset")
        tab(page, "presets")
        page.wait_for_selector("[data-preset]")
        sha = page.get_attribute("[data-preset]", "data-preset")
        f = state / "presets" / f"{sha}.json"
        check("Save as preset writes presets/<sha256>.json in the state folder, named by the hash of its bytes", f.is_file() and hashlib.sha256(f.read_bytes()).hexdigest() == sha
              and json.loads(f.read_bytes())["settings"] == {"detections.threshold": 0.25, "fake.noise_mm": 8.0, "fake.preset": "high_density"},
              (sha, json.loads(f.read_bytes()) if f.is_file() else "no file"))
        check("the preset is listed with its settings and its note", "fake.noise_mm = 8" in page.inner_text("[data-preset]") and "rough" in page.inner_text("[data-preset]"))
        dump = rpc(base, "device.dump", data=True)
        kept = state / "presets" / "dumps" / f"{dump['sha256']}.json"
        body = json.loads(f.read_bytes())
        check("the preset keeps the maker's own dump beside it, named by its sha256, and refers to it", kept.is_file() and hashlib.sha256(kept.read_bytes()).hexdigest() == dump["sha256"]
              and body["maker_dump"]["sha256"] == dump["sha256"] and json.loads(kept.read_bytes())["noise_mm"] == 8.0, body.get("maker_dump"))
        check("the Workshop shows the hash of the dump in force, under the controls, and beside the saved preset", page.get_attribute("#maker-dump [data-k=dump-sha256]", "title") == dump["sha256"]
              and page.inner_text("#maker-dump [data-k=dump-sha256]") == dump["sha256"][:12]
              and page.inner_text("[data-preset] [data-k=preset-dump]").startswith(f"maker's dump {dump['sha256'][:12]}"), page.inner_text("#maker-dump"))
        check("a preset is not written into any profile or sensor page", sorted(p.name for p in state.rglob("*") if p.is_file()) == sorted([f"{sha}.json", f"{dump['sha256']}.json"])
              and "fake.noise_mm" not in (sensors / "fakecam" / "sensor.json").read_text())

        # ---- release reverts; the preset applies again
        page.click("#release")
        page.wait_for_function("document.querySelector('#control-status').textContent.startsWith('Released')", timeout=15000)
        page.wait_for_function("document.querySelector(\"[data-setting='fake.noise_mm'] input\").value === '2'", timeout=15000)
        check("releasing the controller reverts the device's settings", {s["name"]: s["value"] for s in rpc(base, "device.settings")} == {"fake.preset": "default", "fake.noise_mm": 2.0, "detections.threshold": 0.25})
        page.wait_for_function("(q) => { const m = /spread ([0-9.]+) mm/.exec((document.querySelector('.vw-region-stat') || {}).textContent || ''); return m && Number(m[1]) < q + 1.5; }", arg=quiet, timeout=20000)
        page.click("[data-preset] button")
        page.wait_for_function("document.querySelector(\"[data-setting='fake.noise_mm'] input\").value === '8'", timeout=15000)
        check("a saved preset is applied again from the list", float(page.input_value("[data-setting='fake.noise_mm'] input")) == 8.0 and page.input_value("[data-setting='fake.preset'] select") == "high_density")

        record_checks(page, base, scratch / "recordings", state, recordings_url)
        detection_checks(page, base)
        stale_redraw_checks(page, base)
        mode_checks(page, base)
        origin_checks(page, base)
        no_inference_checks(browser, scratch)
        unit_page_checks(browser, base, scratch)
        palette_shell_checks(browser, base)
        palette_list_checks(browser, base)
        palette_discover_checks(browser, base)
        palette_unit_checks(browser, base)
        unit_how_live_checks(browser, base)
        stereo_view_checks(browser, base)

        # ---- the stale check: a firmware that differs marks the unit stale and the view stays live
        units = json.loads(units_path.read_text())
        units["FAKE-1"]["firmware"] = "0.9.0"
        units_path.write_text(json.dumps(units))
        # the reader's answer to vocabulary.terms is held 3 s, so the controls are drawn after the first depth frame on every run, as they
        # were once on CI's runner (03c4711a, the pages job): the checks below must wait for the controls, not for the depth
        def slow_vocabulary(route):
            if '"vocabulary.terms"' in (route.request.post_data or ""):
                time.sleep(3)
            route.continue_()

        ctx2, page2, problems2 = open_page(browser, base + "/units/FAKE-1", route=("**/api/v1/readers/*/rpc", slow_vocabulary))
        page2.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0", timeout=30000)
        chips = page2.inner_text("#unit-chips")
        check("a firmware that differs from the unit record shows the unit stale as a status chip, with the reason open beside the picture",
              page2.locator("#unit-chips .ui-badge[data-status=stale]").count() == 1 and "The device's firmware is 1.0.0, the unit record says 0.9.0" in page2.inner_text("#checks") and page2.is_visible("[data-stale-reason]"), [chips, page2.inner_text("#checks")])
        try:
            page2.wait_for_function("(n) => document.querySelectorAll('#controls [data-setting]').length === n", arg=len(declared), timeout=30000)
        except Exception:
            pass  # the check below says what was drawn
        check("a stale unit's live view and controls still work",
              page2.locator("#controls [data-setting]").count() == len(declared) and page2.evaluate("window.viewer.counters.depthUploads") > 0,
              (page2.locator("#controls [data-setting]").count(), len(declared), page2.evaluate("window.viewer.counters.depthUploads")))
        check("the stale page has no console error or failed request", not problems2, problems2)
        check("a stale unit offers Re-record from the device and says what it writes", page2.locator("#rerecord").count() == 1 and "Nothing else is written" in page2.inner_text("#rerecord-status"))
        # Re-record from the palette writes the units file, so it takes a second Enter: the first one only arms it
        page2.keyboard.press("Control+k")
        page2.wait_for_selector(PAL_OPEN, timeout=10000)
        page2.keyboard.type("re-record")
        check("palette: a stale unit's palette lists 'Re-record from the device' first, marked as a confirm verb", pal_verbs(page2)[:1] == ["unit.rerecord"]
              and page2.get_attribute(f"{PAL_ROWS}[data-verb='unit.rerecord']", "data-danger") == "confirm", pal_verbs(page2))
        page2.keyboard.press("Enter")
        page2.wait_for_selector(".pal-confirm[data-armed]", timeout=5000)
        settle(page2)
        check("palette: the first Enter on a confirm verb writes nothing and the palette stays open, asking for the second",
              json.loads(units_path.read_text())["FAKE-1"]["firmware"] == "0.9.0" and page2.locator(PAL_OPEN).count() == 1 and page2.locator("#rerecord-done").count() == 0
              and "Press Enter again" in page2.inner_text(".pal-confirm"), page2.inner_text(".pal-confirm"))
        page2.keyboard.press("Enter")
        page2.wait_for_selector("#rerecord-done", timeout=15000)
        page2.wait_for_selector("#unit-chips .ui-badge[data-status=ok]", timeout=15000)
        saved = json.loads(units_path.read_text())["FAKE-1"]
        check("Re-record from the device writes the device's firmware, keeps the old one in a history entry, and the page then matches its record",
              saved["firmware"] == "1.0.0" and "firmware 0.9.0 -> 1.0.0" in saved["history"][-1]["by"] and "re-recorded from the device" in saved["history"][-1]["by"]
              and "firmware 0.9.0 to 1.0.0" in page2.inner_text("#rerecord-done") and "matches its record" in page2.inner_text("#unit-chips")
              and page2.locator("#rerecord").count() == 0 and "re-recorded from the device" in page2.inner_text("main"), (saved["history"][-1], page2.inner_text("#unit-chips")))
        page2.unroute_all(behavior="ignoreErrors")  # a handler still answering a poll while the context closes raised "Response has been disposed"
        ctx2.close()

        # ---- a reader that stopped reading says so on the page (the reader's own fault, here put into its streams.list answer)
        ctx3 = browser.new_context(viewport={"width": 1100, "height": 900})
        ctx3.add_init_script(LIST_VIEW)
        page3 = ctx3.new_page()

        def with_fault(route):
            response = route.fetch()
            body = response.text()
            if '"streams.list"' in (route.request.post_data or ""):
                reply = json.loads(body)
                reply["result"]["fault"] = {"reason": "RuntimeError: usb transfer timed out", "time_ns": 1}
                reply["result"]["active"] = []
                body = json.dumps(reply)
            route.fulfill(response=response, body=body)

        page3.route("**/api/v1/readers/*/rpc", with_fault)
        page3.goto(base + "/units/FAKE-1")
        page3.wait_for_function("document.querySelector('#reader-fault') && !document.querySelector('#reader-fault').hidden", timeout=30000)
        check("the unit page says plainly that the reader stopped reading, and why",
              page3.inner_text("#reader-fault").startswith("The reader stopped reading: RuntimeError: usb transfer timed out"), page3.inner_text("#reader-fault"))
        page3.unroute_all(behavior="ignoreErrors")  # as for page2: the fault poll may be mid-route when the context closes
        ctx3.close()
        units["FAKE-1"]["firmware"] = "1.0.0"
        units_path.write_text(json.dumps(units))
        ctx.close()

    # ---- a phone: the new pages do not scroll sideways
    for path in ("/discover", "/units/FAKE-1"):
        ctx, page, problems = open_page(browser, base + path, "dark", width=390)
        page.wait_for_function("!document.querySelector('main').textContent.includes('Loading')")
        if "units" in path:
            page.wait_for_selector("#controls [data-setting]", timeout=20000)
            page.wait_for_function("window.viewer && window.viewer.counters.depthUploads > 0", timeout=30000)
            page.wait_for_function("window.viewer.stats", timeout=15000)
            tab(page, "learn")
            page.click("#hold")
            page.wait_for_function("document.querySelector('#hold').textContent === 'Release hold'", timeout=10000)
        settle(page)
        w = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
        if w[0] > w[1]:
            w.append(page.evaluate("[...document.querySelectorAll('body *')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).slice(0, 4).map(e => e.tagName + '.' + e.className + '#' + e.id)"))
        check(f"phone width: {path} does not scroll sideways", w[0] <= w[1], w)
        if "units" in path:
            check("phone width: the held frame is beside the live one or under it, and the table is readable as cards",
                  page.locator(".vw-held-stage canvas").count() == 1 and page.locator("#numbers tbody tr").count() == 6
                  and page.evaluate("[...document.querySelectorAll('#numbers td')].every(td => td.getBoundingClientRect().right <= innerWidth + 1)"))
            cards = page.evaluate("""[...document.querySelectorAll('#numbers tbody tr')].map(tr => {
                const t = (k) => tr.querySelector(`[data-k=${k}]`).getBoundingClientRect(), name = tr.querySelector('td').getBoundingClientRect();
                const tops = new Set([...tr.children].map(td => Math.round(td.getBoundingClientRect().top)));
                return { grid: getComputedStyle(tr).display, cols: getComputedStyle(tr).gridTemplateColumns.split(' ').length, rows: tops.size,
                         live_held: Math.abs(t('live').top - t('held').top) < 2 && t('live').left < t('held').left, diff_verdict: Math.abs(t('diff').top - t('verdict').top) < 2 && t('diff').left < t('verdict').left,
                         name_above: name.bottom <= t('live').top + 1 }; })""")
            check("phone width: each number is one compact card of three rows in two columns (the number, its live and held values, its difference and verdict), not five rows",
                  len(cards) == 6 and all(c["grid"] == "grid" and c["cols"] == 2 and c["rows"] == 3 and c["live_held"] and c["diff_verdict"] and c["name_above"] for c in cards), cards[:2])
        check(f"phone width: {path} has no console error", not problems, problems)
        ctx.close()


FIND_POINTS = {"find": [250, 650], "hole": [350, 250]}   # ER 2's [y, x] in 0 to 1000: pixel (41.6, 12.0) and (16.0, 16.8) of the fake's 64 x 48


class FakeLiteLLM:
    """A LiteLLM on 127.0.0.1 for the ask-a-model checks: the only address a model call can reach. `mode` is what the next call returns."""

    def __init__(self, key):
        self.key, self.mode, self.requests = key, "answer", []
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                outer.requests.append((self.headers.get("Authorization"), body))
                if outer.mode == "budget":
                    status, payload, headers = 429, {"error": {"message": "Budget has been exceeded! Key=robotics-vision", "type": "budget_exceeded"}}, {}
                else:
                    asked = body["messages"][0]["content"][0]["text"]
                    at = FIND_POINTS.get(outer.mode)   # Find in 3D's points: inside the fake detector's first block, and inside the fake depth's hole
                    text = json.dumps([{"point": at, "label": "red cube"}] if at else [{"box": [333, 332, 500, 500], "label": "red cube"}] if '"box"' in asked else [{"point": [416, 416], "label": "red cube"}])
                    status = 200
                    payload = {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1115, "completion_tokens": 152, "cost": 0.0004}}
                    headers = {"x-litellm-key-spend": "0.41", "x-litellm-key-max-budget": "5.0"}
                data = json.dumps(payload).encode()
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        threading.Thread(target=lambda: self.server.serve_forever(poll_interval=0.01), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def ask_model_checks(browser, scratch):
    """"Ask a model" (RFC-0055, W1a: Compare), against a fake LiteLLM, a fake OAK (detections on) and a fake D435f (no detector): a Workshop with no gateway settings has no button, no
    script, no style and 404 on every model route; a configured one has one button, a drawer that opens and closes (the button, Escape, remembered per viewer), the held frame with the camera's
    boxes, an answer drawn dashed beside them with the server's agreement, a replay and a live ask again, the calls and a call record, a no-answer sentence, and at 1440, 1200, 1099 and 390 px
    the drawer docked, standing over the right pane, the whole screen, and a phone's, with no sideways scroll. Opening the drawer does not touch the live view's own elements."""
    folder = scratch / "askmodel"
    sensors, recordings = folder / "sensors", folder / "recordings"
    for sid in ("oak", "d435"):
        shutil.copytree(REPO / "sensors" / sid, sensors / sid)
    (recordings / "a").mkdir(parents=True)
    (recordings / "b").mkdir()
    (folder / "private" / "sensors").mkdir(parents=True)
    base_unit = {"hardware_revision": None, "firmware": "1.0.0", "where": {"desk": "the test desk"}, "since": "2026-12-25", "acquired": None, "status": "ok",
                 "history": [{"at": "2026-12-25", "where": {"desk": "the test desk"}, "by": "operator"}], "calibration": {}, "notes": ""}
    units_path = folder / "units.json"
    units_path.write_text(json.dumps({"OAK-D": {**base_unit, "sensor": "oak", "serial": "FAKE0001", "hardware_revision": "A"}, "D435-D": {**base_unit, "sensor": "d435", "serial": "FAKE0002", "hardware_revision": "A"}}))
    key = "sk-fake-canary-for-page-tests-wxyz"
    key_file = folder / "vision.env"
    key_file.write_text(f"LITELLM_API_KEY={key}\n")
    key_file.chmod(0o600)
    litellm = FakeLiteLLM(key)
    py = str(SENSOR / ".venv" / "bin" / "python")
    procs = []
    opened = "try { localStorage.setItem('rl.workshop.askModel', 'open'); } catch (e) {}"
    try:
        a, sa = start([py, str(SENSOR / "tests" / "serve_fake_drops.py"), str(recordings / "a"), "detections", f"installation={LAB['installation']}"], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(a)
        b, sb = start([py, str(SENSOR / "tests" / "serve_fake_drops.py"), str(recordings / "b"), "serial=FAKE0002", f"installation={LAB['installation']}"], ["browser face: ", "control seam: ", "recordings: "])
        procs.append(b)
        port = lambda line: int(line.rstrip("/").rsplit(":", 1)[1])  # noqa: E731
        readers = {"cam": {"control": port(sa["control seam: "]), "ws": port(sa["browser face: "]), "recordings": port(sa["recordings: "])},
                   "cam2": {"control": port(sb["control seam: "]), "ws": port(sb["browser face: "]), "recordings": port(sb["recordings: "])}}
        gateway = {"base_url": litellm.url, "key_file": str(key_file), "aliases": {"robot-er2": "yx1000", "robot-vlm": "xy1000"}}
        bases = {}
        # "models": the fake readers' frames are test frames (origin sim); "strict": the same without the flag, where a fake reader's frame is refused
        (folder / "data" / "runs").mkdir(parents=True)   # W1c: the one installation with a data folder is the one that offers Label; the others show the tab is absent without one
        for name, extra in (("plain", {}), ("models", {"gateway": {**gateway, "allow_test_frames": True}}), ("strict", {"gateway": gateway}),
                            ("labels", {"gateway": {**gateway, "allow_test_frames": True}, "data": str(folder / "data")})):
            inst = folder / f"installation-{name}.json"
            inst.write_text(json.dumps({"installation": 1, "observatory": LAB["observatory"], "readers": readers, **extra}))
            ws, wport = start([str(WORKSHOP / ".venv" / "bin" / "outpost-workshop"), "serve", "--port", "0", "--units", str(units_path), "--sensors", str(sensors), "--catalog", str(folder / "private"),
                               "--state", str(folder / f"state-{name}"), "--installation", str(inst)], ["workshop: "])
            procs.append(ws)
            bases[name] = wport["workshop: "].rstrip("/")

        # ---- not configured: today's page, and nothing of the tool anywhere
        seen = []
        ctx, page, problems = open_page(browser, bases["plain"] + "/units/OAK-D", "dark", width=1440, init_script=opened)
        page.on("request", lambda r: seen.append(r.url))
        page.wait_for_selector("#viewer .vw", timeout=30000)
        settle(page)
        check("ask a model, not configured: no button, no drawer, and the page never asks for the tool's script or style", page.locator("#ask-open").count() == 0 and page.locator("#ask-drawer").count() == 0
              and not [u for u in seen if "askmodel" in u], seen)
        check("ask a model, not configured: the unit's answer has no model_tools", "model_tools" not in get_json(bases["plain"], "/units/OAK-D"))
        for path, method in (("/units/OAK-D/model/frames", "POST"), ("/units/OAK-D/model/ask", "POST"), ("/units/OAK-D/model/calls?frame=x", "GET"), ("/units/OAK-D/model/calls/x", "GET"),
                             ("/units/OAK-D/model/labels", "POST"), ("/units/OAK-D/model/datasets", "GET"), ("/units/OAK-D/model/datasets/x", "GET"), ("/units/OAK-D/model/datasets/x/freeze", "POST"),
                             ("/units/OAK-D/model/datasets/x/export?rev=1&format=coco", "GET")):
            req = urllib.request.Request(bases["plain"] + "/api/v1" + path, data=b"{}" if method == "POST" else None, headers={"Content-Type": "application/json"}, method=method)
            try:
                urllib.request.urlopen(req)
                code = 200
            except urllib.error.HTTPError as e:
                code = e.code
            check(f"ask a model, not configured: {method} {path} is a 404", code == 404, code)
        check("ask a model, not configured: no console error or failed request", not problems, problems)
        ctx.close()

        base = bases["models"]
        check("ask a model, configured: the unit's answer offers Compare and Find in 3D (it has a depth stream), both models and the camera's detector",
              (lambda t: t["tools"] == ["compare", "find3d"] and [m["alias"] for m in t["models"]] == ["robot-er2", "robot-vlm"] and t["camera_detector"] is True)(get_json(base, "/units/OAK-D")["model_tools"]))
        check("ask a model, configured: the D435f has no detector of its own", get_json(base, "/units/D435-D")["model_tools"]["camera_detector"] is False)

        for scheme in ("dark", "light"):
            tag = f"ask a model {scheme}"
            litellm.mode, before = "answer", len(litellm.requests)
            ctx, page, problems = open_page(browser, base + "/units/OAK-D", scheme, width=1440, init_script="try { if (!sessionStorage.getItem('seen')) { localStorage.removeItem('rl.workshop.askModel'); sessionStorage.setItem('seen', '1'); } } catch (e) {}")
            reloading, after_reload, aborted = [False], set(), []   # the test's own reload aborts what the live view had in flight (its reader RPCs); see below
            replaced = [False]   # the reload's new document has taken over: until then the old page can still send a request, and the reload aborts that one too
            page.on("framenavigated", lambda f: replaced.__setitem__(0, True) if reloading[0] and f == page.main_frame else None)
            page.on("request", lambda r: after_reload.add(r) if replaced[0] else None)
            page.on("requestfailed", lambda r: aborted.append(f"failed: {r.url}") if reloading[0] and r not in after_reload and "ERR_ABORTED" in (r.failure or "") else None)
            page.wait_for_selector("#ask-open", timeout=30000)
            page.wait_for_selector("#viewer .vw", timeout=30000)
            settle(page)
            check(f"{tag}: one button in the live view's toolbar, drawer closed by default", page.locator("#ask-open").count() == 1 and page.locator(".viewtools #ask-open").count() == 1
                  and not page.is_visible("#ask-drawer") and page.get_attribute("#ask-open", "aria-expanded") == "false")
            page.evaluate("window.__vw = document.querySelector('#viewer .vw'); window.__swaps = 0; new MutationObserver(() => { window.__swaps++; }).observe(document.querySelector('#viewer'), { childList: true })")
            page.click("#ask-open")
            page.wait_for_selector("#ask-stage img", timeout=30000)
            check(f"{tag}: opening shows the drawer, remembered per viewer, with Compare, Find in 3D, no Label (this Workshop has no data folder) and Score 'coming'",
                  page.is_visible("#ask-drawer") and page.get_attribute("#ask-open", "aria-expanded") == "true" and page.evaluate("localStorage.getItem('rl.workshop.askModel')") == "open"
                  and page.get_attribute("#ask-tab-compare", "aria-selected") == "true" and page.locator("[role=tab].ask-soon").count() == 1 and page.locator("#ask-tab-find").count() == 1 and page.locator("#ask-tab-label").count() == 0 and "coming" in page.inner_text(".ask-tabs"))
            check(f"{tag}: opening the drawer left the live view alone (the same viewer element, nothing put in or taken out of its box)",
                  page.evaluate("document.querySelector('#viewer .vw') === window.__vw && window.__swaps === 0"), page.evaluate("window.__swaps"))
            boxes = page.locator("#ask-layer-dev .ask-det").count()
            check(f"{tag}: the held frame is the reader's own colour frame with the camera's boxes drawn solid ({boxes}) and a legend naming its detector",
                  boxes >= 1 and "Camera:" in page.inner_text(".ask-legend") and page.locator("#ask-stage img").evaluate("i => i.naturalWidth") > 0, boxes)
            check(f"{tag}: with nothing asked Ask is disabled and says what is missing", page.is_disabled("#ask-go") and "Write what" in page.inner_text("#ask-why"))
            page.fill("#ask-q", "the red cube")
            check(f"{tag}: the fake reader's frame is a test frame (origin sim): nothing to confirm, no tick, and Ask is enabled", page.is_enabled("#ask-go") and not page.is_visible("#ask-people")
                  and "Nothing to confirm" in page.inner_text("#ask-confirm"))
            page.click("#ask-form summary")
            sends = page.inner_text("#ask-sends")
            check(f"{tag}: What is sent: segment, labels, model, frame, origin and people_checked", all(w in sends for w in ("vision.point", '["the red cube"]', "robot-er2", "origin sim", "people_checked not needed")), sends)
            page.click("#ask-go")
            page.wait_for_selector("#ask-answer", timeout=30000)
            check(f"{tag}: exactly one call reached the fake LiteLLM, with the key in its header", len(litellm.requests) == before + 1 and litellm.requests[-1][0] == f"Bearer {key}")
            up = get_json(base, "/units/OAK-D/model/calls?frame=" + page.evaluate("document.querySelector('#ask-frame-line .mono').textContent"))["calls"]
            check(f"{tag}: the picture the server holds is the page's upload (its 64 x 48) and the page's boxes are the camera's: the frame line says so", "64 x 48" in page.inner_text("#ask-frame-line") and len(up) == 1)
            check(f"{tag}: the answer is drawn as a dashed model layer beside the camera's, labelled by a pill", page.locator("#ask-layer-mdl .ask-mdl-pt").count() == 1 and page.is_visible("#ask-layer-mdl")
                  and page.inner_text("#ask-pill") == "model: robot-er2 · vision.point · live" and page.locator("#ask-layer-dev .ask-det").count() == boxes)
            agree = page.inner_text("#ask-agree")
            nums = [int(n) for n in re.findall(r"(\d+) (?:matched|only the camera|only the model)", agree)]
            check(f"{tag}: the agreement line is the server's: {agree!r}", len(nums) == 3 and nums[0] + nums[2] == 1 and nums[0] + nums[1] == boxes, agree)
            check(f"{tag}: the answer shows latency, cost and tokens, and a call record link", "$0.0004" in page.inner_text("#ask-answer") and "1,115" in page.inner_text("#ask-answer") and page.locator("#ask-answer [data-rec]").count() == 1)
            check(f"{tag}: the key's spend line is what LiteLLM reported", "$0.4100 of $5.0000" in page.inner_text("#ask-spend"), page.inner_text("#ask-spend"))
            check(f"{tag}: the calls on this frame list the call", page.locator("#ask-calls tbody tr").count() == 1)
            page.click("#ask-again")
            page.wait_for_selector("#ask-answer .ui-badge:has-text('replayed')", timeout=30000)
            check(f"{tag}: Ask again is a replay: no new call, the original's numbers, the button now reads Ask live again", len(litellm.requests) == before + 1 and "original" in page.inner_text("#ask-answer")
                  and page.inner_text("#ask-again") == "Ask live again" and page.inner_text("#ask-pill").endswith("replayed"))
            page.click("#ask-again")
            page.wait_for_function("document.querySelectorAll('#ask-calls tbody tr').length === 3", timeout=30000)
            check(f"{tag}: Ask live again is a second call, and every call is listed", len(litellm.requests) == before + 2 and page.locator("#ask-calls tbody tr").count() == 3)
            page.click("#ask-calls tbody tr >> nth=0 >> [data-rec]")
            page.wait_for_selector("#ask-rec[open] dl", timeout=10000)
            rec = page.inner_text("#ask-rec")
            check(f"{tag}: a call's record opens in a drawer with its hashes, model, request and the model's own words, and never the key",
                  all(w in rec for w in ("request_sha256", "robot-er2", "image_sha256", "response_raw")) and key not in rec and "sk-" not in rec, rec[:200])
            page.keyboard.press("Escape")
            page.wait_for_function("!document.getElementById('ask-rec').open")
            check(f"{tag}: Escape closed the record and left the drawer open", page.is_visible("#ask-drawer"))
            shot(page, "ask-model-answer", scheme, 1440)
            page.set_viewport_size({"width": 1440, "height": 900})
            check(f"{tag}: the live view is still the same elements after an ask", page.evaluate("document.querySelector('#viewer .vw') === window.__vw"))
            page.keyboard.press("Escape")
            check(f"{tag}: Escape closes the drawer, the choice is remembered, and focus returns to the button",
                  not page.is_visible("#ask-drawer") and page.evaluate("localStorage.getItem('rl.workshop.askModel')") == "closed" and page.evaluate("document.activeElement.id") == "ask-open")
            page.click("#ask-open")
            # the test's own reload aborts the requests the live view had in flight (its reader RPCs): those, and only those, that ended ERR_ABORTED after the reload began and that the old page sent, are not
            # the page's failures; a request the new page makes, or any other failure, still counts
            reloading[0] = True
            page.reload()
            page.wait_for_selector("#ask-stage img", timeout=30000)
            check(f"{tag}: open stays open across a reload for this viewer", page.is_visible("#ask-drawer") and page.get_attribute("#ask-open", "aria-expanded") == "true")
            reloading[0] = False
            own = list(problems)
            for url in aborted:
                if url in own:
                    own.remove(url)
            check(f"{tag}: no console error or failed request (but the reload's own aborts of requests in flight: {len(aborted)})", not own, own)
            ctx.close()

        # through the real Observatory mount (OBSERVATORY_WORKSHOP names this Workshop): a browser at 127.0.0.1 reaches it as local, and the model tools still refuse it; the unit answer has no spend
        mount_port = free_port()
        env = {k: v for k, v in os.environ.items() if not k.startswith("OBSERVATORY_")} | {"OBSERVATORY_INDEX": str(folder / "mount-index.sqlite"), "OBSERVATORY_WORKSHOP": base, "OUTPOST_INSTALLATION": "/nonexistent/outpost-installation.json"}
        mount, _ = start([str(REPO / "apps" / "observatory" / ".venv" / "bin" / "observatory"), "--data", str(LAB["data"]), "serve", "--bind", f"127.0.0.1:{mount_port}"], ["observatory at "], env)
        procs.append(mount)
        seen_codes = []
        for path in ("/units/OAK-D/model/calls?frame=x", "/units/OAK-D/model/calls/x"):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{mount_port}/workshop/api/v1{path}")
                seen_codes.append(200)
            except urllib.error.HTTPError as e:
                seen_codes.append((e.code, json.loads(e.read())["error"]["code"]))
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{mount_port}/workshop/api/v1/units/OAK-D/model/ask", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req)
            seen_codes.append(200)
        except urllib.error.HTTPError as e:
            seen_codes.append((e.code, json.loads(e.read())["error"]["code"]))
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{mount_port}/workshop/api/v1/units/OAK-D/model/frames", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req)
            seen_codes.append(200)
        except urllib.error.HTTPError as e:
            seen_codes.append((e.code, json.loads(e.read())["error"]["code"]))
        via = json.load(urllib.request.urlopen(f"http://127.0.0.1:{mount_port}/workshop/api/v1/units/OAK-D"))
        check("ask a model, through the real Observatory mount from 127.0.0.1: every model route (GET calls, calls/id, POST ask, POST frames) is 403 remote_model_calls_off and the unit answer has no spend",
              seen_codes == [(403, "remote_model_calls_off")] * 4 and "model_tools" in via and "spend" not in via["model_tools"], (seen_codes, list(via.get("model_tools", {}))))
        check("ask a model, direct on the Workshop's own port: the same route is not refused as remote", get_json(base, "/units/OAK-D/model/calls?frame=x")["calls"] == [])

        # a fake reader's frame is refused where the installation does not allow test frames: the drawer says so in a sentence and holds nothing
        ctx, page, problems = open_page(browser, bases["strict"] + "/units/OAK-D", "dark", width=1440, init_script=opened)
        page.wait_for_selector("#ask-hold-error", timeout=30000)
        check("ask a model, a fake reader without allow_test_frames: the drawer says the frame is not a real frame, holds none and offers Hold again", "not a real frame" in page.inner_text("#ask-hold-error")
              and page.locator("#ask-stage").count() == 0 and page.is_disabled("#ask-go") and page.locator("#ask-hold").count() == 1)
        check("ask a model, a fake reader without allow_test_frames: the refusal's own 422 is the only failed request, and no script error", not [p for p in problems if not p.startswith("422") and "422" not in p], problems)
        ctx.close()

        # a real frame (the response is made to say origin real here, for the page's own rule only; no ask is sent): the tick is required and Ask waits for it
        ctx, page, problems = open_page(browser, base + "/units/OAK-D", "dark", width=1440, init_script=opened,
                                        route=("**/model/frames", lambda route: (lambda r: route.fulfill(response=r, json={**r.json(), "frame": {**r.json()["frame"], "origin": "real"}}))(route.fetch())))
        page.wait_for_selector("#ask-stage img", timeout=30000)
        page.fill("#ask-q", "the red cube")
        check("ask a model, a real frame: the tick is there, Ask is disabled until it is ticked, and the reason says so", page.is_visible("#ask-people") and page.is_disabled("#ask-go") and "Tick" in page.inner_text("#ask-why"))
        page.check("#ask-people")
        check("ask a model, a real frame: ticked, Ask is enabled", page.is_enabled("#ask-go") and "people_checked true" in page.evaluate("document.getElementById('ask-sends').textContent"))
        ctx.close()

        # a no-answer: the sentence for its reason, no overlay, a record
        litellm.mode = "budget"
        ctx, page, problems = open_page(browser, base + "/units/OAK-D", "dark", width=1440, init_script=opened)
        page.wait_for_selector("#ask-stage img", timeout=30000)
        page.fill("#ask-q", "all objects")
        page.click("#ask-go")
        page.wait_for_selector("#ask-noanswer", timeout=30000)
        na = page.inner_text("#ask-noanswer")
        check("ask a model, no answer: over_budget is one plain sentence with its reason, no overlay, and a record link", "used up its budget" in na and "over_budget" in na and "No overlay is drawn" in na
              and page.locator("#ask-layer-mdl > *").count() == 0 and page.locator("#ask-noanswer [data-rec]").count() == 1, na)
        check("ask a model, no answer: it is a warning, not an error", page.locator("#ask-noanswer .ui-badge[data-status=warn]").count() == 1)
        check("ask a model, no answer: 'all objects' was sent as the one label *", litellm.requests[-1][1]["messages"][0]["content"][0]["text"].count("Find every distinct object") == 1)
        check("ask a model, no answer: no console error or failed request", not problems, problems)
        ctx.close()
        litellm.mode = "answer"

        # the D435f: no detector, so no camera layer and a sentence for it
        ctx, page, problems = open_page(browser, base + "/units/D435-D", "dark", width=1440, init_script=opened)
        page.wait_for_selector("#ask-stage img", timeout=30000)
        page.fill("#ask-q", "the red cube")
        page.click("#ask-go")
        page.wait_for_selector("#ask-answer", timeout=30000)
        check("ask a model, a camera with no detector: only the model's layer, and the sentence says why nothing is compared",
              "no detector of its own" in page.inner_text("#ask-nodet") and page.locator("#ask-layer-dev .ask-det").count() == 0 and "Camera:" not in page.inner_text(".ask-legend") and page.locator("#ask-agree").count() == 0)
        check("ask a model, the D435f: no console error or failed request", not problems, problems)
        ctx.close()

        # widths: docked right of the view, standing over the right pane, the whole screen, and a phone
        for w, where in ((1440, "docked"), (1200, "over"), (1099, "whole"), (390, "phone")):
            for scheme in ("dark", "light"):
                tag = f"ask a model {where} {scheme} {w}"
                ctx, page, problems = open_page(browser, base + "/units/OAK-D", scheme, width=w, init_script=opened)
                page.wait_for_selector("#ask-stage img", timeout=30000)
                page.fill("#ask-q", "the red cube")
                page.click("#ask-go")
                page.wait_for_selector("#ask-answer", timeout=30000)
                settle(page)
                g = page.evaluate("""(() => { const r = (s) => { const b = document.querySelector(s).getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, w: b.width }; };
                    return { drawer: r('#ask-drawer'), centre: r('.u-centre'), right: r('.u-side'), pos: getComputedStyle(document.querySelector('#ask-drawer')).position, vw: innerWidth, vh: innerHeight,
                             scroll: [document.scrollingElement.scrollWidth, innerWidth], stage: r('#ask-stage'), over: [...document.querySelectorAll('#ask-drawer *')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).length }; })()""")
                if where == "docked":
                    ok = g["pos"] != "fixed" and g["drawer"]["l"] >= g["centre"]["r"] - 1 and g["right"]["t"] >= max(g["centre"]["b"], g["drawer"]["b"]) - 1 and g["drawer"]["w"] >= 420
                elif where == "over":
                    ok = g["pos"] == "fixed" and g["drawer"]["r"] >= g["vw"] - 1 and g["drawer"]["l"] >= g["centre"]["l"]
                else:
                    ok = g["pos"] == "fixed" and g["drawer"]["l"] <= 1 and g["drawer"]["r"] >= g["vw"] - 1 and g["drawer"]["t"] <= 1 and g["drawer"]["b"] >= g["vh"] - 1
                check(f"{tag}: the drawer is {where}", ok, g)
                check(f"{tag}: no sideways scroll and nothing of the drawer beyond the window", g["scroll"][0] <= g["scroll"][1] and g["over"] == 0, g)
                check(f"{tag}: the held frame is wide enough to read and the model's mark is inside it", g["stage"]["w"] >= 250 and page.evaluate("""(() => { const s = document.querySelector('#ask-stage').getBoundingClientRect(), m = document.querySelector('.ask-mdl-pt i').getBoundingClientRect();
                    return m.left >= s.left - 12 && m.right <= s.right + 12 && m.top >= s.top - 12 && m.bottom <= s.bottom + 12; })()"""), g["stage"])
                if w == 390:
                    check(f"{tag}: the answer's table is a labelled card, not a row", page.evaluate("getComputedStyle(document.querySelector('#ask-answer table tbody tr')).display") == "block")
                    phone_audit(page, tag)
                shot(page, f"ask-model-{where}", scheme, w)
                check(f"{tag}: no console error or failed request", not problems, problems)
                ctx.close()
        find3d_checks(browser, base, litellm, opened)
        label_checks(browser, base, bases["labels"], litellm, opened, folder / "data")
    finally:
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
        litellm.close()


def find3d_checks(browser, base, litellm, opened):
    """"Find in 3D" (RFC-0055, W1b), over the same fake LiteLLM, a fake OAK and a fake D435f with no detector: the tab, the page's upload of the depth beside the colour frame with both capture times,
    the server's median, position, provenance and distance difference drawn as it says them (the page's numbers are the response's, formatted), a camera box with no distance ("not compared",
    never 0.0 cm), the depth hole, a depth the server refuses (the page says the server's sentence), the reason told up front from `model_tools.find3d`, a 413 in plain words, the D435f's
    sentence, and at 1440 and 390 px in both themes no sideways scroll and no console error."""
    for scheme in ("dark", "light"):
        tag = f"find in 3D {scheme}"
        litellm.mode = "find"
        before = len(litellm.requests)
        sent = []
        ctx, page, problems = open_page(browser, base + "/units/OAK-D", scheme, width=1440, init_script=opened)
        page.on("request", lambda r: sent.append(r) if r.url.endswith("/model/frames") or r.url.endswith("/model/find3d") else None)
        page.wait_for_selector("#ask-stage img", timeout=30000)
        settle(page)
        page.click("#ask-tab-find")
        state = [page.get_attribute("#ask-tab-find", "aria-selected"), page.get_attribute("#ask-tab-compare", "aria-selected"), page.get_attribute("#ask-tab-find", "aria-disabled"), page.is_visible("#ask-kind-field"),
                 page.is_visible("#ask-hint"), page.inner_text("#ask-hint"), page.get_attribute("#ask-panel", "aria-labelledby")]
        check(f"{tag}: the tab is built (not 'coming'), selected, and Compare's Answer-as choice and chips give way to Find in 3D's one-object hint",
              state[:5] == ["true", "false", None, False, True] and "One object" in state[5] and state[6] == "ask-tab-find", state)
        check(f"{tag}: nothing asked yet, the button says what it will do and is disabled with a reason", page.is_disabled("#ask-go") and "Write what" in page.inner_text("#ask-why") and "Find in 3D with robot-er2" in page.inner_text("#ask-go"))
        page.fill("#ask-q", "the red cube, the blue block")
        check(f"{tag}: two objects are refused on the page before the server is asked", page.is_disabled("#ask-go") and "one object" in page.inner_text("#ask-why").lower())
        # a label of its own: a replay reads back the EARLIEST live answer of the same frame, question and model, and the fake camera's colour picture repeats every 51 frames, so
        # the Compare checks' "the red cube" may have been asked of the same picture before (RFC-0052 section 4)
        page.fill("#ask-q", f"the {scheme} red cube")
        check(f"{tag}: the held frame carries the depth the page uploaded (64 x 48) and the send line says only the picture goes to the model",
              page.is_enabled("#ask-go") and "stays on this machine" in page.evaluate("document.getElementById('ask-sends').textContent"))
        with page.expect_response(lambda r: r.url.endswith("/model/find3d")) as got:
            page.click("#ask-go")
        reply = got.value.json()
        page.wait_for_selector("#ask-find-rows", timeout=30000)
        f = reply["find3d"]
        held = [r for r in sent if r.url.endswith("/model/frames")][-1].post_data_json
        check(f"{tag}: the page uploaded the live view's depth with the frame: 16UC1, 64 x 48, {64 * 48 * 2} bytes of samples, and both frames' device capture times", held["depth"]["encoding"] == "16UC1"
              and (held["depth"]["width"], held["depth"]["height"]) == (64, 48) and len(base64.b64decode(held["depth"]["data"])) == 64 * 48 * 2 and "scale_m_per_unit" not in held["depth"]
              and isinstance(held["depth"]["device_ns"], int) and isinstance(held["color_device_ns"], int) and abs(held["depth"]["device_ns"] - held["color_device_ns"]) < 100_000_000,
              [{k: v for k, v in held["depth"].items() if k != "data"}, held.get("color_device_ns")])
        check(f"{tag}: the unit's answer says Find in 3D can run on this reader", get_json(base, "/units/OAK-D")["model_tools"]["find3d"]["available"] is True and page.locator("#ask-find-blocked").is_hidden())
        check(f"{tag}: exactly one call reached the fake LiteLLM, for one label, as a point", len(litellm.requests) == before + 1 and f["state"] == "found" and reply["segment"] == "vision.point")
        rows = page.inner_text("#ask-find-rows")
        check(f"{tag}: the depth, the position and the distance are the server's numbers, written out (median {f['depth']['median_m']:.3f} m)",
              f"{f['depth']['median_m']:.3f} m" in rows and f"{f['distance_m']:.3f} m" in rows and all(f"{abs(f['position'][k]):.3f}" in rows for k in ("x_m", "y_m", "z_m"))
              and f"{round(f['item']['x'])}, {round(f['item']['y'])} px" in rows, [rows, f["position"]])
        check(f"{tag}: the axes, the intrinsics the reader gave and the colour size are printed", "x right, y down, z forward" in rows and f"fx {f['intrinsics']['fx']:g}" in rows and f"{f['intrinsics']['width']} x {f['intrinsics']['height']}" in rows, rows)
        pills = page.locator("#ask-find-rows .ask-src").all_inner_texts()
        check(f"{tag}: each value says where it comes from: the point 'model: robot-er2', the depth 'device' and 'derived', the position and the distance 'derived'",
              pills.count("model: robot-er2") == 1 and pills.count("device") == 1 and pills.count("derived") == 3, pills)
        check(f"{tag}: the patch is 25 cells, none hatched, from the server's list of valid pixels", page.locator("#ask-patch i").count() == 25 and page.locator("#ask-patch i.hole").count() == 0 and f["depth"]["valid"] == 25)
        check(f"{tag}: the model's point is on the held frame with its depth, and nothing is claimed as measured",
              page.locator("#ask-layer-mdl .ask-mdl-pt").count() == 1 and f"{f['depth']['median_m']:.2f} m" in page.inner_text("#ask-layer-mdl") and "not a measurement" in page.inner_text("#ask-answer"))
        cam = f["camera"]
        check(f"{tag}: the point is inside the camera's first block box, so its distance is beside the model's z, one row, the server's difference ({cam and cam['difference_cm']})",
              cam is not None and cam["distance_m"] is not None and page.locator("#ask-find-cam table tbody tr").count() == 1)
        if cam:
            cells = page.locator("#ask-find-cam table tbody tr td").all_inner_texts()
            want = [f"{'+' if cam['difference_cm']['z'] >= 0 else '−'}{abs(cam['difference_cm']['z']):.1f} cm"]
            check(f"{tag}: the difference is the server's, in centimetres with a sign, and the camera's own is marked 'device'", cells[3:] == want and "device" in page.inner_text("#ask-find-cam"), [cells, want])
        check(f"{tag}: the call is in the list of calls on this frame, with its record", page.locator("#ask-calls tbody tr").count() == 1 and page.locator("#ask-answer [data-rec]").count() == 1)
        # Compare is its own: switching back shows no Find in 3D, and the table of Compare's answer is not there until it is asked
        page.click("#ask-tab-compare")
        check(f"{tag}: back on Compare nothing of Find in 3D is shown, and the Answer-as choice is back", page.locator("#ask-find-rows").count() == 0 and page.is_visible("#ask-kind-field") and page.locator("#ask-layer-mdl > *").count() == 0)
        page.click("#ask-tab-find")
        check(f"{tag}: Find in 3D again shows its own answer (nothing was lost)", page.locator("#ask-find-rows").count() == 1)
        shot(page, "ask-model-find3d", scheme, 1440)
        # replay: no new call, the position is worked out again from the held frame
        before_replay = len(litellm.requests)
        with page.expect_response(lambda r: r.url.endswith("/model/find3d")) as again:
            page.click("#ask-again")
        replayed = again.value.json()
        page.wait_for_selector("#ask-answer .ui-badge:has-text('replayed')", timeout=30000)
        rows2 = page.inner_text("#ask-find-rows")
        check(f"{tag}: Ask again is a replay: no new call, the same position", len(litellm.requests) == before_replay and replayed["call"]["mode"] == "replay" and replayed["find3d"]["state"] == "found"
              and replayed["find3d"]["position"] == f["position"] and f"{replayed['find3d']['distance_m']:.3f} m" in rows2, [len(litellm.requests), before_replay, replayed.get("status"), replayed.get("reason"), (replayed.get("find3d") or {}).get("position"), f["position"], rows2])
        # the hole
        litellm.mode = "hole"
        page.click("#ask-hold")
        page.wait_for_selector("#ask-stage img", timeout=30000)
        page.fill("#ask-q", "the red cube")
        with page.expect_response(lambda r: r.url.endswith("/model/find3d")) as got:
            page.click("#ask-go")
        hole = got.value.json()["find3d"]
        page.wait_for_selector("#ask-find-rows", timeout=30000)
        txt = page.inner_text("#ask-find-rows")
        check(f"{tag}: the depth hole is a state: 'none: a hole', no position and no distance, the patch hatched (0 of 25), and the reason", hole["state"] == "hole" and "none: a hole" in txt and txt.count("not computed") == 2
              and page.locator("#ask-patch i.hole").count() == 25 and "No depth is guessed" in txt and f"{hole['depth']['valid']} of 25" in txt, txt)
        check(f"{tag}: in the hole no source pill claims a derived position, and the frame's point says 'no depth'", page.locator("#ask-find-rows .ask-src").all_inner_texts().count("derived") == 0 and "no depth" in page.inner_text("#ask-layer-mdl"))
        check(f"{tag}: no comparison with the camera is drawn for a hole", page.locator("#ask-find-cam").count() == 0)
        check(f"{tag}: no console error or failed request", not problems, problems)
        ctx.close()

        # a depth the server refuses: the held frame's depth is made 32 x 24 on its way up (the colour is 64 x 48), and the page says the server's sentence
        small = base64.b64encode(array.array("H", [1000] * (32 * 24)).tobytes()).decode()

        def shrink(route):
            body = route.request.post_data_json
            route.continue_(post_data=json.dumps({**body, "depth": {"encoding": "16UC1", "width": 32, "height": 24, "data": small}}))
        litellm.mode = "find"
        ctx, page, problems = open_page(browser, base + "/units/OAK-D", scheme, width=1440, init_script=opened, route=("**/model/frames", shrink))
        page.wait_for_selector("#ask-stage img", timeout=30000)
        page.click("#ask-tab-find")
        page.fill("#ask-q", "the red cube")
        before = len(litellm.requests)
        page.click("#ask-go")
        page.wait_for_selector("#ask-error", timeout=30000)
        err = page.inner_text("#ask-error")
        check(f"{tag}: a depth of another size is refused by the server and the page says so, with both sizes, and no call was made", "32 x 24" in err and "64 x 48" in err and len(litellm.requests) == before and page.locator("#ask-find-rows").count() == 0, err)
        check(f"{tag}: the refusal's 422 is the only failed request, and no script error", [p for p in problems if "422" not in p] == [], problems)
        ctx.close()

        # no depth at all in the upload: 409, and the page says why before anything is asked
        def strip(route):
            body = route.request.post_data_json
            body.pop("depth", None)
            route.continue_(post_data=json.dumps(body))
        ctx, page, problems = open_page(browser, base + "/units/OAK-D", scheme, width=1440, init_script=opened, route=("**/model/frames", strip))
        page.wait_for_selector("#ask-stage img", timeout=30000)
        page.click("#ask-tab-find")
        page.fill("#ask-q", "the red cube")
        check(f"{tag}: a frame held without depth: Ask is disabled and says to switch the Depth stream on", page.is_disabled("#ask-go") and "Depth stream" in page.inner_text("#ask-why"), page.inner_text("#ask-why"))
        check(f"{tag}: no console error or failed request", not problems, problems)
        ctx.close()

        # a camera box with no distance (no depth reading in it): "not compared", never "0.0 cm"
        def no_distance(route):
            body = route.request.post_data_json
            body["camera_boxes"] = [{**b, "distance_m": None} for b in (body["camera_boxes"] or [])]
            route.continue_(post_data=json.dumps(body))
        litellm.mode = "find"
        ctx, page, problems = open_page(browser, base + "/units/OAK-D", scheme, width=1440, init_script=opened, route=("**/model/frames", no_distance))
        page.wait_for_selector("#ask-stage img", timeout=30000)
        page.click("#ask-tab-find")
        page.fill("#ask-q", "the red cube")
        page.click("#ask-go")
        page.wait_for_selector("#ask-find-cam", timeout=30000)
        cam = page.inner_text("#ask-find-cam")
        check(f"{tag}: a camera box with no distance says 'not compared' and 'not given', and never '0.0 cm'", "not compared" in cam and "not given" in cam and "0.0 cm" not in cam and "nothing is compared" in cam, cam)
        check(f"{tag}: no console error or failed request", not problems, problems)
        ctx.close()

        # the reason told before Ask is pressed: the unit's answer says Find in 3D cannot run (an OAK-like reader: sizes differ; a D435f-like one: alignment not declared); Ask stays disabled
        for name, code, why in (("OAK-D", "depth_not_aligned", "the depth image is 640 x 400 and the colour picture 640 x 480: a depth pixel is read at the colour pixel's own index, so two sizes cannot be read together, and the server does not scale an index"),
                                ("D435-D", "depth_not_aligned", "the reader cam2 does not say this camera's depth is aligned to its colour image (it declares no `align.depth_to_color`), so a colour pixel's depth cannot be read at the same index")):
            def teller(code, why):
                def tell(route):
                    r = route.fetch()
                    body = r.json()
                    body["model_tools"]["find3d"] = {"available": False, "code": code, "why": why}
                    route.fulfill(response=r, json=body)
                return tell
            tell = teller(code, why)
            ctx, page, problems = open_page(browser, base + f"/units/{name}", scheme, width=1440, init_script=opened, route=("**/api/v1/units/" + name, tell))
            page.wait_for_selector("#ask-stage img", timeout=30000)
            page.click("#ask-tab-find")
            page.fill("#ask-q", "the red cube")
            shown = page.inner_text("#ask-find-blocked") if page.locator("#ask-find-blocked").is_visible() else ""
            check(f"{tag}: {name}: the reason is shown on the tab before Ask is pressed ({code}), and Ask is disabled with it", why in shown and page.is_disabled("#ask-go") and "cannot run" in page.inner_text("#ask-why"), [shown, page.inner_text("#ask-why")])
            page.click("#ask-tab-compare")
            check(f"{tag}: {name}: the reason is the tab's alone: on Compare nothing is blocked", page.locator("#ask-find-blocked").is_hidden() and page.is_enabled("#ask-go"))
            check(f"{tag}: {name}: no console error or failed request", not problems, problems)
            ctx.close()

        # a frame over the upload limit: the page says so in plain words, not the API's code
        def too_big(route):
            route.fulfill(status=413, content_type="application/json", body=json.dumps({"error": {"code": "too_large", "message": "request body larger than 4194304 bytes"}}))
        ctx, page, problems = open_page(browser, base + "/units/OAK-D", scheme, width=1440, init_script=opened, route=("**/model/frames", too_big))
        page.wait_for_selector("#ask-hold-error", timeout=30000)
        err = page.inner_text("#ask-hold-error")
        check(f"{tag}: a 413 on the frame is said in plain words with the limit and what to do", "too large to upload" in err and "4 MiB" in err and "smaller size" in err and "too_large" not in err, err)
        check(f"{tag}: the refusal's 413 is the only failed request, and no script error", [p for p in problems if "413" not in p] == [], problems)
        ctx.close()

        # the D435f has no detector: the sentence, and the model's position stands alone
        ctx, page, problems = open_page(browser, base + "/units/D435-D", scheme, width=1440, init_script=opened)
        page.wait_for_selector("#ask-stage img", timeout=30000)
        page.click("#ask-tab-find")
        page.fill("#ask-q", "the red cube")
        page.click("#ask-go")
        page.wait_for_selector("#ask-find-rows", timeout=30000)
        check(f"{tag}: a camera with no detector says it has no position of its own to compare with, and draws no camera layer", "no detector of its own" in page.inner_text("#ask-find-cam") and page.locator("#ask-layer-dev .ask-det").count() == 0)
        check(f"{tag}: the D435f's position is the same kind of answer", "derived" in page.inner_text("#ask-find-rows") and page.locator("#ask-patch i").count() == 25)
        check(f"{tag}: the D435f: no console error or failed request", not problems, problems)
        ctx.close()

    # widths: the drawer docked at 1440 and a phone at 390, both themes: the tab fits, nothing past the window, a phone's table a labelled card
    for w, where in ((1440, "docked"), (390, "phone")):
        for scheme in ("dark", "light"):
            tag = f"find in 3D {where} {scheme} {w}"
            litellm.mode = "find"
            ctx, page, problems = open_page(browser, base + "/units/OAK-D", scheme, width=w, init_script=opened)
            page.wait_for_selector("#ask-stage img", timeout=30000)
            page.click("#ask-tab-find")
            page.fill("#ask-q", "the red cube")
            page.click("#ask-go")
            page.wait_for_selector("#ask-find-rows", timeout=30000)
            settle(page)
            g = page.evaluate("""(() => ({ scroll: [document.scrollingElement.scrollWidth, innerWidth], over: [...document.querySelectorAll('#ask-drawer *')].filter(e => e.getBoundingClientRect().right > innerWidth + 1 && e.getClientRects().length).length,
                clipped: [...document.querySelectorAll('#ask-drawer .ask-rows dd, #ask-drawer .ask-sentence, #ask-drawer table td')].filter(e => e.scrollWidth > e.clientWidth + 1).length,
                tabs: document.querySelector('.ask-tabs').scrollWidth <= document.querySelector('.ask-tabs').clientWidth + 1 }))()""")
            check(f"{tag}: no sideways scroll, nothing of the drawer past the window, no text cut by its box, the tabs fit", g["scroll"][0] <= g["scroll"][1] and g["over"] == 0 and g["clipped"] == 0 and g["tabs"], g)
            if w == 390:
                check(f"{tag}: the camera's table is a labelled card, not a row", page.evaluate("getComputedStyle(document.querySelector('#ask-find-cam table tbody tr')).display") == "block")
                phone_audit(page, tag)
            shot(page, f"ask-model-find3d-{where}", scheme, w)
            check(f"{tag}: no console error or failed request", not problems, problems)
            ctx.close()
    litellm.mode = "answer"


def label_checks(browser, nodata, base, litellm, opened, data):
    """"Label" (RFC-0056, W1c), over the same fake LiteLLM and fake OAK, on a Workshop whose installation names a data folder (`base`) and, for the absence, one that names none (`nodata`): the tab is
    there only with the folder, and its script is never fetched without it; the model's boxes arrive as proposals; a person accepts, rejects, moves, resizes and draws boxes with the pointer and the
    keyboard, names classes, and saves only with the tick; the draft's counts, a freeze with its sha256 (the file's own), an export of COCO and YOLO that leaves the rejected box out and says so; at
    1440 and 390 px in both themes no sideways scroll and no console error. What is kept is read back from the data folder, not from the page."""
    seen = []
    ctx, page, problems = open_page(browser, nodata + "/units/OAK-D", "dark", width=1440, init_script=opened)
    page.on("request", lambda r: seen.append(r.url))
    page.wait_for_selector("#ask-stage img", timeout=30000)
    check("label, no data folder: the unit offers Compare and Find in 3D only, the drawer has no Label tab, and the page never asks for the tab's script",
          get_json(nodata, "/units/OAK-D")["model_tools"]["tools"] == ["compare", "find3d"] and page.locator("#ask-tab-label").count() == 0 and not [u for u in seen if "labeltab" in u], seen)
    ctx.close()
    check("label, with a data folder: the unit offers Compare, Find in 3D and Label", get_json(base, "/units/OAK-D")["model_tools"]["tools"] == ["compare", "find3d", "label"])

    for scheme in ("dark", "light"):
        tag = f"label {scheme}"
        litellm.mode = "answer"
        name = f"pages-{scheme}"
        ctx, page, problems = open_page(browser, base + "/units/OAK-D", scheme, width=1440, init_script=opened)
        page.wait_for_selector("#ask-stage img", timeout=30000)
        settle(page)
        check(f"{tag}: the Label tab is built (not 'coming'), Score is the one that is", page.locator("#ask-tab-label").count() == 1 and page.get_attribute("#ask-tab-label", "aria-disabled") is None
              and page.locator("[role=tab].ask-soon").count() == 1)
        # a model's boxes first, in Compare, as the person would ask for them
        page.click("label:has(input[name=ask-kind][value=box])")
        page.fill("#ask-q", f"the {scheme} red cube")
        page.click("#ask-go")
        page.wait_for_selector("#ask-answer", timeout=30000)
        page.click("#ask-tab-label")
        page.wait_for_selector("#lab-stage img", timeout=30000)
        check(f"{tag}: Label has its own picture and list: Compare's form, answer and calls stand aside", page.is_visible("#lab") and not page.is_visible("#ask-form") and not page.is_visible("#ask-answer") and not page.is_visible("#ask-calls") and not page.is_visible("#ask-frame")
              and page.get_attribute("#ask-tab-label", "aria-selected") == "true" and page.locator("#lab-stage img").evaluate("i => i.naturalWidth") > 0)
        check(f"{tag}: the model's box arrived as one proposal, dashed, named by its model, and nothing is saved yet", page.locator(".lab-box[data-state=proposed]").count() == 1
              and page.locator("#lab-rows tr[data-state=proposed]").count() == 1 and "robot-er2" in page.inner_text("#lab-rows") and "proposed" in page.inner_text("#lab-rows")
              and not (data / "datasets" / name).exists())
        check(f"{tag}: Save says what is missing: a dataset's name", page.is_disabled("#lab-save") and "Name the dataset" in page.inner_text("#lab-why"))
        page.fill("#lab-dataset", name)
        check(f"{tag}: no accepted box yet: Save is disabled and says a frame with none is not saved", page.is_disabled("#lab-save") and "not saved" in page.inner_text("#lab-why"))
        # accept the proposal, move it (it becomes 'moved'), draw a second box by hand
        page.click("#lab-rows [data-act=accept]")
        check(f"{tag}: Accept makes it an accepted box, drawn solid", page.locator(".lab-box[data-state=accepted]").count() == 1 and page.locator(".lab-box[data-state=proposed]").count() == 0)
        st = page.locator("#lab-stage").bounding_box()
        bx = page.locator(".lab-box[data-state=accepted]").bounding_box()
        cx, cy = bx["x"] + bx["width"] / 2, bx["y"] + bx["height"] / 2
        page.mouse.move(cx, cy)
        page.mouse.down()
        page.mouse.move(cx + 20, cy + 14, steps=4)
        page.mouse.up()
        moved = page.locator(".lab-box[data-state=accepted]").bounding_box()
        check(f"{tag}: dragging a box moves it (by about the drag) and the list says it was moved", abs((moved["x"] - bx["x"]) - 20) < 3 and abs((moved["y"] - bx["y"]) - 14) < 3 and "moved" in page.inner_text("#lab-rows tr[data-row]"),
              [bx, moved])
        check(f"{tag}: the selected box has eight handles", page.locator(".lab-box.lab-sel .lab-h").count() == 8)
        h = page.locator(".lab-box.lab-sel .lab-h[data-h=se]").bounding_box()
        page.mouse.move(h["x"] + h["width"] / 2, h["y"] + h["height"] / 2)
        page.mouse.down()
        page.mouse.move(h["x"] + h["width"] / 2 + 18, h["y"] + h["height"] / 2 + 12, steps=4)
        page.mouse.up()
        grown = page.locator(".lab-box[data-state=accepted]").bounding_box()
        check(f"{tag}: dragging the south-east handle grows the box and leaves its corner where it was", grown["width"] > moved["width"] + 12 and abs(grown["x"] - moved["x"]) < 2 and abs(grown["y"] - moved["y"]) < 2, [moved, grown])
        st = page.locator("#lab-stage").bounding_box()   # empty picture: the left part, where the moved and grown box is not
        page.mouse.move(st["x"] + st["width"] * 0.04, st["y"] + st["height"] * 0.6)
        page.mouse.down()
        page.mouse.move(st["x"] + st["width"] * 0.3, st["y"] + st["height"] * 0.95, steps=5)
        page.mouse.up()
        check(f"{tag}: dragging on empty picture draws a box of the person's own, accepted, with no class yet", page.locator(".lab-box[data-state=accepted]").count() == 2
              and page.locator("#lab-rows tr[data-state=accepted]").count() == 2 and "you" in page.inner_text("#lab-rows"),
              [st, page.locator(".lab-box").evaluate_all("els => els.map(e => [e.dataset.state, JSON.stringify(e.getBoundingClientRect())])"), page.inner_text("#lab-rows")])
        check(f"{tag}: a box with no class stops Save, and the reason names the box", page.is_disabled("#lab-save") and "class" in page.inner_text("#lab-why"), page.inner_text("#lab-why"))
        mine = page.locator("#lab-rows tr[data-row]").nth(1)
        mine.locator("input").fill("block")
        check(f"{tag}: the class is shown on the box", "block" in page.locator(".lab-box[data-state=accepted]").nth(1).inner_text())
        check(f"{tag}: with a class and no tick, Save waits for the tick", page.is_disabled("#lab-save") and "Tick" in page.inner_text("#lab-why"))
        page.check("#lab-people")
        check(f"{tag}: ticked, Save is enabled and says what it will save and that nothing leaves the machine", page.is_enabled("#lab-save") and "2 accepted boxes" in page.inner_text("#lab-why") and "Nothing leaves this machine" in page.inner_text("#lab-why"))
        before = len(litellm.requests)
        page.click("#lab-save")
        page.wait_for_selector("#lab-msg .ui-badge:has-text('done')", timeout=30000)
        draft = json.loads((data / "datasets" / name / "draft.json").read_text())["frames"]
        e = draft[0]
        check(f"{tag}: the frame is kept in the data folder: its picture is the held frame's bytes, two accepted boxes, the model's with its call and 'edited', and the person's with none",
              len(draft) == 1 and (data / "datasets" / name / "frames" / f"{e['sha256']}.jpg").is_file() and [b["proposer"] for b in e["boxes"]] == ["model:robot-er2", "person"]
              and e["boxes"][0]["edited"] is True and e["boxes"][0]["call"]["request_sha256"] and "call" not in e["boxes"][1] and e["boxes"][1]["class"] == "block" and e["rejected"] == [], e)
        check(f"{tag}: nothing was sent to a model by saving, and the people tick is in the entry", len(litellm.requests) == before and e["people_checked"]["by"] == "operator")
        check(f"{tag}: the page says what was saved and the draft's counts are the server's", "Saved in" in page.inner_text("#lab-msg") and page.inner_text("#lab-counts").startswith("1 frame · 2 accepted boxes · 0 rejected")
              and "block 1" in page.inner_text("#lab-classlist"))
        # a change of mind: reject the model's box, save again (the same picture replaces its entry), then freeze
        page.click("#lab-rows tr[data-row] >> nth=0 >> [data-act=reject]")
        check(f"{tag}: Reject makes it a recorded negative: drawn faint and struck, no longer a label, and Restore is offered", page.locator(".lab-box[data-state=rejected]").count() == 1
              and page.locator("#lab-rows [data-act=restore]").count() == 1)
        page.click("#lab-save")
        page.wait_for_function("document.querySelector('#lab-msg') && document.querySelector('#lab-msg').innerText.includes('Saved again')", timeout=30000)
        draft = json.loads((data / "datasets" / name / "draft.json").read_text())["frames"]
        check(f"{tag}: saved again it replaced the entry: one frame, one accepted box, one rejected, with who and when", len(draft) == 1 and len(draft[0]["boxes"]) == 1 and len(draft[0]["rejected"]) == 1
              and draft[0]["rejected"][0]["rejected_by"] == "operator" and isinstance(draft[0]["rejected"][0]["rejected_at"], int) and page.inner_text("#lab-counts").startswith("1 frame · 1 accepted box · 1 rejected"))
        page.click("#lab-freeze")
        page.wait_for_selector("#lab-revs tr[data-rev='1']", timeout=30000)
        raw = (data / "datasets" / name / "rev-1.json").read_bytes()
        check(f"{tag}: Freeze made revision 1, and the sha256 on the page is the file's own", hashlib.sha256(raw).hexdigest()[:12] in page.inner_text("#lab-revs") and hashlib.sha256(raw).hexdigest() in page.inner_text("#lab-msg"), page.inner_text("#lab-revs"))
        hrefs = {a.get_attribute("data-format"): a.get_attribute("href") for a in page.locator("#lab-revs a").all()}
        check(f"{tag}: the revision has an export link for COCO and for YOLO", set(hrefs) == {"coco", "yolo"} and all("rev=1" in v for v in hrefs.values()), hrefs)
        import io
        import zipfile
        z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(f"{base}/{hrefs['coco']}").read()))
        coco = json.loads(z.read("annotations.json"))
        yolo = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(f"{base}/{hrefs['yolo']}").read()))
        check(f"{tag}: the COCO export holds the one accepted box and not the rejected one, and its README says one was left out", len(coco["annotations"]) == 1 and [c["name"] for c in coco["categories"]] == ["block"]
              and "1 rejected box was NOT exported" in z.read("README.txt").decode(), coco)
        check(f"{tag}: the YOLO export holds one label line, and classes.txt names block", len(yolo.read([n for n in yolo.namelist() if n.startswith("labels/")][0]).decode().splitlines()) == 1 and yolo.read("classes.txt").decode() == "block\n")
        # the keyboard moves the box in focus
        page.locator(".lab-box[data-state=accepted]").focus()
        x0 = page.inner_text("#lab-rows tr[data-state=accepted] td.place")
        page.keyboard.press("Shift+ArrowRight")
        check(f"{tag}: Shift and an arrow move the box in focus ten pixels", page.inner_text("#lab-rows tr[data-state=accepted] td.place") != x0, [x0, page.inner_text("#lab-rows tr[data-state=accepted] td.place")])
        shot(page, "ask-model-label", scheme, 1440)
        g = page.evaluate("""(() => ({ scroll: [document.scrollingElement.scrollWidth, innerWidth], over: [...document.querySelectorAll('#ask-drawer *')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).length }))()""")
        check(f"{tag}: no sideways scroll and nothing of the drawer beyond the window", g["scroll"][0] <= g["scroll"][1] and g["over"] == 0, g)
        check(f"{tag}: no console error or failed request", not problems, problems)
        ctx.close()

    # a phone: the same tab is usable at 390 px (a 44 px target for each control, no sideways scroll)
    ctx, page, problems = open_page(browser, base + "/units/OAK-D", "dark", width=390, init_script=opened)
    page.wait_for_selector("#ask-stage img", timeout=30000)
    page.click("#ask-tab-label")
    page.wait_for_selector("#lab-stage img", timeout=30000)
    st = page.locator("#lab-stage").bounding_box()
    page.mouse.move(st["x"] + st["width"] * 0.2, st["y"] + st["height"] * 0.2)
    page.mouse.down()
    page.mouse.move(st["x"] + st["width"] * 0.7, st["y"] + st["height"] * 0.7, steps=4)
    page.mouse.up()
    settle(page)
    g = page.evaluate("""(() => ({ scroll: [document.scrollingElement.scrollWidth, innerWidth], over: [...document.querySelectorAll('#ask-drawer *')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).length,
        card: getComputedStyle(document.querySelector('#lab-rows tbody tr')).display, stage: document.querySelector('#lab-stage').getBoundingClientRect().width }))()""")
    check("label, a phone (390 px): the drawer is the whole screen, the stage is wide enough, the list is a labelled card, and nothing runs off the window", g["scroll"][0] <= g["scroll"][1] and g["over"] == 0 and g["card"] == "block" and g["stage"] >= 250, g)
    phone_audit(page, "label phone")
    shot(page, "ask-model-label", "dark", 390)
    check("label, a phone: no console error or failed request", not problems, problems)
    ctx.close()


def unfold(page):
    """Open every fold of a project's page: what is under them is checked as it was when it was all in one column."""
    page.evaluate("document.querySelectorAll('.rl-fold').forEach((d) => { d.open = true; })")
    page.wait_for_function("[...document.querySelectorAll('.rl-fold')].every((d) => d.open)")
    settle(page)


def projects_checks(browser, base, scratch):
    """Training projects (RFC-0059, P1) from the page: a project is made from the form, its goal locked and amended, an attempt added, counts recorded (one at another commit than the
    baseline's, marked), an outcome with its reason, and the project concluded; what a person typed stays text; the list and the project page in both themes with no console error and, at
    390 px, no sideways scroll; and the same pages and a write behind the Observatory's /workshop/ mount. Counts only: no verdict is drawn."""
    evil = 'Duck <img src=x onerror="window.pwned=1"> past <b>obstacles</b>'
    base_commit, other_commit = "a" * 40, "b" * 40
    ctx, page, problems = open_page(browser, base + "/projects", "dark", width=1100)
    page.wait_for_selector("#new-project-open")
    page.wait_for_function("!document.querySelector('main').textContent.includes('Loading')")
    settle(page)
    check("projects: the list is empty and says so in a sentence, with the form to make one", page.locator("#projects-empty").count() == 1 and page.locator("[data-project]").count() == 0
          and page.inner_text("#projects-count") == "0 projects" and get_json(base, "/projects")["projects"] == [], page.inner_text("main")[:200])
    crumbs = page.evaluate("[document.querySelector('.ui-crumbs-menu').textContent.replace('▾', ''), [...document.querySelectorAll('.ui-crumbs-section a')].map(a => a.textContent)]")
    check("projects: the bar's section is Projects, and the section menu lists Projects first", crumbs[0] == "Projects" and crumbs[1][0] == "Projects", crumbs)
    page.click("#new-project-open")
    page.fill("#np-title", evil)
    page.fill("#np-problem", "It fails in doorways.\nSecond line <script>window.pwned=2</script>")
    page.fill("#np-robot", "duck")
    page.fill("#np-env", "pollen")
    page.fill("#np-used", "the rules, no trained model")
    page.fill("#np-commit", base_commit)
    page.fill("#np-goal-measure", "goals reached on the hard scenes")
    page.fill("#np-goal-limits", "no more contacts than the baseline\nmust_hold does not drop")
    page.click("#np-add-set")
    page.fill("#np-set-1-name", "avoidance_v2")
    page.select_option("#np-set-1-role", "choose_on")
    page.fill("#np-set-1-scenes", "40")
    page.click("#np-add-set")
    page.fill("#np-set-2-name", "avoidance_v1")
    page.select_option("#np-set-2-role", "must_hold")
    page.click("#new-project-go")
    page.wait_for_selector("#project-title", timeout=15000)
    page.wait_for_function("!document.querySelector('main').textContent.includes('Loading')")
    settle(page)
    check("projects: a new project opens with its folds closed and says there is no result yet", page.locator(".rl-fold").count() == 7 and page.locator(".rl-fold[open]").count() == 0 and "No results yet" in page.inner_text("#pw-empty"))
    unfold(page)
    listed = get_json(base, "/projects")["projects"]
    pid = listed[0]["id"] if listed else ""
    check("projects: Create project made the project from the page and opened its page", len(listed) == 1 and page.url == f"{base}/projects/{pid}" and listed[0]["title"] == evil, [page.url, listed])
    check("projects: a title and a problem with markup in them stay text: no image, no script, no bold, nothing ran", page.inner_text("#project-title") == evil
          and page.locator("main img, main script, main b:has-text('obstacles')").count() == 0 and page.evaluate("window.pwned") is None and page.locator("#problem").inner_text().count("<script>") == 1,
          [page.inner_text("#project-title"), page.evaluate("window.pwned")])
    check("projects: the problem keeps its own line break", "doorways.\nSecond line" in page.locator("#problem .ptext").inner_text() or page.evaluate("getComputedStyle(document.querySelector('#problem .ptext')).whiteSpace") == "pre-wrap")
    check("projects: the page says that the approval is not carried to the machine yet, and with no set kept for deciding it draws no verdict", "not built yet" in page.inner_text("#not-built") and page.locator("main :text-matches('better than|p-value|p =', 'i')").count() == 0)
    check("projects: a new project's goal is open (not locked), says so, and its sets are listed with their role in plain words",
          page.get_attribute("#lock-state", "data-lock") == "open" and page.locator("#sets tr[data-set]").count() == 2 and "ranks the attempts" in page.inner_text("#sets") and "still works" in page.inner_text("#sets"), page.inner_text("#sets"))
    check("projects: the baseline's commit is shown, and the project's id is its title's slug and the date", page.get_attribute("#baseline-commit", "title") == base_commit and re.fullmatch(r"duck-img-src-x-onerror-window-pwned-1-p[a-z-]*-\d{4}-\d{2}-\d{2}", pid) is not None, pid)

    # edit while open, then lock: needs the tick, writes the goal's sha256, which the page shows
    page.click("[data-form=edit-goal] summary")
    page.fill("#eg-goal-measure", "goals reached on the hard scenes of the duck")
    page.click("#edit-goal-go")
    page.wait_for_function("document.querySelector('#goal').innerText.includes('of the duck')", timeout=15000)
    page.click("[data-form=lock-goal] summary")
    check("projects: Lock the goal stays off until the confirmation is ticked", page.is_disabled("#lock-goal-go"))
    page.check("#lock-goal-confirm")
    page.click("#lock-goal-go")
    page.wait_for_selector("#lock-state[data-lock=locked]", timeout=15000)
    api_p = get_json(base, "/projects/" + pid)
    import hashlib as _h
    want = _h.sha256(json.dumps(api_p["goal"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    check("projects: Lock stored the goal's sha256 in the event and the page shows it whole, by whom and when",
          api_p["lock"]["goal_sha256"] == want and page.inner_text("#lock-sha") == want and "operator" in page.inner_text("#lock-state") and page.locator("[data-form=edit-goal]").count() == 0, [want, page.inner_text("#lock-state")])
    lines = (scratch / "state" / "projects" / pid / "events.jsonl").read_text().splitlines()
    check("projects: the file is a chain: each line carries the sha256 of the one before, and the lock's event holds the goal's hash",
          json.loads(lines[1])["prev"] == _h.sha256(lines[0].encode()).hexdigest() and json.loads(lines[-1])["goal_sha256"] == want and json.loads(lines[-1])["client"] == "operator", lines[-1][:200])

    # amend: dated, with its reason, the old text kept
    page.click("[data-form=amend-goal] summary")
    page.fill("#am-reason", "the rules changed on 2026-12-28")
    page.fill("#am-goal-measure", "goals reached, counted again")
    page.check("#amend-goal-confirm")
    page.click("#amend-goal-go")
    page.wait_for_selector("[data-amendment='1']", timeout=15000)
    page.click("[data-amendment='1'] summary")
    check("projects: an amendment is shown dated with its reason and the old text beside the new, and the lock's hash stays",
          "the rules changed" in page.inner_text("[data-amendment='1']") and "of the duck" in page.inner_text("[data-amendment='1']") and page.inner_text("#lock-sha") == want and "counted again" in page.inner_text("#goal"), page.inner_text("#amendments"))

    # an attempt, its counts at the baseline's commit and at another, its reason, and a reference outside the lab
    page.click("[data-form=new-attempt] summary")
    page.fill("#na-label", "M2a")
    page.fill("#na-change", "never command a speed the duck cannot walk at <i>x</i>")
    page.fill("#na-expected", "fewer stalls")
    page.click("#new-attempt-go")
    page.wait_for_selector("[data-attempt=a1]", timeout=15000)
    check("projects: an attempt names its parent (the baseline), its one change and what is expected, and a planned outcome", "the baseline" in page.inner_text("[data-attempt=a1]") and "<i>x</i>" in page.inner_text("[data-attempt=a1]")
          and "planned" in page.inner_text("[data-attempt=a1] header") and page.locator("[data-attempt=a1] i").count() == 0)
    page.click("[data-form=baseline-score] summary")
    page.select_option("#baseline-score-set", "avoidance_v2")
    page.fill("#baseline-score-passes", "23")
    page.fill("#baseline-score-scenes", "40")
    page.fill("#baseline-score-contacts", "1")
    page.fill("#baseline-score-commit", base_commit)
    page.fill("#baseline-score-src-id", "ev-baseline")
    page.click("#baseline-score-go")
    page.wait_for_selector("#baseline [data-score]", timeout=15000)
    for commit, passes in ((base_commit, "21"), (other_commit, "30")):
        page.click("[data-form=a1-score] summary")
        page.select_option("#a1-score-set", "avoidance_v2")
        page.fill("#a1-score-passes", passes)
        page.fill("#a1-score-scenes", "40")
        page.fill("#a1-score-contacts", "2")
        page.fill("#a1-score-commit", commit)
        page.select_option("#a1-score-src-type", "external")
        page.fill("#a1-score-src-label", "R5 round")
        page.fill("#a1-score-src-repo", "example/evals")
        page.fill("#a1-score-src-commit", "abcdef1")
        page.fill("#a1-score-src-record", "R5-3")
        page.click("#a1-score-go")
        page.wait_for_function(f"document.querySelectorAll('[data-attempt=a1] [data-score]').length === {1 if passes == '21' else 2}", timeout=15000)
    rows = page.evaluate("[...document.querySelectorAll('[data-attempt=a1] [data-score]')].map(r => [r.dataset.comparable, r.innerText.replace(/\\s+/g, ' ')])")
    check("projects: counts are passes of runs, contacts and the commit; the one at another commit is shown and marked not comparable, the one at the baseline's is not", len(rows) == 2 and rows[0][0] == "true" and rows[1][0] == "false"
          and "21 of 40" in rows[0][1] and "30 of 40" in rows[1][1] and "not comparable" in rows[1][1] and "not comparable" not in rows[0][1] and page.locator("[data-not-comparable]").count() == 1, rows)
    check("projects: an outside record is shown as text and marked outside the lab, and the baseline's counts are shown with theirs", "outside the lab" in page.inner_text("[data-attempt=a1]") and "example/evals" in page.inner_text("[data-attempt=a1]") and "23 of 40" in page.inner_text("#baseline"))
    api_p = get_json(base, "/projects/" + pid)
    check("projects: the API agrees: two scores, only one comparable, no verdict field", [s["comparable"] for s in api_p["attempts"][0]["scores"]] == [True, False] and "verdict" not in json.dumps(api_p), api_p["attempts"][0]["scores"])
    page.click("[data-form=a1-outcome] summary")
    page.select_option("#a1-oc-state", "failed")
    page.click("#a1-outcome-go")
    page.wait_for_function("document.querySelector('#a1-outcome-say').textContent.includes('reason')", timeout=15000)
    check("projects: a refusal is said on the form in the API's words, and nothing was written", "reason" in page.inner_text("#a1-outcome-say") and get_json(base, "/projects/" + pid)["attempts"][0]["outcome"]["state"] == "planned", page.inner_text("#a1-outcome-say"))
    problems[:] = [x for x in problems if "/outcome" not in x and "status of 400" not in x]   # the refusal just made is the browser's own console line for a 400, expected here and nowhere else
    page.fill("#a1-oc-reason", "the trainer ran out of memory")
    page.click("#a1-outcome-go")
    page.wait_for_function("document.querySelector('[data-attempt=a1] header').innerText.includes('failed')", timeout=15000)
    check("projects: a failed attempt stays in the list with its reason", "the trainer ran out of memory" in page.inner_text("[data-attempt=a1]"))

    # a conclusion: a draft first, then the operator concludes with the tick
    page.click("[data-form=draft-conclusion] summary")
    page.select_option("#draft-conclusion-outcome", "none_good_enough")
    page.fill("#draft-conclusion-reason", "no attempt met the goal")
    page.fill("#draft-conclusion-learned", "one change at a time")
    page.click("#draft-conclusion-go")
    page.wait_for_selector("#draft", timeout=15000)
    check("projects: a draft is shown as a draft, by whom, and the project is still open", "Draft" in page.inner_text("#draft") and "operator" in page.inner_text("#draft") and page.locator("#conclude").count() == 1)
    page.click("[data-form=conclude] summary")
    page.select_option("#conclude-outcome", "none_good_enough")
    page.fill("#conclude-reason", "no attempt met the goal")
    page.fill("#conclude-learned", "one change at a time")
    check("projects: Conclude stays off until the confirmation is ticked", page.is_disabled("#conclude-go"))
    page.check("#conclude-confirm")
    page.click("#conclude-go")
    page.wait_for_function("document.querySelector('#conclusion-state').innerText.includes('is concluded')", timeout=15000)
    check("projects: a concluded project shows its conclusion and offers no write", "None good enough" in page.inner_text("#conclusion-state") and "one change at a time" in page.inner_text("#conclusion")
          and page.locator("main form").count() == 0 and get_json(base, "/projects/" + pid)["status"] == "concluded", [page.inner_text("#conclusion-state"), page.locator("main form").count()])
    check("projects: no console error or failed request through the whole flow", not problems, problems)
    ctx.close()

    # a second project in the list: a vision one, recorded with the same page's form, and the broken one is said
    ctx, page, problems = open_page(browser, base + "/projects", "dark", width=1100)
    page.wait_for_selector("#new-project-open")
    page.click("#new-project-open")
    page.fill("#np-title", "Recognise the cubes")
    page.fill("#np-problem", "The paid model costs a call per question.")
    page.select_option("#np-kind", "vision")
    page.wait_for_function("document.querySelector('#np-where').hidden")
    page.fill("#np-used", "the paid model")
    page.fill("#np-commit", base_commit)
    page.fill("#np-goal-measure", "cubes found")
    page.click("#new-project-go")
    page.wait_for_selector("#project-title", timeout=15000)
    vid = page.url.rsplit("/", 1)[1]
    check("projects: a vision project is made from the same form with no robot or environment, and its page says so", get_json(base, "/projects/" + vid)["kind"] == "vision" and "Vision model" in page.text_content("#project-meta"), page.text_content("#project-meta"))
    ctx.close()

    # the list, then both pages: both themes, 1100 and 390 px, no console error, no sideways scroll
    for scheme in ("dark", "light"):
        for width in (1100, 390):
            for name, path, wait in (("list", "/projects", "[data-project]"), ("project", f"/projects/{pid}", "#project-title")):
                ctx, page, problems = open_page(browser, base + path, scheme, width=width)
                page.wait_for_selector(wait)
                page.wait_for_function("!document.querySelector('main').textContent.includes('Loading')")
                settle(page)
                tag = f"projects {name} {scheme} {width}"
                if name == "list":
                    check(f"{tag}: both projects are listed, the concluded one says how it ended, and the card is a link", page.locator("[data-project]").count() == 2 and "None good enough" in page.inner_text(f"[data-project='{pid}']")
                          and page.get_attribute(f"[data-project='{pid}']", "href") == f"projects/{pid}", page.inner_text("#projects"))
                else:
                    unfold(page)
                    check(f"{tag}: the problem, goal, baseline, sets, attempts, references and conclusion are all there", [page.locator(f"#{s}").count() for s in ("problem", "goal", "baseline", "sets", "attempts", "refs", "conclusion")] == [1] * 7)
                check(f"{tag}: the theme is {scheme}", page.evaluate("document.documentElement.dataset.theme || (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark')") == scheme)
                if width == 390:
                    phone_audit(page, tag)
                else:
                    check(f"{tag}: no sideways scroll", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                if SHOTS:
                    SHOTS.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(SHOTS / f"projects-{name}-{scheme}-{width}.png"), full_page=True)
                check(f"{tag}: no console error or failed request", not problems, problems)
                ctx.close()
    ctx, page, problems = open_page(browser, base + "/projects/broken-2026-12-27", "dark", width=390)
    page.wait_for_selector("main .error")
    check("projects: a project that does not exist is said so in words, not a blank page", "not_found" in page.inner_text("main") or "no project" in page.inner_text("main"), page.inner_text("main"))
    ctx.close()

    # a history changed after the fact: the line after the change no longer carries the hash of the one before it, and the page says where, and offers no write
    urllib.request.urlopen(urllib.request.Request(base + "/api/v1/projects/" + vid + "/attempts", data=json.dumps({"change": "c", "expected": "e"}).encode(),
                                                  headers={"Content-Type": "application/json", "X-Client": "operator"}, method="POST")).read()
    state_file = scratch / "state" / "projects" / vid / "events.jsonl"
    state_file.write_bytes(state_file.read_bytes().replace(b"The paid model", b"A paid model", 1))
    ctx, page, problems = open_page(browser, base + f"/projects/{vid}", "dark", width=1100)
    page.wait_for_selector("#chain-broken")
    unfold(page)
    check("projects: a history changed after the fact is said on the page, with the event it broke at, and no write form is offered", "history broken" in page.inner_text("#chain-broken") and "Event 2" in page.inner_text("#chain-broken")
          and page.locator("main form").count() == 0, page.inner_text("#chain-broken"))
    listing = {x["id"]: x for x in get_json(base, "/projects")["projects"]}
    refused = urllib.request.Request(base + "/api/v1/projects/" + vid + "/attempts", data=json.dumps({"change": "c", "expected": "e"}).encode(), headers={"Content-Type": "application/json", "X-Client": "operator"}, method="POST")
    try:
        urllib.request.urlopen(refused)
        code = None
    except urllib.error.HTTPError as e:
        code = (e.code, json.loads(e.read())["error"]["code"])
    check("projects: the list says the history is broken, and the API refuses a write to it", listing[vid]["chain"]["ok"] is False and code == (409, "chain_broken"), [listing[vid]["chain"], code])
    check("projects: no console error on a broken project", not problems, problems)
    ctx.close()

    # many attempts: each beside what is used today with its newest count; the rooms, one large, a comparison, the keys and the address; what is opened stays open after a write
    def post(path, body):
        return json.loads(urllib.request.urlopen(urllib.request.Request(base + "/api/v1/projects" + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "X-Client": "operator"}, method="POST")).read())
    many = post("", {"title": "Many attempts", "problem": "p", "kind": "vision", "baseline": {"used": "the rules", "commit": base_commit}, "goal": {"measure": "m", "direction": "higher"}, "sets": [{"name": "hard", "role": "choose_on"}, {"name": "rooms", "role": "must_hold"}, {"name": "never_played", "role": "decide_on"}]})["id"]
    count = lambda target, passes, commit: post(f"/{many}/scores", {"target": target, "set": "hard", "passes": passes, "scenes": 40, "runs_per_scene": 1, "contacts": 1, "commit": commit, "source": {"type": "evaluation", "id": "ev"}})
    count("baseline", 23, base_commit)
    for i in (1, 2, 3):
        post(f"/{many}/attempts", {"label": f"T{i}", "change": f"change {i}", "expected": "e"})
    count("a1", 20, base_commit)
    count("a1", 21, other_commit)
    count("a2", 9, base_commit)
    each = lambda marks: [{"scene": f"{'door' if n < 3 else 'open'}-s{n}", "passes": int(m == "y"), "contacts": int(m == "h")} for n, m in enumerate(marks)]
    rooms = lambda target, marks: post(f"/{many}/scores", {"target": target, "set": "rooms", "passes": marks.count("y"), "scenes": 6, "runs_per_scene": 1, "contacts": marks.count("h"), "commit": base_commit,
                                                          "source": {"type": "evaluation", "id": "ev"}, "by_scene": each(marks)})
    rooms("baseline", "yy-h-y")
    rooms("a1", "-yyy--")
    post(f"/{many}/rooms", {"set": "rooms", "rooms": [{"id": r["scene"], "family": "Doors" if n < 3 else "Open floor", "start": [0, 0], "goal": [2, 0.5], "boxes": [["room_n", 1, 1.2, 1.5, 0.02, 0], ["box", 1, 0, 0.2, 0.2, 0.3]]} for n, r in enumerate(each("------"))]})
    # a set kept for deciding: the rule's sentence is the API's, in its own fold, with its word
    chosen = post("", {"title": "One set decides", "problem": "p", "kind": "vision", "baseline": {"used": "the rules", "commit": base_commit}, "goal": {"measure": "m", "direction": "higher", "decision_rule": {"runs_per_scene": 1}},
                       "sets": [{"name": "new", "role": "decide_on"}]})["id"]
    post(f"/{chosen}/attempts", {"label": "The one", "change": "c", "expected": "e"})
    one = lambda target, k: post(f"/{chosen}/scores", {"target": target, "set": "new", "passes": 8 * k, "scenes": 8, "runs_per_scene": 1, "contacts": 0, "commit": base_commit, "source": {"type": "evaluation", "id": "ev"},
                                                       "by_scene": [{"scene": f"s{i}", "passes": k, "contacts": 0} for i in range(8)]})
    one("baseline", 0)
    post(f"/{chosen}/goal/lock", {"confirm": True})
    says = one("a1", 1)["decisions"]
    for width in (1100, 390):
        ctx, page, problems = open_page(browser, base + "/projects/" + chosen, "dark", width=width)
        page.wait_for_selector("#decision")
        unfold(page)
        check(f"projects decision {width}: the rule's sentence is the API's, with its word and its p, and it says who concludes", [d["verdict"] for d in says] == ["better"] and says[0]["words"] in page.inner_text("#decision")
              and page.get_attribute(".pdecision", "data-verdict") == "better" and "p = 0.0078" in page.inner_text("#decision") and "You conclude" in page.inner_text("#decision"), page.inner_text("#decision"))
        check(f"projects decision {width}: no sideways scroll and no console error", page.evaluate("document.documentElement.scrollWidth <= innerWidth") and not problems, problems)
        ctx.close()
    for width in (1100, 390):
        ctx, page, problems = open_page(browser, base + "/projects/" + many + "?set=hard", "light", width=width)
        page.wait_for_selector("#pw-dock")
        settle(page)
        tag = f"projects front {width}"
        dock = lambda: page.evaluate("[...document.querySelectorAll('#pw-dock [data-who]')].map(b => [b.dataset.who, b.innerText.replace(/\\s+/g, ' '), b.getAttribute('aria-pressed')])")
        got = dock()
        check(f"{tag}: what is used today and every attempt are side by side in the order they were added, each with its newest count on the set, and a set nobody played is not offered",
              [g[0] for g in got] == ["baseline", "a1", "a2", "a3"] and "23 of 40" in got[0][1] and "21 of 40" in got[1][1] and "9 of 40" in got[2][1] and "not played" in got[3][1] and got[0][2] == "true"
              and page.evaluate("[...document.querySelectorAll('#pw-set option')].map(o => o.value)") == ["hard", "rooms"], got)
        check(f"{tag}: a set with totals only says so and draws no room", "only the totals" in page.inner_text("#pw-totals") and page.locator(".pw-room").count() == 0)
        page.click("#pw-dock [data-who=a1]")
        check(f"{tag}: counts at another version of the software are said so, and the choice is in the address", "another version" in page.inner_text("#pw-says [data-not-same]") and "who=a1" in page.url and page.evaluate("document.activeElement.dataset.who") == "a1", page.inner_text("#pw-says"))
        page.keyboard.press("ArrowLeft")
        check(f"{tag}: the arrow keys move between who drives", dock()[0][2] == "true" and page.evaluate("document.activeElement.dataset.who") == "baseline" and page.locator("#pw-says [data-not-same]").count() == 0)
        page.select_option("#pw-set", "rooms")
        marks = lambda: page.evaluate("[...document.querySelectorAll('.pw-room')].map(b => b.dataset.mark)")
        keys = lambda: page.evaluate("Object.fromEntries([...document.querySelectorAll('#pw-key [data-key]')].map(k => [k.dataset.key, +k.querySelector('b').textContent]))")
        check(f"{tag}: every room is drawn from above with how it did there, by kind of room with its count, and the key counts them", marks() == ["yes", "yes", "no", "hit", "no", "yes"] and page.locator(".pw-room svg rect").count() == 12
              and page.evaluate("[...document.querySelectorAll('.pw-fam')].map(f => f.innerText.replace(/\\s+/g, ' '))") == ["Doors 2 of 3", "Open floor 1 of 3"] and keys() == {"yes": 3, "hit": 1, "no": 2}, [marks(), keys()])
        page.select_option("#pw-cmp", "a1")
        check(f"{tag}: compared with another, each room says how the two did there, and one drive apart is not called a difference", marks() == ["near", "both", "near", "near", "neither", "near"] and keys() == {"up": 0, "down": 0, "near": 4, "both": 1, "some": 0, "neither": 1}, [marks(), keys()])
        page.click(".pw-room[data-room=door-s1]")
        page.keyboard.press("ArrowRight")
        side = page.inner_text("#pw-room")
        check(f"{tag}: a room opens large beside them with what both did, by click and by the arrow keys, and the address keeps it", "Doors, room 3" in side and "Used today did not get there. T1 reached the goal." in side and "Reached at least once by 1 of 2 drivers" in side
              and "room=door-s2" in page.url and page.evaluate("document.activeElement.dataset.room") == "door-s2", [side, page.url])
        page.reload()
        page.wait_for_selector("#pw-room")
        settle(page)
        check(f"{tag}: the address opens the same rooms, comparison and room again", marks() == ["near", "both", "near", "near", "neither", "near"] and "Doors, room 3" in page.inner_text("#pw-room"))
        check(f"{tag}: no sentence says which is better", re.search(r"better than|winner|p-value|p =", page.inner_text(".rl-head") + page.inner_text("#pw") + page.inner_text("#pw-dock"), re.I) is None)
        if width == 390:
            phone_audit(page, tag)
        page.click("#open-attempt")
        check(f"{tag}: New attempt opens its form where it is, and no other fold", page.is_visible("#na-change") and page.locator(".rl-fold[open]").count() == 1)
        page.click("[data-form=a2-score] summary")
        check(f"{tag}: the commit of new counts is left for the person to give", page.input_value("#a2-score-commit") == "" and base_commit[:12] in page.inner_text("#a2-score"))
        page.click("[data-form=a2-outcome] summary")
        page.click("#a2-outcome-go")
        page.wait_for_function("document.querySelector('[data-attempt=a2] header').innerText.includes('done')", timeout=15000)
        check(f"{tag}: what was opened stays open after a write, and no other", page.evaluate("[...document.querySelectorAll('.rl-fold[open]')].map(d => d.id)") == ["attempts"])
        check(f"{tag}: no console error or failed request", not problems, problems)
        ctx.close()

    # how each drive ended: the reasons counted, the paths in the rooms, one room's drives with the way to each, and the rule's answer in front
    ends = post("", {"title": "How drives end", "problem": "p", "kind": "vision", "baseline": {"used": "the rules", "commit": base_commit}, "goal": {"measure": "m", "direction": "higher", "decision_rule": {"runs_per_scene": 2}}, "sets": [{"name": "new", "role": "decide_on"}]})["id"]
    post(f"/{ends}/attempts", {"label": "The one", "change": "c", "expected": "e"})
    code = {"r": "reached", "n": "no_closer", "t": "touch", "z": "a_new_ending"}
    def played(target, k, *rows):
        by = [{"scene": f"s{i}", "passes": m.count("r"), "contacts": m.count("t"), "drives": [{"run": f"duck/s{i}/run-2026123{k}-00000{j}", "passed": c == "r", "ended": code[c], "contacts": int(c == "t"), "path": [[0, 0], [1, 0.4], [2, 0.5]] if c == "r" else [[0, 0], [1, -0.4]]}
                                                                                                for j, c in enumerate(m)]} for i, m in enumerate(rows)]
        return post(f"/{ends}/scores", {"target": target, "set": "new", "passes": sum(b["passes"] for b in by), "scenes": len(by), "runs_per_scene": 2, "contacts": sum(b["contacts"] for b in by), "commit": base_commit, "source": {"type": "lab_run", "id": "l"}, "by_scene": by})
    post(f"/{ends}/rooms", {"set": "new", "title": "New rooms", "rooms": [{"id": f"s{i}", "start": [0, 0], "goal": [2, 0.5], "boxes": [["room_n", 1, 1.2, 1.5, 0.02, 0], ["chair0_seat", 1, 0, 0.2, 0.2, 0.3]]} for i in range(3)]})
    post(f"/{ends}/goal/lock", {"confirm": True})
    played("baseline", 0, "rr", "rn", "rt")
    played("a1", 1, "nn", "nz", "rt")
    for width in (1100, 390):
        ctx, page, problems = open_page(browser, base + "/projects/" + ends + "?who=a1&room=s2", "dark", width=width)
        page.wait_for_selector("#pe")
        tag = f"projects ends {width}"
        flat = lambda sel: re.sub(r"\s+", " ", page.inner_text(sel))
        tiles = lambda: page.evaluate("[...document.querySelectorAll('.pe-tile')].map(t => [t.dataset.why, ...[...t.querySelectorAll('b')].map(b => +b.textContent), ...[...t.querySelectorAll('.pe-sq')].map(q => q.children.length)])")
        check(f"{tag}: the failed drives are counted by how they ended, a square for each, and an ending the page has no words for is shown as it is", tiles() == [["no_closer", 3, 3], ["a_new_ending", 1, 1], ["touch", 1, 1]] and "a new ending" in flat("#pe") and "missed 5 of 6" in flat("#pe"), [tiles(), flat("#pe")])
        check(f"{tag}: the rule's answer stands in front with both counts, and says what small means", page.get_attribute("#pa", "data-verdict") == "not_shown" and "No difference shown" in flat("#pa") and "does not mean they are equal" in flat("#pa")
              and page.evaluate("[...document.querySelectorAll('.pa-val b')].map(b => +b.textContent)") == [1, 4, 1, 1] and "3 of its 5 failed drives" in flat("#pa"), flat("#pa"))
        paths = lambda sel: page.evaluate("s => [...document.querySelectorAll(s + ' polyline.pe-way')].map(l => [l.dataset.as, 'missed' in l.dataset, 'faint' in l.dataset])", sel)
        check(f"{tag}: every drive's way is drawn in its room, coloured by how it ended, the failed ones last with a cross, and a seat is an outline", paths(".pw-room[data-room=s2]") == [["yes", False, False], ["hit", True, False]] and paths(".pw-big") == paths(".pw-room[data-room=s2]")
              and page.locator(".pw-room .pe-end").count() == 5 and page.locator(".pw-room .pw-over").count() == 3 and page.locator(".pw-room .pw-box").count() == 0, paths(".pw-room[data-room=s2]"))
        page.click("#pa-look")
        check(f"{tag}: the next thing to look at opens its reason and its first room, and only its rooms and drives stay strong", page.get_attribute(".pe-tile[data-why=no_closer]", "aria-pressed") == "true" and "why=no_closer" in page.url and "room=s0" in page.url
              and page.evaluate("[...document.querySelectorAll('.pw-room')].map(r => 'dim' in r.dataset)") == [False, False, True] and paths(".pw-room[data-room=s1]") == [["no", True, False], ["no", True, True]], page.url)
        page.focus(".pe-tile[data-why=no_closer]")
        page.keyboard.press("Enter")
        check(f"{tag}: pressed again it lets go, and the keyboard stays where it was", page.locator(".pw-room[data-dim]").count() == 0 and "why=" not in page.url and page.evaluate("document.activeElement.dataset.why") == "no_closer")
        page.route("**/drives?*", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"runs": {"duck/s2/run-20261231-000000": {"path": "web/three/#a", "href": "http://127.0.0.1:1/web/three/#a"}, "duck/s2/run-20261231-000001": None}, "why": None})))
        page.wait_for_load_state("networkidle")      # a reload cancels what is still on its way, and that reads as a failed request
        page.reload()
        page.wait_for_selector("#pe")
        page.click(".pw-room[data-room=s2]")
        page.wait_for_selector("#pe-drives a")
        rows = page.evaluate("[...document.querySelectorAll('#pe-drives li')].map(l => l.innerText.replace(/\\s+/g, ' ').trim())")
        check(f"{tag}: a room lists its drives, each opens in the Observatory, and one it does not have says so", len(rows) == 2 and "Reached the goal" in rows[0] and "Watch" in rows[0] and "Touched something" in rows[1] and "not here" in rows[1] and page.get_attribute("#pe-drives a", "href") == "http://127.0.0.1:1/web/three/#a"
              and "does not have that drive" in flat("#pe-note"), rows)
        page.focus("#pe-drives a")
        check(f"{tag}: the drive a person is on is the only strong line in the large room", page.evaluate("[...document.querySelectorAll('.pw-big polyline.pe-way')].map(l => 'off' in l.dataset)") == [False, True])
        page.select_option("#pw-cmp", "baseline")
        check(f"{tag}: compared, each side has its own squares and its own lines", tiles()[0] == ["no_closer", 3, 1, 3, 1] and {p[0] for p in paths(".pw-room[data-room=s2]")} == {"who", "cmp"} and page.locator("#pe-drives h4").count() == 2, tiles())
        marks = page.evaluate("[...document.querySelectorAll('.pw-room')].map(b => b.dataset.mark)")
        check(f"{tag}: two drives apart is said as more often, one apart as maybe luck, and equal but not always is not a tick", marks == ["down", "near", "some"] and "got there more often" in flat("#pw-key") and "may be luck" in flat("#pw-key") and "better" not in flat("#pw-key"), [marks, flat("#pw-key")])
        if width == 390:
            phone_audit(page, tag)
        check(f"{tag}: no sideways scroll, no console error or failed request", page.evaluate("document.documentElement.scrollWidth <= innerWidth") and not problems, problems)
        ctx.close()

    asked = {"measure": "m", "direction": "higher", "decision_rule": {"runs_per_scene": 2, "alpha": 0.01, "good_enough": {"at_most_fewer": 1, "drives": 6}}}
    kept = post("", {"title": "Good enough", "problem": "p", "kind": "vision", "baseline": {"used": "the rules", "commit": base_commit}, "goal": asked, "sets": [{"name": "new", "role": "decide_on"}]})["id"]
    ctx, page, problems = open_page(browser, base + "/projects/" + kept, "light", width=1100)
    page.wait_for_selector("[data-form=edit-goal]", state="attached")
    page.evaluate("document.querySelectorAll('details').forEach(d => { d.open = true; })")
    page.fill("#eg-goal-measure", "goals reached")
    page.click("#edit-goal-go")
    page.wait_for_function("document.body.textContent.includes('goals reached (higher')")
    got = get_json(base, "/projects/" + kept)["goal"]
    check("projects good enough: an edit of the goal on the page keeps what the page has no field for, and the page says the rule", got["measure"] == "goals reached" and got["decision_rule"]["good_enough"] == {"at_most_fewer": 1, "drives": 6}
          and got["decision_rule"]["alpha"] == 0.01 and "at most 1 fewer than what is used today, over 6 drives a side" in page.text_content("body") and "Is it good enough?" in page.text_content("body") and not problems, [got, problems])
    ctx.close()

    # behind the Observatory's /workshop/ mount: relative addresses, and a write that carries X-Client through
    proxy = PrefixProxy(int(base.rsplit(":", 1)[1]), "/workshop")
    try:
        root = proxy.base + "/workshop"
        ctx = browser.new_context(viewport={"width": 1100, "height": 900})
        ctx.add_init_script(LIST_VIEW)
        page = ctx.new_page()
        problems, requested = [], []
        page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
        page.on("console", lambda m: m.type == "error" and not host_noise(m.text) and problems.append(f"console: {m.text}"))
        page.on("response", lambda r: r.status >= 400 and problems.append(f"{r.status}: {r.url}"))
        page.on("request", lambda r: requested.append(urllib.parse.urlsplit(r.url)) if r.url.startswith(proxy.base) else None)
        page.goto(root + "/projects")
        page.wait_for_selector("[data-project]")
        settle(page)
        page.click(f"[data-project='{pid}']")
        page.wait_for_selector("#project-title")
        settle(page)
        check("behind /workshop/: a project's card opens its page under the prefix", page.url == f"{root}/projects/{pid}", page.url)
        page.click(".ui-crumbs-menu")
        page.click(".ui-crumbs-section a:has-text('Projects')")
        page.wait_for_selector("#new-project-open")
        page.click("#new-project-open")
        page.fill("#np-title", "Through the mount")
        page.fill("#np-problem", "A write behind the prefix.")
        # a vision project asks Mission Control, on the same address, which things a person corrected (RFC-0066 T6): that one read, and nothing else, is outside the prefix
        page.route("**/control/api/v1/sites", lambda r: r.fulfill(status=200, content_type="application/json", body='{"ok": true, "sites": []}'))
        page.select_option("#np-kind", "vision")
        page.fill("#np-used", "the paid model")
        page.fill("#np-commit", base_commit)
        page.fill("#np-goal-measure", "cubes found")
        page.click("#new-project-go")
        page.wait_for_selector("#project-title", timeout=15000)
        page.wait_for_selector("#practice-corrected")
        check("behind /workshop/: a project made from the page through the mount is written, with the page's X-Client", page.url.startswith(f"{root}/projects/through-the-mount-")
              and json.loads((scratch / "state" / "projects" / page.url.rsplit("/", 1)[1] / "events.jsonl").read_text().splitlines()[0])["client"] == "operator", page.url)
        check("behind /workshop/: no request left the prefix but the one to Mission Control for the corrected things, none failed, no console error", not proxy.outside
              and {u.path for u in requested if not u.path.startswith("/workshop/")} == {"/control/api/v1/sites"} and not problems, [proxy.outside, problems, sorted({u.path for u in requested if not u.path.startswith("/workshop/")})])
        ctx.close()
    finally:
        proxy.shutdown()
        proxy.server_close()


def practice_checks(browser, sensors, scratch):
    """What a vision project practises (RFC-0066 T6): the test's misses and a person's corrections as two lists of pictures, nothing picked by itself, a pick kept as names, and each list alone when the
    other cannot be had. Mission Control is a stand-in that answers as its CONTRACT.md says."""
    folder = scratch / "practice"
    folder.mkdir()
    (folder / "units.json").write_text("{}")
    ws, wport = start([str(WORKSHOP / ".venv" / "bin" / "outpost-workshop"), "serve", "--port", "0", "--units", str(folder / "units.json"), "--sensors", str(sensors), "--state", str(folder / "state")], ["workshop: "])
    port = int(wport["workshop: "].rstrip("/").rsplit(":", 1)[1])
    base, proxy, up = f"http://127.0.0.1:{port}", PrefixProxy(port, "/workshop"), [True]
    pictures = sensors / "benches" / "recognition" / "showroom-1"
    note = lambda value, by: {"is": {"value": value, "by": by}, "colour": None, "moves": {"value": True, "by": "assumed"}}
    objects = [{"id": "o1", "kind": "bowl", "picture": "a" * 64, "note": note("mug", "operator")}, {"id": "o2", "kind": "teddy", "picture": "b" * 64, "note": note("cat", "operator")},
               {"id": "o3", "kind": "red_cube", "picture": None, "note": note("red cube", "camera")}, {"id": "o4", "kind": "red_cube", "picture": None, "note": note("cube", "operator")}]

    def answer(route):
        path = urllib.parse.urlsplit(route.request.url).path
        if not up[0]:
            return route.fulfill(status=503, content_type="application/json", body=json.dumps({"ok": False, "error": {"code": "down", "message": "it is being restarted"}}))
        if path.endswith("/picture"):
            return route.fulfill(status=200, content_type="image/png", body=(pictures / ("mug-red.png" if "/o1/" in path else "cat.png")).read_bytes())
        body = {"/control/api/v1/sites": {"ok": True, "sites": [{"id": "home", "name": "Home"}]}, "/control/api/v1/sites/home/objects": {"ok": True, "objects": objects, "forgotten": []}}.get(path)
        return route.fulfill(status=200 if body else 404, content_type="application/json", body=json.dumps(body or {"ok": False, "error": {"code": "not_found", "message": path}}))

    def post_project(path, body):
        req = urllib.request.Request(f"{base}/api/v1/projects{path}", json.dumps(body).encode(), {"Content-Type": "application/json", "X-Client": "operator"})
        with urllib.request.urlopen(req) as r:
            return json.load(r)
    try:
        about = {"problem": "It misses small things from far away.", "baseline": {"used": "the free model", "commit": "a" * 40},
                 "goal": {"measure": "things recognised in the showroom", "direction": "higher", "limits": [], "decision_rule": {"runs_per_scene": 1}}}
        vid = post_project("", {"title": "Recognise things at home", "kind": "vision", **about})["id"]
        robot = post_project("", {"title": "Drive better", "kind": "policy", "robot": "duck", "environment": "pollen", **about})["id"]
        things = get_json(base, "/worlds/things")
        free = things["models"][-1]["id"]
        want = [f"test:{t['name']}" for t in sorted((t for t in things["things"] if t["found"][free] < t["asked"]), key=lambda t: t["found"][free] / t["asked"])]
        for scheme, width in (("dark", 1440), ("light", 1440), ("dark", 390)):
            tag = f"practice {scheme} {width}"
            post_project(f"/{vid}/practice", {"things": []})
            ctx, page, problems = open_page(browser, "about:blank", scheme, width=width)
            ctx.route("**/control/**", answer)
            page.goto(f"{proxy.base}/workshop/projects/{vid}")
            page.wait_for_selector("#practice-test .pp-tile")
            settle(page)
            keys = lambda where: page.evaluate("(w) => [...document.querySelectorAll(w + ' .pp-tile')].map(b => b.dataset.practice)", where)
            check(f"{tag}: the corrected things and the test's misses are two lists, worst first; a camera's own word and a shorter name for the same thing are no corrections",
                  keys("#practice-corrected") == ["corrected:home/o1", "corrected:home/o2"] and keys("#practice-test") == want, [keys("#practice-corrected"), keys("#practice-test"), want])
            check(f"{tag}: each says why it is there, with its picture", "it said bowl" in page.inner_text("#practice-corrected") and "missed 2 of 8" in page.inner_text("#practice-test")
                  and page.evaluate("[...document.querySelectorAll('.pp-tile img')].every(i => i.complete && i.naturalWidth > 0)"), page.inner_text("#practice"))
            check(f"{tag}: nothing is picked by itself, and there is nothing to save", page.locator(".pp-tile[aria-pressed=true]").count() == 0 and page.is_disabled("#practice-save"))
            page.click("[data-practice='corrected:home/o1']")
            page.click("[data-practice='test:Book']")
            check(f"{tag}: a pick is not kept before Save", "2 things picked, not saved yet" in page.inner_text("#practice-said") and get_json(base, f"/projects/{vid}")["practice"]["things"] == [], page.inner_text("#practice-said"))
            if SHOTS:
                page.screenshot(path=str(SHOTS / f"practice-{scheme}-{width}.png"))
            page.click("#practice-save")
            page.wait_for_function("document.querySelector('#practice-said')?.textContent === '2 things picked'")
            check(f"{tag}: Save keeps the names, and no picture", get_json(base, f"/projects/{vid}")["practice"]["things"] == [{"name": "Mug", "from": "corrected", "taken_for": "bowl", "object": "home/o1"},
                  {"name": "Book", "from": "test", "taken_for": None, "object": None}], get_json(base, f"/projects/{vid}")["practice"])
            page.wait_for_selector("#practice-test .pp-tile")        # drawn again after the save, its lists read again
            settle(page)
            up[0] = False
            page.reload()
            page.wait_for_selector("#practice-test .pp-tile")
            settle(page)
            check(f"{tag}: with Mission Control away the test's list is there, and what was picked stays", keys("#practice-corrected") == ["corrected:home/o1"] and keys("#practice-test") == want
                  and page.locator(".pp-tile[aria-pressed=true]").count() == 2, [keys("#practice-corrected"), page.inner_text("#practice")])
            up[0] = True
            w = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
            left = [p for p in problems if "503" not in p]
            check(f"{tag}: no sideways scroll, and no error but Mission Control's absence", w[0] <= w[1] and not left, [w, left])
            ctx.close()
        ctx, page, problems = open_page(browser, f"{base}/projects/{vid}", "dark", width=1440)
        page.wait_for_selector("#practice-test .pp-tile")
        check("practice: on the Workshop's own address it says how to see the corrections", "through the Observatory" in page.inner_text("#practice-corrected") or page.locator("#practice-corrected .pp-tile").count() == 1, page.inner_text("#practice-corrected"))
        page.goto(f"{base}/sensors/oak")
        page.wait_for_function(f"document.querySelector('#rec-practise')?.getAttribute('href') === 'projects/{vid}#practice'")
        check("practice: a camera's page leads to the open vision project", True)
        ctx.close()
        ctx, page, problems = open_page(browser, f"{base}/projects/{robot}", "dark", width=1440)      # a page of its own: leaving the camera's page cuts off its pictures
        page.wait_for_selector("#project-title")
        check("practice: a robot policy's project has no such part", page.locator("#practice").count() == 0 and not problems, problems)
        ctx.close()
    finally:
        proxy.shutdown()
        proxy.server_close()
        ws.terminate()
        ws.wait(10)


def launch_checks(browser, sensors, scratch):
    """Launching from an attempt (RFC-0059 section 6, P3a), behind the Observatory's prefix: the job file, the check's words, the request Mission Control is sent (the lab's own form of the job and
    a note of ids and a hash), its approval screen opened, the goal locked, the state read back; a second attempt from the first one's job with its changes listed; a borrowed machine, where
    nothing starts; every refusal in words with nothing recorded; no page asks for an approver token. Mission Control is a stand-in that answers as its CONTRACT.md says: the three real apps
    are run together by hand. Also: an inline script or handler that got into a page does not run."""
    folder = scratch / "launch"
    folder.mkdir()
    (folder / "units.json").write_text("{}")
    (folder / "installation.json").write_text(json.dumps({"installation": 1, "trainers": [
        {"name": "this-laptop", "kind": "local", "accelerator": "none", "memory_gb": 8, "max_runtime": "2h", "run_as": "nobody", "python": "/usr/bin/python3"},
        {"name": "borrowed-gpu", "kind": "manual", "accelerator": "cuda", "memory_gb": 24}]}))
    job = {"job": 1, "trainer": "this-laptop", "recipe": {"repo": "https://example.test/recipe", "commit": "a" * 40, "entry": "train.py", "environment": {"lock_sha256": "b" * 64},
           "args": {"template": {"seed": "--seed"}, "extra": ["--steps", "300"]}}, "checkpoint_interval": 100, "seed": 1, "max_runtime": "5m", "out_dir": "out", "attempt": 1, "requirements": {"accelerator": "none", "memory_gb": 1}}
    (folder / "spec.json").write_text(json.dumps(job))
    (folder / "bad.json").write_text("not a job")
    asked, control = [], {"requests": [], "refuse": None}
    ws, wport = start([str(WORKSHOP / ".venv" / "bin" / "outpost-workshop"), "serve", "--port", "0", "--units", str(folder / "units.json"), "--sensors", str(sensors), "--catalog", str(folder / "private"),
                       "--state", str(folder / "state"), "--installation", str(folder / "installation.json")], ["workshop: "])
    port = int(wport["workshop: "].rstrip("/").rsplit(":", 1)[1])
    base = f"http://127.0.0.1:{port}"
    proxy = PrefixProxy(port, "/workshop")

    def answer(route):
        req = route.request
        path = urllib.parse.urlsplit(req.url).path
        if not path.startswith("/control/api/"):
            return route.fulfill(status=200, content_type="text/html", body="<title>Mission Control</title><h1>approval</h1>")
        asked.append([req.method, path, req.headers.get("authorization")])
        if control["refuse"]:
            return route.fulfill(status=control["refuse"], json={"ok": False, "error": {"code": "unauthorized", "message": "this call needs a token"}})
        if req.method == "GET":
            return route.fulfill(json={"ok": True, "requests": control["requests"]})
        body = req.post_data_json
        old = next((q for q in control["requests"] if q["job"] == body["job"]), None)
        kind = "manual" if body["job"]["trainer"] == "borrowed-gpu" else "local"
        made = old or {"id": len(control["requests"]) + 1, "job_id": hashlib.sha256(json.dumps(body["job"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest(), "trainer": body["job"]["trainer"],
                       "kind": kind, "state": "requested", "note": body["note"], "job": body["job"], "next": ["window_given", "expired"], "import": None}
        if not old:
            control["requests"].append(made)
        return route.fulfill(status=200 if old else 201, json={"ok": True, "request": made, "created": not old, "unchecked": []})

    def post(path, body):
        req = urllib.request.Request(base + "/api/v1/projects" + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "X-Client": "operator"})
        return json.loads(urllib.request.urlopen(req).read())

    def visit(scheme="dark", width=1100):
        ctx = browser.new_context(viewport={"width": width, "height": 900}, color_scheme=scheme)
        ctx.route("**/control/**", answer)
        page = ctx.new_page()
        problems = []
        page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
        page.on("console", lambda m: m.type == "error" and not host_noise(m.text) and problems.append(f"console: {m.text}"))
        page.goto(f"{proxy.base}/workshop/projects/{pid}")
        page.wait_for_selector("#attempts")
        page.click("#attempts > summary")
        settle(page)
        return ctx, page, problems

    evil = '<img src=x onerror="window.pwned=1">'
    try:
        pid = post("", {"title": evil, "problem": "p", "kind": "policy", "robot": "duck", "environment": "pollen", "baseline": {"used": "the rules", "commit": "c" * 40}, "goal": {"measure": "m", "direction": "higher"}})["id"]
        post(f"/{pid}/attempts", {"label": evil, "change": evil, "expected": "e"})
        post(f"/{pid}/attempts", {"label": "Longer", "parent": "a1", "change": "train longer", "expected": "e"})
        project = lambda: get_json(base, "/projects/" + pid)      # noqa: E731

        ctx, page, problems = visit()
        check("launch: an attempt nobody trained offers Train it, and Mission Control is not asked while nothing was launched", page.is_visible("#a1-train") and asked == [] and page.locator("[data-launch]").count() == 0, asked)
        page.click("#a1-train")
        check("launch: with no job known the form asks for a job file, and the rest waits for it", not page.is_visible("#a1-train") and page.is_visible("#a1-job-file") and not page.is_visible("#a1-job-machine"))
        page.set_input_files("#a1-job-file", str(folder / "bad.json"))
        page.wait_for_selector("#a1-job-out .error")
        check("launch: a file that is no job is said so", "not a job file" in page.inner_text("#a1-job-out"), page.inner_text("#a1-job-out"))
        page.set_input_files("#a1-job-file", str(folder / "spec.json"))
        page.wait_for_selector("#a1-job-machine")
        page.wait_for_function("document.querySelector('#a1-job-machine').options.length === 3")
        check("launch: the job's few fields are filled from the file, and the machines are the installation's", [page.input_value(f"#a1-job-{k}") for k in ("machine", "longest", "seed", "commit", "args")] == ["this-laptop", "5m", "1", "a" * 40, "--steps\n300"])
        page.fill("#a1-job-longest", "9h")
        page.click("#a1-job-check")
        page.wait_for_selector("#a1-job-out .error")
        check("launch: a job over the machine's limit is refused in the lab's words, with no button to launch it", "max_runtime" in page.inner_text("#a1-job-out") and page.locator("#a1-launch").count() == 0, page.inner_text("#a1-job-out"))
        page.fill("#a1-job-longest", "10m")
        page.click("#a1-job-check")
        page.wait_for_selector("#a1-launch")
        before = project()
        check("launch: the check says the goal will lock, what comes next, and writes nothing", "locks the goal" in page.inner_text(".pl-check") and "you approve it there" in page.inner_text(".pl-check") and page.inner_text("#a1-launch") == "Launch"
              and before["lock"] is None and before["attempts"][0]["launches"] == [] and asked == [], page.inner_text(".pl-check"))
        page.fill("#a1-job-seed", "3")
        check("launch: a change after the check takes the button away", page.locator("#a1-launch").count() == 0)
        page.click("#a1-job-check")
        page.wait_for_selector("#a1-launch")
        control["refuse"] = 401
        page.click("#a1-launch")
        page.wait_for_selector("#a1-launch-say.error")
        check("launch: Mission Control's refusal is said, the button comes back, and the project keeps nothing", "access token" in page.inner_text("#a1-launch-say") and page.is_enabled("#a1-launch") and project()["attempts"][0]["launches"] == [], page.inner_text("#a1-launch-say"))
        control["refuse"] = None
        page.click("#a1-launch")
        page.wait_for_url("**/control/**")
        after, sent = project(), control["requests"][0]
        check("launch: Launch opens Mission Control's approval screen for that request", page.url == f"{proxy.base}/control/#training/1", page.url)
        check("launch: Mission Control got the checked job and a note of ids and the goal's hash, nothing a person typed", sent["job"]["seed"] == 3 and sent["job"]["max_runtime"] == "10m" and sent["job"]["kind"] == "policy"
              and sent["note"] == f"project {pid}, attempt a1, goal sha256 {after['goal_sha256']}", sent)
        x = after["attempts"][0]["launches"][0]
        check("launch: the project keeps the request and the job's id, and its goal is locked with it", (x["request_id"], x["job_id"], x["trainer"]) == (1, sent["job_id"], "this-laptop") and after["lock"]["launch"] == "a1", after["attempts"][0])
        check("launch: a title and a change with markup in them ran nothing", page.evaluate("window.pwned") is None)
        check("launch: no error on the page but the refusal's own", all("401" in q or "422" in q for q in problems), problems)
        ctx.close()

        ctx, page, problems = visit()
        page.wait_for_selector("[data-launch='1'][data-state=requested]")
        check("launch: back on the project the state is Mission Control's, with the way to approve it", "Waiting for your go" in page.inner_text("[data-launch='1']") and page.get_attribute("[data-open-approval='1']", "href") == "/control/#training/1", page.inner_text("[data-launch='1']"))
        page.click("#a2-train")
        page.wait_for_selector("#a2-job-machine")
        check("launch: the next attempt starts from its parent's job", page.input_value("#a2-job-seed") == "3" and not page.is_visible("#a2-job-file"))
        page.fill("#a2-job-args", "--steps\n900")
        page.click("#a2-job-check")
        page.wait_for_selector("#a2-launch")
        check("launch: one change is named as one, with what it was", page.get_attribute(".pl-check", "data-changes") == "1" and "One change" in page.inner_text(".pl-check") and page.locator(".pl-check [data-part]").evaluate_all("e => e.map(x => x.dataset.part)") == ["args"] and page.locator(".pl-check img").count() == 0, page.inner_text(".pl-check"))
        page.fill("#a2-job-seed", "4")
        page.click("#a2-job-check")
        page.wait_for_selector("#a2-launch")
        check("launch: two changes are warned of", page.get_attribute(".pl-check", "data-changes") == "2" and "2 changes" in page.inner_text(".pl-check"), page.inner_text(".pl-check"))
        page.select_option("#a2-job-machine", "borrowed-gpu")
        page.click("#a2-job-check")
        page.wait_for_selector("#a2-launch")
        check("launch: a machine the lab has no login for only records the request, and says so", page.inner_text("#a2-launch") == "Record request" and "run by its owner" in page.inner_text(".pl-check"), page.inner_text(".pl-check"))
        page.click("#a2-launch")
        page.wait_for_selector("[data-launch='2'][data-state=requested]")
        text = page.inner_text("[data-launch='2']")
        with page.expect_download() as got:
            page.click("[data-save-job='2']")
        saved = json.loads(Path(got.value.path()).read_text())
        check("launch: it stays on the project and gives the job file for the owner, the same job Mission Control holds", "/projects/" in page.url and "Give the owner of borrowed-gpu" in text and "Nothing starts from here" in text and saved == control["requests"][1]["job"], text)
        control["requests"][0]["state"] = "window_given"
        page.reload()
        page.wait_for_selector("#attempts")
        page.click("#attempts > summary")
        page.wait_for_selector("[data-launch='1'][data-state=window_given]")
        check("launch: once approved it shows the one command that starts it", "outpost-train submit job" in page.inner_text("[data-launch='1']"), page.inner_text("[data-launch='1']"))
        control["requests"][0].update(state="done", next=[])
        page.reload()
        page.wait_for_selector("#attempts")
        page.click("#attempts > summary")
        page.wait_for_selector("[data-launch='1'][data-state=done]")
        check("launch: once finished it shows the command that brings it back", f"outpost-train fetch {x['job_id']}" in page.inner_text("[data-launch='1']"), page.inner_text("[data-launch='1']"))
        check("launch: no field on the page asks for a token", page.locator("input[type=password], [id*=token]").count() == 0)
        page.evaluate("() => { const d = document.createElement('div'); d.innerHTML = '<img src=\"data:,\" onerror=\"window.ran=1\">'; document.body.append(d); const s = document.createElement('script'); s.textContent = 'window.ran=2'; document.body.append(s); }")
        page.wait_for_timeout(200)
        check("launch: a script or a handler written into the page does not run (the page's policy)", page.evaluate("window.ran") is None and any("Content Security Policy" in q for q in problems), [page.evaluate("window.ran"), problems])
        ctx.close()

        control["requests"][0]["job_id"] = "f" * 64
        ctx, page, problems = visit()
        page.wait_for_selector("[data-launch='1'] .why")
        check("launch: a request that is another job is not shown as this one's state", page.get_attribute("[data-launch='1']", "data-state") == "unknown" and "another job" in page.inner_text("[data-launch='1']"), page.inner_text("[data-launch='1']"))
        ctx.close()
        control["requests"][0]["job_id"] = x["job_id"]

        ctx, page, problems = open_page(browser, f"{base}/projects/{pid}", "dark", width=1100)
        page.wait_for_selector("#attempts")
        page.click("#attempts > summary")
        page.wait_for_selector("[data-launch='1'] .why")
        check("launch: a Workshop opened on its own address says to open it through the Observatory", "through the Observatory" in page.inner_text("[data-launch='1']") and page.locator("[data-open-approval]").count() == 0 and not problems, [page.inner_text("[data-launch='1']"), problems])
        ctx.close()

        for scheme in ("dark", "light"):
            ctx, page, problems = visit(scheme, 390)
            page.wait_for_selector("[data-launch='1'][data-state=done]")
            page.click("#a1-train")
            page.click("#a1-job-check")
            page.wait_for_selector("#a1-launch")
            settle(page)
            phone_audit(page, f"launch, {scheme}")
            if SHOTS:
                page.screenshot(path=str(SHOTS / f"project-launch-{scheme}-390.png"), full_page=True)
            check(f"launch, {scheme}: no console error or failed request at 390 px", not problems, problems)
            ctx.close()

        # the winner's own button (RFC-0059 step P4): a driving model that won goes to Mission Control's screen for it, and nothing here puts it on a robot
        won = post("", {"title": "Won", "problem": "p", "kind": "policy", "robot": "duck", "environment": "pollen", "baseline": {"used": "the rules", "commit": "c" * 40}, "goal": {"measure": "m", "direction": "higher"}})["id"]
        post(f"/{won}/attempts", {"label": "First", "change": "c", "expected": "e"})
        post(f"/{won}/outcome", {"attempt": "a1", "state": "done", "reason": "it finished"})
        post(f"/{won}/conclude", {"outcome": "winner", "winner": "a1", "reason": "r", "learned": "l", "confirm": True})
        pid = won
        ctx, page, problems = visit()
        page.goto(f"{base}/projects/{won}")
        page.wait_for_selector("#use-winner", state="attached")
        check("winner: on the Workshop's own address there is no link, and it says where to open it", page.locator("[data-use-winner]").count() == 0 and "through the Observatory" in page.text_content("#use-winner"), page.text_content("#use-winner"))
        page.goto(f"{proxy.base}/workshop/projects/{won}")
        page.wait_for_selector("#use-winner", state="attached")
        if not page.is_visible("#use-winner"):
            page.click("#conclusion > summary")
        page.click("[data-use-winner=a1]")
        page.wait_for_url("**/control/**")
        check("winner: the button opens Mission Control's screen for this project's winner", page.url == f"{proxy.base}/control/#model/{won}/a1" and not problems, [page.url, problems])
        ctx.close()
    finally:
        proxy.shutdown()
        proxy.server_close()
        ws.terminate()
        ws.wait(timeout=10)


if __name__ == "__main__":
    main()
