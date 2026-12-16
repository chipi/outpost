"""Self-test of scripts/check_web_paths.py: what it flags and what it leaves alone. Run by `make lint`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_web_paths as c  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def hits(text, suffix=".js"):
    return [n for n, _ in c.scan(text, suffix)]


for bad in ("import { a } from '/lib/x.js';", 'fetch("/api/v1/runs")', "fetch(`/api/live?since=${n}`)", '<link rel="stylesheet" href="/lib/ui.css">',
            '<base href="/web/three/">', '<a href="/">home</a>', "x { background: url(/lib/fonts/a.woff2) }", "const u = '/control/';", '{"imports": {"three": "/lib/vendor/t.js"}}'):
    check("flags " + bad, hits(bad, ".css" if "url(" in bad else ".html") == [1], bad)
for good in ("import { a } from '../../lib/x.js';", 'fetch("api/v1/runs")', 'api("GET", "/robots")', "s.split('/')", "const re = /^#?(scenes)?$/;",
             "x.replace(/\"/g, '&quot;')", "const u = 'http://host/lib/x';", "// import('/lib/x.js') in a comment", "/* fetch('/api/') */", "<!-- <a href=\"/control/\"> -->",
             "const t = '/' + name;", "<a href=\"./\">"):
    check("leaves " + good, hits(good, ".html") == [], good)
check("a hit keeps its line number across a block comment", hits("/* a\nb */\nfetch('/api/x')") == [3])
check("flags a root-absolute Location header", c.scan_server('self._send(302, b"", "text/plain", {"Location": "/web/three/"})') != [])
check("leaves a relative Location header", c.scan_server('self._send(302, b"", "text/plain", {"Location": "web/three/"})') == [])
print("test_check_web_paths " + ("FAIL " + ", ".join(failures) if failures else "PASS"))
sys.exit(1 if failures else 0)
