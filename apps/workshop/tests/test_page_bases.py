"""Each page's `<base href>` leads to the Workshop's root, which is what lets every address in a page be relative (apps/workshop/CONTRACT.md, "Every address
in the pages is relative"): `./` on a page served one level under the root (`/sensors`), `../` on one served two levels down (`/units/x`, `/sensors/x`), and `./`
on the viewer's page. That no address starts at the root is `scripts/check_web_paths.py`'s (run by `make lint`); the browser run behind a prefix is in
test_workshop_pages.py and libs/sensor/tests/test_viewer_page.py."""
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
WEB = HERE.parents[1] / "src" / "outpost_workshop" / "web"
VIEWER = HERE.parents[3] / "libs" / "web" / "viewer"


class Bases(unittest.TestCase):
    def test_a_page_one_level_under_the_root_has_the_base_dot_slash(self):
        for name in ("inventory", "sensors", "drivers", "discover", "learn"):
            self.assertIn('<base href="./">', (WEB / f"{name}.html").read_text(), name)

    def test_a_page_two_levels_down_has_the_base_dot_dot_slash(self):
        for name in ("unit", "sensor"):
            self.assertIn('<base href="../">', (WEB / f"{name}.html").read_text(), name)

    def test_the_viewers_page_is_served_at_the_prefixs_own_address_and_has_the_base_dot_slash(self):
        self.assertIn('<base href="./">', (VIEWER / "standalone.html").read_text())

    def test_the_base_comes_before_anything_that_names_an_address(self):
        for page in sorted(WEB.glob("*.html")) + [VIEWER / "standalone.html"]:
            text = page.read_text()
            first = min(i for i in (text.find(t) for t in ("<link", "<script", "<img")) if i >= 0)
            self.assertLess(text.index("<base "), first, page.name)


if __name__ == "__main__":
    unittest.main()
