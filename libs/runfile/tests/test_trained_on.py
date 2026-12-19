"""The model record (RFC-0044 section 4.3, runfile.modelrecord): a record holds everything the model is, a record missing a field is refused, and a record whose
`trained_on.values` differ from the profile is reported as trained on other values. No robot's package.
Run: cd libs/runfile && uv run python tests/test_trained_on.py"""

import copy

from helpers import Checks, small_profile
from runfile import modelrecord
from runfile.profile import Profile, merge_variant, validate_profile

check = Checks("TRAINED ON")
SHA = "ab" * 32
PROFILE = Profile(merge_variant(validate_profile(small_profile()), "sim"), "sim")      # locomotion.cruise_mps 0.3


def record(**over) -> dict:
    return {**modelrecord.for_model(SHA, "duck", "local_controller", "Mjlab-Nav-MicroDuck", 0.02, 0.12), **over}


def refused(raw, *words):
    try:
        modelrecord.check(raw, "the record")
    except ValueError as e:
        return all(w in str(e) for w in words), str(e)
    return False, "not refused"


# ---- the record's shape ------------------------------------------------------------------------------------------------------------------
good = record()
check("a record for a model trained so far is valid, and `trained_on` is empty (it was not recorded)",
      modelrecord.check(good, "the record") == good and good["trained_on"] == {"profile_checksum": None, "values": {}}, good["trained_on"])
check("it holds every field of RFC 4.3", set(good) == {"sha256", "robot", "layer", "task", "obs_layout", "policy_step_s", "lateral_limit", "residual",
                                                       "floor_validity_m", "default_pose", "trained_on"}, sorted(good))
for field in ("sha256", "robot", "layer", "obs_layout", "policy_step_s", "lateral_limit", "residual", "floor_validity_m", "default_pose", "trained_on"):
    short = {k: v for k, v in good.items() if k != field}
    check(f"must fail: a record missing {field} is refused, naming it", *refused(short, field))
for field in ("limits", "slew", "max_age_s", "lateral_ratio"):
    short = copy.deepcopy(good)
    del short["residual"][field]
    check(f"must fail: a record whose residual lacks {field} is refused, naming it", *refused(short, "residual", field))
joint = copy.deepcopy(good)
del joint["default_pose"]["neck_pitch"]
check("must fail: a default pose that lacks a joint is refused, naming it", *refused(joint, "default_pose", "neck_pitch"))
check("must fail: a field the record does not have is refused", *refused({**good, "colour": "red"}, "colour"))
check("must fail: a sha256 that is not 64 hex is refused", *refused({**good, "sha256": "ab"}, "sha256", "64"))
apart = copy.deepcopy(good)
apart["residual"]["limits"][1] = 0.0
check("must fail: a lateral limit the residual's limits do not repeat is refused (one number, said twice)", *refused(apart, "lateral_limit", "limits"))
check("must fail: a floor depth that is not a positive number is refused", *refused({**good, "floor_validity_m": -1.0}, "floor_validity_m"))
check("must fail: a trained_on with no values is refused", *refused({**good, "trained_on": {"profile_checksum": None}}, "trained_on", "values"))
check("a record is told from a bare sidecar by its own fields", modelrecord.is_record(good) and not modelrecord.is_record(
    {"robot": "duck", "layer": "local_controller", "sha256": SHA, "policy_step_s": 0.1, "lateral_limit": 0.0}))

# ---- trained on other values -------------------------------------------------------------------------------------------------------------
check("no recorded values: nothing to report", modelrecord.trained_on_report(good, PROFILE) == [])
same = record(trained_on={"profile_checksum": None, "values": {"locomotion.cruise_mps": 0.3}})
check("a value equal to the profile's: nothing to report", modelrecord.trained_on_report(same, PROFILE) == [])
other = record(trained_on={"profile_checksum": None, "values": {"locomotion.cruise_mps": 0.25, "footprint.radius_m": 0.1}})
said = modelrecord.trained_on_report(other, PROFILE)
check("a value that differs: reported, naming the key, what it trained on and what the profile has (only that one)",
      len(said) == 1 and "locomotion.cruise_mps" in said[0] and "0.25" in said[0] and "0.3" in said[0], said)
gone = record(trained_on={"profile_checksum": None, "values": {"locomotion.no_such": 1.0}})
check("a value the profile does not have: reported as trained on other values", len(modelrecord.trained_on_report(gone, PROFILE)) == 1,
      modelrecord.trained_on_report(gone, PROFILE))

check.done()
