"""The statuses of what a catalog holds (RFC-0046 amendment A4 and A5.6, CAT-5): a sensor page's, and a robot registration's and its environments'.

A sensor page is `draft`, `verified` or `retired`. A robot is `active` or `retired`, and each of its environments is `draft` or `verified`: verified in a
simulator is the core path passed there; on `real` it is written only with the operator's go, after a goal driven on the real robot. A `verified` block
records what was checked, so a robot's can go stale: it names the merged profile's checksum, and a profile changed since reads as such.

Standard library only and importing nothing of the repository's: the Workshop keeps a byte-equal copy (`outpost_workshop/catalogstatus.py`, held equal
by `apps/workshop/tests/test_catalogstatus_copy.py`), as it does the vocabulary. Every check raises ValueError naming where and what is wrong.
"""

import datetime
import hashlib
import json
import re

SENSOR_STATUSES = ("draft", "verified", "retired")
ROBOT_STATUSES = ("active", "retired")
ENVIRONMENT_STATUSES = ("draft", "verified")

CHECK_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")  # a bare file name: the check's evidence is kept beside the page or the registration, never named by a path
DATE = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")
COMMIT = re.compile(r"^[0-9a-f]{7,40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _obj(raw, where: str, required=(), optional=()) -> None:
    if not isinstance(raw, dict):
        raise ValueError(f"{where} must be an object")
    for k in required:
        if k not in raw:
            raise ValueError(f"{where}: {k} is required")
    extra = set(raw) - set(required) - set(optional)
    if extra:
        raise ValueError(f"{where}: unknown fields {sorted(extra)} (the fields are {sorted((*required, *optional))})")


def _text(v, where: str) -> None:
    if not (isinstance(v, str) and v.strip()):
        raise ValueError(f"{where} must be a non-empty string, not {v!r}")


def _date(v, where: str) -> None:
    if not (isinstance(v, str) and DATE.match(v)):
        raise ValueError(f"{where} must be a date, YYYY-MM-DD or YYYY-MM (a bare year is refused), not {v!r}")
    try:
        datetime.date.fromisoformat(v if len(v) == 10 else v + "-01")
    except ValueError:
        raise ValueError(f"{where} must be a real date, not {v!r}") from None


def _check_file(v, where: str, folder: str) -> None:
    _text(v, where)
    if not CHECK_FILE.match(v) or v in (".", ".."):
        raise ValueError(f"{where} must be a file name in {folder}, not {v!r}")


def _pairing(status, verified_given: bool, where: str, whose: str) -> None:
    if (status == "verified") != verified_given:
        raise ValueError(f"{where}.verified is the record of the check that made {whose} verified: it belongs to {whose} with status 'verified' and to no other "
                         f"(status is {status!r}, verified is {'given' if verified_given else 'missing'})")


def check_sensor_status(raw: dict, where: str) -> None:
    """A sensor page's `status` and `verified`: `verified` is `{at, by, check}` and optionally `differences`, the facts the device reported differently
    when the page was promoted (Promote never edits a fact)."""
    if raw.get("status") not in SENSOR_STATUSES:
        raise ValueError(f"{where}.status must be one of {', '.join(SENSOR_STATUSES)}, not {raw.get('status')!r}")
    _pairing(raw["status"], "verified" in raw, where, "a page")
    if "verified" not in raw:
        return
    v, w = raw["verified"], f"{where}.verified"
    _obj(v, w, ("at", "by", "check"), ("differences",))
    _date(v["at"], f"{w}.at")
    _text(v["by"], f"{w}.by")
    _check_file(v["check"], f"{w}.check", "the page's folder")
    if "differences" in v:
        if not isinstance(v["differences"], list):
            raise ValueError(f"{w}.differences must be a list")
        for i, d in enumerate(v["differences"]):
            _obj(d, f"{w}.differences[{i}]", ("fact", "term", "page", "device"))
            _text(d["fact"], f"{w}.differences[{i}].fact")
            _text(d["term"], f"{w}.differences[{i}].term")


def check_robot_status(status, where: str) -> None:
    """A robot's own status: `active`, or `retired` (no longer built or driven, kept so its runs still resolve)."""
    if status not in ROBOT_STATUSES:
        raise ValueError(f"{where}.status must be one of {', '.join(ROBOT_STATUSES)}, not {status!r}")


def check_environment_status(raw: dict, where: str) -> None:
    """One environment's `status` and `verified`: `verified` is `{at, by, commit, profile_sha256, check}`, the commit and the merged profile's checksum
    it was verified at, and `check` the machine-neutral summary file beside the registration."""
    _obj(raw, where, ("status",), ("verified",))
    if raw["status"] not in ENVIRONMENT_STATUSES:
        raise ValueError(f"{where}.status must be one of {', '.join(ENVIRONMENT_STATUSES)}, not {raw['status']!r}")
    _pairing(raw["status"], "verified" in raw, where, "an environment")
    if "verified" not in raw:
        return
    v, w = raw["verified"], f"{where}.verified"
    _obj(v, w, ("at", "by", "commit", "profile_sha256", "check"))
    _date(v["at"], f"{w}.at")
    _text(v["by"], f"{w}.by")
    if not (isinstance(v["commit"], str) and COMMIT.match(v["commit"])):
        raise ValueError(f"{w}.commit must be a commit id, 7 to 40 lower-case hex digits, not {v['commit']!r}")
    if not (isinstance(v["profile_sha256"], str) and SHA256.match(v["profile_sha256"])):
        raise ValueError(f"{w}.profile_sha256 must be 64 lower-case hex digits, not {v['profile_sha256']!r}")
    _check_file(v["check"], f"{w}.check", "the registration's folder")


# what a profile says about its values, not a value the robot runs on: the notes (`runfile.profile.META`), where each number came from (`provenance`) and
# the format's version; a change to them alone must not make a verified robot read stale
NOT_VALUES = frozenset(("measured", "why", "provenance", "profile_version"))


def _values(v):
    if isinstance(v, dict):
        return {k: _values(x) for k, x in v.items() if k not in NOT_VALUES}
    if isinstance(v, list):
        return [_values(x) for x in v]
    return v


def profile_sha256(merged: dict) -> str:
    """The checksum of a merged profile's values: `NOT_VALUES` dropped at every level, then its canonical JSON (keys sorted, no spaces) hashed, so the
    same values give the same checksum whatever the file's layout and notes."""
    return hashlib.sha256(json.dumps(_values(merged), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def environment_state(raw: dict, merged_profile: dict) -> str:
    """What an environment's status reads as now: `draft`, `verified`, or `stale` when the merged profile is not the one it was verified with
    (still drivable; shown as "verified, profile changed since")."""
    if raw["status"] != "verified":
        return "draft"
    return "verified" if raw["verified"]["profile_sha256"] == profile_sha256(merged_profile) else "stale"
