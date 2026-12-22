"""A decision's values in the page (the Decided tab, the Moment tab's last event), in headless Chromium: a value that is a dict (the area_type
decision's votes) or a list reads as words, the dict by count, the most first, and no value shows as [object Object].
Run: cd apps/observatory && uv run python tests/test_decision_values_pages.py"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, run_record, serve, tick
from observatory.shots import launch
from runfile import keys, mcapio

check = Checks("DECISION VALUES PAGES")
SCENE = {"id": "empty-floor", "name": "Empty floor", "kind": "test", "bounds": [-1, 3, -1.5, 1.5], "boxes": [], "hazards": []}
VALUES = {"votes": {"corridor": 1, "kitchen": 3}, "seen": ["lamp", "sofa"], "where": {"frame": "map", "name": "door"}, "none": None, "n": 4, "flag": True}
EVENT = (1.4, "event", {"kind": "area_type", "text": "area_type living", "notable": True, "t_src": None,
                        "decision": {"rule": "area_type", "reason": "the objects near look like: living", "values": VALUES}})
RECORDS = sorted([(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})] + [tick(round(1.0 + 0.1 * k, 3), 0.05 * k, depth=[]) for k in range(30)]
                 + [EVENT, (3.95, "end", {"verdict": "timeout"})], key=lambda r: r[0])

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    cat = catalog(data)
    cat.put_scene(SCENE)
    rec = mcapio.Recorder(keys.run_dir(data, "duck/empty-floor/votes1"), run_record("duck/empty-floor/votes1", started_at_ns=1_800_000_000 * 10**9))
    for r in RECORDS:
        rec.add(*r)
    rec.close()
    httpd, base = serve(cat, follow=False)
    with sync_playwright() as p:
        b = launch(p)
        page = b.new_context(viewport={"width": 1600, "height": 1000}, color_scheme="dark").new_page()
        logs = []
        page.on("pageerror", lambda e: logs.append(str(e)))
        boot(page, f"{base}/web/three/#scene=empty-floor&run=duck/empty-floor/votes1&view=top", "window.miniview !== undefined", 30000)
        page.wait_for_function("window.__ready === true", timeout=60000)
        page.wait_for_function("window.miniview.state().run?.endsWith('votes1')", timeout=30000)
        page.click("#tabDecided")
        dv = page.evaluate("document.querySelector('#inspBody .dec .dv')?.textContent ?? ''")
        check("must fail: the Decided tab's votes read by count, most first, not [object Object]", "votes kitchen 3 · corridor 1" in dv, dv)
        check("must fail: a list reads as its items, a dict of words as its pairs in order", "seen lamp, sofa" in dv and "where frame map · name door" in dv, dv)
        check("a number, a none and a flag read as before", "n 4" in dv and "none none" in dv and "flag true" in dv, dv)
        check("must fail: no [object Object] in the Decided tab", "[object" not in page.evaluate("document.querySelector('#inspBody').textContent"))
        page.evaluate("window.miniview.setTime(1.5)")
        page.click("#tabMoment")
        page.wait_for_selector("#inspBody .decision")
        mv = page.evaluate("document.querySelector('#inspBody .decision').textContent")
        check("must fail: the Moment tab's last event reads the same, by count", "kitchen 3 · corridor 1" in mv and "[object" not in mv, mv)
        rows = page.evaluate("""[...document.querySelectorAll('#inspBody .kv')].map((r) => { const v = r.querySelector('.v');
          return [r.querySelector('.k').textContent, v.textContent, v.classList.contains('n'), getComputedStyle(v).fontFamily.split(',')[0]]; })""")
        num = [r for r in rows if r[2]]
        word = [r for r in rows if not r[2] and r[1].strip() and not any(ch.isdigit() for ch in r[1])]
        check("label and value rows (UXS-003 rule 3): a number is marked .n and set in Plex Mono", num and all(r[3] == '"IBM Plex Mono"' for r in num), num[:4])
        check("... a word is set in Plex Sans", word and all(r[3] == '"IBM Plex Sans"' for r in word), word[:4])
        # the caption over the map (UXS-003): the moment named by the last event, in the run's own words
        cap = lambda: page.evaluate("(() => { const c = document.getElementById('caption'); return [c.hidden, document.getElementById('capHead').textContent, document.getElementById('capLine').textContent, c.querySelector('em')?.textContent ?? null]; })()")
        page.evaluate("window.miniview.setTime(1.2)")
        page.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
        before = cap()
        check("before the run's first event there is no caption", before[0] is True, before)
        page.evaluate("window.miniview.setTime(1.5)")
        page.wait_for_function("!document.getElementById('caption').hidden")
        c = cap()
        check("the caption names the moment by its rule and its time, the rule as the subject",
              c[0] is False and c[1].replace("\xa0", " ") == "\u24d8 Area type at 1.40 s" and c[3] == "Area type", c)
        check("... with its status, the ladder's (UXS-003 section 2): a glance is info, its glyph before the rule",
              page.evaluate("document.getElementById('caption').dataset.status") == "info")
        check("... and under it the run's own reason as a sentence, and how long before this moment",
              c[2].replace("\xa0", " ") == "The objects near look like: living. 0.1 s before this moment.", c)
        st = page.evaluate("(() => { const h = getComputedStyle(document.getElementById('capHead')), e = getComputedStyle(document.querySelector('#capHead em')); return [h.fontSize, h.fontFamily.split(',')[0], e.fontWeight, getComputedStyle(document.getElementById('caption')).pointerEvents]; })()")
        check("... in 20 px Sans with the subject at 600, and it never takes a pointer from the map", st == ["20px", '"IBM Plex Sans"', "600", "none"], st)
        # the timeline's two views (UXS-003): Lanes as today, Moments the marked moments as cards
        st0 = page.evaluate("[document.getElementById('lanesBtn').getAttribute('aria-pressed'), document.getElementById('momentsBtn').getAttribute('aria-pressed'), document.getElementById('moments').hidden, document.getElementById('lanes').hidden]")
        check("the timeline opens on Moments (the operator's choice, 2026-12-22), the lanes hidden", st0 == ["false", "true", False, True], st0)
        fit = page.evaluate("(() => { const v = document.getElementById('tlView'), o = v.parentElement; return [v.scrollWidth <= v.clientWidth, [...v.children].every((b) => b.scrollWidth <= b.clientWidth), v.getBoundingClientRect().right <= o.getBoundingClientRect().right + 0.5]; })()")
        check("... the Moments | Lanes switch is whole in the timeline's options (Loop is in the speed menu)", fit == [True, True, True], fit)
        page.click("#momentsBtn")
        cards = page.evaluate("[...document.querySelectorAll('#moments .mo')].map((c) => [c.dataset.t, c.querySelector('b').textContent, c.querySelector('p')?.textContent ?? '', c.dataset.status])")
        check("Moments: the lanes hide and a card names each marked moment in the run's words", page.evaluate("document.getElementById('lanes').hidden && !document.getElementById('moments').hidden")
              and cards == [["1.4", "Area type", "The objects near look like: living", "info"]], cards)
        page.evaluate("window.miniview.setTime(1.2)")
        page.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
        before = page.evaluate("document.querySelector('#moments .mo').hasAttribute('aria-current')")
        page.click("#moments .mo")
        page.wait_for_function("Math.abs(window.miniview.state().t - 1.4) < 0.06")
        after = page.evaluate("document.querySelector('#moments .mo').hasAttribute('aria-current')")
        check("... a card is current only from its time on, and a click goes there", before is False and after is True, [before, after])
        page.click("#lanesBtn")
        check("Lanes brings the rows back and hides the cards", page.evaluate("!document.getElementById('lanes').hidden && document.getElementById('moments').hidden"))
        page.set_viewport_size({"width": 390, "height": 844})
        check("on a phone the caption is not drawn over the small map", page.evaluate("getComputedStyle(document.getElementById('caption')).display") == "none")
        page.set_viewport_size({"width": 1600, "height": 1000})
        check("no page errors", not logs, logs)
        b.close()
    httpd.shutdown()

check.done()
