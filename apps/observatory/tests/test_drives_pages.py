"""The drives page (RFC-0067) in headless Chromium, at 1440 and 390 px, dark and light: the list of sets; one drive with two versions (the headline says which knew better, the numbers are the API's,
the marks move with the time bar, a click in the set shows that drive and keeps it in the address); two runs side by side on one time bar; what is not there is said in words. No horizontal scroll, no
error on the console. Run: cd apps/observatory && uv run python tests/test_drives_pages.py"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

import drives_fixtures as F
from helpers import Checks, T0_NS, catalog, make_run, serve, tick
from observatory.shots import launch

check = Checks("DRIVES PAGES")
STATE = """() => ({ h: document.getElementById('headline').textContent, sub: document.getElementById('sub').textContent, prov: document.getElementById('prov').textContent,
  rows: [...document.querySelectorAll('.dr-set a')].map((a) => [a.dataset.id ?? null, a.querySelector('.dr-word').textContent, a.hasAttribute('aria-current')]),
  nums: [...document.querySelectorAll('.dr-nums tbody tr')].map((r) => [...r.children].map((c) => c.textContent)), maps: document.querySelectorAll('.dr-map svg').length,
  marks: [...document.querySelectorAll('.dr-at')].map((m) => [m.dataset.what, m.getAttribute('transform')]), now: document.getElementById('now')?.textContent ?? null,
  caps: [...document.querySelectorAll('.dr-cap')].map((c) => c.textContent), url: location.search, hscroll: document.documentElement.scrollWidth > innerWidth })"""

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    data.mkdir()
    for run, a, b in (("duck/empty-floor/r1", 0.30, 0.05), ("duck/empty-floor/r2", 0.05, 0.12), ("duck/empty-floor/r9", 0.051, 0.054)):
        F.kept(data, "finer-map", "old", run, a)
        F.kept(data, "finer-map", "new", run, b)
    make_run(data, "duck/empty-floor/r1", [tick(0.1 * k, 0.01 * k) for k in range(100)])
    make_run(data, "duck/empty-floor/r2", [tick(0.1 * k, 0.01 * k) for k in range(160)], started_at_ns=T0_NS + 10**12)
    cat = catalog(data)
    cat.scan()
    httpd, base = serve(cat, follow=False)
    try:
        with sync_playwright() as p:
            browser = launch(p)
            for w, h in ((1440, 900), (390, 844)):
                for scheme in ("dark", "light"):
                    tag, errors = f"{w} {scheme}", []
                    page = browser.new_page(viewport={"width": w, "height": h}, color_scheme=scheme)
                    page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
                    page.on("console", lambda m, errors=errors: errors.append(m.text) if m.type == "error" else None)

                    def show(query, page=page):
                        page.goto(f"{base}/drives{query}")
                        page.wait_for_function("window.__drives && window.__drives.ready", timeout=60000)
                        return page.evaluate(STATE)

                    st = show("")
                    check(f"{tag}: the list has the set", st["h"] == "1 set of drives" and st["rows"][0][1].startswith("3 drives") and not st["hscroll"], st)
                    st = show("?set=finer-map")
                    check(f"{tag}: the first drive: which version knew better, in words and in the API's numbers",
                          st["h"] == "The new version knew better where it was" and st["nums"] == [["Usually", "30 cm", "5 cm"], ["At its worst", "30 cm", "5 cm"]], st)
                    check(f"{tag}: every drive of the set with its word, the shown one marked", [(r[1], r[2]) for r in st["rows"]] == [("better", True), ("worse", False), ("about the same", False)], st["rows"])
                    check(f"{tag}: the footer says what a recording cannot show", "how the robot would have driven" in st["prov"] and not st["hscroll"], st["prov"])
                    page.evaluate("window.__drives.at(0)")
                    first = page.evaluate(STATE)
                    page.focus("#time")
                    page.keyboard.press("End")
                    last = page.evaluate(STATE)
                    check(f"{tag}: the time bar moves the truth and both versions", len(first["marks"]) == 3 and all(a[1] != b[1] for a, b in zip(first["marks"], last["marks"])) and first["now"] == "0.0 s"
                          and last["now"] == "9.8 s", (first["marks"], last["marks"], last["now"]))
                    page.click('.dr-set a[data-id$="r2"]')
                    page.wait_for_function("document.getElementById('headline').textContent.includes('less well')")
                    st = page.evaluate(STATE)
                    check(f"{tag}: a click shows that drive and the address keeps it", "drive=duck%7Eempty-floor%7Er2" in st["url"] and [r[2] for r in st["rows"]] == [False, True, False], st)
                    st = show("?set=finer-map&drive=duck~empty-floor~r9")
                    check(f"{tag}: equal whole centimetres are no clear difference; a drive this Observatory lacks is said", st["h"] == "No clear difference on this drive"
                          and "not in this Observatory" in page.inner_text("aside"), st["h"])
                    errors[:] = [e for e in errors if "404" not in e]      # the question whether the run is here, asked of the API
                    st = show("?a=duck/empty-floor/r1&b=duck/empty-floor/r2")
                    check(f"{tag}: two runs: which took longer, two maps", st["h"] == "Drive 2 took 6 seconds longer" and st["maps"] == 2 and not st["hscroll"], st)
                    page.evaluate("window.__drives.at(0.8)")
                    st = page.evaluate(STATE)
                    check(f"{tag}: one time for both: the shorter has ended, the longer goes on", st["caps"][0].startswith("Ended after 9.9 s") and " of 15.9 s" in st["caps"][1], st["caps"])
                    check(f"{tag}: no error on the page or the console", not errors, errors)
                    page.close()
            page = browser.new_page()
            for q, words in (("?set=nope", "This set could not be read"), ("?a=duck/empty-floor/nope&b=duck/empty-floor/r2", "Drive 1 could not be read")):
                page.goto(f"{base}/drives{q}")
                page.wait_for_function("window.__drives && window.__drives.ready", timeout=60000)
                got = page.evaluate(STATE)
                check(f"what is not there is said: {q}", got["h"] == words and got["sub"], got)
            browser.close()
    finally:
        httpd.shutdown()
check.done()
