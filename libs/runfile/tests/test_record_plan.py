"""What a reader is started with and recorded at comes from the profile (RFC-0053 Q1 and Q4, rule 1): `record_streams` and `record_hz` on a sensor entry, read by
`sensorreaders.record_plan`. The keys are in the sensor schema, and a sensor with `measured` names the kind of `record_hz`; with none the plan asks for no rate (the reader's default
applies and the run's `parts` says it); two rates for one reader are refused.
Run: cd libs/runfile && uv run python tests/test_record_plan.py"""

from helpers import Checks, small_profile
from runfile import profile, sensorreaders

check = Checks("RECORD PLAN")


def raises(fn, *a):
    try:
        fn(*a)
    except ValueError as e:         # FormatError is a ValueError
        return str(e) or True
    return False


check("a profile that names no recording keys plans no streams and no rate", sensorreaders.record_plan({"cam": {"kind": "depth_image"}}) == {"streams": [], "hz": None}
      and sensorreaders.record_plan(None) == {"streams": [], "hz": None})
check("the streams of every sensor, once each in the order first named, and the one rate",
      sensorreaders.record_plan({"a": {"record_streams": ["depth", "color"], "record_hz": 2.0}, "b": {"record_streams": ["color", "ir"], "record_hz": 2}})
      == {"streams": ["depth", "color", "ir"], "hz": 2.0})
check("must fail: two rates for one reader are refused, naming both", "2 recording rates" in str(raises(sensorreaders.record_plan, {"a": {"record_hz": 2.0}, "b": {"record_hz": 5.0}})))

base = small_profile()
base["plugins"]["range_sensing"] = "range1d@1"
entry = {"kind": "depth_image", "sensor": "fakecam", "port": "usb1", "record_streams": ["depth"], "record_hz": 2.0}
base["sensors"] = {"cam": dict(entry)}
check("the keys are in the sensor schema: a profile that names them is valid", not raises(profile.validate_profile, base), raises(profile.validate_profile, base))
with_measured = dict(base, sensors={"cam": dict(entry, measured="chosen for a test")})
check("must fail: a sensor with `measured` names the kind of `record_hz` (rule 1: a value carries its provenance)",
      "record_hz" in str(raises(profile.validate_profile, with_measured)), raises(profile.validate_profile, with_measured))
check("... and with its kind it is valid", not raises(profile.validate_profile, dict(base, sensors={"cam": dict(entry, measured="chosen for a test", provenance={"record_hz": "chosen"})})))
check("must fail: a rate that is not above 0 is refused", bool(raises(profile.validate_profile, dict(base, sensors={"cam": dict(entry, record_hz=-1.0)}))))
check("must fail: streams that are not a list of names are refused", bool(raises(profile.validate_profile, dict(base, sensors={"cam": dict(entry, record_streams="depth")}))))

check.done()
