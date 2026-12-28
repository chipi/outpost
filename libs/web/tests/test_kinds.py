"""The kind colours (--kind-*, UXS-003): what a sensor measures or a project is about. They must not read as a status, as the action colour, as the
Observatory's time cursor or as one of the map's data colours, so each keeps a distance from all of those, in both themes. Two kinds may come
close for a colour-blind reader: a kind is always shown with its word or icon. Standard library only.
Run: python3 libs/web/tests/test_kinds.py"""

import itertools
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from colorlib import DEUTAN, PROTAN, contrast, delta_e, parse, simulate  # noqa: E402

CSS = re.sub(r"/\*.*?\*/", "", (Path(__file__).resolve().parents[1] / "tokens.css").read_text(), flags=re.S)
KINDS = ["depth", "picture", "detect", "range", "light", "motion", "touch", "robot"]
STATUSES = ["ok", "info", "warn", "alert", "error", "stale", "live", "unsure"]   # the coloured ones; the greys have no hue to be mistaken for
STATUS_MIN, DATA_MIN, KIND_MIN = 0.075, 0.05, 0.09   # OKLab units; about 0.02 is a just-noticeable difference
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def tokens(opening):
    i = CSS.index(opening) + len(opening)
    return dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", CSS[i:CSS.index("}", i)]))


dark = tokens(":root {")
themes = {"dark": dark, "light": {**dark, **tokens(':root[data-theme="light"] {')},
          "light (system)": {**dark, **tokens(':root:not([data-theme="dark"]) {')}}
check("the kinds are the eight of the list", sorted(k for k in dark if k.startswith("--kind-")) == sorted(f"--kind-{k}" for k in KINDS))
for th, t in themes.items():
    c = {k: parse(t[f"--kind-{k}"])[:3] for k in KINDS}

    def near(names, least):
        return {f"{k}/{n}": round(delta_e(c[k], parse(t[n])[:3]), 3) for k in KINDS for n in names if delta_e(c[k], parse(t[n])[:3]) < least}
    meant = [f"--status-{s}" for s in STATUSES] + ["--accent", "--now"]
    low = near(meant, STATUS_MIN)
    check(f"{th}: every kind is {STATUS_MIN} from every coloured status, the accent and the time cursor in OKLab", not low, low)
    low = near([n for n in t if n.startswith("--data-") and n != "--data-free"], DATA_MIN)
    check(f"{th}: every kind is {DATA_MIN} from every data colour of the map", not low, low)
    low = {f"{a}/{b}": round(delta_e(c[a], c[b]), 3) for a, b in itertools.combinations(KINDS, 2) if delta_e(c[a], c[b]) < KIND_MIN}
    check(f"{th}: any two kinds are {KIND_MIN} apart", not low, low)
    low = {k: round(min(contrast(c[k], parse(t[f"--surface-{i}"])[:3]) for i in range(4)), 2) for k in KINDS}
    check(f"{th}: every kind, a dot or a line, reaches 3:1 on surface-0..3", min(low.values()) >= 3, low)

# a chart's colours (--chart-*): neighbours in a stack or a list, in their order, told apart also by a colour-blind reader, and every one a line on a panel
for th, t in themes.items():
    c = [parse(t[f"--chart-{i}"])[:3] for i in range(1, 6)]
    pairs = list(zip(c, c[1:]))
    check(f"{th}: neighbouring chart colours are 0.15 apart", all(delta_e(a, b) >= 0.15 for a, b in pairs), [round(delta_e(a, b), 3) for a, b in pairs])
    for who, m in (("deutan", DEUTAN), ("protan", PROTAN)):
        apart = [round(delta_e(simulate(a, m), simulate(b, m)), 3) for a, b in pairs]
        check(f"{th}: neighbouring chart colours are 0.08 apart for a {who} reader too", min(apart) >= 0.08, apart)
    low = [round(min(contrast(x, parse(t[f"--surface-{i}"])[:3]) for i in (0, 1)), 2) for x in c]
    check(f"{th}: every chart colour reaches 3:1 on the page and on a panel", min(low) >= 3, low)

print("WEB KINDS", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
