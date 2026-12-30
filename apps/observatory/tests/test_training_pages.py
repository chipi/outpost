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
    nav: [...document.querySelectorAll('#topbar .ui-crumbs-section li a')].map((a) => [a.textContent, a.getAttribute('aria-current')]) }; }"""
LIST = """() => { const word = (m) => m && [...m.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join('');
  return [...document.querySelectorAll('#list .rl-item')].map((a) => ({ id: a.dataset.id, form: a.classList.contains('rl-item--tile') ? 'tile' : 'row', damaged: a.dataset.damaged === 'true', text: a.textContent,
    state: word(a.querySelector('.tr-state')), glyph: (a.querySelector('.tr-state .ui-glyph') || {}).textContent, late: !!a.querySelector('[data-flag=late]'), flags: [...a.querySelectorAll('[data-flag]')].map((f) => f.dataset.flag),
    href: a.getAttribute('href'), title: a.title, img: (a.querySelector('.rl-pic img') || {}).src ?? null, spark: (a.querySelector('.tr-spark') || { getAttribute: () => null }).getAttribute('aria-label') })); }"""
RUN = """() => { const cs = (e) => e && getComputedStyle(e);
  const word = (m) => m && [...m.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join('');
  const curves = [...document.querySelectorAll('.tr-curve')].map((f) => { const l = f.querySelector('.tr-line'); const r = f.querySelector('svg').getBoundingClientRect();
    return { name: f.dataset.curve, tag: l.tagName, points: l.getAttribute('points'), stroke: cs(l).stroke, w: r.width, h: r.height, caption: f.querySelector('figcaption').textContent, title: f.title,
      label: f.querySelector('svg').getAttribute('aria-label') }; });
  const kv = {}; document.querySelectorAll('#summary dt').forEach((dt) => { kv[dt.textContent] = dt.nextElementSibling.textContent; });
  const words = {}; document.querySelectorAll('#words dt').forEach((dt) => { words[dt.textContent] = dt.nextElementSibling.textContent; });
  return { curves, kv, words, hint: (document.getElementById('curvehint') || {}).textContent, wordsHeading: (document.querySelector('#wordssec summary') || {}).textContent,
    wordsLabel: (document.getElementById('wordslabel') || {}).textContent, wordsHidden: !document.getElementById('wordssec'), recipe: (document.getElementById('recipe') || {}).textContent,
    badge: word(document.getElementById('stateBadge')), panels: [...document.querySelectorAll('[data-panel]')].map((p) => p.dataset.panel), main: document.getElementById('chart').dataset.curve,
    facts: Object.fromEntries([...document.querySelectorAll('#facts dt')].map((dt) => [dt.textContent, dt.nextElementSibling.textContent])), face: !!document.querySelector('.tr-face img'), late: !!document.getElementById('lateBadge'), accent: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(),
    sub: document.getElementById('sub').textContent, bodyHidden: document.getElementById('body').hidden }; }"""


# the charts in front: what each says at the round they all stand at
CHARTS = """() => { const keys = (p) => Object.fromEntries([...document.querySelectorAll(`[data-panel=${p}] .tr-key`)].map((k) => [k.childNodes[1].textContent, k.querySelector('b').textContent]));
  return { round: document.querySelector('.tr-round span').textContent, read: document.querySelector('#chart .tr-read').textContent, ends: keys('endings'), time: keys('time'), len: document.querySelector('[data-panel=length] .tr-read').textContent,
    parts: [...document.querySelectorAll('[data-panel=endings] g')].map((g) => [g.dataset.series, g.querySelectorAll('rect').length, g.querySelectorAll('polygon').length]),
    paid: [...document.querySelectorAll('.tr-name')].map((n) => { const bar = n.nextElementSibling.nextElementSibling, i = bar.firstChild; return [n.textContent, bar.nextElementSibling.textContent, i.dataset.side, parseFloat(i.style.width)]; }),
    fills: [...document.querySelectorAll('[data-panel=endings] .tr-key i')].map((i) => getComputedStyle(i).backgroundColor), chart: [1, 2, 3].map((n) => getComputedStyle(document.documentElement).getPropertyValue(`--chart-${n}`).trim()),
    main: getComputedStyle(document.querySelector('#chart .tr-line')).stroke }; }"""
FULL = {"Train/mean_reward": [[0, -4], [1, 0], [2, 6]], "Train/mean_episode_length": [[0, 20], [1, 90], [2, 60]], "Train/mean_reward/time": [[5, -4], [10, 0], [16, 6]],
        "Episode_Termination/time_out": [[0, 0], [1, 1], [2, 3]], "Episode_Termination/obstacle_collision": [[0, 0], [1, 3], [2, 1]], "Episode_Termination/fell_over": [[0, 0], [1, 0], [2, 0]],
        "Episode_Reward/goal_arrival": [[0, 0], [1, 0], [2, 0.5]], "Episode_Reward/approach": [[0, -0.2], [1, -0.4], [2, -0.1]], "Episode_Reward/failure": [[0, 0], [1, 0], [2, 0]],
        "Perf/collection_time": [[0, 5], [1, 5], [2, 4]], "Perf/learning_time": [[0, 1], [1, 2], [2, 1.5]]}


with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    data.mkdir()
    curves = {**F.CURVES, "Odd/not pairs": [1, 2, 3], "Flat": [[0, 5], [10, 5]], "One": [[3, 4]]}
    a = F.make_run(data, 1, imported_at="2026-12-26T12:00:00Z", curves=curves)
    b = F.make_run(data, 2, state="stopped_with_checkpoint", late=True, imported_at="2026-12-26T14:00:00Z", trainer={"name": "rented-box", "kind": "ssh"},
                   result_over={"trainer_metrics": None, "reported_hardware": None})
    big = F.make_run(data, 4, imported_at="2026-12-26T11:00:00Z", curves={"Big/200k": [[i, (i % 1000) / 10] for i in range(200000)]})
    nostore = F.make_run(data, 5, imported_at="2026-12-26T08:00:00Z", receipt_over={"models_written": False})
    full = F.make_run(data, 6, imported_at="2026-12-26T07:00:00Z", curves=FULL)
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
                    check(f"{tag} list: opens as tiles, one per job-id folder, newest import first, the damaged one last", all(r["form"] == "tile" for r in rows) and [r["id"] for r in rows] == [b, a, big, nostore, full, bad], [r["id"][:6] for r in rows])
                    check(f"{tag} list: the state is a glyph and its word on the picture, the late flag is shown on the late run only",
                          [r["state"] for r in rows] == ["Stopped on time", "Finished", "Finished", "Finished", "Finished", "Damaged"] and all(r["glyph"] for r in rows) and [r["late"] for r in rows] == [True] + [False] * 5, rows[0])
                    check(f"{tag} list: a run whose model was not stored says so on its tile, and no other does",
                          [("model-not-stored" in r["flags"]) for r in rows] == [False, False, False, True, False, False] and "Model not stored" in rows[3]["text"], rows[3]["text"])
                    check(f"{tag} list: a damaged folder says its code and why, and still links to its page",
                          rows[5]["damaged"] and "bad_json" in rows[5]["text"] and rows[5]["href"] == f"../../training/{bad}" and rows[5]["img"] is None, rows[5])
                    check(f"{tag} list: each tile links to its run, with a plain name, the trainer, the owner, the job, the robot's picture and its reward as a line", rows[1]["href"] == f"../../training/{a}" and "this-laptop" in rows[1]["text"]
                          and "the-operator" in rows[1]["text"] and "Microduck: driving past obstacles" in rows[1]["text"] and a in rows[1]["title"]
                          and (rows[1]["img"] or "").endswith("/api/v1/robots/duck/picture") and rows[1]["spark"] == "Reward per try: from -37.3 to 12.5", rows[1])
                    page.wait_for_function("[...document.querySelectorAll('#list .rl-pic img')].every(i => i.complete)", timeout=20000)
                    check(f"{tag} list: the robot's picture is one the server has", page.evaluate(f"document.querySelector('[data-id=\"{a}\"] .rl-pic img').naturalWidth") > 0)
                    check(f"{tag} list: the headline counts them, in the text face; the footer says Real and Not shown", cm["headline"] == "6 trainings"
                          and "IBM Plex Sans" in cm["hfont"] and "Real" in cm["prov"] and "Not shown" in cm["prov"], (cm["headline"], cm["hfont"]))
                    check(f"{tag} list: the bar's section menu names both pages and marks Training", [x for x in cm["nav"] if x[0] != "Runs"] == [["Training", "page"], ["Evaluations", None]], cm["nav"])
                    check(f"{tag} list: the body is the theme's own --surface-0", cm["bg"] == rgb(cm["surface0"]) and cm["theme"] == scheme, (cm["bg"], cm["surface0"], cm["theme"]))
                    check(f"{tag} list: no horizontal scroll of the page", not cm["hscroll"])
                    page.click("[data-view=list]")
                    listed = page.evaluate(LIST)
                    check(f"{tag} list: List shows the same trainings as rows, with the same state and flags", [(r["id"], r["state"], r["flags"]) for r in listed] == [(r["id"], r["state"], r["flags"]) for r in rows]
                          and all(r["form"] == "row" for r in listed), listed[0])
                    check(f"{tag} list: no horizontal scroll as rows", not page.evaluate(COMMON)["hscroll"])
                    page.fill("#q", "rented")
                    check(f"{tag} list: the search keeps what has the words, and the address keeps the search", [r["id"] for r in page.evaluate(LIST)] == [b] and "q=rented" in page.url, page.url)
                    page.fill("#q", "no such words")
                    check(f"{tag} list: a search with no answer says so and offers everything back", page.evaluate(LIST) == [] and "Nothing matches" in page.inner_text("#list"))
                    page.click("#list button")
                    check(f"{tag} list: ... and brings it back", len(page.evaluate(LIST)) == 6 and "q=" not in page.url, page.url)
                    page.click("[data-view=grid]")
                    page.click(f"#list [data-id='{a}']")
                    page.wait_for_function(RUNY, timeout=60000)
                    check(f"{tag} list: following a row's link opens that run's page", page.url.endswith(f"/training/{a}"), page.url)
                    page.evaluate("localStorage.clear()")

                    page.close()
                    errs = []
                    page = visit(f"/training/{a}", RUNY, errs)
                    cm, run = page.evaluate(COMMON), page.evaluate(RUN)
                    check(f"{tag} run: no console error, page error or failed request", errs == [], errs[:3])
                    check(f"{tag} run: the headline names it in plain words with the state under it; the job is in the bar, and the robot is pictured", run["badge"] == "Finished" and cm["headline"] == "Microduck: driving past obstacles" and a[:8] in page.inner_text("#topbar") and run["face"]
                          and not run["late"], (cm["headline"], run["badge"]))
                    check(f"{tag} run: in front are the reward, large, and the charts this training has numbers for; every other curve waits in its fold", run["main"] == "Train/mean_reward" and run["panels"] == ["length"]
                          and run["curves"] == [] and run["facts"]["Rounds"] == "200" and run["facts"]["Trained on"] == "this-laptop", (run["panels"], run["facts"]))
                    page.click("#more > summary")
                    page.wait_for_function("document.querySelectorAll('.tr-curve').length > 0")
                    run = page.evaluate(RUN)
                    drawn = sorted(c["name"] for c in run["curves"])
                    run["curves"].sort(key=lambda c: list(curves).index(c["name"]))
                    check(f"{tag} run: a curve is drawn for every curve of curves.json that is pairs, and the one that is not is named as not drawn",
                          drawn == sorted(["Train/mean_reward", "Train/mean_episode_length", "Episode_Termination/fell", "Flat", "One"]) and "Odd/not pairs" in run["hint"]
                          and run["hint"].startswith("5 of 6 charts"), (drawn, run["hint"]))
                    c0 = run["curves"][0]
                    pts = [tuple(map(float, q.split(","))) for q in c0["points"].split()]
                    ys = [q[1] for q in pts]
                    check(f"{tag} run: a curve is a polyline of its points: one per point, left to right, y flipped (the best value highest), the accent's stroke",
                          len(pts) == 3 and pts[0][0] == 0 and pts[-1][0] == 300 and ys[0] == 100 and ys[-1] == 0 and ys[0] > ys[1] > ys[2] and c0["tag"] == "polyline"
                          and c0["stroke"] == rgb(run["accent"]) and c0["w"] > 100 and c0["h"] > 50, (c0["points"], c0["stroke"], run["accent"]))
                    check(f"{tag} run: a curve's caption has its plain name and last value, and its title the trainer's own name", c0["caption"] == "Reward per try12.5" and c0["title"] == "Train/mean_reward", (c0["caption"], c0["title"]))
                    page.click("[data-pick=Flat]")
                    check(f"{tag} run: picking a curve makes it the large one, says so, and the address keeps it", page.evaluate(RUN)["main"] == "Flat" and page.get_attribute("[data-pick=Flat]", "aria-pressed") == "true" and "chart=Flat" in page.url, page.url)
                    page.click("#numbers > summary")
                    page.wait_for_selector("#numbers td")
                    cells = page.evaluate("[...document.querySelectorAll('#numbers tr')].map(r => [...r.children].map(c => c.textContent))")
                    check(f"{tag} run: the numbers are there as a table too, a row a round", cells[0][:3] == ["Round", "Reward per try", "Steps before a try ends"] and [r[:3] for r in cells[1:]] == [["0", "-37.3", "20"], ["100", "-5.2", "180"], ["199", "12.5", "410"]], cells)
                    flat, one = run["curves"][3], run["curves"][4]
                    check(f"{tag} run: a flat curve is a line in the middle and a one-point curve a dot", set(q.split(",")[1] for q in flat["points"].split()) == {"50.00"} and one["tag"] == "circle",
                          (flat["points"], one["tag"]))
                    check(f"{tag} run: the summary has the trainer, owner, robot, layer, the model's sha and the lock",
                          "this-laptop" in run["kv"]["Trainer"] and "local" in run["kv"]["Trainer"] and run["kv"]["Model"] == want["receipt"]["model_sha256"] and run["kv"]["Robot"] == "duck"
                          and run["kv"]["Layer"] == "local_controller" and run["kv"]["Late"] == "no" and run["kv"]["Lock"] == "1" * 64 and "the-operator" in run["kv"]["Owner (the trainer's entry says)"], run["kv"])
                    check(f"{tag} run: the trainer's metrics and hardware are under a heading that says they are the trainer's own words",
                          run["wordsHeading"].startswith("The trainer's words") and "trainer's own words" in run["wordsLabel"] and "did not check" in run["wordsLabel"]
                          and "mean_reward" in run["words"]["Metrics"] and run["words"]["Hardware it reported"] == "a test machine" and not run["wordsHidden"], (run["wordsLabel"], run["words"]))
                    check(f"{tag} run: the recipe is shown as submitted", json.loads(run["recipe"]) == F.RECIPE)
                    check(f"{tag} run: the body is the theme's own --surface-0, and the footer says Real", cm["bg"] == rgb(cm["surface0"]) and cm["theme"] == scheme and "Real" in cm["prov"])
                    check(f"{tag} run: the bar marks Training", [x for x in cm["nav"] if x[0] != "Runs"] == [["Training", "page"], ["Evaluations", None]], cm["nav"])
                    if w < 600:
                        check(f"{tag} run: no horizontal scroll on a phone", not cm["hscroll"])

                    page.close()
                    errs = []
                    page = visit(f"/training/{full}", RUNY, errs)
                    run, ch = page.evaluate(RUN), page.evaluate(CHARTS)
                    check(f"{tag} charts: how its tries end, what earned and what cost, how long and where the time went, each for what the trainer reported", errs == [] and run["panels"] == ["endings", "rewards", "length", "time"]
                          and "fell over" not in run["facts"] and run["facts"]["Reached the goal"] == "yes, in some tries", (errs[:2], run["panels"], run["facts"]))
                    check(f"{tag} charts: they open at the last round: an ending is its share of that round's endings", ch["round"] == "Round 2, the last" and ch["read"] == "6 at round 2"
                          and ch["ends"] == {"Ran out of time": "75%", "Hit an obstacle": "25%", "Fell over": "0%"} and ch["len"] == "60 steps" and ch["time"] == {"Driving": "4", "Learning": "1.5"}, ch)
                    check(f"{tag} charts: a round where no try ended has no column, and a way no try ended has none at all", ch["parts"] == [["Ran out of time", 2, 0], ["Hit an obstacle", 2, 0]], ch["parts"])
                    paid = {r[0]: r[1:] for r in ch["paid"]}
                    check(f"{tag} charts: what earned is right of zero and what cost is left, to one scale over every round", paid["Reaching the goal"] == ["0.5", "earned", 50] and paid["Approaching the goal"] == ["-0.1", "cost", 10] and paid["Failing"][0] == "0" and paid["Failing"][2] == 0, paid)
                    check(f"{tag} charts: the colours are the theme's chart colours, by what a thing is", ch["fills"] == [rgb(c) for c in ch["chart"]] and "tr-sign" in ch["main"], (ch["fills"], ch["chart"], ch["main"]))
                    page.focus("#round")
                    page.keyboard.press("ArrowLeft")
                    ch = page.evaluate(CHARTS)
                    check(f"{tag} charts: the arrow keys move every chart to the round before", ch["round"] == "Round 1" and ch["read"] == "0 at round 1" and ch["ends"] == {"Ran out of time": "25%", "Hit an obstacle": "75%", "Fell over": "0%"}
                          and ch["len"] == "90 steps" and dict((r[0], r[1]) for r in ch["paid"])["Approaching the goal"] == "-0.4", ch)
                    page.keyboard.press("ArrowLeft")
                    ch = page.evaluate(CHARTS)
                    check(f"{tag} charts: a round where no try ended says no share", set(ch["ends"].values()) == {"–"} and page.inner_text("[data-panel=endings] .tr-read") == "no try ended", ch["ends"])
                    page.locator("[data-panel=length] .tr-plot").hover(position={"x": 4, "y": 20})
                    page.locator("[data-panel=length] .tr-plot").hover(position={"x": page.locator("[data-panel=length] .tr-plot").bounding_box()["width"] - 4, "y": 20})
                    check(f"{tag} charts: pointing at one chart moves all of them", page.evaluate(CHARTS)["round"] == "Round 2, the last", page.evaluate(CHARTS)["round"])
                    page.keyboard.press("Escape")
                    page.click("#paletteBtn")
                    page.wait_for_selector("[role=dialog] input, dialog input", timeout=20000)
                    page.keyboard.type("first round")
                    page.keyboard.press("Enter")
                    page.wait_for_function("document.querySelector('.tr-round span').textContent === 'Round 0'", timeout=10000)
                    check(f"{tag} charts: Commands takes every chart to the first round", errs == [] and page.evaluate(CHARTS)["read"] == "-4 at round 0", (errs[:2], page.evaluate(CHARTS)["read"]))
                    check(f"{tag} charts: no horizontal scroll", not page.evaluate(COMMON)["hscroll"])

                    page.close()
                    errs = []
                    page = visit(f"/training/{b}", RUNY, errs)
                    run = page.evaluate(RUN)
                    cm = page.evaluate(COMMON)
                    check(f"{tag} late run: the late flag is shown, a timed run that kept a checkpoint is not called a failure, a run with no trainer words has no such section",
                          run["late"] and run["badge"] == "Stopped on time" and "Late" in run["sub"] and run["kv"]["Late"].startswith("yes") and "not a failure" in run["kv"]["State"]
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
                    page.click("#more > summary")
                    page.wait_for_function("document.querySelectorAll('.tr-groups .tr-curve').length > 0")
                    run = page.evaluate(RUN)
                    run["curves"] = [c for i, c in enumerate(run["curves"]) if i == 0]
                    n = len(run["curves"][0]["points"].split()) if run["curves"] else 0
                    check(f"{tag} 200k points: the curve is drawn (no stack overflow), thinned to about 2000 points, its ends kept, and the caption still counts all of them",
                          errs == [] and len(run["curves"]) == 1 and 1000 <= n <= 2100 and run["curves"][0]["points"].split()[0] == "0.00,100.00" and run["curves"][0]["points"].split()[-1].startswith("300.00,")
                          and "99.9" in run["curves"][0]["caption"] and page.evaluate("document.querySelector('.tr-range').textContent") == "Big/200k · 200000 points · y 0 to 99.9" and page.inner_text(".tr-round").startswith("Round 199999"),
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
                check("no training folder: the page says there are none and lists nothing", page.evaluate("document.getElementById('headline').textContent") == "No trainings yet"
                      and page.evaluate(LIST) == [])
                page.close()
            finally:
                httpd2.shutdown()
            br.close()
    finally:
        httpd.shutdown()

check.done()
