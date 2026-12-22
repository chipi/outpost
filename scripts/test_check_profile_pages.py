"""Self-test of scripts/check_profile_pages.py (RFC-0043 section 3.4's CI check, integration step e): a robot profile's sensor that names a sensor page agrees with the page's
`settings.navigator` or says why (`page_why.<field>`), in each variant; a name with no page fails; a field the page does not give is not compared. Fixture trees in a temporary
folder. Run by `make lint`."""

import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_profile_pages as c  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        failures.append(name)


def nav(**values) -> dict:
    return {"settings": {"navigator": {k: {"value": v, "evidence": [], "why": "w"} for k, v in values.items()}}}


root = Path(tempfile.mkdtemp(prefix="cpp-"))


def tree(pages: dict, profiles: dict) -> Path:
    shutil.rmtree(root, True)
    for sid, body in pages.items():
        (root / "sensors" / sid).mkdir(parents=True)
        (root / "sensors" / sid / "sensor.json").write_text(body if isinstance(body, str) else json.dumps({"sensor_version": 1, "id": sid, **body}))
    for robot, body in profiles.items():
        (root / "robots" / robot).mkdir(parents=True)
        (root / "robots" / robot / "profile.json").write_text(json.dumps(body))
    return root


def profile(sensor_entry: dict, variants: dict | None = None) -> dict:
    return {"id": "rover", "sensors": {"range": {"kind": "range", **sensor_entry}}, **({"variants": variants} if variants is not None else {})}


def moved(value) -> dict:
    """A variant's sensor entry that gives `range_m` another value, as the profile's rules want it (`measured`, `why` and the number's kind)."""
    return {"sensors": {"range": {"range_m": value, "measured": "m", "why": "w", "provenance": {"range_m": "assumed"}}}}


def has(problems, text):
    return any(text in p for p in problems)


try:
    PAGE = {"us": nav(range_m=2.5, fov_deg=None)}
    both = {"sim": {}, "real": {}}

    check("a profile that agrees with its page passes", c.check(tree(PAGE, {"rover": profile({"sensor": "us", "range_m": 2.5}, both)})) == [])
    check("2 and 2.0 are the same value", c.check(tree({"us": nav(range_m=2)}, {"rover": profile({"sensor": "us", "range_m": 2.0}, both)})) == [])
    p = c.check(tree(PAGE, {"rover": profile({"sensor": "us", "range_m": 2.55}, both)}))
    check("a disagreement fails, in each variant, naming the file, the sensor, the field and both values",
          len(p) == 2 and all("robots/rover/profile.json" in x and "sensors.range" in x and "range_m" in x and "2.55" in x and "2.5" in x for x in p)
          and has(p, "(sim)") and has(p, "(real)"), p)
    p = c.check(tree(PAGE, {"rover": profile({"sensor": "us", "range_m": 2.55, "page_why": {"range_m": "the sensor sits behind a lens that cuts 5 cm"}}, both)}))
    check("a disagreement with a page_why for that field passes", p == [], p)
    p = c.check(tree(PAGE, {"rover": profile({"sensor": "us", "range_m": 2.55, "page_why": {"fov_deg": "other field"}}, both)}))
    check("a page_why for another field does not cover it", len(p) == 2, p)
    p = c.check(tree(PAGE, {"rover": profile({"sensor": "us", "range_m": 2.55, "page_why": {"range_m": "  "}}, both)}))
    check("an empty page_why does not cover it", len(p) == 2, p)
    p = c.check(tree(PAGE, {"rover": profile({"sensor": "us"}, both)}))
    check("a profile with no value for a field the page gives disagrees (the navigator would not run the page's number)", len(p) == 2 and has(p, "has none"), p)
    p = c.check(tree(PAGE, {"rover": profile({"sensor": "us", "range_m": 2.5}, {"sim": moved(2.0), "real": {}})}))
    check("a variant that moves the value off the page fails for that variant only", len(p) == 1 and "(sim)" in p[0], p)
    p = c.check(tree(PAGE, {"rover": profile({"sensor": "us", "range_m": 2.0}, {"sim": moved(2.5), "real": {}})}))
    check("a variant that puts the value on the page passes for it, and the base's own is the other variant's", len(p) == 1 and "(real)" in p[0], p)
    p = c.check(tree(PAGE, {"rover": profile({"sensor": "us", "range_m": 2.5}, {"sim": {"sensors": {"range": None}}, "real": {}})}))
    check("a sensor a variant removes is not compared there", p == [], p)

    p = c.check(tree(PAGE, {"rover": profile({"sensor": "nosuch", "range_m": 2.5}, both)}))
    check("a sensor naming no page fails, once", len(p) == 1 and "nosuch" in p[0] and "no page" in p[0], p)
    p = c.check(tree({"us": "{not json"}, {"rover": profile({"sensor": "us", "range_m": 2.5}, both)}))
    check("a page that does not parse fails", len(p) == 1 and "cannot be read" in p[0], p)
    p = c.check(tree(PAGE, {"rover": profile({"sensor": "../us", "range_m": 2.5}, both)}))
    check("a sensor that is not a page id fails", len(p) == 1 and "not a sensor page's id" in p[0], p)

    p = c.check(tree({"us": nav(range_m=2.5, range_min_m=0.03)}, {"rover": profile({"sensor": "us", "range_m": 2.5}, both)}))
    check("a field the page gives and the profile does not carry is a disagreement; one the page leaves null is not compared", len(p) == 2 and has(p, "range_min_m"), p)
    check("a page with no navigator settings gives nothing to compare", c.check(tree({"us": {"settings": {}}}, {"rover": profile({"sensor": "us", "range_m": 9}, both)})) == [])
    check("a page with no settings at all gives nothing to compare", c.check(tree({"us": {}}, {"rover": profile({"sensor": "us", "range_m": 9}, both)})) == [])
    check("a field the profile has and the page does not give is not compared", c.check(tree(PAGE, {"rover": profile({"sensor": "us", "range_m": 2.5, "fov_deg": 99, "emergency_mm": 1}, both)})) == [])

    check("a sensor that names no page is not looked at, as today", c.check(tree(PAGE, {"rover": profile({"range_m": 99}, both)})) == [])
    check("a profile with no variants block is compared as it is", has(c.check(tree(PAGE, {"rover": profile({"sensor": "us", "range_m": 3})})), "range_m"))
    p = c.check(tree(PAGE, {"a": profile({"sensor": "us", "range_m": 3}, both), "b": profile({"sensor": "us", "range_m": 2.5}, both)}))
    check("every robot is checked and the others' agreement does not hide one's disagreement", len(p) == 2 and all("robots/a/" in x for x in p), p)

    check("a tree with no profile naming a page passes with nothing to compare", c.check(tree(PAGE, {"rover": profile({"range_m": 2.5}, both)})) == [])
    check("a tree with no robots passes", c.check(tree(PAGE, {})) == [])
    check("main exits 0 on a clean tree and 1 on a failing one", c.main(["x", str(tree(PAGE, {"r": profile({"sensor": "us", "range_m": 2.5}, both)}))]) == 0
          and c.main(["x", str(tree(PAGE, {"r": profile({"sensor": "us", "range_m": 3}, both)}))]) == 1)
    repo = Path(__file__).resolve().parents[1]
    check("the repository's own profiles pass today (none names a page)", c.check(repo) == [], c.check(repo))
finally:
    shutil.rmtree(root, True)

print("test_check_profile_pages " + ("FAIL " + ", ".join(failures) if failures else "PASS"))
sys.exit(1 if failures else 0)
