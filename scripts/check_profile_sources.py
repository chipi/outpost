"""The profile-source inventory (RFC-0044 step 1; docs/wip/RFC-0044-PLAN.md). Rule 1 of AGENTS.md: a robot value reaches the code only through
the profile. This finds where something else names one, and (step 7) fails when a finding is not in the reviewed allow-list,
scripts/profile_sources.allow.json (RFC-0044 decision 20, amended 2026-12-19).

    python3 scripts/check_profile_sources.py [ROOT] [--allow FILE] [--extra FILE ...]     the guard: exit 1 on a problem below
    python3 scripts/check_profile_sources.py --report [ROOT] [--extra FILE ...]           every finding, exit 0

The guard fails on: a finding with no entry; an entry with no finding (stale); an entry with an empty reason or an unknown class; a `held_equal`
entry whose `test` file lacks the name; a `tracked` entry with no `closes`, or more `tracked` entries than the file's `tracked_max`. An entry is
`path`, `name` (a B finding's name is its JSON path), `class` (`tracked`: an open bypass, `closes` says what closes it; `held_equal`: a constant
the brick cannot read from a profile, held equal by `test`; `not_a_value`), `reason`. No line numbers: an unrelated edit does not stale one.

A profile's keys are the numeric (or boolean, or list-of-numbers) leaves of every robots/*/profile.json, with the variants folded in; a text
(`measured`, `why`, `kind`) is not a value. Three kinds of finding, each printed as `KIND path:where name -> what`:

  A  an argparse option whose name (dashes as underscores) is a profile key, an alias of one, or a removed name
  B  a JSON key of a robot file (apps/mission-control/robots.example, robots.real), a registration, a calibration file, or a file given with
     --extra (an installation or a host file: they are the machine's, not the repo's) that is a profile key, an alias or a removed name
  C  a module-level constant, assigned a literal, whose name holds a profile key's name (keys of five letters or more: a short key such as
     `x_m` would match every name)

It does not see a constant that is a class field or inside a function (`WorldParams.us_cone_deg`, the NXT cone), a number that is only a
literal in an expression, or a value that is a text of the program: the perturbation tests of the plan guard those. Output is sorted, so a
second run diffs against the first. SKIP names a path the walk expects and the checkout lacks; UNREADABLE a file that does not parse."""

import ast
import json
import sys
from pathlib import Path

# a flag or a file key, and the profile key it is a copy of (the names are normalised: no leading dashes, dashes as underscores)
ALIASES = {
    "odom_sprocket_diameter_m": "localisation.odometry.sprocket_diameter_m (P3)",
    "odom_track_width_m": "localisation.odometry.track_width_m (P3)",
    "sprocket_diameter": "localisation.odometry.sprocket_diameter_m (P3)",
    "track_width": "localisation.odometry.track_width_m (P3)",
    "sim_params": "the simulated world's parameters (P4; gone in step 4d: the world reads the profile)",
    "local_controller": "plugins.local_controller (P6)",
    "model_rate": "models.local_controller (P6)",
    "depth_impairment": "sensors.*.impairment (P8)",
    "hfov": "sensors.camera.hfov_deg (P5: the simulated camera's field of view, read by test_forget_replay.py from the sim profile)",
}
# a name RFC-0044 removed: it must not come back
DENIED = {"full_speed_mps", "full_turn_rps", "battery_empty_mv", "battery_full_mv", "odom_sprocket_diameter_m", "odom_track_width_m", "sim_params"}

PY_WALK = ("apps/*/src", "libs/*/src", "robots/*/src", "robots/*/sim", "scripts", "apps/ev3-gate", "nav2")
JSON_WALK = ("apps/mission-control/robots.example/*.json", "apps/mission-control/robots.real/*.json", "robots/*/registration.json",
             "robots/*/calibration/*.json")
EXPECTED = ("scripts", "apps/ev3-gate", "nav2", "apps/mission-control/robots.example", "apps/mission-control/robots.real")
SKIP_PARTS = {".venv", "vendor", "node_modules", "__pycache__", "tests", ".git"}
MIN_KEY = 5


def _numeric(v) -> bool:
    if isinstance(v, (int, float)):
        return True
    return isinstance(v, list) and bool(v) and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)


def profile_keys(data: dict, keys: dict | None = None, path: tuple = ()) -> dict:
    """{key: [profile paths]} of the numeric leaves of a profile; a variant's path is the base's (`variants.sim.locomotion.x` is `locomotion.x`)."""
    keys = {} if keys is None else keys
    for k, v in data.items():
        here = path + (k,)
        if isinstance(v, dict):
            profile_keys(v, keys, here)
        elif _numeric(v):
            if here[0] == "variants":
                here = here[2:]
            where = ".".join(here)
            if where not in keys.setdefault(k, []):
                keys[k].append(where)
    return {k: sorted(v) for k, v in sorted(keys.items())}


def _what(name: str, keys: dict) -> str | None:
    """Why a name is a finding, or None."""
    if name in DENIED:
        return "removed name" + (f"; {ALIASES[name]}" if name in ALIASES else "")
    if name in keys:
        return ", ".join(keys[name])
    return ALIASES.get(name)


def scan_parser(text: str, keys: dict) -> list:
    """(line, option, what) for each add_argument option that names a profile key, an alias or a removed name."""
    out = []
    for n in ast.walk(ast.parse(text)):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "add_argument":
            for a in n.args:
                if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value.startswith("--"):
                    what = _what(a.value[2:].replace("-", "_"), keys)
                    if what:
                        out.append((n.lineno, a.value, what))
    return sorted(out)


def scan_json(data, keys: dict, path: str = "") -> list:
    """(json path, key, what) for each object key that is a profile key, an alias or a removed name."""
    out = []
    if isinstance(data, dict):
        for k, v in data.items():
            here = f"{path}.{k}" if path else k
            what = _what(k, keys)
            if what:
                out.append((here, k, what))
            out += scan_json(v, keys, here)
    elif isinstance(data, list):
        for i, v in enumerate(data):
            out += scan_json(v, keys, f"{path}[{i}]")
    return sorted(out)


def scan_constants(text: str, keys: dict) -> list:
    """(line, name, key) for each module-level `NAME = literal` whose name holds a profile key's name (the longest, of five letters or more)."""
    long_keys = sorted((k for k in keys if len(k) >= MIN_KEY), key=len, reverse=True)
    out = []
    for n in ast.parse(text).body:
        if isinstance(n, ast.Assign):
            names, value = [t.id for t in n.targets if isinstance(t, ast.Name)], n.value
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None:
            names, value = [n.target.id], n.value
        else:
            continue
        try:
            literal = ast.literal_eval(value)
        except ValueError:
            continue
        if isinstance(literal, (str, bytes)) or literal is None:
            continue
        for name in names:
            key = next((k for k in long_keys if k in name.lower()), None)
            if key:
                out.append((n.lineno, name, key))
    return sorted(out)


def _skipped(rel: Path) -> bool:
    return bool(SKIP_PARTS & set(rel.parts)) or rel.name.startswith("test_") or rel.name == "conftest.py"


def scan(root: Path, extra=()) -> tuple:
    """([(kind, path, name, where, what)], [notes], number of profile keys). An A or C finding's `where` is its line; a B finding's `name`
    is its JSON path and its `where` the key."""
    root = Path(root)
    keys: dict = {}
    for p in sorted(root.glob("robots/*/profile.json")):
        for k, v in profile_keys(json.loads(p.read_text())).items():
            keys[k] = sorted(set(keys.get(k, [])) | set(v))
    found, notes = [], []
    for e in EXPECTED:
        if not (root / e).exists():
            notes.append(f"SKIP {e} (not in this checkout)")
    for pattern in PY_WALK:
        for base in root.glob(pattern):
            for p in base.rglob("*.py"):
                rel = p.relative_to(root)
                if _skipped(p.relative_to(base)):
                    continue
                try:
                    text = p.read_text()
                    for line, name, what in scan_parser(text, keys):
                        found.append(("A", rel.as_posix(), name, str(line), what))
                    for line, name, key in scan_constants(text, keys):
                        found.append(("C", rel.as_posix(), name, str(line), ", ".join(keys[key])))
                except (SyntaxError, UnicodeDecodeError) as exc:
                    notes.append(f"UNREADABLE {rel.as_posix()}: {type(exc).__name__}")
    files = sorted({p for pattern in JSON_WALK for p in root.glob(pattern)}) + [Path(f) for f in extra]
    for p in files:
        label = p.relative_to(root).as_posix() if p.is_relative_to(root) else str(p)
        try:
            for where, name, what in scan_json(json.loads(p.read_text()), keys):
                found.append(("B", label, where, name, what))
        except (ValueError, OSError) as exc:
            notes.append(f"UNREADABLE {label}: {type(exc).__name__}")
    return sorted(set(found)), sorted(notes), len(keys)


def _line(f: tuple) -> str:
    kind, path, name, where, what = f
    return f"B {path}:{name} {where} -> {what}" if kind == "B" else f"{kind} {path}:{where} {name} -> {what}"


def report(root: Path, extra=()) -> list:
    found, notes, n_keys = scan(root, extra)
    counts = {k: sum(1 for f in found if f[0] == k) for k in "ABC"}
    return sorted({_line(f) for f in found}) + notes + [f"SUMMARY A={counts['A']} B={counts['B']} C={counts['C']} profile_keys={n_keys} "
                                                 f"skipped={sum(n.startswith('SKIP') for n in notes)} unreadable={sum(n.startswith('UNREADABLE') for n in notes)}"]


CLASSES = ("tracked", "held_equal", "not_a_value")
ALLOW = "scripts/profile_sources.allow.json"


def guard(root: Path, allow: Path, extra=()) -> list:
    """The problems (text lines) of the repo against its allow-list; empty is a pass."""
    root = Path(root)
    found, _, _ = scan(root, extra)
    try:
        data = json.loads(Path(allow).read_text())
        entries, tracked_max = data["entries"], data["tracked_max"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [f"allow-list {allow} unreadable or without `tracked_max` and `entries`: {type(exc).__name__}: {exc}"]
    problems, listed = [], {}
    for e in entries:
        key = (e.get("path"), e.get("name"))
        label = f"{key[0]} {key[1]}"
        if key in listed:
            problems.append(f"duplicate entry: {label}")
        listed[key] = e
        if e.get("class") not in CLASSES:
            problems.append(f"unknown class {e.get('class')!r}: {label} (one of {', '.join(CLASSES)})")
        if not str(e.get("reason", "")).strip():
            problems.append(f"empty reason: {label}")
        if e.get("class") == "tracked" and not str(e.get("closes", "")).strip():
            problems.append(f"tracked entry without `closes`: {label}")
        if e.get("class") == "held_equal":
            test = root / str(e.get("test", ""))
            if not e.get("test") or not test.is_file() or str(key[1]) not in test.read_text():
                problems.append(f"held_equal entry whose test {e.get('test')!r} does not contain {key[1]!r}: {label}")
    seen = set()
    for f in found:
        key = (f[1], f[2])
        seen.add(key)
        if key not in listed:
            problems.append(f"unlisted finding: {_line(f)} (fix it, or add an entry with a reason)")
    problems += [f"stale entry (no finding; delete it): {p} {n}" for p, n in listed if (p, n) not in seen]
    n_tracked = sum(1 for e in entries if e.get("class") == "tracked")
    if n_tracked > tracked_max:
        problems.append(f"{n_tracked} tracked entries, tracked_max is {tracked_max} (a fix lowers it; nothing raises it without the operator)")
    return problems


def main(argv: list) -> int:
    args, extra, root, allow, as_report = argv[1:], [], Path(__file__).resolve().parents[1], None, False
    while args:
        a = args.pop(0)
        if a == "--extra":
            extra.append(args.pop(0))
        elif a == "--allow":
            allow = Path(args.pop(0))
        elif a == "--report":
            as_report = True
        else:
            root = Path(a)
    if as_report:
        for line in report(root, extra):
            print(line)
        return 0
    problems = guard(root, allow or root / ALLOW, extra)
    for p in problems:
        print(p)
    print(f"check_profile_sources {'FAIL' if problems else 'PASS'} ({len(problems)} problems)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
