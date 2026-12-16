"""The Observatory's pages under a path prefix (the operator's rule of 2026-12-16: every web path is relative, so an app works under any mount).
The real server behind a prefix-stripping proxy at /lab/ (prefix_proxy.py: a request outside /lab/ is a 404 it lists, as a real proxy's would be).
What is checked, in headless Chromium: the bare mount lands on the 3D page by a relative redirect; the 3D page, the watch page (RFC-0013, at a
path three levels deep, so its <base> and its relative addresses are put to the test) and the mockup load a run with no request outside the
prefix, no failed request and no console error; the pages' links to each other keep the prefix.
Run: cd apps/observatory && uv run python tests/test_prefix_pages.py"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, import_fixture, serve
from observatory.shots import launch
from prefix_proxy import PrefixProxy

check = Checks("PREFIX PAGES")
RUN = "duck/apartment/explore9"

with tempfile.TemporaryDirectory(prefix="obs-prefix-") as d:
    data = Path(d) / "data"
    import_fixture(data)
    httpd, upstream = serve(catalog(data), follow=False)
    proxy = PrefixProxy(upstream, "/lab")
    base = proxy.base
    errors, seen = [], []

    with sync_playwright() as p:
        b = launch(p)
        page = b.new_page(viewport={"width": 1200, "height": 800})
        page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
        page.on("console", lambda m: errors.append("console: " + m.text) if m.type in ("error", "warning") and "GL Driver Message" not in m.text else None)
        page.on("response", lambda r: errors.append(f"http {r.status}: {r.url}") if r.status >= 400 else None)
        page.on("requestfailed", lambda r: errors.append(f"failed: {r.url}") if "ERR_ABORTED" not in (r.failure or "") else None)       # a fetch cut short by the next page is not a failure
        page.on("request", lambda r: seen.append(r.url))
        def opened(url, ready="window.__ready === true"):
            try:
                boot(page, url, ready, 15000)
                return True
            except Exception as e:
                errors.append(f"never ready: {url}: {type(e).__name__}")
                return False

        try:
            page.goto(base + "/")
            page.wait_for_load_state("networkidle")
            check("the bare mount lands on the 3D page, under the prefix", page.url.startswith(base + "/web/three/"), page.url)

            ok = opened(base + "/web/three/", "window.miniview !== undefined && window.__ready === true")
            if ok:
                page.evaluate(f"window.miniview.load('apartment', '{RUN}')")
                page.wait_for_function("window.__ready === true && window.miniview.state().run !== null", timeout=15000)
            check("the 3D page loads a run under /lab/: its library, scripts and API came by their own mount",
                  ok and any(u.startswith(base + "/lib/") for u in seen) and any(u.startswith(base + "/api/v1/") for u in seen)
                  and page.evaluate("window.miniview.state().run") == RUN, [u for u in seen if "/lab" not in u][:5])
            brand = page.evaluate("new URL(document.querySelector('[data-slot=brand] a')?.getAttribute('href') || '/', location.href).pathname") if ok else None
            check("the top bar's brand link goes to this mount's root, not to /", brand == "/lab/", brand)

            ok = opened(base + f"/watch/{RUN}", "window.miniview !== undefined && window.miniview.state().run !== null && window.__ready === true")
            ws = page.evaluate("window.miniview.state()") if ok else {"run": None, "view": None}
            check("the watch page (three levels deep) opens the run under /lab/", ws["run"] == RUN and ws["view"] == "watch", (ws["run"], ws["view"]))
            page.goto(base + f"/watch/{RUN}/")
            check("a trailing slash on the watch path goes to the page's own address", page.url == base + f"/watch/{RUN}", page.url)

            page.goto(base + "/web/mockup/")
            page.wait_for_load_state("networkidle")
            check("the mockup page answers under /lab/", page.url == base + "/web/mockup/", page.url)
            page.goto(base + "/web/three")
            page.wait_for_load_state("networkidle")
            check("a folder with no slash goes to the folder under the prefix", page.url.split("#")[0] == base + "/web/three/", page.url)
        finally:
            b.close()

    check("no request left the mount (a path that assumes the root)", proxy.escaped == [], proxy.escaped[:8])
    check("no console error, no script error and no failed request on any page", errors == [], errors[:8])
    proxy.close()
    httpd.shutdown()

check.done()
