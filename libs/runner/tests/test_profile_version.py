"""`--profile-version` (RFC-0044 step 6b, additive half): a run on a stored version of the robot's profile, read from `<store>/<robot>/N.json` with the store's `current`
left alone. The referee, `challenge` and `evaluation run` take it; the host service's referee is started with it; without it nothing changes (the installation's source, the
robot's own file, as before). Stand-in robot and scratch store, no simulator.
Run: make test-libs, or cd libs/runner && uv run python tests/test_profile_version.py"""

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path

from outpost_runner import evaluation_run, hostsession, robots
from runfile import installation, registry
from runfile.profile import checksum
from runfile.profilestore import Store, describe

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="profile-version-"))
atexit.register(shutil.rmtree, tmp, True)

profile = {"profile_version": 4, "id": "rover", "label": "Rover", "kind": "rover",
           "factsheet": {"typeSpecification": {"seriesName": "Rover", "mobileRobotKinematics": "DIFFERENTIAL"},
                         "physicalParameters": {"maximumSpeed": 0.5}},
           "control": {"deadman_s": 0.5, "lease_s": 20.0}, "footprint": {"radius_m": 0.1, "height_m": 0.2, "overhead_clear_m": 0.3, "goal_clearance_m": 0.3},
           "evaluator": {"fall_z_m": 0.05, "drop_margin_m": 0.15, "reached_m": 0.25, "bounds_margin_m": 0.05},
           "locomotion": {"cruise_mps": 0.3},
           "localisation": {"source": "mapd"},
           "plugins": {"locomotion": "wheels@1", "localisation": "mapd@1"}, "variants": {"sim": {}, "real": {}}}
own = tmp / "own.json"
own.write_text(json.dumps(profile))
reg = tmp / "registration.json"
reg.write_text(json.dumps({"registration": 1, "name": "rover", "profile": "own.json", "status": "active", "environments": {"mujoco": {"status": "draft"}},
                           "payload": ["rover-payload"], "navigator_api": ["rover-nav"]}))
state = tmp / "state"
store = Store(state / "profiles")
store.seed("rover", own)
cand = json.loads(own.read_text())
cand["locomotion"]["cruise_mps"] = 0.25
n2 = store.save("rover", cand)
store.use("rover", 1)                                  # current is 1; version 2 is the candidate
folder = state / "profiles" / "rover"
current_before = (folder / "current").read_text()


def make_inst(**extra):
    p = tmp / f"installation-{len(list(tmp.glob('installation-*')))}.json"
    p.write_text(json.dumps({"installation": 1, "robots": {"rover": {"registration": str(reg)}}, **extra}))
    return installation.load(p)


inst = make_inst(state=str(state))

# --- no flag: as before -------------------------------------------------------------------------------------------------------------------------
check("no version pinned: the robot's own file, as before", registry.profile_source("rover", inst) == own and registry.profile_file("rover", inst) == own)

# --- pinned ---------------------------------------------------------------------------------------------------------------------------------------
check("a version's file: <store>/<robot>/N.json", registry.profile_version_file("rover", 2, inst) == folder / "2.json")
for n, why in ((9, "no stored profile version 9"),):
    try:
        registry.profile_version_file("rover", n, inst)
        said = "not refused"
    except registry.ProfileSourceError as e:
        said = str(e)
    check(f"must fail: a version the store lacks is refused, naming it ({n})", why in said and str(folder / "9.json") in said, said)
try:
    registry.profile_version_file("rover", 2, make_inst())
    said = "not refused"
except registry.ProfileSourceError as e:
    said = str(e)
check("must fail: an installation that names no state folder has no store to read a version from", "state" in said, said)

fake = types.SimpleNamespace(NAME="rover", PAYLOAD=["/bin/false"], NAVIGATOR_API=["/bin/false"], SIM=tmp, PROFILE=own)
real_get = robots.get
robots.get = lambda name=None: fake
os.environ[installation.ENV] = str(inst.source)
robots._resolved.clear()
try:
    check("the spec is N, or R=N for this robot", robots.profile_version_arg("2", "rover") == 2 and robots.profile_version_arg("rover=2", "rover") == 2
          and robots.profile_version_arg(None, "rover") is None)
    for spec in ("rover=x", "duck=2", "0", "-1", "two"):
        try:
            robots.profile_version_arg(spec, "rover")
            said = "not refused"
        except ValueError as e:
            said = str(e)
        check(f"must fail: --profile-version {spec!r} is refused", said != "not refused", said)
    robots.pin_profile_version("2")
    evaluated = robots.profile("sim")
    check("pinned: the evaluator reads the stored version's file", robots.profile_file() == folder / "2.json" and evaluated.locomotion.cruise_mps == 0.25, robots.profile_file())
    check("pinned: the navigator is handed the same file", robots.given_profile() == folder / "2.json")
    check("pinned: the record names the version and its sha256", evaluated.meta == {"path": str(folder / "2.json"), "checksum": checksum(cand), "version": 2, "profile_version": 4},
          evaluated.meta)
    check("pinned: the store's current is untouched", (folder / "current").read_text() == current_before and store.current("rover") == 1)
    registry._pinned.clear()
    robots._resolved.clear()
    check("unpinned again: the robot's own file, as before", robots.profile_file() == own and robots.profile("sim").meta["version"] is None)
    try:
        robots.pin_profile_version("9")
        said = "not refused"
    except SystemExit as e:
        said = str(e)
    check("must fail: a version the store lacks exits, naming it, and pins nothing", "9.json" in said and robots.profile_file() == own, said)
finally:
    robots.get = real_get
    os.environ.pop(installation.ENV, None)
    registry._pinned.clear()
    robots._resolved.clear()

# --- the commands take it --------------------------------------------------------------------------------------------------------------------------
for argv in (["referee"], ["challenge", "1"], ["evaluation", "run", "x", "--arm", "."]):
    cmd = [sys.executable, "-m", "outpost_runner.main", *argv[:2 if argv[0] == "evaluation" else 1], "--help"]
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    check(f"outpost-runner {' '.join(argv[:2 if argv[0] == 'evaluation' else 1])} --help names --profile-version", "--profile-version" in out, out[:200])

# --- a course's session brings the robot up on the version ---------------------------------------------------------------------------------------
ups = []


class Svc:
    def __init__(self, url, token=None):
        pass

    def environments(self):
        return [{"robot": "rover", "environment": "mujoco", "up": False}]

    def up(self, robot, environment, **kw):
        ups.append(kw)
        return {}

    def wait(self, robot, timeout):
        return {"state": "up"}

    def truth_token(self, robot):
        raise hostsession.Refused("no_token", "x")


real_svc, real_host_of = hostsession.HostService, hostsession.host_of
hostsession.HostService, hostsession.host_of = Svc, lambda row, url="": object()
try:
    hostsession.Session("rover", "mujoco", "http://x", profile_version=2).up(scene={"id": "a"})
    hostsession.Session("rover", "mujoco", "http://x").up(scene={"id": "a"})
finally:
    hostsession.HostService, hostsession.host_of = real_svc, real_host_of
check("a course's bring-up passes the version to the host service's `up`; with none it passes none", ups[0].get("profile_version") == 2 and "profile_version" not in ups[1], ups)

# --- a robot already up on another version is refused, naming both ----------------------------------------------------------------------------
rows = {}


class UpSvc(Svc):
    def environments(self):
        return [{"robot": "rover", "environment": "mujoco", **rows}]


hostsession.HostService, hostsession.host_of = UpSvc, lambda row, url="": object()
try:
    for up_on, asks, refused in ((2, 3, True), (2, None, True), (None, 2, True), (2, 2, False), (None, None, False)):
        rows.clear()
        rows.update(up=True, profile_version=up_on)
        for verb in ("up", "restart"):
            ups.clear()
            try:
                getattr(hostsession.Session("rover", "mujoco", "http://x", profile_version=asks), verb)(scene={"id": "a"})
                said = None
            except hostsession.Refused as e:
                said = (e.code, e.message)
            except Exception as e:      # the stand-in has no truth to claim: past the check is all this asks
                said = None
            want = f"{'profile version ' + str(up_on) if up_on else 'the library profile'}"
            check(f"{verb}: up on {up_on}, asked {asks}: {'refused naming both' if refused else 'not refused'}",
                  (said is not None and said[0] == "profile_version_mismatch" and want in said[1]
                   and ('profile version ' + str(asks) if asks else 'the library profile') in said[1]) if refused else said is None, said)
    rows.clear()
    rows.update(up=True)
    check("a service that names no version (an older one) reads as the library profile", hostsession.version_mismatch(rows, None) is None
          and "the library profile" in hostsession.version_mismatch(rows, 4))
finally:
    hostsession.HostService, hostsession.host_of = real_svc, real_host_of

# --- the referee asks the same of the service it is started against ---------------------------------------------------------------------------
from outpost_runner import navapi, placement  # noqa: E402

real_ph, real_get2 = placement.HostService, robots.get
placement.HostService = lambda url, token=None: types.SimpleNamespace(environments=lambda: [{"robot": "rover", "environment": "mujoco", "up": True, "profile_version": 2}])
robots.get = lambda name=None: fake
try:
    for asked, refused in ((3, True), (None, True), (2, False)):
        try:
            navapi.served_by_service("http://x", asked)
            said = None
        except SystemExit as e:
            said = str(e)
        check(f"the referee asking for {asked} of a robot up on version 2: {'refused naming both' if refused else 'goes on'}",
              (said is not None and "profile version 2" in said) if refused else said is None, said)
finally:
    placement.HostService, robots.get = real_ph, real_get2

# --- an evaluation: the version is staged in the arm's private store, and recorded -------------------------------------------------------------
item = types.SimpleNamespace(challenge="1", robot="rover", env="mujoco")
base = evaluation_run.challenge_argv(item, 1, 2, "http://u", tmp / "d", tmp / "o", "t")
with_v = evaluation_run.challenge_argv(item, 1, 2, "http://u", tmp / "d", tmp / "o", "t", profile_version=2)
check("an item's course command carries the version when there is one, and is the same command when there is none", with_v == base + ["--profile-version", "2"]
      and "--profile-version" not in base, with_v)
check("--profile-version R=N pairs, N alone is for a one-robot dataset", evaluation_run.version_pairs(["rover=2"], {"rover"}) == {"rover": 2}
      and evaluation_run.version_pairs(["2"], {"rover"}) == {"rover": 2} and evaluation_run.version_pairs([], {"rover"}) == {})
for given, robots_ in ((["duck=2"], {"rover"}), (["2"], {"rover", "duck"}), (["rover=1", "rover=2"], {"rover"})):
    try:
        evaluation_run.version_pairs(given, robots_)
        said = "not refused"
    except evaluation_run.Refused as e:
        said = str(e)
    check(f"must fail: --profile-version {given} for {sorted(robots_)} is refused", said != "not refused", said)
private = tmp / "private"
(private / "state").mkdir(parents=True)
pinst = private / "installation.json"
pinst.write_text(json.dumps({"installation": 1, "state": str(private / "state"), "robots": {"rover": {"registration": str(reg)}}}))
evaluation_run.stage_versions({"rover": 2}, inst, installation.load(pinst))
staged = private / "state" / "profiles" / "rover" / "2.json"
check("the version is copied into the arm's private store, byte for byte, with no `current` there", staged.read_bytes() == (folder / "2.json").read_bytes()
      and not (staged.parent / "current").exists(), list(staged.parent.iterdir()))
recorded = evaluation_run.profiles_of(pinst, {"rover"}, {"rover": 2})
check("evaluation.json's profiles name the version and its sha256", recorded["rover"]["version"] == 2 and recorded["rover"]["checksum"] == checksum(cand)
      and recorded["rover"] == describe(staged), recorded)
check("with no versions, the profiles are the arm's own, as before", evaluation_run.profiles_of(pinst, {"rover"})["rover"] == describe(own))

print("PASS" if not failures else f"FAIL: {failures}")
sys.exit(1 if failures else 0)
