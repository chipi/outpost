"""The Worlds pages in a browser, over a Workshop of this test with a stand-in for the model: no call, no cost.
Run from apps/observatory, whose environment has Playwright: PYTHONPATH=<the libraries> .venv/bin/python ../workshop/tests/test_world_page.py [--shots DIR]"""

import argparse
import sys
import tempfile
import threading
import time
from pathlib import Path

from outpost_workshop import api
from outpost_workshop.server import WorkshopServer
from worlds.designer import Script

REPO = Path(__file__).resolve().parents[3]
failures = []
SITE, ROOM = {"do": "site", "size": [8, 6], "start": [4, 1, 90]}, {"do": "room", "name": "Cafe", "rect": [0, 8, 0, 6], "doors": {"south": [[4, 1.0]]}}
TABLES = {"do": "grid", "name": "tables", "thing": "table", "from": [1.6, 3], "count": [3, 2], "step": [2.2, 1.7]}
built = lambda name, *steps, say="Build it": {"why": "it was asked for", "next": {"tool": "build", "say": say, "inputs": {**({"name": name} if name else {}), "steps": list(steps)}}}
PLAN = {"style": "warm", "places": [{"name": "Cafe", "things": {"table": 6, "plant": 1}}]}
done = lambda text: {"next": {"report": "done", "answer": text}}


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:500]}]" if detail != "" and not cond else ""), flush=True)
    if not cond:
        failures.append(name)


def wait(page, expression, timeout=30000):
    """The page's rule on scripts refuses Playwright's own wait_for_function, which evaluates a string in the page: ask from here."""
    end = time.monotonic() + timeout / 1000
    while time.monotonic() < end:
        try:
            if page.evaluate(expression):
                return
        except Exception as e:      # noqa: BLE001 - the page is on its way to another address: ask again there
            if "navigat" not in str(e) and "destroyed" not in str(e):
                raise
        time.sleep(0.1)
    raise TimeoutError(expression + "\n" + page.inner_text("body")[:1500] + f"\nerrors: {page.bad}\nasked and not answered: {sorted(page.asked)}")


class Slow(Script):
    """Answers when it is let: `gate` closed, the ask stands still and the page can be looked at."""
    def __init__(self):
        super().__init__([])
        self.gate = threading.Event()
        self.gate.set()

    def chat(self, system, user):
        self.gate.wait(30)
        return super().chat(system, user)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", type=Path)
    shots = ap.parse_args().shots
    from test_workshop_pages import host_noise, launch      # the Workshop's one way to a Chromium: OBSERVATORY_CHROMIUM, else this machine's own, else Playwright's
    from playwright.sync_api import sync_playwright        # not at the top: the Workshop's own environment has none, and its test finder imports this file
    with tempfile.TemporaryDirectory() as t, sync_playwright() as p:
        root = Path(t)
        (root / "units.json").write_text("{}\n")
        w = api.Workshop(REPO / "sensors", root / "units.json", [], root / "state")
        server = WorkshopServer(0, w)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}/"
        browser = launch(p)

        def page_at(path, width=1440, scheme="dark"):
            ctx = browser.new_context(viewport={"width": width, "height": 900 if width > 700 else 844}, color_scheme=scheme)
            page = ctx.new_page()
            page.bad = []
            page.on("pageerror", lambda e: page.bad.append(str(e)))
            page.on("console", lambda m: m.type == "error" and not host_noise(m.text) and page.bad.append(m.text))
            page.asked = set()      # what a page that never comes is still waiting for
            page.on("request", lambda r: page.asked.add(r.url))
            for end in ("requestfinished", "requestfailed"):
                page.on(end, lambda r: page.asked.discard(r.url))
            cut = []        # a script the machine's own network change cut off: the page never starts, as the Observatory's `boot` helper has it, and is loaded once more
            page.on("requestfailed", lambda r: host_noise(r.failure) and r.resource_type == "script" and cut.append(r.url))
            page.goto(base + path)
            if cut:
                page.reload()
            return page

        def shot(page, name):
            if shots:
                shots.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=shots / f"{name}.png")

        def clean(page, name):
            wide = page.evaluate("document.documentElement.scrollWidth - innerWidth")
            check(f"{name}: no error, and nothing wider than the screen", not page.bad and wide <= 0, (page.bad, wide))
            page.context.close()

        drawn = "[...document.querySelectorAll('img.world-pic')].filter(i => i.naturalWidth > 0).length"
        page = page_at("worlds")
        wait(page, f"{drawn} === 12", timeout=60000)
        check("with no worlds the page asks what world you want, and shows every example with its picture and a line", page.is_visible("#text") and page.locator("#examples .rl-item--tile").count() == 12
              and page.evaluate("[...document.querySelectorAll('#examples .rl-line')].filter(e => e.textContent).length") == 12 and page.inner_text("#examples .rl-item:first-of-type b") == "Family flat", page.inner_text("#examples")[:200])
        check("... there is one box until something is written", not page.is_visible("#more"))
        page.fill("#text", "a small cafe")
        check("... then its style and how much is in it", page.is_visible("#style") and page.is_visible("[data-detail='rich']"))
        shot(page, "none")
        clean(page, "no worlds")

        page = page_at("worlds/new")
        page.wait_for_selector("#no-model")
        check("with no model it says why, and nothing can be asked for", page.is_disabled("#build"))
        wait(page, f"{drawn} === 12", timeout=60000)
        check("every example is drawn", page.locator("#examples .rl-item").count() == 12)
        page.click("#examples [data-item='family-flat']")
        page.wait_for_selector("#view canvas")
        check("an example opens as a world of one's own", page.evaluate("location.pathname") not in ("/worlds/new", "/worlds/") and page.inner_text("#size") == "9 × 7 m" and page.title().startswith("Family flat"))
        check("... which cannot be asked to change without a model, and says why", page.is_disabled("#text") and "no model" in page.inner_text("#model"))
        clean(page, "an example")

        model = Slow()
        w.designer, w._asks = (model, ""), None
        page = page_at("worlds/new")
        wait(page, f"{drawn} === 12", timeout=60000)
        shot(page, "new")
        model.gate.clear()
        model.answers = [PLAN, built("Small cafe", SITE, ROOM, TABLES), built(None, {"do": "put", "name": "plant", "thing": "plant", "at": [7.4, 5.4]}, say="Add the plant"), done("A small cafe with six tables and a plant.")]
        page.fill("#text", "a small cafe with six tables and a plant")
        page.click("[data-detail='rich']")
        page.click("#build")
        page.wait_for_selector("#stop-ask")
        check("an ask at work shows what was asked, what it is doing and a Stop", "six tables" in page.inner_text("#log") and "Planning" in page.inner_text("#now"), page.inner_text("#now"))
        shot(page, "working")
        page.reload()
        page.wait_for_selector("#stop-ask")
        check("the page opened again is at the same ask", "six tables" in page.inner_text("#log"))
        model.gate.set()
        wait(page, "/^\\/worlds\\/(?!new)./.test(location.pathname)", timeout=30000)
        page.wait_for_selector(".wd-turn .wd-ver")
        check("when it is made the page is the saved world's", page.inner_text("#saved") == "Version 1, saved" and page.inner_text("#size") == "8 × 6 m" and "six tables and a plant" in page.inner_text("#log"))
        check("... with its plan and its steps to open", page.locator(".wd-steps").count() == 2 and page.locator(".wd-steps li[data-state='done']").count() == 2)
        wid = page.evaluate("location.pathname.split('/').pop()")

        model.answers = [built(None, {"do": "put", "thing": "piano", "at": [2, 2]}), built(None, {"do": "put", "thing": "sofa", "at": [6.6, 1.2]}, say="Add a sofa"), done("A sofa by the wall.")]
        page.fill("#text", "add a sofa")
        page.keyboard.press("Enter")
        wait(page, "document.querySelector('#saved')?.textContent === 'Version 2, saved'", timeout=30000)
        check("a change is the next version, and what was refused stays with its reason", page.locator(".wd-steps li[data-state='refused']").count() == 1 and "piano" in page.locator(".wd-steps li[data-state='refused']").text_content())
        wait(page, "[...document.querySelectorAll('#versions img')].every(i => i.naturalWidth > 0) && document.querySelectorAll('#versions img').length === 2")
        shot(page, "made")
        page.click(".wd-steps >> nth=2 >> summary")
        shot(page, "steps")

        page.click("#versions [data-version='1']")
        page.wait_for_selector("#back")
        check("an older version is looked at, not changed", page.is_disabled("#text") and "version 1" in page.inner_text("#model"))
        page.click("#back")
        wait(page, "document.querySelector('#saved')?.textContent === 'Version 3, saved'")
        check("going on from it is a new version, and none is lost", w.made_worlds().read(wid)["versions"][2]["back_to"] == 1 and page.locator("#versions button").count() == 3)

        model.answers = [{"next": {"ask": "Which wall?", "options": ["north", "south"]}}, built(None, {"do": "put", "thing": "shelf", "at": [6, 5.7]}), done("A shelf at the north wall.")]
        page.fill("#text", "a shelf")
        page.click("#send")
        page.wait_for_selector("#reply")
        page.fill("#reply", "nor")
        time.sleep(2)
        check("a question shows its answers, and what is typed is left alone", page.locator("#now .ui-btn").all_inner_texts() == ["north", "south", "Stop"] and page.input_value("#reply") == "nor", page.locator("#now .ui-btn").all_inner_texts())
        shot(page, "question")
        page.click("#now .ui-btn >> nth=0")
        wait(page, "document.querySelector('#saved')?.textContent === 'Version 4, saved'", timeout=30000)

        model.gate.clear()
        model.answers = [built(None, {"do": "put", "thing": "sofa", "at": [2, 1]}), done("x")]
        page.fill("#text", "one more sofa")
        page.click("#send")
        page.click("#stop-ask")
        wait(page, "!document.querySelector('#stop-ask')", timeout=15000)
        model.gate.set()
        check("a stopped change leaves the world as it was, and says so", page.inner_text("#saved") == "Version 4, saved" and "The world is as it was" in page.inner_text("#log"))
        page.fill("#text", "and it can be asked again")
        check("... and the next one can be asked", page.is_enabled("#send"))
        clean(page, "a world")

        for width in (1440, 390):
            for scheme in ("dark", "light"):
                page = page_at("worlds", width, scheme)
                wait(page, f"{drawn} === 2", timeout=30000)
                check(f"worlds {scheme} {width}: a tile for each, with its picture and what was asked", page.locator(".rl-item--tile").count() == 2 and "a small cafe" in page.inner_text("#worlds-list"))
                shot(page, f"list-{scheme}-{width}")
                page.fill("#q", "flat")
                check(f"worlds {scheme} {width}: the search finds by name", page.locator(".rl-item--tile").count() == 1 and page.evaluate("location.search") == "?q=flat")
                clean(page, f"worlds {scheme} {width}")
                page = page_at("worlds/" + wid, width, scheme)
                wait(page, "document.querySelectorAll('#versions img').length === 4 && [...document.querySelectorAll('#versions img')].every(i => i.naturalWidth > 0)")
                shot(page, f"world-{scheme}-{width}")
                clean(page, f"world {scheme} {width}")
        # "Put a thing in" (RFC-0066 T6): a tested thing, picked by its picture, stands where the plan was pointed at
        flat = w.worlds_post([], {"example": "family-flat"}, [])[1]["id"]
        for width in (1440, 390):
            page = page_at("worlds/" + flat, width)
            before = w.made_worlds().read(flat)
            page.click("#put-things")
            page.wait_for_selector(".wt-tile")
            wait(page, "document.querySelector('.wt-map img').naturalWidth > 0 && [...document.querySelectorAll('.wt-tile img')].every(i => i.naturalWidth > 0)")
            check(f"put {width}: a tile for each tested thing, and nothing to put before a place is pointed at", page.locator(".wt-tile").count() == 12 and page.is_disabled("#things-put"))
            page.click(".wt-tile[data-thing=mug]")
            page.click(".wt-colours [data-colour=blue]")
            check(f"put {width}: it says how often each model recognised it, and that the robot is not told", "free model did in 6 of 8 simulator pictures" in page.inner_text(".wt-known") and "never told" in page.inner_text(".wt-side"), page.inner_text(".wt-known"))
            x0, x1, y0, y1 = before["scene"]["bounds"]
            kitchen, ex = next(r for r in before["scene"]["rooms"] if r["name"] == "Kitchen"), 0.3
            want = (kitchen["x0"] + (1.2 if width > 700 else 1.6), kitchen["y1"] - 0.6)
            page.locator("#things-map").scroll_into_view_if_needed()
            r = page.locator(".wt-map img").bounding_box()
            page.mouse.click(r["x"] + r["width"] * (want[0] - x0 + ex) / (x1 - x0 + 2 * ex), r["y"] + r["height"] * (y1 + ex - want[1]) / (y1 - y0 + 2 * ex))
            check(f"put {width}: it names the room", page.inner_text("#things-where") == "Here: Kitchen" and page.inner_text("#things-put") == "Put the blue mug here", (page.inner_text("#things-where"), page.inner_text("#things-put")))
            shot(page, f"put-{width}")
            page.click("#things-put")
            wait(page, "document.querySelector('#things-said').textContent.includes('is in the Kitchen')")
            after = w.made_worlds().read(flat)
            new = after["scene"]["objects"][-1]
            off = max(abs(new["pose"]["x"] - want[0]), abs(new["pose"]["y"] - want[1]))
            check(f"put {width}: a blue mug stands in the drawn world where the plan was pointed at, as a new version", new["kind"] == "blue_mug" and off < 0.05 and after["version"] == before["version"] + 1, (new, want, after["version"]))
            wall = next(b for b in after["scene"]["boxes"] if min(b["hx"], b["hy"]) > 0.2)
            r = page.locator(".wt-map img").bounding_box()
            page.mouse.click(r["x"] + r["width"] * (wall["cx"] - x0 + ex) / (x1 - x0 + 2 * ex), r["y"] + r["height"] * (y1 + ex - wall["cy"]) / (y1 - y0 + 2 * ex))
            page.bad.clear()
            page.click("#things-put")
            wait(page, "document.querySelector('#things-said').textContent.includes('Not put in')")
            check(f"put {width}: a place that is taken is refused with its reason, and the world is as it was", "would stand inside" in page.inner_text("#things-said") and w.made_worlds().read(flat)["version"] == after["version"], page.inner_text("#things-said"))
            check(f"put {width}: the only error is that refusal", all("422" in b for b in page.bad), page.bad)
            page.bad.clear()
            page.focus("#things-map")
            was = page.evaluate("document.querySelector('.wt-map i').style.left")
            page.keyboard.press("ArrowLeft")
            check(f"put {width}: the arrow keys move the place", page.evaluate("document.querySelector('.wt-map i').style.left") != was)
            page.click("#things-close")
            wait(page, "!document.querySelector('#things')")
            check(f"put {width}: Done closes it", page.locator("#things").count() == 0 and page.inner_text("#saved") == f"Version {after['version']}, saved", page.inner_text("#saved"))
            clean(page, f"put {width}")
        w.worlds_post([flat, "away"], {"away": True}, [])
        page = page_at("worlds/new", 390)
        wait(page, f"{drawn} === 12", timeout=60000)
        shot(page, "new-390")
        clean(page, "new 390")

        page = page_at("worlds/" + wid)
        page.click("#away")
        wait(page, "document.querySelector('#away').textContent === 'Bring back'")
        page.goto(base + "worlds")
        page.wait_for_selector("[data-focus='away=1']")
        check("a world put away is out of the list and not gone", page.locator(".rl-item--tile").count() == 1)
        page.click("[data-focus='away=1']")
        check("... it is under Put away", page.locator(".rl-item--tile").count() == 2 and "Small cafe" in page.inner_text("#worlds-list"))
        clean(page, "put away")
        page = page_at("worlds/world-0000000000000000")
        page.wait_for_selector(".error")
        check("a world that is not there says so", "not_found" in page.inner_text(".error"), page.inner_text(".error"))
        browser.close()
        server.shutdown()
    print(f"{'FAIL' if failures else 'PASS'} test_world_page: {len(failures)} failed" + (f": {failures}" if failures else ""))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
