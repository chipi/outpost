"""The comparison page and the evaluations page (RFC-0051 step C-2) in headless Chromium, at 1440 and 390 px, dark and light: the headline and every row are the API's
(the page writes no sentence of its own), the headline in IBM Plex Sans, numbers in Mono; a row that changed is marked by the status ladder with its word (weaker a
warning, stronger ok, no change neutral); picking a row lists its pairs that changed, each run's sentence side by side with a link to its debrief; the arm's differences,
the evaluator's bands, the facts, what cannot be compared and the footer's Real, Derived and Not shown; no horizontal scroll on a phone. The evaluations list is newest first,
two picked make the link (the earlier is A, Swap turns them) and say when the datasets differ. Run: cd apps/observatory && uv run python tests/test_compare_pages.py"""

import http.client
import json
import re
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

import compare_fixtures as F
from helpers import Checks, catalog, serve
from observatory.shots import launch

check = Checks("COMPARE PAGES")


def api(base, path):
    with urllib.request.urlopen(base + path, timeout=300) as r:
        return json.loads(r.read())


def status_of(base, path):
    try:
        with urllib.request.urlopen(base + path, timeout=120) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def rgb(hexv):
    h = hexv.lstrip("#")
    return f"rgb({int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)})"


def num(v):
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


STATE = """() => {
  const cs = (e) => e && getComputedStyle(e);
  const rows = [...document.querySelectorAll('.cp-row')].map((tr) => ({
    id: tr.dataset.id, marks: tr.querySelector('.cp-mark').dataset.status, word: tr.querySelector('.cp-word').textContent, selected: tr.getAttribute('aria-selected'),
    cells: [...tr.querySelectorAll('td.n')].map((c) => c.textContent), font: cs(tr.querySelector('td.n .cp-m')).fontFamily }));
  const h = document.getElementById('headline');
  return { headline: h.textContent, hfont: cs(h).fontFamily, hsize: parseFloat(cs(h).fontSize), hnums: [...h.querySelectorAll('.cp-n')].map((n) => ({ t: n.textContent, deco: cs(n).textDecorationLine })),
    rows, hscroll: document.documentElement.scrollWidth > innerWidth, bar: document.getElementById('topbar').getBoundingClientRect().height,
    prov: document.getElementById('prov').textContent, bg: cs(document.body).backgroundColor,
    surface0: getComputedStyle(document.documentElement).getPropertyValue('--surface-0').trim(), theme: document.documentElement.dataset.theme,
    arm: [...document.querySelectorAll('#arm dt')].map((d) => d.textContent), bands: [...document.querySelectorAll('#bands tbody tr')].map((tr) => tr.dataset.item),
    facts: [...document.querySelectorAll('#facts tbody tr')].map((tr) => [tr.dataset.rule, tr.dataset.number, tr.querySelectorAll('td')[2].textContent, tr.querySelectorAll('td')[3].textContent]),
    excluded: [...document.querySelectorAll('#excluded li')].map((li) => li.textContent), notes: [...document.querySelectorAll('#notes .cp-note')].map((p) => p.textContent) };
}"""

PAIRS = """() => [...document.querySelectorAll('#pairlist .cp-pair[data-seed]')].map((li) => ({ item: li.dataset.item, seed: +li.dataset.seed,
  a: li.querySelector('[data-side=A] .cp-words').textContent, b: li.querySelector('[data-side=B] .cp-words').textContent,
  ha: li.querySelector('[data-side=A] a').getAttribute('href'), hb: li.querySelector('[data-side=B] a').getAttribute('href'),
  change: li.querySelector('.ui-badge .ui-word').textContent }))"""


with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    data.mkdir()
    F.scenario(data)
    cat = catalog(data)
    cat.scan()
    httpd, base = serve(cat, follow=False)
    try:
        want = api(base, "/api/v1/compare/before/after")
        rules = [{"id": "verdict", **want["verdicts"]}, *({"id": r["rule"], **r} for r in want["rules"])]
        with sync_playwright() as p:
            b = launch(p)
            for w, h in ((1440, 900), (390, 844)):
                for scheme in ("dark", "light"):
                    tag = f"{w} {scheme}"
                    page = b.new_page(viewport={"width": w, "height": h}, color_scheme=scheme)
                    errs = []
                    page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
                    page.on("pageerror", lambda e: errs.append(str(e)))
                    page.on("requestfailed", lambda r: errs.append("failed " + r.url))
                    page.goto(f"{base}/compare/before/after")
                    page.wait_for_function("window.__compare && window.__compare.ready", timeout=120000)
                    st = page.evaluate(STATE)
                    check(f"{tag}: no console error, page error or failed request", errs == [], errs[:3])
                    check(f"{tag}: the headline is the API's words, in IBM Plex Sans, its numbers in Mono and underlined",
                          st["headline"] == want["headline"]["words"] and "IBM Plex Sans" in st["hfont"] and st["hnums"] and all(n["deco"] == "underline" for n in st["hnums"]),
                          (st["headline"], st["hfont"]))
                    dec = page.evaluate("({t: document.getElementById('decision').innerText, w: document.querySelector('#decision .ui-word').textContent, s: document.querySelector('#decision .ui-badge').dataset.status})")
                    check(f"{tag}: the decision rule's sentence is the API's, with its word and when it settles something", want["decision"]["words"] in dec["t"] and dec["w"] == "no verdict"
                          and dec["s"] == "neutral" and "kept for deciding" in dec["t"], dec)
                    check(f"{tag}: one row for the evaluator's verdict and one for every rule, in the API's order",
                          [r["id"] for r in st["rows"]] == [r["id"] for r in rules], [r["id"] for r in st["rows"]])
                    check(f"{tag}: each row's counts are the API's, in Mono: weaker, stronger, same, not comparable, pairs, the sign test",
                          all([c for c in r["cells"][:5]] == [num(x["weaker"]), num(x["stronger"]), num(x["same"]), num(x["not_comparable"]), num(x["pairs"])]
                              and ("no pair changed" in r["cells"][5] if x["p"] is None else r["cells"][5].startswith(f"p = {round(x['p'], 4):g}") and f"over {x['changed']}" in r["cells"][5])
                              and "IBM Plex Mono" in r["font"] for r, x in zip(st["rows"], rules)), [r["cells"] for r in st["rows"]][:2])
                    check(f"{tag}: a row is marked by the status ladder with its word: weaker a warning, stronger ok, no change neutral",
                          all((r["marks"], r["word"]) == (("warn", "weaker") if x["weaker"] and not x["stronger"] else ("warn", "weaker and stronger") if x["weaker"]
                                                          else ("ok", "stronger") if x["stronger"] else ("neutral", "no change")) for r, x in zip(st["rows"], rules)),
                          [(r["id"], r["marks"], r["word"]) for r in st["rows"]])
                    check(f"{tag}: the first row that got weaker is picked on load", st["rows"][0]["selected"] == "true" and sum(r["selected"] == "true" for r in st["rows"]) == 1, [r["selected"] for r in st["rows"]])
                    check(f"{tag}: the arm's differences, the evaluator's item rows, the facts: the API's",
                          st["arm"] == [r["what"] for r in want["arm_diff"]] and st["bands"] == [i["item"] for i in want["verdicts"]["items"]]
                          and [(f[0], f[1]) for f in st["facts"]] == [(f["rule"], f["number"]) for f in want["facts"]], (st["arm"], st["bands"], [f[:2] for f in st["facts"]]))
                    fb = [f for f in want["facts"] if f["rule"] == "belief_drift" and f["number"] == "b"][0]
                    shown = [f for f in st["facts"] if f[:2] == ["belief_drift", "b"]][0]
                    check(f"{tag}: a fact shows its medians and ranges on each side, no change word",
                          shown[2] == f"{num(fb['a']['median'])} ({num(fb['a']['min'])} to {num(fb['a']['max'])})" and shown[3] == f"{num(fb['b']['median'])} ({num(fb['b']['min'])} to {num(fb['b']['max'])})",
                          shown)
                    check(f"{tag}: what cannot be compared lists every pair left out, with why, and the rules no pair had on both sides",
                          len([e for e in st["excluded"] if "· seed" in e]) == len(want["excluded"]) and any("set aside for load in B" in e for e in st["excluded"])
                          and any("not in the Observatory" in e for e in st["excluded"]) and any("not ready for a comparison" in e for e in st["excluded"]), st["excluded"][:3])
                    check(f"{tag}: the items only one side has are named", any("Only A has: i2" in n for n in st["notes"]), st["notes"])
                    check(f"{tag}: the footer says where every number comes from: Real, Derived, Not shown, with both ids",
                          all(wd in st["prov"] for wd in ("Real", "Derived", "Not shown")) and "before" in st["prov"] and "after" in st["prov"], st["prov"][:200])
                    check(f"{tag}: the body is the theme's own --surface-0", st["bg"] == rgb(st["surface0"]) and st["theme"] == scheme, (st["bg"], st["surface0"], st["theme"]))
                    if w < 600:
                        check(f"{tag}: no horizontal scroll on a phone; the headline stays 20 px or more", not st["hscroll"] and st["hsize"] >= 20, (st["hscroll"], st["hsize"]))
                    else:
                        check(f"{tag}: the bar is one row of 48 px", st["bar"] <= 49, st["bar"])
                    for r in rules:
                        page.evaluate("(id) => window.__compare.select(id)", r["id"])
                        got = page.evaluate(PAIRS)
                        sel = page.evaluate("document.querySelector('.cp-row[aria-selected=\"true\"]').dataset.id")
                        okv = r["id"] == "verdict"
                        check(f"{tag}: picking {r['id']} lists its {len(r['changed_pairs'])} pairs that changed, each run's sentence and its debrief link",
                              sel == r["id"] and [(g["item"], g["seed"]) for g in got] == [(c["item"], c["seed"]) for c in r["changed_pairs"]]
                              and all(g["change"] == c["change"] and g["ha"] == f"../../debrief/{c['a']['run']}" and g["hb"] == f"../../debrief/{c['b']['run']}"
                                      and (g["a"] == f"The evaluator's verdict: {c['a']['verdict']}." if okv else g["a"] == c["a"]["text"] and g["b"] == c["b"]["text"])
                                      for g, c in zip(got, r["changed_pairs"])), got[:1])
                    page.close()
            # two datasets: the page says so, names what each has alone
            page = b.new_page(viewport={"width": 1440, "height": 900})
            page.goto(f"{base}/compare/before/elsewhere")
            page.wait_for_function("window.__compare && window.__compare.ready", timeout=120000)
            st = page.evaluate(STATE)
            check("different datasets: the page says they compare on the shared items and names the items each side has alone",
                  any("different datasets" in n and "items they share" in n for n in st["notes"]) and any("Only A has: i2" in n for n in st["notes"]) and any("Only B has: i3" in n for n in st["notes"]), st["notes"])
            page.close()
            # a record that is not an evaluation: the page says why
            page = b.new_page(viewport={"width": 1440, "height": 900})
            page.goto(f"{base}/compare/before/junk")
            page.wait_for_function("window.__compare && window.__compare.ready", timeout=60000)
            st = page.evaluate("({h: document.getElementById('headline').textContent, s: document.getElementById('sub').textContent, rows: document.querySelectorAll('.cp-row').length})")
            check("a record that is not an evaluation: no row, and the page says why", st["rows"] == 0 and "could not be compared" in st["h"] and "not an evaluation" in st["s"], st)
            page.close()
            # the evaluations list
            listing = api(base, "/api/v1/evaluations")["evaluations"]
            for w, h in ((1440, 900), (390, 844)):
                for scheme in ("dark", "light"):
                    tag = f"evaluations {w} {scheme}"
                    page = b.new_page(viewport={"width": w, "height": h}, color_scheme=scheme)
                    errs = []
                    page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
                    page.on("pageerror", lambda e: errs.append(str(e)))
                    page.on("requestfailed", lambda r: errs.append("failed " + r.url))
                    page.goto(f"{base}/evaluations")
                    page.wait_for_function("window.__evaluations && window.__evaluations.ready", timeout=60000)
                    st = page.evaluate("""() => ({ rows: [...document.querySelectorAll('.ev-item')].map((a) => a.dataset.id), table: [...document.querySelectorAll('#numbers tbody tr')].map((tr) => tr.dataset.id), section: [...document.querySelectorAll('#topbar .ui-crumbs-section li a')].map((a) => [a.textContent, a.getAttribute('aria-current')]),
                        tiles: [...document.querySelectorAll('.ev-item')].map((a) => ({ lines: [...a.querySelectorAll('.rl-line')].map((l) => l.textContent), forms: [...a.querySelectorAll('.ev-dots i')].map((i) => i.dataset.form), said: a.querySelector('.ev-dots').getAttribute('aria-label') })), h: document.getElementById('headline').textContent,
                        bad: [...document.querySelectorAll('#bad li')].map((li) => li.textContent), prov: document.getElementById('prov').textContent,
                        hscroll: document.documentElement.scrollWidth > innerWidth, bar: document.getElementById('topbar').getBoundingClientRect().height,
                        go: document.getElementById('compareGo').getAttribute('aria-disabled'), hfont: getComputedStyle(document.getElementById('headline')).fontFamily,
                        bg: getComputedStyle(document.body).backgroundColor, surface0: getComputedStyle(document.documentElement).getPropertyValue('--surface-0').trim() })""")
                    check(f"{tag}: no console error, page error or failed request", errs == [], errs[:3])
                    check(f"{tag}: the evaluations newest first, the API's order; the folder that is not one is listed apart",
                          st["rows"] == [e["id"] for e in listing] and any(u.startswith("junk") for u in st["bad"]) and st["h"] == f"{len(listing)} evaluations" and st["table"] == st["rows"], (st["rows"], st["bad"], st["h"]))
                    form = {"pass": "all", "fail": "none", "refused": "none"}
                    check(f"{tag}: a tile says how many tries passed and draws one dot a try, from the API's verdicts",
                          all(t["forms"] == [form.get(v, "unjudged") for p in e["played"] for v in p["verdicts"]] and t["lines"][0].startswith(f"{e['counts']['pass']} of {e['runs']} passed")
                              and t["said"].endswith(f"{e['counts']['pass']} of {e['runs']} passed") for t, e in zip(st["tiles"], listing)) and any("unjudged" in t["forms"] for t in st["tiles"]), st["tiles"])
                    check(f"{tag}: the bar's section menu marks Evaluations", st["section"] == [["Training", None], ["Evaluations", "page"], ["Scenes", None]], st["section"])
                    check(f"{tag}: Compare is disabled until two are picked; the footer says Real, Derived, Not shown",
                          st["go"] == "true" and all(wd in st["prov"] for wd in ("Real", "Derived", "Not shown")), (st["go"], st["prov"][:100]))
                    check(f"{tag}: the body is the theme's own --surface-0 and the headline Sans", st["bg"] == rgb(st["surface0"]) and "IBM Plex Sans" in st["hfont"], (st["bg"], st["surface0"]))
                    check(f"{tag}: no horizontal scroll on a phone, the bar one row at 1440", (not st["hscroll"]) if w < 600 else st["bar"] <= 49, (st["hscroll"], st["bar"]))
                    page.evaluate("window.__evaluations.pick('after')")
                    page.evaluate("window.__evaluations.pick('before')")
                    got = page.evaluate("""() => ({ s: window.__evaluations.state(), href: document.getElementById('compareGo').getAttribute('href'), dis: document.getElementById('compareGo').getAttribute('aria-disabled'),
                        checked: [...document.querySelectorAll('.ev-item input')].filter((i) => i.checked).length, notes: [...document.querySelectorAll('#go .cp-note')].length })""")
                    check(f"{tag}: two picked, the earlier is A: the link is /compare/before/after", got["s"]["ordered"] == ["before", "after"] and got["href"] == "../../compare/before/after" and got["dis"] is None
                          and got["checked"] == 2 and got["notes"] == 0, got)
                    page.click("#swapBtn")
                    sw = page.evaluate("document.getElementById('compareGo').getAttribute('href')")
                    check(f"{tag}: Swap turns A and B", sw == "../../compare/after/before", sw)
                    page.evaluate("window.__evaluations.pick('elsewhere')")
                    got = page.evaluate("({ s: window.__evaluations.state(), notes: [...document.querySelectorAll('#go .cp-note')].map((n) => n.textContent) })")
                    check(f"{tag}: a third pick drops the first picked (after), and two datasets are said to compare on the items they share",
                          got["s"]["picked"] == ["before", "elsewhere"] and any("Different datasets" in n for n in got["notes"]), got)
                    page.click("[data-view=list]")
                    rows = page.evaluate("[...document.querySelectorAll('.rl-item--row')].map((a) => [a.dataset.id, a.querySelector('input').checked])")
                    check(f"{tag}: the list has the same evaluations, still picked", rows == [[e["id"], e["id"] in ("before", "elsewhere")] for e in listing], rows)
                    page.fill("#q", "no such thing")
                    none = page.evaluate("({ n: document.querySelectorAll('.ev-item').length, t: document.querySelector('.rl-empty b')?.textContent, u: location.search })")
                    page.click(".rl-empty button")
                    check(f"{tag}: a search with no match says so and gives the way back; the address keeps the search",
                          none == {"n": 0, "t": "Nothing matches", "u": "?q=no+such+thing"} and page.evaluate("document.querySelectorAll('.ev-item').length") == len(listing), none)
                    page.click("#numbers > summary")
                    cells = page.evaluate("[...document.querySelector('#numbers tr[data-id=after]').cells].map((c) => c.textContent)")
                    after = next(e for e in listing if e["id"] == "after")
                    check(f"{tag}: Every number has the record's own: dataset, version, files changed, state, counts, load",
                          cells[1] == "profile-check rev 2" and "2 files changed since" in cells[2] and cells[4] == "complete" and cells[5:] == [num(v) for v in (after["items"], after["runs"], after["counts"]["pass"], after["counts"]["fail"],
                              after["counts"]["refused"], after["counts"]["no_verdict"] + after["counts"]["missing"], after["load"]["start"])], cells)
                    check(f"{tag}: still no sideways scroll with the table open", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                    if w == 1440 and scheme == "dark":
                        page.click("#compareGo")
                        page.wait_for_function("window.__compare && window.__compare.ready", timeout=120000)
                        check("the link opens the comparison page of the pair", page.url.endswith("/compare/before/elsewhere"), page.url)
                    page.close()
            b.close()
        check("GET /compare/<a>/<b> serves the page, /evaluations too", status_of(base, "/compare/before/after") == 200 and status_of(base, "/evaluations") == 200)
        check("... an evaluation that is not there is 404, an id that is not an id 400, a path in an id 404 or 400",
              status_of(base, "/compare/before/nope") == 404 and status_of(base, "/compare/before/bad%20id") == 400 and status_of(base, "/compare/before/..%2Fx") in (400, 404)
              and status_of(base, "/compare/before") == 404, [status_of(base, "/compare/before/nope"), status_of(base, "/compare/before/bad%20id")])
        host = urllib.parse.urlsplit(base)
        conn = http.client.HTTPConnection(host.hostname, host.port, timeout=30)
        conn.request("GET", "/evaluations/")
        r = conn.getresponse()
        check("a trailing slash goes to the page's own address", r.status == 301 and r.getheader("Location") == "../evaluations", (r.status, r.getheader("Location")))
        conn.close()
    finally:
        httpd.shutdown()

check.done()
