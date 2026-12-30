"""The look-and-feel guards of the shared UI kit (step 4.5, units U2 and U3) in headless Chromium: the pages load IBM Plex Sans from the shared
/lib/fonts; every libs/web module (outside vendor/) imports clean; status.js maps what the plan says and every status has a glyph and a word; the
badge shows glyph, word and the status colour; .num is tabular; a button is 24 px tall compact and 36 px regular; reduced motion zeroes the
durations (and setMotion overrides the system); a stale value is dimmed and says its age; mountTopBar fills the brand and nav and leaves STOP alone.
U10 (the Observatory restyle): shell.css has no hex and uses no old token name; the page is compact; at 1440 px no top-bar control is clipped or
wraps, even with long names; a runs list of 5 benign and 1 abnormal verdict shows exactly one coloured verdict (glyph and word, never colour alone);
the live indicator is --status-live, not the error colour; under reduced motion .live-dot has no animation; the theme is read from the legacy
miniview.theme and written to rl.theme.
Run: cd apps/observatory && uv run python tests/test_look_ui_pages.py"""

import re
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, T0_NS, boot, catalog, make_run, scene, serve, tick
from observatory.shots import launch

check = Checks("LOOK UI PAGES")
LIB = Path(__file__).resolve().parents[3] / "libs" / "web"
SHELL_CSS = Path(__file__).resolve().parents[1] / "web" / "shell" / "shell.css"
HEAD = [(0.0, "epoch", {"map_to_world": [1.0, 0.0, 0.0]})]
# the names tokens v2 replaced (U26 took the aliases out; test_tokens.py bans them everywhere): shell.css must use the new ones
OLD_NAMES = ["--bg-app", "--bg-viewport", "--bg-panel", "--bg-header", "--bg-field", "--bg-hover", "--bg-selected", "--bg-shead", "--bg-shead-hover", "--bg-press",
             "--border", "--border-strong", "--border-hover", "--text", "--text-dim", "--text-faint", "--on-accent", "--warn", "--error", "--ok", "--hair",
             "--hair-2", "--hair-3", "--hair-4", "--hair-5", "--veil", "--shadow", "--scrim", "--tip-bg", "--range-bar", "--range-knob", "--check-border",
             "--c-belief", "--c-truth", "--c-plan", "--c-obst", "--c-drop", "--c-floor", "--c-ob", "--c-over", "--c-box", "--c-occ", "--c-free", "--c-x", "--c-y",
             "--c-z", "--c-gap", "--draw-grid", "--draw-label", "--draw-rel", "--draw-sel", "--box-fill", "--gap-hatch", "--ui", "--mono"]

# the plan's verdict mapping (docs/wip/LOOK-AND-FEEL-PLAN.md, "Frozen contracts"), written out value by value
VERDICTS = {
    "ok": ["reached", "done", "evaluated"], "info": ["running", "queued"],
    "neutral": ["ended", "no_frontier_left", "cancelled", "refused", "not_found", "stopped"],
    "warn": ["timeout", "stalled"], "alert": ["stopped_by_guardrail", "trapped"], "error": ["failed", "interrupted"],
}
STATUSES = ["ok", "info", "warn", "alert", "error", "unknown", "stale", "neutral", "live", "offline"]

PAGE = """<!doctype html><html data-theme="dark"><head>
<link rel="stylesheet" href="/lib/tokens.css"><link rel="stylesheet" href="/lib/fonts/fonts.css"><link rel="stylesheet" href="/lib/ui.css">
</head><body>
<span id="badge" class="ui-badge" data-status="warn"><span class="ui-glyph" aria-hidden="true">G</span><span class="ui-word">W</span></span>
<span id="num" class="num">0123</span>
<button id="btn" class="ui-btn">Go</button><button id="btnp" class="ui-btn ui-btn--primary">Run</button><input id="inp" class="ui-input">
<span id="stale" class="ui-stale"><span class="ui-stale-value num">12.4</span><span class="ui-stale-age">5 s ago</span></span>
<div id="probe" style="transition-duration: var(--dur-base)"></div>
<header id="bar" class="ui-topbar"><span data-slot="brand"></span><nav data-slot="nav"></nav><span data-slot="theme"></span>
<span class="stops"><button id="stop" data-stop>STOP</button></span></header>
</body></html>"""

EVAL_ALL = """async (names) => {
  const out = [];
  for (const n of names) {
    const errs = [];
    const onErr = (e) => errs.push(String(e.message || e.reason));
    addEventListener('error', onErr); addEventListener('unhandledrejection', onErr);
    try { await import('/lib/' + n); } catch (e) { errs.push(String(e)); }
    removeEventListener('error', onErr); removeEventListener('unhandledrejection', onErr);
    out.push([n, errs]);
  }
  return out;
}"""

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
    cat = catalog(Path(tmp) / "data")
    cat.put_scene(scene("apartment"))
    cat.scan()
    httpd, base = serve(cat, follow=False)
    b = launch(p)
    page = b.new_page()
    page.set_default_timeout(8000)
    console = []
    page.on("console", lambda m: console.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: console.append(str(e)))
    for path in ("/web/three/",):
        page.goto(base + path)
        loaded = page.evaluate("document.fonts.load('400 14px \"IBM Plex Sans\"').then(l => l.length)")
        check(f"{path}: the page loads IBM Plex Sans from the shared /lib/fonts", loaded > 0, loaded)
        family = page.evaluate("getComputedStyle(document.body).fontFamily")
        check(f"{path}: the body font-family starts with IBM Plex Sans", family.startswith("\"IBM Plex Sans\""), family)

    # every libs/web module outside vendor/ imports without an error (later units reuse this check, so a new module is covered by being there)
    mods = sorted(str(f.relative_to(LIB)) for f in LIB.rglob("*.js") if "vendor" not in f.relative_to(LIB).parts)
    check("libs/web has modules to import (status, motion, brand at least)", {"status.js", "motion.js", "brand.js"} <= set(mods), mods)
    page.goto(base + "/web/three/")
    console.clear()
    for name, errs in page.evaluate(EVAL_ALL, mods):
        check(f"lib/{name}: imports without an error", not errs, errs)
    check("no console error while the modules imported", not console, console)

    # the kit page: the same origin, so /lib/ resolves
    page.set_content(PAGE)
    page.wait_for_load_state("load")
    settle = "Promise.all(document.getAnimations().filter((a) => a.effect.getComputedTiming().iterations !== Infinity).map((a) => a.finished)).then(() => true)"   # a control restyled by a late stylesheet or a theme change transitions first
    page.evaluate(settle)
    st ="import('/lib/status.js')"
    values = [v for vs in VERDICTS.values() for v in vs]
    table = page.evaluate(f"{st}.then(m => Object.fromEntries({values!r}.map(v => [v, m.statusOf('verdict', v)])))")
    want = {v: s for s, vs in VERDICTS.items() for v in vs}
    check("statusOf('verdict', v) equals the plan's mapping, value by value", table == want, {k: v for k, v in table.items() if want.get(k) != v})
    gs = page.evaluate(f"{st}.then(m => Object.fromEntries({values!r}.map(v => [v, m.statusOf('goal_state', v)])))")
    check("goal_state uses the verdict mapping", gs == want)
    info = page.evaluate(f"{st}.then(m => ({{all: m.STATUS, glyphs: m.STATUS.map(s => m.glyph(s)), words: m.STATUS.map(s => m.label(s)), vars: m.STATUS.map(s => m.statusVar(s))}}))")
    check("STATUS is the contract's ten, in order", info["all"] == STATUSES, info["all"])
    check("every status has a glyph, and the glyphs differ", all(info["glyphs"]) and len(set(info["glyphs"])) == len(STATUSES), info["glyphs"])
    check("every status has a word, and the words differ", all(info["words"]) and len(set(info["words"])) == len(STATUSES), info["words"])
    check("statusVar names the status token", info["vars"] == [f"var(--status-{s})" for s in STATUSES], info["vars"])
    odd = page.evaluate(f"{st}.then(m => [m.statusOf('verdict', 'nonsense'), m.statusOf('nokind', 'reached'), m.statusOf('verdict', undefined), m.statusOf('verdict', 'constructor'),"
                        " m.statusOf('constructor', 'x'), m.statusOf('severity', 'bogus'), m.glyph('bogus'), m.label('bogus')])")
    check("an unknown value, kind or status maps to unknown", odd[:6] == ["unknown"] * 6 and odd[6:] == ["?", "unknown"], odd)
    others = page.evaluate(f"{st}.then(m => [m.statusOf('severity', 'critical'), m.statusOf('severity', 'major'), m.statusOf('severity', 'minor'), m.statusOf('severity', 'info'),"
                           " m.statusOf('event', 'cliff_stop'), m.statusOf('event', 'reflex_stop'), m.statusOf('event', 'reached'), m.statusOf('event', 'leg'),"
                           " m.statusOf('conn', 'live'), m.statusOf('conn', 'reconnecting'), m.statusOf('conn', 'lost'), m.statusOf('conn', 'offline'), m.statusOf('conn', 'online')])")
    check("severity, event and conn map as the apps show them today (reconnecting is an error; lost and offline are the offline status)", others == ["error", "error", "warn", "neutral", "error", "alert", "ok", "neutral", "live", "error", "offline", "offline", "ok"], others)

    # the badge: glyph, word, and the colours of the status token
    for theme in ("dark", "light"):
        page.evaluate(f"document.documentElement.dataset.theme = '{theme}'")
        for s in STATUSES:
            r = page.evaluate("""async (s) => {
              const m = await import('/lib/status.js'), b = document.getElementById('badge');
              b.dataset.status = s; b.querySelector('.ui-glyph').textContent = m.glyph(s); b.querySelector('.ui-word').textContent = m.label(s);
              const probe = (v) => { const d = document.createElement('i'); d.style.color = v; document.body.append(d); const c = getComputedStyle(d).color; d.remove(); return c; };
              const g = getComputedStyle(b.querySelector('.ui-glyph')), w = getComputedStyle(b.querySelector('.ui-word')), cs = getComputedStyle(b);
              return {glyph: b.querySelector('.ui-glyph').textContent, word: b.querySelector('.ui-word').textContent,
                      glyphOk: g.color === probe(s === 'live' ? 'var(--status-live-mark)' : `var(--status-${s})`), wordOk: w.color === probe(`var(--status-${s}-on)`), bgOk: cs.backgroundColor === probe(`var(--status-${s}-soft)`)};
            }""", s)
            mark = "--status-live-mark (UXS-003: live's yellow is under 3:1 on the light surfaces)" if s == "live" else f"--status-{s}"
            check(f"badge {s} ({theme}): a glyph, a word, the glyph in {mark}, the word in -on, the ground -soft",
                  bool(r["glyph"] and r["word"]) and r["glyphOk"] and r["wordOk"] and r["bgOk"], r)
    page.evaluate("document.documentElement.dataset.theme = 'dark'")

    f = page.evaluate("(() => { const c = getComputedStyle(document.getElementById('num')); return [c.fontVariantNumeric, c.fontFamily]; })()")
    check(".num computes tabular-nums and the --font-num face", "tabular-nums" in f[0] and f[1].startswith("\"IBM Plex Sans\""), f)

    # density: the control height is the token's
    for density, h in (("compact", 24), ("regular", 36)):
        page.evaluate(f"document.documentElement.dataset.density = '{density}'")
        got = page.evaluate("[document.getElementById('btn').getBoundingClientRect().height, document.getElementById('inp').getBoundingClientRect().height]")
        check(f"density {density}: a button and an input are {h} px tall", got == [h, h], got)
        bar = page.evaluate("Math.round(document.getElementById('bar').getBoundingClientRect().height)")
        check(f"density {density}: the bar is 48 px tall (UXS-003), whatever the control height", bar == 48, bar)
    page.evaluate(settle)
    bc = page.evaluate("getComputedStyle(document.getElementById('inp')).borderTopColor")
    want_bc = page.evaluate("(() => { const d = document.createElement('i'); d.style.color = 'var(--control-border)'; document.body.append(d); return getComputedStyle(d).color; })()")
    check("an input's border is --control-border", bc == want_bc, [bc, want_bc])

    # motion: the system's reduced-motion, the page's choice over it
    dur = "getComputedStyle(document.getElementById('probe')).transitionDuration"
    btn_dur = "getComputedStyle(document.getElementById('btn')).transitionDuration"
    page.emulate_media(reduced_motion="no-preference")
    check("no reduced-motion request: --dur-base resolves to 0.16s", page.evaluate(dur) == "0.16s", page.evaluate(dur))
    page.emulate_media(reduced_motion="reduce")
    check("prefers-reduced-motion: reduce zeroes --dur-base", page.evaluate(dur) == "0s", page.evaluate(dur))
    check("... and a button's transitions with it", set(page.evaluate(btn_dur).split(", ")) == {"0s"}, page.evaluate(btn_dur))
    mo = "import('/lib/motion.js')"
    check("reducedMotion() is true under the system's request", page.evaluate(f"{mo}.then(m => m.reducedMotion())") is True)
    check("ms('--dur-base') is 0 under it", page.evaluate(f"{mo}.then(m => m.ms('--dur-base'))") == 0)
    full = page.evaluate(f"{mo}.then(m => {{ m.setMotion('full'); return [m.reducedMotion(), m.ms('base'), document.documentElement.dataset.motion, localStorage.getItem('rl.motion')]; }})")
    check("setMotion('full') overrides the system: durations back, data-motion and rl.motion written", full == [False, 160, "full", "full"], full)
    check("... in CSS too", page.evaluate(dur) == "0.16s", page.evaluate(dur))
    auto = page.evaluate(f"{mo}.then(m => {{ m.setMotion('auto'); return [m.reducedMotion(), document.documentElement.dataset.motion ?? null, localStorage.getItem('rl.motion')]; }})")
    check("setMotion('auto') hands it back to the system", auto == [True, None, "auto"], auto)
    page.emulate_media(reduced_motion="no-preference")
    red = page.evaluate(f"{mo}.then(m => {{ m.setMotion('reduce'); return [m.reducedMotion(), m.ms('--dur-slow')]; }})")
    check("setMotion('reduce') forces it with no system request", red == [True, 0] and page.evaluate(dur) == "0s", red)
    seen = page.evaluate(f"{mo}.then(m => {{ const got = []; const off = m.onChange((r) => got.push(r)); m.setMotion('full'); off(); m.setMotion('reduce'); return got; }})")
    check("onChange reports a change once, and its stop function stops it", seen == [False], seen)
    check("setMotion refuses a mode that is not one of the three", page.evaluate(f"{mo}.then(m => {{ try {{ m.setMotion('fast'); return false; }} catch (e) {{ return e instanceof RangeError; }} }})") is True)
    page.evaluate(f"{mo}.then(m => m.setMotion('auto'))")

    # a solid primary button: --accent fill, --accent-on text, --accent-hover under the pointer
    prim = lambda: page.evaluate("""(() => { const probe = (v) => { const d = document.createElement('i'); d.style.color = v; document.body.append(d); const c = getComputedStyle(d).color; d.remove(); return c; };
      const s = getComputedStyle(document.getElementById('btnp'));
      return {bg: s.backgroundColor, fg: s.color, accent: probe('var(--accent)'), on: probe('var(--accent-on)'), hover: probe('var(--accent-hover)')}; })()""")
    page.evaluate(settle)
    pr = prim()
    check("a primary button is a solid --accent fill with --accent-on text", pr["bg"] == pr["accent"] and pr["fg"] == pr["on"], pr)
    page.hover("#btnp")
    page.evaluate(settle)
    pr = prim()
    check("... and --accent-hover under the pointer", pr["bg"] == pr["hover"] and pr["hover"] != pr["accent"], pr)
    page.mouse.move(0, 0)

    # a stale value: the value dimmed, the age said
    sv = page.evaluate("""(() => { const v = getComputedStyle(document.querySelector('#stale .ui-stale-value')), a = document.querySelector('#stale .ui-stale-age');
      return {opacity: +v.opacity, age: a.textContent, shown: a.getBoundingClientRect().width > 0}; })()""")
    check("a stale value is dimmed and shows its age", sv["opacity"] < 1 and sv["age"] == "5 s ago" and sv["shown"], sv)

    # the top bar fills brand and nav and leaves STOP alone
    before = page.evaluate("(() => { const s = document.getElementById('stop'); window.__stop = s; return [s.parentNode.outerHTML, [...s.parentNode.parentNode.children].indexOf(s.parentNode)]; })()")
    res = page.evaluate("""import('/lib/brand.js').then((m) => {
      const bar = document.getElementById('bar'), stop = document.getElementById('stop');
      m.mountTopBar(bar, {app: 'observatory', nav: [{label: 'Runs', href: '/runs', current: true}, {label: 'Robots', href: '/robots'}]});
      const cs = getComputedStyle(stop), host = stop.parentNode;
      return {brand: bar.querySelector('[data-slot=brand] a.ui-brand').getAttribute('aria-label'), href: bar.querySelector('[data-slot=brand] a').getAttribute('href'),
              nav: [...bar.querySelectorAll('[data-slot=nav] a')].map((a) => a.textContent + ':' + (a.getAttribute('aria-current') || '')),
              same: stop === window.__stop && stop.isConnected, html: host.outerHTML, index: [...host.parentNode.children].indexOf(host),
              visible: cs.display !== 'none' && cs.visibility !== 'hidden' && stop.getBoundingClientRect().width > 0 && !stop.hidden && !stop.disabled,
              apps: Object.entries(m.APPS).map(([k, v]) => k + ':' + v.name + ':' + v.href)};
    })""")
    check("mountTopBar fills the brand slot with a mark linking the app's address, named by aria-label", res["brand"] == "Observatory" and res["href"] == "/", [res["brand"], res["href"]])
    check("... and the nav slot, the current page marked", res["nav"] == ["Runs:page", "Robots:"], res["nav"])
    check("... and leaves the [data-stop] node as it was: the same node, same markup, same place, not hidden",
          res["same"] and res["html"] == before[0] and res["index"] == before[1] and res["visible"], [res["same"], res["index"], before[1], res["visible"]])
    mark = page.evaluate("""(() => { const m = document.querySelector('#bar [data-slot=brand] a.ui-brand .ui-brand-mark'); if (!m) return null; const c = getComputedStyle(m);
      const p = document.createElement('i'); p.style.color = 'var(--accent)'; document.body.append(p); const accent = getComputedStyle(p).color; p.remove();
      return {w: c.width, h: c.height, ring: c.borderTopColor, accent, radius: c.borderRadius, bg: c.backgroundImage, hidden: m.getAttribute('aria-hidden')}; })()""")
    check("the brand link carries the kit's mark (UXS-003): 16 px, a round ring in --accent with a dot, hidden from a screen reader",
          mark is not None and mark["w"] == "16px" and mark["h"] == "16px" and mark["ring"] == mark["accent"] and mark["radius"] == "50%"
          and mark["bg"].startswith("radial-gradient") and mark["hidden"] == "true", mark)
    hrefs = page.evaluate("""import('/lib/brand.js').then((m) => {
      const at = (p) => new URL(p, 'http://h/'), of = (key, where) => m.hrefOf(key, at(where));
      return [of('control', '/'), of('control', '/control/'), of('observatory', '/'), of('observatory', '/control/'),
              of('control', '/edge/control/'), of('observatory', '/edge/control/'), of('workshop', '/edge/control/'), of('observatory', '/edge/'),
              of('workshop', '/workshop/'), of('observatory', '/workshop/'), of('control', '/workshop/')]; })""")
    check("a link is worked out from the mount the library was loaded from, whatever prefix is above it: Mission Control is its own root on its own port and the Observatory's control/ "
          "behind it; the Observatory is that root; the Workshop is the same as Mission Control",
          hrefs == ["/", "/control/", "/", "/", "/edge/control/", "/edge/", "/edge/workshop/", "/edge/", "/workshop/", "/", "/control/"], hrefs)
    check("APPS is the contract's, relative to the Observatory's root", res["apps"] == ["control:Mission Control:control/", "observatory:Observatory:./", "workshop:Workshop:workshop/"], res["apps"])
    guard = page.evaluate("""import('/lib/brand.js').then((m) => {
      const mk = (html) => { const d = document.createElement('div'); d.innerHTML = html; return d; };
      const run = (el, o) => { try { m.mountTopBar(el, o); return 'no error'; } catch (e) { return e.message; } };
      const inStop = mk('<div class="stops"><span data-slot="brand"></span></div><nav data-slot="nav"></nav>');
      const holds = mk('<span data-slot="brand"><button data-stop>STOP</button></span><nav data-slot="nav"></nav>');
      const stopTheme = mk('<span data-slot="brand"></span><nav data-slot="nav"></nav><span data-slot="theme"></span>');
      const btn = document.createElement('button'); btn.setAttribute('data-stop', ''); stopTheme.append(btn);
      return [run(inStop, {app: 'control'}), run(holds, {app: 'control'}), holds.querySelector('[data-stop]') !== null, run(stopTheme, {app: 'control', themeControl: btn}),
              stopTheme.contains(btn), run(mk('<nav data-slot="nav"></nav>'), {app: 'control'}), run(mk(''), {app: 'nope'})];
    })""")
    check("mountTopBar refuses a slot that is, holds or sits in STOP, and leaves it in place", all("STOP" in guard[i] for i in (0, 1, 3)) and guard[2] is True and guard[4] is True, guard)
    check("... a missing slot and an unknown app", "no [data-slot" in guard[5] and "unknown app" in guard[6], guard[5:])
    # ---- the app switcher in the brand slot -----------------------------------------------------------------------
    sw = page.evaluate("""import('/lib/brand.js').then((m) => {
      const mk = () => { const d = document.createElement('div'); d.className = 'ui-topbar'; d.innerHTML = '<span data-slot="brand"></span><nav data-slot="nav"></nav>'; document.body.append(d); return d; };
      const links = (d) => [...d.querySelectorAll('.ui-switcher li a')].map((a) => [a.textContent, a.getAttribute('href'), a.getAttribute('aria-current'), a.getAttribute('aria-disabled'), a.title]);
      const out = {}, at = (p) => new URL(p, 'http://h/'), of = (key, app, where, obs) => m.switchHref(key, app, {root: at(where), observatory: obs});
      const a = mk(); a.id = 'sw-a'; m.mountTopBar(a, {app: 'workshop'}); out.alone = links(a);
      out.list = a.querySelectorAll('.ui-switcher ul > li > a').length;
      out.nav = a.querySelector('.ui-switcher').tagName + ':' + a.querySelector('.ui-switcher').getAttribute('aria-label');
      const b = mk(); const h = m.mountTopBar(b, {app: 'control', observatory: 'http://127.0.0.1:8070'}); out.based = links(b);
      h.setObservatory('http://10.0.0.2:9/lab/'); out.moved = links(b).map((x) => x[1]);
      h.setObservatory(null); out.lost = links(b).map((x) => x[1]);
      out.resolve = [of('observatory', 'control', '/', 'http://127.0.0.1:8070'), of('workshop', 'control', '/', 'http://127.0.0.1:8070/'), of('control', 'workshop', '/', 'http://h:1'),
                     of('workshop', 'control', '/', null), of('workshop', 'control', '/lab/control/', null), of('control', 'workshop', '/lab/workshop/', 'http://h:1'),
                     of('workshop', 'observatory', '/lab/', null), of('control', 'observatory', '/', null), of('observatory', 'observatory', '/', null)];
      return out; })""")
    base = "http://127.0.0.1:8070"
    check("the switcher is a nav of three links, the current app's aria-current=page, the others not", sw["list"] == 3 and sw["nav"] == "NAV:Apps"
          and [x[0] for x in sw["alone"]] == ["Observatory", "Mission Control", "Workshop"] and [x[2] for x in sw["alone"]] == [None, None, "page"], sw["alone"])
    check("on its own origin with no base: the current app links, the other two are disabled (no href, aria-disabled) with a reason as the title",
          sw["alone"][2][1] == "/" and all(x[1] is None and x[3] == "true" and "Observatory" in x[4] for x in sw["alone"][:2]), sw["alone"])
    check("with a base: the Observatory is the base, the Workshop is the base plus workshop/, the page's own app its own home (and nothing is disabled)",
          [x[1] for x in sw["based"]] == [base + "/", "/", base + "/workshop/"] and all(x[3] is None for x in sw["based"]), sw["based"])
    check("a base given later (setObservatory) re-resolves the links, a changed one moves them, and none disables them again",
          sw["moved"] == ["http://10.0.0.2:9/lab/", "/", "http://10.0.0.2:9/lab/workshop/"] and sw["lost"] == [None, "/", None], [sw["moved"], sw["lost"]])
    check("the address of an app: base-built off its own origin, hrefOf's behind the Observatory, the Observatory's own root for the Observatory's page; none, none",
          sw["resolve"] == [base + "/", base + "/workshop/", "http://h:1/control/", None, "/lab/workshop/", "/lab/control/", "/lab/workshop/", "/control/", "/"], sw["resolve"])
    page.set_viewport_size({"width": 1100, "height": 300})
    wide = page.evaluate("""(() => { const sw = document.querySelector('#sw-a .ui-switcher'), ul = sw.querySelector('ul'), t = sw.querySelector('.ui-switcher-toggle');
      return {compact: sw.hasAttribute('data-compact'), list: ul.getBoundingClientRect().width > 0, toggle: t.getBoundingClientRect().width > 0, h: Math.round(ul.getBoundingClientRect().height)}; })()""")
    check("at 1100 px with room, the switcher is the three apps in a row, 32 px tall, and the toggle is hidden", not wide["compact"] and wide["list"] and not wide["toggle"] and wide["h"] == 32, wide)
    sect = page.evaluate("""import('/lib/brand.js').then(async (m) => {
      const d = document.createElement('div'); d.className = 'ui-topbar'; d.id = 'sw-sect';
      d.innerHTML = '<span data-slot="brand"></span><span data-slot="crumbs"></span><nav data-slot="nav"></nav>'; document.body.append(d);
      m.mountTopBar(d, {app: 'workshop', crumbs: {section: {label: 'Inventory', items: [{label: 'Inventory', href: '#', current: true}, {label: 'Learn', href: '#learn'}]}}});
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      const c = d.querySelector('[data-slot=crumbs]');
      const out = {compact: d.querySelector('.ui-switcher').hasAttribute('data-compact'), sw: c.scrollWidth, cw: c.clientWidth}; d.remove(); return out; })""")
    check("at 1100 px a bar whose crumbs hold only a section menu keeps the full switcher: the menu's hover margins do not overflow the crumbs (the Workshop's shell, 2026-12-22)",
          not sect["compact"] and sect["sw"] <= sect["cw"], sect)
    page.set_viewport_size({"width": 600, "height": 300})
    page.wait_for_function("document.querySelector('#sw-a .ui-switcher').hasAttribute('data-compact')")
    page.evaluate("document.querySelector('#sw-a .ui-switcher-toggle').focus()")
    narrow = page.evaluate("""(() => { const sw = document.querySelector('#sw-a .ui-switcher'), t = sw.querySelector('.ui-switcher-toggle'), ul = sw.querySelector('ul');
      return {list: ul.getBoundingClientRect().width > 0, toggle: t.textContent, exp: t.getAttribute('aria-expanded')}; })()""")
    page.keyboard.press("Enter")
    opened = page.evaluate("(() => { const sw = document.querySelector('#sw-a .ui-switcher'); return {open: sw.querySelector('ul').getBoundingClientRect().width > 0, exp: sw.querySelector('button').getAttribute('aria-expanded')}; })()")
    page.keyboard.press("Escape")
    closed = page.evaluate("(() => { const sw = document.querySelector('#sw-a .ui-switcher'); return {open: sw.querySelector('ul').getBoundingClientRect().width > 0, exp: sw.querySelector('button').getAttribute('aria-expanded'), focus: document.activeElement === sw.querySelector('button')}; })()")
    check("under 720 px it collapses to the current app's name and a caret, the list hidden; Enter opens the menu, Escape closes it and returns focus to the button",
          narrow["toggle"].startswith("Workshop") and not narrow["list"] and narrow["exp"] == "false" and opened == {"open": True, "exp": "true"} and closed == {"open": False, "exp": "false", "focus": True}, [narrow, opened, closed])
    page.set_viewport_size({"width": 1280, "height": 800})
    theme_ok = page.evaluate("""import('/lib/brand.js').then((m) => {
      const d = document.createElement('div'); d.innerHTML = '<span data-slot="brand"></span><nav data-slot="nav"></nav><span data-slot="theme"></span>';
      const t = document.createElement('button'); m.mountTopBar(d, {app: 'control', themeControl: t}); return d.querySelector('[data-slot=theme]').firstChild === t;
    })""")
    check("a theme control the caller hands over goes into the theme slot", theme_ok is True)

    # ---- UXS-003: the crumbs, the Commands button and the provenance footer --------------------------------------
    chrome = page.evaluate("""import('/lib/brand.js').then((m) => {
      const d = document.createElement('header'); d.className = 'ui-topbar'; d.id = 'bar3';
      d.innerHTML = '<span data-slot="brand"></span><span data-slot="crumbs"></span><nav data-slot="nav"></nav><span data-slot="commands"></span>'
        + '<span data-slot="theme"></span><span class="stops"><button data-stop>STOP</button></span>';
      document.body.append(d);
      let opened = 0;
      const h = m.mountTopBar(d, {app: 'observatory', commands: () => { opened += 1; },
        crumbs: {section: {label: 'Runs', items: [{label: 'Runs', href: '#runs', current: true}, {label: 'Robots', href: '#robots'}]},
                 path: [{label: 'Microduck', href: '#robot/duck'}, {label: '<i>Exploration</i> of the apartment'}]}});
      const c = d.querySelector('[data-slot=crumbs] nav.ui-crumbs'), btn = c && c.querySelector('.ui-crumbs-menu'), ul = c && c.querySelector('ul');
      const parts = c ? [...c.children].map((x) => x.tagName + ':' + (x.classList.contains('ui-crumbs-section') ? x.querySelector('button').firstChild.textContent : x.textContent)) : [];
      const last = c && c.lastElementChild;
      const out = {parts, menuHidden: ul && ul.hidden, exp0: btn && btn.getAttribute('aria-expanded'), lastCur: last && last.getAttribute('aria-current'),
                   lastHTML: last && last.innerHTML, linkHref: c && c.querySelector(':scope > a') && c.querySelector(':scope > a').getAttribute('href')};
      btn.click(); out.open = !ul.hidden && btn.getAttribute('aria-expanded') === 'true';
      out.items = [...ul.querySelectorAll('a')].map((a) => a.textContent + ':' + (a.getAttribute('aria-current') || ''));
      btn.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); out.escClosed = ul.hidden && document.activeElement === btn;
      btn.click(); document.body.click(); out.awayClosed = ul.hidden;
      const cmd = d.querySelector('[data-slot=commands] button.ui-cmd');
      out.cmd = cmd && [cmd.getAttribute('aria-label'), cmd.querySelector('.ui-cmd-word').textContent, cmd.querySelector('kbd').textContent, cmd === h.commands];
      cmd.click(); out.opened = opened;
      h.setCrumbs({path: [{label: 'Robots'}]}); out.after = [...d.querySelector('.ui-crumbs').children].map((x) => x.tagName + ':' + x.textContent);
      out.stop = d.querySelector('[data-stop]').outerHTML;
      return out;
    })""")
    check("crumbs (UXS-003 rule 1): the section is a menu button, then '/', a link, '/', and the page itself in <b> with aria-current",
          chrome["parts"] == ["SPAN:Runs", "SPAN:/", "A:Microduck", "SPAN:/", "B:<i>Exploration</i> of the apartment"] and chrome["lastCur"] == "page"
          and chrome["linkHref"] == "#robot/duck", chrome)
    check("... a crumb is text, never markup", chrome["lastHTML"] == "&lt;i&gt;Exploration&lt;/i&gt; of the apartment", chrome["lastHTML"])
    check("... the section's menu is closed at first, opens on a click with the app's sections (the current one marked), and closes on Escape (focus back) and on a click away",
          chrome["menuHidden"] is True and chrome["exp0"] == "false" and chrome["open"] and chrome["items"] == ["Runs:page", "Robots:"]
          and chrome["escClosed"] and chrome["awayClosed"], chrome)
    check("... setCrumbs replaces them; with no section there is no menu and no leading '/'", chrome["after"] == ["B:Robots"], chrome["after"])
    check("one Commands button (rule 2): named with its key, the word and Ctrl K, returned by mountTopBar, and a click calls the page's opener",
          chrome["cmd"] == ["Commands (Ctrl K)", "Commands", "Ctrl K", True] and chrome["opened"] == 1, chrome["cmd"])
    check("... and STOP is untouched", chrome["stop"] == "<button data-stop=\"\">STOP</button>", chrome["stop"])
    widths = {}
    for w in (1600, 1280, 900):
        page.set_viewport_size({"width": w, "height": 800})
        widths[w] = page.evaluate("""(() => { const b = document.querySelector('#bar3 .ui-cmd'), v = (s) => getComputedStyle(b.querySelector(s)).display !== 'none';
          return [v('.ui-cmd-word'), v('kbd'), Math.round(b.getBoundingClientRect().height)]; })()""")
    page.set_viewport_size({"width": 1280, "height": 800})
    check("... the word shows from 1500 px, the key from 1000 px, the icon always; 32 px tall",
          widths == {1600: [True, True, 32], 1280: [False, True, 32], 900: [False, False, 32]}, widths)
    no_opt = page.evaluate("""import('/lib/brand.js').then((m) => {
      const d = document.createElement('div'); d.innerHTML = '<span data-slot="brand"></span><nav data-slot="nav"></nav>';
      try { const h = m.mountTopBar(d, {app: 'control'}); return h.commands === null && !d.querySelector('.ui-crumbs, .ui-cmd'); } catch (e) { return e.message; } })""")
    check("... both are optional: a bar with neither slot mounts as before", no_opt is True, no_opt)
    sr = page.evaluate("""import('/lib/brand.js').then(async (m) => {
      const d = document.createElement('header'); d.className = 'ui-topbar'; d.style.width = '1200px';
      d.innerHTML = '<span data-slot="brand"></span><span data-slot="crumbs"></span><nav data-slot="nav"></nav>';
      document.body.append(d);
      const b = document.createElement('button');
      b.innerHTML = '<span style="position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap">Scene</span>room';
      m.mountTopBar(d, {app: 'observatory', crumbs: {path: [{label: 'Scenes', href: '#'}, {node: b}]}});
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      const out = [d.querySelector('.ui-switcher').hasAttribute('data-compact'), d.querySelector('.ui-crumbs').lastElementChild === b];
      d.remove(); return out; })""")
    check("... a crumb may be the page's own element, placed as it is; text kept for a screen reader only (a 1 px clipped box) does not collapse the switcher",
          sr == [False, True], sr)

    prov = page.evaluate("""import('/lib/provenance.js').then((m) => {
      const f = document.createElement('footer'); document.body.append(f);
      const up = m.mountProvenance(f, {real: 'run find2, 21 Nov 2026', derived: 'belief from truth', notShown: 'clearance (no scene checksum)', keys: [['space', 'play']]});
      const read = () => [...f.children].map((s) => s.dataset.prov ? s.dataset.prov + '=' + s.textContent : 'keys=' + s.textContent);
      const out = {first: read(), cls: f.className, label: f.getAttribute('aria-label'), font: getComputedStyle(f).fontSize, bg: getComputedStyle(f).backgroundColor};
      up({real: 'the duck now', live: true, example: '<b>made up</b>'}); out.second = read(); out.html = f.querySelector('[data-prov=example]').innerHTML;
      out.words = m.WORDS.map((w) => w[1]); f.remove(); return out; })""")
    check("the provenance footer: Real, Derived and Not shown in that order with their text, then the page's keys",
          prov["first"] == ["real=Real: run find2, 21 Nov 2026", "derived=Derived: belief from truth", "notShown=Not shown: clearance (no scene checksum)", "keys=space play"]
          and prov["cls"] == "ui-prov" and prov["label"] == "Where the numbers come from", prov)
    check("... the four words are fixed (Real, Derived, Not shown, Example); live says Live; a value is text, never markup; an update replaces it all",
          prov["words"] == ["Real", "Derived", "Not shown", "Example"] and prov["second"] == ["real=Live: the duck now", "example=Example: <b>made up</b>"]
          and prov["html"] == "<b>Example:</b> &lt;b&gt;made up&lt;/b&gt;", prov)
    s1 = page.evaluate("(() => { const p = document.createElement('i'); p.style.background = 'var(--surface-1)'; document.body.append(p); const c = getComputedStyle(p).backgroundColor; p.remove(); return c; })()")
    check("... in --fs-2 on --surface-1", prov["font"] == "12px" and prov["bg"] == s1, [prov["font"], prov["bg"], s1])

    # ---- U10: the Observatory restyle -----------------------------------------------------------------------------
    css = SHELL_CSS.read_text()
    check("shell.css has no hex colour", not re.findall(r"#[0-9a-fA-F]{3,8}\b", css), re.findall(r"#[0-9a-fA-F]{3,8}\b", css)[:5])
    used = sorted({n for n in OLD_NAMES if re.search(re.escape(n) + r"(?![\w-])", css.replace("--left", "").replace("--right", ""))})
    check("shell.css uses no old token name (the aliases went in U26)", not used, used)

    long_scene = {**scene("apartment_with_a_rather_long_name"), "name": "An apartment with a rather long name indeed"}
    LONG = "duck/apartment_with_a_rather_long_name/exploration_run_with_a_long_identifier_0042"
    # the longest scene id the challenges write (a probe scene, 20 characters), a recorder's run id, and the kind every run in such a scene has
    REAL_SCENE = "ch28-s1-probe-487fc7"
    REAL = f"duck/{REAL_SCENE}/run-20261203-223207"
    VERDICT_RUNS = [("ended1", "ended"), ("ended2", "ended"), ("ended3", "ended"), ("cancel", "cancelled"), ("nofront", "no_frontier_left"), ("trap", "trapped")]
    with tempfile.TemporaryDirectory() as tmp2:
        cat2 = catalog(Path(tmp2) / "data")
        cat2.put_scene(long_scene)
        cat2.put_scene(scene("empty-floor"))
        cat2.put_scene(scene(REAL_SCENE))
        make_run(Path(tmp2) / "data", LONG, HEAD + [tick(1.0, 0.0), tick(1.1, 0.1), (2.0, "end", {"verdict": "reached"})])
        for rid, v in VERDICT_RUNS:
            make_run(Path(tmp2) / "data", f"duck/empty-floor/{rid}", HEAD + [tick(1.0, 0.0), (2.0, "end", {"verdict": v})])
        live = make_run(Path(tmp2) / "data", "duck/empty-floor/livenow", HEAD + [tick(1.0, 0.0)], close=False)
        # the run info's longest text, longer than the screenshots' fixture (30 ticks): a real challenge run has about 700 ticks and over 1000 samples
        RICH_N = 700
        RICH = HEAD + [r for k in range(RICH_N) for r in (tick(round(1.0 + 0.1 * k, 3), 0.001 * k), *((round(1.0 + d + 0.1 * k, 3), "signals", {"values": {"joint_a": 0.001 * k}, "t_src": round(1.0 + d + 0.1 * k, 3)}) for d in (0.025, 0.075)))] + [(round(1.5 + 0.1 * RICH_N, 3), "end", {"verdict": "reached"})]
        make_run(Path(tmp2) / "data", REAL, RICH, kind="challenge", signals=[{"name": "joint_a", "kind": "number", "unit": "rad"}])
        cat2.scan()
        httpd2, base2 = serve(cat2, follow=False)
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.set_default_timeout(8000)
        boot(pg, base2 + "/web/three/index.html", timeout=30000)
        check("the page is compact: data-density=\"compact\" on <html>", pg.evaluate("document.documentElement.dataset.density") == "compact")
        check("the page links the kit's ui.css", pg.evaluate("[...document.styleSheets].some((s) => (s.href || '').endsWith('/lib/ui.css'))"))

        # the runs list: five benign verdicts and one abnormal, one coloured verdict (a glyph and a word with it)
        rows = pg.evaluate("""[...document.querySelectorAll('#scenespage tr[data-run]')].filter((r) => r.dataset.scene === 'empty-floor').map((r) => {
          const b = r.querySelector('.ui-badge'); return [r.dataset.run.split('/').pop(), b ? b.dataset.status : null, b ? b.textContent.trim() : r.cells[4].textContent.trim()]; })""")
        by = {r[0]: r for r in rows}
        coloured = [r for r in rows if r[1] not in ("neutral", None, "live", "ok")]
        check("the runs list shows 5 benign and 1 abnormal verdict as exactly one coloured badge", [r[0] for r in coloured] == ["trap"], rows)
        check("... a correct end is neutral, the trap is an alert with its glyph and word", by["ended1"][1] == "neutral" and by["trap"][1] == "alert"
              and "trapped" in by["trap"][2] and by["trap"][2] != "trapped", by)
        reached = pg.evaluate("[...document.querySelectorAll('#scenespage tr[data-run]')].filter((r) => r.dataset.run.endsWith('0042')).map((r) => r.querySelector('.ui-badge')?.dataset.status)")
        check("... reached reads as ok", reached == ["ok"], reached)

        # the live indicator is --status-live, with the live glyph, never the error colour
        li = pg.evaluate("""(() => {
          const probe = (v) => { const d = document.createElement('i'); d.style.color = v; document.body.append(d); const c = getComputedStyle(d).color; d.remove(); return c; };
          const dot = document.querySelector('#scenespage .live-dot, #scenespage .ui-badge[data-status="live"] .ui-glyph');
          const bd = document.querySelector('#scenespage .ui-badge[data-status="live"]');
          if (!dot || !bd) return null;
          const c = getComputedStyle(dot);
          return {dot: dot.className, colour: c.color, bg: c.backgroundColor, live: probe('var(--status-live-mark)'), error: probe('var(--status-error)'), glyph: bd.textContent.trim()}; })()""")
        check("the live run is a live badge with the live glyph and word", li is not None and li["glyph"].startswith("●") and "live" in li["glyph"], li)
        check("... its colour is --status-live-mark (live's mark) and not the error colour", li is not None and li["live"] in (li["colour"], li["bg"]) and li["error"] not in (li["colour"], li["bg"]), li)
        # reduced motion: the live glyph's pulse stops
        anim = "[...document.querySelectorAll('#scenespage .ui-badge[data-status=live] .ui-glyph, .live-dot')].map((e) => { const c = getComputedStyle(e); return [c.animationName, c.animationDuration]; })"
        pg.emulate_media(reduced_motion="no-preference")
        moving = pg.evaluate(anim)
        pg.emulate_media(reduced_motion="reduce")
        still = pg.evaluate(anim)
        check("with no request the live dot pulses; under reduced motion its animation is none or 0 s",
              any(n != "none" and d not in ("0s",) for n, d in moving) and all(n == "none" or d in ("0s", "0ms") for n, d in still), [moving, still])
        pg.emulate_media(reduced_motion="no-preference")

        # a run open at 1440: the top bar, no control clipped or wrapped, even with long names (the run info, which has no fixed width, may shorten with an ellipsis)
        pg.evaluate(f"window.miniview.load('apartment_with_a_rather_long_name', {LONG!r})")
        pg.wait_for_function("window.__ready === true", timeout=30000)
        bar = pg.evaluate("""(() => {
          const top = document.querySelector('header.top'), W = innerWidth, out = [];
          for (const e of top.querySelectorAll('button, a, label, .pill, .seg, select')) {
            const r = e.getBoundingClientRect(); if (!r.width || e.closest('[hidden]') || getComputedStyle(e).display === 'none') continue;
            out.push({id: e.id || e.textContent.trim().slice(0, 14), left: r.left, right: r.right, h: r.height, clipped: !e.classList.contains('pill') && e.scrollWidth > e.clientWidth + 1});
          }
          return {W, bar: top.getBoundingClientRect().height, out}; })()""")
        bad = [o for o in bar["out"] if o["right"] > bar["W"] + 0.5 or o["left"] < -0.5 or o["h"] > 32 or o["clipped"]]
        # UXS-003: the bar holds the brand, the switcher, the crumbs (Scenes / scene / run), the page switch, the pills, Commands and the theme; the layout
        # and frame segments are in the map's tools
        check("at 1440 px no top-bar control is clipped, off screen or wrapped, with long scene, run and robot names", not bad and len(bar["out"]) >= 10 and bar["bar"] == 48, [bad, bar["bar"], len(bar["out"])])
        # 1100 px, the narrowest width before the bar wraps: the pickers give way (their names shorten) so Export, Help and the theme switch stay on screen
        pg.set_viewport_size({"width": 1100, "height": 900})
        pg.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
        narrow = pg.evaluate("""(() => { const top = document.querySelector('header.top'), W = innerWidth;
          const off = [...top.querySelectorAll('button, a, .chip, .seg')].filter((e) => e.getBoundingClientRect().width && !e.closest('[hidden]') && e.getBoundingClientRect().right > W + 0.5).map((e) => e.id || e.textContent.trim().slice(0, 14));
          return {over: top.scrollWidth - top.clientWidth, off, bar: top.getBoundingClientRect().height}; })()""")
        check("at 1100 px, with long scene, run and robot names, no top-bar control is past the edge and the bar does not scroll (Export, Help and the theme switch stay)",
              narrow["over"] <= 0 and not narrow["off"] and narrow["bar"] <= 48, narrow)
        pg.set_viewport_size({"width": 1440, "height": 900})
        pg.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
        lap = pg.evaluate("""(() => { const kids = [...document.querySelector('header.top').children].filter((e) => e.getBoundingClientRect().width > 0 && getComputedStyle(e).display !== 'none')
          .map((e) => [e.id || e.dataset.slot || e.className, e.getBoundingClientRect()]).sort((x, y) => x[1].left - y[1].left);
          const bad = []; for (let i = 1; i < kids.length; i++) if (kids[i][1].left < kids[i - 1][1].right - 0.5) bad.push([kids[i - 1][0], kids[i][0]]);
          const nav = document.querySelector('[data-slot=nav]'), link = nav.querySelector('a');
          if (link.getBoundingClientRect().right > nav.getBoundingClientRect().right + 0.5) bad.push(['nav', 'its link overflows']);
          return bad; })()""")
        check("... and no two top-bar items overlap, the Scenes link stays inside its slot", not lap, lap)
        pg.evaluate(f"window.miniview.load({REAL_SCENE!r}, {REAL!r})")
        pg.wait_for_function("window.__ready === true && document.getElementById('runinfo').textContent.includes('samples')", timeout=30000)
        pg.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")   # the app switcher gives way to the longer run info on the next frame
        info = pg.evaluate("(() => { const e = document.getElementById('runinfo'), g = document.querySelector('.top > .grow'); return {text: e.textContent, scroll: e.scrollWidth, client: e.clientWidth, spare: g.getBoundingClientRect().width}; })()")
        # the fixture is the longest real case, so the margin only absorbs font metrics between machines (they differed by 2.9 px between CI and a desktop).
        # CI's Chromium measured 23.9 px before the app switcher, 0 px with the collapsed switcher beside the brand mark, 15.9 px with the mark hidden (4305053d)
        check("at 1440 px, with the longest real scene id and a recorder's run id, the run info shows in full (ticks and samples, no ellipsis) for a run of 700 ticks and 1400 samples, with 8 px or more to spare in the bar",
              "1400 samples" in info["text"] and info["scroll"] <= info["client"] and info["spare"] >= 8, info)
        sw = pg.evaluate("[document.querySelector('.ui-switcher').hasAttribute('data-compact'), getComputedStyle(document.querySelector('.top .ui-brand')).display]")
        check("... and the app switcher stays whole and the brand mark shows: nothing in the crumbs overflows its slot (UXS-003)", sw[0] is False and sw[1] != "none", sw)
        run_btn = pg.evaluate("[document.getElementById('runName').textContent, document.getElementById('runBtn').title, document.getElementById('timemode').hidden]")
        check("... the Run button reads a recorder's run id as its start (month-day hour:minute), the id in its tooltip; a finished run shows no time-mode badge",
              run_btn == ["12-03 22:32", "run-20261203-223207", True], run_btn)
        probe_tn = pg.evaluate("""(() => ['tin', 'kin'].map((id) => getComputedStyle(document.getElementById(id)).fontVariantNumeric.includes('tabular-nums')))()""")
        check("the time and tick readouts use tabular figures", all(probe_tn), probe_tn)
        shell_btn = pg.evaluate("[document.getElementById('paletteBtn').getBoundingClientRect().height, document.getElementById('exportBtn').hidden, document.getElementById('paletteBtn').closest('[data-slot=commands]') !== null]")
        check("the bar's Commands button is the shared one (UXS-003 rule 2), 32 px tall, and Export lives behind it", shell_btn == [32, True, True], shell_btn)

        # the theme: the legacy key is read, rl.theme is written, and both keep working
        pg.evaluate("localStorage.clear(); localStorage.setItem('miniview.theme', 'light')")
        pg.reload()
        pg.wait_for_function("window.miniview !== undefined && window.__ready === true", timeout=30000)
        check("the legacy miniview.theme is read", pg.evaluate("document.documentElement.dataset.theme") == "light")
        pg.click("#themeBtn")
        keys = pg.evaluate("[document.documentElement.dataset.theme, localStorage.getItem('rl.theme'), localStorage.getItem('miniview.theme')]")
        check("the switch writes rl.theme (and the legacy key, so an older page still works)", keys == ["dark", "dark", "dark"], keys)
        pg.evaluate("localStorage.clear(); localStorage.setItem('rl.theme', 'light')")
        pg.reload()
        pg.wait_for_function("window.miniview !== undefined && window.__ready === true", timeout=30000)
        check("rl.theme is read first", pg.evaluate("document.documentElement.dataset.theme") == "light")
        pg.close()
        httpd2.shutdown()
        live.close()

    b.close()
    httpd.shutdown()
check.done()
