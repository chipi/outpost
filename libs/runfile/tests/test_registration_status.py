"""CAT-5 on the registry (RFC-0046, "CAT-5, decided by the operator"): a registration has a `status` and, for each environment it supports, an entry with a
`status` (the shared rules are runfile.catalogstatus); the registry refuses one without them and reads each environment as draft, verified or stale against
that environment's merged profile; `runfile.verifyrun` writes the machine-neutral summary and the `verified` block of a simulator environment, and never `real`'s.
Run: cd libs/runfile && uv run python tests/test_registration_status.py"""

import copy
import json
import re
import shutil
import socket
import tempfile
import unittest
from pathlib import Path

from helpers import small_profile
from runfile import catalogstatus, installation, profile, registry, verifyrun
from runfile.registry import RegistrationError

REPO = Path(__file__).resolve().parents[3]
STAGES = {"inputs": "PASS", "bring-up": "PASS", "placement": "PASS", "run": "PASS", "down": "PASS"}
COMMIT = "0123456789abcdef0123456789abcdef01234567"
GOOD = {"registration": 1, "name": "rover", "profile": "profile.json", "status": "active",
        "environments": {"mujoco": {"status": "draft"}, "real": {"status": "draft"}}}


def render(d):
    """A registration as the repository's files are laid out: one line per environment."""
    envs = d.get("environments")
    if not isinstance(envs, dict) or not all(isinstance(v, dict) for v in envs.values()):
        return json.dumps(d, indent=2)
    head = json.dumps({k: v for k, v in d.items() if k != "environments"}, indent=2)
    return head[:-2] + ',\n  "environments": {\n' + ",\n".join(f"    {json.dumps(k)}: {json.dumps(v)}" for k, v in envs.items()) + "\n  }\n}\n"


class Rover(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="regstatus-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.profile = small_profile()
        note = {"measured": "on a bench", "why": "the simulator and the robot differ", "provenance": {"cruise_mps": "assumed"}}
        self.profile["variants"] = {"sim": {"locomotion": {"cruise_mps": 0.31, **note}}, "real": {"locomotion": {"cruise_mps": 0.29, **note}}}
        self.reg = self.tmp / "registration.json"
        self.put(GOOD)

    def put(self, d):
        self.reg.write_text(render(d))
        (self.tmp / "profile.json").write_text(json.dumps(self.profile))
        return self.reg

    def load(self, d=None):
        if d is not None:
            self.put(d)
        return registry.load_registration(self.reg, "rover")

    def inst(self):
        p = self.tmp / "installation.json"
        p.write_text(json.dumps({"installation": 1, "robots": {"rover": {"registration": str(self.reg)}}}))
        return installation.load(p)

    def verify(self, env="mujoco"):
        return verifyrun.write(self.reg, env, STAGES, ["2026-12-18T10-00-00-rover-1"], commit=COMMIT, date="2026-12-18")


class TestRegistryRefusals(Rover):
    def test_a_good_registration_reads_its_status_and_environments(self):
        r = self.load()
        self.assertEqual(r.STATUS, "active")
        self.assertEqual({k: v["status"] for k, v in r.ENVIRONMENTS.items()}, {"mujoco": "draft", "real": "draft"})

    def test_refused(self):
        def without(*path):
            d = copy.deepcopy(GOOD)
            node = d
            for k in path[:-1]:
                node = node[k]
            del node[path[-1]]
            return d

        verified = {"at": "2026-12-18", "by": "x", "commit": COMMIT, "profile_sha256": "a" * 64, "check": "verified-mujoco.json"}
        for what, d, why in (
            ("no status", without("status"), r"'status' is required"),
            ("a status that is not a robot's", {**GOOD, "status": "draft"}, r"status must be one of active, retired"),
            ("no environments", without("environments"), r"'environments' is required"),
            ("an empty environments", {**GOOD, "environments": {}}, r"'environments' must name at least one"),
            ("an environment with no status", {**GOOD, "environments": {"mujoco": {}}}, r"environments\.mujoco: status is required"),
            ("an environment that is not an object", {**GOOD, "environments": {"mujoco": "draft"}}, r"environments\.mujoco must be an object"),
            ("an environment status that is not one", {**GOOD, "environments": {"mujoco": {"status": "active"}}}, r"status must be one of draft, verified"),
            ("a verified environment with no verified block", {**GOOD, "environments": {"mujoco": {"status": "verified"}}}, r"verified is missing"),
            ("a draft with a verified block", {**GOOD, "environments": {"mujoco": {"status": "draft", "verified": verified}}}, r"verified is given"),
            ("a verified whose check file is not there", {**GOOD, "environments": {"mujoco": {"status": "verified", "verified": verified}}}, r"verified-mujoco\.json"),
            ("an environment name that is not one", {**GOOD, "environments": {"Mu Joco": {"status": "draft"}}}, r"environment name"),
        ):
            with self.subTest(what), self.assertRaisesRegex(RegistrationError, why):
                self.load(d)


class TestStates(Rover):
    def test_draft(self):
        states = registry.environment_states("rover", self.inst())
        self.assertEqual({k: v["state"] for k, v in states.items()}, {"mujoco": "draft", "real": "draft"})

    def test_verified_then_stale_after_a_value_changes_not_after_a_provenance_change(self):
        self.verify()
        i = self.inst()
        self.assertEqual(registry.environment_states("rover", i)["mujoco"]["state"], "verified")
        self.assertEqual(registry.environment_states("rover", i)["real"]["state"], "draft")

        self.profile["locomotion"]["measured"] = "a note added"
        self.profile["locomotion"]["provenance"] = {"cruise_mps": "sim-measured"}
        self.profile["variants"]["sim"]["locomotion"]["why"] = "another reason"
        self.put(json.loads(self.reg.read_text()))
        self.assertEqual(registry.environment_states("rover", i)["mujoco"]["state"], "verified", "notes and provenance are not values")

        self.profile["variants"]["real"]["locomotion"]["cruise_mps"] = 0.2
        self.put(json.loads(self.reg.read_text()))
        self.assertEqual(registry.environment_states("rover", i)["mujoco"]["state"], "verified", "the real variant is not the simulator's profile")

        self.profile["variants"]["sim"]["locomotion"]["cruise_mps"] = 0.33
        self.put(json.loads(self.reg.read_text()))
        self.assertEqual(registry.environment_states("rover", i)["mujoco"]["state"], "stale", "a value of the sim variant moved")
        self.assertEqual(registry.environment_states("rover", i)["mujoco"]["status"], "verified", "stale is a reading, the file still says verified")

    def test_the_sha_is_the_environments_merged_profile(self):
        block = self.verify()
        merged = profile.load_profile(self.tmp / "profile.json", "sim").data
        self.assertEqual(block["profile_sha256"], catalogstatus.profile_sha256(merged))


class TestRepositoryRegistrations(unittest.TestCase):
    EXPECTED = {"nxt-shooterbot": {"mujoco", "real"}, "ev3-base": {"mujoco", "real"}, "ev3-track3r": {"real"}, "duck": {"pollen", "real"}}

    def test_every_registration_has_its_status_and_environments(self):
        found = {p.parent.name: p for p in sorted((REPO / "robots").glob("*/registration.json"))}
        self.assertEqual(set(found), set(self.EXPECTED))
        for name, path in found.items():
            r = registry.load_registration(path, name)
            self.assertEqual(r.STATUS, "active", name)
            self.assertEqual(set(r.ENVIRONMENTS), self.EXPECTED[name], name)

    def test_what_the_operator_has_not_verified_is_draft(self):
        # `real` only by the operator after a goal on the robot (AGENTS.md rule 6); the duck's simulator is the operator's, not run here; the Track3r has no measured speed
        for name, env in (("nxt-shooterbot", "real"), ("ev3-base", "real"), ("ev3-track3r", "real"), ("duck", "real"), ("duck", "pollen")):
            r = registry.load_registration(REPO / "robots" / name / "registration.json", name)
            self.assertEqual(r.ENVIRONMENTS[env]["status"], "draft", (name, env))

    def test_no_verified_environment_reads_stale(self):
        for name in self.EXPECTED:
            reg = REPO / "robots" / name / "registration.json"
            tmp = Path(tempfile.mkdtemp(prefix="regstatus-"))
            self.addCleanup(shutil.rmtree, tmp, True)
            p = tmp / "installation.json"
            p.write_text(json.dumps({"installation": 1, "robots": {name: {"registration": str(reg)}}}))
            for env, row in registry.environment_states(name, installation.load(p)).items():
                self.assertIn(row["state"], ("draft", "verified"), (name, env, "the registered profile moved since it was verified: run make test-core-path VERIFY=1"))


class TestVerifyRun(Rover):
    def test_the_summary_has_the_stages_the_commit_the_checksum_the_date_and_the_run_keys(self):
        block = self.verify()
        s = json.loads((self.tmp / "verified-mujoco.json").read_text())
        self.assertEqual([x["stage"] for x in s["stages"]], list(verifyrun.STAGES))
        self.assertEqual({x["result"] for x in s["stages"]}, {"PASS"})
        self.assertEqual((s["commit"], s["date"], s["run_keys"]), (COMMIT, "2026-12-18", ["2026-12-18T10-00-00-rover-1"]))
        self.assertEqual(s["profile_sha256"], block["profile_sha256"])
        self.assertEqual(block, {"at": "2026-12-18", "by": "make test-core-path VERIFY=1", "commit": COMMIT, "profile_sha256": block["profile_sha256"],
                                 "check": "verified-mujoco.json"})
        r = self.load(json.loads(self.reg.read_text()))
        self.assertEqual(r.ENVIRONMENTS["mujoco"], {"status": "verified", "verified": block})
        self.assertEqual(r.ENVIRONMENTS["real"], {"status": "draft"}, "the other environment is untouched")

    def test_the_summary_holds_no_machine_data(self):
        self.verify()
        text = (self.tmp / "verified-mujoco.json").read_text()
        for what, bad in (("a path", re.search(r"(/home/|/work/|/tmp/|/var/|\\\\|[A-Za-z]:\\\\)", text)), ("an address", re.search(r"127\.0\.0\.1|localhost|\d+\.\d+\.\d+\.\d+", text)),
                          ("a port", re.search(r"\bport\b|:\d{4,5}\b", text, re.I)), ("a pid", re.search(r"\bpid\b", text, re.I)),
                          ("a load figure", re.search(r"\bload(avg)?\b", text, re.I)), ("this host's name", socket.gethostname() in text)):
            self.assertFalse(bad, f"the summary names {what}: {text}")
        self.assertEqual(set(json.loads(text)), {"summary", "robot", "environment", "stages", "commit", "profile_sha256", "date", "run_keys"})

    def test_check_summary_refuses_what_is_not_neutral(self):
        self.verify()
        good = json.loads((self.tmp / "verified-mujoco.json").read_text())
        for what, mut, why in (
            ("an extra field (a log path)", lambda s: s.update(log="/home/marko/x.log"), r"unknown fields"),
            ("a run key that is a path", lambda s: s.update(run_keys=["/work/data/run-1"]), r"run key"),
            ("a run key with a host and port", lambda s: s.update(run_keys=["127.0.0.1:8070"]), r"run key"),
            ("a stage that is not PASS", lambda s: s["stages"][2].update(result="FAIL"), r"PASS"),
            ("a stage missing", lambda s: s["stages"].pop(), r"stages"),
            ("a stage detail", lambda s: s["stages"][0].update(detail="port 8050"), r"unknown fields"),
            ("a commit that is not one", lambda s: s.update(commit="main"), r"commit"),
        ):
            s = copy.deepcopy(good)
            mut(s)
            with self.subTest(what), self.assertRaisesRegex(ValueError, why):
                verifyrun.check_summary(s)
        verifyrun.check_summary(good)

    def test_an_output_folder_takes_the_records_and_the_checkout_is_untouched(self):
        before = (self.reg.read_text(), sorted(p.name for p in self.tmp.iterdir()))
        out = self.tmp / "out"
        block = verifyrun.write(self.reg, "mujoco", STAGES, ["k-1"], commit=COMMIT, date="2026-12-18", out=out)
        self.assertEqual((self.reg.read_text(), sorted(p.name for p in self.tmp.iterdir() if p.name != "out")), before, "nothing beside the registration changed")
        self.assertTrue((out / "rover" / "verified-mujoco.json").is_file())
        copy = registry.load_registration(out / "rover" / "registration.json", "rover")
        self.assertEqual(copy.ENVIRONMENTS["mujoco"], {"status": "verified", "verified": block})
        self.assertEqual(copy.PROFILE, self.tmp / "profile.json", "the copy runs the registration's own profile")
        verifyrun.write(self.reg, "mujoco", STAGES, ["k-2"], commit=COMMIT, date="2026-12-18", out=out)
        self.assertEqual(json.loads((out / "rover" / "verified-mujoco.json").read_text())["run_keys"], ["k-2"], "a second run replaces the first in the folder")
        with self.assertRaisesRegex(ValueError, r"real.*only by the operator"):
            verifyrun.write(self.reg, "real", STAGES, ["k"], commit=COMMIT, date="2026-12-18", out=out)

    def test_real_is_refused_and_nothing_is_written(self):
        before = self.reg.read_text()
        with self.assertRaisesRegex(ValueError, r"real.*only by the operator"):
            self.verify("real")
        self.assertEqual(self.reg.read_text(), before)
        self.assertEqual(sorted(p.name for p in self.tmp.glob("verified-*")), [])

    def test_an_environment_the_registration_does_not_have_is_refused(self):
        with self.assertRaisesRegex(ValueError, r"pollen"):
            self.verify("pollen")

    def test_a_failed_stage_writes_nothing(self):
        before = self.reg.read_text()
        for bad in ({**STAGES, "placement": "FAIL"}, {k: v for k, v in STAGES.items() if k != "down"}):
            with self.assertRaises(ValueError):
                verifyrun.write(self.reg, "mujoco", bad, ["k-1"], commit=COMMIT, date="2026-12-18")
        self.assertEqual(self.reg.read_text(), before)
        self.assertEqual(sorted(p.name for p in self.tmp.glob("verified-*")), [])

    def test_the_registration_keeps_its_layout(self):
        self.reg.write_text('{\n  "registration": 1,\n  "name": "rover",\n  "profile": "profile.json",\n  "status": "active",\n  "environments": {\n'
                            '    "mujoco": {"status": "draft"},\n    "real": {"status": "draft"}\n  },\n  "placements": ["workstation"]\n}\n')
        self.verify()
        text = self.reg.read_text()
        self.assertIn('  "placements": ["workstation"]\n}', text)
        self.assertIn('    "real": {"status": "draft"}\n', text)
        self.assertTrue(text.endswith("}\n"))


if __name__ == "__main__":
    unittest.main()
