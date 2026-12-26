"""The training pages (RFC-0057 step 3) in headless Chromium, at 1440 and 390 px, dark and light: the list (newest import first, state with its word, the late
flag, a damaged folder marked and explained, a link to each run), and a run's page (state, trainer, the late flag, the model's sha, the recipe as submitted, one drawn
curve for every curve of curves.json whose points are pairs, the trainer's metrics and hardware under a heading that says they are the trainer's own words). The
body is the theme's surface, no horizontal scroll on a phone, no console error.
Run: cd apps/observatory && uv run python tests/test_training_pages.py"""

import json
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

import training_fixtures as F
from helpers import Checks, catalog, get, serve
from observatory.shots import launch

check = Checks("TRAINING PAGES")


def rgb(hexv):
    h = hexv.lstrip("#")
    return f"rgb({int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)})"


COMMON = """() => { const cs = (e) => e && getComputedStyle(e);
  return { hscroll: document.documentElement.scrollWidth > innerWidth, bg: cs(document.body).backgroundColor,
    surface0: getComputedStyle(document.documentElement).getPropertyValue('--surface-0').trim(), theme: document.documentElement.dataset.theme,
    headline: document.getElementById('headline').textContent, hfont: cs(document.getElementById('headline')).fontFamily, prov: document.getElementById('prov').textContent,
    nav: [...document.querySelectorAll('#topbar [data-slot=nav] a')].map((a) => [a.textContent, a.getAttribute('aria-current')]) }; }"""
LIST = """() => [...document.querySelectorAll('#list tbody tr')].map((tr) => ({ id: tr.dataset.id, damaged: tr.dataset.damaged === 'true', text: tr.textContent,
  badge: (tr.querySelector('.ui-badge .ui-word') || {}).textContent, late: !!tr.querySelector('[data-flag=late]'), flags: [...tr.querySelectorAll('[data-flag]')].map((f) => f.dataset.flag), href: (tr.querySelector('a') || {}).getAttribute('href'),
  mono: getComputedStyle(tr.querySelector('.cp-m')).fontFamily }))"""
RUN = """() => { const cs = (e) => e && getComputedStyle(e);
  const curves = [...document.querySelectorAll('.tr-curve')].map((f) => { const l = f.querySelector('.tr-line'); const r = f.querySelector('svg').getBoundingClientRect();
    return { name: f.dataset.curve, tag: l.tagName, points: l.getAttribute('points'), stroke: cs(l).stroke, w: r.width, h: r.height, caption: f.querySelector('figcaption').textContent,
      label: f.querySelector('svg').getAttribute('aria-label') }; });
  const kv = {}; document.querySelectorAll('#summary dt').forEach((dt) => { kv[dt.textContent] = dt.nextElementSibling.textContent; });
  const words = {}; document.querySelectorAll('#words dt').forEach((dt) => { words[dt.textContent] = dt.nextElementSibling.textContent; });
  return { curves, kv, words, hint: document.getElementById('curvehint').textContent, wordsHeading: document.getElementById('wordsh').textContent,
    wordsLabel: document.getElementById('wordslabel').textContent, wordsHidden: document.getElementById('wordssec').hidden, recipe: document.getElementById('recipe').textContent,
    badge: (document.querySelector('#stateBadge .ui-word') || {}).textContent, late: !!document.getElementById('lateBadge'), accent: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(),
    sub: document.getElementById('sub').textContent, bodyHidden: document.getElementById('body').hidden }; }"""


with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    data.mkdir()
    curves = {**F.CURVES, "Odd/not pairs": [1, 2, 3], "Flat": [[0, 5], [10, 5]], "One": [[3, 4]]}
    a = F.make_run(data, 1, imported_at="2026-12-26T12:00:00Z", curves=curves)
    b = F.make_run(data, 2, state="stopped_with_checkpoint", late=True, imported_at="2026-12-26T14:00:00Z", trainer={"name": "rented-box", "kind": "ssh"},
                   result_over={"trainer_metrics": None, "reported_hardware": None})
    big = F.make_run(data, 4, imported_at="2026-12-26T11:00:00Z", curves={"Big/200k": [[i, (i % 1000) / 10] for i in range(200000)]})
    nostore = F.make_run(data, 5, imported_at="2026-12-26T08:00:00Z", receipt_over={"models_written": False})
    bad = F.make_run(data, 3)
    (data / "training" / bad / "result.json").write_text("{not json")
    cat = catalog(data)
    cat.scan()
    httpd, base = serve(cat, follow=False)
    try:
        want = get(base, f"/api/v1/training/{a}")[1]
        with sync_playwright() as p:
            br = launch(p)
            for w, h in ((1440, 900), (390, 844)):
                for scheme in ("dark", "light"):
                    tag = f"{w} {scheme}"
                    def visit(path, ready, errs):
                        """A page of its own for each address (a navigation cancels the last page's font requests, which are not errors of the page left)."""
                        pg = br.new_page(viewport={"width": w, "height": h}, color_scheme=scheme)
                        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
                        pg.on("pageerror", lambda e: errs.append(str(e)))
                        pg.on("requestfailed", lambda r: errs.append("failed " + r.url))
                        pg.goto(base + path)
                        pg.wait_for_function(ready, timeout=60000)
                        return pg

                    LISTY, RUNY = "window.__training && window.__training.ready", "window.__trainingRun && window.__trainingRun.ready"
                    errs = []
                    page = visit("/training", LISTY, errs)
                    cm, rows = page.evaluate(COMMON), page.evaluate(LIST)
                    check(f"{tag} list: no console error, page error or failed request", errs == [], errs[:3])
                    check(f"{tag} list: one row per job-id folder, newest import first, the damaged one last", [r["id"] for r in rows] == [b, a, big, nostore, bad], [r["id"][:6] for r in rows])
                    check(f"{tag} list: the state is a badge with its word, the late flag is shown on the late run only",
                          [r["badge"] for r in rows] == ["stopped_with_checkpoint", "done", "done", "done", "damaged"] and [r["late"] for r in rows] == [True, False, False, False, False], rows[0])
                    check(f"{tag} list: a run whose model was not stored says so in its row, and no other row does",
                          [("model-not-stored" in r["flags"]) for r in rows] == [False, False, False, True, False] and "model not stored" in rows[3]["text"], rows[3]["text"])
                    check(f"{tag} list: a damaged folder says its code and why, and still links to its page",
                          rows[4]["damaged"] and "bad_json" in rows[4]["text"] and rows[4]["href"] == f"../../training/{bad}", rows[4]["text"])
                    check(f"{tag} list: each row links to its run, with the trainer, robot and model", rows[1]["href"] == f"../../training/{a}" and "this-laptop" in rows[1]["text"]
                          and "the-operator" in rows[1]["text"] and "duck" in rows[1]["text"] and want["receipt"]["model_sha256"][:12] in rows[1]["text"], rows[1]["text"])
                    check(f"{tag} list: the headline counts them, in the display face; the footer says Real and Not shown", cm["headline"].startswith("5 training runs")
                          and "IBM Plex Serif" in cm["hfont"] and "Real" in cm["prov"] and "Not shown" in cm["prov"], (cm["headline"], cm["hfont"]))
                    check(f"{tag} list: the bar names both pages and marks Training", cm["nav"] == [["Evaluations", None], ["Training", "page"]], cm["nav"])
                    check(f"{tag} list: the body is the theme's own --surface-0", cm["bg"] == rgb(cm["surface0"]) and cm["theme"] == scheme, (cm["bg"], cm["surface0"], cm["theme"]))
                    check(f"{tag} list: no horizontal scroll of the page", not cm["hscroll"])
                    page.click(f"#list tr[data-id='{a}'] a")
                    page.wait_for_function(RUNY, timeout=60000)
                    check(f"{tag} list: following a row's link opens that run's page", page.url.endswith(f"/training/{a}"), page.url)

                    page.close()
                    errs = []
                    page = visit(f"/training/{a}", RUNY, errs)
                    cm, run = page.evaluate(COMMON), page.evaluate(RUN)
                    check(f"{tag} run: no console error, page error or failed request", errs == [], errs[:3])
                    check(f"{tag} run: the headline names the run and its state; the state badge says done", run["badge"] == "done" and cm["headline"].startswith(f"Training run {a[:12]}: done")
                          and not run["late"], (cm["headline"], run["badge"]))
                    drawn = [c["name"] for c in run["curves"]]
                    check(f"{tag} run: a curve is drawn for every curve of curves.json that is pairs, in its order, and the one that is not is named as not drawn",
                          drawn == ["Train/mean_reward", "Train/mean_episode_length", "Episode_Termination/fell", "Flat", "One"] and "Odd/not pairs" in run["hint"]
                          and run["hint"].startswith("5 of 6 curves"), (drawn, run["hint"]))
                    c0 = run["curves"][0]
                    pts = [tuple(map(float, q.split(","))) for q in c0["points"].split()]
                    ys = [q[1] for q in pts]
                    check(f"{tag} run: a curve is a polyline of its points: one per point, left to right, y flipped (the best value highest), the accent's stroke",
                          len(pts) == 3 and pts[0][0] == 0 and pts[-1][0] == 300 and ys[0] == 100 and ys[-1] == 0 and ys[0] > ys[1] > ys[2] and c0["tag"] == "polyline"
                          and c0["stroke"] == rgb(run["accent"]) and c0["w"] > 100 and c0["h"] > 50, (c0["points"], c0["stroke"], run["accent"]))
                    check(f"{tag} run: a curve's caption has its name and last value", "Train/mean_reward" in c0["caption"] and "last 12.5" in c0["caption"], c0["caption"])
                    flat, one = run["curves"][3], run["curves"][4]
                    check(f"{tag} run: a flat curve is a line in the middle and a one-point curve a dot", set(q.split(",")[1] for q in flat["points"].split()) == {"50.00"} and one["tag"] == "circle",
                          (flat["points"], one["tag"]))
                    check(f"{tag} run: the summary has the trainer, owner, robot, layer, the model's sha and the lock",
                          "this-laptop" in run["kv"]["Trainer"] and "local" in run["kv"]["Trainer"] and run["kv"]["Model"] == want["receipt"]["model_sha256"] and run["kv"]["Robot"] == "duck"
                          and run["kv"]["Layer"] == "local_controller" and run["kv"]["Late"] == "no" and run["kv"]["Lock"] == "1" * 64 and "the-operator" in run["kv"]["Owner (the trainer's entry says)"], run["kv"])
                    check(f"{tag} run: the trainer's metrics and hardware are under a heading that says they are the trainer's own words",
                          run["wordsHeading"] == "The trainer's words" and "trainer's own words" in run["wordsLabel"] and "did not check" in run["wordsLabel"]
                          and "mean_reward" in run["words"]["Metrics"] and run["words"]["Hardware it reported"] == "a test machine" and not run["wordsHidden"], (run["wordsLabel"], run["words"]))
                    check(f"{tag} run: the recipe is shown as submitted", json.loads(run["recipe"]) == F.RECIPE)
                    check(f"{tag} run: the body is the theme's own --surface-0, and the footer says Real", cm["bg"] == rgb(cm["surface0"]) and cm["theme"] == scheme and "Real" in cm["prov"])
                    check(f"{tag} run: the bar marks Training", cm["nav"] == [["Evaluations", None], ["Training", "page"]], cm["nav"])
                    if w < 600:
                        check(f"{tag} run: no horizontal scroll on a phone", not cm["hscroll"])

                    page.close()
                    errs = []
                    page = visit(f"/training/{b}", RUNY, errs)
                    run = page.evaluate(RUN)
                    cm = page.evaluate(COMMON)
                    check(f"{tag} late run: the late flag is shown, a timed run that kept a checkpoint is not called a failure, a run with no trainer words has no such section",
                          run["late"] and run["badge"] == "stopped_with_checkpoint" and "late" in cm["headline"] and run["kv"]["Late"].startswith("yes") and "not a failure" in run["kv"]["State"]
                          and run["wordsHidden"] and "Owner (the trainer's entry says)" not in run["kv"], (run["kv"], cm["headline"]))
                    check(f"{tag} late run: no horizontal scroll", not cm["hscroll"])

                    page.close()
                    errs = []
                    page = visit(f"/training/{nostore}", RUNY, errs)
                    run = page.evaluate(RUN)
                    check(f"{tag} not stored: the run's page has a badge and a plain sentence that the model was not stored",
                          errs == [] and page.evaluate("!!document.getElementById('modelBadge')") and "not stored" in run["kv"]["Model not stored"] and "still running" in run["kv"]["Model not stored"] and "finishes it" in run["kv"]["Model not stored"], (errs[:2], run["kv"]))
                    page.close()
                    errs = []
                    page = visit(f"/training/{a}", RUNY, errs)
                    check(f"{tag} stored: a run with its model stored has no such badge or line",
                          not page.evaluate("!!document.getElementById('modelBadge')") and "Model not stored" not in page.evaluate(RUN)["kv"])
                    page.close()
                    errs = []
                    page = visit(f"/training/{big}", RUNY, errs)
                    run = page.evaluate(RUN)
                    n = len(run["curves"][0]["points"].split()) if run["curves"] else 0
                    check(f"{tag} 200k points: the curve is drawn (no stack overflow), thinned to about 2000 points, its ends kept, and the caption still counts all of them",
                          errs == [] and len(run["curves"]) == 1 and 1000 <= n <= 2100 and run["curves"][0]["points"].split()[0] == "0.00,100.00" and run["curves"][0]["points"].split()[-1].startswith("300.00,")
                          and "last 99.9" in run["curves"][0]["caption"] and page.evaluate("document.querySelector('.tr-range').textContent").startswith("200000 points · x 0 to 199999 · y 0 to 99.9"),
                          (errs[:2], n, run["hint"]))
                    page.close()
                    errs = []
                    page = visit(f"/training/{bad}", RUNY, errs)
                    run = page.evaluate(RUN)
                    cm = page.evaluate(COMMON)
                    check(f"{tag} damaged: the page says the folder is damaged, its code and why, and draws nothing",
                          cm["headline"] == "This training folder is damaged" and "bad_json" in run["sub"] and run["bodyHidden"] and not run["curves"], (cm["headline"], run["sub"]))
                    check(f"{tag} damaged: the only console error is the 409 the page is there to explain", [e for e in errs if "409" not in e] == [], errs[:3])
                    page.close()
            page = br.new_page(viewport={"width": 1440, "height": 900})
            page.goto(f"{base}/training/{'0' * 64}", wait_until="commit")
            check("an unknown id's page is the server's 404", get(base, f"/training/{'0' * 64}")[0] == 404)
            page.close()
            empty = Path(tmp) / "empty"
            empty.mkdir()
            ecat = catalog(empty)
            ecat.scan()
            httpd2, base2 = serve(ecat, follow=False)
            try:
                page = br.new_page(viewport={"width": 390, "height": 844})
                page.goto(f"{base2}/training")
                page.wait_for_function("window.__training && window.__training.ready", timeout=60000)
                check("no training folder: the page says there are none and lists nothing", page.evaluate("document.getElementById('headline').textContent") == "No training runs imported"
                      and page.evaluate(LIST) == [])
                page.close()
            finally:
                httpd2.shutdown()
            br.close()
    finally:
        httpd.shutdown()

check.done()
