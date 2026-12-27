"""The shared list and page parts (libs/web/parts, UXS-002 section 4): the script names every class the stylesheet draws, the kinds and the statuses
are the tokens' and status.js's, and nothing in the script can put a caller's words on the page as markup. Standard library only; the parts are
seen in a browser by the pages that use them. Run: python3 libs/web/tests/test_parts.py"""

import re
import sys
from pathlib import Path

LIB = Path(__file__).resolve().parents[1]
js = (LIB / "parts" / "parts.js").read_text()
css = re.sub(r"/\*.*?\*/", "", (LIB / "parts" / "parts.css").read_text(), flags=re.S)
tokens = (LIB / "tokens.css").read_text()
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def listed(name, src):
    return re.findall(r"'([\w-]+)'", re.search(rf"const {name} = \[([^\]]*)\]", src).group(1))


kinds = listed("KINDS", js)
check("the kinds are the tokens' kinds", set(kinds) == set(re.findall(r"--kind-(\w+):", tokens)), kinds)
check("every kind has its colour in the stylesheet", all(f'[data-rl-kind="{k}"] {{ --c: var(--kind-{k}); }}' in css for k in kinds))
check("every ground of a picture has its rule", all(f'[data-ground="{g}"]' in css for g in [*listed("GROUNDS", js), "art"]))
used = set(re.findall(r"var\((--[\w-]+)", css))
own = set(re.findall(r"(?<![\w-])(--[\w-]+)\s*:", css))
check("every token the stylesheet reads is declared", not [t for t in used - own if f"{t}:" not in tokens], sorted(t for t in used - own if f"{t}:" not in tokens))
check("the stylesheet's own properties are its three, none of them a token", own == {"--c", "--s", "--s-photo"} and not [t for t in own if f" {t}:" in tokens], sorted(own))
classes = set(re.findall(r"\.(rl-[\w-]+)", css))
layout_only = {"rl-tools", "rl-right", "rl-filters", "rl-minis"}   # a page puts these round the parts itself
made = set(re.findall(r"\brl-[\w-]+", js)) | {f"rl-item--{a}" for a in ("tile", "row", "mini")}
check("every class the stylesheet draws is made by the script, or is one a page puts round the parts", classes - layout_only <= made, sorted(classes - layout_only - made))
check("a caller's words are text, never markup", not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", js))
check("the statuses with a colour here are status.js's", set(re.findall(r'\[data-status="(\w+)"\]', css)) <= set(listed("STATUS", (LIB / "status.js").read_text())))
bare = [x.strip() for sel in re.findall(r"([^{}]+)\{", css) for x in sel.split(",") if not x.strip().startswith(("@", ".rl-", "[data-rl-"))]
check("every rule starts at a part's own class or attribute, so a page that loads the sheet keeps its looks", not bare, bare[:4])
store = (LIB / "layout" / "store.js").read_text()
check("the view is kept by the layout store, not by a second one", "createLayoutStore" in js and "localStorage" not in js and "'workshop'" in store)

print("WEB PARTS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
