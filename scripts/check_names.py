"""The names guard (ADR-0041 decision 2 and 6, OPEN-ITEMS W9). Run by `make check-boundaries` and by scripts/pre-commit.

    python3 scripts/check_names.py [ROOT]            # every tracked file
    python3 scripts/check_names.py [--root R] --files F [F...]  # only these (the pre-commit's staged files), paths relative to R

No new name of the old kind enters the tree. A failure is, in a source, Makefile, script, unit file, Dockerfile or current document:

- an environment variable `ROBOTICS_LAB_*`, `NXT_LAB_*` or `MINIVIEW_*` (decision 6 and 12: `OUTPOST_*`, `MISSION_CONTROL_*`, `OBSERVATORY_*`);
- a Python package or module named with `lab` (`nxt_lab`, `labrunner`, `lab_x`): an import, a folder under `src/`, a `*.py` file, a
  `[project] name`, an entry-point group;
- a robot's name or `lab` in a command (a `[project.scripts]` key), a Make target or a Make variable (`sim-duck`, `NXT_PORT`, `lab-go`),
  or a robot-named package outside `robots/` (a robot's own package lives in its folder);
- the image tag `nxt-lab-*`.

Not read: `docs/history`, `docs/wip` (dated working notes), dated ADR and RFC text, `site/`, anything that is not text source
(recorded runs, JSON, MCAP). Not seen: a name built from pieces, a metric called `robotics_lab.*`, a package named in a string.

ALLOW records what is there already, each with the reason. An entry that matches nothing is a failure too, so the list only shrinks.
B2 is the phase that renames the commands, the Make targets and the flags (ADR-0041 decision 11)."""

import ast
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ENV = re.compile(r"\b(?:ROBOTICS_LAB|NXT_LAB|MINIVIEW)_[A-Z0-9_]+")
TAG = re.compile(r"\bnxt-lab[a-z0-9-]*")
LAB = re.compile(r"(?<![A-Za-z])lab(?:runner)?(?![A-Za-z])")
ROBOTS = {"duck", "microduck", "nxt", "ev3", "spike3r", "track3r", "shooterbot"}
TARGET = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)[ \t]*:(?!=)")
VARIABLE = re.compile(r"^([A-Z][A-Z0-9_]*)[ \t]*[:?+]?=")

NOT_READ = ("docs/history/", "docs/wip/", "docs/adr/", "docs/rfc/", "site/", ".git/", ".impeccable/")
SELF = {"scripts/check_names.py", "scripts/test_check_names.py", "scripts/test_pre_commit.py"}
SUFFIXES = {".py", ".sh", ".js", ".toml", ".yml", ".yaml", ".md", ".service", ".timer", ".html", ".cfg", ".ini", ".mk"}
NAMES = {"Makefile", "Dockerfile", "compose.yml"}

B2 = "B2 renames it (OPEN-ITEMS section 4, ADR-0041 decision 11)"
# (kind, name, path or None for anywhere, why)
ALLOW = (
    [("env", "NXT_LAB_DATA", None, "the NXT's data folder variable; " + B2)]
    + [("tag", "nxt-lab-nbc", None, "the NXC toolchain image tag; " + B2),
       ("group", "robotics_lab.robots", None, "the registration entry-point group; " + B2),
       ("env", "ROBOTICS_LAB_HOST", "libs/simhost/README.md", "the retirement note for the host file (W3), not a use"),
       ("env", "MINIVIEW_DATA", "apps/observatory/tests/test_env.py", "the test that the retired variable is not read (ADR-0041 decision 12)"),
       ("env", "MINIVIEW_ROBOTS", "apps/observatory/tests/test_env.py", "the test that the retired variable is not read (ADR-0041 decision 12)")]
    + [("command", c, "libs/runner/pyproject.toml", "the runner's command; " + B2)
       for c in ("lab-challenge", "lab-eval", "lab-explore", "lab-go", "lab-nav-server", "lab-gate", "lab-link", "lab-measure-cpu",
                 "lab-measure-range", "lab-measure-walk", "lab-score-sheet", "lab-rooms", "lab-scenarios")]
    + [("command", c, "robots/duck/pyproject.toml", "the duck's command; " + B2)
       for c in ("duck-record", "duck-to-rerun", "duck-site", "duck-replay", "duck-model", "duck-world", "duck-payload", "duck-pic")]
    + [("command", "nxt-web", "robots/nxt-shooterbot/pyproject.toml", "the NXT's gate program; " + B2)]
    + [("target", t, "Makefile", "a Make target named for a robot; " + B2)
       for t in ("nxt-sync", "duck-sync", "test-duck", "test-nxt-page", "test-simhost-nxt", "test-ev3", "test-ev3-mutants", "nxt-programs", "nxt-web",
                 "nxt-web-fake", "nxt-image", "sim-duck", "sim-nxt", "sim-ev3", "duck-model-sha", "duck-mujoco-version", "duck-model-fetch",
                 "robots-duck", "nxt-image-run", "screenshots-nxt")]
    + [("variable", v, "Makefile", "a Make variable named for a robot; " + B2)
       for v in ("NXT_DIR", "NXT_APP_DIR", "NXT_PY", "EV3_DIR", "NXT_HOST", "NXT_PORT", "NXT_GATE_PORT", "NXT_LINK", "NXT_IMAGE", "NXT_DATA",
                 "DUCK_DIR", "DUCK_TESTS", "DUCK_RL_URL", "DUCK_RL_SHA", "DUCK_RL_DIR", "DUCK_MJCF", "DUCK_VENV")]
)


def in_scope(rel: str) -> bool:
    p = Path(rel)
    if rel in SELF or rel.startswith(NOT_READ):
        return False
    return p.suffix in SUFFIXES or p.name in NAMES or p.name.startswith("Dockerfile")


def tokens(name: str) -> set:
    return {t for t in re.split(r"[-_.]", name.lower()) if t}


def bad_name(name: str, robots_too: bool) -> str:
    if LAB.search(name):
        return "lab"
    return "a robot's name" if robots_too and tokens(name) & ROBOTS else ""


def read_toml(text: str) -> dict:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return {}


def findings(rel: str, text: str) -> list:
    """(line, kind, name, what) for every old name in one file."""
    out = []
    p = Path(rel)
    for n, line in enumerate(text.splitlines(), 1):
        for m in ENV.finditer(line):
            out.append((n, "env", m.group(0), "an old environment variable prefix (ADR-0041 decision 6: OUTPOST_*)"))
        for m in TAG.finditer(line):
            out.append((n, "tag", m.group(0), "an image tag with lab in it"))
    if p.suffix == ".py":
        if bad_name(p.stem, False):
            out.append((1, "package", p.stem, "a module named with lab"))
        try:
            tree = ast.parse(text, filename=rel)
        except SyntaxError:
            tree = None
        for node in ast.walk(tree) if tree else ():
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) and node.module and not node.level else []
            for mod in mods:
                if bad_name(mod.split(".")[0], False):
                    out.append((node.lineno, "package", mod.split(".")[0], "an import of a package named with lab"))
    src = re.match(r"(.*?)/?src/([^/]+)/", rel)
    if src and p.suffix == ".py":
        why = bad_name(src.group(2), not rel.startswith("robots/"))
        if why and p.name == "__init__.py":
            out.append((1, "package", src.group(2), f"a package named with {why}: a robot's own package lives under robots/<robot>/"))
    if p.name == "pyproject.toml":
        data = read_toml(text)
        name = data.get("project", {}).get("name", "")
        why = bad_name(name, not rel.startswith("robots/"))
        if why:
            out.append((1, "package", name, f"a project named with {why}"))
        for cmd in data.get("project", {}).get("scripts", {}):
            why = bad_name(cmd, True)
            if why:
                out.append((1, "command", cmd, f"a command named with {why} (ADR-0041 decision 2)"))
        for group in data.get("project", {}).get("entry-points", {}):
            if bad_name(group, False):
                out.append((1, "group", group, "an entry-point group named with lab"))
    if p.name == "Makefile" or p.suffix == ".mk":
        for n, line in enumerate(text.splitlines(), 1):
            m = TARGET.match(line)
            if m:
                why = bad_name(m.group(1), True)
                if why:
                    out.append((n, "target", m.group(1), f"a Make target named with {why} (ADR-0041 decision 2: verb-component, the robot is a variable)"))
            m = VARIABLE.match(line)
            if m:
                why = bad_name(m.group(1), True)
                if why:
                    out.append((n, "variable", m.group(1), f"a Make variable named with {why}"))
    return out


def check(root: Path, files: list, allow=None, whole: bool = True) -> list:
    """Problems in `files` (paths relative to root). `whole`: an allowlist entry that matched nothing is a problem too."""
    allow = ALLOW if allow is None else allow
    used = set()
    problems = []
    for rel in sorted(files):
        if not in_scope(rel) or not (root / rel).is_file():
            continue
        try:
            text = (root / rel).read_text()
        except UnicodeDecodeError:
            continue
        for line, kind, name, what in findings(rel, text):
            hit = next((i for i, (k, nm, path, _) in enumerate(allow) if k == kind and nm == name and path in (None, rel)), None)
            if hit is not None:
                used.add(hit)
            else:
                problems.append(f"{rel}:{line}: {kind} {name!r}: {what}")
    if whole:
        problems += [f"ALLOW: {k} {nm!r} ({path or 'anywhere'}) matches nothing now: remove the entry" for i, (k, nm, path, _) in enumerate(allow) if i not in used]
    return problems


def tracked(root: Path) -> list:
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, text=True, check=True).stdout
    return [f for f in out.split("\0") if f]


def main(argv: list) -> int:
    root = Path(__file__).resolve().parents[1]
    if "--root" in argv:
        i = argv.index("--root")
        root, argv = Path(argv[i + 1]).resolve(), argv[:i] + argv[i + 2:]
    if "--files" in argv:
        files, whole = argv[argv.index("--files") + 1:], False
    else:
        if argv:
            root = Path(argv[0]).resolve()
        files, whole = tracked(root), True
    problems = check(root, files, whole=whole)
    for line in problems:
        print("FAIL " + line)
    print("names", "FAIL" if problems else "PASS")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
