"""The Observatory's page-test boot helper, for Mission Control's page tests: one implementation, not a copy. A page test runs in the
Observatory's environment (the Makefile's test-mission-control-pages), whose tests/ folder is not on its path; this puts it there."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "observatory" / "tests"))

from helpers import boot  # noqa: E402,F401


def slow_boot(page, seconds: float) -> None:
    """The page's document is held `seconds` before it is served, once: a loaded machine's slow boot, forced, so a test of a window that a late page must
    still see (an alarm's, a view's) fails every time it is shorter than the boot, not one run in a hundred."""
    import time
    held = []

    def hold(route):
        if route.request.resource_type == "document" and not held:
            held.append(route.request.url)
            time.sleep(seconds)
        route.continue_()
    page.route("**/*", hold)


def open_robot(page, rid: str | None = None, panel: str | None = None) -> None:
    """Open a robot at work (#mission/<robot>), as pressing its picture on the first page does; `panel` is one of mission.js's MC_PANELS, which takes the
    conversation's place: details (its card, its environment), drive (Goal, runs, Library), drives (runs, the Observatory's runs), places (areas, objects, maps),
    models, training, events, earlier. No `rid`: the chosen robot, else the first. The map is the view of drive, drives and places."""
    page.evaluate("""([rid, panel]) => { const S = window.__mc.S; location.hash = '#mission/' + encodeURIComponent(rid || S.robot || S.robots[0].id) + (panel ? '/' + panel : ''); }""", [rid, panel])
    page.wait_for_function("""([rid, panel]) => { const S = window.__mc.S; return !document.getElementById('mission').hidden && (!rid || S.robot === rid)
        && document.getElementById('mc-side').hidden === !panel && document.getElementById('ask').hidden === !!panel; }""", arg=[rid, panel])


def show_map(page) -> None:
    """Press "Map" over the view, when the world is drawn in 3D."""
    page.evaluate("window.__mc.MC.view = 'map'; window.__mc.renderMission()")
    page.wait_for_function("!document.getElementById('mapcard').hidden")


def unfold_home(page, rid: str | None = None) -> None:
    """Open the chosen robot's "Drive it by hand" beside its map, every fold open: where most of what the operator sets by hand is. Areas, objects and maps are in
    open_robot(page, panel="places"), a robot's card in panel="details"."""
    open_robot(page, rid, "drive")
    page.evaluate("for (const b of document.querySelectorAll('button.panelhead[aria-expanded=false]')) b.click()")
    open_map_more(page)
    open_manual(page)


def open_manual(page) -> None:
    """Open the Goal pane's "Set it yourself" fold (UXS-003): the goal's kind, its fields, the limits and Run now, folded under Plan."""
    page.evaluate("document.getElementById('g-manual').open = true")


def open_map_more(page) -> None:
    """Open the map's "Place and layers" fold (RFC-0048 W4): the place, the stored map and the layers, folded under the map."""
    page.evaluate("document.getElementById('map-more').open = true")


def open_limits(page) -> None:
    """Open the Goal pane's "Expect and limits" fold, which holds the map a run plans on (RFC-0048 W4), inside "Set it yourself"."""
    open_manual(page)
    page.evaluate("document.getElementById('g-limits').open = true")
