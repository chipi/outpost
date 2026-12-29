"""The profile's `perception` sensor kind (RFC-0053 3.9.1, Revision 1): a block of the simulator's variant with the provenance rules of RFC-0044 (a number of a block with `measured` names
its kind, the vocabulary's per kind), refused in the real variant (ADR-0028 decision 6), and each malformed field named. The fixture is the EV3 base with a simulated depth camera
and this block, the stand-in of the perception tests for `ev3-base-oak`.
Run: cd libs/runfile && uv run python tests/test_perception_profile.py"""

import copy
import json
from pathlib import Path

from helpers import Checks
from runfile import profile

check = Checks("PERCEPTION PROFILE")
FIXTURE = Path(__file__).resolve().parents[3] / "apps" / "perception" / "tests" / "fixtures" / "ev3-base-oak.profile.json"
RAW = json.loads(FIXTURE.read_text())


p = profile.load_profile(FIXTURE, "sim")
per = p.data["sensors"]["perception"]
check("the fixture is a valid profile and its sim variant has the perception block", per["segment"] == "vision.point" and per["period_s"] == 3.0 and set(per["vocabulary"]) == {"red_cube", "blue_ball"})
check("the base has none: the EV3 base itself is a vanilla robot", "perception" not in profile.load_profile(Path(__file__).resolve().parents[3] / "robots" / "ev3-base" / "profile.json", "sim").data["sensors"])
check("the real variant has none, and the camera is the simulator's too", "perception" not in profile.load_profile(FIXTURE, "real").data["sensors"] and "oak" not in profile.load_profile(FIXTURE, "real").data["sensors"])
check("the kind is in SENSOR_KINDS", "perception" in profile.SENSOR_KINDS)

raw = copy.deepcopy(RAW)
raw["variants"]["real"]["sensors"] = {"perception": copy.deepcopy(RAW["variants"]["sim"]["sensors"]["perception"])}
try:
    profile.validate_profile(raw)
    err = None
except profile.FormatError as exc:
    err = str(exc)
check("a real variant that names a perception sensor is refused, naming ADR-0028 decision 6", err is not None and "ADR-0028 decision 6" in err and "sensors.perception" in err, err)
raw = copy.deepcopy(RAW)
raw["sensors"]["rm"] = {"kind": "perception", "segment": "vision.point"}
try:
    profile.validate_profile(raw)
    base_err = None
except profile.FormatError as exc:
    base_err = str(exc)
check("... in the base", base_err is not None and "perception" in base_err, base_err)


def mutate(fn):
    raw = copy.deepcopy(RAW)
    fn(raw["variants"]["sim"]["sensors"]["perception"])
    try:
        profile.validate_profile(raw)
    except profile.FormatError as exc:
        return str(exc)
    return None


CASES = {
    "an unknown field": (lambda b: b.update(notes="x"), "unknown fields"),
    "a period of 0": (lambda b: b.update(period_s=0), "period_s"),
    "a segment that is not text": (lambda b: b.update(segment=3), "segment"),
    "a count of calls: a search ends by its time and its money, not by the robot (RFC-0053 3.9.3 as amended 2026-12-29)": (lambda b: b.update(max_calls_per_goal=50), "max_calls_per_goal"),
    "a number with no kind in provenance": (lambda b: b["provenance"].pop("period_s"), "provenance.period_s"),
    "a vocabulary number with no kind": (lambda b: b["provenance"].pop("vocabulary.red_cube.radius_m"), "vocabulary.red_cube.radius_m"),
    "a provenance entry that is not a number of the block": (lambda b: b["provenance"].update({"vocabulary.green.radius_m": "assumed"}), "is not a number of the block"),
    "a provenance kind that is not one": (lambda b: b["provenance"].update(period_s="guessed"), "not one of"),
    "an empty vocabulary": (lambda b: b.update(vocabulary={}), "vocabulary"),
    "a vocabulary row with no height band": (lambda b: b["vocabulary"]["red_cube"].pop("z1"), "vocabulary"),
    "a vocabulary row with z0 above z1": (lambda b: b["vocabulary"]["red_cube"].update(z0=0.2), "vocabulary"),
    "a vocabulary radius of 0": (lambda b: b["vocabulary"]["red_cube"].update(radius_m=0), "vocabulary"),
    "a vocabulary row with another key": (lambda b: b["vocabulary"]["red_cube"].update(colour="red"), "vocabulary"),
    "a hue past 360": (lambda b: b["vocabulary"]["red_cube"].update(hue_deg=[[342, 378]]), "vocabulary"),
    "a hue range the wrong way round": (lambda b: b["vocabulary"]["red_cube"].update(hue_deg=[[18, 0]]), "vocabulary"),
    "no hue at all": (lambda b: b["vocabulary"]["red_cube"].update(hue_deg=[]), "vocabulary"),
    "a hue with no provenance": (lambda b: b["vocabulary"]["red_cube"].update(hue_deg=[[0, 18]]), "vocabulary.red_cube.hue_deg"),
    "aliases that are not names": (lambda b: b["vocabulary"]["red_cube"].update(aliases=[1]), "vocabulary"),
    "a size for unlisted things with no height band": (lambda b: b.update(unlisted={"radius_m": 0.08}), "unlisted"),
    "a size for unlisted things with a hue: nothing is known of their colour": (lambda b: b.update(unlisted={"radius_m": 0.08, "z0": 0.0, "z1": 0.3, "hue_deg": [[0, 18]]}), "unlisted"),
    "a size for unlisted things with no provenance": (lambda b: b.update(unlisted={"radius_m": 0.08, "z0": 0.0, "z1": 0.3}), "provenance.unlisted"),
    "no why": (lambda b: b.pop("why"), "why"),
}
for name, (fn, word) in CASES.items():
    got = mutate(fn)
    check(f"{name} is refused, naming {word!r}", got is not None and word in got, got)

ok = copy.deepcopy(RAW)
row = ok["variants"]["sim"]["sensors"]["perception"]
row["vocabulary"]["red_cube"].update(radius_min_m=0.02, radius_max_m=0.04)
row["provenance"].update({"vocabulary.red_cube.radius_min_m": "assumed", "vocabulary.red_cube.radius_max_m": "assumed"})
try:
    profile.validate_profile(ok)
    good = True
except profile.FormatError as exc:
    good = str(exc)
check("a radius range is a valid optional pair, each with its kind", good is True, good)
row["unlisted"] = {"radius_m": 0.08, "z0": 0.0, "z1": 0.3}
row["provenance"]["unlisted"] = "assumed"
try:
    profile.validate_profile(ok)
    good = True
except profile.FormatError as exc:
    good = str(exc)
check("a size for the things a goal names and the vocabulary does not is a valid option", good is True, good)
check.done()
