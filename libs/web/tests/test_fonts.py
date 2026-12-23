"""The shared fonts (step 4.5, U2): libs/web/fonts has fonts.css, every url() in it is a file that is there, and the licence files are
kept with the fonts. Standard library only.
Run: python3 libs/web/tests/test_fonts.py"""

import re
import sys
from pathlib import Path

FONTS = Path(__file__).resolve().parents[1] / "fonts"
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


css = FONTS / "fonts.css"
check("libs/web/fonts/fonts.css exists", css.is_file())
urls = sorted(set(re.findall(r"url\(\s*['\"]?([^'\")\s]+)", css.read_text() if css.is_file() else "")))
check("fonts.css names font files", len(urls) > 0, urls)
for u in urls:
    check(f"url({u}) is a file in the folder", "/" not in u and (FONTS / u).is_file())
families = set(re.findall(r"font-family:\s*'([^']+)'", css.read_text() if css.is_file() else ""))
check("fonts.css declares IBM Plex Sans, Mono and Serif (UXS-003)", {"IBM Plex Sans", "IBM Plex Mono", "IBM Plex Serif"} <= families, sorted(families))
faces = set(re.findall(r"font-family:\s*'([^']+)';[^}]*?font-weight:\s*(\d+)", css.read_text() if css.is_file() else ""))
want = {("IBM Plex Sans", w) for w in ("400", "500", "600")} | {("IBM Plex Mono", w) for w in ("400", "500")} | {("IBM Plex Serif", w) for w in ("400", "500")}
check("every weight the pages use has a face", want <= faces, sorted(want - faces))
tokens = (FONTS.parent / "tokens.css").read_text()
named = set(re.findall(r"--font-(?:ui|mono|num|display):\s*\"([^\"]+)\"", tokens))
check("the first face of every --font-* token is one fonts.css serves", named and named <= families, sorted(named - families))
check("the licence OFL-IBMPlex.txt is kept with the fonts", (FONTS / "OFL-IBMPlex.txt").is_file())
# outside its comments the file is @font-face rules only: text left outside a comment joins the next rule's selector and the browser drops that
# face (UXS-003's header comment closed a line early, 2026-12-23: Plex Mono 400 latin-ext was never loaded)
bare = re.sub(r"@font-face\s*\{[^}]*\}", "", re.sub(r"/\*.*?\*/", "", css.read_text() if css.is_file() else "", flags=re.S)).strip()
check("fonts.css holds only @font-face rules outside its comments", bare == "", bare[:120])

print("test_fonts " + ("FAIL " + ", ".join(failures) if failures else "PASS"))
sys.exit(1 if failures else 0)
