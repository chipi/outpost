"""The statuses of what a catalog holds (runfile.catalogstatus; RFC-0046 amendment A4 and A5.6, CAT-5): a sensor page's, a robot's and its environments',
and a verified environment read as stale when the merged profile changed since.
Run: cd libs/runfile && uv run python tests/test_catalogstatus.py"""

import unittest

from runfile import catalogstatus as cs

SHA = "a" * 64
VERIFIED = {"at": "2026-12-18", "by": "the core path, VERIFY=1", "commit": "f689b1c0", "profile_sha256": SHA, "check": "verify-mujoco-2026-12-18.json"}


class TestSensorStatus(unittest.TestCase):
    def test_a_draft_and_a_verified_page(self):
        cs.check_sensor_status({"status": "draft"}, "sensor")
        cs.check_sensor_status({"status": "verified", "verified": {"at": "2026-12-18", "by": "operator", "check": "check-2026-12-18.json"}}, "sensor")

    def test_refused(self):
        for raw, why in (
            ({"status": "active"}, r"sensor\.status must be one of draft, verified, retired"),
            ({"status": "draft", "verified": {"at": "2026-12-18", "by": "x", "check": "c"}}, r"record of the check.*status is 'draft', verified is given"),
            ({"status": "verified"}, r"verified is missing"),
            ({"status": "verified", "verified": {"at": "2026-12-18", "by": "x", "check": "../c"}}, r"verified\.check must be a file name in the page's folder"),
        ):
            with self.subTest(raw), self.assertRaisesRegex(ValueError, why):
                cs.check_sensor_status(raw, "sensor")


class TestRobotStatus(unittest.TestCase):
    def test_active_and_retired_only(self):
        cs.check_robot_status("active", "robot")
        cs.check_robot_status("retired", "robot")
        for bad in ("draft", "verified", None):
            with self.subTest(bad), self.assertRaisesRegex(ValueError, r"robot\.status must be one of active, retired"):
                cs.check_robot_status(bad, "robot")

    def test_an_environment_draft_or_verified(self):
        cs.check_environment_status({"status": "draft"}, "robot.environments.real")
        cs.check_environment_status({"status": "verified", "verified": VERIFIED}, "robot.environments.mujoco")

    def test_an_environment_refused(self):
        w = "robot.environments.mujoco"
        for raw, why in (
            ({}, r"mujoco: status is required"),
            ({"status": "retired"}, r"status must be one of draft, verified"),
            ({"status": "verified"}, r"verified is missing"),
            ({"status": "draft", "verified": VERIFIED}, r"verified is given"),
            ({"status": "verified", "verified": {**VERIFIED, "log": "/work/x"}}, r"unknown fields \['log'\]"),
            ({"status": "verified", "verified": {k: v for k, v in VERIFIED.items() if k != "profile_sha256"}}, r"profile_sha256 is required"),
            ({"status": "verified", "verified": {**VERIFIED, "commit": "HEAD"}}, r"commit must be a commit id"),
            ({"status": "verified", "verified": {**VERIFIED, "profile_sha256": "abc"}}, r"profile_sha256 must be 64 lower-case hex digits"),
            ({"status": "verified", "verified": {**VERIFIED, "check": "/home/x/verify.json"}}, r"check must be a file name in the registration's folder"),
            ({"status": "verified", "verified": {**VERIFIED, "at": "2026"}}, r"at must be a date"),
        ):
            with self.subTest(raw), self.assertRaisesRegex(ValueError, why):
                cs.check_environment_status(raw, w)


class TestStale(unittest.TestCase):
    def test_the_checksum_is_of_the_values_not_the_layout(self):
        self.assertEqual(cs.profile_sha256({"a": 1, "b": {"c": 2}}), cs.profile_sha256({"b": {"c": 2}, "a": 1}))
        self.assertNotEqual(cs.profile_sha256({"a": 1}), cs.profile_sha256({"a": 2}))

    def test_notes_provenance_and_version_do_not_count(self):
        base = {"profile_version": 4, "drive": {"speed_m_s": 0.2, "measured": "2026-12-01", "why": "datasheet", "provenance": {"speed_m_s": "assumed"}},
                "sensors": [{"range_m": 0.7, "why": "guess"}]}
        notes = {"profile_version": 5, "drive": {"speed_m_s": 0.2, "measured": "2026-12-18", "why": "sim run", "provenance": {"speed_m_s": "sim-measured"}},
                 "sensors": [{"range_m": 0.7, "why": "measured in MuJoCo"}]}
        self.assertEqual(cs.profile_sha256(base), cs.profile_sha256(notes))
        moved = {**base, "sensors": [{"range_m": 0.8, "why": "guess"}]}
        self.assertNotEqual(cs.profile_sha256(base), cs.profile_sha256(moved))

    def test_draft_verified_and_stale(self):
        profile = {"drive": {"speed_m_s": 0.2}}
        env = {"status": "verified", "verified": {**VERIFIED, "profile_sha256": cs.profile_sha256(profile)}}
        self.assertEqual(cs.environment_state({"status": "draft"}, profile), "draft")
        self.assertEqual(cs.environment_state(env, profile), "verified")
        self.assertEqual(cs.environment_state(env, {"drive": {"speed_m_s": 0.25}}), "stale")


if __name__ == "__main__":
    unittest.main()
