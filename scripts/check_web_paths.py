"""The relative-paths guard (the operator's rule of 2026-12-16): every web path in the lab's apps is relative, so each app works under any mount
(/control/, /workshop/, a proxy prefix). Run by `make lint`.

    python3 scripts/check_web_paths.py [ROOT]

A failure is, in the web files of Mission Control, the Observatory, the NXT's brick page and the shared libs/web, a string or attribute that starts at the
root: `"/lib/x.js"`, `fetch('/api/v1/')`, `href="/control/"`, `url(/lib/fonts/x.woff2)`, `<base href="/web/three/">`; and, in the Python servers of those
apps, a `Location` header that does. A page finds its neighbours from its own address (`../lib/x.js`, `api/v1/`), or from where its library was loaded
(libs/web/brand.js's hrefOf).

Not read, because they are not the lab's pages: vendored code (`vendor/`), fonts, the tests. Not seen: a path built from pieces (`'/' + name`), one in a comment (comments are
stripped first, in the way a line comment, a block comment and an HTML comment are written; a `//` inside a string is kept), a root-absolute path that is
data and not an address."""

import re
import sys
from pathlib import Path

ROOTS = (
    "apps/mission-control/src/mission_control/web",
    "apps/observatory/web",
    "robots/nxt-shooterbot/src/outpost_brick/static",
    "libs/web",
    "apps/workshop/src/outpost_workshop/web",
)
SERVERS = ("apps/mission-control/src/mission_control/api.py", "apps/observatory/src/observatory/server.py", "robots/nxt-shooterbot/src/outpost_brick/web.py")
SKIP_PARTS = {"vendor", "fonts", "tests", ".venv", "node_modules"}
SUFFIXES = {".js", ".mjs", ".html", ".css"}

# A quote (or `url(`) and then `/` and one of the roots an app serves (the first folder of an address in the lab: its library, pages, API and neighbours), or the root itself as
# a whole attribute value. A route handed to Mission Control's api() (`"/robots"`) is the API's own, relative to its base, so it is not here.
# the Workshop's pages (units, sensors, discover, drivers) and the viewer's page (config.json, rpc, recordings) have roots of their own to name; `/npm/` is not one: the vendored
# bundles import each other by it and an import map keys it (libs/web/vendor/npm/README.md)
SERVED = "lib|web|api|control|workshop|watch|static|units|sensors|discover|drivers|learn|rpc|recordings|config\\.json"
ABSOLUTE = re.compile(r"""(?:["'`]|url\(\s*["']?)/(?:%s)(?=[/"'`)?#]|\s|$)|(?:href|src|action|poster|content)\s*=\s*["']/["']""" % SERVED)
LOCATION = re.compile(r"""["']Location["']\s*:\s*(?:f?["']/|\w+\s*\+\s*["']/)""")
BLOCK = re.compile(r"/\*.*?\*/|<!--.*?-->", re.S)
LINE = re.compile(r"""(?m)(?:^|(?<=[\s;{}()]))//(?!\s*["'`]).*$""")       # a `//` that begins a line or follows a space: a comment, not `http://`


def strip_comments(text: str, suffix: str) -> str:
    """The text with each comment replaced by blank lines of the same count, so a hit keeps its line number."""
    text = BLOCK.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), text)
    if suffix in {".js", ".mjs", ".html"}:
        text = LINE.sub("", text)
    return text


def scan(text: str, suffix: str) -> list[tuple[int, str]]:
    """(line number, line) for each root-absolute address in a web file's text."""
    out = []
    for n, line in enumerate(strip_comments(text, suffix).splitlines(), 1):
        if ABSOLUTE.search(line):
            out.append((n, line.strip()[:160]))
    return out


def scan_server(text: str) -> list[tuple[int, str]]:
    return [(n, line.strip()[:160]) for n, line in enumerate(text.splitlines(), 1) if LOCATION.search(line)]


def files(root: Path):
    for base in ROOTS:
        for p in sorted((root / base).rglob("*")):
            rel = p.relative_to(root / base).parts
            if p.is_file() and p.suffix in SUFFIXES and not SKIP_PARTS & set(rel[:-1]) and not (rel and rel[0] in SKIP_PARTS):
                yield p


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1]
    bad = []
    for p in files(root):
        bad += [(p.relative_to(root), n, line) for n, line in scan(p.read_text(errors="replace"), p.suffix)]
    for rel in SERVERS:
        bad += [(Path(rel), n, line) for n, line in scan_server((root / rel).read_text())]
    for rel, n, line in bad:
        print(f"{rel}:{n}: root-absolute web path: {line}")
    print("check_web_paths " + (f"FAIL: {len(bad)} root-absolute path(s); write them relative (../lib/x.js, api/v1/)" if bad else "PASS"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
