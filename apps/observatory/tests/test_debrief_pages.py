"""The debrief page (RFC-0050 step D-2) in headless Chromium, at 1440 and 390 px, dark and light: the headline and the sentences are the API's
(no sentence of the page's own), in IBM Plex Sans, every number underlined in Mono; held is ok and weak a warning by the status ladder, a fact
neutral; a claim on a scene the run did not record is dashed and says so; picking a sentence lists its evidence, opens the moment in Run and
marks its pin; claims at one place share a pin; the bar's page switch is Run, Debrief, Watch; the footer says Real, Derived, Not shown; no
horizontal scroll on a phone; a live run's page says why there is no debrief; the run view's own switch links here.
Run: cd apps/observatory && uv run python tests/test_debrief_pages.py"""

import json
import re
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import T0_NS, Checks, catalog, import_fixture, run_record, serve
from observatory.shots import launch
from runfile import keys, mcapio

check = Checks("DEBRIEF PAGES")
REPO = Path(__file__).resolve().parents[3]
NXT = Path(__file__).resolve().parent / "fixtures" / "debrief" / "nxt-ch2-s4-refused"


def js(v):
    """A number as the page writes it (JavaScript's String): JSON's 0.0 arrives as 0."""
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


def filled(c):
    return re.sub(r"\{(\w+)\}", lambda m: js(c["numbers"][m.group(1)]["v"]), c["words"])


def api(base, path):
    with urllib.request.urlopen(base + path, timeout=120) as r:
        return json.loads(r.read())


def page_state(page):
    return page.evaluate("""() => {
      const cs = (e) => e && getComputedStyle(e);
      const claims = [...document.querySelectorAll('.db-claim')].map((li) => ({
        rule: li.dataset.rule, text: li.querySelector('.db-words').textContent, dashed: li.classList.contains('db-dashed'),
        mark: li.querySelector('.db-mark').dataset.status, caveat: !!li.querySelector('.db-caveat'),
        nums: [...li.querySelectorAll('.db-n')].map((n) => ({ text: n.textContent, deco: cs(n).textDecorationLine, style: cs(n).textDecorationStyle, font: cs(n).fontFamily })),
        font: cs(li.querySelector('.db-words')).fontFamily }));
      const nav = [...document.querySelectorAll('#topbar [data-slot="nav"] a')].map((a) => ({ text: a.textContent, href: a.getAttribute('href'), current: a.getAttribute('aria-current') }));
      const h = document.getElementById('headline');
      return { headline: h.textContent, hfont: cs(h).fontFamily, hsize: parseFloat(cs(h).fontSize), claims, nav,
               prov: document.getElementById('prov').textContent, hscroll: document.documentElement.scrollWidth > innerWidth,
               bar: document.getElementById('topbar').getBoundingClientRect().height, bg: cs(document.body).backgroundColor,
               surface0: getComputedStyle(document.documentElement).getPropertyValue('--surface-0').trim(), theme: document.documentElement.dataset.theme };
    }""")


def rgb(hexv):
    h = hexv.lstrip("#")
    return f"rgb({int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)})"


with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    import_fixture(data, "explore9")
    (data / "scenes" / "apartment").mkdir(parents=True)
    shutil.copy(REPO / "scenes" / "apartment" / "scene.json", data / "scenes" / "apartment" / "scene.json")
    nxt_key = mcapio.read(NXT, keep_raw=True)[0][2]["key"]
    shutil.copytree(NXT, keys.run_dir(data, nxt_key))
    live_run = "duck/apartment/live1"
    rec = mcapio.Recorder(keys.run_dir(data, live_run), run_record(live_run, started_at_ns=T0_NS + 10**12))
    rec.add(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})
    duck_key = keys.make_key("duck", "apartment", "explore9")
    cat = catalog(data)
    httpd, base = serve(cat, follow=True)
    try:
        answers = {k: api(base, f"/api/v1/runs/{k}/debrief") for k in (duck_key, nxt_key)}
        with sync_playwright() as p:
            b = launch(p)
            for w, h in ((1440, 900), (390, 844)):
                for scheme in ("dark", "light"):
                    for k in (duck_key, nxt_key):
                        tag = f"{k.split('/')[0]} {w} {scheme}"
                        d = answers[k]
                        page = b.new_page(viewport={"width": w, "height": h}, color_scheme=scheme)
                        errs = []
                        page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
                        page.on("pageerror", lambda e: errs.append(str(e)))
                        page.on("requestfailed", lambda r: errs.append("failed " + r.url))
                        page.goto(f"{base}/debrief/{k}")
                        page.wait_for_function("window.__debrief && window.__debrief.ready", timeout=60000)
                        st = page_state(page)
                        everyone = d["weak"] + d["facts"] + d["held"]
                        check(f"{tag}: no console error, page error or failed request", errs == [], errs[:3])
                        check(f"{tag}: the headline is the API's, its numbers filled in, in IBM Plex Sans",
                              st["headline"] == filled(d["headline"]) and "IBM Plex Sans" in st["hfont"], (st["headline"], st["hfont"]))
                        check(f"{tag}: one sentence for every claim, weak then the facts then what held, each the API's words in Sans",
                              [c["rule"] for c in st["claims"]] == [c["rule"] for c in everyone]
                              and [c["text"] for c in st["claims"]] == [filled(c) for c in everyone]
                              and all("IBM Plex Sans" in c["font"] for c in st["claims"]), [c["rule"] for c in st["claims"]])
                        check(f"{tag}: every number is the claim's value, underlined, in Mono",
                              all(n["deco"] == "underline" and "IBM Plex Mono" in n["font"] for c in st["claims"] for n in c["nums"])
                              and [[n["text"] for n in c["nums"]] for c in st["claims"]]
                              == [[js(c["numbers"][m]["v"]) for m in re.findall(r"\{(\w+)\}", c["words"])] for c in everyone],
                              [c["nums"][:1] for c in st["claims"]][:3])
                        check(f"{tag}: held is ok, weak a warning, a fact neutral (the status ladder)",
                              [c["mark"] for c in st["claims"]] == ["warn"] * len(d["weak"]) + ["neutral"] * len(d["facts"]) + ["ok"] * len(d["held"]))
                        dashed = [c for c in everyone if c.get("basis") == "scene-unrecorded"]
                        shown = {c["rule"]: c for c in st["claims"]}
                        check(f"{tag}: a claim on a scene the run did not record is dashed and says so; the others are not",
                              all(shown[c["rule"]]["dashed"] and shown[c["rule"]]["caveat"] and all(n["style"] == "dashed" for n in shown[c["rule"]]["nums"]) for c in dashed)
                              and not any(v["dashed"] for r, v in shown.items() if r not in {c["rule"] for c in dashed}), [c["rule"] for c in dashed])
                        check(f"{tag}: the page switch is Run, Debrief (this page), Watch; Run opens the run in the explorer, Watch the watch page",
                              [n["text"] for n in st["nav"]] == ["Run", "Debrief", "Watch"] and st["nav"][1]["current"] == "page"
                              and st["nav"][0]["href"].startswith("../three/#") and f"run={k.replace('/', '%2F')}" in st["nav"][0]["href"]
                              and st["nav"][2]["href"] == f"../../watch/{k}", st["nav"])
                        check(f"{tag}: the footer says where every number comes from: Real, Derived, Not shown",
                              all(word in st["prov"] for word in ("Real", "Derived", "Not shown")) and k in st["prov"], st["prov"][:160])
                        check(f"{tag}: the body is the theme's own --surface-0", st["bg"] == rgb(st["surface0"]) and st["theme"] == scheme, (st["bg"], st["surface0"], st["theme"]))
                        if w < 600:
                            check(f"{tag}: no horizontal scroll on a phone; the headline stays 20 px or more", not st["hscroll"] and st["hsize"] >= 20, (st["hscroll"], st["hsize"]))
                        else:
                            check(f"{tag}: the bar is one row of 48 px at 1440", st["bar"] <= 49, st["bar"])
                        nx = page.evaluate("""() => ({ tries: [...document.querySelectorAll('.db-try li')].map((li) => [li.dataset.id, li.querySelector('.db-tw').textContent, li.dataset.for]),
                            ready: Object.fromEntries([...document.querySelectorAll('.db-ready dd')].map((dd) => [dd.dataset.ready, [dd.dataset.state, dd.querySelector('.ui-badge').dataset.status, dd.querySelector('.db-why')?.textContent || '']])),
                            tfont: getComputedStyle(document.querySelector('.db-tw') || document.body).fontFamily })""")
                        check(f"{tag}: Try next run is the API's suggestions, in order, its words in Sans",
                              nx["tries"] == [[x["id"], x["words"], x["for"]] for x in d["try"]] and (not d["try"] or "IBM Plex Sans" in nx["tfont"]), nx["tries"])
                        want = {k: [d["ready"][k]["state"], {"yes": "ok", "partly": "warn", "no": "neutral"}[d["ready"][k]["state"]],
                                    ("Missing: " + "; ".join(d["ready"][k]["missing"])) if d["ready"][k]["missing"] else ""] for k in ("comparison", "map")}
                        check(f"{tag}: Ready for a comparison and a map: the API's state with its status glyph, and what is missing", nx["ready"] == want, (nx["ready"], want))
                        weak_try = next((x for x in d["try"] if x["for"] != "input"), None)
                        if weak_try:
                            page.click(".db-next > summary")
                            page.click(f'.db-try li[data-id="{weak_try["id"]}"] .db-for')
                            got = page.evaluate("document.querySelector('.db-claim[aria-pressed=\"true\"]')?.dataset.rule")
                            check(f"{tag}: a suggestion's 'for' picks the weak claim it is for", got == weak_try["for"], got)
                        # pick each claim with evidence: its rows, the moment in Run, its pin
                        for c in everyone:
                            page.evaluate("(r) => window.__debrief.select(r)", c["rule"])
                            ev = page.evaluate("""() => ({ rows: [...document.querySelectorAll('#evrows li')].map((li) => [li.querySelector('.db-t')?.textContent, li.querySelector('.db-ev')?.textContent]),
                                open: document.getElementById('openRun').hidden ? null : document.getElementById('openRun').getAttribute('href'),
                                pressed: document.querySelector('.db-claim[aria-pressed="true"]')?.dataset.rule, pins: window.__debrief.state().pins })""")
                            check(f"{tag}: picking {c['rule']} lists its evidence rows, each with its words, and marks the sentence",
                                  ev["pressed"] == c["rule"] and [r[1] for r in ev["rows"]] == [r["words"] for r in c["evidence"]] if c["evidence"] else ev["pressed"] == c["rule"], ev["rows"][:2])
                            t = c.get("t")
                            if t is None:
                                t = next((r["t"] for r in c["evidence"] if r.get("t") is not None), None)
                            t = t[0] if isinstance(t, list) else t
                            check(f"{tag}: {c['rule']}'s moment opens in Run at its time",
                                  (ev["open"] is None) if t is None else (ev["open"] or "").endswith(f"t={float(t):.3f}") and "../three/#" in ev["open"], ev["open"])
                            if c.get("at"):
                                cur = [q for q in ev["pins"] if q["current"]]
                                check(f"{tag}: {c['rule']}'s pin is on the map and marked", len(cur) == 1, ev["pins"])
                        pinned = [c for c in everyone if c.get("at")]
                        st2 = page.evaluate("window.__debrief.state()")
                        check(f"{tag}: every pinned claim is in a pin, and claims at one place share one (none hidden under another)",
                              sorted(n for q in st2["pins"] for n in q["n"]) == list(range(1, len(pinned) + 1))
                              and all(min(((a["x"] - b2["x"]) ** 2 + (a["y"] - b2["y"]) ** 2) ** 0.5 for b2 in st2["pins"] if b2 is not a) >= 14 for a in st2["pins"]) if len(st2["pins"]) > 1 else True,
                              st2["pins"])
                        page.close()
            # the same place twice: the NXT's goal not reached and its refusal there are one pin naming both
            d = answers[nxt_key]
            pinned = [c for c in d["held"] + d["weak"] + d["facts"] if c.get("at")]
            same = [c for c in pinned if c["at"]["p"] == pinned[0]["at"]["p"]]
            page = b.new_page(viewport={"width": 1440, "height": 900})
            page.goto(f"{base}/debrief/{nxt_key}")
            page.wait_for_function("window.__debrief && window.__debrief.ready", timeout=60000)
            pins = page.evaluate("window.__debrief.state()")["pins"]
            check("claims at one place share one pin that names them all", len(same) < 2 or any(sorted(q["n"]) == sorted(list(range(1, len(same) + 1))) for q in pins), (len(same), pins))
            page.close()
            # a live run: no debrief, and the page says why
            page = b.new_page(viewport={"width": 1440, "height": 900})
            page.goto(f"{base}/debrief/{live_run}")
            page.wait_for_function("window.__debrief && window.__debrief.ready", timeout=60000)
            st = page.evaluate("({h: document.getElementById('headline').textContent, s: document.getElementById('sub').textContent, n: document.querySelectorAll('.db-claim').length})")
            check("a live run's page has no sentence and says a debrief is of a finished run", st["n"] == 0 and st["h"] == "No debrief for this run" and "finished run" in st["s"], st)
            page.close()
            # the belief's track beside the truth's, and the Commands button with its verbs (Ctrl/Cmd+K too)
            page = b.new_page(viewport={"width": 1440, "height": 900}, color_scheme="light")
            perrs = []
            page.on("pageerror", lambda e: perrs.append(str(e)))
            page.goto(f"{base}/debrief/{duck_key}")
            page.wait_for_function("window.__debrief && window.__debrief.ready", timeout=60000)
            lines = page.evaluate("window.__debrief.state().lines")
            cap = page.evaluate("document.getElementById('mapcap').textContent")
            check("the map draws the truth's track and the belief's under it, and its caption names both", lines == {"truth": True, "belief": True}
                  and "the truth" in cap and "where it believed it was" in cap, (lines, cap))
            check("the palette's module is not loaded with the page", page.evaluate("!document.querySelector('.pal')"))
            page.click("#paletteBtn")
            page.wait_for_selector(".pal input", state="visible", timeout=20000)
            verbs = page.evaluate("[...document.querySelectorAll('.pal-row')].map((r) => r.dataset.verb)")
            d = answers[duck_key]
            want = {f"claim.{c['rule']}" for c in d["held"] + d["weak"] + d["facts"]} | {"open.run", "open.watch", "theme", "copy.json"}
            check("Commands lists a verb for every sentence, and open in Run, Watch, the theme, copy as JSON", want <= set(verbs), sorted(verbs))
            weak0 = d["weak"][0]["rule"] if d["weak"] else None
            if weak0:
                page.fill(".pal input", "next weak")
                page.keyboard.press("Enter")
                page.wait_for_function("!document.querySelector('.pal') || document.querySelector('.pal').hidden", timeout=10000)
                got = page.evaluate("window.__debrief.state().sel")
                check("'Next weak sentence' picks a weak one", got in {c["rule"] for c in d["weak"]}, got)
            page.keyboard.press("Control+k")
            page.wait_for_selector(".pal input", state="visible", timeout=10000)
            page.fill(".pal input", d["facts"][0]["words"].split("{")[0][:12] if d["facts"] else "stood")
            page.keyboard.press("Enter")
            page.wait_for_function("!document.querySelector('.pal') || document.querySelector('.pal').hidden", timeout=10000)
            got = page.evaluate("window.__debrief.state().sel")
            check("Ctrl+K and a sentence's words pick that sentence", d["facts"] == [] or got == d["facts"][0]["rule"], (got, d["facts"][0]["rule"] if d["facts"] else None))
            check("no page error with the palette", perrs == [], perrs)
            page.close()
            # the run view's own page switch links to the debrief of a finished run
            page = b.new_page(viewport={"width": 1440, "height": 900})
            page.goto(f"{base}/web/three/#{urllib.parse.urlencode({'scene': 'apartment', 'run': duck_key})}")
            page.wait_for_function("window.__ready === true", timeout=60000)
            link = page.evaluate("(() => { const a = document.getElementById('debriefLink'); return { href: a.getAttribute('href'), hidden: a.hidden, text: a.textContent }; })()")
            check("the run view's page switch has Debrief, linking to this run's debrief", link == {"href": f"../../debrief/{duck_key}", "hidden": False, "text": "Debrief"}, link)
            page.close()
            b.close()
        status = urllib.request.urlopen(base + f"/debrief/{duck_key}", timeout=60).status
        check("GET /debrief/<robot>/<scene>/<run> serves the page", status == 200, status)
        try:
            urllib.request.urlopen(base + "/debrief/duck/apartment/no-such-run", timeout=60)
            code = 200
        except urllib.error.HTTPError as e:
            code = e.code
        check("... and a run that is not there is 404", code == 404, code)
    finally:
        httpd.shutdown()

check.done()
