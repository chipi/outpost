"""Self-test of scripts/check_profile_sources.py (RFC-0044 steps 1 and 7): what it reports and what it leaves alone, and what the guard fails on
(an unlisted finding, a stale entry, an empty reason, an unknown class, a held_equal entry whose test lacks the name, a tracked entry without
`closes`, more tracked entries than tracked_max), on fixture files in a temporary tree. Run by `make lint`."""

import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_profile_sources as c  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        failures.append(name)


KEYS = c.profile_keys({"locomotion": {"cruise_mps": 0.3, "measured": "assumed", "why": "x"},
                       "sensors": {"ultrasonic": {"fov_deg": 30, "kind": "range", "mount": {"x_m": 0.1}}},
                       "variants": {"sim": {"locomotion": {"yaw_max_rad_s": 1.85}}}})
check("a profile's keys are its numeric leaves, with where they are; texts are not values, a variant's path has no variants.sim",
      sorted(KEYS) == ["cruise_mps", "fov_deg", "x_m", "yaw_max_rad_s"] and KEYS["yaw_max_rad_s"] == ["locomotion.yaw_max_rad_s"], KEYS)

PARSER = '''import argparse
p = argparse.ArgumentParser()
p.add_argument("--cruise-mps", type=float)
p.add_argument("--odom-track-width-m", type=float)
p.add_argument("--port", type=int)
p.add_argument("positional")
'''
found = c.scan_parser(PARSER, KEYS)
check("a parser with an option named for a profile key is reported", [(n, o) for n, o, _ in found] == [(3, "--cruise-mps")] or (3, "--cruise-mps") in [(n, o) for n, o, _ in found], found)
check("a parser with --odom-track-width-m is reported: it is in the alias table, whatever the profile holds", (4, "--odom-track-width-m") in [(n, o) for n, o, _ in found], found)
check("an option that is no profile key is not", all(o not in ("--port", "positional") for _, o, _ in found), found)

check("a robot file with full_speed_mps is reported (denylist)", [k for _, k, _ in c.scan_json({"adapter": {"type": "lego", "full_speed_mps": 0.25}}, KEYS)] == ["full_speed_mps"])
check("a robot file with a profile's key is reported, with its path in the file", c.scan_json({"adapter": {"cruise_mps": 0.2}}, KEYS)[0][:2] == ("adapter.cruise_mps", "cruise_mps"))
check("a robot file with no profile key is not", c.scan_json({"id": "fake-1", "adapter": {"type": "fake", "call_timeout_s": 5.0}}, KEYS) == [])
check("a key in a list of objects is found, and a text that is only a key's name is not", [k for _, k, _ in c.scan_json({"envs": [{"fov_deg": 25}], "note": "cruise_mps"}, KEYS)] == ["fov_deg"])

check("a constant whose name holds a profile key's name is reported", [(n, k) for n, _, k in c.scan_constants("CRUISE_MPS = 0.3\nMIN_CRUISE_MPS = 0.1\n", KEYS)] == [(1, "cruise_mps"), (2, "cruise_mps")])
check("us_cone_deg = 30.0 is not (its name holds no key's name)", c.scan_constants("us_cone_deg = 30.0\n", KEYS) == [])
check("a clean module is not: no constants, a class field, a constant inside a function, a text", c.scan_constants(
    "import os\nclass W:\n    cruise_mps = 0.3\ndef f():\n    cruise_mps = 1\nNAME = 'cruise_mps'\nPORT = 8050\n", KEYS) == [])
check("a short key does not make every constant a hit (a name of fewer than 5 letters is no key here)", c.scan_constants("X_M_COUNT = 3\n", c.profile_keys({"a": {"x_m": 1}})) == [])

root = Path(tempfile.mkdtemp(prefix="check-profile-sources-"))
try:
    def put(rel, text):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text if isinstance(text, str) else json.dumps(text))

    put("robots/bot/profile.json", {"locomotion": {"cruise_mps": 0.3}, "sensors": {"u": {"fov_deg": 30}}})
    put("apps/a/src/a/cli.py", PARSER)
    put("apps/a/tests/test_cli.py", PARSER)
    put("scripts/test_thing.py", PARSER)
    put("libs/l/src/l/clean.py", "import os\nPORT = 8050\n")
    put("libs/l/src/l/const.py", "FOV_DEG = 30\n")
    put("robots/bot/src/bot/cfg.py", "def x(:\n")
    put("apps/mission-control/robots.example/fake-1.json", {"id": "fake-1", "adapter": {"full_speed_mps": 0.25}})
    put("robots/bot/registration.json", {"registration": 1, "name": "bot"})
    put("robots/bot/calibration/sim.json", {"fov_deg": 30})
    out = c.report(root)
    check("the walk reports the source, the robot file and the calibration file, and leaves tests, test scripts and clean modules out",
          sorted(l.split()[1] for l in out if l[0] in "ABC" and l[1] == " ") == sorted([
              "apps/a/src/a/cli.py:3", "apps/a/src/a/cli.py:4", "apps/mission-control/robots.example/fake-1.json:adapter.full_speed_mps",
              "libs/l/src/l/const.py:1", "robots/bot/calibration/sim.json:fov_deg"]), out)
    check("the report is sorted and stable: a second run is the same lines", out == c.report(root))
    check("a path the walk names that is not there is said, not an error (nav2 here)", any(l.startswith("SKIP ") and "nav2" in l for l in out), out)
    check("a file that does not parse is said, not an error", any(l.startswith("UNREADABLE ") and "cfg.py" in l for l in out), out)
    check("--report never writes and exits 0 on findings", c.main(["check_profile_sources.py", "--report", str(root)]) == 0)

    # step 7: the guard. The fixture's findings, then an allow-list that names each one.
    put("tests_for_held/test_held.py", "FOV_DEG = 30\n")
    base = [
        {"path": "apps/a/src/a/cli.py", "name": "--cruise-mps", "class": "tracked", "reason": "r", "closes": "step 6b"},
        {"path": "apps/a/src/a/cli.py", "name": "--odom-track-width-m", "class": "not_a_value", "reason": "r"},
        {"path": "apps/mission-control/robots.example/fake-1.json", "name": "adapter.full_speed_mps", "class": "not_a_value", "reason": "r"},
        {"path": "libs/l/src/l/const.py", "name": "FOV_DEG", "class": "held_equal", "reason": "r", "test": "tests_for_held/test_held.py"},
        {"path": "robots/bot/calibration/sim.json", "name": "fov_deg", "class": "not_a_value", "reason": "r"},
    ]

    def guard(entries, tracked_max=1):
        allow = root / "allow.json"
        allow.write_text(json.dumps({"tracked_max": tracked_max, "entries": entries}))
        return c.guard(root, allow)

    def with_(i, **kw):
        out = [dict(e) for e in base]
        out[i].update(kw)
        return out

    def has(problems, text):
        return any(text in p for p in problems)

    check("a listed finding passes: every finding has an entry, a reason, a held_equal test with the name, a tracked entry's closes", guard(base) == [], guard(base))
    check("a B finding is listed by its path and its JSON path", guard(base) == [] and any(e["name"] == "adapter.full_speed_mps" for e in base))
    check("an unlisted finding fails", has(guard(base[1:]), "unlisted finding: A apps/a/src/a/cli.py:3 --cruise-mps"), guard(base[1:]))
    check("an unlisted B finding fails", has(guard(base[:2] + base[3:]), "unlisted finding: B apps/mission-control"), guard(base[:2] + base[3:]))
    check("a B entry named by the key alone (not its JSON path) is stale and its finding unlisted", has(guard(with_(2, name="full_speed_mps")), "stale entry")
          and has(guard(with_(2, name="full_speed_mps")), "unlisted finding: B"))
    check("a stale entry (no finding) fails", has(guard(base + [{"path": "libs/l/src/l/gone.py", "name": "GONE_S", "class": "not_a_value", "reason": "r"}]), "stale entry"))
    check("an entry whose name moved to another file is stale and the finding unlisted", has(guard(with_(3, path="libs/l/src/l/other.py")), "stale entry"))
    check("an empty reason fails", has(guard(with_(1, reason="  ")), "empty reason"), guard(with_(1, reason="  ")))
    check("a missing reason fails", has(guard([{k: v for k, v in e.items() if k != "reason"} if i == 1 else e for i, e in enumerate(base)]), "empty reason"))
    check("an unknown class fails", has(guard(with_(1, **{"class": "fixed_later"})), "unknown class"), guard(with_(1, **{"class": "fixed_later"})))
    check("a held_equal entry whose test lacks the name fails", has(guard(with_(3, name="FOV_DEG", test="libs/l/src/l/clean.py")), "does not contain"))
    check("a held_equal entry whose test file is missing fails", has(guard(with_(3, test="tests_for_held/nope.py")), "does not contain"))
    check("a held_equal entry with no test field fails", has(guard([{k: v for k, v in e.items() if k != "test"} if i == 3 else e for i, e in enumerate(base)]), "does not contain"))
    check("a tracked entry without closes fails", has(guard(with_(0, closes="")), "without `closes`"), guard(with_(0, closes="")))
    check("more tracked entries than tracked_max fails", has(guard(base, tracked_max=0), "tracked_max is 0"), guard(base, tracked_max=0))
    check("a tracked count at or under tracked_max passes", guard(base, tracked_max=2) == [])
    check("a duplicate entry fails", has(guard(base + [base[1]]), "duplicate entry"))
    (root / "bad.json").write_text("[]")
    check("an allow-list that is not there, or not the shape, fails and does not raise", has(c.guard(root, root / "none.json"), "unreadable")
          and has(c.guard(root, root / "bad.json"), "unreadable"))
    # the exit codes, through main: the repo's own allow-list is looked for at ROOT/scripts/profile_sources.allow.json
    put("scripts/profile_sources.allow.json", {"tracked_max": 1, "entries": base})
    check("main exits 0 when every finding is listed", c.main(["check_profile_sources.py", str(root)]) == 0)
    put("scripts/profile_sources.allow.json", {"tracked_max": 1, "entries": base[1:]})
    check("main exits 1 on an unlisted finding", c.main(["check_profile_sources.py", str(root)]) == 1)
    put("other.json", {"tracked_max": 1, "entries": base})
    check("main --allow names another list", c.main(["check_profile_sources.py", str(root), "--allow", str(root / "other.json")]) == 0)
finally:
    shutil.rmtree(root, True)

print("test_check_profile_sources " + ("FAIL " + ", ".join(failures) if failures else "PASS"))
sys.exit(1 if failures else 0)
