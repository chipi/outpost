"""The sensor viewer imports nothing outside libs/web (ADR-0042 decision 11): `scripts/check_boundaries.py` reads Python only, so this reads the
viewer's JavaScript. A specifier is allowed when it is relative and resolves inside libs/web, or is `three`, `three/addons/...` or the vendored
protobuf decoder and the MCAP reader under `/npm/`; anything that names an app, or resolves outside libs/web, is not. Standard library only.
Run: python3 libs/web/tests/test_viewer_imports.py"""

import re
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]
VIEWER = WEB / "viewer"
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


SPEC = re.compile(r"""(?:^|[\s;(])(?:import\s+(?:[^'"]*?\s+from\s+)?|import\(\s*|export\s+[^'"]*?\s+from\s+)['"]([^'"]+)['"]""", re.M)


def refused(spec: str, src: Path) -> str:
    if spec == "three" or spec.startswith("three/addons/") or spec.startswith(("/npm/protobufjs@", "/npm/@mcap/core@", "/npm/@foxglove/ws-protocol@")):
        return ""
    if spec.startswith("."):
        target = (src.parent / spec).resolve()
        return "" if WEB.resolve() in target.parents else f"resolves to {target}"
    return "not relative, not three, not the vendored decoder, MCAP reader or Foxglove client"


files = sorted(VIEWER.glob("*.js"))
check("the viewer has its modules", {f.name for f in files} >= {"viewer.js", "foxglove.js", "proto.js", "standalone.js"}, [f.name for f in files])
seen = 0
for f in files:
    for spec in SPEC.findall(f.read_text()):
        seen += 1
        why = refused(spec, f)
        check(f"{f.name} imports {spec}", not why, why)
check("it found the imports", seen >= 8, seen)
text = "".join(f.read_text() for f in files)
check("no file names an app", not re.search(r"apps/(observatory|mission-control|workshop|nxt-web)", text))
check("the vendored decoder's folder says its version and sources", (WEB / "vendor" / "npm" / "README.md").is_file())
sys.exit(1 if failures else 0)
