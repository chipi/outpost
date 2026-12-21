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


def unfold_home(page) -> None:
    """Open the home page's folded lower panels (Library, Areas and objects, Events), as the operator does before using them."""
    page.evaluate("for (const b of document.querySelectorAll('button.panelhead[aria-expanded=false]')) b.click()")
