"""The shared list and page parts (libs/web/parts, UXS-002 section 4): the script names every class the stylesheet draws, the kinds and the statuses
are the tokens' and status.js's, and nothing in the script can put a caller's words on the page as markup. The parts are seen in a browser by the
pages that use them. Standard library and node (as apps/workshop/tests/test_lesson_visual.py). Run: python3 libs/web/tests/test_parts.py"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

LIB = Path(__file__).resolve().parents[1]
js = (LIB / "parts" / "parts.js").read_text() + (LIB / "parts" / "senses.js").read_text()        # the kinds are in a file of their own, which parts.js passes on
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
check("every kind has its colour in the stylesheet", all(f'[data-rl-kind="{k}"] {{ --rl-kind: var(--kind-{k}); }}' in css for k in kinds))
check("every ground of a picture has its rule", all(f'[data-ground="{g}"]' in css for g in [*listed("GROUNDS", js), "art"]))
used = set(re.findall(r"var\((--[\w-]+)", css))
own = set(re.findall(r"(?<![\w-])(--[\w-]+)\s*:", css))
check("every token the stylesheet reads is declared", not [t for t in used - own if f"{t}:" not in tokens], sorted(t for t in used - own if f"{t}:" not in tokens))
check("the stylesheet's own properties are its three, none of them a token", own == {"--rl-kind", "--s", "--s-photo"} and not [t for t in own if f" {t}:" in tokens], sorted(own))
classes = set(re.findall(r"\.(rl-[\w-]+)", css))
layout_only = {"rl-tools", "rl-right", "rl-filters", "rl-minis"}   # a page puts these round the parts itself
made = set(re.findall(r"\brl-[\w-]+", js)) | {f"rl-item--{a}" for a in ("tile", "row", "mini")}
check("every class the stylesheet draws is made by the script, or is one a page puts round the parts", classes - layout_only <= made, sorted(classes - layout_only - made))
check("a caller's words are text, never markup", not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", js))
check("the statuses with a colour here are status.js's", set(re.findall(r'\[data-status="(\w+)"\]', css)) <= set(listed("STATUS", (LIB / "status.js").read_text())))
bare = [x.strip() for sel in re.findall(r"([^{}]+)\{", css) for x in re.split(r",(?![^(]*\))", sel) if not x.strip().startswith(("@", ".rl-", "[data-rl-", ":where(.rl-"))]
check("every rule starts at a part's own class or attribute, so a page that loads the sheet keeps its looks", not bare, bare[:4])
check("the view is kept by the layout store, not by a second one", "createLayoutStore" in js and "localStorage" not in js)
check("a kind the list does not know is reset, not drawn in the colour of the part around it", "--rl-kind: initial" in css)
bare_kind = re.findall(r"var\(--rl-kind\)", css)
check("every use of the kind's colour has a fallback, so a picture with no kind still has its ground", not bare_kind, len(bare_kind))

# the store fits what is saved in a scope to one shape: a view kept in an app's own scope dropped that app's layouts (the lab's review, 2026-12-27)
SCRIPT = '''
const { createLayoutStore } = await import(process.argv[1]);
const { keptView } = await import(process.argv[2]);
const m = new Map(), storage = { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
const apps = {};
for (const app of ['observatory', 'control']) {
  const s = createLayoutStore({ app, storage });
  s.save('narrow', { ...s.get(), panels: { ...s.get().panels, open: { a: true } } });
  s.save('wide', { ...s.get(), panels: { ...s.get().panels, open: { b: false } } });
  apps[app] = m.get(`rl.layouts.${app}`);
}
const a = keptView('observatory/evaluations', storage), b = keptView('workshop/sensors', storage), start = a.get();
a.set('list');
let refused = false;
try { keptView('evaluations', storage); } catch { refused = true; }
const kept = Object.entries(apps).every(([app, was]) => m.get(`rl.layouts.${app}`) === was);
console.log(JSON.stringify({ start, a: a.get(), b: b.get(), again: keptView('observatory/evaluations', storage).get(), kept, refused }));
'''
node = shutil.which("node")
check("node is here to run the script", bool(node))
if node:
    run = subprocess.run([node, "--input-type=module", "-e", SCRIPT, str(LIB / "layout" / "store.js"), str(LIB / "parts" / "parts.js")], capture_output=True, text=True, timeout=60)
    out = json.loads(run.stdout) if run.returncode == 0 else {}
    check("a page's view is the grid until chosen, is kept, and is that page's only", (out.get("start"), out.get("a"), out.get("again"), out.get("b")) == ("grid", "list", "list", "grid"), out or run.stderr[-300:])
    check("choosing a view leaves both apps' saved layouts as they were", out.get("kept") is True, out)
    check("a page is named with its app", out.get("refused") is True, out)

print("WEB PARTS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
