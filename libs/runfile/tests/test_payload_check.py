"""The payload check's rules and its record (RFC-0039's revision of 2026-12-25, R7), without a simulator: FAIL at 30 degrees or a 0.1 s lift-off, MARGINAL at more than 5 degrees over the vanilla body's
peak in the same case, PASS otherwise, and `inconclusive` (never PASS or FAIL) until the speed, the tacho and the resting height survive the added mass; the record's shape, its refusal of
what is not a record, and its writer (beside the registration, or under a folder).
Run: cd libs/runfile && uv run python tests/test_payload_check.py"""

import copy
import json
import tempfile
from pathlib import Path

from helpers import Checks
from runfile import payloadcheck as pc

check = Checks("PAYLOAD CHECK")


def case(pitch=10.0, roll=1.0, lift=0.0):
    return {"peak_pitch_deg": pitch, "peak_roll_deg": roll, "pitch_t": 1.5, "roll_t": 0.7, "lift_longest_s": lift, "lift_element": None if lift == 0 else "left"}


def run(**over):
    r = {"cases": {name: case() for name in pc.CASES}, "rest_z_m": 0.0618, "steady_speed_mps": 0.48, "tacho_error": 0.04, "mass_kg": 1.61, "com_m": [0.0, 0.0, 0.09],
         "margins": {"front": {"distance_m": 0.02, "tilt_deg": 13.0}}, "mujoco": "3.10.0"}
    r.update(over)
    return r


vanilla = run(mass_kg=0.85)
verdict = lambda variant, base=vanilla: pc.evaluate(variant, base, 0.497)       # noqa: E731

v = verdict(run())
check("the same peaks as the vanilla body's, the same speed, tacho and height: PASS, with the room left under each threshold", v["result"] == "PASS" and v["inconclusive_because"] == []
      and v["margins_to_thresholds"]["start"]["pitch_to_fail_deg"] == 20.0 and v["margins_to_thresholds"]["start"]["pitch_to_marginal_deg"] == 5.0, v["margins_to_thresholds"]["start"])
r = run()
r["cases"]["stop"] = case(pitch=15.0)
check("a peak 5 degrees over the vanilla body's is not MARGINAL (more than 5)", verdict(r)["result"] == "PASS")
r["cases"]["stop"] = case(pitch=15.01)
check("a peak more than 5 degrees over the vanilla body's, in the same case, is MARGINAL", verdict(r)["result"] == "MARGINAL")
r = run()
r["cases"]["arc"] = case(roll=-12.0)
check("... by roll, too, and by the size of the peak whatever its sign", verdict(r)["result"] == "MARGINAL")
r = run()
r["cases"]["pivot"] = case(pitch=-29.9)
check("29.9 degrees is not a FAIL (it is MARGINAL: 5 over the vanilla's 10)", verdict(r)["result"] == "MARGINAL")
for what, c in (("a pitch of 30 degrees", case(pitch=30.0)), ("a roll of -30 degrees", case(roll=-30.0)), ("a drive element off the floor for 0.1 s", case(lift=0.1))):
    r = run()
    r["cases"]["start"] = c
    check(f"FAIL: {what}", verdict(r)["result"] == "FAIL" and verdict(r)["margins_to_thresholds"]["start"] is not None, verdict(r)["result"])
r = run()
r["cases"]["start"] = case(lift=0.099)
check("a lift-off of 0.099 s is not a FAIL", verdict(r)["result"] != "FAIL")
bad_speed, bad_tacho, bad_z = run(steady_speed_mps=0.40), run(tacho_error=0.10), run(rest_z_m=0.0575)
for what, r, name in (("the steady speed 8 cm/s from the vanilla body's", bad_speed, "speed"), ("the tacho's error 6 points from the vanilla body's", bad_tacho, "tacho"),
                      ("the resting height 4 mm lower", bad_z, "rest_height")):
    got = verdict(r)
    check(f"inconclusive, and naming `{name}`, when {what}", got["result"] == "inconclusive" and got["inconclusive_because"] == [name], got["inconclusive_because"])
r = run(steady_speed_mps=0.40)
r["cases"]["start"] = case(pitch=45.0)
check("a FAIL by the peaks is not claimed while the model's speed did not survive: inconclusive", verdict(r)["result"] == "inconclusive")
check("no vanilla body's run: inconclusive, `no_baseline`", pc.evaluate(run(), None, 0.497)["result"] == "inconclusive" and pc.evaluate(run(), None, 0.497)["inconclusive_because"] == ["no_baseline"])
within = run(steady_speed_mps=0.48 + 0.03, tacho_error=0.04 + 0.02, rest_z_m=0.0618 - 0.003)
check("the survival tolerances are inclusive: 3 cm/s, 2 points and 3 mm are within", verdict(within)["result"] == "PASS", verdict(within)["inconclusive_because"])
try:
    verdict({**run(), "cases": {"start": case()}})
    ok = False
except ValueError as exc:
    ok = "cases are" in str(exc)
check("a run that lacks a case is refused, not read as a pass", ok)

# ---- the record -----------------------------------------------------------------------------------------------------------------------------------------------------
SHA, COMMIT = "a" * 64, "b" * 40
rec = pc.build("ev3-base-oak", "ev3-base", {"variant": run(), "vanilla": vanilla}, cruise_mps=0.497, kit_mass_kg=0.76, profile_sha256=SHA, commit=COMMIT, date="2026-12-26")
check("a record has exactly the fields, the result, both runs, the thresholds, the checksum, MuJoCo's version, the commit and the date", set(rec) == set(pc.FIELDS) and rec["result"] == "PASS"
      and rec["mujoco"] == "3.10.0" and rec["thresholds"] == {"fail_deg": 30.0, "fail_lift_s": 0.1, "marginal_deg": 5.0}, sorted(rec))
for what, change in (("a field it has no place for", lambda r: r.update(host="x")), ("a result that is not one", lambda r: r.update(result="OK")), ("a commit that is not one", lambda r: r.update(commit="HEAD")),
                     ("a machine's path in a text", lambda r: r["variant_run"]["margins"].update(where="/home/x/y")), ("an inconclusive with no reason", lambda r: r.update(result="inconclusive"))):
    bad = copy.deepcopy(rec)
    change(bad)
    try:
        pc.check_record(bad)
        ok = False
    except ValueError:
        ok = True
    check(f"a record with {what} is refused", ok)
with tempfile.TemporaryDirectory() as d:
    folder = Path(d) / "robots" / "ev3-base-oak"
    folder.mkdir(parents=True)
    reg = folder / "registration.json"
    reg.write_text(json.dumps({"name": "ev3-base-oak"}))
    path = pc.write(reg, rec)
    check("written beside the registration as payload-check.json, readable as it was", path == folder / "payload-check.json" and json.loads(path.read_text()) == rec)
    out = pc.write(reg, rec, out=Path(d) / "elsewhere")
    check("or under `out/<variant>/`, leaving the checkout alone", out == Path(d) / "elsewhere" / "ev3-base-oak" / "payload-check.json" and out.is_file())
    other = folder.parent / "ev3-base"
    other.mkdir()
    (other / "registration.json").write_text(json.dumps({"name": "ev3-base"}))
    try:
        pc.write(other / "registration.json", rec)
        ok = False
    except ValueError:
        ok = not (other / "payload-check.json").exists()
    check("a record of one robot is not written beside another's registration", ok)
check.done()
